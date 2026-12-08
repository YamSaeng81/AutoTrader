# -*- coding: utf-8 -*-
"""DAILY_SMA20 + A1_D 미관측 대형 유동성 코인 수집 및 사전 동결 스크립트.

확정된 사전 등록 문서(`docs/DAILY_SMA20_LARGECAP_PREREG_20261208.md`)의
§3~§4 규칙에 따라 아래 절차를 가격·수익률 열람 없이 기계적으로 수행한다:

1. 업비트 `GET /v1/market/all?isDetails=true` 원본 스냅샷 동결
2. 기열람 26종 + 거래유의/경보 + 스테이블·법정화폐·금 페그·BTC/ETH 래핑·스테이킹 제외
3. `Panel L_unseen_full`: Dev 직전 30일(`to=2021-12-01T00:00:00Z`) 거래대금 내림차순
   (동률 시 알파벳 오름차순), 상위 30위 내 3조건(Dev 워밍업 >= 500봉,
   Dev/Hold-out valid_bar_ratio >= 0.50, B1 결측 HOLD <= 10.0%) 통과 상위 N=12종 동결
   (10~11종이면 진행, 10종 미만이면 중단)
4. `Panel L_unseen_recent`: Dev 이전 이력 0인 신생 코인 중 Hold-out 직전 30일
   (`to=2025-12-01T00:00:00Z`) 거래대금 상위 10종에 대해 Hold-out 적격 필터 적용
5. `cache_largecap/KRW-BTC.json.gz` 복사 + SHA-256 검증
6. `largecap_roster_freeze.json` (ExitStudyRunner 4키 호환) 및 `SHA256SUMS_LARGECAP.txt` 생성
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Final, Iterable, Mapping, Optional, Sequence

import requests

try:
    from scripts.exit_study.collect_candles import (
        DEFAULT_SLEEP_SEC,
        DEV_END_UTC,
        DEV_START_UTC,
        FETCH_START_UTC,
        HOLDOUT_END_UTC,
        HOLDOUT_START_UTC,
        MAX_RETRIES,
        MIN_VALID_BAR_RATIO,
        REQUEST_TIMEOUT_SEC,
        WARMUP_BARS_REQUIRED,
        CollectedMarketData,
        HttpResponseLike,
        HttpSessionLike,
        expected_hourly_bars,
        fetch_market_h1_candles,
        format_utc,
        parse_remaining_sec,
        read_market_cache,
        write_market_cache,
    )
    from scripts.exit_study.freeze_daily_sma_roster import (
        DEV_END_EXCL,
        DEV_START,
        HOLDOUT_END_EXCL,
        HOLDOUT_START,
        MAX_MISSING_HOLD_RATE,
        DailyCloseWindowStats,
        compute_window_missing_hold_stats,
        extract_daily_close_dates,
    )
except ImportError:
    from collect_candles import (  # type: ignore[no-redef]
        DEFAULT_SLEEP_SEC,
        DEV_END_UTC,
        DEV_START_UTC,
        FETCH_START_UTC,
        HOLDOUT_END_UTC,
        HOLDOUT_START_UTC,
        MAX_RETRIES,
        MIN_VALID_BAR_RATIO,
        REQUEST_TIMEOUT_SEC,
        WARMUP_BARS_REQUIRED,
        CollectedMarketData,
        HttpResponseLike,
        HttpSessionLike,
        expected_hourly_bars,
        fetch_market_h1_candles,
        format_utc,
        parse_remaining_sec,
        read_market_cache,
        write_market_cache,
    )
    from freeze_daily_sma_roster import (  # type: ignore[no-redef]
        DEV_END_EXCL,
        DEV_START,
        HOLDOUT_END_EXCL,
        HOLDOUT_START,
        MAX_MISSING_HOLD_RATE,
        DailyCloseWindowStats,
        compute_window_missing_hold_stats,
        extract_daily_close_dates,
    )

# ── 사전 등록 고정 상수 (docs/DAILY_SMA20_LARGECAP_PREREG_20261208.md §3~§4) ──

UPBIT_MARKETS_URL: Final[str] = "https://api.upbit.com/v1/market/all"
UPBIT_DAILY_URL: Final[str] = "https://api.upbit.com/v1/candles/days"

FULL_RANK_TO_UTC: Final[str] = "2021-12-01T00:00:00Z"
RECENT_RANK_TO_UTC: Final[str] = "2025-12-01T00:00:00Z"
RECENT_FETCH_START_UTC: Final[datetime] = datetime(2025, 11, 1, 0, 0, 0, tzinfo=timezone.utc)

TARGET_FULL_N: Final[int] = 12
MIN_FULL_N: Final[int] = 10
MAX_FULL_SEARCH_RANK: Final[int] = 30
TARGET_RECENT_CANDIDATES: Final[int] = 10

EXPECTED_BTC_SHA256: Final[str] = (
    "1158be2c735415ea0bafedd36936eaf606c28c9bf155f8d3942386c870c3ad15"
)

EXCLUDED_EXACT_MARKETS: Final[frozenset[str]] = frozenset(
    {
        "KRW-USDT",
        "KRW-USDC",
        "KRW-DAI",
        "KRW-TUSD",
        "KRW-USDE",
        "KRW-FDUSD",
        "KRW-PYUSD",
        "KRW-XAUT",
        "KRW-PAXG",
        "KRW-WBTC",
        "KRW-WETH",
        "KRW-STETH",
        "KRW-CBETH",
        "KRW-RETH",
        "KRW-SOLVBTC",
    }
)

EXCLUDED_NAME_KEYWORDS: Final[tuple[str, ...]] = (
    "wrapped",
    "staked",
    "usd",
    "tether",
    "gold",
)

SCRIPT_DIR: Final[Path] = Path(__file__).resolve().parent
DEFAULT_BASE_ROSTER: Final[Path] = SCRIPT_DIR / "frozen" / "roster_freeze.json"
DEFAULT_BASE_CACHE_DIR: Final[Path] = SCRIPT_DIR / "cache"
DEFAULT_LARGECAP_CACHE_DIR: Final[Path] = SCRIPT_DIR / "cache_largecap"
DEFAULT_FROZEN_DIR: Final[Path] = SCRIPT_DIR / "frozen"


@dataclass(frozen=True)
class VolumeRankEntry:
    """특정 시점 직전 30일 일봉 누적 거래대금 순위 항목."""

    market: str
    english_name: str
    korean_name: str
    days_count: int
    acc_trade_price_30d: float


@dataclass(frozen=True)
class MarketEligibilityResult:
    """단일 마켓의 사전 적격 필터(워밍업·유효봉 비율·B1 결측 HOLD) 판정 결과."""

    market: str
    group: str  # "full" | "recent"
    rank_by_volume: int
    acc_trade_price_30d: float
    status: str
    total_bars: int
    warmup_bars: int
    dev_valid_ratio: Optional[float]
    holdout_valid_ratio: float
    dev_missing_hold_rate: Optional[float]
    holdout_missing_hold_rate: float
    eligible: bool
    reject_reason: Optional[str]


def sha256_file(path: Path) -> str:
    """파일의 SHA-256 16진수 해시를 반환한다."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_seen_26_markets(base_roster_path: Path) -> frozenset[str]:
    """기존 연구(`roster_freeze.json`)에서 기열람한 26개 마켓 집합을 로드한다."""
    data = json.loads(base_roster_path.read_text(encoding="utf-8"))
    seen: set[str] = set()
    for key in (
        "panel_m_dev",
        "panel_m_holdout",
        "panel_g_dev",
        "panel_g_holdout",
        "excluded_dev",
        "excluded_holdout",
    ):
        for m in data.get(key, []):
            seen.add(str(m))
    return frozenset(seen)


