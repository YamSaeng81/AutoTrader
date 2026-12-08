"""scripts/exit_study/freeze_daily_sma_roster.py 단위 테스트."""

from __future__ import annotations

from datetime import date, timedelta

from scripts.exit_study.freeze_daily_sma_roster import (
    compute_window_missing_hold_stats,
    extract_daily_close_dates,
)


def test_extract_daily_close_dates_filters_only_23_utc() -> None:
    candles = [
        {"t": "2026-01-01T22:00:00Z"},
        {"t": "2026-01-01T23:00:00Z"},
        {"t": "2026-01-02T00:00:00Z"},
        {"t": "2026-01-02T23:00:00Z"},
    ]
    assert extract_daily_close_dates(candles) == {date(2026, 1, 1), date(2026, 1, 2)}


def test_single_missing_close_causes_20_hold_days() -> None:
    # 워밍업 30일 + 평가 100일 중 평가 30일째 하루만 23:00 누락 -> 정확히 20일 HOLD 발생
    start = date(2026, 1, 1)
    end_excl = start + timedelta(days=100)
    missing_day = start + timedelta(days=30)

    close_dates = {
        start + timedelta(days=d)
        for d in range(-30, 100)
        if (start + timedelta(days=d)) != missing_day
    }

    stats = compute_window_missing_hold_stats(close_dates, start, end_excl)
    assert stats.total_days == 100
    assert stats.missing_close_days == 1
    assert stats.missing_hold_days == 20
    assert stats.missing_hold_rate == 0.2
    assert stats.passes_10pct_filter is False


def test_complete_23_utc_closes_pass_filter() -> None:
    start = date(2026, 1, 1)
    end_excl = start + timedelta(days=50)
    close_dates = {start + timedelta(days=d) for d in range(-25, 50)}

    stats = compute_window_missing_hold_stats(close_dates, start, end_excl)
    assert stats.missing_hold_days == 0
    assert stats.missing_hold_rate == 0.0
    assert stats.passes_10pct_filter is True
