"""12월 말 종합 평가 1-SSH 리포트 오프라인 자동 파서 및 기계적 판정기.

`scripts/ops/report_december_evaluation_prod.ps1` 의 출력 원문을 읽어
7개 섹션([1/7]~[7/7-C])을 구조화하고, 사전에 등록된 안전/표본 게이트에 따라
1월 실전 전환 판정 초안(JSON · Markdown)을 생성한다.

설계 원칙:
- 100% 오프라인 파일 파싱(네트워크·SSH·DB 접근 0회).
- 보호 66세션(#522..587)은 `[7/7-C]` 생존 건수만 집계하며 성과/금액 필드를 요구하거나 노출하지 않는다.
- 표본이 충분하지 않은 전향 코호트는 승격/퇴역을 단정하지 않고 `KEEP_OBSERVING` 으로 표시한다.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


SECTION_HEADER_RE = re.compile(r"^===\s*\[(?P<tag>[^\]]+)\]\s*(?P<title>.+?)\s*===\s*$")
QUERY_TIME_RE = re.compile(r"조회 시각 \(KST\):\s*(.+)")
PERIOD_RE = re.compile(r"평가 구간 \(KST\):\s*(.+)")

# 사전 등록된 최소 표본·안전 임계값
MIN_AB_CLOSED_TRADES_FOR_DECISION = 60
MIN_ALPHA6_H4_BARS = 900
EXPECTED_PROTECTED_66_TOTAL = 66
MAX_LEDGER_CHAIN_DIFF = 0.01
MAX_SESSION_AVAIL_DIFF = 0.01


@dataclass(frozen=True)
class GateCheck:
    """개별 안전·평가 게이트 판정 항목."""

    code: str
    name: str
    status: str  # PASS | WARN | FAIL
    detail: str


@dataclass(frozen=True)
class EvaluationSummary:
    """12월 종합 평가 리포트 파싱 및 기계적 판정 결과."""

    queried_at_kst: str | None
    period_kst: str | None
    overall_decision: str  # READY_FOR_JAN_REVIEW | HOLD_FOR_INVESTIGATION
    live_real_sessions: list[dict[str, str]]
    position_exits: list[dict[str, str]]
    order_settlement: list[dict[str, str]]
    ledger_chain: list[dict[str, str]]
    equity_snapshots: list[dict[str, str]]
    forward_ab: list[dict[str, str]]
    forward_vt: list[dict[str, str]]
    forward_alpha6: list[dict[str, str]]
    health_snapshots: list[dict[str, str]]
    btc_benchmark: dict[str, str] | None
    protected_66_counts: dict[str, int]
    gates: list[GateCheck] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


def _to_float(value: str | None) -> float | None:
    """문자열을 float로 변환한다. 빈 값이나 비숫자는 None."""
    if value is None:
        return None
    s = value.strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _to_int(value: str | None) -> int | None:
    """문자열을 int로 변환한다. 빈 값이나 비숫자는 None."""
    f = _to_float(value)
    if f is None:
        return None
    return int(round(f))


def parse_psql_table(lines: list[str]) -> list[dict[str, str]]:
    """psql 표준 텍스트 테이블(헤더 | 구분선 ---+--- | 행 | (N rows))을 딕셔너리 리스트로 파싱한다."""
    sep_idx: int | None = None
    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        if stripped and re.fullmatch(r"[-+]+", stripped) and "+" in stripped:
            sep_idx = idx
            break
    if sep_idx is None or sep_idx == 0:
        return []

    headers = [col.strip() for col in lines[sep_idx - 1].split("|")]
    rows: list[dict[str, str]] = []
    for raw in lines[sep_idx + 1 :]:
        stripped = raw.strip()
        if not stripped:
            break
        if re.fullmatch(r"\(\d+\s+rows?\)", stripped):
            break
        if "|" not in raw:
            break
        values = [col.strip() for col in raw.split("|")]
        if len(values) != len(headers):
            continue
        rows.append(dict(zip(headers, values)))
    return rows


def split_sections(text: str) -> dict[str, list[str]]:
    """리포트 원문을 `[1/7]`, `[2/7-A]` 등 섹션 태그별 라인 리스트로 분리한다."""
    sections: dict[str, list[str]] = {}
    current_tag: str | None = None
    for line in text.splitlines():
        m = SECTION_HEADER_RE.match(line.strip())
        if m:
            current_tag = m.group("tag").strip()
            sections[current_tag] = []
            continue
        if current_tag is not None:
            sections[current_tag].append(line)
    return sections


def evaluate_report_text(text: str) -> EvaluationSummary:
    """12월 말 종합 평가 리포트 텍스트를 파싱하고 게이트 판정·권고안을 생성한다."""
    queried_match = QUERY_TIME_RE.search(text)
    period_match = PERIOD_RE.search(text)
    queried_at_kst = queried_match.group(1).strip() if queried_match else None
    period_kst = period_match.group(1).strip() if period_match else None

    sections = split_sections(text)
    live_real_sessions = parse_psql_table(sections.get("1/7", []))
    position_exits = parse_psql_table(sections.get("2/7-A", []))
    order_settlement = parse_psql_table(sections.get("2/7-B", []))
    ledger_chain = parse_psql_table(sections.get("3/7", []))
    equity_snapshots = parse_psql_table(sections.get("4/7", []))
    forward_ab = parse_psql_table(sections.get("6/7-A", []))
    forward_vt = parse_psql_table(sections.get("6/7-B", []))
    forward_alpha6 = parse_psql_table(sections.get("6/7-C", []))
    health_snapshots = parse_psql_table(sections.get("7/7-A", []))
    btc_rows = parse_psql_table(sections.get("7/7-B", []))
    btc_benchmark = btc_rows[0] if btc_rows else None

    protected_rows = parse_psql_table(sections.get("7/7-C", []))
    protected_66_counts: dict[str, int] = {}
    for row in protected_rows:
        status = row.get("status", "UNKNOWN")
        cnt = _to_int(row.get("session_cnt")) or 0
        protected_66_counts[status] = protected_66_counts.get(status, 0) + cnt

    gates: list[GateCheck] = []
    recommendations: list[str] = []

    # Gate 0: 필수 안전 섹션 존재 여부 (Fail-Closed)
    required_tags = ("1/7", "2/7-B", "3/7", "4/7", "7/7-C")
    missing_tags = [tag for tag in required_tags if not sections.get(tag) or not parse_psql_table(sections.get(tag, []))]
    if not missing_tags:
        gates.append(GateCheck("G_SECTIONS", "필수 안전 섹션 구비", "PASS", f"필수 {len(required_tags)}개 섹션 모두 파싱 완료"))
    else:
        gates.append(
            GateCheck(
                "G_SECTIONS",
                "필수 안전 섹션 구비",
                "FAIL",
                f"필수 안전 섹션 누락 또는 빈 표: {', '.join(missing_tags)} — 불완전 리포트로 전환 불가",
            )
        )

    # Gate 1: 실거래 미결 주문 · 정산 대기 0건 (Fail-Closed: 행 누락·숫자 파싱 불가 시 FAIL)
    bad_settle_rows: list[str] = []
    unresolved_total = 0
    acct_pending_total = 0
    for r in order_settlement:
        u = _to_int(r.get("unresolved_cnt"))
        a = _to_int(r.get("acct_pending_cnt"))
        if u is None or a is None:
            bad_settle_rows.append(f"{r.get('kind','?')}#{r.get('sid','?')}(unresolved={r.get('unresolved_cnt')},acct={r.get('acct_pending_cnt')})")
        else:
            unresolved_total += u
            acct_pending_total += a
    if not order_settlement:
        gates.append(GateCheck("G_SETTLE", "실거래 미결 주문 · 정산 대기", "FAIL", "[2/7-B] 주문 정산 표 누락 — 확인 불가"))
    elif bad_settle_rows:
        gates.append(GateCheck("G_SETTLE", "실거래 미결 주문 · 정산 대기", "FAIL", "필드 해석 불가: " + ", ".join(bad_settle_rows)))
    elif unresolved_total == 0 and acct_pending_total == 0:
        gates.append(GateCheck("G_SETTLE", "실거래 미결 주문 · 정산 대기", "PASS", "미결 0건, 정산 대기 0건"))
    else:
        gates.append(
            GateCheck(
                "G_SETTLE",
                "실거래 미결 주문 · 정산 대기",
                "FAIL",
                f"미결 {unresolved_total}건, 정산 대기 {acct_pending_total}건 — 원인 해소 전 전환 보류",
            )
        )

    # Gate 2: FD02 자금 원장 체인 정합성 (Fail-Closed: 빈 표·숫자 파싱 불가 시 FAIL)
    bad_ledger: list[str] = []
    for r in ledger_chain:
        chain_diff = _to_float(r.get("chain_diff"))
        avail_diff = _to_float(r.get("vs_session_avail"))
        null_anchor = _to_int(r.get("null_anchor_cnt"))
        if (
            chain_diff is None
            or abs(chain_diff) > MAX_LEDGER_CHAIN_DIFF
            or avail_diff is None
            or abs(avail_diff) > MAX_SESSION_AVAIL_DIFF
            or null_anchor is None
            or null_anchor > 0
        ):
            bad_ledger.append(f"{r.get('kind')}#{r.get('sid')}(chain={r.get('chain_diff')},avail={r.get('vs_session_avail')},null={r.get('null_anchor_cnt')})")
    if not ledger_chain:
        gates.append(GateCheck("G_LEDGER", "FD02 자금 원장 체인 정합성", "FAIL", "[3/7] 원장 체인 표 누락 — 확인 불가"))
    elif not bad_ledger:
        gates.append(GateCheck("G_LEDGER", "FD02 자금 원장 체인 정합성", "PASS", f"검증 {len(ledger_chain)}세션 오차 0.00"))
    else:
        gates.append(GateCheck("G_LEDGER", "FD02 자금 원장 체인 정합성", "FAIL", "불일치/해석 불가: " + ", ".join(bad_ledger)))

    # Gate 3: FD03 자산 곡선 미판정 공백 (Fail-Closed: 빈 표·비숫자 시 FAIL)
    bad_equity_rows: list[str] = []
    unjudged_total = 0
    for r in equity_snapshots:
        uj = _to_int(r.get("unjudged_cnt"))
        if uj is None:
            bad_equity_rows.append(f"{r.get('kind','?')}#{r.get('sid','?')}(unjudged={r.get('unjudged_cnt')})")
        else:
            unjudged_total += uj
    if not equity_snapshots:
        gates.append(GateCheck("G_EQUITY", "FD03 자산 곡선 미판정 공백", "FAIL", "[4/7] 자산 곡선 표 누락 — 확인 불가"))
    elif bad_equity_rows:
        gates.append(GateCheck("G_EQUITY", "FD03 자산 곡선 미판정 공백", "FAIL", "필드 해석 불가: " + ", ".join(bad_equity_rows)))
    elif unjudged_total == 0:
        gates.append(GateCheck("G_EQUITY", "FD03 자산 곡선 미판정 공백", "PASS", f"미판정 0건 ({len(equity_snapshots)}세션)"))
    else:
        gates.append(GateCheck("G_EQUITY", "FD03 자산 곡선 미판정 공백", "WARN", f"미판정 스냅샷 {unjudged_total}건 확인 필요"))

    # Gate 4: 보호 66세션 생존 합계(66/66, 성과 비열람)
    protected_total = sum(protected_66_counts.values())
    if protected_total == EXPECTED_PROTECTED_66_TOTAL:
        gates.append(
            GateCheck(
                "G_PROT66",
                "보호 66세션(#522..587) 생존 건수",
                "PASS",
                f"합계 {protected_total}/{EXPECTED_PROTECTED_66_TOTAL} ({protected_66_counts})",
            )
        )
    else:
        gates.append(
            GateCheck(
                "G_PROT66",
                "보호 66세션(#522..587) 생존 건수",
                "FAIL",
                f"합계 {protected_total} != 기대 {EXPECTED_PROTECTED_66_TOTAL}",
            )
        )

    # Gate 5: 전향 Track A (A/B F1+F2) 표본 충분성
    ab_closed_min = min((_to_int(r.get("closed_trades")) or 0 for r in forward_ab), default=0)
    if len(forward_ab) < 2:
        gates.append(GateCheck("G_FWD_AB", "전향 Track A (H1 A/B 9쌍)", "WARN", "A/B 비교 행 누락"))
    elif ab_closed_min < MIN_AB_CLOSED_TRADES_FOR_DECISION:
        gates.append(
            GateCheck(
                "G_FWD_AB",
                "전향 Track A (H1 A/B 9쌍)",
                "WARN",
                f"최소 청산 {ab_closed_min}건 < 판정 기준 {MIN_AB_CLOSED_TRADES_FOR_DECISION}건 → KEEP_OBSERVING (조기 승격·퇴역 금지)",
            )
        )
        recommendations.append("Track A (F1+F2 A/B): 표본 60건 미만 — 1월에도 18세션 무변경 관찰 유지")
    else:
        gates.append(GateCheck("G_FWD_AB", "전향 Track A (H1 A/B 9쌍)", "PASS", f"최소 청산 {ab_closed_min}건으로 정식 판정 가능"))

    # Gate 6: 전향 Track B (Arm C VolTarget) 축소 진입 실증 여부
    arm_c_row = next((r for r in forward_vt if "ARM_C" in r.get("arm", "")), None)
    scaled_cnt = _to_int(arm_c_row.get("scaled_down_entries")) if arm_c_row else 0
    if arm_c_row and (scaled_cnt or 0) > 0:
        gates.append(GateCheck("G_FWD_VT", "전향 Track B (Arm C VolTarget 2.5%)", "PASS", f"축소 진입 실증 {scaled_cnt}건 확인"))
    else:
        gates.append(GateCheck("G_FWD_VT", "전향 Track B (Arm C VolTarget 2.5%)", "WARN", "축소 진입 표본 0건 — 관찰 지속"))

    # Gate 7: 전향 Track C (Alpha #6 H4) 900봉 충족 여부
    alpha6_min_bars = min((_to_int(r.get("h4_bars")) or 0 for r in forward_alpha6), default=0)
    alpha6_running = sum(1 for r in forward_alpha6 if r.get("status") == "RUNNING")
    if len(forward_alpha6) == 4 and alpha6_running == 4 and alpha6_min_bars >= MIN_ALPHA6_H4_BARS:
        gates.append(
            GateCheck(
                "G_ALPHA6",
                "전향 Track C (Alpha #6 H4 4종목)",
                "PASS",
                f"4/4 RUNNING, 최소 H4 {alpha6_min_bars}봉 >= {MIN_ALPHA6_H4_BARS}봉",
            )
        )
    else:
        gates.append(
            GateCheck(
                "G_ALPHA6",
                "전향 Track C (Alpha #6 H4 4종목)",
                "WARN",
                f"대상 {len(forward_alpha6)}종목 · RUNNING {alpha6_running} · 최소 {alpha6_min_bars}봉",
            )
        )

    # 최종 판정 및 권고안 생성
    has_fail = any(g.status == "FAIL" for g in gates)
    overall_decision = "HOLD_FOR_INVESTIGATION" if has_fail else "READY_FOR_JAN_REVIEW"

    if has_fail:
        recommendations.insert(0, "안전/정합성 FAIL 게이트 존재 — 1월 자본 확대·백엔드 배포 전 원인 조사 필수")
    else:
        recommendations.insert(
            0,
            "실거래 정산·원장·보호 66세션 안전 게이트 전원 PASS — 1월 실전 지속 운용 검토 가능 (보호 66세션은 사전등록 규율에 따라 3팔 200거래 도달 또는 2027-04-01까지 성과 비열람 유지)",
        )

    if btc_benchmark and btc_benchmark.get("btc_bh_ret_pct"):
        recommendations.append(
            f"12월 BTC 단순 보유 수익률 기준선: {btc_benchmark['btc_bh_ret_pct']}% (실거래 방어력 비교 참고)"
        )

    return EvaluationSummary(
        queried_at_kst=queried_at_kst,
        period_kst=period_kst,
        overall_decision=overall_decision,
        live_real_sessions=live_real_sessions,
        position_exits=position_exits,
        order_settlement=order_settlement,
        ledger_chain=ledger_chain,
        equity_snapshots=equity_snapshots,
        forward_ab=forward_ab,
        forward_vt=forward_vt,
        forward_alpha6=forward_alpha6,
        health_snapshots=health_snapshots,
        btc_benchmark=btc_benchmark,
        protected_66_counts=protected_66_counts,
        gates=gates,
        recommendations=recommendations,
    )


def render_markdown(summary: EvaluationSummary) -> str:
    """파싱·판정 결과를 사람이 읽기 쉬운 한국어 Markdown 리포트로 렌더링한다."""
    lines: list[str] = [
        "# 12월 말 종합 평가 자동 판정 요약",
        "",
        f"- **조회 시각 (KST):** {summary.queried_at_kst or '미확인'}",
        f"- **평가 구간 (KST):** {summary.period_kst or '미확인'}",
        f"- **종합 게이트 판정:** `{summary.overall_decision}`",
        "",
        "## 1. 안전 · 표본 게이트 판정표",
        "",
        "| 코드 | 항목 | 판정 | 근거 |",
        "|---|---|---|---|",
    ]
    for g in summary.gates:
        lines.append(f"| `{g.code}` | {g.name} | **{g.status}** | {g.detail} |")

    lines.extend(["", "## 2. 핵심 권고안", ""])
    for rec in summary.recommendations:
        lines.append(f"- {rec}")

    lines.extend(["", "## 3. 실거래(LIVE · DYNAMIC REAL) 12월 요약", ""])
    if summary.live_real_sessions:
        lines.append("| 구분 | ID | 상태 | 전략 | 초기(원) | 현재(원) | 장부손익(원) | 청산건 |")
        lines.append("|---|---|---|---|---:|---:|---:|---:|")
        for r in summary.live_real_sessions:
            lines.append(
                f"| {r.get('kind','')} | #{r.get('id','')} | {r.get('status','')} | {r.get('strategy_type','')} "
                f"| {r.get('init_krw','')} | {r.get('asset_krw','')} | {r.get('eq_diff_krw','')} | {r.get('closed_cnt','')} |"
            )
    else:
        lines.append("- 실거래 세션 행 없음")

    lines.extend(["", "## 4. 전향 모의 3트랙 요약 (보호 66세션 성과 비포함)", ""])
    if summary.forward_ab:
        lines.append("### Track A — H1 A/B 9쌍")
        for r in summary.forward_ab:
            lines.append(
                f"- `{r.get('arm')}`: 구동 {r.get('running')} · 청산 {r.get('closed_trades')}건 · 에쿼티 수익률 `{r.get('eq_ret_pct')}%` (`{r.get('total_eq_pnl_krw')}원`)"
            )
    if summary.forward_vt:
        lines.append("### Track B — Arm B vs Arm C (VolTarget 2.5%)")
        for r in summary.forward_vt:
            lines.append(
                f"- `{r.get('arm')}`: 구동 {r.get('running')} · 진입 {r.get('entries_t0')} · 축소진입 {r.get('scaled_down_entries')} · 평균투입 `{r.get('avg_inv_krw')}원`"
            )
    if summary.forward_alpha6:
        lines.append("### Track C — Alpha #6 (H4_TREND_EXPANSION)")
        for r in summary.forward_alpha6:
            lines.append(
                f"- `PAPER #{r.get('id')}` ({r.get('coin_pair')}): {r.get('status')} · 청산 {r.get('closed_cnt')}건 · H4 `{r.get('h4_bars')}봉`"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI 진입점."""
    parser = argparse.ArgumentParser(description="12월 말 종합 평가 리포트 오프라인 자동 파서")
    parser.add_argument("input_path", type=Path, help="report_december_evaluation_prod.ps1 저장 텍스트 경로")
    parser.add_argument("--out-json", type=Path, default=None, help="JSON 결과 저장 경로")
    parser.add_argument("--out-md", type=Path, default=None, help="Markdown 요약 저장 경로")
    args = parser.parse_args(argv)

    text = args.input_path.read_text(encoding="utf-8")
    summary = evaluate_report_text(text)

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(asdict(summary), ensure_ascii=False, indent=2), encoding="utf-8")

    md = render_markdown(summary)
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md, encoding="utf-8")
    else:
        print(md)

    return 0 if summary.overall_decision == "READY_FOR_JAN_REVIEW" else 2


if __name__ == "__main__":
    raise SystemExit(main())
