# -*- coding: utf-8 -*-
"""collect_largecap_unseen.py 단위 테스트."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.exit_study.collect_candles import (
    DEV_END_UTC,
    DEV_START_UTC,
    FETCH_START_UTC,
    HOLDOUT_END_UTC,
    HOLDOUT_START_UTC,
    CollectedMarketData,
    NormalizedCandle,
)
from scripts.exit_study.collect_largecap_unseen import (
    MarketEligibilityResult,
    VolumeRankEntry,
    build_roster_payload,
    check_market_exclusion_reason,
    copy_and_verify_btc_candle,
    evaluate_full_eligibility,
    rank_volume_entries,
    select_final_full_panel,
)


def _make_hourly_candles(start_utc: datetime, end_utc: datetime) -> tuple[NormalizedCandle, ...]:
    """연속 H1 더미 캔들 생성."""
    out: list[NormalizedCandle] = []
    cur = start_utc
    while cur < end_utc:
        out.append(
            NormalizedCandle(
                time_utc=cur,
                open="100",
                high="105",
                low="95",
                close="102",
                volume="10",
            )
        )
        cur += timedelta(hours=1)
    return tuple(out)


def test_exclusion_rules_cover_seen_warning_stable_and_wrapped() -> None:
    """기열람 26종, 거래유의(구/신 스키마), 스테이블, 래핑/스테이킹 토큰 제외를 검증한다."""
    seen = frozenset({"KRW-BTC", "KRW-ETH", "KRW-NEAR"})

    assert check_market_exclusion_reason({"market": "BTC-ETH"}, seen) == "NON_KRW"
    assert check_market_exclusion_reason({"market": "KRW-BTC"}, seen) == "ALREADY_SEEN_26"
    assert (
        check_market_exclusion_reason(
            {"market": "KRW-FOO", "market_event": {"warning": True}}, seen
        )
        == "MARKET_EVENT_WARNING"
    )
    assert (
        check_market_exclusion_reason(
            {"market": "KRW-FOO", "market_warning": "CAUTION"}, seen
        )
        == "MARKET_WARNING_CAUTION"
    )
    assert (
        check_market_exclusion_reason({"market": "KRW-USDT", "english_name": "Tether"}, seen)
        == "EXCLUDED_EXACT_LIST"
    )
    assert (
        check_market_exclusion_reason(
            {"market": "KRW-NEWW", "english_name": "Wrapped Bitcoin"}, seen
        )
        == "EXCLUDED_NAME_KEYWORD:wrapped"
    )
    assert (
        check_market_exclusion_reason(
            {"market": "KRW-ADA", "english_name": "Cardano", "korean_name": "에이다"}, seen
        )
        is None
    )


def test_rank_volume_entries_tiebreaker_is_alphabetical() -> None:
    """거래대금 내림차순 정렬 및 동률 시 알파벳 오름차순 타이브레이커를 검증한다."""
    entries = [
        VolumeRankEntry("KRW-XLM", "Lumen", "스텔라루멘", 30, 100.0),
        VolumeRankEntry("KRW-ADA", "Cardano", "에이다", 30, 100.0),
        VolumeRankEntry("KRW-DOGE", "Dogecoin", "도지코인", 30, 250.0),
    ]
    ranked = rank_volume_entries(entries)
    assert [e.market for e in ranked] == ["KRW-DOGE", "KRW-ADA", "KRW-XLM"]


def test_evaluate_full_eligibility_enforces_warmup_500_bars() -> None:
    """Minor 4: Dev 시작 이전 워밍업 500봉 미만은 탈락하고 500봉 이상은 통과해야 한다."""
    # Dev + Hold-out 전체 연속 봉
    body = _make_hourly_candles(DEV_START_UTC, HOLDOUT_END_UTC)

    # 499봉 워밍업 (탈락)
    warmup_499 = _make_hourly_candles(DEV_START_UTC - timedelta(hours=499), DEV_START_UTC)
    data_499 = CollectedMarketData(
        market="KRW-TEST",
        panel="G",
        status="OK",
        timeframe="H1",
        fetch_start_utc=FETCH_START_UTC,
        eval_end_utc=HOLDOUT_END_UTC,
        fetched_at_utc=HOLDOUT_END_UTC,
        duplicates_removed=0,
        candles=warmup_499 + body,
    )
    res_499 = evaluate_full_eligibility(data_499, rank_by_volume=1, acc_trade_price_30d=1e12)
    assert not res_499.eligible
    assert res_499.warmup_bars == 499
    assert res_499.reject_reason is not None and "WARMUP_LT_500" in res_499.reject_reason

    # 500봉 워밍업 (통과)
    warmup_500 = _make_hourly_candles(DEV_START_UTC - timedelta(hours=500), DEV_START_UTC)
    data_500 = CollectedMarketData(
        market="KRW-TEST",
        panel="G",
        status="OK",
        timeframe="H1",
        fetch_start_utc=FETCH_START_UTC,
        eval_end_utc=HOLDOUT_END_UTC,
        fetched_at_utc=HOLDOUT_END_UTC,
        duplicates_removed=0,
        candles=warmup_500 + body,
    )
    res_500 = evaluate_full_eligibility(data_500, rank_by_volume=1, acc_trade_price_30d=1e12)
    assert res_500.eligible
    assert res_500.warmup_bars == 500
    assert res_500.reject_reason is None


def test_select_final_full_panel_n_bounds() -> None:
    """Minor 3: 적격 12종 이상은 12종, 10~11종은 그대로 진행, 10종 미만은 예외 중단."""
    def _mk(n: int) -> list[MarketEligibilityResult]:
        return [
            MarketEligibilityResult(
                market=f"KRW-C{i:02d}",
                group="full",
                rank_by_volume=i,
                acc_trade_price_30d=1e11,
                status="OK",
                total_bars=43000,
                warmup_bars=744,
                dev_valid_ratio=0.99,
                holdout_valid_ratio=0.99,
                dev_missing_hold_rate=0.0,
                holdout_missing_hold_rate=0.0,
                eligible=True,
                reject_reason=None,
            )
            for i in range(1, n + 1)
        ]

    assert len(select_final_full_panel(_mk(15))) == 12
    assert len(select_final_full_panel(_mk(10))) == 10
    with pytest.raises(RuntimeError, match="최소 기준"):
        select_final_full_panel(_mk(9))


def test_copy_and_verify_btc_candle_detects_mismatch(tmp_path: Path) -> None:
    """B2③: BTC 복사 시 SHA-256 일치 검증 및 불일치 예외를 확인한다."""
    src = tmp_path / "src" / "KRW-BTC.json.gz"
    src.parent.mkdir()
    payload = b"dummy-btc-gzip-bytes"
    src.write_bytes(payload)
    good_sha = hashlib.sha256(payload).hexdigest()

    dst_dir = tmp_path / "dst"
    assert copy_and_verify_btc_candle(src, dst_dir, expected_sha256=good_sha) == good_sha
    assert (dst_dir / "KRW-BTC.json.gz").exists()

    with pytest.raises(ValueError, match="SHA-256 불일치"):
        copy_and_verify_btc_candle(src, dst_dir, expected_sha256="0" * 64)


def test_build_roster_payload_has_four_runner_keys() -> None:
    """B2①: CandleJsonGzLoader.java가 요구하는 4개 키 매핑을 검증한다."""
    payload = build_roster_payload(
        panel_l_full=["KRW-DOGE", "KRW-ADA"],
        panel_l_recent=["KRW-SUI"],
        evaluated_full=[],
        evaluated_recent=[],
        excluded_log=[],
        markets_snapshot_sha256="abc",
        cache_sha256={"KRW-BTC.json.gz": "def"},
        frozen_at_utc="2026-12-08T06:55:00Z",
    )
    assert payload["panel_g_dev"] == ["KRW-DOGE", "KRW-ADA"]
    assert payload["panel_g_holdout"] == ["KRW-DOGE", "KRW-ADA"]
    assert payload["panel_m_dev"] == []
    assert payload["panel_m_holdout"] == ["KRW-SUI"]
    # JSON 직렬화 가능 여부
    assert json.loads(json.dumps(payload))["panel_m_dev"] == []
