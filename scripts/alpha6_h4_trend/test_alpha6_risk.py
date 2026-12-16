"""고정 전략 리스크 진단기를 합성 자료만으로 검증한다."""
from __future__ import annotations

import ast
import json
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
import analyze_alpha6_risk as risk
import evaluate_alpha6_h4 as evaluator

START = datetime(2021, 1, 1, tzinfo=timezone.utc)


def trade(hours: float, pnl: float = 0.1, reason: str = "LL24", market: str = "KRW-BTC") -> evaluator.Trade:
    """지정 시간 보유한 완료 거래를 생성한다."""
    end = START+risk.DAY*(hours/4)
    return evaluator.Trade(market, START, 100, end-risk.DAY, end, 110, reason, 0.2, pnl)


def test_holding_statistics() -> None:
    """최솟값·중앙값·평균·선형보간 90분위수·최댓값을 검증한다."""
    result = risk.holding_period_hours([trade(h) for h in (4, 8, 12, 40)])
    assert result == pytest.approx(dict(min=4, median=10, mean=16, p90=31.6, max=40))


def test_empty_and_single_holding() -> None:
    """빈 보유 표본은 비우고 한 표본의 모든 통계는 같은 값을 반환한다."""
    assert all(value is None for value in risk.holding_period_hours([]).values())
    assert set(risk.holding_period_hours([trade(8)]).values()) == {8}


def test_exit_breakdown() -> None:
    """사유별 건수 합계·승률·순손익·비용 차감 PF를 검증한다."""
    trades = [trade(4, 0.2), trade(8, -0.1), trade(12, 0, "CHANDELIER"), trade(16, 0.3, "LL24+CHANDELIER")]
    result = risk.exit_reason_breakdown(trades)
    assert sum(row["completed_trades"] for row in result.values()) == len(trades)
    assert result["LL24"]["win_rate"] == 0.5
    assert result["LL24"]["net_pnl"] == pytest.approx(0.1)
    assert result["LL24"]["net_pf"] == pytest.approx(2)
    assert result["LL24+CHANDELIER"]["net_pf"] == "Infinity"


def test_unknown_reason_rejected() -> None:
    """알 수 없는 사유가 합계에서 조용히 누락되지 않도록 거부한다."""
    with pytest.raises(ValueError):
        risk.exit_reason_breakdown([trade(4, reason="UNKNOWN")])


def test_underwater_and_months() -> None:
    """전고점 회복까지 달력 일수와 전월말 기준 월별 수익률을 검증한다."""
    equity = {date(2021, 1, 1): 1.2, date(2021, 1, 31): 1.08,
              date(2021, 2, 2): 1.2, date(2021, 2, 28): 0.96, date(2021, 3, 31): 1.056}
    result = risk.drawdown_profile(equity)
    assert result["max_drawdown"] == pytest.approx(0.2)
    assert result["max_underwater_days"] == 57
    assert result["worst_month"]["month"] == "2021-02"
    assert result["worst_month"]["net_return"] == pytest.approx(0.96/1.08-1)
    assert result["monthly_positive_ratio"] == pytest.approx(2/3)
    assert result["monthly_returns"]["2021-03"] == pytest.approx(0.1)


def test_initial_loss_and_recovery_duration() -> None:
    """초기 원금 대비 첫 손실과 동일 전고점 회복을 반영한다."""
    result = risk.drawdown_profile({date(2021, 1, 1): 0.9, date(2021, 1, 3): 1.0})
    assert result["max_underwater_days"] == 3
    assert result["max_drawdown"] == pytest.approx(0.1)
    assert risk.drawdown_profile({})["worst_month"] is None


def test_concurrency_open_and_closed_intervals() -> None:
    """진입 포함·청산 제외 및 종료 미청산 포지션의 슬롯별 동시 보유 수를 검증한다."""
    window = evaluator.Window("dev", START, START, START+5*risk.DAY)
    open_position = evaluator.Position(START+2*risk.DAY, 100, 0.2, 0.002, 100, 100, window.end)
    result = evaluator.Simulation({}, [trade(8)], {"KRW-ETH": open_position}, 0, 0, 0)
    profile = risk.concurrency_profile(window, result)
    assert profile["max_concurrent_positions"] == 1
    assert profile["avg_concurrent_positions"] == 1
    assert profile["slot_count"] == 6
    result.trades.append(trade(16, market="KRW-SOL"))
    profile = risk.concurrency_profile(window, result)
    assert profile["max_concurrent_positions"] == 2
    assert profile["avg_concurrent_positions"] == pytest.approx(10/6)


def test_real_simulation_cost_sensitivity() -> None:
    """합성 OHLC의 실제 고정 전략에서 비용 증가에 따른 순수익 감소를 검증한다."""
    from collect_alpha6_h4_candles import Candle

    closes = [100.0]*184+[130, 130, 90, 80]
    bars = [Candle(START+i*risk.DAY, value, value+1, value-1, value) for i, value in enumerate(closes)]
    window = evaluator.Window("dev", START, START, bars[-1].day)
    report = risk.analyze(window, dict.fromkeys(risk.MARKETS, bars))
    rows = report["cost_sensitivity"]
    returns = [row["net_return"] for row in rows]
    assert all(a >= b for a, b in zip(returns, returns[1:]))
    assert returns[0] > returns[-1]
    assert all(row["completed_trades"] == 4 for row in rows)
    assert sum(row["completed_trades"] for row in report["exit_reason_breakdown"].values()) == 4
    json.dumps(report, allow_nan=False)


def test_holdout_lock_before_cache_access() -> None:
    """명시 개방 없는 홀드아웃은 캐시 접근 전에 차단한다."""
    with patch.object(risk, "analyze_from_cache", side_effect=AssertionError("캐시 접근 금지")):
        with pytest.raises(SystemExit) as error:
            risk.main(["--window", "holdout"])
    assert error.value.code == 2
    assert risk.resolve_window("holdout", True).name == "holdout"


def test_utf8_docstrings_and_annotations() -> None:
    """신규 두 파일의 UTF-8·한국어 문서 문자열·타입 힌트를 검사한다."""
    for name in ("analyze_alpha6_risk.py", "test_alpha6_risk.py"):
        source = Path(__file__).with_name(name).read_text(encoding="utf-8")
        assert "?"*2 not in source and chr(0xfffd) not in source
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef):
                doc = ast.get_docstring(node)
                assert doc and any(0xac00 <= ord(ch) <= 0xd7a3 for ch in doc)
                assert node.returns is not None
                assert all(arg.annotation is not None for arg in node.args.args)
