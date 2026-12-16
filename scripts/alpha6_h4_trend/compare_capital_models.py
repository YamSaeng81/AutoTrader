"""Next Alpha #6(H4_TREND_EXPANSION)의 공유 자본 원형과 PAPER 4세션 독립 자본 근사를 비교 진단한다.

파라미터·신호·청산·비용 규칙은 고정 평가기(evaluate_alpha6_h4.py)를 100% 그대로 재사용하며,
오직 자본 배분 구조만 대조해 전향 모의투자(종목당 100만원 × 4세션)의 기대 수익률·MDD 스케일을 계량한다.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

if __package__:
    from .collect_alpha6_h4_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )
    from .evaluate_alpha6_h4 import (
        BASE_COST, Position, Prices, Simulation, Trade,
        calculate_indicators, entry_signal, equity_metrics, exit_reason,
        json_pf, net_pf, simulate, target_weight, trade_metrics,
    )
else:
    from collect_alpha6_h4_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )
    from evaluate_alpha6_h4 import (
        BASE_COST, Position, Prices, Simulation, Trade,
        calculate_indicators, entry_signal, equity_metrics, exit_reason,
        json_pf, net_pf, simulate, target_weight, trade_metrics,
    )


@dataclass
class IndependentSessionState:
    """개별 PAPER 세션 1개의 독립 현금·포지션·거래 상태를 보관한다."""

    market: str
    initial_capital: float
    cash: float
    position: Position | None
    trades: list[Trade]
    equity: dict[date, float]


def simulate_independent_sessions(
    window: Window,
    prices: Prices,
    cost: float = BASE_COST,
    per_session_capital: float = 0.25,
) -> tuple[Simulation, dict[str, IndependentSessionState]]:
    """4종목이 각자 독립 자본(기본 0.25 × 4 = 1.0)과 `available * target_weight`로 운용될 때를 재현한다.

    Args:
        window: 평가 구간 및 워밍업 시작 시각.
        prices: 종목별 H4 캔들 시퀀스 매핑.
        cost: 편도 거래 비용 비율(기본 0.0015).
        per_session_capital: 종목당 독립 세션 초기 자본 비율(기본 0.25, 4종목 합산 1.0).

    Returns:
        4세션 합산 포트폴리오 Simulation 및 종목별 독립 세션 상태 사전.
    """
    candles = {market: {bar.day: bar for bar in prices.get(market, ())} for market in MARKETS}
    indicators = {
        market: calculate_indicators([bars[day] for day in sorted(bars) if window.fetch_start <= day <= window.end])
        for market, bars in candles.items()
    }
    sessions: dict[str, IndependentSessionState] = {
        market: IndependentSessionState(
            market=market,
            initial_capital=per_session_capital,
            cash=per_session_capital,
            position=None,
            trades=[],
            equity={},
        )
        for market in MARKETS
    }
    combined = Simulation({}, [], {}, 0, 0, 0)
    exits: dict[str, tuple[datetime, str]] = {}
    entries: dict[str, float] = {}

    day = window.start
    while day <= window.end:
        # 1. 매도 우선 체결 (각 독립 세션의 현금에 회수)
        for market, (signal_day, reason) in list(exits.items()):
            candle = candles[market].get(day)
            if candle is None:
                continue
            state = sessions[market]
            assert state.position is not None
            pos = state.position
            state.position = None
            combined.positions.pop(market, None)
            proceeds = pos.quantity * candle.opening_price * (1.0 - cost)
            state.cash += proceeds
            trade = Trade(
                market, pos.entry_day, pos.entry_open, signal_day, day,
                candle.opening_price, reason, pos.allocation, proceeds - pos.allocation,
            )
            state.trades.append(trade)
            combined.trades.append(trade)
            combined.delayed_exits += int(day > signal_day + DAY)
            del exits[market]

        # 2. 매수 체결 (PaperTradingService.executeBuy와 동일: session.availableKrw * target_weight)
        for market, weight in entries.items():
            candle = candles[market].get(day)
            if candle is None:
                combined.cancelled_entries += 1
                continue
            state = sessions[market]
            if state.position is not None:
                continue
            allocation = state.cash * weight
            if allocation <= 0.0:
                combined.small_entries_skipped += 1
                continue
            state.cash -= allocation
            pos = Position(
                day, candle.opening_price, allocation,
                allocation * (1.0 - cost) / candle.opening_price,
                candle.trade_price, candle.trade_price, day,
            )
            state.position = pos
            combined.positions[market] = pos

        # 3. 종가 평가(MTM)
        total_equity = 0.0
        for market in MARKETS:
            state = sessions[market]
            candle = candles[market].get(day)
            if state.position is not None and candle is not None:
                state.position.last_close = candle.trade_price
                state.position.last_mark_day = day
                state.position.highest_close = max(state.position.highest_close, candle.trade_price)
            pos_val = (state.position.quantity * state.position.last_close) if state.position is not None else 0.0
            sess_eq = state.cash + pos_val
            if candle is not None:
                state.equity[day.date()] = sess_eq
            total_equity += sess_eq

        if any(day in bars for bars in candles.values()):
            combined.equity[day.date()] = total_equity

        # 4. 다음 봉 시가 체결 신호 생성 (원형 규칙 100% 동일)
        entries = {}
        if day < window.end:
            for market in MARKETS:
                indicator = indicators[market].get(day)
                if indicator is None:
                    continue
                close = candles[market][day].trade_price
                state = sessions[market]
                if state.position is not None:
                    if day > state.position.entry_day and market not in exits:
                        reason = exit_reason(close, state.position.highest_close, indicator)
                        if reason:
                            exits[market] = (day, reason)
                else:
                    btc_ind = indicators[MARKETS[0]].get(day)
                    btc_bar = candles[MARKETS[0]].get(day)
                    bull = btc_ind is not None and btc_bar is not None and btc_bar.trade_price > btc_ind.ema180
                    if entry_signal(close, indicator, bull):
                        entries[market] = target_weight(close, indicator.atr24)
        day += DAY

    return combined, sessions


def summarize_simulation(result: Simulation, initial_capital: float) -> dict[str, Any]:
    """시뮬레이션 결과를 핵심 성과·거래·연도별 MDD로 요약한다."""
    dates = sorted(result.equity)
    values = [result.equity[d] for d in dates]
    summary: dict[str, Any] = equity_metrics(values, initial_capital) | trade_metrics(result.trades)
    if result.trades:
        summary["win_rate"] = sum(1 for t in result.trades if t.net_pnl > 0) / len(result.trades)
    else:
        summary["win_rate"] = 0.0
    yearly: dict[str, dict[str, Any]] = {}
    prev_initial = initial_capital
    for year in sorted({d.year for d in dates}):
        y_vals = [result.equity[d] for d in dates if d.year == year]
        y_trades = [t for t in result.trades if t.exit_day.year == year]
        yearly[str(year)] = equity_metrics(y_vals, prev_initial) | trade_metrics(y_trades)
        prev_initial = y_vals[-1]
    summary["yearly"] = yearly
    summary["open_positions_at_end"] = len(result.positions)
    summary["small_entries_skipped"] = result.small_entries_skipped
    return summary


def compare_capital_models(window: Window, prices: Prices, cost: float = BASE_COST) -> dict[str, Any]:
    """공유 자본 원형(1.0)과 4세션 독립 자본 근사(0.25 × 4 = 1.0)의 성과를 비교한다.

    Args:
        window: 평가 구간.
        prices: 종목별 H4 캔들 데이터.
        cost: 편도 거래 비용 비율.

    Returns:
        두 자본 모델의 요약 성과, 스케일 비율 및 종목별 독립 세션 성과 사전.
    """
    shared_sim = simulate(window, prices, cost)
    indep_sim, per_session = simulate_independent_sessions(window, prices, cost, per_session_capital=0.25)

    shared_summary = summarize_simulation(shared_sim, initial_capital=1.0)
    indep_summary = summarize_simulation(indep_sim, initial_capital=1.0)

    per_market: dict[str, dict[str, Any]] = {}
    for market in MARKETS:
        st = per_session[market]
        dates = sorted(st.equity)
        vals = [st.equity[d] for d in dates]
        per_market[market] = equity_metrics(vals, st.initial_capital) | {
            "completed_trades": len(st.trades),
            "net_pf": json_pf(net_pf(st.trades)),
            "win_rate": (sum(1 for t in st.trades if t.net_pnl > 0) / len(st.trades)) if st.trades else 0.0,
        }

    shared_ret = float(shared_summary["net_return"])
    indep_ret = float(indep_summary["net_return"])
    shared_mdd = float(shared_summary["mdd"])
    indep_mdd = float(indep_summary["mdd"])

    return {
        "window": window.name,
        "start_utc": window.start.isoformat(),
        "end_utc": window.end.isoformat(),
        "cost_one_way": cost,
        "shared_portfolio": shared_summary,
        "independent_4sessions_combined": indep_summary,
        "independent_per_session": per_market,
        "comparison": {
            "trade_count_diff": int(indep_summary["completed_trades"]) - int(shared_summary["completed_trades"]),
            "sharpe_diff": float(indep_summary["sharpe"]) - float(shared_summary["sharpe"]),
            "return_ratio_indep_over_shared": (indep_ret / shared_ret) if abs(shared_ret) > 1e-12 else None,
            "mdd_ratio_indep_over_shared": (indep_mdd / shared_mdd) if abs(shared_mdd) > 1e-12 else None,
            "note": (
                "PAPER 4세션(각 100만원, 합산 400만원)은 종목별 available*target_weight(<=25%)를 적용하므로 "
                "합산 자본 대비 실질 노출이 공유 자본 원형의 약 1/4 수준이며 거래 횟수·PF·Sharpe 구조는 보존된다."
            ),
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    """CLI 진입점 — 지정 캐시와 구간에서 두 자본 모델을 비교해 JSON으로 저장·출력한다."""
    parser = argparse.ArgumentParser(description="Next Alpha #6 공유 자본 vs PAPER 4세션 독립 자본 비교")
    add_window_arguments(parser)
    parser.add_argument("--cost", type=float, default=BASE_COST, help="편도 거래 비용 비율")
    parser.add_argument("--output", type=Path, default=None, help="결과 JSON 저장 경로")
    args = parser.parse_args(argv)

    window = resolve_window(args.window, args.allow_holdout)
    prices = {market: read_cache(cache_path(args.cache_dir, market, window), window) for market in MARKETS}
    report = compare_capital_models(window, prices, cost=args.cost)
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
