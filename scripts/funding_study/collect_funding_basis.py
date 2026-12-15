"""바이낸스 USDT 무기한선물 펀딩·베이시스와 업비트 KRW H1 공개 자료를 수집한다."""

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
from pathlib import Path
from typing import Any, Literal, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

UTC = timezone.utc
HOUR = timedelta(hours=1)
FETCH_START = datetime(2024, 11, 25, tzinfo=UTC)
FETCH_END = datetime(2026, 12, 9, tzinfo=UTC)
CACHE_DIR = Path(__file__).resolve().parent / "cache"
IN_SYMBOLS = ("BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX")
BINANCE_URL = "https://fapi.binance.com/fapi/v1"
UPBIT_URL = "https://api.upbit.com/v1/candles/minutes/60"


@dataclass(frozen=True)
class Market:
    """업비트 현물과 바이낸스 USDT 무기한 계약의 매핑이다."""

    coin: str
    contract: str

    @property
    def spot(self) -> str:
        """업비트 KRW 마켓 이름을 반환한다."""
        return f"KRW-{self.coin}"


class UnmappedMarket(Exception):
    """거래소가 요청한 마켓 또는 계약을 지원하지 않는다."""


def format_utc(value: datetime) -> str:
    """UTC 시각을 ISO 형식으로 보존한다."""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse_utc(value: str) -> datetime:
    """ISO 시각을 UTC로 변환하고 업비트의 시간대 없는 UTC 필드를 지원한다."""
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else stamp.astimezone(UTC)


def parse_markets(symbols: Sequence[str]) -> list[Market]:
    """코인 또는 COIN:CONTRACTUSDT 표기를 검증하고 중복을 제거한다."""
    markets: dict[str, Market] = {}
    for symbol in symbols:
        coin, _, contract = symbol.upper().removeprefix("KRW-").partition(":")
        contract = contract or f"{coin}USDT"
        if not re.fullmatch(r"[A-Z0-9]+", coin) or not re.fullmatch(r"[A-Z0-9]+USDT", contract):
            raise ValueError(f"잘못된 종목 매핑: {symbol}")
        market = Market(coin, contract)
        if coin in markets and markets[coin] != market:
            raise ValueError(f"서로 다른 계약을 지정한 종목: {coin}")
        markets[coin] = market
    return list(markets.values())