def check_market_exclusion_reason(
    market_obj: Mapping[str, Any],
    seen_markets: frozenset[str],
) -> Optional[str]:
    """사전 등록 §3-1② 제외 규칙에 따라 마켓의 제외 사유를 반환한다(통과 시 None).

    Args:
        market_obj: 업비트 `/v1/market/all?isDetails=true` 단일 항목.
        seen_markets: 기열람 26종 집합.

    Returns:
        제외 사유 문자열 또는 적격 후보일 경우 ``None``.
    """
    market = str(market_obj.get("market", "")).strip()
    if not market.startswith("KRW-"):
        return "NON_KRW"
    if market in seen_markets:
        return "ALREADY_SEEN_26"

    # 최신 스키마(market_event.warning) 우선 확인 후 구 필드(market_warning) 폴백
    market_event = market_obj.get("market_event")
    if isinstance(market_event, Mapping) and bool(market_event.get("warning")):
        return "MARKET_EVENT_WARNING"
    if str(market_obj.get("market_warning", "")).upper() == "CAUTION":
        return "MARKET_WARNING_CAUTION"

    if market in EXCLUDED_EXACT_MARKETS:
        return "EXCLUDED_EXACT_LIST"

    eng = str(market_obj.get("english_name", "")).lower()
    kor = str(market_obj.get("korean_name", "")).lower()
    combined_name = f"{eng} {kor}"
    for kw in EXCLUDED_NAME_KEYWORDS:
        if kw in combined_name:
            return f"EXCLUDED_NAME_KEYWORD:{kw}"

    return None


