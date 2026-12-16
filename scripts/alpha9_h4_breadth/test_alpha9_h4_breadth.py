"""외부 통신 없이 상대강도 로테이션과 회계를 합성 검증한다."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from datetime import datetime, date, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
import collect_alpha9_h4_candles as c
import evaluate_alpha9_h4_breadth as e

START = datetime(2021, 1, 4, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def no_network() -> Iterator[None]:
    """실제 네트워크 호출을 금지한다."""
    with patch.object(c, "urlopen", side_effect=AssertionError("통신 금지")):
        yield


def bar(day: datetime, close: float = 100, opening: float = 100) -> c.Candle:
    """유효한 합성 H4 봉을 생성한다."""
    return c.Candle(day, opening, max(close, opening), min(close, opening), close)


def test_ema_and_qualification() -> None:
    """EMA 시드·재귀식과 125번째 봉 자격을 검증한다."""
    values = [float(i+1) for i in range(170)]
    ema = e.ema120(values)
    assert ema[118] is None and ema[119] == 60.5
    assert ema[120] == pytest.approx(60.5+2/121*(121-60.5))
    bars = [bar(START+i*c.DAY, value, value) for i, value in enumerate(values)]
    assert not e.calculate_indicators(bars[:169])
    item = e.calculate_indicators(bars)[bars[-1].day]
    assert item.ret84 == pytest.approx(170/86-1)
    assert item.atr42 == 1
    assert item.ret168 == pytest.approx(170/2-1)


def test_proportional_cap() -> None:
    """총 비중 초과 시 상대 비중 보존과 80% 상한을 검증한다."""
    weights = e.cap_weights({c.MARKETS[0]: 0.8, c.MARKETS[1]: 0.4})
    assert sum(weights.values()) == pytest.approx(0.75)
    assert weights[c.MARKETS[0]] == pytest.approx(2*weights[c.MARKETS[1]])


@pytest.mark.parametrize("weekday", list(range(7)))
def test_weekly_schedule(weekday: int) -> None:
    """월·목 20시만 허용하고 다른 요일과 시각을 차단한다."""
    day = START+weekday*6*c.DAY+5*c.DAY
    assert e.is_rebalance_time(day) == (weekday in (0, 3))
    assert not e.is_rebalance_time(day-c.DAY)


@pytest.mark.parametrize("blocked", [None, "KRW-BTC", "KRW-ETH"])
def test_dual_breadth(blocked: str | None) -> None:
    """두 대장 종목 모두 상승해야 여섯 종목에 75%를 배분한다."""
    day = START+5*c.DAY
    bars = {m: {day: c.Candle(day, 110, 110, 110, 110)} for m in c.MARKETS}
    items = {m: {day: e.Indicators(100, 0.1, 0.2, 1)} for m in c.MARKETS}
    if blocked:
        bars[blocked] = {}
    weights = e.target_weights(day, bars, items)
    assert sum(weights.values()) == pytest.approx(0 if blocked else 0.75)
    if not blocked:
        assert list(weights.values()) == pytest.approx([0.125]*6)


def test_momentum_boundaries() -> None:
    """두 수익률 모두 양수이고 ATR 양수일 때만 개별 종목을 선정한다."""
    day = START+5*c.DAY
    bars = {m: {day: c.Candle(day, 110, 110, 110, 110)} for m in c.MARKETS}
    items = {m: {day: e.Indicators(100, 0.1, 0.2, 1)} for m in c.MARKETS}
    for item in (e.Indicators(100, 0, 0.2, 1), e.Indicators(100, 0.1, 0, 1), e.Indicators(100, 0.1, 0.2, 0), e.Indicators(110, 0.1, 0.2, 1)):
        items[c.MARKETS[2]][day] = item
        assert e.target_weights(day, bars, items)[c.MARKETS[2]] == 0


def test_execution_cost_and_missing() -> None:
    """주간 다음 시가 체결과 결측 매수 취소·매도 이월 및 비용을 검증한다."""
    prices = {m: [c.Candle(START+i*c.DAY, 100, 100, 100, 100) for i in range(28)] for m in c.MARKETS}

    def weights(day: datetime, bars: object, indicators: object) -> dict[str, float]:
        """월요일 매수 후 목요일 전액 청산 신호를 제공한다."""
        return dict.fromkeys(c.MARKETS, 0.0) | ({c.MARKETS[0]: 0.4} if day == START+5*c.DAY else {})

    window = c.Window("dev", START, START, START+27*c.DAY)
    with patch.object(e, "target_weights", side_effect=weights):
        base = e.simulate(window, prices, 0.0015)
        stress = e.simulate(window, prices, 0.0025)
        prices[c.MARKETS[0]] = [b for b in prices[c.MARKETS[0]] if b.day != START+24*c.DAY]
        delayed = e.simulate(window, prices, 0.0015)
        prices[c.MARKETS[0]] = [b for b in prices[c.MARKETS[0]] if b.day != START+6*c.DAY]
        cancelled = e.simulate(window, prices, 0.0015)
    assert base.trades[0].entry_day == START+6*c.DAY
    assert base.trades[0].exit_day == START+24*c.DAY
    assert base.trades[0].net_pnl > stress.trades[0].net_pnl
    assert delayed.delayed_rebalances == 1
    assert cancelled.cancelled_entries == 1


@pytest.mark.parametrize("target,current,held,expected", [(0.4, 0.38, True, False), (0.4, 0.42, True, False), (0.4, 0.30, True, True), (0, 0.01, True, True), (0, 0, False, False), (0.01, 0, False, True)])
def test_deadband(target: float, current: float, held: bool, expected: bool) -> None:
    """선정 유지 데드밴드와 신규 매수·전량 청산 예외를 검증한다."""
    assert e.needs_rebalance(target, current, held) == expected


@pytest.mark.parametrize("cost", [0.0015, 0.0025])
def test_weighted_basis_identity(cost: float) -> None:
    """부분 매도·추가 매수·완전 청산의 원가와 순손익 항등식을 검증한다."""
    position = e.buy_position(None, START, 100, 0.4, cost)
    quantity = position.quantity
    e.sell_position(position, quantity/2, 120, cost)
    assert position.remaining_basis == pytest.approx(0.2)
    e.buy_position(position, START+c.DAY, 110, 0.2, cost)
    assert position.remaining_basis == pytest.approx(0.4)
    e.sell_position(position, position.quantity, 90, cost)
    assert position.quantity == 0
    assert position.realized_pnl == pytest.approx(position.total_proceeds-position.total_cost_basis)
    assert position.total_cost_basis == pytest.approx(0.6)


def test_gates_year_and_holdout() -> None:
    """최고 기여 제외와 2022년 독립 낙폭 및 홀드아웃 잠금을 검증한다."""
    trades = [e.Trade(m, START, 100, START, START, 100, "ROTATION", 1, pnl) for m, pnl in zip(c.MARKETS, [0.5, 0.2, -0.1, 0.1, 0.1, 0.1])]
    result = e.Simulation({date(2021, 12, 31): 2, date(2022, 1, 1): 1.6}, trades, {}, 0, 0, 0)
    gates = e.performance_gates(c.DEV, result, result)
    assert gates["checks"]["without_top_market"]
    assert not gates["checks"]["mdd_2022"]
    assert gates["minimum_completed_trades"] == 50
    with pytest.raises(ValueError):
        c.resolve_window("holdout", False)
    assert e.evaluate(c.DEV, {})["decision"] == "DATA_INELIGIBLE"


def test_utf8_and_annotations() -> None:
    """전체 파일의 한국어 문서 문자열과 타입 힌트 및 인코딩을 검사한다."""
    for path in Path(__file__).parent.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "?"*2 not in source and chr(0xfffd) not in source
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef):
                doc = ast.get_docstring(node)
                assert doc and any(0xac00 <= ord(ch) <= 0xd7a3 for ch in doc)
                assert node.returns and all(arg.annotation for arg in node.args.args)
