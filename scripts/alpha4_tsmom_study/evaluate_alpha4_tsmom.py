"""동결된 Alpha #4 규칙을 네트워크 없이 평가한다."""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

if __package__:
    from .collect_alpha4_candles import DAY, MARKETS, Candle, Window, DEFAULT_CACHE_DIR, add_window_arguments, cache_path, read_cache, resolve_window
else:
    from collect_alpha4_candles import DAY, MARKETS, Candle, Window, DEFAULT_CACHE_DIR, add_window_arguments, cache_path, read_cache, resolve_window

BASE_COST = 0.0015
STRESS_COST = 0.0025
Prices = Mapping[str, Sequence[Candle]]


@dataclass(frozen=True)
class Indicator:
    """관측된 닫힌 봉만으로 계산한 점수와 변동성을 보관한다."""
    score: float
    vol20: float


@dataclass
class Simulation:
    """비용별 에쿼티, 주문, 종목 현금흐름과 결측 집계를 보관한다."""
    equity: dict[date, float] = field(default_factory=dict)
    trades: list[dict[str, object]] = field(default_factory=list)
    quantities: dict[str, float] = field(default_factory=lambda: dict.fromkeys(MARKETS, 0.0))
    net_pnl: dict[str, float] = field(default_factory=lambda: dict.fromkeys(MARKETS, 0.0))
    delayed_exits: int = 0
    cancelled_entries: int = 0
    small_entries_skipped: int = 0
    normalized_notional: float = 0.0


def calculate_indicators(bars: Sequence[Candle]) -> dict[date, Indicator]:
    """121개 관측 봉 이후 다중 모멘텀과 표본 일간 변동성을 계산한다."""
    closes = [bar.trade_price for bar in bars]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    return {bars[i].day: Indicator(sum(closes[i] > closes[i-k] for k in (20, 60, 120)) / 3,
                                  statistics.stdev(returns[i-20:i])) for i in range(120, len(bars))}


def target_weights(day: date, indicators: Mapping[str, Mapping[date, Indicator]], bull: Mapping[date, bool]) -> dict[str, float]:
    """BTC 레짐, 변동성 하한과 종목·총합 상한을 적용한다."""
    weights = dict.fromkeys(MARKETS, 0.0)
    if day not in bull:
        return weights
    for market in MARKETS:
        item = indicators[market].get(day)
        if item is None:
            continue
        multiplier = 1.0 if bull[day] else (0.5 if market == MARKETS[0] and item.score == 1.0 else 0.0)
        weights[market] = min(0.35, multiplier * item.score * (0.15 / math.sqrt(365)) * 0.50 / max(item.vol20, 0.01))
    total = sum(weights.values())
    return {market: weight / max(total, 1.0) for market, weight in weights.items()}


def needs_rebalance(target: float, current: float, quantity: float) -> bool:
    """영 비중 청산은 항상 허용하고 양의 비중에는 3%p 데드밴드를 적용한다."""
    return quantity > 0 if target == 0 else abs(target - current) >= 0.03


