"""scripts/exit_study/evaluate_daily_sma.py 단위 테스트."""

from __future__ import annotations

import pandas as pd
import pytest

from scripts.exit_study.evaluate_daily_sma import (
    count_completed_round_trips,
    holm_bonferroni_general,
    resolve_top_month_conc,
)


def test_holm_bonferroni_three_arms_stepdown() -> None:
    res = holm_bonferroni_general({"A1_D": 0.010, "A3_D": 0.020, "A2_D": 0.060}, alpha=0.05)
    assert res["A1_D"]["rank"] == 1
    assert res["A1_D"]["threshold"] == pytest.approx(0.05 / 3)
    assert res["A1_D"]["passed"] is True

    assert res["A3_D"]["rank"] == 2
    assert res["A3_D"]["threshold"] == pytest.approx(0.025)
    assert res["A3_D"]["passed"] is True

    assert res["A2_D"]["rank"] == 3
    assert res["A2_D"]["threshold"] == pytest.approx(0.05)
    assert res["A2_D"]["passed"] is False


def test_holm_bonferroni_stops_after_first_failure() -> None:
    res = holm_bonferroni_general({"A1_D": 0.020, "A3_D": 0.022, "A2_D": 0.030}, alpha=0.05)
    assert res["A1_D"]["passed"] is False
    assert res["A3_D"]["passed"] is False
    assert res["A2_D"]["passed"] is False


def test_count_completed_round_trips_excludes_period_end() -> None:
    df = pd.DataFrame({"exitReason": ["SL", "STRATEGY_SELL", "PERIOD_END", "TP", "PERIOD_END"]})
    assert count_completed_round_trips(df) == 3


def test_resolve_top_month_conc_returns_none_for_non_positive_return() -> None:
    assert resolve_top_month_conc({"cum_return_pct": -5.0, "top_month_conc_positive_pct": 25.0}) is None
    assert resolve_top_month_conc({"cum_return_pct": 0.0, "top_month_conc_positive_pct": 25.0}) is None
    assert resolve_top_month_conc({"cum_return_pct": 12.5, "top_month_conc_positive_pct": 33.3}) == 33.3
