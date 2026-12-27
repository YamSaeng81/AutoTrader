"""12월 말 종합 평가 오프라인 자동 파서 단위·회귀 테스트."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.eval.parse_december_evaluation import (
    evaluate_report_text,
    main,
    render_markdown,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REHEARSAL_REPORT = (
    REPO_ROOT
    / "docs"
    / "evidence"
    / "december-evaluation-preflight-20261221"
    / "report-rehearsal-20261221.txt"
)


def test_parse_real_rehearsal_report_passes_safety_gates_and_marks_ab_keep_observing() -> None:
    """실제 리허설 리포트 원문을 파싱해 안전 게이트 PASS와 표본 부족 WARN을 정확히 판정한다."""
    text = REHEARSAL_REPORT.read_text(encoding="utf-8")
    summary = evaluate_report_text(text)

    assert summary.queried_at_kst == "2026-12-21 15:00:06 KST"
    assert summary.overall_decision == "READY_FOR_JAN_REVIEW"
    assert len(summary.live_real_sessions) == 7
    assert len(summary.forward_ab) == 2
    assert len(summary.forward_vt) == 2
    assert len(summary.forward_alpha6) == 4
    assert summary.protected_66_counts == {"RUNNING": 63, "STOPPED": 3}
    assert summary.btc_benchmark is not None
    assert summary.btc_benchmark["btc_bh_ret_pct"] == "-22.58"

    gate_map = {g.code: g.status for g in summary.gates}
    assert gate_map["G_SETTLE"] == "PASS"
    assert gate_map["G_LEDGER"] == "PASS"
    assert gate_map["G_EQUITY"] == "PASS"
    assert gate_map["G_PROT66"] == "PASS"
    assert gate_map["G_FWD_AB"] == "WARN"  # 청산 1건 < 60건 → KEEP_OBSERVING
    assert gate_map["G_FWD_VT"] == "PASS"
    assert gate_map["G_ALPHA6"] == "PASS"

    md = render_markdown(summary)
    assert "READY_FOR_JAN_REVIEW" in md
    assert "KEEP_OBSERVING" in md
    assert "보호 66세션 성과 비포함" in md
    assert "12/28 보호 66세션 개봉" not in md
    assert "2027-04-01" in md


def test_ledger_mismatch_triggers_hold_for_investigation() -> None:
    """FD02 자금 원장 오차가 발생하면 종합 판정이 HOLD_FOR_INVESTIGATION 으로 강제된다."""
    text = REHEARSAL_REPORT.read_text(encoding="utf-8").replace(
        " 0.0000 |             0.00", " 12.5000 |            12.50", 1
    )
    summary = evaluate_report_text(text)

    assert summary.overall_decision == "HOLD_FOR_INVESTIGATION"
    gate_map = {g.code: g.status for g in summary.gates}
    assert gate_map["G_LEDGER"] == "FAIL"


def test_protected_66_count_mismatch_triggers_fail() -> None:
    """보호 66세션 생존 합계가 66과 다르면 FAIL 판정을 반환한다."""
    text = REHEARSAL_REPORT.read_text(encoding="utf-8").replace(
        " RUNNING |          63", " RUNNING |          60"
    )
    summary = evaluate_report_text(text)

    assert summary.overall_decision == "HOLD_FOR_INVESTIGATION"
    gate_map = {g.code: g.status for g in summary.gates}
    assert gate_map["G_PROT66"] == "FAIL"


def test_cli_writes_json_and_markdown_files(tmp_path: Path) -> None:
    """CLI 실행 시 JSON과 Markdown 산출물이 UTF-8로 저장되고 종료 코드 0을 반환한다."""
    out_json = tmp_path / "eval.json"
    out_md = tmp_path / "eval.md"
    rc = main([str(REHEARSAL_REPORT), "--out-json", str(out_json), "--out-md", str(out_md)])

    assert rc == 0
    payload = json.loads(out_json.read_text(encoding="utf-8"))
    assert payload["overall_decision"] == "READY_FOR_JAN_REVIEW"
    assert "# 12월 말 종합 평가 자동 판정 요약" in out_md.read_text(encoding="utf-8")


def test_missing_safety_sections_fails_closed(tmp_path: Path) -> None:
    """보호 66세션 건수만 있고 [1/7]~[4/7] 필수 안전 자료가 누락되면 반드시 FAIL·종료코드 2를 반환한다."""
    minimal_only_prot66 = (
        "=== [7/7-C] 보호 66세션 ===\n"
        " status  | session_cnt \n"
        "---------+-------------\n"
        " RUNNING |          63\n"
        " STOPPED |           3\n"
        "(2 rows)\n"
    )
    summary = evaluate_report_text(minimal_only_prot66)
    assert summary.overall_decision == "HOLD_FOR_INVESTIGATION"
    gate_map = {g.code: g.status for g in summary.gates}
    assert gate_map["G_SECTIONS"] == "FAIL"
    assert gate_map["G_SETTLE"] == "FAIL"
    assert gate_map["G_LEDGER"] == "FAIL"
    assert gate_map["G_EQUITY"] == "FAIL"
    assert gate_map["G_PROT66"] == "PASS"

    p = tmp_path / "partial.txt"
    p.write_text(minimal_only_prot66, encoding="utf-8")
    assert main([str(p)]) == 2


def test_non_numeric_settlement_field_fails_closed() -> None:
    """[2/7-B] 미결 주문 열이 비어 있거나 비숫자이면 0으로 통과시키지 않고 FAIL 처리한다."""
    text = REHEARSAL_REPORT.read_text(encoding="utf-8").replace(
        " 0 |                0", "   |                0", 1
    )
    summary = evaluate_report_text(text)
    assert summary.overall_decision == "HOLD_FOR_INVESTIGATION"
    gate_map = {g.code: g.status for g in summary.gates}
    assert gate_map["G_SETTLE"] == "FAIL"
