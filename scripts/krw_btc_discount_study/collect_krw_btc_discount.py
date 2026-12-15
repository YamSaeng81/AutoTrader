"""업비트 KRW-BTC·KRW-USDT 및 바이낸스 BTCUSDT 1분봉 공개 시세 수집기 (Next Alpha #2).

사전 등록서(`docs/KRW_BTC_DISCOUNT_PREREG_20261215.md`)의 고정 구간과 홀드아웃 봉인 규칙을 따른다.
- 기본 실행은 개발 구간(`--window dev`, 2024-12-01 00:00 UTC ~ 2025-12-09 23:59 UTC + 60분 워밍업) 전용이다.
- 홀드아웃 구간(`--window holdout`)은 `--allow-holdout` 플래그 없이는 실행을 차단한다.
- 월별 gzip CSV 청크 캐시로 중단 시 재개(resume)를 지원하며 전방 채움(forward-fill)을 수행하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Literal, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

UTC = timezone.utc
MINUTE_MS = 60_000
WARMUP_MINUTES = 60

UPBIT_MINUTE1_URL = "https://api.upbit.com/v1/candles/minutes/1"
BINANCE_KLINES_URL = "https://data-api.binance.vision/api/v3/klines"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / "cache"

WindowName = Literal["dev", "holdout"]


@dataclass(frozen=True)
class StudyWindow:
    """사전 등록된 평가 구간 정의 (UTC 1분봉 시작시각 기준 양끝 포함)."""

    name: WindowName
    start_open_utc: datetime
    end_open_utc: datetime

    @property
    def fetch_start_open_utc(self) -> datetime:
        """진입 신호의 60분 전(t - 60m) 비교를 위한 워밍업 포함 수집 시작 시각."""
        return self.start_open_utc - timedelta(minutes=WARMUP_MINUTES)

    @property
    def start_open_ms(self) -> int:
        return to_epoch_ms(self.start_open_utc)

    @property
    def end_open_ms(self) -> int:
        return to_epoch_ms(self.end_open_utc)

    @property
    def fetch_start_open_ms(self) -> int:
        return to_epoch_ms(self.fetch_start_open_utc)

    @property
    def expected_minutes(self) -> int:
        return (self.end_open_ms - self.start_open_ms) // MINUTE_MS + 1


DEV_WINDOW = StudyWindow(
    name="dev",
    start_open_utc=datetime(2024, 12, 1, 0, 0, tzinfo=UTC),
    end_open_utc=datetime(2025, 12, 9, 23, 59, tzinfo=UTC),
)

HOLDOUT_WINDOW = StudyWindow(
    name="holdout",
    start_open_utc=datetime(2025, 12, 10, 0, 0, tzinfo=UTC),
    end_open_utc=datetime(2026, 12, 9, 23, 59, tzinfo=UTC),
)


@dataclass(frozen=True)
class MinuteBar:
    """UTC 1분봉 정규화 레코드. 종료시각은 항상 open_ms + 60,000ms 이다."""

    open_ms: int
    close_ms: int
    open_price: float
    close_price: float


@dataclass(frozen=True)
class HttpJsonResponse:
    """외부 의존 없이 테스트 주입이 가능한 HTTP JSON 응답 객체."""

    status: int
    payload: Any
    headers: dict[str, str]


HttpFetcher = Callable[[str, dict[str, str | int], float], HttpJsonResponse]


def to_epoch_ms(value: datetime) -> int:
    """UTC datetime을 정수 epoch 밀리초로 변환한다."""
    return int(round(value.astimezone(UTC).timestamp() * 1000))


def from_epoch_ms(ms: int) -> datetime:
    """정수 epoch 밀리초를 UTC datetime으로 변환한다."""
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC)


def format_utc(value: datetime) -> str:
    """UTC datetime을 ISO-8601 Z 문자열로 포맷한다."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: str) -> datetime:
    """ISO-8601 UTC 문자열(시간대 생략 업비트 형식 포함)을 UTC datetime으로 파싱한다."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def resolve_window(window_name: str, allow_holdout: bool) -> StudyWindow:
    """구간 이름을 검증하고 홀드아웃 봉인 플래그를 강제한다.

    Args:
        window_name: ``"dev"`` 또는 ``"holdout"``
        allow_holdout: 홀드아웃 개방 명시 승인 플래그

    Returns:
        검증된 :class:`StudyWindow`

    Raises:
        ValueError: 알 수 없는 구간명이거나 홀드아웃 승인 없이 holdout을 요청한 경우
    """
    normalized = window_name.strip().lower()
    if normalized == "dev":
        return DEV_WINDOW
    if normalized == "holdout":
        if not allow_holdout:
            raise ValueError(
                "홀드아웃 구간(2025-12-10~2026-12-09)은 잠겨 있습니다. "
                "개발 구간이 사전 등록 전 항목을 통과한 뒤에만 --allow-holdout 플래그로 개방하세요."
            )
        return HOLDOUT_WINDOW
    raise ValueError(f"지원하지 않는 window 값입니다: {window_name} (dev | holdout)")


def iter_month_slices(start_open_utc: datetime, end_open_utc: datetime) -> list[tuple[str, datetime, datetime]]:
    """[start_open_utc, end_open_utc] 구간을 UTC 월별 청크(YYYY-MM)로 분할한다."""
    slices: list[tuple[str, datetime, datetime]] = []
    cur = start_open_utc.astimezone(UTC)
    end = end_open_utc.astimezone(UTC)
    while cur <= end:
        if cur.month == 12:
            next_month = datetime(cur.year + 1, 1, 1, 0, 0, tzinfo=UTC)
        else:
            next_month = datetime(cur.year, cur.month + 1, 1, 0, 0, tzinfo=UTC)
        slice_end = min(end, next_month - timedelta(minutes=1))
        slices.append((f"{cur.year:04d}-{cur.month:02d}", cur, slice_end))
        cur = next_month
    return slices


def parse_upbit_remaining_sec(headers: dict[str, str]) -> int | None:
    """Upbit 응답 헤더 Remaining-Req 에서 초당 잔여 호출 수(sec)를 파싱한다."""
    for key, val in headers.items():
        if key.lower() == "remaining-req":
            match = re.search(r"sec=(\d+)", val)
            if match:
                return int(match.group(1))
    return None


def default_http_fetch(url: str, params: dict[str, str | int], timeout_sec: float = 15.0) -> HttpJsonResponse:
    """표준 라이브러리 urllib 기반 공개 REST GET 호출기."""
    query = urlencode(params)
    full_url = f"{url}?{query}" if query else url
    req = Request(
        full_url,
        headers={
            "Accept": "application/json",
            "User-Agent": "crypto-auto-trader-krw-btc-discount-study/1.0",
        },
    )
    with urlopen(req, timeout=timeout_sec) as resp:
        raw = resp.read().decode("utf-8")
        hdrs = {k: v for k, v in resp.headers.items()}
        return HttpJsonResponse(status=resp.status, payload=json.loads(raw), headers=hdrs)


def fetch_json_with_retry(
    fetcher: HttpFetcher,
    url: str,
    params: dict[str, str | int],
    *,
    timeout_sec: float = 15.0,
    max_retries: int = 6,
    base_backoff_sec: float = 1.0,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> HttpJsonResponse:
    """429/5xx/일시적 네트워크 오류에 지수 백오프로 재시도하는 안전한 JSON 요청 래퍼."""
    last_err: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = fetcher(url, params, timeout_sec)
            if resp.status == 429 or resp.status >= 500:
                raise HTTPError(url, resp.status, f"HTTP {resp.status}", resp.headers, None)  # type: ignore[arg-type]
            return resp
        except HTTPError as err:
            last_err = err
            if err.code not in (418, 429) and err.code < 500:
                raise
            wait = min(30.0, base_backoff_sec * (2 ** attempt))
            if err.code in (418, 429):
                wait = max(wait, 2.0)
            sleep_fn(wait)
        except (URLError, TimeoutError, OSError) as err:
            last_err = err
            wait = min(20.0, base_backoff_sec * (2 ** attempt))
            sleep_fn(wait)
    assert last_err is not None
    raise last_err


def fetch_upbit_minute1_range(
    market: str,
    start_open_utc: datetime,
    end_open_utc: datetime,
    *,
    fetcher: HttpFetcher = default_http_fetch,
    sleep_sec: float = 0.13,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[MinuteBar]:
    """업비트 1분봉 API(`/v1/candles/minutes/1`)를 `to` 역방향 페이징으로 수집한다.

    Args:
        market: 업비트 마켓 코드(``KRW-BTC`` 또는 ``KRW-USDT``)
        start_open_utc: 수집 시작 1분봉 시작 시각(UTC, 포함)
        end_open_utc: 수집 종료 1분봉 시작 시각(UTC, 포함)
        fetcher: HTTP GET 함수(테스트 주입 가능)
        sleep_sec: 페이지 간 기본 대기 시간(초)
        sleep_fn: 대기 함수(테스트 주입 가능)

    Returns:
        ``open_ms`` 오름차순으로 중복 제거된 :class:`MinuteBar` 목록
    """
    start_ms = to_epoch_ms(start_open_utc)
    end_ms = to_epoch_ms(end_open_utc)
    bars_by_open: dict[int, MinuteBar] = {}

    # Upbit `to`는 해당 시각 이전(미만) 캔들을 반환하므로 end_open_utc + 1분으로 시작한다.
    cursor_to_dt = end_open_utc.astimezone(UTC) + timedelta(minutes=1)
    prev_oldest_ms: int | None = None

    while True:
        params: dict[str, str | int] = {
            "market": market,
            "count": 200,
            "to": format_utc(cursor_to_dt),
        }
        resp = fetch_json_with_retry(fetcher, UPBIT_MINUTE1_URL, params, sleep_fn=sleep_fn)
        rows = resp.payload
        if not isinstance(rows, list) or not rows:
            break

        oldest_in_page: int | None = None
        for row in rows:
            raw_utc = row.get("candle_date_time_utc")
            if not raw_utc:
                continue
            open_ms = to_epoch_ms(parse_utc(str(raw_utc)))
            if oldest_in_page is None or open_ms < oldest_in_page:
                oldest_in_page = open_ms
            if open_ms < start_ms or open_ms > end_ms:
                continue
            open_px = float(row["opening_price"])
            close_px = float(row["trade_price"])
            if open_px <= 0.0 or close_px <= 0.0:
                continue
            bars_by_open[open_ms] = MinuteBar(
                open_ms=open_ms,
                close_ms=open_ms + MINUTE_MS,
                open_price=open_px,
                close_price=close_px,
            )

        if oldest_in_page is None or oldest_in_page <= start_ms:
            break
        if prev_oldest_ms is not None and oldest_in_page >= prev_oldest_ms:
            break
        prev_oldest_ms = oldest_in_page
        cursor_to_dt = from_epoch_ms(oldest_in_page)

        rem_sec = parse_upbit_remaining_sec(resp.headers)
        if rem_sec is not None and rem_sec <= 2:
            sleep_fn(max(1.05, sleep_sec))
        elif sleep_sec > 0:
            sleep_fn(sleep_sec)

    return [bars_by_open[k] for k in sorted(bars_by_open)]


def fetch_binance_minute1_range(
    symbol: str,
    start_open_utc: datetime,
    end_open_utc: datetime,
    *,
    fetcher: HttpFetcher = default_http_fetch,
    sleep_sec: float = 0.05,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[MinuteBar]:
    """바이낸스 공개 현물 1분봉 API(`/api/v3/klines`)를 순방향 페이징으로 수집한다.

    Args:
        symbol: 바이낸스 심볼(``BTCUSDT``)
        start_open_utc: 수집 시작 1분봉 시작 시각(UTC, 포함)
        end_open_utc: 수집 종료 1분봉 시작 시각(UTC, 포함)
        fetcher: HTTP GET 함수(테스트 주입 가능)
        sleep_sec: 페이지 간 기본 대기 시간(초)
        sleep_fn: 대기 함수(테스트 주입 가능)

    Returns:
        ``open_ms`` 오름차순으로 중복 제거된 :class:`MinuteBar` 목록
    """
    start_ms = to_epoch_ms(start_open_utc)
    end_ms = to_epoch_ms(end_open_utc)
    bars_by_open: dict[int, MinuteBar] = {}

    cursor_start_ms = start_ms
    while cursor_start_ms <= end_ms:
        params: dict[str, str | int] = {
            "symbol": symbol,
            "interval": "1m",
            "startTime": cursor_start_ms,
            "endTime": end_ms,
            "limit": 1000,
        }
        resp = fetch_json_with_retry(fetcher, BINANCE_KLINES_URL, params, sleep_fn=sleep_fn)
        rows = resp.payload
        if not isinstance(rows, list) or not rows:
            break

        newest_in_page: int | None = None
        for row in rows:
            open_ms = int(row[0])
            if newest_in_page is None or open_ms > newest_in_page:
                newest_in_page = open_ms
            if open_ms < start_ms or open_ms > end_ms:
                continue
            open_px = float(row[1])
            close_px = float(row[4])
            if open_px <= 0.0 or close_px <= 0.0:
                continue
            bars_by_open[open_ms] = MinuteBar(
                open_ms=open_ms,
                close_ms=open_ms + MINUTE_MS,
                open_price=open_px,
                close_price=close_px,
            )

        if newest_in_page is None or newest_in_page < cursor_start_ms:
            break
        next_cursor = newest_in_page + MINUTE_MS
        if next_cursor <= cursor_start_ms:
            break
        cursor_start_ms = next_cursor

        if sleep_sec > 0:
            sleep_fn(sleep_sec)

    return [bars_by_open[k] for k in sorted(bars_by_open)]


def chunk_path(cache_dir: Path, window_name: WindowName, series_key: str, month_tag: str) -> Path:
    """월별 gzip CSV 캐시 파일 경로를 반환한다."""
    return cache_dir / window_name / f"{series_key}_{month_tag}.csv.gz"


def write_bars_gz(path: Path, bars: Sequence[MinuteBar]) -> None:
    """정규화 1분봉 목록을 임시 파일 작성 후 원자적으로 gzip CSV로 저장한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".gz.tmp")
    with gzip.open(tmp_path, "wt", encoding="utf-8", newline="") as gz:
        writer = csv.writer(gz)
        writer.writerow(["open_ms", "close_ms", "open", "close"])
        for bar in bars:
            writer.writerow([bar.open_ms, bar.close_ms, f"{bar.open_price:.8f}", f"{bar.close_price:.8f}"])
    tmp_path.replace(path)


