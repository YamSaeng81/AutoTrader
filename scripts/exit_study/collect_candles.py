# -*- coding: utf-8 -*-
"""업비트 공개 H1 캔들 수집기 및 사전 로스터 동결 도구.

사전 등록 문서(docs/EXIT_EXPERIMENT_PREREG_20261208.md §3) 기준으로
Panel G(22종) + Panel M(4종)의 H1 캔들을 업비트 공개 시세 API에서 수집하여
로컬 캐시(`scripts/exit_study/cache/*.json.gz`)에 저장하고,
백테스트 실행 전에 SHA256SUMS 및 Dev/Hold-out 50% 유효봉 필터 로스터를
`scripts/exit_study/frozen/` 아래에 동결 기록한다.

실행 예:
    python scripts/exit_study/collect_candles.py
    python scripts/exit_study/collect_candles.py --force
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Final, Iterable, Mapping, Optional, Protocol, Sequence

import requests

# ── 사전 등록 고정 상수 (docs/EXIT_EXPERIMENT_PREREG_20261208.md §3) ──────────

PANEL_G_MARKETS: Final[tuple[str, ...]] = (
    "KRW-IOTA",
    "KRW-WAVES",
    "KRW-CRO",
    "KRW-ONG",
    "KRW-SC",
    "KRW-POLYX",
    "KRW-NEAR",
    "KRW-WAXP",
    "KRW-BCH",
    "KRW-CVC",
    "KRW-POWR",
    "KRW-T",
    "KRW-ANKR",
    "KRW-DKA",
    "KRW-GLM",
    "KRW-HIVE",
    "KRW-PUNDIX",
    "KRW-ELF",
    "KRW-BLAST",
    "KRW-JUP",
    "KRW-G",
    "KRW-INJ",
)

PANEL_M_MARKETS: Final[tuple[str, ...]] = (
    "KRW-BTC",
    "KRW-ETH",
    "KRW-SOL",
    "KRW-XRP",
)

FETCH_START_UTC: Final[datetime] = datetime(2021, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
DEV_START_UTC: Final[datetime] = datetime(2022, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
DEV_END_UTC: Final[datetime] = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
HOLDOUT_START_UTC: Final[datetime] = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
HOLDOUT_END_UTC: Final[datetime] = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)

WARMUP_BARS_REQUIRED: Final[int] = 500
MIN_VALID_BAR_RATIO: Final[float] = 0.50

UPBIT_H1_URL: Final[str] = "https://api.upbit.com/v1/candles/minutes/60"
DEFAULT_SLEEP_SEC: Final[float] = 0.12
MAX_RETRIES: Final[int] = 6
REQUEST_TIMEOUT_SEC: Final[int] = 25

SCRIPT_DIR: Final[Path] = Path(__file__).resolve().parent
DEFAULT_CACHE_DIR: Final[Path] = SCRIPT_DIR / "cache"
DEFAULT_FROZEN_DIR: Final[Path] = SCRIPT_DIR / "frozen"

_REMAINING_SEC_PATTERN: Final[re.Pattern[str]] = re.compile(r"sec=(\d+)")


class HttpResponseLike(Protocol):
    """HTTP 응답 객체 인터페이스 (테스트 목 주입용)."""

    status_code: int
    headers: Mapping[str, str]
    text: str

    def json(self) -> Any:
        """JSON 본문 디코딩."""
        ...


class HttpSessionLike(Protocol):
    """HTTP 세션 인터페이스 (테스트 목 주입용)."""

    def get(
        self,
        url: str,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
        timeout: int = REQUEST_TIMEOUT_SEC,
    ) -> HttpResponseLike:
        """GET 요청 전송."""
        ...


@dataclass(frozen=True)
class NormalizedCandle:
    """정규화된 H1 캔들 1봉 표현 (보간 없음)."""

    time_utc: datetime
    open: str
    high: str
    low: str
    close: str
    volume: str

    def to_json_dict(self) -> dict[str, str]:
        """캐시 JSON 직렬화용 딕셔너리를 반환한다."""
        return {
            "t": format_utc(self.time_utc),
            "o": self.open,
            "h": self.high,
            "l": self.low,
            "c": self.close,
            "v": self.volume,
        }


@dataclass(frozen=True)
class CollectedMarketData:
    """단일 종목의 수집 결과 및 메타데이터."""

    market: str
    panel: str
    status: str
    timeframe: str
    fetch_start_utc: datetime
    eval_end_utc: datetime
    fetched_at_utc: datetime
    duplicates_removed: int
    candles: tuple[NormalizedCandle, ...]
    error_detail: Optional[str] = None


@dataclass(frozen=True)
class MarketRosterStats:
    """종목별 데이터 품질 및 Dev/Hold-out 유효봉 판정 통계."""

    market: str
    panel: str
    status: str
    total_bars: int
    first_bar_utc: Optional[str]
    last_bar_utc: Optional[str]
    warmup_before_dev: int
    warmup_before_holdout: int
    dev_bars: int
    dev_expected: int
    dev_valid_ratio: float
    dev_missing_pct: float
    dev_in_span_missing_pct: float
    holdout_bars: int
    holdout_expected: int
    holdout_valid_ratio: float
    holdout_missing_pct: float
    holdout_in_span_missing_pct: float
    early_end_dev: bool
    early_end_holdout: bool
    pass_dev: bool
    pass_holdout: bool

    def to_dict(self) -> dict[str, Any]:
        """JSON 직렬화를 위해 사전으로 변환한다."""
        return {
            "market": self.market,
            "panel": self.panel,
            "status": self.status,
            "total_bars": self.total_bars,
            "first_bar_utc": self.first_bar_utc,
            "last_bar_utc": self.last_bar_utc,
            "warmup_before_dev": self.warmup_before_dev,
            "warmup_before_holdout": self.warmup_before_holdout,
            "dev_bars": self.dev_bars,
            "dev_expected": self.dev_expected,
            "dev_valid_ratio": round(self.dev_valid_ratio, 6),
            "dev_missing_pct": round(self.dev_missing_pct, 4),
            "dev_in_span_missing_pct": round(self.dev_in_span_missing_pct, 4),
            "holdout_bars": self.holdout_bars,
            "holdout_expected": self.holdout_expected,
            "holdout_valid_ratio": round(self.holdout_valid_ratio, 6),
            "holdout_missing_pct": round(self.holdout_missing_pct, 4),
            "holdout_in_span_missing_pct": round(self.holdout_in_span_missing_pct, 4),
            "early_end_dev": self.early_end_dev,
            "early_end_holdout": self.early_end_holdout,
            "pass_dev": self.pass_dev,
            "pass_holdout": self.pass_holdout,
        }


def format_utc(dt: datetime) -> str:
    """UTC datetime을 `YYYY-MM-DDTHH:MM:SSZ` 문자열로 포맷한다."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text: str) -> datetime:
    """ISO UTC 문자열을 tz-aware UTC datetime으로 파싱한다."""
    normalized = text.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_decimal_str(value: Any) -> str:
    """수치를 과학적 표기 없는 정확한 소수 문자열로 변환한다."""
    dec = Decimal(str(value))
    if dec == 0:
        return "0"
    text = format(dec, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def all_target_markets() -> list[tuple[str, str]]:
    """전체 수집 대상 `(panel, market)` 목록을 반환한다."""
    items: list[tuple[str, str]] = [("G", m) for m in PANEL_G_MARKETS]
    items.extend(("M", m) for m in PANEL_M_MARKETS)
    return items


def parse_remaining_sec(header_value: Optional[str]) -> Optional[int]:
    """업비트 `Remaining-Req` 헤더에서 남은 초당 호출 여유 건수를 추출한다."""
    if not header_value:
        return None
    match = _REMAINING_SEC_PATTERN.search(header_value)
    if not match:
        return None
    return int(match.group(1))


def fetch_market_h1_candles(
    market: str,
    panel: str,
    fetch_start: datetime = FETCH_START_UTC,
    eval_end: datetime = HOLDOUT_END_UTC,
    session: Optional[HttpSessionLike] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    base_sleep_sec: float = DEFAULT_SLEEP_SEC,
    now_fn: Optional[Callable[[], datetime]] = None,
) -> CollectedMarketData:
    """업비트 공개 API에서 단일 마켓의 H1 캔들을 역방향 페이지네이션으로 수집한다.

    Args:
        market: 업비트 마켓 코드 (예: ``KRW-BTC``).
        panel: 소속 패널(``G`` 또는 ``M``).
        fetch_start: 포함 시작 경계(UTC).
        eval_end: 배타 종료 경계(UTC).
        session: HTTP 세션(주입하지 않으면 ``requests.Session`` 사용).
        sleep_fn: 대기 함수(테스트 주입용).
        base_sleep_sec: 요청 간 기본 대기 시간(초).
        now_fn: 현재 UTC 시각 제공 함수(테스트 주입용).

    Returns:
        중복 제거 및 시간 오름차순 정렬된 수집 결과(결측 봉은 보간하지 않음).
    """
    http = session if session is not None else requests.Session()
    current_time_fn = now_fn if now_fn is not None else lambda: datetime.now(timezone.utc)
    fetched_at = current_time_fn()

    rows_by_time: dict[datetime, NormalizedCandle] = {}
    duplicates_removed = 0
    cursor_to = eval_end
    prev_oldest: Optional[datetime] = None

    while True:
        params = {
            "market": market,
            "count": 200,
            "to": format_utc(cursor_to),
        }
        headers = {"Accept": "application/json"}

        response: Optional[HttpResponseLike] = None
        last_error: Optional[Exception] = None
        for attempt in range(MAX_RETRIES):
            try:
                resp = http.get(
                    UPBIT_H1_URL,
                    params=params,
                    headers=headers,
                    timeout=REQUEST_TIMEOUT_SEC,
                )
                if resp.status_code == 404:
                    return CollectedMarketData(
                        market=market,
                        panel=panel,
                        status="DELISTED_OR_404",
                        timeframe="H1",
                        fetch_start_utc=fetch_start,
                        eval_end_utc=eval_end,
                        fetched_at_utc=fetched_at,
                        duplicates_removed=0,
                        candles=(),
                        error_detail=f"HTTP 404: {resp.text[:200]}",
                    )
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                if resp.status_code != 200:
                    raise RuntimeError(f"예상치 못한 HTTP 상태 {resp.status_code}: {resp.text[:200]}")
                response = resp
                break
            except Exception as exc:
                last_error = exc
                if attempt + 1 >= MAX_RETRIES:
                    break
                backoff = min(16.0, 0.5 * (2**attempt))
                sleep_fn(backoff)

        if response is None:
            raise RuntimeError(f"{market} 캔들 수집 실패(to={format_utc(cursor_to)}): {last_error}")

        payload = response.json()
        if not isinstance(payload, list) or not payload:
            break

        page_times: list[datetime] = []
        for item in payload:
            candle_time = parse_utc(item["candle_date_time_utc"])
            page_times.append(candle_time)
            if fetch_start <= candle_time < eval_end:
                if candle_time in rows_by_time:
                    duplicates_removed += 1
                    continue
                rows_by_time[candle_time] = NormalizedCandle(
                    time_utc=candle_time,
                    open=format_decimal_str(item["opening_price"]),
                    high=format_decimal_str(item["high_price"]),
                    low=format_decimal_str(item["low_price"]),
                    close=format_decimal_str(item["trade_price"]),
                    volume=format_decimal_str(item["candle_acc_trade_volume"]),
                )

        oldest = min(page_times)
        if oldest <= fetch_start:
            break
        if prev_oldest is not None and oldest >= prev_oldest:
            # 페이지 경계가 진전되지 않을 때 무한 루프 방지
            break
        prev_oldest = oldest
        cursor_to = oldest

        remaining_sec = parse_remaining_sec(response.headers.get("Remaining-Req"))
        if remaining_sec is not None and remaining_sec <= 2:
            sleep_fn(max(base_sleep_sec, 1.0))
        elif base_sleep_sec > 0:
            sleep_fn(base_sleep_sec)

    sorted_candles = tuple(rows_by_time[t] for t in sorted(rows_by_time))
    return CollectedMarketData(
        market=market,
        panel=panel,
        status="OK",
        timeframe="H1",
        fetch_start_utc=fetch_start,
        eval_end_utc=eval_end,
        fetched_at_utc=fetched_at,
        duplicates_removed=duplicates_removed,
        candles=sorted_candles,
        error_detail=None,
    )


def cache_file_path(cache_dir: Path, market: str) -> Path:
    """종목별 gzip JSON 캐시 파일 경로를 반환한다."""
    return cache_dir / f"{market}.json.gz"


def write_market_cache(data: CollectedMarketData, cache_dir: Path) -> Path:
    """수집된 캔들을 스트리밍 파싱 친화적인 `.json.gz` 포맷으로 저장한다."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_path = cache_file_path(cache_dir, data.market)
    tmp_path = cache_dir / f".{data.market}.json.gz.tmp"

    lines: list[str] = [
        "{",
        f'  "market": {json.dumps(data.market)},',
        f'  "panel": {json.dumps(data.panel)},',
        f'  "status": {json.dumps(data.status)},',
        f'  "timeframe": {json.dumps(data.timeframe)},',
        f'  "fetch_start_utc": {json.dumps(format_utc(data.fetch_start_utc))},',
        f'  "eval_end_utc": {json.dumps(format_utc(data.eval_end_utc))},',
        f'  "fetched_at_utc": {json.dumps(format_utc(data.fetched_at_utc))},',
        f'  "duplicates_removed": {data.duplicates_removed},',
        f'  "error_detail": {json.dumps(data.error_detail)},',
        '  "candles": [',
    ]
    total = len(data.candles)
    for idx, c in enumerate(data.candles):
        comma = "," if idx + 1 < total else ""
        row_json = json.dumps(c.to_json_dict(), separators=(",", ":"))
        lines.append(f"    {row_json}{comma}")
    lines.append("  ]")
    lines.append("}")

    payload = ("\n".join(lines) + "\n").encode("utf-8")
    with gzip.open(tmp_path, "wb") as gz:
        gz.write(payload)
    tmp_path.replace(out_path)
    return out_path


def read_market_cache(path: Path) -> CollectedMarketData:
    """`.json.gz` 캐시 파일을 읽어 `CollectedMarketData`로 복원한다."""
    with gzip.open(path, "rt", encoding="utf-8") as gz:
        obj = json.load(gz)

    candles = tuple(
        NormalizedCandle(
            time_utc=parse_utc(item["t"]),
            open=str(item["o"]),
            high=str(item["h"]),
            low=str(item["l"]),
            close=str(item["c"]),
            volume=str(item["v"]),
        )
        for item in obj.get("candles", [])
    )
    return CollectedMarketData(
        market=str(obj["market"]),
        panel=str(obj["panel"]),
        status=str(obj["status"]),
        timeframe=str(obj.get("timeframe", "H1")),
        fetch_start_utc=parse_utc(obj["fetch_start_utc"]),
        eval_end_utc=parse_utc(obj["eval_end_utc"]),
        fetched_at_utc=parse_utc(obj["fetched_at_utc"]),
        duplicates_removed=int(obj.get("duplicates_removed", 0)),
        candles=candles,
        error_detail=obj.get("error_detail"),
    )


def expected_hourly_bars(start_utc: datetime, end_utc: datetime) -> int:
    """반열린 구간 ``[start_utc, end_utc)``의 기대 H1 봉 개수를 계산한다."""
    delta_hours = int((end_utc - start_utc).total_seconds() // 3600)
    return max(0, delta_hours)


def _compute_in_span_missing_pct(
    times_in_period: Sequence[datetime],
    period_start: datetime,
    period_end: datetime,
) -> float:
    """해당 구간 내 실제 관측 시작~종료 사이 내부 결측률(%)을 계산한다."""
    if not times_in_period:
        return 100.0
    span_start = max(period_start, times_in_period[0])
    span_end_inclusive = min(period_end - timedelta(hours=1), times_in_period[-1])
    span_expected = int((span_end_inclusive - span_start).total_seconds() // 3600) + 1
    if span_expected <= 0:
        return 0.0
    missing = max(0, span_expected - len(times_in_period))
    return (missing / span_expected) * 100.0


def evaluate_market_stats(data: CollectedMarketData) -> MarketRosterStats:
    """수집된 단일 마켓 캔들로부터 Dev/Hold-out 결측률과 50% 유효봉 필터 통과 여부를 산출한다."""
    all_times = [c.time_utc for c in data.candles]
    dev_times = [t for t in all_times if DEV_START_UTC <= t < DEV_END_UTC]
    holdout_times = [t for t in all_times if HOLDOUT_START_UTC <= t < HOLDOUT_END_UTC]

    dev_expected = expected_hourly_bars(DEV_START_UTC, DEV_END_UTC)
    holdout_expected = expected_hourly_bars(HOLDOUT_START_UTC, HOLDOUT_END_UTC)

    dev_bars = len(dev_times)
    holdout_bars = len(holdout_times)
    dev_valid_ratio = (dev_bars / dev_expected) if dev_expected > 0 else 0.0
    holdout_valid_ratio = (holdout_bars / holdout_expected) if holdout_expected > 0 else 0.0

    dev_missing_pct = max(0.0, (1.0 - dev_valid_ratio) * 100.0)
    holdout_missing_pct = max(0.0, (1.0 - holdout_valid_ratio) * 100.0)

    dev_in_span_missing = _compute_in_span_missing_pct(dev_times, DEV_START_UTC, DEV_END_UTC)
    holdout_in_span_missing = _compute_in_span_missing_pct(
        holdout_times, HOLDOUT_START_UTC, HOLDOUT_END_UTC
    )

    warmup_before_dev = sum(1 for t in all_times if t < DEV_START_UTC)
    warmup_before_holdout = sum(1 for t in all_times if t < HOLDOUT_START_UTC)

    early_end_dev = bool(dev_times) and dev_times[-1] < (DEV_END_UTC - timedelta(hours=24))
    early_end_holdout = bool(holdout_times) and holdout_times[-1] < (
        HOLDOUT_END_UTC - timedelta(hours=24)
    )

    is_ok = data.status == "OK"
    pass_dev = is_ok and dev_valid_ratio >= MIN_VALID_BAR_RATIO
    pass_holdout = is_ok and holdout_valid_ratio >= MIN_VALID_BAR_RATIO

    return MarketRosterStats(
        market=data.market,
        panel=data.panel,
        status=data.status,
        total_bars=len(all_times),
        first_bar_utc=format_utc(all_times[0]) if all_times else None,
        last_bar_utc=format_utc(all_times[-1]) if all_times else None,
        warmup_before_dev=warmup_before_dev,
        warmup_before_holdout=warmup_before_holdout,
        dev_bars=dev_bars,
        dev_expected=dev_expected,
        dev_valid_ratio=dev_valid_ratio,
        dev_missing_pct=dev_missing_pct,
        dev_in_span_missing_pct=dev_in_span_missing,
        holdout_bars=holdout_bars,
        holdout_expected=holdout_expected,
        holdout_valid_ratio=holdout_valid_ratio,
        holdout_missing_pct=holdout_missing_pct,
        holdout_in_span_missing_pct=holdout_in_span_missing,
        early_end_dev=early_end_dev,
        early_end_holdout=early_end_holdout,
        pass_dev=pass_dev,
        pass_holdout=pass_holdout,
    )


def sha256_file(path: Path) -> str:
    """파일의 SHA-256 16진수 다이제스트를 계산한다."""
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def freeze_data_and_roster(
    datasets: Sequence[CollectedMarketData],
    cache_dir: Path,
    frozen_dir: Path,
    frozen_at_utc: Optional[datetime] = None,
) -> tuple[Path, Path, Path]:
    """수집된 26종 데이터 해시 및 Dev/Hold-out 통과 로스터를 동결 파일로 기록한다.

    Args:
        datasets: 수집 완료된 종목별 캔들 데이터 목록.
        cache_dir: `.json.gz` 캐시 파일이 저장된 디렉터리.
        frozen_dir: 동결 산출물을 기록할 디렉터리.
        frozen_at_utc: 동결 시각(테스트 고정용, 미지정 시 현재 UTC).

    Returns:
        ``(sha256sums_path, roster_json_path, summary_md_path)`` 튜플.
    """
    frozen_dir.mkdir(parents=True, exist_ok=True)
    freeze_ts = frozen_at_utc if frozen_at_utc is not None else datetime.now(timezone.utc)

    # 1. 캐시 파일 SHA256SUMS.txt 작성 (이름순 정렬)
    sha_lines: list[str] = []
    cache_hashes: dict[str, str] = {}
    for gz_path in sorted(cache_dir.glob("*.json.gz")):
        file_hash = sha256_file(gz_path)
        cache_hashes[gz_path.name] = file_hash
        sha_lines.append(f"{file_hash}  {gz_path.name}")
    sha_path = frozen_dir / "SHA256SUMS.txt"
    sha_path.write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    # 2. 코인별 통계 및 확정 로스터 계산
    stats_list = [evaluate_market_stats(ds) for ds in datasets]
    panel_g_dev = [s.market for s in stats_list if s.panel == "G" and s.pass_dev]
    panel_g_holdout = [s.market for s in stats_list if s.panel == "G" and s.pass_holdout]
    panel_m_dev = [s.market for s in stats_list if s.panel == "M" and s.pass_dev]
    panel_m_holdout = [s.market for s in stats_list if s.panel == "M" and s.pass_holdout]
    excluded_dev = [s.market for s in stats_list if not s.pass_dev]
    excluded_holdout = [s.market for s in stats_list if not s.pass_holdout]

    roster_payload: dict[str, Any] = {
        "frozen_at_utc": format_utc(freeze_ts),
        "prereg_doc": "docs/EXIT_EXPERIMENT_PREREG_20261208.md",
        "fetch_start_utc": format_utc(FETCH_START_UTC),
        "dev_start_utc": format_utc(DEV_START_UTC),
        "dev_end_utc": format_utc(DEV_END_UTC),
        "holdout_start_utc": format_utc(HOLDOUT_START_UTC),
        "holdout_end_utc": format_utc(HOLDOUT_END_UTC),
        "warmup_bars_required": WARMUP_BARS_REQUIRED,
        "min_valid_bar_ratio": MIN_VALID_BAR_RATIO,
        "dev_expected_bars": expected_hourly_bars(DEV_START_UTC, DEV_END_UTC),
        "holdout_expected_bars": expected_hourly_bars(HOLDOUT_START_UTC, HOLDOUT_END_UTC),
        "panel_g_dev": panel_g_dev,
        "panel_g_holdout": panel_g_holdout,
        "panel_m_dev": panel_m_dev,
        "panel_m_holdout": panel_m_holdout,
        "excluded_dev": excluded_dev,
        "excluded_holdout": excluded_holdout,
        "cache_sha256": cache_hashes,
        "markets": [s.to_dict() for s in stats_list],
    }

    roster_path = frozen_dir / "roster_freeze.json"
    roster_path.write_text(
        json.dumps(roster_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    roster_sha = sha256_file(roster_path)

    # 3. 사람이 바로 검토할 수 있는 요약 마크다운 작성
    summary_lines: list[str] = [
        "# 데이터 수집 및 로스터 사전 동결 요약 (백테스트 실행 전 고정)",
        "",
        f"- **동결 시각 (UTC):** `{format_utc(freeze_ts)}`",
        "- **사전 등록 근거:** `docs/EXIT_EXPERIMENT_PREREG_20261208.md` §3 (FREEZE)",
        f"- **수집 하한 ~ 종료 상한(배타):** `{format_utc(FETCH_START_UTC)}` ~ `{format_utc(HOLDOUT_END_UTC)}`",
        f"- **Dev 구간:** `[{format_utc(DEV_START_UTC)}, {format_utc(DEV_END_UTC)})` (기대 `{expected_hourly_bars(DEV_START_UTC, DEV_END_UTC):,}`봉)",
        f"- **Hold-out 구간:** `[{format_utc(HOLDOUT_START_UTC)}, {format_utc(HOLDOUT_END_UTC)})` (기대 `{expected_hourly_bars(HOLDOUT_START_UTC, HOLDOUT_END_UTC):,}`봉)",
        f"- **유효봉 필터 기준:** 구간 기대 봉 수 대비 **≥ {MIN_VALID_BAR_RATIO * 100:.0f}%** (결측 봉 보간 없음)",
        f"- **`roster_freeze.json` SHA-256:** `{roster_sha}`",
        "",
        "## 확정 로스터 요약",
        "",
        f"- **Panel G Dev (`N_dev = {len(panel_g_dev)} / 22`):** {', '.join(panel_g_dev) if panel_g_dev else '없음'}",
        f"- **Panel G Hold-out (`N_holdout = {len(panel_g_holdout)} / 22`):** {', '.join(panel_g_holdout) if panel_g_holdout else '없음'}",
        f"- **Panel M Dev (`{len(panel_m_dev)} / 4`):** {', '.join(panel_m_dev)}",
        f"- **Panel M Hold-out (`{len(panel_m_holdout)} / 4`):** {', '.join(panel_m_holdout)}",
        f"- **Dev 제외 종목:** {', '.join(excluded_dev) if excluded_dev else '없음'}",
        f"- **Hold-out 제외 종목:** {', '.join(excluded_holdout) if excluded_holdout else '없음'}",
        "",
        "## 코인별 수집·결측률 상세 표",
        "",
        "| 패널 | 코인 | 상태 | 전체 봉 | 최초 봉(UTC) | 최종 봉(UTC) | Dev 워밍업 | Dev 봉(%) | Dev 결측률(구간/내부) | Hold-out 봉(%) | Hold-out 결측률(구간/내부) | Dev | Hold-out |",
        "|---|---|---|---:|---|---|---:|---|---|---|---|---|---|",
    ]
    for s in stats_list:
        first_bar = s.first_bar_utc or "-"
        last_bar = s.last_bar_utc or "-"
        dev_str = f"{s.dev_bars:,} ({s.dev_valid_ratio * 100:.1f}%)"
        dev_miss = f"{s.dev_missing_pct:.2f}% / {s.dev_in_span_missing_pct:.2f}%"
        ho_str = f"{s.holdout_bars:,} ({s.holdout_valid_ratio * 100:.1f}%)"
        ho_miss = f"{s.holdout_missing_pct:.2f}% / {s.holdout_in_span_missing_pct:.2f}%"
        summary_lines.append(
            f"| {s.panel} | {s.market} | {s.status} | {s.total_bars:,} | {first_bar} | {last_bar} | "
            f"{s.warmup_before_dev:,} | {dev_str} | {dev_miss} | {ho_str} | {ho_miss} | "
            f"{'PASS' if s.pass_dev else 'EXCL'} | {'PASS' if s.pass_holdout else 'EXCL'} |"
        )

    summary_path = frozen_dir / "ROSTER_FREEZE_SUMMARY.md"
    summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    return sha_path, roster_path, summary_path


def run_collection(
    cache_dir: Path = DEFAULT_CACHE_DIR,
    frozen_dir: Path = DEFAULT_FROZEN_DIR,
    force: bool = False,
    markets: Optional[Iterable[tuple[str, str]]] = None,
    session: Optional[HttpSessionLike] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[CollectedMarketData]:
    """전체 대상 종목을 수집(또는 캐시 재사용)한 뒤 SHA-256과 로스터를 동결한다."""
    targets = list(markets) if markets is not None else all_target_markets()
    datasets: list[CollectedMarketData] = []
    http = session if session is not None else requests.Session()

    for idx, (panel, market) in enumerate(targets, start=1):
        gz_path = cache_file_path(cache_dir, market)
        if not force and gz_path.exists():
            cached = read_market_cache(gz_path)
            if (
                cached.fetch_start_utc == FETCH_START_UTC
                and cached.eval_end_utc == HOLDOUT_END_UTC
                and (cached.status == "DELISTED_OR_404" or len(cached.candles) > 0)
            ):
                print(
                    f"[{idx:02d}/{len(targets)}] {market} (Panel {panel}): "
                    f"캐시 재사용 ({cached.status}, {len(cached.candles):,}봉)",
                    flush=True,
                )
                datasets.append(cached)
                continue

        print(f"[{idx:02d}/{len(targets)}] {market} (Panel {panel}) 수집 시작...", flush=True)
        data = fetch_market_h1_candles(
            market=market,
            panel=panel,
            fetch_start=FETCH_START_UTC,
            eval_end=HOLDOUT_END_UTC,
            session=http,
            sleep_fn=sleep_fn,
        )
        write_market_cache(data, cache_dir)
        print(
            f"   -> 완료: status={data.status}, bars={len(data.candles):,}, "
            f"dups={data.duplicates_removed}",
            flush=True,
        )
        datasets.append(data)

    sha_path, roster_path, summary_path = freeze_data_and_roster(datasets, cache_dir, frozen_dir)
    print(f"동결 완료: {sha_path}, {roster_path}, {summary_path}", flush=True)
    return datasets


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """CLI 인수를 파싱한다."""
    parser = argparse.ArgumentParser(description="업비트 H1 캔들 수집 및 로스터 사전 동결")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help="캔들 .json.gz 캐시 저장 디렉터리",
    )
    parser.add_argument(
        "--frozen-dir",
        type=Path,
        default=DEFAULT_FROZEN_DIR,
        help="SHA256SUMS 및 로스터 동결 파일 저장 디렉터리",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="기존 캐시가 있어도 업비트 API에서 전량 재수집",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """스크립트 진입점."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = parse_args(argv)
    run_collection(
        cache_dir=args.cache_dir,
        frozen_dir=args.frozen_dir,
        force=args.force,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