def rank_volume_entries(entries: Iterable[VolumeRankEntry]) -> list[VolumeRankEntry]:
    """30일 누적 거래대금 내림차순, 동률 시 마켓 코드 알파벳 오름차순으로 정렬한다."""
    return sorted(
        entries,
        key=lambda e: (-e.acc_trade_price_30d, e.market),
    )


def _http_get_json_with_retry(
    http: HttpSessionLike,
    url: str,
    params: Optional[Mapping[str, Any]] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    base_sleep_sec: float = DEFAULT_SLEEP_SEC,
) -> Any:
    """업비트 공개 API GET 호출(429/5xx 재시도 및 Remaining-Req 속도 제한 준수)."""
    last_err: Optional[Exception] = None
    for attempt in range(MAX_RETRIES):
        try:
            resp: HttpResponseLike = http.get(
                url,
                params=params,
                headers={"Accept": "application/json"},
                timeout=REQUEST_TIMEOUT_SEC,
            )
            if resp.status_code == 404:
                return []
            if resp.status_code == 429 or resp.status_code >= 500:
                sleep_fn(min(5.0, 0.5 * (2**attempt)))
                continue
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")

            remaining = parse_remaining_sec(resp.headers.get("Remaining-Req"))
            if remaining is not None and remaining <= 2:
                sleep_fn(max(base_sleep_sec, 0.5))
            else:
                sleep_fn(base_sleep_sec)
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            sleep_fn(min(5.0, 0.5 * (2**attempt)))
    raise RuntimeError(f"업비트 API 호출 실패 ({url}, params={params}): {last_err}")


def fetch_30d_trade_volume(
    http: HttpSessionLike,
    market: str,
    to_utc: str,
    sleep_fn: Callable[[float], None] = time.sleep,
    base_sleep_sec: float = DEFAULT_SLEEP_SEC,
) -> tuple[int, float]:
    """지정 시점(`to_utc`) 직전 30일 일봉 누적 거래대금 합계를 조회한다."""
    rows = _http_get_json_with_retry(
        http,
        UPBIT_DAILY_URL,
        params={"market": market, "to": to_utc, "count": 30},
        sleep_fn=sleep_fn,
        base_sleep_sec=base_sleep_sec,
    )
    if not isinstance(rows, list) or not rows:
        return 0, 0.0
    total_price = 0.0
    valid_days = 0
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        price = row.get("candle_acc_trade_price")
        if price is None:
            continue
        total_price += float(price)
        valid_days += 1
    return valid_days, total_price