def read_bars_gz(path: Path) -> list[MinuteBar]:
    """gzip CSV 청크에서 1분봉 목록을 읽어 반환한다."""
    bars: list[MinuteBar] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as gz:
        reader = csv.DictReader(gz)
        for row in reader:
            open_ms = int(row["open_ms"])
            close_ms = int(row["close_ms"])
            open_px = float(row["open"])
            close_px = float(row["close"])
            if open_px > 0.0 and close_px > 0.0:
                bars.append(MinuteBar(open_ms=open_ms, close_ms=close_ms, open_price=open_px, close_price=close_px))
    return bars


def load_window_series(cache_dir: Path, window: StudyWindow, series_key: str) -> dict[int, MinuteBar]:
    """구간의 모든 월별 청크 캐시를 읽어 `open_ms -> MinuteBar` 딕셔너리로 병합한다.

    주의: 워밍업 포함 수집 범위 밖(특히 홀드아웃 경계 이후)의 봉은 절대 포함하지 않는다.
    """
    merged: dict[int, MinuteBar] = {}
    min_open = window.fetch_start_open_ms
    max_open = window.end_open_ms
    for month_tag, _, _ in iter_month_slices(window.fetch_start_open_utc, window.end_open_utc):
        path = chunk_path(cache_dir, window.name, series_key, month_tag)
        if not path.exists():
            raise FileNotFoundError(f"필수 월별 캐시 파일이 없습니다: {path}")
        for bar in read_bars_gz(path):
            if min_open <= bar.open_ms <= max_open:
                merged[bar.open_ms] = bar
    return merged