def request_rows(url: str, params: dict[str, str | int]) -> list[Any]:
    """요청 간격을 제한하고 일시적 오류를 재시도해 공개 JSON 배열을 받는다."""
    for attempt in range(6):
        time.sleep(0.65)  # 최중량 Binance kline 요청에도 고정 간격 적용
        retry_after = 0.0
        try:
            with urlopen(f"{url}?{urlencode(params)}", timeout=25) as response:
                rows = json.load(response)
            if not isinstance(rows, list):
                raise ValueError(f"JSON 배열이 아닌 응답: {url}")
            return rows
        except HTTPError as error:
            with error:
                payload = error.read().decode("utf-8", errors="replace")
            if (url == UPBIT_URL and error.code == 404) or (
                url.startswith(BINANCE_URL) and re.search(r'"code"\s*:\s*-(1121|4140)\b', payload)
            ):
                raise UnmappedMarket(payload) from error
            if attempt == 5 or error.code not in (418, 429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {error.code}: {url} {payload}") from error
            header = error.headers.get("Retry-After", "")
            if header.isdigit():
                retry_after = float(header)
            if error.code == 418:
                retry_after = max(retry_after, 60)
        except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
            if attempt == 5:
                raise
        time.sleep(max(retry_after, 2**attempt))
    raise AssertionError("재시도 횟수를 초과했다")


def fetch_binance(
    market: Market, source: Literal["fundingRate", "markPriceKlines", "indexPriceKlines"]
) -> list[dict[str, str]]:
    """시간 범위를 겹치지 않는 창으로 나눠 펀딩 또는 H1 종가를 수집한다."""
    funding = source == "fundingRate"
    instrument_key = "pair" if source == "indexPriceKlines" else "symbol"
    rows_by_time: dict[datetime, dict[str, str]] = {}
    window_start = FETCH_START
    while window_start < FETCH_END:
        window_end = min(window_start + timedelta(days=14), FETCH_END)
        params: dict[str, str | int] = {
            instrument_key: market.contract,
            "startTime": int(window_start.timestamp() * 1000),
            "endTime": int(window_end.timestamp() * 1000) - 1,
            "limit": 500,
        }
        if not funding:
            params["interval"] = "1h"
        raw = request_rows(f"{BINANCE_URL}/{source}", params)
        if len(raw) >= 500:
            raise ValueError(f"응답 한도 도달로 창의 완전성을 확인할 수 없음: {source} {window_start}")
        for row in raw:
            stamp_ms = row["fundingTime"] if funding else row[0]
            stamp = datetime.fromtimestamp(int(stamp_ms) / 1000, tz=UTC)
            if window_start <= stamp < window_end:
                field = "rate" if funding else "c"
                value = row["fundingRate"] if funding else row[4]
                rows_by_time[stamp] = {"t": format_utc(stamp), field: str(value)}
        window_start = window_end
    return [rows_by_time[stamp] for stamp in sorted(rows_by_time)]


def fetch_upbit(market: Market) -> tuple[list[dict[str, str]], int]:
    """업비트의 배타적 to 커서를 뒤로 이동하며 기존 형식의 H1 봉을 수집한다."""
    rows_by_time: dict[datetime, dict[str, str]] = {}
    duplicates = 0
    cursor = FETCH_END
    fields = {
        "o": "opening_price", "h": "high_price", "l": "low_price",
        "c": "trade_price", "v": "candle_acc_trade_volume",
    }
    while cursor > FETCH_START:
        raw = request_rows(UPBIT_URL, {"market": market.spot, "count": 200, "to": format_utc(cursor)})
        if not raw:
            break
        stamps = [parse_utc(row["candle_date_time_utc"]) for row in raw]
        oldest = min(stamps)
        if oldest >= cursor:
            raise ValueError(f"업비트 커서가 이전 시각으로 이동하지 않음: {market.spot}")
        for stamp, row in zip(stamps, raw, strict=True):
            if FETCH_START <= stamp < FETCH_END:
                duplicates += stamp in rows_by_time
                rows_by_time[stamp] = {"t": format_utc(stamp), **{key: str(row[name]) for key, name in fields.items()}}
        cursor = oldest
    return [rows_by_time[stamp] for stamp in sorted(rows_by_time)], duplicates


def collect_market(market: Market, path: Path) -> str:
    """종목별 전체 응답을 받은 뒤 gzip JSON 캐시를 원자적으로 교체한다."""
    candles: list[dict[str, str]] = []
    funding: list[dict[str, str]] = []
    mark: list[dict[str, str]] = []
    index: list[dict[str, str]] = []
    duplicates = 0
    status, error_detail = "OK", None
    try:
        funding = fetch_binance(market, "fundingRate")
        mark = fetch_binance(market, "markPriceKlines")
        index = fetch_binance(market, "indexPriceKlines")
        candles, duplicates = fetch_upbit(market)
    except UnmappedMarket as error:
        status, error_detail = "UNMAPPED", str(error)
    data = {
        "market": market.spot,
        "contract": market.contract,
        "panel": "IN" if market.coin in IN_SYMBOLS else "OOU",
        "status": status,
        "timeframe": "H1",
        "fetch_start_utc": format_utc(FETCH_START),
        "eval_end_utc": format_utc(FETCH_END),
        "fetched_at_utc": format_utc(datetime.now(UTC)),
        "duplicates_removed": duplicates,
        "error_detail": error_detail,
        "candles": candles,
        "funding": funding,
        "mark": mark,
        "index": index,
    }
    temporary = path.with_suffix(".gz.tmp")
    with gzip.open(temporary, "wt", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
    temporary.replace(path)
    return status


def write_manifest() -> None:
    """완료된 전체 캐시의 SHA-256 목록을 이름순으로 기록한다."""
    rows = []
    for path in sorted(CACHE_DIR.glob("*.json.gz")):
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        rows.append(f"{digest}  {path.name}\n")
    temporary = CACHE_DIR / "SHA256SUMS.tmp"
    temporary.write_text("".join(rows), encoding="utf-8", newline="\n")
    temporary.replace(CACHE_DIR / "SHA256SUMS")


def main(argv: Sequence[str] | None = None) -> int:
    """명시적으로 실행된 경우에만 공개 API 수집과 캐시 기록을 수행한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", default=IN_SYMBOLS, help="코인 목록 또는 COIN:CONTRACTUSDT 매핑")
    parser.add_argument("--force", action="store_true", help="이미 저장된 종목도 다시 수집")
    args = parser.parse_args(argv)
    try:
        markets = parse_markets(args.symbols)
    except ValueError as error:
        parser.error(str(error))
    if datetime.now(UTC) < FETCH_END:
        parser.error("고정 수집 구간이 아직 종료되지 않았습니다.")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    failures = 0
    for market in markets:
        path = CACHE_DIR / f"{market.spot}.json.gz"
        try:
            if path.exists() and not args.force:
                with gzip.open(path, "rt", encoding="utf-8") as stream:
                    cached = json.load(stream)
                if cached["contract"] != market.contract:
                    raise ValueError("기존 캐시의 계약 매핑이 다릅니다. --force로 교체할 수 있습니다.")
                print(f"{market.spot}: 캐시 재사용")
                continue
            print(f"{market.spot}: {collect_market(market, path)}")
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            failures += 1
            print(f"{market.spot}: {error}", file=sys.stderr)
    write_manifest()
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
