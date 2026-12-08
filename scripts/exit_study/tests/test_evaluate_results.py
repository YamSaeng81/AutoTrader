# -*- coding: utf-8 -*-
"""청산 구조 비교 오프라인 실험 평가기(evaluate_results.py) 단위 테스트."""
from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from scripts.exit_study import evaluate_results as er


def test_portfolio_metrics_exact_calculations() -> None:
    """누적 수익률, CAGR, MDD, Calmar, Sharpe, Sortino, 최고 월 기여 비중 계산 정확성을 검증한다."""
    # 59일간(1월 31일 + 2월 28일) 1월(+8% 달성), 2월(완만 상승) 시뮬레이션
    dates = list(pd.date_range("2026-01-01", periods=59, freq="D"))
    rets = np.zeros(59, dtype=float)
    rets[0] = 0.20   # +20% (1월 급등)
    rets[10] = -0.10  # -10% (MDD = -10%)
    rets[35] = 0.05  # 2월 +5%
    rets[40] = -0.02 # 2월 -2%

    m = er.compute_portfolio_metrics_from_returns(dates, rets, coin_mdd_pcts=[-12.0, -8.0])

    expected_wealth = 1.20 * 0.90 * 1.05 * 0.98
    assert m["cum_return_pct"] == pytest.approx((expected_wealth - 1.0) * 100.0, rel=1e-6)
    assert m["portfolio_mdd_pct"] == pytest.approx(-10.0, rel=1e-6)
    assert m["avg_coin_mdd_pct"] == pytest.approx(-10.0, rel=1e-6)
    expected_cagr = ((expected_wealth ** (365.0 / 59.0)) - 1.0) * 100.0
    assert m["calmar"] == pytest.approx(expected_cagr / 10.0, rel=1e-6)
    assert m["sharpe_daily"] > 0.0
    assert m["sortino_daily"] > 0.0
    # 1월 delta_w = +0.20 - 0.12 = +0.08, 2월 delta_w ≈ +0.054 - 0.02268 = +0.03132
    assert 60.0 < m["top_month_conc_positive_pct"] < 80.0
    assert m["monthly_count"] == 2
    assert m["monthly_positive_count"] == 2


def test_panel_block_bootstrap_determinism_and_power() -> None:
    """동일 시드 재현성, 블록 수(L=14/30/60), 양의 우위 신호의 단측 p값 검출을 검증한다."""
    dates = list(pd.date_range("2022-01-01", periods=180, freq="D"))
    rng = np.random.default_rng(42)
    # 매일 +0.15%p 평균 우위 + 작은 노이즈 -> 180일 누적 ≈ +27%p, 확실히 유의해야 함
    diff_strong = 0.15 + rng.normal(0.0, 0.05, size=180)
    res_a = er.panel_block_bootstrap(diff_strong, dates, block_days=30, n_boot=500, seed=20261208)
    res_b = er.panel_block_bootstrap(diff_strong, dates, block_days=30, n_boot=500, seed=20261208)

    assert res_a == res_b
    assert res_a["k_blocks"] == 6
    assert res_a["p_one_sided"] < 0.01
    assert res_a["ci_low_pct_pt"] > 0.0

    res_14 = er.panel_block_bootstrap(diff_strong, dates, block_days=14, n_boot=500, seed=20261208)
    res_60 = er.panel_block_bootstrap(diff_strong, dates, block_days=60, n_boot=500, seed=20261208)
    assert res_14["k_blocks"] == math.ceil(180 / 14)
    assert res_60["k_blocks"] == 3

    # 음의 차이 -> p값 커야 함 (> 0.5)
    res_neg = er.panel_block_bootstrap(-diff_strong, dates, block_days=30, n_boot=500, seed=20261208)
    assert res_neg["p_one_sided"] > 0.5


def test_holm_bonferroni_two_tests_cases() -> None:
    """Holm-Bonferroni 2개 검정 스텝다운 경계 케이스 3종을 검증한다."""
    # 케이스 1: (0.01, 0.04) -> 둘 다 통과 (0.01 < 0.025, 0.04 < 0.05)
    c1 = er.holm_bonferroni_two_tests({"A1": 0.01, "A2": 0.04})
    assert c1["A1"]["passed"] is True
    assert c1["A2"]["passed"] is True

    # 케이스 2: (0.03, 0.04) -> 더 작은 p가 0.025 미달 실패이므로 둘 다 탈락
    c2 = er.holm_bonferroni_two_tests({"A1": 0.03, "A2": 0.04})
    assert c2["A1"]["passed"] is False
    assert c2["A2"]["passed"] is False

    # 케이스 3: (0.01, 0.06) -> A1 통과, A2 탈락
    c3 = er.holm_bonferroni_two_tests({"A1": 0.01, "A2": 0.06})
    assert c3["A1"]["passed"] is True
    assert c3["A2"]["passed"] is False


