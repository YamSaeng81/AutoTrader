"""외부 통신 없이 상대강도 로테이션과 회계를 합성 검증한다."""
from __future__ import annotations

import ast
from collections.abc import Iterator
from datetime import datetime, date, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
import collect_alpha7_h4_candles as c
import evaluate_alpha7_h4_rs as e

START = datetime(2021, 1, 1, tzinfo=timezone.utc)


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
    values = [float(i+1) for i in range(125)]
    ema = e.ema120(values)
    assert ema[118] is None and ema[119] == 60.5
    assert ema[120] == pytest.approx(60.5+2/121*(121-60.5))
    bars = [bar(START+i*c.DAY, value, value) for i, value in enumerate(values)]
    assert not e.calculate_indicators(bars[:124])
    item = e.calculate_indicators(bars)[bars[-1].day]
    assert item.ret42 == pytest.approx(125/83-1)
    assert item.atr42 == 1
    assert item.rs_score == pytest.approx(item.ret42/item.vol42)


def test_vol_floor() -> None:
    """평탄 가격의 상대강도 변동성 하한을 검증한다."""
    bars = [bar(START+i*c.DAY) for i in range(125)]
    item = e.calculate_indicators(bars)[bars[-1].day]
    assert item.vol42 == 0.005 and item.rs_score == 0


@pytest.mark.parametrize("bull", [False, True])
def test_regime_and_top_two(bull: bool) -> None:
    """BTC 현금 대피와 동률 고정 순서 상위 두 종목 선정을 검증한다."""
    day = START+5*c.DAY
    bars = {m: {day: bar(day, 110)} for m in c.MARKETS}
    items = {m: {day: e.Indicators(100 if bull or m != c.MARKETS[0] else 120, 0.1, 1, 0.01, 10)} for m in c.MARKETS}
    weights = e.target_weights(day, bars, items)
    assert [m for m, w in weights.items() if w] == (list(c.MARKETS[:2]) if bull else [])
    assert sum(weights.values()) <= 0.8


def test_proportional_cap() -> None:
    """총 비중 초과 시 상대 비중 보존과 80% 상한을 검증한다."""
    weights = e.cap_weights({c.MARKETS[0]: 0.8, c.MARKETS[1]: 0.4})
    assert sum(weights.values()) == pytest.approx(0.8)
    assert weights[c.MARKETS[0]] == pytest.approx(2*weights[c.MARKETS[1]])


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


def run_synthetic(missing: int | None = None, tiny: bool = False) -> e.Simulation:
    """20시 매수 신호 뒤 다음 날 전량 현금 대피하는 경로를 생성한다."""
    prices = {m: [bar(START+i*c.DAY, 100, 110 if i == 6 else 100) for i in range(20) if not (m == c.MARKETS[0] and i == missing)] for m in c.MARKETS}

    def weights(day: datetime, bars: object, indicators: object) -> dict[str, float]:
        """합성 리밸런싱 주기별 목표 비중을 제공한다."""
        result = dict.fromkeys(c.MARKETS, 0.0)
        if day == START+5*c.DAY:
            result[c.MARKETS[0]] = 0.02 if tiny else 0.4
        return result

    with patch.object(e, "target_weights", side_effect=weights):
        return e.simulate(c.Window("dev", START, START, START+19*c.DAY), prices, e.BASE_COST)


def test_next_open_complete_trade_and_cost() -> None:
    """20시 신호를 다음 00시 체결하고 완전 청산 때만 거래를 기록한다."""
    result = run_synthetic()
    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.entry_day == START+6*c.DAY and trade.entry_open == 110
    assert trade.exit_day == START+12*c.DAY
    assert trade.net_pnl == pytest.approx(0.4*0.9985/110*100*0.9985-0.4)
    assert list(result.equity.values())[-1]-1 == pytest.approx(trade.net_pnl)


def test_missing_cancel_delay_and_small() -> None:
    """결측 매수 취소·매도 이월과 3% 미만 스킵을 검증한다."""
    assert run_synthetic(6).cancelled_entries == 1
    delayed = run_synthetic(12)
    assert delayed.delayed_rebalances == 1
    assert delayed.trades[0].exit_day == START+13*c.DAY
    assert run_synthetic(tiny=True).small_orders_skipped == 1


@pytest.mark.parametrize("promote", [False, True])
def test_pending_reduction_preserved_or_promoted(promote: bool) -> None:
    """장기 결측 매도는 보존하고 새 영 비중만 전량 청산으로 승격한다."""
    prices = {m: [bar(START+i*c.DAY, 100, 10 if i == 19 else 100) for i in range(21) if m != c.MARKETS[0] or i < 12 or i >= 19] for m in c.MARKETS}

    def weights(day: datetime, bars: object, indicators: object) -> dict[str, float]:
        """첫 매수 이후 부분 축소와 새 목표를 순서대로 제공한다."""
        result = dict.fromkeys(c.MARKETS, 0.0)
        result[c.MARKETS[0]] = 0.4 if day == START+5*c.DAY else (0 if promote and day == START+17*c.DAY else 0.1)
        return result

    with patch.object(e, "target_weights", side_effect=weights):
        result = e.simulate(c.Window("dev", START, START, START+20*c.DAY), prices, 0)
    assert result.delayed_rebalances == 1
    if promote:
        assert len(result.trades) == 1 and not result.positions
    else:
        # 갭 하락으로 목표 금액 이하가 되면 매수로 전환하지 않는다.
        assert not result.trades
        assert result.positions[c.MARKETS[0]].quantity == pytest.approx(0.004)


def test_sell_first_and_fixed_buy_order() -> None:
    """매도 회수 현금을 사용하고 새 매수는 고정 유니버스 순서로 실행한다."""
    prices = {m: [bar(START+i*c.DAY, 100 if i < 6 else 1000, 1000 if i >= 12 else 100) for i in range(15)] for m in c.MARKETS}

    def weights(day: datetime, bars: object, indicators: object) -> dict[str, float]:
        """첫 두 종목에서 다음 두 종목으로 포트폴리오를 회전한다."""
        selected = c.MARKETS[:2] if day == START+5*c.DAY else c.MARKETS[2:4]
        return dict.fromkeys(c.MARKETS, 0.0) | dict.fromkeys(selected, 0.4)

    with patch.object(e, "target_weights", side_effect=weights):
        result = e.simulate(c.Window("dev", START, START, START+14*c.DAY), prices, 0)
    assert [t.market for t in result.trades] == list(c.MARKETS[:2])
    assert list(result.positions) == list(c.MARKETS[2:4])
    assert result.positions[c.MARKETS[2]].total_cost_basis > 0.2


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
