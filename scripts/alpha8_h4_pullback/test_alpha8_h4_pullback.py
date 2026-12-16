"""합성 봉으로 눌림목 지표·체결·고정 청산을 검증한다."""
from __future__ import annotations
import ast
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import pytest
import collect_alpha8_h4_candles as c
import evaluate_alpha8_h4_pullback as e

START = datetime(2021, 1, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("gain,loss,expected", [(0, 0, 100), (1, 0, 100), (0, 1, 50), (1, 1, 50), (1, 3, 25)])
def test_rsi(gain: float, loss: float, expected: float) -> None:
    """등록된 RSI 특수값과 일반 수식을 검증한다."""
    assert e.rsi_value(gain, loss) == expected


def test_wilder_and_warmup() -> None:
    """Wilder 시드·갱신과 EMA 시드·185봉 자격을 검증한다."""
    values = [100.0+i%2 for i in range(185)]
    rsis = e.rsi14(values)
    assert rsis[13] is None and rsis[14] == 50
    assert rsis[15] == pytest.approx(e.rsi_value((0.5*13+1)/14, 0.5*13/14))
    bars = [c.Candle(START+i*c.DAY, v, v+1, v-1, v) for i, v in enumerate(values)]
    assert not e.calculate_indicators(bars[:184])
    item = e.calculate_indicators(bars)[bars[-1].day]
    assert item.recent_pullback_rsi14 == min(rsis[181:184])
    assert item.previous_high == bars[-2].high_price
    assert item.atr24 == 2
    assert e.ema180(values)[179] == 100.5


@pytest.mark.parametrize("bull,close,rsi,atr,expected", [(True, 110, 39, 1, True), (False, 110, 39, 1, False), (True, 100, 39, 1, False), (True, 110, 40, 1, False), (True, 110, 39, 0, False)])
def test_entry(bull: bool, close: float, rsi: float, atr: float, expected: bool) -> None:
    """레짐·추세·RSI·직전 고가·ATR의 엄격 경계를 검증한다."""
    assert e.entry_signal(close, e.Indicators(90, atr, rsi, 100), bull) == expected


@pytest.mark.parametrize("close,slots,reason", [(125, 1, "TP_ATR"), (85, 1, "SL_ATR"), (100, 18, "TIME_STOP"), (100, 17, None), (125, 18, "TP_ATR"), (85, 18, "SL_ATR")])
def test_exit(close: float, slots: int, reason: str | None) -> None:
    """고정 ATR 청산·시간 슬롯·우선순위와 당봉 청산 금지를 검증한다."""
    position = e.Position(START, 100, 0.25, 0.0025, 10, 100, START)
    assert e.exit_reason(close, position, START+slots*c.DAY) == reason
    assert e.exit_reason(close, position, START) is None


def test_execution_missing_costs_and_order() -> None:
    """다음 시가·고정 순서·결측 취소 및 청산 이월·비용을 검증한다."""
    prices = {m: [c.Candle(START+i*c.DAY, 100, 111, 99, 110) for i in range(6)] for m in c.MARKETS}

    def indicators(bars: list[c.Candle]) -> dict[datetime, e.Indicators]:
        """첫 봉만 진입 신호를 내는 합성 지표를 제공한다."""
        return {b.day: e.Indicators(90, 1, 20 if b.day == START else 50, 100) for b in bars}

    window = c.Window("dev", START, START, START+5*c.DAY)
    with patch.object(c, "urlopen", side_effect=AssertionError("통신 금지")), patch.object(e, "calculate_indicators", side_effect=indicators):
        base = e.simulate(window, prices, 0.0015)
        stress = e.simulate(window, prices, 0.0025)
        missing = dict(prices)
        missing[c.MARKETS[0]] = [b for b in prices[c.MARKETS[0]] if b.day != START+c.DAY]
        cancel = e.simulate(window, missing, 0.0015)
        missing[c.MARKETS[0]] = [b for b in prices[c.MARKETS[0]] if b.day != START+3*c.DAY]
        delayed = e.simulate(window, missing, 0.0015)
    assert [t.market for t in base.trades] == list(c.MARKETS)
    assert base.trades[0].entry_day == START+c.DAY
    assert base.trades[0].exit_day == START+3*c.DAY
    assert stress.trades[0].net_pnl < base.trades[0].net_pnl
    assert cancel.cancelled_entries == 1
    assert delayed.delayed_exits == 1
    assert sum(t.net_pnl for t in base.trades) == pytest.approx(list(base.equity.values())[-1]-1)


def test_lock_sizing_and_utf8() -> None:
    """홀드아웃 잠금·사이징과 전체 함수 타입 및 UTF-8 문서를 검증한다."""
    with pytest.raises(ValueError):
        c.resolve_window("holdout", False)
    assert e.target_weight(100, 0.01) == 0.25
    assert e.target_weight(100, 20) < 0.03
    assert e.evaluate(c.DEV, {})["decision"] == "DATA_INELIGIBLE"
    for path in Path(__file__).parent.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "?"*2 not in source and chr(0xfffd) not in source
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef):
                doc = ast.get_docstring(node)
                assert doc and any(0xac00 <= ord(ch) <= 0xd7a3 for ch in doc)
                assert node.returns and all(a.annotation for a in node.args.args)
