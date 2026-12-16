"""Next Alpha #6 공유 자본 vs PAPER 4세션 독립 자본 비교 도구의 합성 단위 테스트."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from pathlib import Path

from scripts.alpha6_h4_trend.collect_alpha6_h4_candles import DAY, MARKETS, Candle, Window
from scripts.alpha6_h4_trend.compare_capital_models import (
    compare_capital_models,
    simulate_independent_sessions,
)


def _build_synthetic_prices(total_bars: int = 260) -> tuple[Window, dict[str, list[Candle]]]:
    """워밍업 이후 추세 상승·돌파·변동성 확장·하락 청산이 1회 이상 발생하는 합성 H4 데이터를 생성한다."""
    fetch_start = datetime(2024, 1, 1, 0, 0, tzinfo=timezone.utc)
    start = fetch_start + 190 * DAY
    end = fetch_start + (total_bars - 1) * DAY
    window = Window("dev", fetch_start, start, end)

    prices: dict[str, list[Candle]] = {}
    for idx, market in enumerate(MARKETS):
        bars: list[Candle] = []
        base = 100.0 * (idx + 1)
        for i in range(total_bars):
            day = fetch_start + i * DAY
            if i < 195:
                close = base * (1.0 + 0.0005 * i)
                spread = close * 0.004
            elif i < 225:
                step = i - 194
                close = base * (1.10 + 0.015 * step)
                spread = close * 0.025
            else:
                step = i - 224
                close = base * (1.55 - 0.02 * step)
                spread = close * 0.02
            bars.append(Candle(
                day=day,
                opening_price=close * 0.999,
                high_price=close + spread,
                low_price=max(1.0, close - spread),
                trade_price=close,
            ))
        prices[market] = bars
    return window, prices


def test_independent_sessions_preserve_trade_count_and_scale_down_exposure() -> None:
    """독립 4세션 모델은 공유 모델과 거래 신호 구조를 보존하면서 합산 수익·MDD가 축소 스케일로 나타난다."""
    window, prices = _build_synthetic_prices()
    report = compare_capital_models(window, prices, cost=0.0015)

    shared = report["shared_portfolio"]
    indep = report["independent_4sessions_combined"]

    assert shared["completed_trades"] >= 4
    assert indep["completed_trades"] == shared["completed_trades"]
    assert abs(indep["net_return"]) < abs(shared["net_return"])
    assert indep["mdd"] <= shared["mdd"] + 1e-9
    for market in MARKETS:
        assert market in report["independent_per_session"]
        assert report["independent_per_session"][market]["completed_trades"] >= 1


def test_independent_sessions_isolate_cash_per_market() -> None:
    """한 종목의 진입이 다른 종목 독립 세션의 현금(0.25)에 전혀 영향을 주지 않는다."""
    window, prices = _build_synthetic_prices()
    # BTC만 정상 추세, 나머지 3종목은 하락 추세로 진입 불가하게 구성
    flat_prices = {MARKETS[0]: prices[MARKETS[0]]}
    for market in MARKETS[1:]:
        flat_prices[market] = [
            Candle(b.day, 100.0, 100.5, 99.5, 100.0)
            for b in prices[market]
        ]

    combined, per_session = simulate_independent_sessions(window, flat_prices, cost=0.0015, per_session_capital=0.25)
    assert len(per_session[MARKETS[0]].trades) >= 1
    for other in MARKETS[1:]:
        assert len(per_session[other].trades) == 0
        assert per_session[other].cash == 0.25
    assert combined.equity


def test_source_has_korean_docstrings_and_type_hints() -> None:
    """신규 모듈의 모든 함수에 타입 힌트와 한국어 Docstring이 포함되어 있고 깨짐이 없다."""
    path = Path(__file__).with_name("compare_capital_models.py")
    text = path.read_text(encoding="utf-8")
    assert "\ufffd" not in text
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            assert ast.get_docstring(node), f"{node.name} docstring 누락"
            assert node.returns is not None, f"{node.name} 반환 타입 힌트 누락"
