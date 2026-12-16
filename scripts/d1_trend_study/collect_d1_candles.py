"""Next Alpha #3 사전 등록 구간의 업비트 UTC 일봉을 수집한다."""

from __future__ import annotations

import argparse
import gzip
import json
import math
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, time as midnight, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

DAY = timedelta(days=1)
URL = "https://api.upbit.com/v1/candles/days"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent / "cache"
MARKETS = (
    "KRW-BTC", "KRW-ETH", "KRW-SOL", "KRW-XRP", "KRW-DOGE",
    "KRW-ADA", "KRW-LINK", "KRW-AVAX", "KRW-DOT", "KRW-ATOM",
)


@dataclass(frozen=True)
class Window:
    """워밍업 시작일과 거래 시작·종료일을 UTC 날짜로 보관한다."""

    name: str
    fetch_start: date
    start: date
    end: date


DEV = Window("dev", date(2020, 10, 15), date(2021, 1, 1), date(2024, 12, 31))
HOLDOUT = Window("holdout", date(2024, 10, 15), date(2025, 1, 1), date(2026, 12, 15))


@dataclass(frozen=True)
class Candle:
    """관측된 UTC 일봉의 날짜와 OHLC 가격을 보관한다."""

    day: date
    opening_price: float
    high_price: float
    low_price: float
    trade_price: float


Fetcher = Callable[[str, str], object]


def add_window_arguments(parser: argparse.ArgumentParser) -> None:
    """수집기와 평가기에 공통 구간 및 캐시 인자를 등록한다."""
    parser.add_argument("--window", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument(
        "--allow-holdout", action="store_true",
        help="개발 구간 전 게이트 통과를 확인한 경우에만 홀드아웃을 개방한다.",
    )


def resolve_window(name: str, allow_holdout: bool) -> Window:
    """개발 구간을 기본으로 선택하고 홀드아웃의 명시적 개방을 확인한다."""
    if name == "dev":
        return DEV
    if name == "holdout" and allow_holdout:
        return HOLDOUT
    raise ValueError("홀드아웃은 개발 구간 통과 확인 후 --allow-holdout으로 개방하세요.")


def parse_day(row: dict[str, object]) -> date:
    """캐시 날짜 또는 업비트의 UTC 자정 타임스탬프를 날짜로 변환한다."""
    if "day" in row:
        return date.fromisoformat(str(row["day"]))
    stamp = datetime.fromisoformat(str(row["candle_date_time_utc"]).replace("Z", "+00:00"))
    if stamp.time() != midnight() or stamp.utcoffset() not in (None, timedelta(0)):
        raise ValueError("UTC 자정에 시작하는 일봉이 필요합니다.")
    return stamp.date()


def normalize(rows: Iterable[dict[str, object]], window: Window) -> list[Candle]:
    """수집 구간의 유효한 봉만 날짜 중복 없이 오름차순으로 정렬한다."""
    candles: dict[date, Candle] = {}
    for row in rows:
        day = parse_day(row)
        if not window.fetch_start <= day <= window.end:
            continue
        try:
            opening, high, low, close = (
                float(str(row[key]))
                for key in ("opening_price", "high_price", "low_price", "trade_price")
            )
        except (KeyError, ValueError):
            continue
        if all(math.isfinite(price) for price in (opening, high, low, close)) and (
            0 < low <= min(opening, close) <= max(opening, close) <= high
        ):
            candles.setdefault(day, Candle(day, opening, high, low, close))
    return [candles[day] for day in sorted(candles)]


def fetch_page(market: str, cursor: str) -> object:
    """공개 REST에서 커서 직전의 일봉을 최대 200개 읽는다."""
    query = urlencode({"market": market, "count": 200, "to": cursor})
    with urlopen(f"{URL}?{query}", timeout=15) as response:
        return json.load(response)


def request_page(
    market: str, cursor: str, fetcher: Fetcher, sleep: Callable[[float], None],
) -> list[dict[str, object]]:
    """모든 요청을 간격을 두고 보내고 일시 오류에 한해 재시도한다."""
    for attempt in range(6):
        sleep(0.2)
        try:
            payload = fetcher(market, cursor)
            if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
                raise ValueError("업비트 응답이 일봉 목록 형식이 아닙니다.")
            return payload
        except (OSError, json.JSONDecodeError) as error:
            retry_after = ""
            if isinstance(error, HTTPError):
                if error.code not in (408, 429) and not 500 <= error.code < 600:
                    raise
                retry_after = error.headers.get("Retry-After", "") if error.headers else ""
            elif not isinstance(error, (URLError, TimeoutError, ConnectionError, json.JSONDecodeError)):
                raise
            if attempt == 5:
                raise
            sleep(max(2.0 ** attempt, float(retry_after) if retry_after.isdecimal() else 0.0))
    raise AssertionError("재시도 루프가 결과 없이 종료되었습니다.")


def fetch_market(
    market: str, window: Window, fetcher: Fetcher = fetch_page,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Candle]:
    """종료일 다음 자정부터 과거로 페이지를 이동해 지정 구간만 반환한다."""
    cursor_day = window.end + DAY
    rows: list[dict[str, object]] = []
    while cursor_day > window.fetch_start:
        page = request_page(market, f"{cursor_day}T00:00:00Z", fetcher, sleep)
        if not page:
            break
        days = [parse_day(row) for row in page]
        earlier = [day for day in days if day < cursor_day]
        if not earlier:
            raise ValueError(f"{market}: 역방향 페이지 커서가 진행되지 않았습니다.")
        rows.extend(
            row for row, day in zip(page, days) if window.fetch_start <= day <= window.end
        )
        cursor_day = min(earlier)
    return normalize(rows, window)


def cache_path(cache_dir: Path, market: str, window: Window) -> Path:
    """종목 및 구간 전용 gzip JSON 캐시 경로를 반환한다."""
    return cache_dir / f"{market}_{window.name}.json.gz"


def read_cache(path: Path, window: Window) -> list[Candle]:
    """지정 캐시에서 해당 구간의 유효한 일봉만 읽는다."""
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return normalize(json.load(stream), window)


def write_cache(path: Path, candles: Sequence[Candle]) -> None:
    """완성된 gzip JSON을 같은 디렉터리에서 원자적으로 교체한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with gzip.open(temporary_path, "wt", encoding="utf-8") as stream:
            json.dump(
                [dict(asdict(candle), day=candle.day.isoformat()) for candle in candles],
                stream, allow_nan=False,
            )
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> int:
    """구간별 캐시를 저장하고 종목별 봉 개수를 JSON으로 출력한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    add_window_arguments(parser)
    args = parser.parse_args(argv)
    try:
        window = resolve_window(args.window, args.allow_holdout)
    except ValueError as error:
        parser.error(str(error))
    counts: dict[str, int] = {}
    for market in MARKETS:
        candles = fetch_market(market, window)
        write_cache(cache_path(args.cache_dir, market, window), candles)
        counts[market] = len(candles)
    print(json.dumps({"window": window.name, "series_bar_counts": counts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