def simulate(window: Window, prices: Prices, cost: float) -> Simulation:
    """전일 종가 주문을 다음 시가에 매도 우선 체결하고 종가로 평가한다."""
    series = {m: sorted((b for b in prices.get(m, ()) if window.fetch_start <= b.day <= window.end), key=lambda b: b.day) for m in MARKETS}
    bars = {m: {b.day: b for b in series[m]} for m in MARKETS}
    indicators = {m: calculate_indicators(series[m]) for m in MARKETS}
    btc = series[MARKETS[0]]
    bull = {btc[i].day: btc[i].trade_price > statistics.fmean(b.trade_price for b in btc[i-199:i+1]) for i in range(199, len(btc))}
    result = Simulation()
    qty = result.quantities
    marks = dict.fromkeys(MARKETS, 0.0)
    flows = dict.fromkeys(MARKETS, 0.0)
    # 주문에는 신호일 에쿼티로 고정된 목표 금액을 저장한다.
    orders: dict[str, tuple[float, date]] = {}
    cash = equity = signal_equity = 1.0
    day = window.start
    while day <= window.end:
        starting_equity = equity
        available = {m: order for m, order in orders.items() if day in bars[m]}
        for market, (value, signal_day) in list(orders.items()):
            if day not in bars[market] and value > 0:
                result.cancelled_entries += int(value > qty[market] * marks[market])
                del orders[market]
        for market in MARKETS:
            if market not in available:
                continue
            value, signal_day = available[market]
            opening = bars[market][day].opening_price
            sell_qty = max(qty[market] - value / opening, 0.0)
            if sell_qty > 0:
                notional = sell_qty * opening
                proceeds = notional * (1-cost)
                qty[market] -= sell_qty
                cash += proceeds
                flows[market] += proceeds
                result.normalized_notional += notional / starting_equity
                result.trades.append(dict(market=market, side="sell", day=day.isoformat(), signal_day=signal_day.isoformat(), price=opening, notional=notional, fee=notional*cost))
                result.delayed_exits += int(value == 0 and day > signal_day + DAY)
        for market in MARKETS:
            if market not in available:
                continue
            value, signal_day = available[market]
            opening = bars[market][day].opening_price
            spend = min(max(value - qty[market]*opening, 0.0), cash)
            if spend > 0:
                if spend < signal_equity * 0.01:
                    result.small_entries_skipped += 1
                else:
                    cash -= spend
                    flows[market] -= spend
                    qty[market] += spend * (1-cost) / opening
                    result.normalized_notional += spend / starting_equity
                    result.trades.append(dict(market=market, side="buy", day=day.isoformat(), signal_day=signal_day.isoformat(), price=opening, notional=spend, fee=spend*cost))
            del orders[market]
        for market in MARKETS:
            if day in bars[market]:
                marks[market] = bars[market][day].trade_price
        equity = cash + sum(qty[m]*marks[m] for m in MARKETS)
        result.equity[day] = equity
        if day < window.end:
            weights = target_weights(day, indicators, bull)
            for market in MARKETS:
                if market in orders or day not in bars[market]:
                    continue
                if needs_rebalance(weights[market], qty[market]*marks[market]/equity, qty[market]):
                    orders[market] = (equity*weights[market], day)
            signal_equity = equity
        day += DAY
    result.net_pnl = {m: flows[m] + qty[m]*marks[m] for m in MARKETS}
    return result


def max_drawdown(values: Sequence[float], initial: float = 1.0) -> float:
    """구간 직전 에쿼티를 초기 고점으로 최대 낙폭을 계산한다."""
    peak, worst = initial, 0.0
    for value in values:
        peak = max(peak, value)
        worst = max(worst, 1-value/peak)
    return worst


def equity_metrics(values: Sequence[float], initial: float = 1.0) -> dict[str, float]:
    """일별 수익률 PF, 연 365일 샤프와 순수익·낙폭을 계산한다."""
    returns = [b/a-1 for a, b in zip([initial, *values], values)]
    sd = statistics.stdev(returns) if len(returns) > 1 else 0.0
    gains = sum(max(r, 0) for r in returns)
    losses = sum(max(-r, 0) for r in returns)
    return dict(net_return=values[-1]/initial-1 if values else 0.0,
                sharpe=math.sqrt(365)*statistics.fmean(returns)/sd if sd else 0.0,
                daily_pf=gains/losses if losses else (math.inf if gains else 0.0),
                mdd=max_drawdown(values, initial))


def yearly_summary(result: Simulation) -> dict[str, dict[str, float]]:
    """각 연도 직전 종가부터 독립된 연도 성과를 계산한다."""
    summary: dict[str, dict[str, float]] = {}
    initial = 1.0
    for year in sorted({d.year for d in result.equity}):
        values = [v for d, v in result.equity.items() if d.year == year]
        summary[str(year)] = equity_metrics(values, initial)
        initial = values[-1]
    return summary


def turnover(result: Simulation) -> float:
    """매일 거래대금/당일시작 에쿼티 합의 절반을 연환산한다."""
    return 0.5 * result.normalized_notional / (len(result.equity)/365) if result.equity else 0.0