def evaluate_full_eligibility(
    data: CollectedMarketData,
    rank_by_volume: int,
    acc_trade_price_30d: float,
    warmup_required: int = WARMUP_BARS_REQUIRED,
    min_valid_ratio: float = MIN_VALID_BAR_RATIO,
    max_missing_hold_rate: float = MAX_MISSING_HOLD_RATE,
) -> MarketEligibilityResult:
    """`Panel L_unseen_full` 3조건(Dev 워밍업·유효봉 비율·B1 결측 HOLD)을 판정한다.

    Args:
        data: 수집된 H1 캔들 데이터.
        rank_by_volume: 2021-12-01 기준 30일 거래대금 순위(1-based).
        acc_trade_price_30d: 30일 누적 거래대금(KRW).
        warmup_required: Dev 시작 이전 최소 유효 H1 봉 수(기본 500).
        min_valid_ratio: Dev/Hold-out 최소 유효봉 비율(기본 0.50).
        max_missing_hold_rate: Dev/Hold-out 최대 20일 창 결측 HOLD 비율(기본 0.10).

    Returns:
        MarketEligibilityResult 인스턴스.
    """
    if data.status != "OK":
        return MarketEligibilityResult(
            market=data.market,
            group="full",
            rank_by_volume=rank_by_volume,
            acc_trade_price_30d=acc_trade_price_30d,
            status=data.status,
            total_bars=len(data.candles),
            warmup_bars=0,
            dev_valid_ratio=0.0,
            holdout_valid_ratio=0.0,
            dev_missing_hold_rate=1.0,
            holdout_missing_hold_rate=1.0,
            eligible=False,
            reject_reason=f"STATUS_{data.status}",
        )

    times = [c.time_utc for c in data.candles]
    warmup_bars = sum(1 for t in times if t < DEV_START_UTC)
    dev_bars = sum(1 for t in times if DEV_START_UTC <= t < DEV_END_UTC)
    ho_bars = sum(1 for t in times if HOLDOUT_START_UTC <= t < HOLDOUT_END_UTC)

    dev_expected = expected_hourly_bars(DEV_START_UTC, DEV_END_UTC)
    ho_expected = expected_hourly_bars(HOLDOUT_START_UTC, HOLDOUT_END_UTC)
    dev_ratio = dev_bars / dev_expected if dev_expected > 0 else 0.0
    ho_ratio = ho_bars / ho_expected if ho_expected > 0 else 0.0

    candle_dicts = [{"t": format_utc(t)} for t in times]
    close_dates = extract_daily_close_dates(candle_dicts)
    dev_b1: DailyCloseWindowStats = compute_window_missing_hold_stats(
        close_dates, DEV_START, DEV_END_EXCL, max_missing_hold_rate=max_missing_hold_rate
    )
    ho_b1: DailyCloseWindowStats = compute_window_missing_hold_stats(
        close_dates, HOLDOUT_START, HOLDOUT_END_EXCL, max_missing_hold_rate=max_missing_hold_rate
    )

    reasons: list[str] = []
    if warmup_bars < warmup_required:
        reasons.append(f"WARMUP_LT_{warmup_required}({warmup_bars})")
    if dev_ratio < min_valid_ratio:
        reasons.append(f"DEV_RATIO_LT_{min_valid_ratio}({dev_ratio:.4f})")
    if ho_ratio < min_valid_ratio:
        reasons.append(f"HO_RATIO_LT_{min_valid_ratio}({ho_ratio:.4f})")
    if not dev_b1.passes_10pct_filter:
        reasons.append(f"DEV_B1_HOLD_GT_10PCT({dev_b1.missing_hold_rate:.4f})")
    if not ho_b1.passes_10pct_filter:
        reasons.append(f"HO_B1_HOLD_GT_10PCT({ho_b1.missing_hold_rate:.4f})")

    return MarketEligibilityResult(
        market=data.market,
        group="full",
        rank_by_volume=rank_by_volume,
        acc_trade_price_30d=round(acc_trade_price_30d, 2),
        status=data.status,
        total_bars=len(data.candles),
        warmup_bars=warmup_bars,
        dev_valid_ratio=round(dev_ratio, 6),
        holdout_valid_ratio=round(ho_ratio, 6),
        dev_missing_hold_rate=dev_b1.missing_hold_rate,
        holdout_missing_hold_rate=ho_b1.missing_hold_rate,
        eligible=(len(reasons) == 0),
        reject_reason="; ".join(reasons) if reasons else None,
    )


