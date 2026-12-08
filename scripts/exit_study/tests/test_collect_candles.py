# -*- coding: utf-8 -*-
"""업비트 H1 캔들 수집기 및 로스터 동결 단위 테스트."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

import pytest

from scripts.exit_study import collect_candles as cc


@dataclass
class FakeResponse:
    """HTTP 응답 모의 객체."""

    status_code: int
    payload: Any
    headers: Mapping[str, str]
    text: str = ""

    def json(self) -> Any:
        """모의 JSON payload를 반환한다."""
        return self.payload


class FakeSession:
    """페이지네이션과 상태 코드를 시뮬레이션하는 모의 HTTP 세션."""

    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    def get(
        self,
        url: str,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
        timeout: int = 25,
    ) -> FakeResponse:
        """요청 인수를 기록하고 등록된 핸들러를 호출한다."""
        call = {"url": url, "params": dict(params or {}), "headers": dict(headers or {})}
        self.calls.append(call)
        return self._handler(call)


def _upbit_bar(dt: datetime, price: float = 100.0, volume: float = 10.0) -> dict[str, Any]:
    """업비트 캔들 API 단일 응답 레코드를 생성한다."""
    return {
        "candle_date_time_utc": dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "opening_price": price,
        "high_price": price + 2.0,
        "low_price": price - 2.0,
        "trade_price": price + 0.5,
        "candle_acc_trade_volume": volume,
    }


def test_pagination_dedup_exclusive_end_and_no_interpolation() -> None:
    """다중 페이지 수집, 종료 경계 배타 필터링, 중복 제거, 결측 봉 미보간을 검증한다."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 6, 0, tzinfo=timezone.utc)

    # 의도적으로 03:00Z 봉을 결측시키고, 04:00Z 봉을 두 페이지에 중복 배치하며, 06:00Z(배타)를 포함
    page1 = [
        _upbit_bar(datetime(2026, 1, 1, 6, 0, tzinfo=timezone.utc), 106.0),
        _upbit_bar(datetime(2026, 1, 1, 5, 0, tzinfo=timezone.utc), 105.0),
        _upbit_bar(datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc), 104.0),
    ]
    page2 = [
        _upbit_bar(datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc), 999.0),  # 중복: 첫 응답 우선
        _upbit_bar(datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc), 102.0),
        _upbit_bar(datetime(2026, 1, 1, 1, 0, tzinfo=timezone.utc), 101.0),
        _upbit_bar(datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc), 100.0),
        _upbit_bar(datetime(2025, 12, 31, 23, 0, tzinfo=timezone.utc), 99.0),  # 하한 이전
    ]

    def handler(call: dict[str, Any]) -> FakeResponse:
        to_str = call["params"]["to"]
        if to_str == "2026-01-01T06:00:00Z":
            return FakeResponse(200, page1, {"Remaining-Req": "group=candles; min=600; sec=8"})
        return FakeResponse(200, page2, {"Remaining-Req": "group=candles; min=600; sec=8"})

    session = FakeSession(handler)
    sleeps: list[float] = []
    res = cc.fetch_market_h1_candles(
        market="KRW-BTC",
        panel="M",
        fetch_start=start,
        eval_end=end,
        session=session,
        sleep_fn=sleeps.append,
        base_sleep_sec=0.05,
        now_fn=lambda: end,
    )

    assert res.status == "OK"
    assert res.duplicates_removed == 1
    times = [c.time_utc for c in res.candles]
    # 03:00Z 결측은 보간하지 않으며, 06:00Z(배타)와 12-31T23:00Z는 제외되어야 함
    assert times == [
        datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 1, 1, 1, 0, tzinfo=timezone.utc),
        datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc),
        datetime(2026, 1, 1, 4, 0, tzinfo=timezone.utc),
        datetime(2026, 1, 1, 5, 0, tzinfo=timezone.utc),
    ]
    # 04:00Z 중복은 첫 응답(104.0)이 유지되어야 함
    bar_04 = [c for c in res.candles if c.time_utc.hour == 4][0]
    assert bar_04.open == "104"


def test_404_delisted_market_handled_gracefully() -> None:
    """KRW-BLAST 같은 상장폐지/미존재 종목의 HTTP 404가 크래시 없이 기록되는지 검증한다."""
    session = FakeSession(
        lambda _call: FakeResponse(404, {"error": {"name": 404}}, {}, '{"error":"Code not found"}')
    )
    res = cc.fetch_market_h1_candles(
        market="KRW-BLAST",
        panel="G",
        session=session,
        sleep_fn=lambda _s: None,
        now_fn=lambda: cc.HOLDOUT_END_UTC,
    )
    assert res.status == "DELISTED_OR_404"
    assert res.candles == ()
    assert "404" in (res.error_detail or "")


