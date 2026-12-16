"""고정 Python 전략에서 Java 교차 검증용 신호와 EMA 창 오차를 추출한다."""
from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

if __package__:
    from .evaluate_alpha6_h4 import (
        calculate_indicators, entry_signal, target_weight, exit_reason, simulate,
        resolve_window, cache_path, read_cache, MARKETS, DEFAULT_CACHE_DIR,
        DAY, Candle, Window, Prices, Indicators,
    )
else:
    from evaluate_alpha6_h4 import (
        calculate_indicators, entry_signal, target_weight, exit_reason, simulate,
        resolve_window, cache_path, read_cache, MARKETS, DEFAULT_CACHE_DIR,
        DAY, Candle, Window, Prices, Indicators,
    )


def build_case(market: str, day: datetime, series: Sequence[Candle], indicator: Indicators,
               warmup_bars: int, action: str, btc_bull: bool,
               execution_day: datetime | None = None, highest_close: float | None = None) -> dict[str, Any]:
    """신호 봉까지의 입력 창과 전체·창 EMA 및 기대 신호 일치 여부를 직렬화한다."""
    history = [bar for bar in series if bar.day <= day]
    recent = history[-warmup_bars:]
    windowed = calculate_indicators(recent)[day]
    close = history[-1].trade_price
    difference = abs(windowed.ema180-indicator.ema180)/indicator.ema180
    if highest_close is not None:
        windowed_action = exit_reason(close, highest_close, windowed) or "HOLD"
    else:
        windowed_action = "BUY" if entry_signal(close, windowed, btc_bull) else "HOLD"
    return dict(market=market, bar_day=day.isoformat(), close=close,
                full_history_ema180=indicator.ema180, windowed_ema180=windowed.ema180,
                ema_rel_diff=difference, hh48_prev=indicator.hh48_prev, ll24_prev=indicator.ll24_prev,
                atr12=indicator.atr12, atr24=indicator.atr24, atr72=indicator.atr72,
                target_weight=target_weight(close, indicator.atr24), expected_action=action,
                windowed_expected_action=windowed_action,
                action_matches_full_history=(windowed_action == action),
                btc_bull=btc_bull, highest_close_since_entry=highest_close,
                execution_day=execution_day.isoformat() if execution_day else None,
                input_summary=dict(full_history_bars=len(history), window_bars=len(recent),
                                   window_start=recent[0].day.isoformat(), window_end=day.isoformat()),
                input_candles=[dict(bar_day=b.day.isoformat(), opening_price=b.opening_price,
                                    high_price=b.high_price, low_price=b.low_price, trade_price=b.trade_price) for b in recent])


def extract_parity_cases(window: Window, prices: Prices, warmup_bars: int = 900) -> dict[str, Any]:
    """실제 체결의 신호 봉과 최초 BTC 차단 시점을 고정 순서로 추출한다."""
    if warmup_bars < 185:
        raise ValueError("워밍업 창은 최소 185봉이어야 합니다.")
    series = {m: sorted({b.day: b for b in prices.get(m, ()) if window.fetch_start <= b.day <= window.end}.values(), key=lambda b: b.day) for m in MARKETS}
    bars = {m: {b.day: b for b in values} for m, values in series.items()}
    indicators = {m: calculate_indicators(values) for m, values in series.items()}
    result = simulate(window, series, 0.0015)
    cases: dict[str, Any] = dict(buy=None, btc_bear_block=None, ll24_exit=None, chandelier_exit=None)

    def bull_at(day: datetime) -> bool:
        """당봉 BTC 관측과 자격을 모두 갖춘 상승 레짐만 인정한다."""
        item = indicators[MARKETS[0]].get(day)
        candle = bars[MARKETS[0]].get(day)
        return item is not None and candle is not None and candle.trade_price > item.ema180

    entries = [(t.entry_day, t.market) for t in result.trades]
    entries.extend((p.entry_day, m) for m, p in result.positions.items())
    if entries:
        entry_day, market = min(entries, key=lambda pair: (pair[0], MARKETS.index(pair[1])))
        day = entry_day-DAY
        item = indicators[market][day]
        if not entry_signal(bars[market][day].trade_price, item, bull_at(day)):
            raise ValueError("실제 진입의 신호 봉 검증에 실패했습니다.")
        cases["buy"] = build_case(market, day, series[market], item, warmup_bars, "BUY", bull_at(day), entry_day)
    for reason, key in (("LL24", "ll24_exit"), ("CHANDELIER", "chandelier_exit")):
        trades = [t for t in result.trades if t.exit_reason == reason]
        if not trades:
            continue
        trade = min(trades, key=lambda t: (t.exit_signal_day, MARKETS.index(t.market)))
        day, market = trade.exit_signal_day, trade.market
        highest = max(b.trade_price for b in series[market] if trade.entry_day <= b.day <= day)
        item = indicators[market][day]
        if exit_reason(bars[market][day].trade_price, highest, item) != reason:
            raise ValueError("실제 청산의 신호 봉 검증에 실패했습니다.")
        cases[key] = build_case(market, day, series[market], item, warmup_bars, reason, bull_at(day), trade.exit_day, highest)
    days = sorted({d for values in indicators.values() for d in values if window.start <= d < window.end})
    for day in days:
        if bull_at(day):
            continue
        for market in MARKETS:
            item = indicators[market].get(day)
            if item is not None and entry_signal(bars[market][day].trade_price, item, True):
                cases["btc_bear_block"] = build_case(market, day, series[market], item, warmup_bars, "HOLD", False)
                break
        if cases["btc_bear_block"] is not None:
            break
    differences = [case["ema_rel_diff"] for case in cases.values() if case is not None]
    return dict(window=window.name, warmup_bars=warmup_bars, cases=cases,
                max_ema_rel_diff=max(differences) if differences else None,
                max_ema_rel_diff_scope="extracted scenario signal bars only",
                note="Python 기대값 추출 결과이며 Java 실행 결과와의 일치 판정은 별도입니다.")


def main(argv: Sequence[str] | None = None) -> int:
    """홀드아웃 명시 개방을 확인하고 로컬 캐시 검증 예를 JSON 출력한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--allow-holdout", action="store_true")
    parser.add_argument("--warmup-bars", type=int, default=900)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    args = parser.parse_args(argv)
    try:
        window = resolve_window(args.window, args.allow_holdout)
        if args.warmup_bars < 185:
            raise ValueError("워밍업 창은 최소 185봉이어야 합니다.")
    except ValueError as error:
        parser.error(str(error))
    prices = {m: read_cache(cache_path(args.cache_dir, m, window), window) for m in MARKETS}
    print(json.dumps(extract_parity_cases(window, prices, args.warmup_bars), indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
