"""Next Alpha #2 — 업비트 원화 BTC 국지적 할인 회복 오프라인 평가기 (Look-ahead Zero).

사전 등록서(`docs/KRW_BTC_DISCOUNT_PREREG_20261215.md`)의 고정 규칙을 변경 없이 구현한다.
- 모든 봉은 UTC 봉 종료시각 `t = open_ms + 60,000` 기준으로 세 시장을 정렬하며 전방 채움(forward-fill)을 금지한다.
- 진입 조건(3가지 동시):
  1) `d(t) <= -0.0080`
  2) `d(t) - d(t - 60m) <= -0.0080`
  3) `|F(t) / F(t - 60m) - 1| <= 0.0020`
- 체결·청산:
  - 진입: `t + 2분`에 시작하는 업비트 `KRW-BTC` 1분봉 시가 (`entry_open_ms = t + 120_000`, 60초 가용 지연 이후).
    해당 봉 누락 시 진입 취소. 예정 청산(`entry_open_ms + 60분`)이 구간 밖이면 진입 차단.
  - 청산: `entry_open_ms + 60분` 시작 봉 시가. 누락 시 구간 내 최초 관측 체결 봉 시가까지 보유하고 지연을 집계.
    구간 끝까지 체결 봉이 없어 경계를 넘으면 해당 구간 판정을 보류(`HOLD_BOUNDARY_OVERFLOW`).
- 비용: 기본 왕복 `0.30%`(편도 `0.15%`) + 스트레스 왕복 `0.45%`(편도 `0.225%`) 동시 평가.
- 사이징: 진입당 계좌 평가액 `10%`, 최대 1포지션 복리.
- 게이트: 3시장 동시 유효 커버리지 `>= 99.0%` + 6개 통과 기준 전량 충족 시에만 통과.
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import statistics
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

try:
    from scripts.krw_btc_discount_study.collect_krw_btc_discount import (
        DEFAULT_CACHE_DIR,
        MINUTE_MS,
        MinuteBar,
        StudyWindow,
        format_utc,
        from_epoch_ms,
        load_window_series,
        resolve_window,
    )
except ImportError:
    from collect_krw_btc_discount import (  # type: ignore[no-redef]
        DEFAULT_CACHE_DIR,
        MINUTE_MS,
        MinuteBar,
        StudyWindow,
        format_utc,
        from_epoch_ms,
        load_window_series,
        resolve_window,
    )

UTC = timezone.utc

# ── 사전 등록 고정 상수 (수정·튜닝 금지) ──────────────────────────────────
LOOKBACK_MS = 60 * MINUTE_MS
ENTRY_DELAY_AFTER_CLOSE_MS = 2 * MINUTE_MS  # t + 2분 시작 1분봉 시가 (60초 가용 지연 준수)
HOLD_MS = 60 * MINUTE_MS

DISCOUNT_THRESHOLD = -0.0080          # d(t) <= -0.80%
DISCOUNT_DROP_60M_THRESHOLD = -0.0080 # d(t) - d(t - 60m) <= -0.80%p
FAIR_MOVE_60M_MAX_ABS = 0.0020        # |F(t) / F(t - 60m) - 1| <= 0.20%

POSITION_FRACTION = 0.10              # 진입당 계좌 평가액 10%
BASE_SIDE_COST = 0.0015               # 편도 0.15% (왕복 0.30%)
STRESS_SIDE_COST = 0.00225            # 편도 0.225% (왕복 0.45%)

MIN_THREE_MARKET_COVERAGE = 0.99      # 99.0% 미만 시 데이터 적격성 탈락
MIN_COMPLETED_TRADES = 30
MIN_NET_PF = 1.20
MIN_AVG_NET_RETURN = 0.0010           # +0.10%


@dataclass(frozen=True)
class TradeRecord:
    """단일 왕복 거래 결과(기본 0.30% 및 스트레스 0.45% 동시 기록)."""

    signal_close_utc: str
    entry_open_utc: str
    scheduled_exit_open_utc: str
    actual_exit_open_utc: str
    exit_utc_date: str
    exit_delayed: bool
    exit_delay_minutes: int
    entry_price: float
    exit_price: float
    signal_discount: float
    signal_discount_delta_60m: float
    signal_fair_return_60m: float
    exit_discount: float | None
    discount_narrowing: float | None
    gross_return: float
    net_return_base: float
    net_return_stress: float
    pnl_base: float
    pnl_stress: float
    equity_after_base: float
    equity_after_stress: float


def compute_fair_and_discount(
    krw_btc_close: float,
    krw_usdt_close: float,
    btcusdt_close: float,
) -> tuple[float, float]:
    """공정 원화 BTC 가격 F(t)와 업비트 할인율 d(t)를 계산한다."""
    fair_krw = btcusdt_close * krw_usdt_close
    discount = (krw_btc_close / fair_krw) - 1.0
    return fair_krw, discount


def evaluate_bars(
    window: StudyWindow,
    krw_btc_bars: dict[int, MinuteBar],
    krw_usdt_bars: dict[int, MinuteBar],
    btcusdt_bars: dict[int, MinuteBar],
    *,
    include_trades: bool = False,
) -> dict[str, Any]:
    """사전 등록 규칙에 따라 단일 구간을 Look-ahead Zero로 평가하고 판정 리포트를 반환한다.

    Args:
        window: 평가 구간 (개발 또는 승인된 홀드아웃)
        krw_btc_bars: ``open_ms -> MinuteBar`` (업비트 KRW-BTC 1분봉)
        krw_usdt_bars: ``open_ms -> MinuteBar`` (업비트 KRW-USDT 1분봉)
        btcusdt_bars: ``open_ms -> MinuteBar`` (바이낸스 BTCUSDT 1분봉)
        include_trades: 결과 JSON에 개별 거래 원장 배열 포함 여부

    Returns:
        데이터 커버리지, 성과 지표, 6개 통과 게이트 및 최종 ``verdict``를 담은 dict
    """
    start_open_ms = window.start_open_ms
    end_open_ms = window.end_open_ms
    fetch_start_open_ms = window.fetch_start_open_ms

    # 1. 봉 종료시각 t = open_ms + 60,000ms 축으로 세 시장 공정가·할인율 계산 (전방 채움 금지)
    fair_by_close_ms: dict[int, float] = {}
    discount_by_close_ms: dict[int, float] = {}

    valid_three_market_minutes = 0
    for open_ms in range(fetch_start_open_ms, end_open_ms + 1, MINUTE_MS):
        b_btc = krw_btc_bars.get(open_ms)
        b_usdt = krw_usdt_bars.get(open_ms)
        b_bin = btcusdt_bars.get(open_ms)
        if b_btc is not None and b_usdt is not None and b_bin is not None:
            close_ms = open_ms + MINUTE_MS
            fair, disc = compute_fair_and_discount(b_btc.close_price, b_usdt.close_price, b_bin.close_price)
            fair_by_close_ms[close_ms] = fair
            discount_by_close_ms[close_ms] = disc
            if start_open_ms <= open_ms <= end_open_ms:
                valid_three_market_minutes += 1

    expected_minutes = window.expected_minutes
    coverage_ratio = valid_three_market_minutes / expected_minutes if expected_minutes > 0 else 0.0
    data_eligible = coverage_ratio >= MIN_THREE_MARKET_COVERAGE

    # 구간 내 업비트 KRW-BTC 관측 봉 시작시각 정렬 목록 (청산 지연 시 다음 관측 봉 탐색용)
    krw_btc_open_times = sorted(
        open_ms for open_ms in krw_btc_bars.keys() if start_open_ms <= open_ms <= end_open_ms
    )

    # 2. 시뮬레이션 루프 (현금 1.0 시작, 1포지션, Look-ahead Zero)
    equity_base = 1.0
    equity_stress = 1.0
    trades: list[TradeRecord] = []

    raw_signal_count = 0
    blocked_boundary_entries = 0
    cancelled_missing_entry_bar = 0
    delayed_exits = 0
    max_exit_delay_minutes = 0
    boundary_overflow = False
    boundary_overflow_detail: dict[str, Any] | None = None

    # 포지션 보유 중이면 next_eval_close_ms 이전(미만)의 신호 시각 t는 미보유 상태가 아니므로 건너뛴다.
    next_eval_close_ms = start_open_ms + MINUTE_MS

    for open_ms in range(start_open_ms, end_open_ms + 1, MINUTE_MS):
        signal_close_ms = open_ms + MINUTE_MS
        if signal_close_ms < next_eval_close_ms:
            continue

        # 시각 t와 t - 60m 모두 세 시장 종가가 유효해야 함 (전방 채움 금지)
        d_now = discount_by_close_ms.get(signal_close_ms)
        f_now = fair_by_close_ms.get(signal_close_ms)
        prev_close_ms = signal_close_ms - LOOKBACK_MS
        d_prev = discount_by_close_ms.get(prev_close_ms)
        f_prev = fair_by_close_ms.get(prev_close_ms)
        if d_now is None or f_now is None or d_prev is None or f_prev is None or f_prev <= 0.0:
            continue

        d_delta_60m = d_now - d_prev
        f_ret_60m = (f_now / f_prev) - 1.0

        # 3조건 동시 충족 확인
        if not (
            d_now <= DISCOUNT_THRESHOLD
            and d_delta_60m <= DISCOUNT_DROP_60M_THRESHOLD
            and abs(f_ret_60m) <= FAIR_MOVE_60M_MAX_ABS
        ):
            continue

        raw_signal_count += 1

        # 진입 봉: t + 2분에 시작하는 업비트 1분봉 시가
        entry_open_ms = signal_close_ms + ENTRY_DELAY_AFTER_CLOSE_MS
        scheduled_exit_open_ms = entry_open_ms + HOLD_MS

        # 예정 청산이 구간 밖이면 진입 차단
        if scheduled_exit_open_ms > end_open_ms:
            blocked_boundary_entries += 1
            continue

        entry_bar = krw_btc_bars.get(entry_open_ms)
        if entry_bar is None:
            cancelled_missing_entry_bar += 1
            continue

        # 청산 봉 탐색: scheduled_exit_open_ms 봉이 없으면 구간 내 다음 관측 체결 봉까지 보유
        exit_bar = krw_btc_bars.get(scheduled_exit_open_ms)
        actual_exit_open_ms = scheduled_exit_open_ms
        if exit_bar is None:
            idx = bisect.bisect_left(krw_btc_open_times, scheduled_exit_open_ms)
            if idx >= len(krw_btc_open_times):
                # 데이터 공백으로 구간 경계를 넘어 청산 불가 -> 해당 구간 판정 보류
                boundary_overflow = True
                boundary_overflow_detail = {
                    "signal_close_utc": format_utc(from_epoch_ms(signal_close_ms)),
                    "entry_open_utc": format_utc(from_epoch_ms(entry_open_ms)),
                    "scheduled_exit_open_utc": format_utc(from_epoch_ms(scheduled_exit_open_ms)),
                }
                break
            actual_exit_open_ms = krw_btc_open_times[idx]
            exit_bar = krw_btc_bars[actual_exit_open_ms]
            delay_min = (actual_exit_open_ms - scheduled_exit_open_ms) // MINUTE_MS
            delayed_exits += 1
            if delay_min > max_exit_delay_minutes:
                max_exit_delay_minutes = delay_min
        else:
            delay_min = 0

        # 청산 시점 할인율: 청산 봉 시작시각(actual_exit_open_ms)에 막 마감된 봉(종료시각 = actual_exit_open_ms)
        # Look-ahead Zero를 위해 actual_exit_open_ms 이하의 가장 최근 유효 할인율(단, entry 이후)만 참조
        exit_discount = discount_by_close_ms.get(actual_exit_open_ms)
        discount_narrowing = (exit_discount - d_now) if exit_discount is not None else None

        entry_px = entry_bar.open_price
        exit_px = exit_bar.open_price
        gross_ret = (exit_px / entry_px) - 1.0
        net_ret_base = ((exit_px * (1.0 - BASE_SIDE_COST)) / (entry_px * (1.0 + BASE_SIDE_COST))) - 1.0
        net_ret_stress = ((exit_px * (1.0 - STRESS_SIDE_COST)) / (entry_px * (1.0 + STRESS_SIDE_COST))) - 1.0

        pnl_base = equity_base * POSITION_FRACTION * net_ret_base
        equity_base += pnl_base

        pnl_stress = equity_stress * POSITION_FRACTION * net_ret_stress
        equity_stress += pnl_stress

        exit_dt = from_epoch_ms(actual_exit_open_ms)
        trades.append(
            TradeRecord(
                signal_close_utc=format_utc(from_epoch_ms(signal_close_ms)),
                entry_open_utc=format_utc(from_epoch_ms(entry_open_ms)),
                scheduled_exit_open_utc=format_utc(from_epoch_ms(scheduled_exit_open_ms)),
                actual_exit_open_utc=format_utc(exit_dt),
                exit_utc_date=exit_dt.strftime("%Y-%m-%d"),
                exit_delayed=delay_min > 0,
                exit_delay_minutes=delay_min,
                entry_price=entry_px,
                exit_price=exit_px,
                signal_discount=d_now,
                signal_discount_delta_60m=d_delta_60m,
                signal_fair_return_60m=f_ret_60m,
                exit_discount=exit_discount,
                discount_narrowing=discount_narrowing,
                gross_return=gross_ret,
                net_return_base=net_ret_base,
                net_return_stress=net_ret_stress,
                pnl_base=pnl_base,
                pnl_stress=pnl_stress,
                equity_after_base=equity_base,
                equity_after_stress=equity_stress,
            )
        )

        # 보유 기간 [entry_open_ms, actual_exit_open_ms] 종료 이후 마감된 봉부터 재평가 (1포지션 보장)
        next_eval_close_ms = actual_exit_open_ms + MINUTE_MS

    # 3. 성과 지표 및 6개 사전 등록 게이트 집계
    completed = len(trades)
    gross_profit_base = sum(tr.pnl_base for tr in trades if tr.pnl_base > 0.0)
    gross_loss_base = abs(sum(tr.pnl_base for tr in trades if tr.pnl_base < 0.0))

    if gross_loss_base > 0.0:
        net_pf_base: float | None = gross_profit_base / gross_loss_base
        net_pf_infinite = False
    elif gross_profit_base > 0.0:
        net_pf_base = None
        net_pf_infinite = True
    else:
        net_pf_base = 0.0
        net_pf_infinite = False

    avg_net_return_base = (
        sum(tr.net_return_base for tr in trades) / completed if completed > 0 else 0.0
    )
    win_rate_base = (
        sum(1 for tr in trades if tr.net_return_base > 0.0) / completed if completed > 0 else 0.0
    )
    cumulative_net_pnl_base = equity_base - 1.0
    cumulative_net_pnl_stress = equity_stress - 1.0

    # 보유 중 할인 축소 중앙값 (exit_discount가 관측된 거래 기준)
    narrowings = [tr.discount_narrowing for tr in trades if tr.discount_narrowing is not None]
    median_narrowing: float | None = statistics.median(narrowings) if narrowings else None

    # 최고 순손익 UTC 하루 제외 누적 순손익
    daily_pnl_base: dict[str, float] = {}
    for tr in trades:
        daily_pnl_base[tr.exit_utc_date] = daily_pnl_base.get(tr.exit_utc_date, 0.0) + tr.pnl_base
    if daily_pnl_base:
        best_utc_day, best_utc_day_pnl = max(daily_pnl_base.items(), key=lambda kv: kv[1])
        ex_best_utc_day_pnl = cumulative_net_pnl_base - best_utc_day_pnl
    else:
        best_utc_day = None
        best_utc_day_pnl = 0.0
        ex_best_utc_day_pnl = 0.0

    # 최대 낙폭 (거래 종결 자산 기준)
    peak = 1.0
    max_drawdown = 0.0
    for tr in trades:
        if tr.equity_after_base > peak:
            peak = tr.equity_after_base
        dd = (tr.equity_after_base / peak) - 1.0
        if dd < max_drawdown:
            max_drawdown = dd

    # 6개 통과 기준
    gate_trades = completed >= MIN_COMPLETED_TRADES
    gate_net_pf = net_pf_infinite or (net_pf_base is not None and net_pf_base >= MIN_NET_PF)
    gate_avg_net_return = avg_net_return_base >= MIN_AVG_NET_RETURN
    gate_median_narrowing = median_narrowing is not None and median_narrowing > 0.0
    gate_ex_best_day = ex_best_utc_day_pnl > 0.0
    gate_stress_045 = cumulative_net_pnl_stress > 0.0

    all_perf_gates = (
        gate_trades
        and gate_net_pf
        and gate_avg_net_return
        and gate_median_narrowing
        and gate_ex_best_day
        and gate_stress_045
    )

    if not data_eligible:
        verdict = "DROP_DATA_INELIGIBLE"
    elif boundary_overflow:
        verdict = "HOLD_BOUNDARY_OVERFLOW"
    elif all_perf_gates:
        verdict = "PASS_ELIGIBLE_FOR_HOLDOUT" if window.name == "dev" else "PASS_HOLDOUT"
    else:
        verdict = "DROP_DEV_FAILED" if window.name == "dev" else "DROP_HOLDOUT_FAILED"

    result: dict[str, Any] = {
        "prereg_doc": "docs/KRW_BTC_DISCOUNT_PREREG_20261215.md",
        "window": window.name,
        "start_open_utc": format_utc(window.start_open_utc),
        "end_open_utc": format_utc(window.end_open_utc),
        "data_quality": {
            "expected_minutes": expected_minutes,
            "valid_three_market_minutes": valid_three_market_minutes,
            "three_market_coverage_ratio": round(coverage_ratio, 6),
            "min_required_coverage": MIN_THREE_MARKET_COVERAGE,
            "data_eligible": data_eligible,
        },
        "execution_counts": {
            "raw_signal_count": raw_signal_count,
            "completed_trades": completed,
            "blocked_boundary_entries": blocked_boundary_entries,
            "cancelled_missing_entry_bar": cancelled_missing_entry_bar,
            "delayed_exits": delayed_exits,
            "max_exit_delay_minutes": max_exit_delay_minutes,
            "boundary_overflow": boundary_overflow,
            "boundary_overflow_detail": boundary_overflow_detail,
            "observed_exit_discount_trades": len(narrowings),
        },
        "metrics": {
            "win_rate_pct": round(win_rate_base * 100.0, 4),
            "avg_net_return_pct": round(avg_net_return_base * 100.0, 6),
            "net_pf_base_030": None if net_pf_base is None else round(net_pf_base, 6),
            "net_pf_infinite": net_pf_infinite,
            "cumulative_net_pnl_base_030": round(cumulative_net_pnl_base, 6),
            "cumulative_net_return_pct_base_030": round(cumulative_net_pnl_base * 100.0, 4),
            "cumulative_net_pnl_stress_045": round(cumulative_net_pnl_stress, 6),
            "cumulative_net_return_pct_stress_045": round(cumulative_net_pnl_stress * 100.0, 4),
            "median_discount_narrowing_pctp": None if median_narrowing is None else round(median_narrowing * 100.0, 6),
            "best_utc_day": best_utc_day,
            "best_utc_day_net_pnl": round(best_utc_day_pnl, 6),
            "ex_best_utc_day_net_pnl": round(ex_best_utc_day_pnl, 6),
            "max_drawdown_pct_base_030": round(max_drawdown * 100.0, 4),
        },
        "gates": {
            "data_eligible_ge_99pct": data_eligible,
            "no_boundary_overflow": not boundary_overflow,
            "completed_trades_ge_30": gate_trades,
            "net_pf_ge_1_20": gate_net_pf,
            "avg_net_return_ge_0_10pct": gate_avg_net_return,
            "median_discount_narrowing_gt_0": gate_median_narrowing,
            "ex_best_utc_day_pnl_gt_0": gate_ex_best_day,
            "stress_045_pnl_gt_0": gate_stress_045,
        },
        "verdict": verdict,
    }
    if include_trades:
        result["trades"] = [asdict(tr) for tr in trades]
    return result


def evaluate_from_cache(
    window: StudyWindow,
    *,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    include_trades: bool = False,
) -> dict[str, Any]:
    """로컬 월별 캐시에서 3개 시장 1분봉을 로드해 평가 결과를 반환한다."""
    krw_btc = load_window_series(cache_dir, window, "upbit_KRW-BTC")
    krw_usdt = load_window_series(cache_dir, window, "upbit_KRW-USDT")
    btcusdt = load_window_series(cache_dir, window, "binance_BTCUSDT")
    return evaluate_bars(window, krw_btc, krw_usdt, btcusdt, include_trades=include_trades)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Next Alpha #2 — 업비트 KRW-BTC 국지적 할인 회복 사전 검증 평가기"
    )
    parser.add_argument("--window", choices=("dev", "holdout"), default="dev", help="평가 구간 (기본 dev)")
    parser.add_argument(
        "--allow-holdout",
        action="store_true",
        help="개발 구간 전 항목 통과 확인 후에만 홀드아웃 평가를 허용하는 명시적 잠금 해제 플래그",
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR, help="캐시 디렉토리")
    parser.add_argument("--include-trades", action="store_true", help="개별 거래 원장 포함 출력")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    window = resolve_window(args.window, allow_holdout=args.allow_holdout)
    report = evaluate_from_cache(window, cache_dir=args.cache_dir, include_trades=args.include_trades)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
