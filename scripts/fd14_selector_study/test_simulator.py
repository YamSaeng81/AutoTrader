"""FD14 전략 선택형 LIVE 오프라인 시뮬레이터 회귀 및 불변식 테스트."""

from __future__ import annotations

import math
from pathlib import Path
from typing import List

import pytest

from scripts.fd14_selector_study.simulator import (
    Candle,
    Regime,
    SimulationConfig,
    SwitchPolicy,
    assert_dev_only_path,
    build_indicator_cache,
    classify_regime_at,
    evaluate_mr_signal,
    evaluate_trend_signal,
    run_simulation,
)


def _make_synthetic_candles(count: int = 420) -> List[Candle]:
    """상승→횡보→급락→재상승 국면이 차례로 등장하는 결정적 합성 H4 캔들."""

    candles: List[Candle] = []
    price = 100_000.0
    for i in range(count):
        if i < 220:
            # 완만한 상승 추세
            drift = 0.0035 + 0.002 * math.sin(i / 6.0)
        elif i < 290:
            # 장기 상승 레짐 내 저변동 횡보(평균회귀 구간)
            drift = 0.012 * math.sin(i / 2.2)
        elif i < 350:
            # 급락·고변동 약세장
            drift = -0.014 + 0.025 * math.sin(i * 1.3)
        else:
            # 완만한 재상승
            drift = 0.006 + 0.002 * math.cos(i / 5.0)
        open_p = price
        close_p = max(1000.0, open_p * (1.0 + drift))
        high_p = max(open_p, close_p) * 1.006
        low_p = min(open_p, close_p) * 0.994
        day = 1 + (i // 6)
        month = 1 + ((day - 1) // 28)
        dom = 1 + ((day - 1) % 28)
        hour = (i % 6) * 4
        year = 2021 + (month - 1) // 12
        month = 1 + (month - 1) % 12
        ts = f"{year:04d}-{month:02d}-{dom:02d}T{hour:02d}:00:00+00:00"
        candles.append(Candle(timestamp=ts, open=open_p, high=high_p, low=low_p, close=close_p))
        price = close_p
    return candles


def test_lookahead_free_regime_and_signals() -> None:
    """미래 봉(t+1 이후)을 극단적으로 변조해도 시점 t의 국면·신호는 100% 동일해야 한다."""

    base = _make_synthetic_candles(360)
    mutated = list(base)
    probe_idx = 250
    for j in range(probe_idx + 1, len(mutated)):
        c = mutated[j]
        mutated[j] = Candle(
            timestamp=c.timestamp,
            open=c.open * 3.5,
            high=c.high * 4.0,
            low=c.low * 0.2,
            close=c.close * 0.3,
        )

    cache_base = build_indicator_cache(base)
    cache_mut = build_indicator_cache(mutated)

    for idx in range(180, probe_idx + 1):
        assert classify_regime_at(base, cache_base, idx) == classify_regime_at(mutated, cache_mut, idx)
        assert evaluate_trend_signal(base, cache_base, idx) == evaluate_trend_signal(mutated, cache_mut, idx)
        assert evaluate_mr_signal(base, cache_base, idx) == evaluate_mr_signal(mutated, cache_mut, idx)


def test_unspecified_regime_blocks_new_entries() -> None:
    """워밍업 미달(UNSPECIFIED) 구간에서는 신규 진입이 100% 차단되어야 한다."""

    candles = _make_synthetic_candles(210)
    cfg = SimulationConfig(
        warmup_bars=10,
        eval_start_ts="2021-01-01T00:00:00+00:00",
        eval_end_ts="2025-01-01T00:00:00+00:00",
    )
    res = run_simulation("KRW-TEST", candles, SwitchPolicy.SELECTOR_HOLD_EXISTING, cfg)
    assert res.unspecified_blocked_count >= 150
    assert res.regime_bar_counts[Regime.UNSPECIFIED.value] >= 150


def test_hold_existing_vs_force_rotate_cost_and_rotations() -> None:
    """FORCE_ROTATE는 국면 전환 시 강제 교체가 발생하며 HOLD_EXISTING보다 교체 비용이 크거나 같다."""

    candles = _make_synthetic_candles(420)
    cfg = SimulationConfig(
        fee_rate=0.0005,
        slippage_rate=0.0020,
        switch_cooldown_bars=2,
        eval_start_ts="2021-01-01T00:00:00+00:00",
        eval_end_ts="2025-01-01T00:00:00+00:00",
    )
    res_hold = run_simulation("KRW-TEST", candles, SwitchPolicy.SELECTOR_HOLD_EXISTING, cfg)
    res_rot = run_simulation("KRW-TEST", candles, SwitchPolicy.SELECTOR_FORCE_ROTATE, cfg)

    assert res_hold.forced_rotations == 0
    assert res_hold.forced_rotation_cost_krw == 0.0
    assert res_rot.forced_rotations >= 1
    assert res_rot.forced_rotation_cost_krw > 0.0


def test_higher_execution_cost_never_improves_final_equity_on_active_policy() -> None:
    """동일 거래 경로에서 거래 비용(수수료+슬리피지)이 클수록 비용 합계가 증가한다."""

    candles = _make_synthetic_candles(420)
    cfg_zero = SimulationConfig(fee_rate=0.0, slippage_rate=0.0, eval_end_ts="2025-01-01T00:00:00+00:00")
    cfg_high = SimulationConfig(fee_rate=0.001, slippage_rate=0.003, eval_end_ts="2025-01-01T00:00:00+00:00")

    r0 = run_simulation("KRW-TEST", candles, SwitchPolicy.SELECTOR_FORCE_ROTATE, cfg_zero)
    r1 = run_simulation("KRW-TEST", candles, SwitchPolicy.SELECTOR_FORCE_ROTATE, cfg_high)

    assert r0.total_execution_cost_krw == 0.0
    assert r1.total_execution_cost_krw > 0.0
    assert r1.final_equity_krw < r0.final_equity_krw


def test_cooldown_suppresses_rapid_switches() -> None:
    """전환 쿨다운이 클수록 전략 전환 횟수가 줄거나 억제 카운트가 증가한다."""

    candles = _make_synthetic_candles(420)
    r_no_cd = run_simulation(
        "KRW-TEST",
        candles,
        SwitchPolicy.SELECTOR_HOLD_EXISTING,
        SimulationConfig(switch_cooldown_bars=0, eval_end_ts="2025-01-01T00:00:00+00:00"),
    )
    r_cd = run_simulation(
        "KRW-TEST",
        candles,
        SwitchPolicy.SELECTOR_HOLD_EXISTING,
        SimulationConfig(switch_cooldown_bars=24, eval_end_ts="2025-01-01T00:00:00+00:00"),
    )
    assert r_cd.regime_switches <= r_no_cd.regime_switches
    assert r_cd.cooldown_suppressed_count >= r_no_cd.cooldown_suppressed_count


def test_holdout_path_blocked_by_default() -> None:
    """봉인된 Holdout 캐시 경로는 기본 가드에서 즉시 예외로 차단되어야 한다."""

    with pytest.raises(ValueError, match="Holdout"):
        assert_dev_only_path(Path("scripts/alpha6_h4_trend/cache/KRW-BTC_holdout.json.gz"))
    assert_dev_only_path(Path("scripts/alpha6_h4_trend/cache/KRW-BTC_dev.json.gz"))


def test_intraday_stoploss_never_reenters_same_bar_open() -> None:
    """보유 중 t+1 장중 저가에서 손절이 발생해도 같은 t+1 봉 시가로 절대 재진입하지 않아야 한다."""

    candles = _make_synthetic_candles(260)
    # 상승 추세 보유 중 210번 봉에 장중 급락 저가(-15%)를 주입하되 시가·종가는 상승 추세 유지
    c_target = candles[210]
    candles[210] = Candle(
        timestamp=c_target.timestamp,
        open=c_target.open,
        high=c_target.high,
        low=candles[181].open * 0.50,
        close=c_target.close,
    )
    cfg = SimulationConfig(stop_loss_pct=0.05, eval_end_ts="2025-01-01T00:00:00+00:00")
    res = run_simulation("KRW-TEST", candles, SwitchPolicy.BASELINE_SINGLE_TREND, cfg)
    stop_trades = [tr for tr in res.trades if tr.exit_reason == "STOP_LOSS"]
    assert len(stop_trades) >= 1
    for st in stop_trades:
        # 손절 청산된 타임스탬프와 같은 타임스탬프에 신규 진입한 거래가 없어야 한다
        same_bar_entries = [tr for tr in res.trades if tr.entry_timestamp == st.exit_timestamp]
        assert same_bar_entries == []


def test_trend_or_cash_never_enters_mr_strategy() -> None:
    """SELECTOR_TREND_OR_CASH 정책은 MR 전략으로 단 한 건도 진입하지 않아야 한다."""

    candles = _make_synthetic_candles(420)
    cfg = SimulationConfig(eval_end_ts="2025-01-01T00:00:00+00:00")
    res = run_simulation("KRW-TEST", candles, SwitchPolicy.SELECTOR_TREND_OR_CASH, cfg)
    assert all(tr.owner_strategy == "TREND" for tr in res.trades)


def test_all_policies_run_cleanly_with_valid_bounds() -> None:
    """모든 7개 정책이 음수 자산/비정상 노출률 없이 완주해야 한다."""

    candles = _make_synthetic_candles(420)
    cfg = SimulationConfig(eval_end_ts="2025-01-01T00:00:00+00:00")
    for pol in SwitchPolicy:
        res = run_simulation("KRW-TEST", candles, pol, cfg)
        assert res.eval_bars > 0
        assert res.final_equity_krw > 0.0
        assert 0.0 <= res.exposure_pct <= 100.0
        assert 0.0 <= res.max_drawdown_pct <= 100.0