def test_official_verdict_mdd_limit_sample_gate_and_calmar_tiebreaker() -> None:
    """MDD 1.25x 상한, Hold-out 50건 표본 게이트, Calmar 동점 타이브레이커를 검증한다."""
    base_full = {"B0_TP_FIRST": {"portfolio_mdd_pct": -20.0}, "A1": {"portfolio_mdd_pct": -24.0, "top_month_conc_positive_pct": 40.0}, "A2": {"portfolio_mdd_pct": -22.0, "top_month_conc_positive_pct": 45.0}}
    dev_stress = {
        "B0_TP_FIRST": {"cum_return_pct": 1.0},
        "A1": {"cum_return_pct": 15.0, "top_month_conc_positive_pct": 40.0},
        "A2": {"cum_return_pct": 12.0, "top_month_conc_positive_pct": 45.0},
    }
    ho_main = {
        "B0_TP_FIRST": {"cum_return_pct": 2.0},
        "A1": {"cum_return_pct": 8.0},
        "A2": {"cum_return_pct": 9.0},
    }
    ho_stress = {
        "B0_TP_FIRST": {"cum_return_pct": 1.0, "calmar": 0.5},
        "A1": {"cum_return_pct": 6.0, "calmar": 1.8, "top_month_conc_positive_pct": 50.0},
        "A2": {"cum_return_pct": 7.0, "calmar": 2.4, "top_month_conc_positive_pct": 50.0},
    }
    tr_ok = {
        "A1": {"round_trips": 60, "expectancy_entry_pct": 0.5},
        "A2": {"round_trips": 55, "expectancy_entry_pct": 0.4},
    }
    bs_ok = {
        "A1": {"theta_pct_pt": 12.0, "p_one_sided": 0.005},
        "A2": {"theta_pct_pt": 10.0, "p_one_sided": 0.015},
    }

    # 1) A1, A2 모두 (가)+(나) 통과 -> Hold-out STRESS Calmar 더 높은 A2 선정
    v1 = er.evaluate_official_verdict(base_full, dev_stress, ho_main, ho_stress, tr_ok, tr_ok, tr_ok, bs_ok)
    assert v1["tiebreaker_applied"] is True
    assert v1["selected_candidate"] == "A2"

    # 2) A2 표본 49건(< 50) -> A2는 (나) 표본 부족 탈락, A1만 선정
    tr_small_a2 = {
        "A1": {"round_trips": 60, "expectancy_entry_pct": 0.5},
        "A2": {"round_trips": 49, "expectancy_entry_pct": 0.4},
    }
    v2 = er.evaluate_official_verdict(base_full, dev_stress, ho_main, ho_stress, tr_small_a2, tr_small_a2, tr_ok, bs_ok)
    assert v2["arms"]["A2"]["gate_b"]["sample_size_pass"] is False
    assert v2["selected_candidate"] == "A1"

    # 3) A1 MDD = -26.0% (26 / 20 = 1.30 > 1.25) -> A1 (가) 탈락
    mdd_over = {
        "B0_TP_FIRST": {"portfolio_mdd_pct": -20.0},
        "A1": {"portfolio_mdd_pct": -26.0, "top_month_conc_positive_pct": 40.0},
        "A2": {"portfolio_mdd_pct": -22.0, "top_month_conc_positive_pct": 45.0},
    }
    v3 = er.evaluate_official_verdict(mdd_over, dev_stress, ho_main, ho_stress, tr_ok, tr_ok, tr_ok, bs_ok)
    assert v3["arms"]["A1"]["gate_a"]["mdd_pass"] is False
    assert v3["arms"]["A1"]["gate_a"]["passed"] is False
    assert v3["selected_candidate"] == "A2"


def test_compute_coin_daily_returns_resets_across_phases() -> None:
    """Dev와 Hold-out 경계 리셋 및 dret_init 일별 차분 항등식을 검증한다."""
    eq = pd.DataFrame(
        [
            {"phase": "DEV", "panel": "G", "coin": "KRW-A", "arm": "A1", "cost": "MAIN", "date": pd.Timestamp("2025-12-30"), "equity": 11_000_000.0},
            {"phase": "DEV", "panel": "G", "coin": "KRW-A", "arm": "A1", "cost": "MAIN", "date": pd.Timestamp("2025-12-31"), "equity": 12_000_000.0},
            {"phase": "HOLDOUT", "panel": "G", "coin": "KRW-A", "arm": "A1", "cost": "MAIN", "date": pd.Timestamp("2026-01-01"), "equity": 10_100_000.0},
            {"phase": "HOLDOUT", "panel": "G", "coin": "KRW-A", "arm": "A1", "cost": "MAIN", "date": pd.Timestamp("2026-01-02"), "equity": 10_300_000.0},
        ]
    )
    out = er.compute_coin_daily_returns(eq, initial_capital=10_000_000.0)
    dev_rows = out[out["phase"] == "DEV"].sort_values("date")
    ho_rows = out[out["phase"] == "HOLDOUT"].sort_values("date")

    assert ho_rows.iloc[0]["dret_simple"] == pytest.approx(0.01, rel=1e-9)
    assert dev_rows["dret_init"].sum() == pytest.approx((12_000_000.0 - 10_000_000.0) / 10_000_000.0, rel=1e-9)
    assert ho_rows["dret_init"].sum() == pytest.approx((10_300_000.0 - 10_000_000.0) / 10_000_000.0, rel=1e-9)


def test_build_portfolio_returns_without_daily_rebalancing() -> None:
    """극단적으로 갈라진 2코인 포트폴리오가 일별 가상 리밸런싱 없이 정확한 합산 수익률(+25.0%)을 내는지 검증한다."""
    eq = pd.DataFrame(
        [
            {"date": pd.Timestamp("2026-01-01"), "coin": "KRW-WIN", "equity": 15_000_000.0},
            {"date": pd.Timestamp("2026-01-01"), "coin": "KRW-LOSE", "equity": 7_000_000.0},
            {"date": pd.Timestamp("2026-01-02"), "coin": "KRW-WIN", "equity": 20_000_000.0},
            {"date": pd.Timestamp("2026-01-02"), "coin": "KRW-LOSE", "equity": 5_000_000.0},
        ]
    )
    dates, rets = er.build_portfolio_returns_from_equity(eq, initial_capital=10_000_000.0)
    m = er.compute_portfolio_metrics_from_returns(dates, rets)
    # 1차: (15M + 7M) / 2 = 11M (+10%), 2차: (20M + 5M) / 2 = 12.5M (+25.0% 누적)
    assert m["cum_return_pct"] == pytest.approx(25.0, rel=1e-9)

