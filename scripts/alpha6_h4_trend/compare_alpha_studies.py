"""공식 연구 근거를 변경하지 않고 성과와 일별 수익률 상관을 비교한다."""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

STUDIES = {
    "alpha3_d1_donchian": {"dev": "d1-trend-dev-20261216.json"},
    "alpha4_d1_tsmom": {"dev": "alpha4-tsmom-dev-20261216.json", "holdout": "alpha4-tsmom-holdout-20261216.json"},
    "alpha5_d1_panic": {"dev": "alpha5-panic-dev-20261216.json"},
    "alpha6_h4_trend": {"dev": "alpha6-h4-dev-20261216.json", "holdout": "alpha6-h4-holdout-20261216.json"},
    "alpha7_h4_rs": {"dev": "alpha7-h4-rs-dev-20261216.json"},
    "alpha8_h4_pullback": {"dev": "alpha8-h4-pullback-dev-20261216.json"},
    "alpha9_h4_breadth": {"dev": "alpha9-h4-breadth-dev-20261216.json"},
    "alpha10_h4_breadth_trail": {
        "dev": "alpha10-h4-bt-dev-20261216.json",
        "holdout": "alpha10-h4-bt-holdout-20261216.json",
    },
}
DEFAULT_EVIDENCE_DIR = Path(__file__).resolve().parents[2]/"docs"/"evidence"


def extract_study_summary(payload: Mapping[str, Any]) -> dict[str, Any]:
    """판정과 기본·스트레스 성과 및 2022 낙폭·실패 게이트를 추출한다."""
    base = payload.get("base", {})
    stress = payload.get("stress", {})
    checks = payload.get("gates", {}).get("checks", {})
    return dict(decision=payload.get("decision"),
                base={k: base.get(k) for k in ("net_return", "sharpe", "mdd", "completed_trades", "net_pf")},
                stress={k: stress.get(k) for k in ("net_return", "net_pf")},
                mdd_2022=base.get("by_year", {}).get("2022", {}).get("mdd"),
                failed_gates=sorted(k for k, value in checks.items() if value is False))


def daily_returns(equity: Mapping[str, float]) -> dict[str, float]:
    """첫 관측은 초기자본 1로 계산하고 결측 일자를 가로지르는 수익률은 제외한다."""
    result: dict[str, float] = {}
    previous_value = 1.0
    previous_day: date | None = None
    for stamp in sorted(equity):
        day = date.fromisoformat(stamp)
        value = float(equity[stamp])
        if not math.isfinite(value) or value <= 0:
            raise ValueError("에쿼티는 유한한 양수여야 합니다.")
        if previous_day is None or day-previous_day == timedelta(days=1):
            result[stamp] = value/previous_value-1
        previous_day, previous_value = day, value
    return result


def compute_daily_return_correlation(series_by_study: Mapping[str, Mapping[str, float]]) -> dict[str, dict[str, float | None]]:
    """독립 계산한 일별 수익률의 공통 30일 이상 표본 피어슨 상관을 구한다."""
    returns = {name: daily_returns(series) for name, series in sorted(series_by_study.items())}
    matrix: dict[str, dict[str, float | None]] = {}
    for left, lhs in returns.items():
        matrix[left] = {}
        for right, rhs in returns.items():
            common = sorted(lhs.keys() & rhs.keys())
            value: float | None = None
            if len(common) >= 30:
                xs, ys = [lhs[d] for d in common], [rhs[d] for d in common]
                if statistics.variance(xs) > 0 and statistics.variance(ys) > 0:
                    value = max(-1.0, min(1.0, statistics.correlation(xs, ys)))
            matrix[left][right] = value
    return matrix


def build_comparison(evidence_dir: Path = DEFAULT_EVIDENCE_DIR) -> dict[str, Any]:
    """고정 파일 목록만 BOM 호환 읽기로 집계하고 구간별 상관 행렬을 만든다."""
    studies: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    series: dict[str, dict[str, Mapping[str, float]]] = {"dev": {}, "holdout": {}}
    for name, files in STUDIES.items():
        studies[name] = {}
        for window, filename in files.items():
            path = evidence_dir/filename
            if not path.exists():
                missing.append(filename)
                continue
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
            studies[name][window] = extract_study_summary(payload)
            series[window][name] = payload.get("base", {}).get("daily_equity", {})
    return dict(studies=studies, missing_files=missing,
                correlation={window: compute_daily_return_correlation(items) for window, items in series.items()},
                correlation_definition="separate dev/holdout; daily simple returns; first observation uses initial equity 1; gaps excluded; >=30 shared return dates")


def format_number(value: object, percentage: bool = False) -> str:
    """누락값과 숫자를 한국어 비교표에 사용할 간결한 문자열로 변환한다."""
    if value is None:
        return "—"
    if isinstance(value, (int, float)):
        return f"{value*100:.2f}%" if percentage else f"{value:.3f}"
    return str(value).replace("|", "\\|").replace("\n", " ")


def format_markdown_report(comparison: Mapping[str, Any]) -> str:
    """개발·홀드아웃 판정과 탈락 게이트 및 Alpha6 대비 상관을 표로 만든다."""
    lines = ["공식 오프라인 연구 비교", "", "| 연구 | 구간 | 판정 | 순수익 | 샤프 | MDD | 완료 거래 | PF | 스트레스 수익 | 스트레스 PF | 2022 MDD | 탈락 게이트 | Alpha #6 상관 |", "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|"]
    for name, windows in comparison["studies"].items():
        for window, summary in windows.items():
            base, stress = summary["base"], summary["stress"]
            correlation = comparison["correlation"].get(window, {}).get(name, {}).get("alpha6_h4_trend")
            cells = [name, "Dev" if window == "dev" else "Holdout", format_number(summary["decision"]),
                     format_number(base["net_return"], True), format_number(base["sharpe"]), format_number(base["mdd"], True),
                     str(base["completed_trades"]) if base["completed_trades"] is not None else "—", format_number(base["net_pf"]),
                     format_number(stress["net_return"], True), format_number(stress["net_pf"]), format_number(summary["mdd_2022"], True),
                     ", ".join(summary["failed_gates"]) or "없음", format_number(correlation)]
            lines.append("| "+" | ".join(cells)+" |")
    lines.extend(["", "누락 파일: "+(", ".join(comparison["missing_files"]) or "없음"), "", "상관계수는 구간별 공통 일별 수익률 30일 이상에서 계산합니다. 결측 날짜를 보간하지 않습니다."])
    return "\n".join(lines)+"\n"


def main(argv: Sequence[str] | None = None) -> int:
    """지정 근거 디렉터리의 비교 결과를 UTF-8 JSON 또는 Markdown으로 출력한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    comparison = build_comparison(args.evidence_dir)
    print(format_markdown_report(comparison) if args.format == "markdown" else json.dumps(comparison, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
