# -*- coding: utf-8 -*-
"""evaluate_largecap.py 단위 테스트."""
from __future__ import annotations

import pandas as pd

from scripts.exit_study.evaluate_largecap import (
    ALLOWED_ARMS,
    ALTERNATIVE_ARM,
    BASELINE_ARM,
    compute_per_coin_completed_round_trips,
    evaluate_direction_agreement,
    judge_largecap_study,
)


def test_direction_agreement_ceil_and_zero_diff_not_improved() -> None:
    """Minor 5: ceil(0.6 * N) 올림 규칙 및 차이 0의 미일치 처리를 검증한다."""
    coins = [f"KRW-C{i}" for i in range(1, 13)]  # N=12 -> ceil(7.2) = 8
    base = {c: 10.0 for c in coins}
    alt = {c: (12.0 if i < 7 else 10.0) for i, c in enumerate(coins)}  # 7개 양수, 5개 0
    res = evaluate_direction_agreement(alt, base, coins)
    assert res["required_count"] == 8
    assert res["positive_count"] == 7
    assert res["passed"] is False

    alt["KRW-C8"] = 10.0001  # 8개 양수 -> 통과
    res2 = evaluate_direction_agreement(alt, base, coins)
    assert res2["positive_count"] == 8
    assert res2["passed"] is True


def test_per_coin_completed_round_trips_excludes_period_end() -> None:
    """Minor 6: PERIOD_END를 제외하고 종목별 완료 왕복 건수를 정확히 집계한다."""
    df = pd.DataFrame(
        [
            {"coin": "KRW-A", "exitReason": "STRATEGY_SELL"},
            {"coin": "KRW-A", "exitReason": "STOP_LOSS"},
            {"coin": "KRW-A", "exitReason": "PERIOD_END"},
            {"coin": "KRW-B", "exitReason": "PERIOD_END"},
        ]
    )
    counts = compute_per_coin_completed_round_trips(df, ["KRW-A", "KRW-B", "KRW-C"])
    assert counts == {"KRW-A": 2, "KRW-B": 0, "KRW-C": 0}


def test_judge_largecap_study_decision_matrix() -> None:
    """§5 공식 판정 게이트 (가)+(나) 3분기 의사결정 매트릭스를 검증한다."""
    def _mk_metrics(
        ho_ret_alt_main: float = 15.0,
        ho_ret_alt_stress: float = 10.0,
        dev_ret_alt_stress: float = 40.0,
        ho_rt_total: int = 40,
        ho_rt_median: float = 3.0,
        top_month_conc: float = 35.0,
        alt_mdd: float = -35.0,
    ) -> dict:
        return {
            "MAIN": {
                BASELINE_ARM: {
                    "DEV": {"portfolio": {"cum_return_pct": 20.0}, "trades": {}},
                    "HOLDOUT": {"portfolio": {"cum_return_pct": 5.0}, "trades": {}},
                    "FULL": {"portfolio": {"cum_return_pct": 26.0, "portfolio_mdd_pct": -30.0}},
                },
                ALTERNATIVE_ARM: {
                    "DEV": {"portfolio": {"cum_return_pct": 55.0}, "trades": {}},
                    "HOLDOUT": {
                        "portfolio": {"cum_return_pct": ho_ret_alt_main},
                        "trades": {
                            "completed_round_trips": ho_rt_total,
                            "completed_round_trips_median": ho_rt_median,
                        },
                    },
                    "FULL": {
                        "portfolio": {
                            "cum_return_pct": 70.0,
                            "portfolio_mdd_pct": alt_mdd,
                            "top_month_conc_positive_pct": top_month_conc,
                        }
                    },
                },
            },
            "STRESS": {
                BASELINE_ARM: {
                    "DEV": {"portfolio": {"cum_return_pct": 10.0}, "trades": {}},
                    "HOLDOUT": {"portfolio": {"cum_return_pct": 2.0}, "trades": {}},
                },
                ALTERNATIVE_ARM: {
                    "DEV": {
                        "portfolio": {"cum_return_pct": dev_ret_alt_stress},
                        "trades": {"expectancy_entry_pct": 2.5},
                    },
                    "HOLDOUT": {
                        "portfolio": {"cum_return_pct": ho_ret_alt_stress},
                        "trades": {"expectancy_entry_pct": 1.2},
                    },
                },
            },
        }

    boot_pass = {"MAIN": {"L30": {"theta_pct_pt": 18.5, "p_one_sided": 0.012}}}
    boot_fail = {"MAIN": {"L30": {"theta_pct_pt": 8.0, "p_one_sided": 0.12}}}
    dir_pass = {"passed": True, "positive_count": 9, "required_count": 8, "n_coins": 12}

    # 1. (가)+(나) 통과
    j1 = judge_largecap_study(_mk_metrics(), boot_pass, dir_pass)
    assert j1["verdict_label"] == "PASS_GA_AND_NA"
    assert j1["matrix_decision"] == "ADOPT_LARGECAP_TP_REMOVAL_CANDIDATE_FOR_PAPER"

    # 2. (가) 통과 · (나) 미달 (중앙값 < 2)
    j2 = judge_largecap_study(_mk_metrics(ho_rt_median=1.5), boot_pass, dir_pass)
    assert j2["verdict_label"] == "PASS_GA_ONLY"
    assert j2["matrix_decision"] == "TP_CAP_INFERIOR_CONFIRMED_LIMIT_TO_BTC_SHADOW_ONLY"

    # 3. (가) 미달 (p >= 0.05)
    j3 = judge_largecap_study(_mk_metrics(), boot_fail, dir_pass)
    assert j3["verdict_label"] == "REJECT_OR_HOLD"
    assert j3["matrix_decision"] == "REJECT_OR_HOLD_KEEP_CURRENT_203"

    # 4. 허용 팔에 A3_D, A2_D 미포함 확인
    assert "A3_D" not in ALLOWED_ARMS
    assert "A2_D" not in ALLOWED_ARMS
