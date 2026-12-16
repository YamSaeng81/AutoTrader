"""비교 도구의 요약·BOM·상관 및 보고서 출력을 합성 자료로 검증한다."""
from __future__ import annotations
import ast
import json
from datetime import date, timedelta
from pathlib import Path
import pytest
import compare_alpha_studies as compare


def equity(returns: list[float], offset: int = 0) -> dict[str, float]:
    """일별 수익률 목록을 초기자본 1의 에쿼티로 변환한다."""
    value = 1.0
    result: dict[str, float] = {}
    for i, ret in enumerate(returns):
        value *= 1+ret
        result[(date(2021, 1, 1)+timedelta(days=i+offset)).isoformat()] = value
    return result


@pytest.mark.parametrize("passed", [True, False])
def test_summary(passed: bool) -> None:
    """판정과 성과 및 실제 False인 게이트만 추출함을 검증한다."""
    payload = dict(decision="PASS_HOLDOUT" if passed else "DROP_DEV", base=dict(net_return=0.2, sharpe=1, mdd=0.1, completed_trades=60, net_pf="Infinity", by_year={"2022": {"mdd": 0.12}}), stress=dict(net_return=0.1, net_pf=1.2), gates=dict(checks=dict(a=passed, b=True, c=None)))
    summary = compare.extract_study_summary(payload)
    assert summary["failed_gates"] == ([] if passed else ["a"])
    assert summary["base"]["net_pf"] == "Infinity"
    assert summary["mdd_2022"] == 0.12
    assert summary["stress"]["net_return"] == 0.1


@pytest.mark.parametrize("direction", [1, -1])
def test_perfect_correlation(direction: int) -> None:
    """변동하는 수익률의 완전 양·음 상관을 검증한다."""
    returns = [0.01 if i%2 else -0.01 for i in range(40)]
    matrix = compare.compute_daily_return_correlation({"a": equity(returns), "b": equity([direction*r for r in returns])})
    assert matrix["a"]["b"] == pytest.approx(direction)
    assert matrix["b"]["a"] == matrix["a"]["b"]


def test_constant_and_short_overlap() -> None:
    """상수 시계열과 공통일 30일 미만의 상관은 비워 둔다."""
    matrix = compare.compute_daily_return_correlation({"a": equity([0]*40), "b": equity([0.01, -0.01]*20), "short": equity([0.01, -0.01]*14)})
    assert matrix["a"]["a"] is None
    assert matrix["a"]["b"] is None
    assert matrix["b"]["short"] is None


def test_intersection_and_gap() -> None:
    """각 시계열 수익률을 먼저 계산하고 날짜 교집합과 결측을 처리한다."""
    a = equity([0.01, -0.01]*30)
    b = dict(list(a.items())[5:])
    result = compare.compute_daily_return_correlation({"a": a, "b": b})
    assert result["a"]["b"] is not None
    gap = {"2021-01-01": 1.1, "2021-01-03": 1.2, "2021-01-04": 1.32}
    returns = compare.daily_returns(gap)
    assert "2021-01-03" not in returns
    assert returns["2021-01-04"] == pytest.approx(0.1)


def test_bom_missing_and_markdown(tmp_path: Path) -> None:
    """BOM JSON 로딩·누락 목록·한국어 Markdown 비교표를 검증한다."""
    filename = compare.STUDIES["alpha6_h4_trend"]["dev"]
    payload = dict(decision="PASS_OPEN_HOLDOUT", base=dict(net_return=0.2, daily_equity=equity([0.01, -0.01]*20)), gates=dict(checks=dict(test=False)))
    path = tmp_path/filename
    path.write_text(json.dumps(payload), encoding="utf-8-sig")
    original = path.read_bytes()
    report = compare.build_comparison(tmp_path)
    total_files = sum(len(files) for files in compare.STUDIES.values())
    assert len(report["missing_files"]) == total_files - 1
    assert filename not in report["missing_files"]
    markdown = compare.format_markdown_report(report)
    assert "| 연구 | 구간 |" in markdown
    assert "Dev" in markdown and "PASS_OPEN_HOLDOUT" in markdown
    assert "20.00%" in markdown and "test" in markdown
    assert "Alpha #6 상관" in markdown
    assert path.read_bytes() == original
    assert compare.build_comparison(tmp_path) == report


def test_all_missing_and_ineligible(tmp_path: Path) -> None:
    """모든 파일 누락과 성과가 없는 부적격 자료를 안전하게 처리한다."""
    report = compare.build_comparison(tmp_path)
    total_files = sum(len(files) for files in compare.STUDIES.values())
    assert len(report["missing_files"]) == total_files
    assert compare.format_markdown_report(report)
    summary = compare.extract_study_summary({"decision": "DATA_INELIGIBLE"})
    assert summary["base"]["net_return"] is None
    assert summary["failed_gates"] == []


def test_utf8_ast() -> None:
    """신규 두 파일의 한국어 문서·타입 힌트·깨진 문자 부재를 검증한다."""
    for name in ("compare_alpha_studies.py", "test_compare_alpha_studies.py"):
        source = Path(__file__).with_name(name).read_text(encoding="utf-8")
        assert "?"*2 not in source and chr(0xfffd) not in source
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.FunctionDef):
                doc = ast.get_docstring(node)
                assert doc and any(0xac00 <= ord(ch) <= 0xd7a3 for ch in doc)
                assert node.returns and all(arg.annotation for arg in node.args.args)
