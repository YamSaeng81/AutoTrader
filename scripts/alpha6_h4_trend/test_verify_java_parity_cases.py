"""합성 자료로 교차 검증 예 추출과 EMA 창 오차를 검증한다."""
from __future__ import annotations
import ast
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import pytest
import verify_java_parity_cases as parity
import evaluate_alpha6_h4 as evaluator

START = datetime(2021, 1, 1, tzinfo=timezone.utc)


def candle(index: int, close: float) -> parity.Candle:
    """합성 H4 봉을 생성한다."""
    return parity.Candle(START+index*parity.DAY, close, close+1, close-1, close)


def test_four_scenarios() -> None:
    """실제 합성 체결을 통해 진입·두 단독 청산·BTC 차단을 추출한다."""
    closes = [100.0]*184+[130, 130, 110, 100, 140, 140, 120, 140, 140, 100]
    prices = {m: [candle(i, value) for i, value in enumerate(closes)] for m in parity.MARKETS}
    prices[parity.MARKETS[0]][191] = candle(191, 80)

    def indicators(bars: list[parity.Candle]) -> dict[datetime, evaluator.Indicators]:
        """관측 봉별 단독 청산 조건을 만드는 합성 지표를 반환한다."""
        result: dict[datetime, evaluator.Indicators] = {}
        for bar in bars[184:]:
            i = int((bar.day-START)/parity.DAY)
            result[bar.day] = evaluator.Indicators(90, 120 if i in (184, 188, 191) else 200,
                120 if i == 186 else 100, 12, 1 if i == 190 else 10, 1)
        return result

    window = parity.Window("dev", START, START+184*parity.DAY, START+193*parity.DAY)
    with patch.object(parity, "calculate_indicators", side_effect=indicators), patch.object(evaluator, "calculate_indicators", side_effect=indicators):
        report = parity.extract_parity_cases(window, prices)
    cases = report["cases"]
    assert cases["buy"]["expected_action"] == "BUY"
    assert cases["buy"]["bar_day"] == (START+184*parity.DAY).isoformat()
    assert cases["ll24_exit"]["expected_action"] == "LL24"
    assert cases["chandelier_exit"]["expected_action"] == "CHANDELIER"
    assert cases["btc_bear_block"]["expected_action"] == "HOLD"
    assert not cases["btc_bear_block"]["btc_bull"]


@pytest.mark.parametrize("warmup", [500, 900])
def test_window_ema_error(warmup: int) -> None:
    """전체 이력과 제한 창 EMA의 상대오차를 독립 계산값과 비교한다."""
    bars = [candle(i, 100+(i%200)**2/100) for i in range(1200)]
    full = parity.calculate_indicators(bars)[bars[-1].day]
    case = parity.build_case("KRW-BTC", bars[-1].day, bars, full, warmup, "BUY", True)
    windowed = evaluator.ema180([b.trade_price for b in bars[-warmup:]])[-1]
    assert case["windowed_ema180"] == pytest.approx(windowed)
    assert case["ema_rel_diff"] == pytest.approx(abs(windowed-full.ema180)/full.ema180)
    assert case["input_summary"]["window_bars"] == warmup


def test_no_cases_and_short_warmup() -> None:
    """전략 사례 부재는 빈 값으로 보고하고 부족한 창은 거부한다."""
    window = parity.Window("dev", START, START, START+parity.DAY)
    report = parity.extract_parity_cases(window, {})
    assert all(case is None for case in report["cases"].values())
    assert report["max_ema_rel_diff"] is None
    with pytest.raises(ValueError):
        parity.extract_parity_cases(window, {}, 184)


def test_holdout_lock() -> None:
    """명시 개방 없이 홀드아웃 캐시를 읽지 못하게 차단한다."""
    with patch.object(parity, "read_cache", side_effect=AssertionError("캐시 접근 금지")):
        with pytest.raises(SystemExit) as error:
            parity.main(["--window", "holdout"])
    assert error.value.code == 2


def test_utf8_and_ast() -> None:
    """신규 파일들의 한국어 문서·타입 힌트·UTF-8 무결성을 확인한다."""
    for name in ("verify_java_parity_cases.py", "test_verify_java_parity_cases.py"):
        source = Path(__file__).with_name(name).read_text(encoding="utf-8")
        assert "?"*2 not in source and chr(0xfffd) not in source
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef):
                doc = ast.get_docstring(node)
                assert doc and any(0xac00 <= ord(ch) <= 0xd7a3 for ch in doc)
                assert node.returns and all(arg.annotation for arg in node.args.args)
