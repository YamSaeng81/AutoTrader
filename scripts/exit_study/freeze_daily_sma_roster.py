"""DAILY_SMA20 23:00 UTC 일봉 마감 20일 창 결측 HOLD 사전 필터(B1) 동결 스크립트.

백테스트 실행 전에 동결된 업비트 H1 캔들 캐시(`scripts/exit_study/cache/*.json.gz`)의
타임스탬프만 읽어, `DailySmaTrendStrategy`와 동일한 조건(최근 20일 중 하루라도
23:00 UTC 마감봉이 누락되면 강제 HOLD)으로 코인·구간별 결측 HOLD 비율을 산출하고
`<= 10.0%` 통과 공식 로스터(`Panel G_strict`)를 사전 동결한다.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

SMA_DAYS: int = 20
CLOSE_HOUR_UTC: int = 23
MAX_MISSING_HOLD_RATE: float = 0.10

DEV_START = date(2022, 1, 1)
DEV_END_EXCL = date(2026, 1, 1)
HOLDOUT_START = date(2026, 1, 1)
HOLDOUT_END_EXCL = date(2026, 12, 7)


@dataclass(frozen=True)
class DailyCloseWindowStats:
    """단일 코인·구간의 23:00 UTC 마감봉 및 20일 창 결측 HOLD 통계."""

    total_days: int
    present_close_days: int
    missing_close_days: int
    valid_sma20_days: int
    missing_hold_days: int
    missing_hold_rate: float
    passes_10pct_filter: bool


def extract_daily_close_dates(candles: list[dict[str, Any]]) -> set[date]:
    """H1 캔들 목록에서 23:00 UTC 마감봉이 존재하는 UTC 날짜 집합을 추출한다."""
    close_dates: set[date] = set()
    for candle in candles:
        t_raw = candle.get("t")
        if not isinstance(t_raw, str):
            continue
        dt = datetime.fromisoformat(t_raw.replace("Z", "+00:00")).astimezone(timezone.utc)
        if dt.hour == CLOSE_HOUR_UTC:
            close_dates.add(dt.date())
    return close_dates


def compute_window_missing_hold_stats(
    close_dates: set[date],
    start_date: date,
    end_date_excl: date,
    sma_days: int = SMA_DAYS,
    max_missing_hold_rate: float = MAX_MISSING_HOLD_RATE,
) -> DailyCloseWindowStats:
    """구간 `[start_date, end_date_excl)` 내 매일의 20일 창 결측 HOLD 통계를 계산한다.

    Args:
        close_dates: 해당 코인에 23:00 UTC 마감봉이 존재하는 날짜 집합(워밍업 포함).
        start_date: 구간 시작일(포함).
        end_date_excl: 구간 종료일(미포함).
        sma_days: 연속 필요 일봉 개수(기본 20).
        max_missing_hold_rate: 공식 패널 허용 최대 결측 HOLD 비율(기본 0.10).

    Returns:
        DailyCloseWindowStats 인스턴스.
    """
    total_days = (end_date_excl - start_date).days
    if total_days <= 0:
        raise ValueError(f"유효하지 않은 구간입니다: {start_date} ~ {end_date_excl}")

    present_close_days = 0
    valid_sma20_days = 0
    for offset in range(total_days):
        d = start_date + timedelta(days=offset)
        if d in close_dates:
            present_close_days += 1
        # DailySmaTrendStrategy.java:86-90과 동일: today - 0 .. today - (sma_days - 1) 모두 필요
        if all((d - timedelta(days=k)) in close_dates for k in range(sma_days)):
            valid_sma20_days += 1

    missing_close_days = total_days - present_close_days
    missing_hold_days = total_days - valid_sma20_days
    missing_hold_rate = missing_hold_days / total_days
    return DailyCloseWindowStats(
        total_days=total_days,
        present_close_days=present_close_days,
        missing_close_days=missing_close_days,
        valid_sma20_days=valid_sma20_days,
        missing_hold_days=missing_hold_days,
        missing_hold_rate=round(missing_hold_rate, 6),
        passes_10pct_filter=(missing_hold_rate <= max_missing_hold_rate),
    )


def freeze_daily_sma_roster(
    base_roster_path: Path,
    cache_dir: Path,
    out_json_path: Path,
    out_md_path: Path,
) -> dict[str, Any]:
    """기존 동결 로스터와 H1 캐시로부터 B1 결측 HOLD 사전 필터 결과를 산출·동결한다."""
    base_roster = json.loads(base_roster_path.read_text(encoding="utf-8"))
    base_dev_g: list[str] = list(base_roster["panel_g_dev"])
    base_ho_g: list[str] = list(base_roster["panel_g_holdout"])
    panel_m: list[str] = list(base_roster.get("panel_m") or base_roster["panel_m_dev"])

    all_markets = sorted(set(base_dev_g) | set(base_ho_g) | set(panel_m))
    per_market: dict[str, dict[str, Any]] = {}

    for market in all_markets:
        gz_path = cache_dir / f"{market}.json.gz"
        with gzip.open(gz_path, "rt", encoding="utf-8") as f:
            payload = json.load(f)
        close_dates = extract_daily_close_dates(payload.get("candles", []))
        dev_stats = compute_window_missing_hold_stats(close_dates, DEV_START, DEV_END_EXCL)
        ho_stats = compute_window_missing_hold_stats(close_dates, HOLDOUT_START, HOLDOUT_END_EXCL)
        per_market[market] = {
            "in_base_dev_g": market in base_dev_g,
            "in_base_holdout_g": market in base_ho_g,
            "in_panel_m": market in panel_m,
            "dev": asdict(dev_stats),
            "holdout": asdict(ho_stats),
        }

    panel_g_dev_strict = [
        m for m in base_dev_g if per_market[m]["dev"]["passes_10pct_filter"]
    ]
    panel_g_dev_excluded = [
        m for m in base_dev_g if not per_market[m]["dev"]["passes_10pct_filter"]
    ]
    panel_g_holdout_strict = [
        m for m in base_ho_g if per_market[m]["holdout"]["passes_10pct_filter"]
    ]
    panel_g_holdout_excluded = [
        m for m in base_ho_g if not per_market[m]["holdout"]["passes_10pct_filter"]
    ]

    result: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_roster_sha256": hashlib.sha256(base_roster_path.read_bytes()).hexdigest(),
        "sma_days": SMA_DAYS,
        "close_hour_utc": CLOSE_HOUR_UTC,
        "max_missing_hold_rate": MAX_MISSING_HOLD_RATE,
        "panel_g_dev_all": base_dev_g,
        "panel_g_dev_strict": panel_g_dev_strict,
        "panel_g_dev_excluded": panel_g_dev_excluded,
        "panel_g_holdout_all": base_ho_g,
        "panel_g_holdout_strict": panel_g_holdout_strict,
        "panel_g_holdout_excluded": panel_g_holdout_excluded,
        "panel_m": panel_m,
        "panel_m_exbtc": [m for m in panel_m if m != "KRW-BTC"],
        "per_market": per_market,
    }

    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    out_json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 요약 마크다운 작성
    lines = [
        "# `DAILY_SMA20` B1 23:00 UTC 마감봉 20일 창 결측 HOLD 사전 동결 요약",
        "",
        f"- 생성 시각(UTC): `{result['generated_at_utc']}`",
        f"- 기준 로스터 SHA-256: `{result['source_roster_sha256']}`",
        f"- 필터 기준: 최근 `{SMA_DAYS}`일 중 하루라도 `23:00 UTC` 마감봉 누락 시 강제 `HOLD` → 구간별 결측 HOLD 비율 **`≤ {MAX_MISSING_HOLD_RATE*100:.1f}%`** 통과",
        "",
        "## 요약 로스터",
        f"- **`Panel G_strict` (Dev):** `{len(panel_g_dev_strict)} / {len(base_dev_g)}종` 통과 (제외: `{', '.join(panel_g_dev_excluded) or '없음'}`)",
        f"- **`Panel G_strict` (Hold-out):** `{len(panel_g_holdout_strict)} / {len(base_ho_g)}종` 통과 (제외: `{', '.join(panel_g_holdout_excluded) or '없음'}`)",
        f"- **`Panel M_exBTC` (보조 3종):** `{', '.join(result['panel_m_exbtc'])}`",
        "",
        "## 코인별 결측 HOLD 일수 및 비율",
        "",
        "| 코인 | 패널 | Dev 23:00 누락일 | Dev 결측 HOLD일 / 1,461일 (%) | Dev 통과 | Hold-out 23:00 누락일 | Hold-out 결측 HOLD일 / 340일 (%) | Hold-out 통과 |",
        "|---|---|---:|---:|---|---:|---:|---|",
    ]
    for m in all_markets:
        info = per_market[m]
        panel_lbl = "M" if info["in_panel_m"] else ("G" if info["in_base_dev_g"] else "G(HO)")
        d = info["dev"]
        h = info["holdout"]
        d_pass = "PASS" if (info["in_base_dev_g"] and d["passes_10pct_filter"]) else ("EXCL(base)" if not info["in_base_dev_g"] and not info["in_panel_m"] else ("PASS" if d["passes_10pct_filter"] else "EXCL(>10%)"))
        h_pass = "PASS" if h["passes_10pct_filter"] else "EXCL(>10%)"
        lines.append(
            f"| {m} | {panel_lbl} | {d['missing_close_days']} | {d['missing_hold_days']} ({d['missing_hold_rate']*100:.2f}%) | {d_pass} | "
            f"{h['missing_close_days']} | {h['missing_hold_days']} ({h['missing_hold_rate']*100:.2f}%) | {h_pass} |"
        )
    out_md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


def main() -> None:
    root = Path(__file__).resolve().parent
    freeze_daily_sma_roster(
        base_roster_path=root / "frozen" / "roster_freeze.json",
        cache_dir=root / "cache",
        out_json_path=root / "frozen" / "daily_sma_roster_freeze.json",
        out_md_path=root / "frozen" / "DAILY_SMA_ROSTER_FREEZE_SUMMARY.md",
    )


if __name__ == "__main__":
    main()