def evaluate_recent_eligibility(
    data: CollectedMarketData,
    rank_by_volume: int,
    acc_trade_price_30d: float,
    warmup_required: int = WARMUP_BARS_REQUIRED,
    min_valid_ratio: float = MIN_VALID_BAR_RATIO,
    max_missing_hold_rate: float = MAX_MISSING_HOLD_RATE,
) -> MarketEligibilityResult:
    """`Panel L_unseen_recent` Hold-out 전용 적격 필터를 판정한다."""
    if data.status != "OK":
        return MarketEligibilityResult(
            market=data.market,
            group="recent",
            rank_by_volume=rank_by_volume,
            acc_trade_price_30d=acc_trade_price_30d,
            status=data.status,
            total_bars=len(data.candles),
            warmup_bars=0,
            dev_valid_ratio=None,
            holdout_valid_ratio=0.0,
            dev_missing_hold_rate=None,
            holdout_missing_hold_rate=1.0,
            eligible=False,
            reject_reason=f"STATUS_{data.status}",
        )

    times = [c.time_utc for c in data.candles]
    warmup_bars = sum(1 for t in times if t < HOLDOUT_START_UTC)
    ho_bars = sum(1 for t in times if HOLDOUT_START_UTC <= t < HOLDOUT_END_UTC)
    ho_expected = expected_hourly_bars(HOLDOUT_START_UTC, HOLDOUT_END_UTC)
    ho_ratio = ho_bars / ho_expected if ho_expected > 0 else 0.0

    candle_dicts = [{"t": format_utc(t)} for t in times]
    close_dates = extract_daily_close_dates(candle_dicts)
    ho_b1 = compute_window_missing_hold_stats(
        close_dates, HOLDOUT_START, HOLDOUT_END_EXCL, max_missing_hold_rate=max_missing_hold_rate
    )

    reasons: list[str] = []
    if warmup_bars < warmup_required:
        reasons.append(f"HO_WARMUP_LT_{warmup_required}({warmup_bars})")
    if ho_ratio < min_valid_ratio:
        reasons.append(f"HO_RATIO_LT_{min_valid_ratio}({ho_ratio:.4f})")
    if not ho_b1.passes_10pct_filter:
        reasons.append(f"HO_B1_HOLD_GT_10PCT({ho_b1.missing_hold_rate:.4f})")

    return MarketEligibilityResult(
        market=data.market,
        group="recent",
        rank_by_volume=rank_by_volume,
        acc_trade_price_30d=round(acc_trade_price_30d, 2),
        status=data.status,
        total_bars=len(data.candles),
        warmup_bars=warmup_bars,
        dev_valid_ratio=None,
        holdout_valid_ratio=round(ho_ratio, 6),
        dev_missing_hold_rate=None,
        holdout_missing_hold_rate=ho_b1.missing_hold_rate,
        eligible=(len(reasons) == 0),
        reject_reason="; ".join(reasons) if reasons else None,
    )


def select_final_full_panel(
    evaluated_full: Sequence[MarketEligibilityResult],
    target_n: int = TARGET_FULL_N,
    min_n: int = MIN_FULL_N,
) -> list[str]:
    """적격 통과 종목에서 최종 `Panel L_unseen_full` 명단을 확정한다(미달 시 중단)."""
    passed = [r.market for r in evaluated_full if r.eligible]
    if len(passed) < min_n:
        raise RuntimeError(
            f"Panel L_unseen_full 적격 종목 수({len(passed)})가 최소 기준({min_n}) 미만입니다. "
            "사전 등록 §3-2 규칙에 따라 실행을 중단합니다."
        )
    return passed[:target_n]


def copy_and_verify_btc_candle(
    source_btc_path: Path,
    target_cache_dir: Path,
    expected_sha256: str = EXPECTED_BTC_SHA256,
) -> str:
    """동결된 `KRW-BTC.json.gz`를 신규 캐시 폴더로 복사하고 SHA-256을 검증한다."""
    if not source_btc_path.exists():
        raise FileNotFoundError(f"원본 BTC 캔들 파일이 없습니다: {source_btc_path}")
    src_sha = sha256_file(source_btc_path)
    if src_sha != expected_sha256:
        raise ValueError(
            f"원본 KRW-BTC.json.gz SHA-256 불일치: expected={expected_sha256}, actual={src_sha}"
        )
    target_cache_dir.mkdir(parents=True, exist_ok=True)
    dst_path = target_cache_dir / "KRW-BTC.json.gz"
    shutil.copy2(source_btc_path, dst_path)
    dst_sha = sha256_file(dst_path)
    if dst_sha != expected_sha256:
        raise ValueError(
            f"복사본 KRW-BTC.json.gz SHA-256 불일치: expected={expected_sha256}, actual={dst_sha}"
        )
    return dst_sha


