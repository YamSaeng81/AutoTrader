"""Next Alpha #10 사전 등록 규칙에 따라 공개 H4 캐시를 오프라인 평가한다."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

if __package__:
    from .collect_alpha10_h4_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Candle, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )
else:
    from collect_alpha10_h4_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Candle, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )

BASE_COST = 0.0015
STRESS_COST = 0.0025
Prices = Mapping[str, Sequence[Candle]]


@dataclass(frozen=True)
class Indicators:
    """닫힌 관측봉의 EMA120·다중기간 수익률·ATR24를 보관한다."""
    ema120: float
    ret84: float
    ret168: float
    atr24: float


@dataclass
class Position:
    """보유 포지션의 체결 정보와 트레일링 기준 최고 종가를 보관한다."""
    entry_day: datetime
    entry_open: float
    quantity: float
    allocation: float
    highest_close: float
    last_close: float
    last_mark_day: datetime


@dataclass(frozen=True)
class Trade:
    """완전 청산된 보유 주기의 비용 포함 순손익을 기록한다."""
    market: str
    entry_day: datetime
    entry_open: float
    exit_signal_day: datetime
    exit_day: datetime
    exit_open: float
    exit_reason: str
    allocation: float
    net_pnl: float


@dataclass
class Simulation:
    """일별 에쿼티와 완료 거래 및 미청산 포지션을 보관한다."""
    equity: dict[date, float]
    trades: list[Trade]
    positions: dict[str, Position]
    delayed_exits: int
    cancelled_entries: int
    small_orders_skipped: int


@dataclass(frozen=True)
class Order:
    """신호 시점에 고정한 방향·목표금액·에쿼티·청산 사유를 보관한다."""
    side: str
    value: float
    equity: float
    signal_day: datetime
    reason: str = ""


def ema120(closes: Sequence[float]) -> list[float | None]:
    """첫 120봉 SMA 시드 이후 표준 EMA120을 계산한다."""
    values: list[float | None] = [None]*len(closes)
    if len(closes) < 120:
        return values
    current = statistics.fmean(closes[:120])
    values[119] = current
    for i in range(120, len(closes)):
        current += 2/121*(closes[i]-current)
        values[i] = current
    return values


def calculate_indicators(candles: Sequence[Candle]) -> dict[datetime, Indicators]:
    """170번째 관측봉부터 84·168봉 수익률과 최근 24개 TR 평균 ATR24를 계산한다."""
    closes = [b.trade_price for b in candles]
    emas = ema120(closes)
    # tr[k]는 candles[k+1]의 True Range다. 따라서 tr[i-24:i]는 봉 i-23..i의 TR이다.
    tr = [max(b.high_price-b.low_price, abs(b.high_price-a.trade_price), abs(b.low_price-a.trade_price)) for a, b in zip(candles, candles[1:])]
    result: dict[datetime, Indicators] = {}
    for i in range(169, len(candles)):
        ema = emas[i]
        assert ema is not None
        atr = statistics.fmean(tr[i-24:i])
        result[candles[i].day] = Indicators(ema, closes[i]/closes[i-84]-1, closes[i]/closes[i-168]-1, atr)
    return result


def dual_breadth_bull(day: datetime, bars: Mapping[str, Mapping[datetime, Candle]], indicators: Mapping[str, Mapping[datetime, Indicators]]) -> bool:
    """BTC·ETH 당봉이 모두 관측되고 두 종가가 각자의 EMA120 위인지 판정한다."""
    for market in ("KRW-BTC", "KRW-ETH"):
        item = indicators[market].get(day)
        candle = bars[market].get(day)
        if item is None or candle is None or not candle.trade_price > item.ema120:
            return False
    return True


def entry_signal(breadth: bool, close: float, item: Indicators) -> bool:
    """이중 시장폭·EMA120 위·두 기간 양의 모멘텀·양의 ATR24를 모두 요구한다."""
    return breadth and close > item.ema120 and item.ret84 > 0 and item.ret168 > 0 and item.atr24 > 0


def target_weight(close: float, atr24: float) -> float:
    """변동성 역가중 목표 비중을 종목당 15% 상한으로 계산한다."""
    return min(0.006/max((atr24/close)*math.sqrt(6), 0.012), 0.15)


def exit_reason(breadth: bool, close: float, item: Indicators, highest_close: float) -> str:
    """시장폭 붕괴·EMA120 이탈·샹들리에 조건을 고정 순서로 + 연결한다."""
    reasons: list[str] = []
    if not breadth:
        reasons.append("BREADTH_OFF")
    if close < item.ema120:
        reasons.append("EMA120_BREAK")
    if close < highest_close - 3.0*item.atr24:
        reasons.append("CHANDELIER")
    return "+".join(reasons)


def simulate(window: Window, prices: Prices, cost: float) -> Simulation:
    """매 H4 마감 신호를 다음 봉 시가에 매도 우선으로 체결하고 일별 평가한다."""
    bars = {m: {b.day: b for b in prices.get(m, ()) if window.fetch_start <= b.day <= window.end} for m in MARKETS}
    indicators = {m: calculate_indicators([series[d] for d in sorted(series)]) for m, series in bars.items()}
    result = Simulation({}, [], {}, 0, 0, 0)
    positions = result.positions
    orders: dict[str, Order] = {}
    cash = equity = 1.0
    day = window.start
    while day <= window.end:
        for market in MARKETS:
            order = orders.get(market)
            if order is None or order.side != "sell":
                continue
            if day not in bars[market]:
                continue
            position = positions.pop(market)
            opening = bars[market][day].opening_price
            proceeds = position.quantity*opening*(1-cost)
            cash += proceeds
            result.trades.append(Trade(market, position.entry_day, position.entry_open, order.signal_day, day, opening, order.reason, position.allocation, proceeds-position.allocation))
            result.delayed_exits += int(day > order.signal_day+DAY)
            del orders[market]
        for market in MARKETS:
            order = orders.get(market)
            if order is None or order.side != "buy":
                continue
            candle = bars[market].get(day)
            if candle is None:
                result.cancelled_entries += 1
            else:
                spend = min(order.value, cash)
                if spend < order.equity*0.03:
                    result.small_orders_skipped += 1
                else:
                    cash -= spend
                    positions[market] = Position(day, candle.opening_price, spend*(1-cost)/candle.opening_price, spend, candle.trade_price, candle.trade_price, day)
            del orders[market]
        for market, position in positions.items():
            candle = bars[market].get(day)
            if candle is not None:
                position.last_close = candle.trade_price
                position.last_mark_day = day
                position.highest_close = max(position.highest_close, candle.trade_price)
        equity = cash+sum(p.quantity*p.last_close for p in positions.values())
        if any(day in series for series in bars.values()):
            result.equity[day.date()] = equity
        if day < window.end:
            breadth = dual_breadth_bull(day, bars, indicators)
            for market in MARKETS:
                if market in orders:
                    continue
                item = indicators[market].get(day)
                candle = bars[market].get(day)
                if item is None or candle is None:
                    continue
                position = positions.get(market)
                if position is not None:
                    if day > position.entry_day:
                        reason = exit_reason(breadth, candle.trade_price, item, position.highest_close)
                        if reason:
                            orders[market] = Order("sell", 0.0, equity, day, reason)
                elif entry_signal(breadth, candle.trade_price, item):
                    orders[market] = Order("buy", equity*target_weight(candle.trade_price, item.atr24), equity, day)
        day += DAY
    return result

def coverage(window: Window, prices: Prices) -> dict[str, float]:
    """종목별 평가 구간 최초 관측일부터 종료일까지 유효 봉 비율을 계산한다."""
    ratios: dict[str, float] = {}
    for market in MARKETS:
        days = {bar.day for bar in prices.get(market, ()) if window.start <= bar.day <= window.end}
        ratios[market] = len(days) / (int((window.end - min(days)) / DAY) + 1) if days else 0.0
    return ratios


def max_drawdown(values: Sequence[float], initial: float) -> float:
    """주어진 시작 에쿼티로 고점을 초기화해 최대 상대 낙폭을 계산한다."""
    peak = initial
    drawdown = 0.0
    for value in values:
        peak = max(peak, value)
        drawdown = max(drawdown, 1.0 - value / peak)
    return drawdown


def sharpe(values: Sequence[float], initial: float) -> float:
    """일별 단순수익률의 표본 표준편차로 연 365일 샤프를 계산한다."""
    returns = [current / previous - 1.0 for previous, current in zip([initial, *values], values)]
    deviation = statistics.stdev(returns) if len(returns) > 1 else 0.0
    return math.sqrt(365.0) * statistics.fmean(returns) / deviation if deviation else 0.0


def net_pf(trades: Sequence[Trade]) -> float:
    """완료 거래의 양의 순손익 합을 절대 손실 합으로 나눈다."""
    wins = math.fsum(max(0.0, trade.net_pnl) for trade in trades)
    losses = math.fsum(max(0.0, -trade.net_pnl) for trade in trades)
    return wins / losses if losses else (math.inf if wins else 0.0)


def json_pf(value: float) -> float | str:
    """손실이 없는 양의 PF를 표준 JSON 문자열로 표현한다."""
    return "Infinity" if math.isinf(value) else value


def equity_metrics(values: Sequence[float], initial: float) -> dict[str, float]:
    """에쿼티 구간의 순수익률, 샤프 및 최대 낙폭을 반환한다."""
    return {
        "net_return": values[-1] / initial - 1.0 if values else 0.0,
        "sharpe": sharpe(values, initial),
        "mdd": max_drawdown(values, initial),
    }


def trade_metrics(trades: Sequence[Trade]) -> dict[str, int | float | str]:
    """완료 거래 수, 순손익 합 및 PF를 반환한다."""
    return {
        "completed_trades": len(trades),
        "net_pnl": math.fsum(trade.net_pnl for trade in trades),
        "net_pf": json_pf(net_pf(trades)),
    }


def yearly_summary(result: Simulation) -> dict[str, dict[str, int | float | str]]:
    """연도 시작 전일 에쿼티부터 연말까지의 성과와 해당 연도 완료 거래를 집계한다."""
    summary: dict[str, dict[str, int | float | str]] = {}
    initial = 1.0
    for year in sorted({day.year for day in result.equity}):
        values = [value for day, value in result.equity.items() if day.year == year]
        trades = [trade for trade in result.trades if trade.exit_day.year == year]
        summary[str(year)] = equity_metrics(values, initial) | trade_metrics(trades)
        initial = values[-1]
    return summary


def without_top_market(trades: Sequence[Trade]) -> tuple[str | None, list[Trade]]:
    """완료 순손익 최대 종목을 제외하며 동률은 고정 종목 순서를 따른다."""
    by_market = {
        market: math.fsum(trade.net_pnl for trade in trades if trade.market == market)
        for market in MARKETS if any(trade.market == market for trade in trades)
    }
    top = max(by_market, key=by_market.__getitem__) if by_market else None
    return top, [trade for trade in trades if trade.market != top]


def summarize(result: Simulation, cost: float) -> dict[str, object]:
    """비용별 포트폴리오, 종목, 연도, 에쿼티 및 체결 내역을 보고한다."""
    return {
        "one_way_cost": cost,
        "round_trip_cost": 2 * cost,
        **equity_metrics(list(result.equity.values()), 1.0),
        **trade_metrics(result.trades),
        "delayed_exits": result.delayed_exits,
        "cancelled_entries": result.cancelled_entries,
        "small_orders_skipped": result.small_orders_skipped,
        "open_positions_at_end": {
            market: dict(
                asdict(position), entry_day=position.entry_day.isoformat(),
                last_mark_day=position.last_mark_day.isoformat(),
                market_value=position.quantity * position.last_close,
            )
            for market, position in result.positions.items()
        },
        "by_market": {
            market: trade_metrics([trade for trade in result.trades if trade.market == market])
            for market in MARKETS
        },
        "by_year": yearly_summary(result),
        "daily_equity": {day.isoformat(): value for day, value in result.equity.items()},
        "trades": [
            dict(
                asdict(trade), entry_day=trade.entry_day.isoformat(),
                exit_day=trade.exit_day.isoformat(), exit_signal_day=trade.exit_signal_day.isoformat(),
            )
            for trade in result.trades
        ],
    }


def performance_gates(window: Window, base: Simulation, stress: Simulation) -> dict[str, object]:
    """고정된 성과 게이트와 최고 수익 종목 제외 결과를 계산한다."""
    base_metrics = equity_metrics(list(base.equity.values()), 1.0)
    stress_metrics = equity_metrics(list(stress.equity.values()), 1.0)
    top, remaining = without_top_market(base.trades)
    rest_pnl = math.fsum(trade.net_pnl for trade in remaining)
    rest_pf = net_pf(remaining)
    minimum_trades = 60 if window.name == "dev" else 30
    values: dict[str, object] = {
        "completed_trades": len(base.trades) >= minimum_trades,
        "base_sharpe": base_metrics["sharpe"] >= 0.85,
        "base_net_pf": net_pf(base.trades) >= 1.30,
        "stress_net_pf_and_return": net_pf(stress.trades) >= 1.15 and stress_metrics["net_return"] > 0,
        "base_mdd": base_metrics["mdd"] <= 0.25,
        "without_top_market": rest_pnl > 0 and rest_pf >= 1.10,
    }
    if window.name == "dev":
        annual = yearly_summary(base).get("2022")
        values["mdd_2022"] = annual is not None and float(annual["mdd"]) <= 0.15
    return {
        "passed": all(values.values()),
        "checks": values,
        "minimum_completed_trades": minimum_trades,
        "without_top_market": {"excluded_market": top, "net_pnl": rest_pnl, "net_pf": json_pf(rest_pf)},
    }


def evaluate(window: Window, prices: Prices) -> dict[str, object]:
    """데이터 적격성을 먼저 판정하고 두 비용 및 구간별 최종 결정을 반환한다."""
    ratios = coverage(window, prices)
    eligible = all(ratio >= 0.99 for ratio in ratios.values())
    report: dict[str, object] = {
        "window": window.name,
        "start_date": window.start.isoformat(),
        "end_date": window.end.isoformat(),
        "data_eligibility": {
            "passed": eligible,
            "threshold": 0.99,
            "coverage_by_market": ratios,
            "btc_eth_passed": min(ratios["KRW-BTC"], ratios["KRW-ETH"]) >= 0.99,
        },
    }
    if not eligible:
        return report | {"decision": "DATA_INELIGIBLE"}

    base = simulate(window, prices, BASE_COST)
    stress = simulate(window, prices, STRESS_COST)
    gates = performance_gates(window, base, stress)
    if window.name == "dev":
        decision = "PASS_OPEN_HOLDOUT" if gates["passed"] else "DROP_DEV"
    else:
        decision = "PASS_HOLDOUT" if gates["passed"] else "DROP_HOLDOUT"
    return report | {
        "decision": decision, "gates": gates,
        "base": summarize(base, BASE_COST), "stress": summarize(stress, STRESS_COST),
    }


def evaluate_from_cache(window: Window, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, object]:
    """선택한 구간의 종목 캐시만 열어 오프라인 평가한다."""
    prices: dict[str, list[Candle]] = {}
    for market in MARKETS:
        path = cache_path(cache_dir, market, window)
        try:
            prices[market] = read_cache(path, window)
        except FileNotFoundError:
            prices[market] = []
    return evaluate(window, prices)


def main(argv: Sequence[str] | None = None) -> int:
    """지정 구간의 판정과 평가 내용을 표준 출력에 JSON으로 기록한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    add_window_arguments(parser)
    args = parser.parse_args(argv)
    try:
        window = resolve_window(args.window, args.allow_holdout)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(evaluate_from_cache(window, args.cache_dir), indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

