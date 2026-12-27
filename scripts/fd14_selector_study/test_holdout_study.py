"""run_holdout_study 판정 경계값 및 1회 실행 산출물 무결성 시험."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict

import pytest

from scripts.fd14_selector_study.run_holdout_study import (
    BASELINE,
    CANDIDATE,
    EVAL_START_TS,
    judge_fd14_holdout,
)

RESULT_PATH = (
    Path(__file__).resolve().parents[2]
    / "docs" / "evidence" / "fd14-holdout-20261228" / "holdout_simulation_results.json"
)


def _agg(sharpe: float, mdd: float, cost: float, ret: float, trades: int) -> Dict[str, Any]:
    return {
        "avg_sharpe": sharpe,
        "avg_mdd_pct": mdd,
        "total_exec_cost_krw": cost,
        "avg_total_return_pct": ret,
        "total_trades": trades,
    }


def _summary(cand: Dict[str, Any]) -> Dict[str, Any]:
    base = _agg(0.30, 30.0, 500_000.0, 5.0, 100)
    scen = {"policy_averages": {CANDIDATE: cand, BASELINE: base}}
    return {"scenarios": {"slip_10bps": copy.deepcopy(scen), "slip_20bps": copy.deepcopy(scen)}}


def test_pass_when_all_gates_met() -> None:
    assert judge_fd14_holdout(_summary(_agg(0.31, 30.0, 499_999.0, 0.01, 20)))["verdict"] == "PASS_HOLDOUT"


@pytest.mark.parametrize(
    "cand",
    [
        _agg(0.30, 29.0, 400_000.0, 5.0, 50),  # Sharpe 동률 → 엄격 초과 미달
        _agg(0.40, 30.01, 400_000.0, 5.0, 50),  # MDD 초과
        _agg(0.40, 29.0, 500_000.0, 5.0, 50),  # 비용 동률
        _agg(0.40, 29.0, 400_000.0, 0.0, 50),  # 수익률 0
        _agg(0.40, 29.0, 400_000.0, 5.0, 19),  # 거래수 부족
    ],
)
def test_drop_on_each_boundary(cand: Dict[str, Any]) -> None:
    out = judge_fd14_holdout(_summary(cand))
    assert out["verdict"] == "DROP_HOLDOUT"
    assert len(out["failure_reasons"]) == 2  # 두 시나리오 모두 사유 기록


def test_drop_if_only_one_scenario_fails() -> None:
    s = _summary(_agg(0.40, 29.0, 400_000.0, 5.0, 50))
    s["scenarios"]["slip_20bps"]["policy_averages"][CANDIDATE]["avg_mdd_pct"] = 31.0
    out = judge_fd14_holdout(s)
    assert out["verdict"] == "DROP_HOLDOUT"
    assert out["checks"]["slip_10bps"]["gate2_mdd"] is True
    assert out["checks"]["slip_20bps"]["gate2_mdd"] is False


@pytest.mark.skipif(not RESULT_PATH.exists(), reason="Holdout 산출물 없음")
def test_result_json_integrity() -> None:
    data = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    assert data["study"] == "FD14_STRATEGY_SELECTOR_HOLDOUT_ONE_SHOT"
    assert set(data["scenarios"]) == {"slip_10bps", "slip_20bps"}
    for scen in data["scenarios"].values():
        assert len(scen["by_coin"]) == 4 * 7
        assert len(scen["policy_averages"]) == 7
        assert scen["by_coin"][0]["fee_rate"] == 0.0005
    for meta in data["inputs"].values():
        assert meta["holdout_last_ts"] >= EVAL_START_TS
        assert meta["warmup_bars_before_eval"] >= 180
    # 저장된 판정이 저장된 수치로 재계산한 판정과 일치해야 한다.
    assert judge_fd14_holdout(data) == data["judgement"]
