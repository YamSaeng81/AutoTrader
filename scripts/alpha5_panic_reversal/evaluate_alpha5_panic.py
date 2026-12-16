"""Next Alpha #5 사전 등록 규칙에 따라 공개 일봉 캐시를 오프라인 평가한다."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

if __package__:
    from .collect_alpha5_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Candle, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )
else:
    from collect_alpha5_candles import (
        DAY, DEFAULT_CACHE_DIR, MARKETS, Candle, Window, add_window_arguments,
        cache_path, read_cache, resolve_window,
    )

BASE_COST = 0.0015
STRESS_COST = 0.0025
Prices = Mapping[str, Sequence[Candle]]


@dataclass(frozen=True)
class Indicators:
    """현재 관측 봉 마감까지 확정된 지표를 보관한다."""

    rsi2: float
    atr14: float
    sma5: float
    sma200: float
    close3: float


@dataclass
class Position:
    """진입 원금과 수량, 마감 기준 평가 상태를 보관한다."""

    entry_day: date
    entry_open: float
    allocation: float
    quantity: float
    entry_atr14: float
    entry_bar_index: int
    last_close: float
    last_mark_day: date


@dataclass(frozen=True)
class Trade:
    """완료 거래의 체결 정보와 비용 차감 후 원화 순손익을 보관한다."""

    market: str
    entry_day: date
    entry_open: float
    exit_signal_day: date
    exit_day: date
    exit_open: float
    exit_reason: str
    allocation: float
    net_pnl: float


@dataclass
class Simulation:
    """한 비용 시나리오의 포트폴리오 경로와 체결 내역을 보관한다."""

    equity: dict[date, float]
    trades: list[Trade]
    positions: dict[str, Position]
    delayed_exits: int
    cancelled_entries: int
    small_entries_skipped: int


def rsi2(changes: Sequence[float]) -> float:
    """최근 2봉 종가 변화량으로 단순 2기간 RSI를 계산한다."""
    if len(changes) != 2:
        raise ValueError("RSI2는 정확히 2개의 변화량이 필요합니다.")
    gain = statistics.fmean(max(d, 0.0) for d in changes)
    loss = statistics.fmean(max(-d, 0.0) for d in changes)
    if loss == 0:
        return 100.0
    if gain == 0:
        return 0.0
    return 100 - 100 / (1 + gain / loss)


def calculate_indicators(candles: Sequence[Candle]) -> dict[date, Indicators]:
    """200개 관측 봉 확보 이후 RSI2·ATR14·SMA5·SMA200 지표를 계산한다."""
    closes = [bar.trade_price for bar in candles]
    tr = [max(b.high_price-b.low_price, abs(b.high_price-a.trade_price),
              abs(b.low_price-a.trade_price)) for a, b in zip(candles, candles[1:])]
    return {candles[i].day: Indicators(
        rsi2([closes[i-1]-closes[i-2], closes[i]-closes[i-1]]),
        statistics.fmean(tr[i-14:i]), statistics.fmean(closes[i-4:i+1]),
        statistics.fmean(closes[i-199:i+1]), closes[i-3])
        for i in range(199, len(candles))}


def entry_signal(close: float, indicators: Indicators) -> bool:
    """RSI2<10, 3일 급락폭 2*ATR14 이상, 장기 붕괴 회피(0.8*SMA200 초과) 진입 조건을 판정한다."""
    return (indicators.rsi2 < 10 and indicators.atr14 > 0
            and close <= indicators.close3 - 2*indicators.atr14
            and close > 0.80*indicators.sma200)


def exit_reason(close: float, position: Position, indicators: Indicators, bars_held: int) -> str | None:
    """진입 다음 봉부터 평균회귀(SMA5)·손절(2.5*ATR14)·시간청산(5봉) 조건을 순서대로 판정한다."""
    if bars_held < 1:
        return None
    if close >= indicators.sma5:
        return "MEAN_REVERT"
    if close <= position.entry_open - 2.5*position.entry_atr14:
        return "STOP_LOSS"
    if bars_held >= 5:
        return "TIME_STOP"
    return None


def simulate(window: Window, prices: Prices, cost: float) -> Simulation:
    """시가 청산·진입 후 종가 평가·신호 생성 순서로 거래를 재현한다."""
    candles = {market: {bar.day: bar for bar in prices.get(market, ())} for market in MARKETS}
    indicators = {
        market: calculate_indicators([bars[day] for day in sorted(bars) if window.fetch_start <= day <= window.end])
        for market, bars in candles.items()
    }
    indices = {m: {d: i for i, d in enumerate(sorted(bars))} for m, bars in candles.items()}
    result = Simulation({}, [], {}, 0, 0, 0)
    positions = result.positions
    exits: dict[str, tuple[date, str]] = {}
    entries: dict[str, Indicators] = {}
    cash = equity = 1.0
    day = window.start
    while day <= window.end:
        for market, (signal_day, reason) in list(exits.items()):
            candle = candles[market].get(day)
            if candle is None:
                continue
            position = positions.pop(market)
            proceeds = position.quantity * candle.opening_price * (1.0 - cost)
            cash += proceeds
            result.trades.append(Trade(
                market, position.entry_day, position.entry_open, signal_day, day,
                candle.opening_price, reason, position.allocation, proceeds - position.allocation,
            ))
            result.delayed_exits += int(day > signal_day + DAY)
            del exits[market]

        for market in MARKETS:
            if market not in entries:
                continue
            indicator = entries[market]
            candle = candles[market].get(day)
            if candle is None:
                result.cancelled_entries += 1
                continue
            if len(positions) >= 5:
                result.small_entries_skipped += 1
                continue
            allocation = min(equity * 0.20, cash)
            if allocation < equity * 0.05:
                result.small_entries_skipped += 1
                continue
            cash -= allocation
            positions[market] = Position(
                day, candle.opening_price, allocation,
                allocation * (1.0 - cost) / candle.opening_price,
                indicator.atr14, indices[market][day], candle.trade_price, day,
            )

        for market, position in positions.items():
            candle = candles[market].get(day)
            if candle is not None:
                # 결측일에는 주문과 지표에 사용할 봉을 만들지 않고 평가 가격만 유지한다.
                position.last_close = candle.trade_price
                position.last_mark_day = day
        equity = cash + sum(position.quantity * position.last_close for position in positions.values())
        result.equity[day] = equity

        entries = {}
        if day < window.end:
            for market in MARKETS:
                indicator = indicators[market].get(day)
                if indicator is None:
                    continue
                close = candles[market][day].trade_price
                position = positions.get(market)
                if position is not None:
                    if day > position.entry_day and market not in exits:
                        reason = exit_reason(close, position, indicator, indices[market][day] - position.entry_bar_index)
                        if reason:
                            exits[market] = (day, reason)
                elif entry_signal(close, indicator):
                    entries[market] = indicator
        day += DAY
    return result


def coverage(window: Window, prices: Prices) -> dict[str, float]:
    """종목별 평가 구간 최초 관측일부터 종료일까지 유효 봉 비율을 계산한다."""
    ratios: dict[str, float] = {}
    for market in MARKETS:
        days = {bar.day for bar in prices.get(market, ()) if window.start <= bar.day <= window.end}
        ratios[market] = len(days) / ((window.end - min(days)).days + 1) if days else 0.0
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
        "small_entries_skipped": result.small_entries_skipped,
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
        "base_sharpe": base_metrics["sharpe"] >= 0.80,
        "base_net_pf": net_pf(base.trades) >= 1.30,
        "stress_net_pf_and_return": net_pf(stress.trades) >= 1.15 and stress_metrics["net_return"] > 0,
        "base_mdd": base_metrics["mdd"] <= 0.25,
        "without_top_market": rest_pnl > 0 and rest_pf >= 1.10,
    }
    if window.name == "dev":
        annual = yearly_summary(base).get("2022")
        values["mdd_2022"] = annual is not None and float(annual["mdd"]) <= 0.20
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