def build_roster_payload(
    panel_l_full: Sequence[str],
    panel_l_recent: Sequence[str],
    evaluated_full: Sequence[MarketEligibilityResult],
    evaluated_recent: Sequence[MarketEligibilityResult],
    excluded_log: Sequence[Mapping[str, Any]],
    markets_snapshot_sha256: str,
    cache_sha256: Mapping[str, str],
    frozen_at_utc: str,
) -> dict[str, Any]:
    """`CandleJsonGzLoader.java` 4키 규격과 호환되는 동결 로스터 JSON을 구성한다."""
    return {
        "frozen_at_utc": frozen_at_utc,
        "prereg_doc": "docs/DAILY_SMA20_LARGECAP_PREREG_20261208.md",
        "full_rank_to_utc": FULL_RANK_TO_UTC,
        "recent_rank_to_utc": RECENT_RANK_TO_UTC,
        "upbit_markets_snapshot_sha256": markets_snapshot_sha256,
        # ExitStudyRunner / CandleJsonGzLoader 4개 필수 키 매핑 (§4 B2①)
        "panel_g_dev": list(panel_l_full),
        "panel_g_holdout": list(panel_l_full),
        "panel_m_dev": [],
        "panel_m_holdout": list(panel_l_recent),
        # 명시적 논리 패널 별칭
        "panel_l_unseen_full": list(panel_l_full),
        "panel_l_unseen_recent": list(panel_l_recent),
        "evaluated_full": [asdict(r) for r in evaluated_full],
        "evaluated_recent": [asdict(r) for r in evaluated_recent],
        "excluded_markets_count": len(excluded_log),
        "excluded_markets": list(excluded_log),
        "cache_sha256": dict(sorted(cache_sha256.items())),
    }


