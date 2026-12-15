"""Next Alpha #2 수집기·평가기 단위 테스트 (외부 네트워크 호출 0건, 합성 1분봉 픽스처)."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_THIS_DIR = str(Path(__file__).resolve().parent)
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

try:
    from scripts.krw_btc_discount_study.collect_krw_btc_discount import (
        MINUTE_MS,
        HttpJsonResponse,
        MinuteBar,
        StudyWindow,
        collect_window,
        fetch_binance_minute1_range,
        fetch_upbit_minute1_range,
        iter_month_slices,
        parse_upbit_remaining_sec,
        resolve_window,
        to_epoch_ms,
    )
    from scripts.krw_btc_discount_study.evaluate_krw_btc_discount_prestudy import (
        BASE_SIDE_COST,
        POSITION_FRACTION,
        STRESS_SIDE_COST,
        evaluate_bars,
        evaluate_from_cache,
    )
except ImportError:
    from collect_krw_btc_discount import (  # type: ignore[no-redef]
        MINUTE_MS,
        HttpJsonResponse,
        MinuteBar,
        StudyWindow,
        collect_window,
        fetch_binance_minute1_range,
        fetch_upbit_minute1_range,
        iter_month_slices,
        parse_upbit_remaining_sec,
        resolve_window,
        to_epoch_ms,
    )
    from evaluate_krw_btc_discount_prestudy import (  # type: ignore[no-redef]
        BASE_SIDE_COST,
        POSITION_FRACTION,
        STRESS_SIDE_COST,
        evaluate_bars,
        evaluate_from_cache,
    )

UTC = timezone.utc


def make_flat_series(
    start_open_utc: datetime,
    total_minutes: int,
    *,
    btcusdt_price: float = 100_000.0,
    krw_usdt_price: float = 1_400.0,
    krw_btc_price: float = 140_000_000.0,
) -> tuple[dict[int, MinuteBar], dict[int, MinuteBar], dict[int, MinuteBar]]:
    """기본 공정가(할인율 0%) 상태의 3시장 합성 1분봉 딕셔너리를 생성한다."""
    krw_btc: dict[int, MinuteBar] = {}
    krw_usdt: dict[int, MinuteBar] = {}
    btcusdt: dict[int, MinuteBar] = {}
    base_ms = to_epoch_ms(start_open_utc)
    for i in range(total_minutes):
        om = base_ms + i * MINUTE_MS
        cm = om + MINUTE_MS
        krw_btc[om] = MinuteBar(om, cm, krw_btc_price, krw_btc_price)
        krw_usdt[om] = MinuteBar(om, cm, krw_usdt_price, krw_usdt_price)
        btcusdt[om] = MinuteBar(om, cm, btcusdt_price, btcusdt_price)
    return krw_btc, krw_usdt, btcusdt


def inject_discount_event(
    krw_btc: dict[int, MinuteBar],
    signal_open_ms: int,
    *,
    fair_price: float = 140_000_000.0,
    signal_discount: float = -0.0100,
    entry_open_price: float | None = None,
    exit_open_price: float | None = None,
    exit_close_discount: float | None = -0.0020,
) -> None:
    """특정 분봉에 국지적 할인 신호, t+2분 진입가, +60분 청산가 및 청산 시점 할인율을 주입한다."""
    sig_close_px = fair_price * (1.0 + signal_discount)
    krw_btc[signal_open_ms] = MinuteBar(signal_open_ms, signal_open_ms + MINUTE_MS, sig_close_px, sig_close_px)

    # signal_close_ms = signal_open_ms + 1분 -> entry_open_ms = signal_open_ms + 3분 (t + 2분)
    entry_open_ms = signal_open_ms + 3 * MINUTE_MS
    exit_open_ms = entry_open_ms + 60 * MINUTE_MS

    e_px = entry_open_price if entry_open_price is not None else sig_close_px
    x_px = exit_open_price if exit_open_price is not None else fair_price * 0.9990

    if entry_open_ms in krw_btc:
        krw_btc[entry_open_ms] = MinuteBar(entry_open_ms, entry_open_ms + MINUTE_MS, e_px, e_px)
    if exit_open_ms in krw_btc:
        krw_btc[exit_open_ms] = MinuteBar(exit_open_ms, exit_open_ms + MINUTE_MS, x_px, x_px)
    if exit_close_discount is not None:
        # 청산 시작시각(exit_open_ms)에 막 마감된 봉은 open_ms = exit_open_ms - 1분
        prev_exit_open_ms = exit_open_ms - MINUTE_MS
        if prev_exit_open_ms in krw_btc:
            px = fair_price * (1.0 + exit_close_discount)
            krw_btc[prev_exit_open_ms] = MinuteBar(prev_exit_open_ms, exit_open_ms, px, px)


def test_holdout_guard_blocks_without_flag_and_allows_with_flag() -> None:
    """홀드아웃 구간은 --allow-holdout 없이 차단되고 dev는 기본 허용된다."""
    dev = resolve_window("dev", allow_holdout=False)
    assert dev.name == "dev"
    assert dev.start_open_utc == datetime(2024, 12, 1, 0, 0, tzinfo=UTC)
    assert dev.end_open_utc == datetime(2025, 12, 9, 23, 59, tzinfo=UTC)

    with pytest.raises(ValueError, match="잠겨 있습니다"):
        resolve_window("holdout", allow_holdout=False)

    holdout = resolve_window("holdout", allow_holdout=True)
    assert holdout.name == "holdout"
    assert holdout.start_open_utc == datetime(2025, 12, 10, 0, 0, tzinfo=UTC)


def test_single_trade_exact_timing_costs_and_compounding() -> None:
    """t+2분 시가 체결, +60분 시가 청산, 왕복 0.30%/0.45% 비용 및 10% 복리 산식을 정확히 검증한다."""
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 1, 1, 3, 59, tzinfo=UTC)
    window = StudyWindow("dev", start, end)

    # 워밍업 60분 포함 생성
    krw_btc, krw_usdt, btcusdt = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)

    sig_open_ms = to_epoch_ms(datetime(2025, 1, 1, 0, 10, tzinfo=UTC))
    # d(t) = -1.00%, t+2분(00:13) 시가 138,600,000, +60분(01:13) 시가 139,986,000 (+1.00% 총수익)
    entry_px = 138_600_000.0
    exit_px = 139_986_000.0
    inject_discount_event(
        krw_btc,
        sig_open_ms,
        signal_discount=-0.0100,
        entry_open_price=entry_px,
        exit_open_price=exit_px,
        exit_close_discount=-0.0020,
    )

    report = evaluate_bars(window, krw_btc, krw_usdt, btcusdt, include_trades=True)
    assert report["execution_counts"]["completed_trades"] == 1
    tr = report["trades"][0]
    assert tr["signal_close_utc"] == "2025-01-01T00:11:00Z"
    assert tr["entry_open_utc"] == "2025-01-01T00:13:00Z"
    assert tr["actual_exit_open_utc"] == "2025-01-01T01:13:00Z"
    assert tr["exit_delayed"] is False

    expected_net_base = ((exit_px * (1.0 - BASE_SIDE_COST)) / (entry_px * (1.0 + BASE_SIDE_COST))) - 1.0
    expected_net_stress = ((exit_px * (1.0 - STRESS_SIDE_COST)) / (entry_px * (1.0 + STRESS_SIDE_COST))) - 1.0
    assert tr["net_return_base"] == pytest.approx(expected_net_base, rel=1e-9)
    assert tr["net_return_stress"] == pytest.approx(expected_net_stress, rel=1e-9)
    assert tr["pnl_base"] == pytest.approx(POSITION_FRACTION * expected_net_base, rel=1e-9)
    assert tr["discount_narrowing"] == pytest.approx(0.0080, abs=1e-9)
    # 거래수 1건 < 30건이므로 DROP_DEV_FAILED
    assert report["verdict"] == "DROP_DEV_FAILED"


def test_entry_conditions_reject_global_fair_drop_or_small_delta() -> None:
    """글로벌 공정가 F가 0.20% 초과 변동하거나 60분 할인 변화가 -0.80%p 미만이면 진입하지 않는다."""
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 1, 1, 3, 59, tzinfo=UTC)
    window = StudyWindow("dev", start, end)
    krw_btc, krw_usdt, btcusdt = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)

    # 케이스 1: 60분 전에도 이미 -0.50% 할인이었고 지금 -1.00% -> Δd = -0.50%p (> -0.80%p) -> 미진입
    sig1_ms = to_epoch_ms(datetime(2025, 1, 1, 0, 10, tzinfo=UTC))
    prev1_ms = sig1_ms - 60 * MINUTE_MS
    krw_btc[prev1_ms] = MinuteBar(prev1_ms, prev1_ms + MINUTE_MS, 139_300_000.0, 139_300_000.0)
    inject_discount_event(krw_btc, sig1_ms, signal_discount=-0.0100, entry_open_price=140_000_000.0)

    # 케이스 2: 글로벌 BTCUSDT가 +0.50% 상승 (|ΔF| = 0.50% > 0.20%) -> 미진입
    sig2_ms = to_epoch_ms(datetime(2025, 1, 1, 2, 0, tzinfo=UTC))
    btcusdt[sig2_ms] = MinuteBar(sig2_ms, sig2_ms + MINUTE_MS, 100_500.0, 100_500.0)
    inject_discount_event(
        krw_btc, sig2_ms, fair_price=140_700_000.0, signal_discount=-0.0100, entry_open_price=140_000_000.0
    )

    report = evaluate_bars(window, krw_btc, krw_usdt, btcusdt)
    assert report["execution_counts"]["raw_signal_count"] == 0
    assert report["execution_counts"]["completed_trades"] == 0


def test_missing_entry_bar_cancels_and_missing_exit_bar_delays_without_ffill() -> None:
    """t+2분 봉 누락 시 진입 취소, 청산 예정 봉 누락 시 다음 관측 봉까지 보유하고 지연을 집계한다."""
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 1, 1, 5, 59, tzinfo=UTC)
    window = StudyWindow("dev", start, end)
    krw_btc, krw_usdt, btcusdt = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)

    # 이벤트 1: t+2분 진입 봉 삭제 -> 진입 취소
    sig1_ms = to_epoch_ms(datetime(2025, 1, 1, 0, 10, tzinfo=UTC))
    inject_discount_event(krw_btc, sig1_ms, signal_discount=-0.0100)
    del krw_btc[sig1_ms + 3 * MINUTE_MS]

    # 이벤트 2: 예정 청산 봉(+60분) 및 +61분 삭제 -> +62분 관측 봉 시가로 지연 청산(delay=2분)
    sig2_ms = to_epoch_ms(datetime(2025, 1, 1, 2, 0, tzinfo=UTC))
    inject_discount_event(krw_btc, sig2_ms, signal_discount=-0.0100)
    sched_exit_ms = sig2_ms + 63 * MINUTE_MS
    del krw_btc[sched_exit_ms]
    del krw_btc[sched_exit_ms + MINUTE_MS]
    delayed_exit_ms = sched_exit_ms + 2 * MINUTE_MS
    krw_btc[delayed_exit_ms] = MinuteBar(delayed_exit_ms, delayed_exit_ms + MINUTE_MS, 140_200_000.0, 140_200_000.0)

    report = evaluate_bars(window, krw_btc, krw_usdt, btcusdt, include_trades=True)
    assert report["execution_counts"]["cancelled_missing_entry_bar"] == 1
    assert report["execution_counts"]["completed_trades"] == 1
    assert report["execution_counts"]["delayed_exits"] == 1
    assert report["execution_counts"]["max_exit_delay_minutes"] == 2
    assert report["trades"][0]["actual_exit_open_utc"] == "2025-01-01T03:05:00Z"


def test_boundary_entry_block_and_boundary_overflow_hold() -> None:
    """예정 청산이 구간 밖이면 진입 차단하고, 데이터 공백으로 청산이 경계를 넘으면 HOLD_BOUNDARY_OVERFLOW로 보류한다."""
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 1, 1, 3, 59, tzinfo=UTC)
    window = StudyWindow("dev", start, end)

    # (A) 예정 청산이 end(03:59)를 넘는 03:10 신호 -> 진입 차단
    krw_btc, krw_usdt, btcusdt = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)
    late_sig_ms = to_epoch_ms(datetime(2025, 1, 1, 3, 10, tzinfo=UTC))
    inject_discount_event(krw_btc, late_sig_ms, signal_discount=-0.0100, entry_open_price=140_000_000.0)
    rep_block = evaluate_bars(window, krw_btc, krw_usdt, btcusdt)
    assert rep_block["execution_counts"]["blocked_boundary_entries"] == 1
    assert rep_block["execution_counts"]["completed_trades"] == 0
    assert rep_block["execution_counts"]["boundary_overflow"] is False

    # (B) 예정 청산(03:58)과 끝 봉(03:59)이 모두 공백 -> HOLD_BOUNDARY_OVERFLOW (커버리지 >= 99% 유지)
    # 240분 중 2분 누락 = 238/240 = 99.17% >= 99%
    krw_btc2, krw_usdt2, btcusdt2 = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)
    sig_ms = to_epoch_ms(datetime(2025, 1, 1, 2, 55, tzinfo=UTC))  # entry=02:58, sched_exit=03:58
    inject_discount_event(krw_btc2, sig_ms, signal_discount=-0.0100)
    del krw_btc2[to_epoch_ms(datetime(2025, 1, 1, 3, 58, tzinfo=UTC))]
    del krw_btc2[to_epoch_ms(datetime(2025, 1, 1, 3, 59, tzinfo=UTC))]
    rep_overflow = evaluate_bars(window, krw_btc2, krw_usdt2, btcusdt2)
    assert rep_overflow["data_quality"]["data_eligible"] is True
    assert rep_overflow["execution_counts"]["boundary_overflow"] is True
    assert rep_overflow["verdict"] == "HOLD_BOUNDARY_OVERFLOW"


def test_data_coverage_below_99_percent_drops_before_performance() -> None:
    """3시장 동시 유효 커버리지가 99% 미만이면 성과와 무관하게 DROP_DATA_INELIGIBLE 판정이 나온다."""
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 1, 1, 1, 39, tzinfo=UTC)  # 100분
    window = StudyWindow("dev", start, end)
    krw_btc, krw_usdt, btcusdt = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)

    # 2분 누락 -> 98/100 = 98.0% < 99.0%
    del btcusdt[to_epoch_ms(datetime(2025, 1, 1, 0, 5, tzinfo=UTC))]
    del btcusdt[to_epoch_ms(datetime(2025, 1, 1, 0, 6, tzinfo=UTC))]

    report = evaluate_bars(window, krw_btc, krw_usdt, btcusdt)
    assert report["data_quality"]["data_eligible"] is False
    assert report["verdict"] == "DROP_DATA_INELIGIBLE"


def test_pass_all_gates_and_fail_on_single_day_concentration_or_no_narrowing() -> None:
    """32일 분산 수익 거래는 PASS, 단일 일자 편중 또는 할인 축소 중앙값 <= 0은 즉시 DROP 판정이 나온다."""
    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 2, 1, 23, 59, tzinfo=UTC)  # 32일
    window = StudyWindow("dev", start, end)
    krw_btc, krw_usdt, btcusdt = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)

    # 32일간 하루 1건씩: 28건 +0.80% 회복(할인 -1.0% -> -0.2%), 4건 -0.20% 소손실
    for day in range(32):
        sig_ms = to_epoch_ms(start + timedelta(days=day, hours=2))
        if day < 28:
            inject_discount_event(
                krw_btc,
                sig_ms,
                signal_discount=-0.0100,
                entry_open_price=138_600_000.0,
                exit_open_price=139_708_800.0,  # +0.80% gross -> +0.50% net (base), +0.35% net (stress)
                exit_close_discount=-0.0020,
            )
        else:
            inject_discount_event(
                krw_btc,
                sig_ms,
                signal_discount=-0.0100,
                entry_open_price=138_600_000.0,
                exit_open_price=138_322_800.0,  # -0.20% gross
                exit_close_discount=-0.0110,
            )

    rep_pass = evaluate_bars(window, krw_btc, krw_usdt, btcusdt)
    assert rep_pass["execution_counts"]["completed_trades"] == 32
    assert all(rep_pass["gates"].values())
    assert rep_pass["verdict"] == "PASS_ELIGIBLE_FOR_HOLDOUT"

    # (B) 할인 축소 중앙값 <= 0 이면 실패 (exit_close_discount = -0.0120 -> narrowing = -0.0020)
    krw_btc_no_narrow, krw_usdt2, btcusdt2 = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)
    for day in range(32):
        sig_ms = to_epoch_ms(start + timedelta(days=day, hours=2))
        inject_discount_event(
            krw_btc_no_narrow,
            sig_ms,
            signal_discount=-0.0100,
            entry_open_price=138_600_000.0,
            exit_open_price=139_708_800.0,
            exit_close_discount=-0.0120,
        )
    rep_no_narrow = evaluate_bars(window, krw_btc_no_narrow, krw_usdt2, btcusdt2)
    assert rep_no_narrow["gates"]["median_discount_narrowing_gt_0"] is False
    assert rep_no_narrow["verdict"] == "DROP_DEV_FAILED"

    # (C) 하루에 수익 전액 집중 + 나머지 30일은 소손실 -> ex_best_utc_day_pnl <= 0 -> 탈락
    krw_btc_conc, krw_usdt3, btcusdt3 = make_flat_series(window.fetch_start_open_utc, 60 + window.expected_minutes)
    for day in range(31):
        sig_ms = to_epoch_ms(start + timedelta(days=day, hours=2))
        if day == 0:
            inject_discount_event(
                krw_btc_conc,
                sig_ms,
                signal_discount=-0.0100,
                entry_open_price=138_600_000.0,
                exit_open_price=160_000_000.0,  # 하루 대박
                exit_close_discount=-0.0010,
            )
        else:
            inject_discount_event(
                krw_btc_conc,
                sig_ms,
                signal_discount=-0.0100,
                entry_open_price=138_600_000.0,
                exit_open_price=138_500_000.0,  # 소손실
                exit_close_discount=-0.0050,
            )
    rep_conc = evaluate_bars(window, krw_btc_conc, krw_usdt3, btcusdt3)
    assert rep_conc["gates"]["ex_best_utc_day_pnl_gt_0"] is False
    assert rep_conc["verdict"] == "DROP_DEV_FAILED"


def test_collector_paging_cache_resume_and_end_to_end_cache_eval(tmp_path: Path) -> None:
    """외부 호출 없이 Upbit 역방향 페이징·Binance 순방향 페이징·월별 캐시 재개 및 캐시 평가를 검증한다."""
    assert parse_upbit_remaining_sec({"Remaining-Req": "group=candles; min=599; sec=7"}) == 7
    slices = iter_month_slices(
        datetime(2024, 11, 30, 23, 0, tzinfo=UTC),
        datetime(2025, 1, 2, 0, 0, tzinfo=UTC),
    )
    assert [s[0] for s in slices] == ["2024-11", "2024-12", "2025-01"]

    start = datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    end = datetime(2025, 1, 1, 0, 5, tzinfo=UTC)  # 6분 + 워밍업 60분 = 66분
    window = StudyWindow("dev", start, end)

    calls: list[str] = []

    def fake_fetcher(url: str, params: dict[str, str | int], timeout_sec: float) -> HttpJsonResponse:
        calls.append(url)
        if "upbit.com" in url:
            to_dt = datetime.fromisoformat(str(params["to"]).replace("Z", "+00:00"))
            # 매 호출마다 직전 30분치 역순 반환 (다중 페이지 검증)
            rows: list[dict[str, Any]] = []
            for step in range(1, 31):
                dt = to_dt - timedelta(minutes=step)
                px = 140_000_000.0 if params["market"] == "KRW-BTC" else 1_400.0
                rows.append(
                    {
                        "candle_date_time_utc": dt.strftime("%Y-%m-%dT%H:%M:%S"),
                        "opening_price": px,
                        "trade_price": px,
                    }
                )
            return HttpJsonResponse(200, rows, {"Remaining-Req": "group=candles; min=590; sec=8"})

        start_ms = int(params["startTime"])
        end_ms = int(params["endTime"])
        klines: list[list[Any]] = []
        cur = start_ms
        while cur <= end_ms and len(klines) < 30:
            klines.append([cur, "100000.0", "100000.0", "100000.0", "100000.0", "1.0", cur + MINUTE_MS - 1])
            cur += MINUTE_MS
        return HttpJsonResponse(200, klines, {})

    upbit_bars = fetch_upbit_minute1_range(
        "KRW-BTC", window.fetch_start_open_utc, window.end_open_utc, fetcher=fake_fetcher, sleep_sec=0.0
    )
    binance_bars = fetch_binance_minute1_range(
        "BTCUSDT", window.fetch_start_open_utc, window.end_open_utc, fetcher=fake_fetcher, sleep_sec=0.0
    )
    assert len(upbit_bars) == 66
    assert len(binance_bars) == 66

    calls.clear()
    manifest1 = collect_window(
        window,
        cache_dir=tmp_path,
        fetcher=fake_fetcher,
        upbit_sleep_sec=0.0,
        binance_sleep_sec=0.0,
        verbose=False,
    )
    first_call_count = len(calls)
    assert first_call_count > 0
    assert manifest1["three_market_coverage_ratio"] == 1.0

    # 2차 호출은 캐시 재사용으로 외부 호출 0건
    calls.clear()
    manifest2 = collect_window(
        window,
        cache_dir=tmp_path,
        fetcher=fake_fetcher,
        upbit_sleep_sec=0.0,
        binance_sleep_sec=0.0,
        verbose=False,
    )
    assert len(calls) == 0
    assert manifest2["valid_three_market_minutes"] == 6

    cached_report = evaluate_from_cache(window, cache_dir=tmp_path)
    assert cached_report["data_quality"]["data_eligible"] is True
    assert cached_report["execution_counts"]["completed_trades"] == 0
