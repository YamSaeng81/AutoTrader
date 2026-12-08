# -*- coding: utf-8 -*-
"""DAILY_SMA20 + A1_D 미관측 대형 유동성 코인 검증 통계 평가·판정 스크립트.

사전 등록 확정본(`docs/DAILY_SMA20_LARGECAP_PREREG_20261208.md`) 기준으로:
1. 허용 팔만 필터링: `B0_L_TP_FIRST` (공식 대조군), `A1_D` (유일 공식 대안, m=1),
   `B0_L_SL_FIRST` (민감도 보고 전용). `A3_D`·`A2_D`는 일절 열람·집계·보고하지 않는다.
2. `Panel L_unseen_full × MAIN 0.30% × L=30` 패널 시간블록 부트스트랩
   (`B=2000`, `seed=20261210`, `L=14/60` 민감도, Holm 미적용 `m=1`, 단측 `p < 0.05`).
3. 공식 판정 게이트:
   - (가) 개선 가치: ① `δ > 0` & `p < 0.05`, ② Hold-out `MAIN`·`STRESS` 모두 `> 0`,
     ③ Full `|MDD(A1_D)| <= |MDD(B0_L_TP_FIRST)| × 1.25`,
     ④ 종목별 Full `MAIN` 방향 일치 수 `>= ceil(0.6 × N)` (`0`은 미일치).
   - (나) 수익 후보 자격: ① Dev·Hold-out `STRESS` 순수익 > 0 & 거래당 기대값 > 0,
     ② Hold-out 완료 왕복 합계 `>= 30` AND 종목당 중앙값 `>= 2.0`,
     ③ Full `MAIN` 최고 1개월 기여 비중 `< 80%`.
4. 보조 보고: `Panel L_unseen_recent` (Hold-out 방향 일치율만 보고, 구제 금지).
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

import numpy as np
import pandas as pd

from scripts.exit_study.evaluate_daily_sma import (
    count_completed_round_trips,
    resolve_top_month_conc,
)
from scripts.exit_study.evaluate_results import (
    BOOTSTRAP_B,
    COSTS,
    INITIAL_CAPITAL,
    MAIN_BLOCK_DAYS,
    MAX_TOP_MONTH_CONCENTRATION_PCT,
    MDD_RATIO_LIMIT,
    SENS_BLOCK_DAYS,
    build_equal_weight_daily_returns,
    build_portfolio_returns_from_equity,
    compute_chained_coin_mdds,
    compute_coin_daily_returns,
    compute_coin_mdds,
    compute_portfolio_metrics_from_returns,
    panel_block_bootstrap,
    summarize_trades,
)

LARGECAP_BOOTSTRAP_SEED: Final[int] = 20261210
ALLOWED_ARMS: Final[tuple[str, ...]] = ("B0_L_SL_FIRST", "B0_L_TP_FIRST", "A1_D")
BASELINE_ARM: Final[str] = "B0_L_TP_FIRST"
SENSITIVITY_BASE_ARM: Final[str] = "B0_L_SL_FIRST"
ALTERNATIVE_ARM: Final[str] = "A1_D"

MIN_HO_ROUND_TRIPS_TOTAL: Final[int] = 30
MIN_HO_ROUND_TRIPS_MEDIAN: Final[float] = 2.0
DIRECTION_AGREEMENT_RATIO: Final[float] = 0.60
ALPHA_ONE_SIDED: Final[float] = 0.05

SCRIPT_DIR: Final[Path] = Path(__file__).resolve().parent


def compute_coin_chained_cum_returns(
    dev_eq: pd.DataFrame,
    ho_eq: pd.DataFrame,
    coins: Sequence[str],
) -> dict[str, float]:
    """각 코인의 Dev + Hold-out 구간별 초기자본 리셋 후 복리 연결 누적 수익률(%)을 계산한다."""
    out: dict[str, float] = {}
    for coin in coins:
        d_sub = dev_eq[dev_eq["coin"] == coin].sort_values("date")
        h_sub = ho_eq[ho_eq["coin"] == coin].sort_values("date")
        d_mult = (
            float(d_sub["equity"].iloc[-1]) / INITIAL_CAPITAL
            if not d_sub.empty
            else 1.0
        )
        h_mult = (
            float(h_sub["equity"].iloc[-1]) / INITIAL_CAPITAL
            if not h_sub.empty
            else 1.0
        )
        out[coin] = (d_mult * h_mult - 1.0) * 100.0
    return out


def evaluate_direction_agreement(
    alt_returns_by_coin: Mapping[str, float],
    base_returns_by_coin: Mapping[str, float],
    coins: Sequence[str],
    min_ratio: float = DIRECTION_AGREEMENT_RATIO,
) -> dict[str, Any]:
    """종목별 방향 일치율(`alt - base > 0`, `0`은 미일치)과 `ceil(min_ratio * N)` 통과 여부를 계산한다."""
    n = len(coins)
    required = math.ceil(min_ratio * n) if n > 0 else 0
    per_coin: list[dict[str, Any]] = []
    positive_count = 0
    for coin in coins:
        alt_r = float(alt_returns_by_coin.get(coin, 0.0))
        base_r = float(base_returns_by_coin.get(coin, 0.0))
        diff = alt_r - base_r
        # Minor 5: 차이가 정확히 0이면 미일치
        improved = diff > 0.0
        if improved:
            positive_count += 1
        per_coin.append(
            {
                "coin": coin,
                "base_cum_return_pct": round(base_r, 4),
                "alt_cum_return_pct": round(alt_r, 4),
                "diff_pct_pt": round(diff, 4),
                "improved": improved,
            }
        )
    return {
        "n_coins": n,
        "positive_count": positive_count,
        "required_count": required,
        "agreement_rate": round(positive_count / n, 6) if n > 0 else 0.0,
        "passed": (n > 0 and positive_count >= required),
        "per_coin": per_coin,
    }


def compute_per_coin_completed_round_trips(
    trades_df: pd.DataFrame,
    coins: Sequence[str],
) -> dict[str, int]:
    """종목별 `PERIOD_END` 제외 완료 왕복 건수를 계산한다."""
    counts: dict[str, int] = {coin: 0 for coin in coins}
    if trades_df.empty:
        return counts
    completed = trades_df[trades_df["exitReason"] != "PERIOD_END"]
    for coin, cnt in completed.groupby("coin").size().items():
        if str(coin) in counts:
            counts[str(coin)] = int(cnt)
    return counts


def evaluate_panel_full(
    dev_eq_all: pd.DataFrame,
    ho_eq_all: pd.DataFrame,
    dev_tr_all: pd.DataFrame,
    ho_tr_all: pd.DataFrame,
    dev_sum_all: pd.DataFrame,
    ho_sum_all: pd.DataFrame,
    coins: Sequence[str],
) -> dict[str, Any]:
    """`Panel L_unseen_full` (실행기 패널 `G`)의 허용 3팔 성과와 종목별 통계를 집계한다."""
    coin_set = set(coins)
    out: dict[str, Any] = {}
    for cost in COSTS:
        out[cost] = {}
        for arm in ALLOWED_ARMS:
            d_eq = dev_eq_all[
                (dev_eq_all["panel"] == "G")
                & (dev_eq_all["cost"] == cost)
                & (dev_eq_all["arm"] == arm)
                & (dev_eq_all["coin"].isin(coin_set))
            ]
            h_eq = ho_eq_all[
                (ho_eq_all["panel"] == "G")
                & (ho_eq_all["cost"] == cost)
                & (ho_eq_all["arm"] == arm)
                & (ho_eq_all["coin"].isin(coin_set))
            ]
            d_tr = dev_tr_all[
                (dev_tr_all["panel"] == "G")
                & (dev_tr_all["cost"] == cost)
                & (dev_tr_all["arm"] == arm)
                & (dev_tr_all["coin"].isin(coin_set))
            ]
            h_tr = ho_tr_all[
                (ho_tr_all["panel"] == "G")
                & (ho_tr_all["cost"] == cost)
                & (ho_tr_all["arm"] == arm)
                & (ho_tr_all["coin"].isin(coin_set))
            ]
            d_sum = dev_sum_all[
                (dev_sum_all["panel"] == "G")
                & (dev_sum_all["cost"] == cost)
                & (dev_sum_all["arm"] == arm)
                & (dev_sum_all["coin"].isin(coin_set))
            ]
            h_sum = ho_sum_all[
                (ho_sum_all["panel"] == "G")
                & (ho_sum_all["cost"] == cost)
                & (ho_sum_all["arm"] == arm)
                & (ho_sum_all["coin"].isin(coin_set))
            ]
            f_tr = pd.concat([d_tr, h_tr], ignore_index=True)
            f_sum = pd.concat([d_sum, h_sum], ignore_index=True)

            d_dates, d_rets = build_portfolio_returns_from_equity(d_eq)
            h_dates, h_rets = build_portfolio_returns_from_equity(h_eq)
            f_dates = list(d_dates) + list(h_dates)
            f_rets = np.concatenate([d_rets, h_rets])

            d_mdds = list(compute_coin_mdds(d_eq).values())
            h_mdds = list(compute_coin_mdds(h_eq).values())
            f_mdds = list(compute_chained_coin_mdds(d_eq, h_eq).values())

            d_port = compute_portfolio_metrics_from_returns(d_dates, d_rets, d_mdds)
            h_port = compute_portfolio_metrics_from_returns(h_dates, h_rets, h_mdds)
            f_port = compute_portfolio_metrics_from_returns(f_dates, f_rets, f_mdds)

            d_tstat = summarize_trades(d_tr, d_sum)
            h_tstat = summarize_trades(h_tr, h_sum)
            f_tstat = summarize_trades(f_tr, f_sum)
            d_tstat["completed_round_trips"] = count_completed_round_trips(d_tr)
            h_tstat["completed_round_trips"] = count_completed_round_trips(h_tr)
            f_tstat["completed_round_trips"] = count_completed_round_trips(f_tr)

            ho_per_coin_rt = compute_per_coin_completed_round_trips(h_tr, coins)
            h_tstat["completed_round_trips_by_coin"] = ho_per_coin_rt
            h_tstat["completed_round_trips_median"] = (
                float(np.median(list(ho_per_coin_rt.values()))) if coins else 0.0
            )

            full_coin_rets = compute_coin_chained_cum_returns(d_eq, h_eq, coins)

            out[cost][arm] = {
                "DEV": {"portfolio": d_port, "trades": d_tstat},
                "HOLDOUT": {"portfolio": h_port, "trades": h_tstat},
                "FULL": {
                    "portfolio": f_port,
                    "trades": f_tstat,
                    "coin_cum_return_pct": {
                        k: round(v, 4) for k, v in full_coin_rets.items()
                    },
                },
            }
    return out


def compute_bootstrap_single_alt(
    dev_eq_all: pd.DataFrame,
    ho_eq_all: pd.DataFrame,
    coins: Sequence[str],
    seed: int = LARGECAP_BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """`A1_D − B0_L_TP_FIRST` 단일 대안(`m=1`) 패널 시간블록 부트스트랩을 실행한다."""
    coin_set = set(coins)
    results: dict[str, Any] = {}
    for cost in COSTS:
        base_d = compute_coin_daily_returns(
            dev_eq_all[
                (dev_eq_all["panel"] == "G")
                & (dev_eq_all["cost"] == cost)
                & (dev_eq_all["arm"] == BASELINE_ARM)
                & (dev_eq_all["coin"].isin(coin_set))
            ]
        )
        base_h = compute_coin_daily_returns(
            ho_eq_all[
                (ho_eq_all["panel"] == "G")
                & (ho_eq_all["cost"] == cost)
                & (ho_eq_all["arm"] == BASELINE_ARM)
                & (ho_eq_all["coin"].isin(coin_set))
            ]
        )
        base_full = pd.concat([base_d, base_h], ignore_index=True)

        alt_d = compute_coin_daily_returns(
            dev_eq_all[
                (dev_eq_all["panel"] == "G")
                & (dev_eq_all["cost"] == cost)
                & (dev_eq_all["arm"] == ALTERNATIVE_ARM)
                & (dev_eq_all["coin"].isin(coin_set))
            ]
        )
        alt_h = compute_coin_daily_returns(
            ho_eq_all[
                (ho_eq_all["panel"] == "G")
                & (ho_eq_all["cost"] == cost)
                & (ho_eq_all["arm"] == ALTERNATIVE_ARM)
                & (ho_eq_all["coin"].isin(coin_set))
            ]
        )
        alt_full = pd.concat([alt_d, alt_h], ignore_index=True)

        merged = pd.merge(
            alt_full[["coin", "date", "dret_simple"]],
            base_full[["coin", "date", "dret_simple"]],
            on=["coin", "date"],
            suffixes=("_alt", "_base"),
        )
        merged["diff_pct"] = (merged["dret_simple_alt"] - merged["dret_simple_base"]) * 100.0
        dates, diff_series = build_equal_weight_daily_returns(merged, ret_col="diff_pct")

        cost_res: dict[str, Any] = {}
        for block_days in (MAIN_BLOCK_DAYS, *SENS_BLOCK_DAYS):
            cost_res[f"L{block_days}"] = panel_block_bootstrap(
                diff_series=diff_series,
                dates=dates,
                block_days=block_days,
                n_boot=BOOTSTRAP_B,
                seed=seed,
            )
        results[cost] = cost_res
    return results


def evaluate_recent_holdout_only(
    ho_eq_all: pd.DataFrame,
    recent_coins: Sequence[str],
) -> dict[str, Any]:
    """`Panel L_unseen_recent` (실행기 패널 `M`, Hold-out 전용)의 방향 일치율만 보조 보고한다."""
    if not recent_coins:
        return {"n_coins": 0, "MAIN": None, "STRESS": None}
    coin_set = set(recent_coins)
    out: dict[str, Any] = {"n_coins": len(recent_coins)}
    for cost in COSTS:
        base_rets: dict[str, float] = {}
        alt_rets: dict[str, float] = {}
        for coin in recent_coins:
            b_sub = ho_eq_all[
                (ho_eq_all["panel"] == "M")
                & (ho_eq_all["cost"] == cost)
                & (ho_eq_all["arm"] == BASELINE_ARM)
                & (ho_eq_all["coin"] == coin)
            ].sort_values("date")
            a_sub = ho_eq_all[
                (ho_eq_all["panel"] == "M")
                & (ho_eq_all["cost"] == cost)
                & (ho_eq_all["arm"] == ALTERNATIVE_ARM)
                & (ho_eq_all["coin"] == coin)
            ].sort_values("date")
            base_rets[coin] = (
                (float(b_sub["equity"].iloc[-1]) / INITIAL_CAPITAL - 1.0) * 100.0
                if not b_sub.empty
                else 0.0
            )
            alt_rets[coin] = (
                (float(a_sub["equity"].iloc[-1]) / INITIAL_CAPITAL - 1.0) * 100.0
                if not a_sub.empty
                else 0.0
            )
        out[cost] = evaluate_direction_agreement(alt_rets, base_rets, recent_coins)
    return out


def judge_largecap_study(
    full_metrics: Mapping[str, Any],
    bootstrap_res: Mapping[str, Any],
    direction_main: Mapping[str, Any],
) -> dict[str, Any]:
    """사전 등록 §5 공식 판정 게이트 (가)+(나) 및 의사결정 매트릭스를 산출한다."""
    boot_main_l30 = bootstrap_res["MAIN"][f"L{MAIN_BLOCK_DAYS}"]
    theta = float(boot_main_l30["theta_pct_pt"])
    p_one_sided = float(boot_main_l30["p_one_sided"])

    base_main = full_metrics["MAIN"][BASELINE_ARM]
    alt_main = full_metrics["MAIN"][ALTERNATIVE_ARM]
    base_stress = full_metrics["STRESS"][BASELINE_ARM]
    alt_stress = full_metrics["STRESS"][ALTERNATIVE_ARM]

    # (가) 개선 가치 4조건
    ga_1_boot = (theta > 0.0) and (p_one_sided < ALPHA_ONE_SIDED)
    ho_diff_main = float(alt_main["HOLDOUT"]["portfolio"]["cum_return_pct"]) - float(
        base_main["HOLDOUT"]["portfolio"]["cum_return_pct"]
    )
    ho_diff_stress = float(alt_stress["HOLDOUT"]["portfolio"]["cum_return_pct"]) - float(
        base_stress["HOLDOUT"]["portfolio"]["cum_return_pct"]
    )
    ga_2_holdout = (ho_diff_main > 0.0) and (ho_diff_stress > 0.0)

    base_mdd = abs(float(base_main["FULL"]["portfolio"]["portfolio_mdd_pct"]))
    alt_mdd = abs(float(alt_main["FULL"]["portfolio"]["portfolio_mdd_pct"]))
    mdd_ratio = (alt_mdd / base_mdd) if base_mdd > 0.0 else float("inf")
    ga_3_mdd = mdd_ratio <= MDD_RATIO_LIMIT
    ga_4_dir = bool(direction_main["passed"])

    pass_ga = ga_1_boot and ga_2_holdout and ga_3_mdd and ga_4_dir

    # (나) 수익 후보 자격 3조건
    dev_stress_ret = float(alt_stress["DEV"]["portfolio"]["cum_return_pct"])
    ho_stress_ret = float(alt_stress["HOLDOUT"]["portfolio"]["cum_return_pct"])
    dev_stress_exp = float(alt_stress["DEV"]["trades"]["expectancy_entry_pct"])
    ho_stress_exp = float(alt_stress["HOLDOUT"]["trades"]["expectancy_entry_pct"])
    na_1_stress = (
        (dev_stress_ret > 0.0)
        and (ho_stress_ret > 0.0)
        and (dev_stress_exp > 0.0)
        and (ho_stress_exp > 0.0)
    )

    ho_rt_total = int(alt_main["HOLDOUT"]["trades"]["completed_round_trips"])
    ho_rt_median = float(alt_main["HOLDOUT"]["trades"]["completed_round_trips_median"])
    na_2_sample = (ho_rt_total >= MIN_HO_ROUND_TRIPS_TOTAL) and (
        ho_rt_median >= MIN_HO_ROUND_TRIPS_MEDIAN
    )

    top_month_conc = resolve_top_month_conc(alt_main["FULL"]["portfolio"])
    na_3_conc = (top_month_conc is not None) and (
        top_month_conc < MAX_TOP_MONTH_CONCENTRATION_PCT
    )
    pass_na = na_1_stress and na_2_sample and na_3_conc

    if pass_ga and pass_na:
        decision = "ADOPT_LARGECAP_TP_REMOVAL_CANDIDATE_FOR_PAPER"
        verdict_label = "PASS_GA_AND_NA"
    elif pass_ga and not pass_na:
        decision = "TP_CAP_INFERIOR_CONFIRMED_LIMIT_TO_BTC_SHADOW_ONLY"
        verdict_label = "PASS_GA_ONLY"
    else:
        decision = "REJECT_OR_HOLD_KEEP_CURRENT_203"
        verdict_label = "REJECT_OR_HOLD"

    return {
        "verdict_label": verdict_label,
        "matrix_decision": decision,
        "pass_ga": pass_ga,
        "pass_na": pass_na,
        "ga_checks": {
            "ga_1_bootstrap_l30_main": {
                "passed": ga_1_boot,
                "theta_pct_pt": round(theta, 4),
                "p_one_sided": round(p_one_sided, 6),
                "alpha": ALPHA_ONE_SIDED,
            },
            "ga_2_holdout_point_estimate": {
                "passed": ga_2_holdout,
                "ho_diff_main_pct_pt": round(ho_diff_main, 4),
                "ho_diff_stress_pct_pt": round(ho_diff_stress, 4),
            },
            "ga_3_mdd_ratio": {
                "passed": ga_3_mdd,
                "base_mdd_pct": round(-base_mdd, 4),
                "alt_mdd_pct": round(-alt_mdd, 4),
                "ratio": round(mdd_ratio, 4),
                "limit": MDD_RATIO_LIMIT,
            },
            "ga_4_direction_agreement": {
                "passed": ga_4_dir,
                "positive_count": direction_main["positive_count"],
                "required_count": direction_main["required_count"],
                "n_coins": direction_main["n_coins"],
            },
        },
        "na_checks": {
            "na_1_stress_positive": {
                "passed": na_1_stress,
                "dev_stress_cum_return_pct": round(dev_stress_ret, 4),
                "ho_stress_cum_return_pct": round(ho_stress_ret, 4),
                "dev_stress_expectancy_pct": round(dev_stress_exp, 4),
                "ho_stress_expectancy_pct": round(ho_stress_exp, 4),
            },
            "na_2_holdout_sample_size": {
                "passed": na_2_sample,
                "ho_completed_round_trips_total": ho_rt_total,
                "ho_completed_round_trips_median": round(ho_rt_median, 2),
                "min_total": MIN_HO_ROUND_TRIPS_TOTAL,
                "min_median": MIN_HO_ROUND_TRIPS_MEDIAN,
            },
            "na_3_top_month_concentration": {
                "passed": na_3_conc,
                "top_month_conc_pct": (
                    None if top_month_conc is None else round(top_month_conc, 4)
                ),
                "limit_pct": MAX_TOP_MONTH_CONCENTRATION_PCT,
            },
        },
    }


def run_evaluation(
    out_dir: Path,
    roster_path: Path,
    result_json_path: Path,
) -> dict[str, Any]:
    """`out_largecap/` CSV를 로드해 허용 3팔만 평가하고 JSON을 저장한다."""
    roster = json.loads(roster_path.read_text(encoding="utf-8"))
    full_coins: list[str] = list(roster["panel_l_unseen_full"])
    recent_coins: list[str] = list(roster["panel_l_unseen_recent"])

    # B2②: 로드 직후 ALLOWED_ARMS만 필터링하여 A3_D/A2_D를 완전히 배제
    def _load_filtered(rel_path: str) -> pd.DataFrame:
        df = pd.read_csv(out_dir / rel_path)
        return df[df["arm"].isin(ALLOWED_ARMS)].copy()

    dev_eq = _load_filtered("cache/daily_dev_equity_daily.csv.gz")
    ho_eq = _load_filtered("cache/daily_holdout_equity_daily.csv.gz")
    dev_tr = _load_filtered("cache/daily_dev_trades.csv.gz")
    ho_tr = _load_filtered("cache/daily_holdout_trades.csv.gz")
    dev_sum = _load_filtered("results/daily_dev_summary.csv")
    ho_sum = _load_filtered("results/daily_holdout_summary.csv")

    dev_meta = json.loads((out_dir / "results/daily_dev_run_meta.json").read_text(encoding="utf-8"))
    ho_meta = json.loads((out_dir / "results/daily_holdout_run_meta.json").read_text(encoding="utf-8"))

    full_metrics = evaluate_panel_full(
        dev_eq, ho_eq, dev_tr, ho_tr, dev_sum, ho_sum, full_coins
    )
    bootstrap_res = compute_bootstrap_single_alt(
        dev_eq, ho_eq, full_coins, seed=LARGECAP_BOOTSTRAP_SEED
    )

    direction_main = evaluate_direction_agreement(
        full_metrics["MAIN"][ALTERNATIVE_ARM]["FULL"]["coin_cum_return_pct"],
        full_metrics["MAIN"][BASELINE_ARM]["FULL"]["coin_cum_return_pct"],
        full_coins,
    )
    direction_stress = evaluate_direction_agreement(
        full_metrics["STRESS"][ALTERNATIVE_ARM]["FULL"]["coin_cum_return_pct"],
        full_metrics["STRESS"][BASELINE_ARM]["FULL"]["coin_cum_return_pct"],
        full_coins,
    )
    recent_holdout = evaluate_recent_holdout_only(ho_eq, recent_coins)
    judgment = judge_largecap_study(full_metrics, bootstrap_res, direction_main)

    payload: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prereg_doc": "docs/DAILY_SMA20_LARGECAP_PREREG_20261208.md",
        "runner_git_sha": {
            "dev": dev_meta.get("runner_git_sha"),
            "holdout": ho_meta.get("runner_git_sha"),
        },
        "bootstrap_seed": LARGECAP_BOOTSTRAP_SEED,
        "allowed_arms": list(ALLOWED_ARMS),
        "excluded_arms_not_analyzed": ["A3_D", "A2_D"],
        "panel_l_unseen_full": full_coins,
        "panel_l_unseen_recent": recent_coins,
        "judgment": judgment,
        "direction_agreement_full": {
            "MAIN": direction_main,
            "STRESS": direction_stress,
        },
        "bootstrap_a1_vs_b0_tp_first": bootstrap_res,
        "panel_l_unseen_full_metrics": full_metrics,
        "panel_l_unseen_recent_holdout_only": recent_holdout,
    }
    result_json_path.parent.mkdir(parents=True, exist_ok=True)
    result_json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def main() -> None:
    """CLI 진입점."""
    out_dir = SCRIPT_DIR / "out_largecap"
    roster_path = SCRIPT_DIR / "frozen" / "largecap_roster_freeze.json"
    result_path = out_dir / "largecap_evaluation.json"
    res = run_evaluation(out_dir, roster_path, result_path)
    j = res["judgment"]
    print(
        f"[EVAL] verdict={j['verdict_label']} | decision={j['matrix_decision']} | "
        f"pass_ga={j['pass_ga']} | pass_na={j['pass_na']}"
    )


if __name__ == "__main__":
    main()
