"""고정 Alpha #6의 실행 비용과 보유·낙폭 분포를 오프라인 진단한다."""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

if __package__:
    from .evaluate_alpha6_h4 import (
        simulate, equity_metrics, trade_metrics, resolve_window, cache_path,
        read_cache, MARKETS, DEFAULT_CACHE_DIR, Simulation, Trade, Prices, Window, DAY,
    )
else:
    from evaluate_alpha6_h4 import (
        simulate, equity_metrics, trade_metrics, resolve_window, cache_path,
        read_cache, MARKETS, DEFAULT_CACHE_DIR, Simulation, Trade, Prices, Window, DAY,
    )

COSTS = (0.0005, 0.0015, 0.0025, 0.0035, 0.0050)
EXIT_REASONS = ("LL24", "CHANDELIER", "LL24+CHANDELIER")


def percentile(values: Sequence[float], probability: float) -> float | None:
    """정렬 표본의 선형 보간 분위수를 계산하며 빈 표본은 비워 둔다."""
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered)-1)*probability
    lower = math.floor(index)
    upper = math.ceil(index)
    return ordered[lower]+(ordered[upper]-ordered[lower])*(index-lower)


def holding_period_hours(trades: Sequence[Trade]) -> dict[str, float | None]:
    """완료 거래 진입부터 실제 청산 시가까지의 경과 시간을 요약한다."""
    hours = [(t.exit_day-t.entry_day).total_seconds()/3600 for t in trades]
    return dict(min=min(hours) if hours else None, median=statistics.median(hours) if hours else None,
                mean=statistics.fmean(hours) if hours else None, p90=percentile(hours, 0.9),
                max=max(hours) if hours else None)


def exit_reason_breakdown(trades: Sequence[Trade]) -> dict[str, dict[str, int | float | str]]:
    """중복 없는 청산 사유별 완료 거래 수·승률·순손익·PF를 집계한다."""
    unexpected = {t.exit_reason for t in trades}-set(EXIT_REASONS)
    if unexpected:
        raise ValueError(f"등록되지 않은 청산 사유: {sorted(unexpected)}")
    result: dict[str, dict[str, int | float | str]] = {}
    for reason in EXIT_REASONS:
        selected = [t for t in trades if t.exit_reason == reason]
        result[reason] = trade_metrics(selected) | {"win_rate": sum(t.net_pnl > 0 for t in selected)/len(selected) if selected else 0.0}
    return result


def drawdown_profile(equity: Mapping[date, float]) -> dict[str, object]:
    """초기자본 포함 낙폭과 전고점 회복 경과일 및 전월말 대비 월수익을 구한다."""
    ordered = sorted(equity.items())
    if not ordered:
        return dict(max_drawdown=0.0, max_underwater_days=0, worst_month=None,
                    monthly_positive_ratio=0.0, monthly_returns={})
    peak = 1.0
    peak_day = ordered[0][0]-timedelta(days=1)
    underwater = False
    longest = 0
    month_ends: dict[str, float] = {}
    for day, value in ordered:
        month_ends[day.strftime("%Y-%m")] = value
        if value >= peak:
            if underwater:
                longest = max(longest, (day-peak_day).days)
            peak, peak_day, underwater = value, day, False
        else:
            underwater = True
            longest = max(longest, (day-peak_day).days)
    returns: dict[str, float] = {}
    previous = 1.0
    for month, value in month_ends.items():
        returns[month] = value/previous-1
        previous = value
    worst = min(returns, key=returns.__getitem__)
    return dict(max_drawdown=equity_metrics([v for _, v in ordered], 1.0)["mdd"],
                max_underwater_days=longest,
                underwater_definition="calendar days from last high through recovery (equal high counts) or final observation",
                worst_month=dict(month=worst, net_return=returns[worst]),
                monthly_positive_ratio=sum(v > 0 for v in returns.values())/len(returns), monthly_returns=returns)


def concurrency_profile(window: Window, result: Simulation) -> dict[str, object]:
    """매도 후 매수한 각 H4 슬롯 보유 수를 진입 포함·청산 제외 구간으로 복원한다."""
    changes: dict[datetime, int] = {}
    for trade in result.trades:
        changes[trade.entry_day] = changes.get(trade.entry_day, 0)+1
        changes[trade.exit_day] = changes.get(trade.exit_day, 0)-1
    for position in result.positions.values():
        changes[position.entry_day] = changes.get(position.entry_day, 0)+1
    current = total = maximum = slots = 0
    daily: dict[str, int] = {}
    stamp = window.start
    while stamp <= window.end:
        current += changes.get(stamp, 0)
        total += current
        maximum = max(maximum, current)
        slots += 1
        key = stamp.date().isoformat()
        daily[key] = max(daily.get(key, 0), current)
        stamp += DAY
    return dict(max_concurrent_positions=maximum, avg_concurrent_positions=total/slots if slots else 0.0,
                slot_count=slots, daily_max_concurrent_positions=daily,
                definition="all evaluation H4 slots, after opening executions; entry inclusive, exit exclusive")


def analyze(window: Window, prices: Prices) -> dict[str, object]:
    """고정 비용 다섯 시나리오와 기본 비용의 보유·청산·낙폭 분포를 반환한다."""
    sensitivity: list[dict[str, object]] = []
    base: Simulation | None = None
    for cost in COSTS:
        result = simulate(window, prices, cost)
        sensitivity.append(dict(one_way_cost=cost, **equity_metrics(list(result.equity.values()), 1.0), **trade_metrics(result.trades)))
        if cost == 0.0015:
            base = result
    assert base is not None
    return dict(window=window.name, start=window.start.isoformat(), end=window.end.isoformat(),
                cost_sensitivity=sensitivity, exit_reason_breakdown=exit_reason_breakdown(base.trades),
                holding_period_hours=holding_period_hours(base.trades), drawdown_profile=drawdown_profile(base.equity),
                concurrency_profile=concurrency_profile(window, base))


def analyze_from_cache(window: Window, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, object]:
    """선택한 구간의 캐시만 읽어 고정 전략 진단을 수행한다."""
    prices = {market: read_cache(cache_path(cache_dir, market, window), window) for market in MARKETS}
    return analyze(window, prices)


def main(argv: Sequence[str] | None = None) -> int:
    """홀드아웃 잠금 확인 후 로컬 캐시 진단 결과를 JSON으로 출력한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--allow-holdout", action="store_true")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    args = parser.parse_args(argv)
    try:
        window = resolve_window(args.window, args.allow_holdout)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(analyze_from_cache(window, args.cache_dir), indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