def write_sha256_manifest(files: Sequence[Path], out_path: Path, base_dir: Path) -> None:
    """지정된 파일들의 SHA-256 체크섬 매니페스트를 저장한다."""
    lines: list[str] = []
    for p in sorted(files, key=lambda x: x.as_posix()):
        rel = p.relative_to(base_dir).as_posix()
        lines.append(f"{sha256_file(p)}  {rel}")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_collection(
    base_roster_path: Path = DEFAULT_BASE_ROSTER,
    base_cache_dir: Path = DEFAULT_BASE_CACHE_DIR,
    largecap_cache_dir: Path = DEFAULT_LARGECAP_CACHE_DIR,
    frozen_dir: Path = DEFAULT_FROZEN_DIR,
    force_refetch: bool = False,
    http_session: Optional[HttpSessionLike] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """전체 스크리닝·수집·적격 필터·SHA 동결 파이프라인을 실행한다."""
    http: HttpSessionLike = http_session if http_session is not None else requests.Session()
    seen_26 = load_seen_26_markets(base_roster_path)
    frozen_dir.mkdir(parents=True, exist_ok=True)
    largecap_cache_dir.mkdir(parents=True, exist_ok=True)

    # 1. BTC 캔들 복사 및 SHA-256 검증
    btc_sha = copy_and_verify_btc_candle(
        base_cache_dir / "KRW-BTC.json.gz", largecap_cache_dir
    )
    print(f"[BTC] KRW-BTC.json.gz 복사 및 SHA-256 검증 완료: {btc_sha[:16]}...")

    # 2. 업비트 전체 마켓 조회 및 원본 스냅샷 동결
    fetched_at_utc = format_utc(datetime.now(timezone.utc))
    all_markets_raw = _http_get_json_with_retry(
        http, UPBIT_MARKETS_URL, params={"isDetails": "true"}, sleep_fn=sleep_fn
    )
    snapshot_path = frozen_dir / "upbit_markets_snapshot_20261208.json"
    snapshot_payload = {
        "fetched_at_utc": fetched_at_utc,
        "url": f"{UPBIT_MARKETS_URL}?isDetails=true",
        "count": len(all_markets_raw),
        "markets": all_markets_raw,
    }
    snapshot_path.write_text(
        json.dumps(snapshot_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    snapshot_sha = sha256_file(snapshot_path)
    print(f"[MARKETS] 전체 {len(all_markets_raw)}개 조회·동결 (SHA: {snapshot_sha[:16]}...)")

    # 3. 제외 규칙 적용
    candidates: list[Mapping[str, Any]] = []
    excluded_log: list[dict[str, Any]] = []
    for item in all_markets_raw:
        if not isinstance(item, Mapping):
            continue
        reason = check_market_exclusion_reason(item, seen_26)
        if reason is None:
            candidates.append(item)
        elif str(item.get("market", "")).startswith("KRW-"):
            excluded_log.append(
                {
                    "market": str(item.get("market", "")),
                    "english_name": str(item.get("english_name", "")),
                    "reason": reason,
                }
            )
    print(
        f"[FILTER] KRW 후보 {len(candidates)}종 통과 / KRW 제외 {len(excluded_log)}종"
    )

    # 4. Dev 직전 30일(2021-12-01) 누적 거래대금 순위 산출
    full_vol_entries: list[VolumeRankEntry] = []
    no_2021_candidates: list[Mapping[str, Any]] = []
    for idx, item in enumerate(candidates, start=1):
        market = str(item["market"])
        days_cnt, vol_sum = fetch_30d_trade_volume(
            http, market, FULL_RANK_TO_UTC, sleep_fn=sleep_fn
        )
        if days_cnt > 0 and vol_sum > 0:
            full_vol_entries.append(
                VolumeRankEntry(
                    market=market,
                    english_name=str(item.get("english_name", "")),
                    korean_name=str(item.get("korean_name", "")),
                    days_count=days_cnt,
                    acc_trade_price_30d=vol_sum,
                )
            )
        else:
            no_2021_candidates.append(item)
        if idx % 25 == 0 or idx == len(candidates):
            print(
                f"[RANK-2021] {idx}/{len(candidates)} 완료 "
                f"(2021 이력 보유 {len(full_vol_entries)}종, 신생 {len(no_2021_candidates)}종)"
            )

    ranked_full = rank_volume_entries(full_vol_entries)
    print(
        "[RANK-2021 TOP 15] "
        + ", ".join(f"{e.market}({e.acc_trade_price_30d/1e9:.1f}B)" for e in ranked_full[:15])
    )

    # 5. `Panel L_unseen_full` 상위 30위 내 순차 H1 수집 & 3조건 필터 (12종 확보 시 종료)
    evaluated_full: list[MarketEligibilityResult] = []
    passed_full_count = 0
    for rank_idx, entry in enumerate(ranked_full[:MAX_FULL_SEARCH_RANK], start=1):
        cache_path = largecap_cache_dir / f"{entry.market}.json.gz"
        if cache_path.exists() and not force_refetch:
            data = read_market_cache(cache_path)
            print(f"[FULL #{rank_idx:02d}] {entry.market} 캐시 재사용 ({len(data.candles)}봉)")
        else:
            print(f"[FULL #{rank_idx:02d}] {entry.market} H1 수집 시작...")
            data = fetch_market_h1_candles(
                market=entry.market,
                panel="G",
                fetch_start=FETCH_START_UTC,
                eval_end=HOLDOUT_END_UTC,
                session=http,
                sleep_fn=sleep_fn,
            )
            write_market_cache(data, largecap_cache_dir)
            print(f"[FULL #{rank_idx:02d}] {entry.market} 수집 완료 ({len(data.candles)}봉)")

        res = evaluate_full_eligibility(data, rank_idx, entry.acc_trade_price_30d)
        evaluated_full.append(res)
        status_tag = "PASS" if res.eligible else f"FAIL({res.reject_reason})"
        print(
            f"   -> {entry.market}: warmup={res.warmup_bars}, "
            f"dev_b1={res.dev_missing_hold_rate}, ho_b1={res.holdout_missing_hold_rate} => {status_tag}"
        )
        if res.eligible:
            passed_full_count += 1
            if passed_full_count >= TARGET_FULL_N:
                break

    panel_l_full = select_final_full_panel(evaluated_full)
    print(f"[PANEL L_unseen_full 확정 ({len(panel_l_full)}종)] {panel_l_full}")

    # 6. `Panel L_unseen_recent` (Hold-out 직전 30일 2025-12-01 기준 상위 10종)
    recent_vol_entries: list[VolumeRankEntry] = []
    for item in no_2021_candidates:
        market = str(item["market"])
        days_cnt, vol_sum = fetch_30d_trade_volume(
            http, market, RECENT_RANK_TO_UTC, sleep_fn=sleep_fn
        )
        if days_cnt > 0 and vol_sum > 0:
            recent_vol_entries.append(
                VolumeRankEntry(
                    market=market,
                    english_name=str(item.get("english_name", "")),
                    korean_name=str(item.get("korean_name", "")),
                    days_count=days_cnt,
                    acc_trade_price_30d=vol_sum,
                )
            )
    ranked_recent = rank_volume_entries(recent_vol_entries)
    print(
        "[RANK-2025 TOP 10] "
        + ", ".join(
            f"{e.market}({e.acc_trade_price_30d/1e9:.1f}B)"
            for e in ranked_recent[:TARGET_RECENT_CANDIDATES]
        )
    )

    evaluated_recent: list[MarketEligibilityResult] = []
    for rank_idx, entry in enumerate(ranked_recent[:TARGET_RECENT_CANDIDATES], start=1):
        cache_path = largecap_cache_dir / f"{entry.market}.json.gz"
        if cache_path.exists() and not force_refetch:
            data = read_market_cache(cache_path)
        else:
            print(f"[RECENT #{rank_idx:02d}] {entry.market} Hold-out H1 수집 시작...")
            data = fetch_market_h1_candles(
                market=entry.market,
                panel="M",
                fetch_start=RECENT_FETCH_START_UTC,
                eval_end=HOLDOUT_END_UTC,
                session=http,
                sleep_fn=sleep_fn,
            )
            write_market_cache(data, largecap_cache_dir)
        res = evaluate_recent_eligibility(data, rank_idx, entry.acc_trade_price_30d)
        evaluated_recent.append(res)
        status_tag = "PASS" if res.eligible else f"FAIL({res.reject_reason})"
        print(
            f"   -> {entry.market}: ho_warmup={res.warmup_bars}, "
            f"ho_b1={res.holdout_missing_hold_rate} => {status_tag}"
        )

    panel_l_recent = [r.market for r in evaluated_recent if r.eligible]
    print(f"[PANEL L_unseen_recent 확정 ({len(panel_l_recent)}종)] {panel_l_recent}")

    # 7. 캐시 SHA-256 집계 및 로스터 동결
    cache_files = sorted(largecap_cache_dir.glob("*.json.gz"))
    cache_sha256 = {p.name: sha256_file(p) for p in cache_files}

    roster_payload = build_roster_payload(
        panel_l_full=panel_l_full,
        panel_l_recent=panel_l_recent,
        evaluated_full=evaluated_full,
        evaluated_recent=evaluated_recent,
        excluded_log=excluded_log,
        markets_snapshot_sha256=snapshot_sha,
        cache_sha256=cache_sha256,
        frozen_at_utc=format_utc(datetime.now(timezone.utc)),
    )
    roster_path = frozen_dir / "largecap_roster_freeze.json"
    roster_path.write_text(
        json.dumps(roster_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    manifest_files = [snapshot_path, roster_path, *cache_files]
    manifest_path = frozen_dir / "SHA256SUMS_LARGECAP.txt"
    write_sha256_manifest(manifest_files, manifest_path, SCRIPT_DIR)
    print(f"[FREEZE] 완료: {roster_path} / {manifest_path}")
    return roster_payload


def main() -> None:
    """CLI 진입점."""
    parser = argparse.ArgumentParser(
        description="DAILY_SMA20 + A1_D 미관측 대형주 H1 수집 및 사전 동결"
    )
    parser.add_argument("--force", action="store_true", help="기존 캐시 무시 재수집")
    args = parser.parse_args()
    run_collection(force_refetch=args.force)


if __name__ == "__main__":
    main()