def performance_gates(window: Window, base: Simulation, stress: Simulation) -> dict[str, object]:
    """동결된 일곱 게이트와 최고 기여 종목 제외 순손익을 판정한다."""
    b = equity_metrics(list(base.equity.values()))
    s = equity_metrics(list(stress.equity.values()))
    top = max(MARKETS, key=lambda m: base.net_pnl[m])
    remaining = sum(base.net_pnl[m] for m in MARKETS if m != top)
    annual = yearly_summary(base).get("2022")
    checks = dict(events_and_turnover=len(base.trades) >= (40 if window.name == "dev" else 20) and turnover(base) <= 12,
                  base_sharpe=b["sharpe"] >= 0.85,
                  base_pf_and_return=b["daily_pf"] >= 1.15 and b["net_return"] > 0,
                  stress_sharpe_and_return=s["sharpe"] >= 0.70 and s["net_return"] > 0,
                  base_mdd=b["mdd"] <= 0.25,
                  without_top_market=remaining > 0,
                  mdd_2022=window.name != "dev" or (annual is not None and annual["mdd"] <= 0.15))
    return dict(passed=all(checks.values()), checks=checks, excluded_market=top, remaining_net_pnl=remaining, mdd_2022_applicable=window.name == "dev")


def coverage(window: Window, prices: Prices) -> dict[str, float]:
    """거래 구간 최초 관측일부터 종료일까지 달력 대비 커버리지를 구한다."""
    ratios: dict[str, float] = {}
    for market in MARKETS:
        days = {b.day for b in prices.get(market, ()) if window.start <= b.day <= window.end}
        ratios[market] = len(days)/((window.end-min(days)).days+1) if days else 0.0
    return ratios


def summarize(result: Simulation, cost: float) -> dict[str, object]:
    """비용, 종목별 MTM 포함 손익, 연도 및 체결 근거를 반환한다."""
    return dict(one_way_cost=cost, **equity_metrics(list(result.equity.values())),
                events=len(result.trades), annualized_one_way_turnover=turnover(result),
                turnover_definition="0.5 * sum(daily_notional / starting_equity) / (calendar_days / 365)",
                by_market={m: dict(net_pnl=result.net_pnl[m], quantity=result.quantities[m]) for m in MARKETS},
                by_year=yearly_summary(result), delayed_exits=result.delayed_exits,
                cancelled_entries=result.cancelled_entries, small_entries_skipped=result.small_entries_skipped,
                daily_equity={d.isoformat(): v for d, v in result.equity.items()}, trades=result.trades)


def evaluate(window: Window, prices: Prices) -> dict[str, object]:
    """데이터 적격성 선행 판정 후 기본·스트레스 비용의 최종 결정을 반환한다."""
    ratios = coverage(window, prices)
    eligible = all(v >= 0.99 for v in ratios.values())
    report: dict[str, object] = dict(window=window.name, data_eligibility=dict(passed=eligible, coverage_by_market=ratios, btc_eth_passed=all(ratios[m] >= 0.99 for m in MARKETS[:2])))
    if not eligible:
        return report | dict(decision="DATA_INELIGIBLE")
    base, stress = simulate(window, prices, BASE_COST), simulate(window, prices, STRESS_COST)
    gates = performance_gates(window, base, stress)
    decision = ("PASS_OPEN_HOLDOUT" if gates["passed"] else "DROP_DEV") if window.name == "dev" else ("PASS_HOLDOUT" if gates["passed"] else "DROP_HOLDOUT")
    return report | dict(decision=decision, gates=gates, base=summarize(base, BASE_COST), stress=summarize(stress, STRESS_COST))


def evaluate_from_cache(window: Window, cache_dir: Path = DEFAULT_CACHE_DIR) -> dict[str, object]:
    """선택한 구간 캐시만 읽고 네트워크 없이 평가한다."""
    prices: dict[str, list[Candle]] = {}
    for market in MARKETS:
        path = cache_path(cache_dir, market, window)
        prices[market] = read_cache(path, window) if path.exists() else []
    return evaluate(window, prices)


def json_safe(value: object) -> object:
    """무한 PF를 표준 JSON에서 읽을 수 있는 문자열로 변환한다."""
    if isinstance(value, float) and math.isinf(value):
        return "Infinity"
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    return value


def main(argv: Sequence[str] | None = None) -> int:
    """홀드아웃 잠금을 확인하고 오프라인 결과를 JSON 표준 출력한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    add_window_arguments(parser)
    args = parser.parse_args(argv)
    try:
        window = resolve_window(args.window, args.allow_holdout)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(json_safe(evaluate_from_cache(window, args.cache_dir)), indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
