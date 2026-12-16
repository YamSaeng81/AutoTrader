"""Next Alpha #9 사전 등록 규칙에 따라 공개 H4 캐시를 오프라인 평가한다."""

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
    from .collect_alpha9_h4_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Candle, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )
else:
    from collect_alpha9_h4_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Candle, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )

BASE_COST = 0.0015
STRESS_COST = 0.0025
Prices = Mapping[str, Sequence[Candle]]


@dataclass(frozen=True)
class Indicators:
    """닫힌 관측봉의 EMA와 상대강도 지표를 보관한다."""
    ema120: float
    ret84: float
    ret168: float
    atr42: float


@dataclass
class Position:
    """현재 가중평균 잔여 원가와 한 보유 주기의 누적 현금흐름을 보관한다."""
    entry_day: datetime
    entry_open: float
    quantity: float
    remaining_basis: float
    total_cost_basis: float
    total_proceeds: float
    realized_pnl: float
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
    delayed_rebalances: int
    cancelled_entries: int
    small_orders_skipped: int


@dataclass(frozen=True)
class Order:
    """신호 시점에 고정한 방향·목표금액·에쿼티를 보관한다."""
    side: str
    value: float
    equity: float
    signal_day: datetime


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
    """170번째 관측봉부터 84·168봉 수익률과 단순 ATR42를 계산한다."""
    closes = [b.trade_price for b in candles]
    emas = ema120(closes)
    tr = [max(b.high_price-b.low_price, abs(b.high_price-a.trade_price), abs(b.low_price-a.trade_price)) for a, b in zip(candles, candles[1:])]
    result: dict[datetime, Indicators] = {}
    for i in range(169, len(candles)):
        ema = emas[i]
        assert ema is not None
        atr = statistics.fmean(tr[i-42:i])
        result[candles[i].day] = Indicators(ema, closes[i]/closes[i-84]-1, closes[i]/closes[i-168]-1, atr)
    return result


def cap_weights(weights: Mapping[str, float]) -> dict[str, float]:
    """합계 75%를 초과하는 원시 비중을 비례 축소한다."""
    scale = max(sum(weights.values())/0.75, 1.0)
    return {m: weights.get(m, 0.0)/scale for m in MARKETS}


def is_rebalance_time(day: datetime) -> bool:
    """월요일과 목요일의 UTC 20시 슬롯에만 리밸런싱을 허용한다."""
    return day.weekday() in (0, 3) and day.hour == 20


def target_weights(day: datetime, bars: Mapping[str, Mapping[datetime, Candle]], indicators: Mapping[str, Mapping[datetime, Indicators]]) -> dict[str, float]:
    """BTC·ETH 동시 상승 레짐에서 두 기간 모멘텀이 양수인 전 종목에 배분한다."""
    weights = dict.fromkeys(MARKETS, 0.0)
    if not is_rebalance_time(day):
        return weights
    for market in MARKETS[:2]:
        item = indicators[market].get(day)
        candle = bars[market].get(day)
        if item is None or candle is None or candle.trade_price <= item.ema120:
            return weights
    for market in MARKETS:
        item = indicators[market].get(day)
        candle = bars[market].get(day)
        if item is not None and candle is not None and candle.trade_price > item.ema120 and item.ret84 > 0 and item.ret168 > 0 and item.atr42 > 0:
            weights[market] = min(0.008/max(item.atr42/candle.trade_price*math.sqrt(6), 0.012), 0.25)
    return cap_weights(weights)

def needs_rebalance(target: float, current: float, held: bool) -> bool:
    """기존 선정 종목에는 5%p 미만 데드밴드를 적용한다."""
    if target == 0:
        return held
    return not held or abs(target-current) >= 0.05


def buy_position(position: Position | None, day: datetime, opening: float, spend: float, cost: float) -> Position:
    """매수 비용을 원가에 포함해 잔여 가중평균 취득원가를 갱신한다."""
    if position is None:
        position = Position(day, opening, 0, 0, 0, 0, 0, opening, day)
    position.quantity += spend*(1-cost)/opening
    position.remaining_basis += spend
    position.total_cost_basis += spend
    return position


def sell_position(position: Position, quantity: float, opening: float, cost: float) -> float:
    """부분 매도에 가중평균 원가를 배분하고 누적 순매도대금을 기록한다."""
    quantity = min(quantity, position.quantity)
    basis = position.remaining_basis*(quantity/position.quantity)
    proceeds = quantity*opening*(1-cost)
    position.quantity -= quantity
    position.remaining_basis -= basis
    position.total_proceeds += proceeds
    position.realized_pnl += proceeds-basis
    return proceeds


def simulate(window: Window, prices: Prices, cost: float) -> Simulation:
    """20시 목표 주문을 다음 시가부터 매도 우선으로 체결하고 일별 평가한다."""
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
            if order is None or order.side != "sell" or day not in bars[market]:
                continue
            position = positions[market]
            opening = bars[market][day].opening_price
            quantity = position.quantity if order.value == 0 else max(position.quantity-order.value/opening, 0)
            if quantity > 0:
                cash += sell_position(position, quantity, opening, cost)
                if position.quantity == 0:
                    result.trades.append(Trade(market, position.entry_day, position.entry_open, order.signal_day, day, opening, "ROTATION", position.total_cost_basis, position.total_proceeds-position.total_cost_basis))
                    del positions[market]
            result.delayed_rebalances += int(day > order.signal_day+DAY)
            del orders[market]
        for market in MARKETS:
            order = orders.get(market)
            if order is None or order.side != "buy":
                continue
            candle = bars[market].get(day)
            if candle is None:
                result.cancelled_entries += 1
            else:
                position = positions.get(market)
                current = position.quantity*candle.opening_price if position else 0.0
                spend = min(max(order.value-current, 0), cash)
                if spend < order.equity*0.03:
                    result.small_orders_skipped += 1
                else:
                    cash -= spend
                    positions[market] = buy_position(position, day, candle.opening_price, spend, cost)
            del orders[market]
        for market, position in positions.items():
            candle = bars[market].get(day)
            if candle is not None:
                position.last_close = candle.trade_price
                position.last_mark_day = day
        equity = cash+sum(p.quantity*p.last_close for p in positions.values())
        if any(day in series for series in bars.values()):
            result.equity[day.date()] = equity
        if is_rebalance_time(day) and day < window.end:
            weights = target_weights(day, bars, indicators)
            for market in MARKETS:
                weight = weights[market]
                if market in orders:
                    if weight == 0:
                        old = orders[market]
                        orders[market] = Order("sell", 0, old.equity, old.signal_day)
                    continue
                position = positions.get(market)
                current = position.quantity*position.last_close/equity if position else 0.0
                if needs_rebalance(weight, current, position is not None):
                    orders[market] = Order("sell" if weight < current else "buy", equity*weight, equity, day)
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
        "delayed_rebalances": result.delayed_rebalances,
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
    minimum_trades = 50 if window.name == "dev" else 25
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