def collect_window(
    window: StudyWindow,
    *,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    fetcher: HttpFetcher = default_http_fetch,
    upbit_sleep_sec: float = 0.13,
    binance_sleep_sec: float = 0.05,
    sleep_fn: Callable[[float], None] = time.sleep,
    force: bool = False,
    verbose: bool = True,
) -> dict[str, Any]:
    """지정 구간의 3개 시장(KRW-BTC, KRW-USDT, BTCUSDT) 1분봉을 월별 캐시로 수집한다.

    이미 저장된 월별 청크는 `force=False`일 때 재사용해 중단 후 안전하게 재개한다.
    """
    slices = iter_month_slices(window.fetch_start_open_utc, window.end_open_utc)
    series_specs: list[tuple[str, str, str]] = [
        ("upbit_KRW-BTC", "upbit", "KRW-BTC"),
        ("upbit_KRW-USDT", "upbit", "KRW-USDT"),
        ("binance_BTCUSDT", "binance", "BTCUSDT"),
    ]

    counts: dict[str, int] = {}
    for series_key, venue, symbol in series_specs:
        total_bars = 0
        for idx, (month_tag, slice_start, slice_end) in enumerate(slices, start=1):
            target = chunk_path(cache_dir, window.name, series_key, month_tag)
            if target.exists() and not force:
                existing = read_bars_gz(target)
                total_bars += len(existing)
                if verbose:
                    print(f"[{series_key}] {idx}/{len(slices)} {month_tag}: 캐시 재사용 ({len(existing):,}봉)", file=sys.stderr)
                continue

            if venue == "upbit":
                bars = fetch_upbit_minute1_range(
                    symbol, slice_start, slice_end, fetcher=fetcher, sleep_sec=upbit_sleep_sec, sleep_fn=sleep_fn
                )
            else:
                bars = fetch_binance_minute1_range(
                    symbol, slice_start, slice_end, fetcher=fetcher, sleep_sec=binance_sleep_sec, sleep_fn=sleep_fn
                )
            write_bars_gz(target, bars)
            total_bars += len(bars)
            if verbose:
                print(f"[{series_key}] {idx}/{len(slices)} {month_tag}: 수집 완료 ({len(bars):,}봉)", file=sys.stderr)
        counts[series_key] = total_bars

    # 구간 내 3시장 동시 커버리지 요약 산출
    btc_krw = load_window_series(cache_dir, window, "upbit_KRW-BTC")
    usdt_krw = load_window_series(cache_dir, window, "upbit_KRW-USDT")
    btc_usdt = load_window_series(cache_dir, window, "binance_BTCUSDT")

    valid_three_market = 0
    for open_ms in range(window.start_open_ms, window.end_open_ms + 1, MINUTE_MS):
        if open_ms in btc_krw and open_ms in usdt_krw and open_ms in btc_usdt:
            valid_three_market += 1

    coverage_ratio = valid_three_market / window.expected_minutes if window.expected_minutes > 0 else 0.0
    manifest: dict[str, Any] = {
        "window": window.name,
        "fetch_start_open_utc": format_utc(window.fetch_start_open_utc),
        "start_open_utc": format_utc(window.start_open_utc),
        "end_open_utc": format_utc(window.end_open_utc),
        "expected_minutes": window.expected_minutes,
        "valid_three_market_minutes": valid_three_market,
        "three_market_coverage_ratio": round(coverage_ratio, 6),
        "series_bar_counts": counts,
        "collected_at_utc": format_utc(datetime.now(tz=UTC)),
    }
    manifest_path = cache_dir / window.name / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Next Alpha #2 — 업비트 KRW-BTC/KRW-USDT 및 바이낸스 BTCUSDT 1분봉 수집기"
    )
    parser.add_argument("--window", choices=("dev", "holdout"), default="dev", help="수집 구간 (기본 dev)")
    parser.add_argument(
        "--allow-holdout",
        action="store_true",
        help="개발 구간 전 항목 통과 확인 후에만 홀드아웃 수집을 허용하는 명시적 잠금 해제 플래그",
    )
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR, help="월별 캐시 저장 디렉토리")
    parser.add_argument("--upbit-sleep", type=float, default=0.13, help="업비트 페이지 간 대기(초)")
    parser.add_argument("--binance-sleep", type=float, default=0.05, help="바이낸스 페이지 간 대기(초)")
    parser.add_argument("--force", action="store_true", help="기존 월별 캐시를 무시하고 재수집")
    parser.add_argument("--quiet", action="store_true", help="진행 로그 생략")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    window = resolve_window(args.window, allow_holdout=args.allow_holdout)
    manifest = collect_window(
        window,
        cache_dir=args.cache_dir,
        upbit_sleep_sec=args.upbit_sleep,
        binance_sleep_sec=args.binance_sleep,
        force=args.force,
        verbose=not args.quiet,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