def test_retry_on_429_and_infinite_loop_guard() -> None:
    """429 재시도 후 성공 및 커서 정체 시 무한 루프 방지를 검증한다."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2026, 1, 1, 5, 0, tzinfo=timezone.utc)
    state = {"n": 0}

    def handler(_call: dict[str, Any]) -> FakeResponse:
        state["n"] += 1
        if state["n"] == 1:
            return FakeResponse(429, {}, {}, "Too Many Requests")
        # 커서가 02:00Z에서 더 내려가지 않는 정체 응답 시뮬레이션
        return FakeResponse(
            200,
            [_upbit_bar(datetime(2026, 1, 1, 2, 0, tzinfo=timezone.utc), 100.0)],
            {"Remaining-Req": "sec=1"},
        )

    sleeps: list[float] = []
    res = cc.fetch_market_h1_candles(
        market="KRW-ETH",
        panel="M",
        fetch_start=start,
        eval_end=end,
        session=FakeSession(handler),
        sleep_fn=sleeps.append,
        base_sleep_sec=0.05,
        now_fn=lambda: end,
    )
    assert res.status == "OK"
    assert len(res.candles) == 1
    assert state["n"] == 3  # 1회 429 + 첫 성공 + 정체 감지 1회 후 종료
    assert any(s >= 1.0 for s in sleeps)


def test_roster_50pct_boundary_missing_rate_and_freeze(tmp_path: Path) -> None:
    """50% 유효봉 경계(정확히 50% 통과 vs 49.99% 제외), 결측률, SHA256SUMS 동결을 검증한다."""
    dev_expected = cc.expected_hourly_bars(cc.DEV_START_UTC, cc.DEV_END_UTC)  # 35,064
    ho_expected = cc.expected_hourly_bars(cc.HOLDOUT_START_UTC, cc.HOLDOUT_END_UTC)  # 8,160

    def make_bars(start_dt: datetime, count: int) -> tuple[cc.NormalizedCandle, ...]:
        return tuple(
            cc.NormalizedCandle(
                time_utc=start_dt + timedelta(hours=i),
                open="100",
                high="101",
                low="99",
                close="100.5",
                volume="10",
            )
            for i in range(count)
        )

    # 코인 1: 정확히 Dev 50.0% (17,532봉), Hold-out 100% -> 둘 다 통과
    exact_50_dev = cc.CollectedMarketData(
        market="KRW-EXACT50",
        panel="G",
        status="OK",
        timeframe="H1",
        fetch_start_utc=cc.FETCH_START_UTC,
        eval_end_utc=cc.HOLDOUT_END_UTC,
        fetched_at_utc=cc.HOLDOUT_END_UTC,
        duplicates_removed=0,
        candles=make_bars(cc.DEV_START_UTC, dev_expected // 2)
        + make_bars(cc.HOLDOUT_START_UTC, ho_expected),
    )

    # 코인 2: Dev 50% 미만 (17,531봉 = 49.997%), Hold-out 50% (4,080봉) -> Dev 제외, Hold-out 통과
    new_listing = cc.CollectedMarketData(
        market="KRW-NEWCOIN",
        panel="G",
        status="OK",
        timeframe="H1",
        fetch_start_utc=cc.FETCH_START_UTC,
        eval_end_utc=cc.HOLDOUT_END_UTC,
        fetched_at_utc=cc.HOLDOUT_END_UTC,
        duplicates_removed=0,
        candles=make_bars(cc.DEV_START_UTC, (dev_expected // 2) - 1)
        + make_bars(cc.HOLDOUT_START_UTC, ho_expected // 2),
    )

    # 코인 3: 404 상장폐지
    delisted = cc.CollectedMarketData(
        market="KRW-BLAST",
        panel="G",
        status="DELISTED_OR_404",
        timeframe="H1",
        fetch_start_utc=cc.FETCH_START_UTC,
        eval_end_utc=cc.HOLDOUT_END_UTC,
        fetched_at_utc=cc.HOLDOUT_END_UTC,
        duplicates_removed=0,
        candles=(),
    )

    cache_dir = tmp_path / "cache"
    frozen_dir = tmp_path / "frozen"
    datasets = [exact_50_dev, new_listing, delisted]
    for ds in datasets:
        p = cc.write_market_cache(ds, cache_dir)
        reloaded = cc.read_market_cache(p)
        assert reloaded.market == ds.market
        assert len(reloaded.candles) == len(ds.candles)

    sha_path, roster_path, summary_path = cc.freeze_data_and_roster(
        datasets, cache_dir, frozen_dir, frozen_at_utc=cc.HOLDOUT_END_UTC
    )
    assert sha_path.exists()
    assert roster_path.exists()
    assert summary_path.exists()

    roster = json.loads(roster_path.read_text(encoding="utf-8"))
    assert roster["panel_g_dev"] == ["KRW-EXACT50"]
    assert roster["panel_g_holdout"] == ["KRW-EXACT50", "KRW-NEWCOIN"]
    assert roster["excluded_dev"] == ["KRW-NEWCOIN", "KRW-BLAST"]
    assert roster["excluded_holdout"] == ["KRW-BLAST"]

    sha_lines = [line for line in sha_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(sha_lines) == 3
    for line in sha_lines:
        digest, fname = line.split("  ")
        assert cc.sha256_file(cache_dir / fname) == digest
        assert roster["cache_sha256"][fname] == digest


def test_decimal_formatting_preserves_precision_without_scientific_notation() -> None:
    """초소형 알트코인 가격의 과학적 표기 제거를 검증한다."""
    assert cc.format_decimal_str(1.23e-05) == "0.0000123"
    assert cc.format_decimal_str(12500.0) == "12500"
    assert cc.format_decimal_str(0.0) == "0"
    assert cc.format_decimal_str("0.00000000") == "0"
