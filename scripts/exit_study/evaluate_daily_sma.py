# -*- coding: utf-8 -*-
"""DAILY_SMA20 다중 코인 확장 및 3요소 인과 분해 오프라인 실험 통계 평가·판정 스크립트.

사전 등록 확정본(docs/DAILY_SMA20_EXPANSION_PREREG_20261208.md) 기준으로:
1. B1 사전 동결 로스터(`daily_sma_roster_freeze.json`) 적용:
   - 공식 판정 패널: `Panel G_strict` (결측 HOLD <= 10% 통과 Dev 18 / Hold-out 14)
   - 민감도 패널: `Panel G_all` (Dev 18 / Hold-out 21)
   - 보조 보고 1: `Panel M_exBTC` (미열람 대형 3종 — 방향 일치 여부만 보고, 통계 검정 제외)
   - 참고 보고 2: `KRW-BTC` (기열람 1종 — 교정 하네스 `eb59af3d` 기준 대조)
2. `Panel G_strict × MAIN 0.30% × L=30` 패널 시간블록 부트스트랩 (`B=2000`, `seed=20261209`,
   `L=14/60` 민감도) 및 Holm-Bonferroni (`m=3`: `A1_D`, `A3_D`, `A2_D` vs `B0_L_TP_FIRST`)
3. 공식 판정 게이트 (가) 개선 가치 · (나) 수익 후보 자격(`PERIOD_END` 제외 완료 왕복 >= 50,
   Full MAIN 최고 월 비중 < 80%, 누적 수익 <= 0이면 N/A) · 4분면 의사결정 매트릭스 산출.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Mapping, Sequence

import numpy as np
import pandas as pd

from scripts.exit_study.evaluate_results import (
    BOOTSTRAP_B,
    COSTS,
    INITIAL_CAPITAL,
    MAIN_BLOCK_DAYS,
    MAX_TOP_MONTH_CONCENTRATION_PCT,
    MDD_RATIO_LIMIT,
    MIN_HOLDOUT_ROUND_TRIPS,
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

DAILY_BOOTSTRAP_SEED: Final[int] = 20261209
DAILY_ARMS: Final[tuple[str, ...]] = (
    "B0_L_SL_FIRST",
    "B0_L_TP_FIRST",
    "A1_D",
    "A3_D",
    "A2_D",
)
ALTERNATIVE_ARMS: Final[tuple[str, ...]] = ("A1_D", "A3_D", "A2_D")
BASELINE_ARM: Final[str] = "B0_L_TP_FIRST"

SCRIPT_DIR: Final[Path] = Path(__file__).resolve().parent


def holm_bonferroni_general(
    p_by_arm: Mapping[str, float],
    alpha: float = 0.05,
) -> dict[str, dict[str, Any]]:
    """임의 개수의 대안(`m >= 1`) 단측 p값에 Holm-Bonferroni 스텝다운 보정을 적용한다.

    Args:
        p_by_arm: 팔별 원시 단측 p값 맵.
        alpha: 가족오류율 유의수준(기본 0.05).

    Returns:
        팔별 원시 p값, 순위, 임계값, 보정 p값(`p_holm`), 통과 여부(`passed`) 사전.
    """
    if not p_by_arm:
        raise ValueError("p_by_arm이 비어 있습니다.")
    ordered = sorted(p_by_arm.items(), key=lambda kv: kv[1])
    m = len(ordered)
    results: dict[str, dict[str, Any]] = {}
    prev_adj = 0.0
    prev_passed = True

    for rank_idx, (arm, raw_p) in enumerate(ordered):
        step_factor = m - rank_idx
        threshold = alpha / step_factor
        adj_p = min(1.0, max(prev_adj, raw_p * step_factor))
        passed = prev_passed and (raw_p < threshold)
        results[arm] = {
            "raw_p": float(raw_p),
            "rank": rank_idx + 1,
            "threshold": float(threshold),
            "p_holm": float(adj_p),
            "passed": bool(passed),
        }
        prev_adj = adj_p
        prev_passed = passed
    return results


def count_completed_round_trips(trades_df: pd.DataFrame) -> int:
    """`PERIOD_END` 강제청산을 제외한 완료 왕복 건수를 계산한다 (Minor 6)."""
    if trades_df.empty:
        return 0
    return int((trades_df["exitReason"] != "PERIOD_END").sum())


def resolve_top_month_conc(metrics: Mapping[str, Any]) -> float | None:
    """누적 수익이 양수일 때만 최고 1개월 기여 비중(%)을 반환하고, 아니면 None(`N/A`)을 반환한다."""
    if float(metrics.get("cum_return_pct", 0.0)) <= 0.0:
        return None
    val = metrics.get("top_month_conc_positive_pct")
    return None if val is None else float(val)


def evaluate_panel_subset(
    dev_eq_all: pd.DataFrame,
    ho_eq_all: pd.DataFrame,
    dev_tr_all: pd.DataFrame,
    ho_tr_all: pd.DataFrame,
    dev_sum_all: pd.DataFrame,
    ho_sum_all: pd.DataFrame,
    panel_code: str,
    dev_coins: Sequence[str],
    ho_coins: Sequence[str],
) -> dict[str, Any]:
    """지정 코인 로스터에 대해 DEV / HOLDOUT / FULL 포트폴리오 및 거래 지표를 계산한다."""
    dev_set = set(dev_coins)
    ho_set = set(ho_coins)
    out: dict[str, Any] = {}

    for cost in COSTS:
        out[cost] = {}
        for arm in DAILY_ARMS:
            d_eq = dev_eq_all[
                (dev_eq_all["panel"] == panel_code)
                & (dev_eq_all["cost"] == cost)
                & (dev_eq_all["arm"] == arm)
                & (dev_eq_all["coin"].isin(dev_set))
            ].copy()
            h_eq = ho_eq_all[
                (ho_eq_all["panel"] == panel_code)
                & (ho_eq_all["cost"] == cost)
                & (ho_eq_all["arm"] == arm)
                & (ho_eq_all["coin"].isin(ho_set))
            ].copy()

            d_tr = dev_tr_all[
                (dev_tr_all["panel"] == panel_code)
                & (dev_tr_all["cost"] == cost)
                & (dev_tr_all["arm"] == arm)
                & (dev_tr_all["coin"].isin(dev_set))
            ].copy()
            h_tr = ho_tr_all[
                (ho_tr_all["panel"] == panel_code)
                & (ho_tr_all["cost"] == cost)
                & (ho_tr_all["arm"] == arm)
                & (ho_tr_all["coin"].isin(ho_set))
            ].copy()
            f_tr = pd.concat([d_tr, h_tr], ignore_index=True)

            d_sum = dev_sum_all[
                (dev_sum_all["panel"] == panel_code)
                & (dev_sum_all["cost"] == cost)
                & (dev_sum_all["arm"] == arm)
                & (dev_sum_all["coin"].isin(dev_set))
            ].copy()
            h_sum = ho_sum_all[
                (ho_sum_all["panel"] == panel_code)
                & (ho_sum_all["cost"] == cost)
                & (ho_sum_all["arm"] == arm)
                & (ho_sum_all["coin"].isin(ho_set))
            ].copy()
            f_sum = pd.concat([d_sum, h_sum], ignore_index=True)

            d_dates, d_rets = build_portfolio_returns_from_equity(d_eq)
            h_dates, h_rets = build_portfolio_returns_from_equity(h_eq)
            f_dates = d_dates + h_dates
            f_rets = np.concatenate([d_rets, h_rets]) if (len(d_rets) or len(h_rets)) else np.array([], dtype=float)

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

            out[cost][arm] = {
                "DEV": {"portfolio": d_port, "trades": d_tstat},
                "HOLDOUT": {"portfolio": h_port, "trades": h_tstat},
                "FULL": {"portfolio": f_port, "trades": f_tstat},
            }
    return out


def compute_panel_bootstrap_suite(
    dev_eq_all: pd.DataFrame,
    ho_eq_all: pd.DataFrame,
    panel_code: str,
    dev_coins: Sequence[str],
    ho_coins: Sequence[str],
    seed: int = DAILY_BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """`A − B0_L_TP_FIRST` 패널 시간블록 부트스트랩(`L=30` 주 판정, `L=14/60` 민감도)을 실행한다."""
    dev_set = set(dev_coins)
    ho_set = set(ho_coins)
    results: dict[str, Any] = {}

    for cost in COSTS:
        results[cost] = {}
        base_d = compute_coin_daily_returns(
            dev_eq_all[
                (dev_eq_all["panel"] == panel_code)
                & (dev_eq_all["cost"] == cost)
                & (dev_eq_all["arm"] == BASELINE_ARM)
                & (dev_eq_all["coin"].isin(dev_set))
            ]
        )
        base_h = compute_coin_daily_returns(
            ho_eq_all[
                (ho_eq_all["panel"] == panel_code)
                & (ho_eq_all["cost"] == cost)
                & (ho_eq_all["arm"] == BASELINE_ARM)
                & (ho_eq_all["coin"].isin(ho_set))
            ]
        )
        base_full = pd.concat([base_d, base_h], ignore_index=True)

        for arm in ALTERNATIVE_ARMS:
            alt_d = compute_coin_daily_returns(
                dev_eq_all[
                    (dev_eq_all["panel"] == panel_code)
                    & (dev_eq_all["cost"] == cost)
                    & (dev_eq_all["arm"] == arm)
                    & (dev_eq_all["coin"].isin(dev_set))
                ]
            )
            alt_h = compute_coin_daily_returns(
                ho_eq_all[
                    (ho_eq_all["panel"] == panel_code)
                    & (ho_eq_all["cost"] == cost)
                    & (ho_eq_all["arm"] == arm)
                    & (ho_eq_all["coin"].isin(ho_set))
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

            arm_boot: dict[str, Any] = {}
            for block_days in (MAIN_BLOCK_DAYS, *SENS_BLOCK_DAYS):
                arm_boot[f"L{block_days}"] = panel_block_bootstrap(
                    diff_series=diff_series,
                    dates=dates,
                    block_days=block_days,
                    n_boot=BOOTSTRAP_B,
                    seed=seed,
                )
            results[cost][arm] = arm_boot
    return results


def judge_daily_expansion(
    strict_metrics: Mapping[str, Any],
    strict_bootstrap: Mapping[str, Any],
    m_exbtc_direction: Mapping[str, Any],
    btc_summary: Mapping[str, Any],
) -> dict[str, Any]:
    """사전 등록 §5 및 §5-1 의사결정 매트릭스에 따라 공식 판정을 수행한다."""
    raw_p = {
        arm: float(strict_bootstrap["MAIN"][arm][f"L{MAIN_BLOCK_DAYS}"]["p_one_sided"])
        for arm in ALTERNATIVE_ARMS
    }
    holm = holm_bonferroni_general(raw_p, alpha=0.05)

    base_full_mdd = abs(float(strict_metrics["MAIN"][BASELINE_ARM]["FULL"]["portfolio"]["portfolio_mdd_pct"]))
    base_ho_main = float(strict_metrics["MAIN"][BASELINE_ARM]["HOLDOUT"]["portfolio"]["cum_return_pct"])
    base_ho_stress = float(strict_metrics["STRESS"][BASELINE_ARM]["HOLDOUT"]["portfolio"]["cum_return_pct"])

    per_arm: dict[str, Any] = {}
    passed_both: list[tuple[str, float]] = []

    for arm in ALTERNATIVE_ARMS:
        boot_main = strict_bootstrap["MAIN"][arm][f"L{MAIN_BLOCK_DAYS}"]
        theta = float(boot_main["theta_pct_pt"])
        a_ho_main = float(strict_metrics["MAIN"][arm]["HOLDOUT"]["portfolio"]["cum_return_pct"])
        a_ho_stress = float(strict_metrics["STRESS"][arm]["HOLDOUT"]["portfolio"]["cum_return_pct"])
        a_full_mdd = abs(float(strict_metrics["MAIN"][arm]["FULL"]["portfolio"]["portfolio_mdd_pct"]))
        mdd_ratio = (a_full_mdd / base_full_mdd) if base_full_mdd > 1e-12 else 0.0

        gate_a1 = (theta > 0.0) and bool(holm[arm]["passed"])
        gate_a2 = (a_ho_main > base_ho_main) and (a_ho_stress > base_ho_stress)
        gate_a3 = mdd_ratio <= MDD_RATIO_LIMIT
        gate_a_pass = gate_a1 and gate_a2 and gate_a3

        dev_s_ret = float(strict_metrics["STRESS"][arm]["DEV"]["portfolio"]["cum_return_pct"])
        ho_s_ret = float(strict_metrics["STRESS"][arm]["HOLDOUT"]["portfolio"]["cum_return_pct"])
        dev_s_exp = float(strict_metrics["STRESS"][arm]["DEV"]["trades"]["expectancy_entry_pct"])
        ho_s_exp = float(strict_metrics["STRESS"][arm]["HOLDOUT"]["trades"]["expectancy_entry_pct"])
        ho_completed = int(strict_metrics["MAIN"][arm]["HOLDOUT"]["trades"]["completed_round_trips"])
        top_month = resolve_top_month_conc(strict_metrics["MAIN"][arm]["FULL"]["portfolio"])

        gate_b1 = (dev_s_ret > 0.0) and (ho_s_ret > 0.0) and (dev_s_exp > 0.0) and (ho_s_exp > 0.0)
        gate_b2 = ho_completed >= MIN_HOLDOUT_ROUND_TRIPS
        gate_b3 = (top_month is not None) and (top_month < MAX_TOP_MONTH_CONCENTRATION_PCT)
        gate_b_pass = gate_b1 and gate_b2 and gate_b3

        ho_stress_calmar = float(strict_metrics["STRESS"][arm]["HOLDOUT"]["portfolio"]["calmar"])

        if gate_a_pass and gate_b_pass:
            verdict = "PASS_CANDIDATE"
            passed_both.append((arm, ho_stress_calmar))
        elif gate_a_pass and not gate_b_pass:
            verdict = "PASS_A_ONLY_DEFENSIVE"
        else:
            verdict = "REJECT_OR_HOLD"

        per_arm[arm] = {
            "gate_a": {
                "delta_main_l30_pctp": theta,
                "holm": holm[arm],
                "a1_boot_pass": gate_a1,
                "ho_diff_main_pctp": round(a_ho_main - base_ho_main, 4),
                "ho_diff_stress_pctp": round(a_ho_stress - base_ho_stress, 4),
                "a2_holdout_pass": gate_a2,
                "mdd_ratio": round(mdd_ratio, 4),
                "a3_mdd_pass": gate_a3,
                "passed": gate_a_pass,
            },
            "gate_b": {
                "dev_stress_ret_pct": dev_s_ret,
                "ho_stress_ret_pct": ho_s_ret,
                "dev_stress_exp_pct": dev_s_exp,
                "ho_stress_exp_pct": ho_s_exp,
                "b1_stress_profit_pass": gate_b1,
                "ho_completed_round_trips": ho_completed,
                "b2_sample_pass": gate_b2,
                "top_month_conc_full_main_pct": top_month,
                "b3_conc_pass": gate_b3,
                "passed": gate_b_pass,
            },
            "holdout_stress_calmar": ho_stress_calmar,
            "verdict": verdict,
        }

    selected_arm = (
        max(passed_both, key=lambda kv: kv[1])[0] if passed_both else None
    )

    # §5-1 의사결정 매트릭스 매핑
    if selected_arm is not None:
        m_pos = int(m_exbtc_direction[selected_arm]["full_main_positive_count"])
        btc_improved = (
            float(btc_summary["MAIN"][selected_arm]["FULL"]["portfolio"]["cum_return_pct"])
            > float(btc_summary["MAIN"][BASELINE_ARM]["FULL"]["portfolio"]["cum_return_pct"])
        )
        if m_pos >= 2 and btc_improved:
            matrix_decision = "ADOPT_GENERALIZATION_CANDIDATE_OFFLINE"
        else:
            matrix_decision = "ALT_ONLY_CANDIDATE_DO_NOT_CHANGE_BTC_203"
    elif any(per_arm[a]["gate_a"]["passed"] for a in ALTERNATIVE_ARMS):
        matrix_decision = "DEFENSIVE_IMPROVEMENT_ONLY_HOLD_ALT_EXPANSION"
    else:
        matrix_decision = "REJECT_OR_HOLD_KEEP_CURRENT_203"

    return {
        "holm": holm,
        "per_arm": per_arm,
        "selected_candidate": selected_arm,
        "matrix_decision": matrix_decision,
    }


def compute_m_exbtc_direction(
    dev_sum: pd.DataFrame,
    ho_sum: pd.DataFrame,
    dev_eq: pd.DataFrame,
    ho_eq: pd.DataFrame,
    coins: Sequence[str],
) -> dict[str, Any]:
    """`Panel M_exBTC` (미열람 대형 3종)의 코인별 방향 일치(`A − B0_L_TP_FIRST > 0`)만 요약한다."""
    out: dict[str, Any] = {}
    for arm in ALTERNATIVE_ARMS:
        per_coin: dict[str, Any] = {}
        dev_pos = 0
        ho_pos = 0
        full_pos = 0
        for coin in coins:
            d_alt = float(
                dev_sum[(dev_sum["panel"] == "M") & (dev_sum["coin"] == coin) & (dev_sum["cost"] == "MAIN") & (dev_sum["arm"] == arm)]["totalReturnPct"].iloc[0]
            )
            d_base = float(
                dev_sum[(dev_sum["panel"] == "M") & (dev_sum["coin"] == coin) & (dev_sum["cost"] == "MAIN") & (dev_sum["arm"] == BASELINE_ARM)]["totalReturnPct"].iloc[0]
            )
            h_alt = float(
                ho_sum[(ho_sum["panel"] == "M") & (ho_sum["coin"] == coin) & (ho_sum["cost"] == "MAIN") & (ho_sum["arm"] == arm)]["totalReturnPct"].iloc[0]
            )
            h_base = float(
                ho_sum[(ho_sum["panel"] == "M") & (ho_sum["coin"] == coin) & (ho_sum["cost"] == "MAIN") & (ho_sum["arm"] == BASELINE_ARM)]["totalReturnPct"].iloc[0]
            )
            # Full 복리 연결 수익률
            f_alt = ((1.0 + d_alt / 100.0) * (1.0 + h_alt / 100.0) - 1.0) * 100.0
            f_base = ((1.0 + d_base / 100.0) * (1.0 + h_base / 100.0) - 1.0) * 100.0
            if d_alt > d_base:
                dev_pos += 1
            if h_alt > h_base:
                ho_pos += 1
            if f_alt > f_base:
                full_pos += 1
            per_coin[coin] = {
                "dev_alt_pct": round(d_alt, 2),
                "dev_base_pct": round(d_base, 2),
                "dev_diff_pctp": round(d_alt - d_base, 2),
                "ho_alt_pct": round(h_alt, 2),
                "ho_base_pct": round(h_base, 2),
                "ho_diff_pctp": round(h_alt - h_base, 2),
                "full_alt_pct": round(f_alt, 2),
                "full_base_pct": round(f_base, 2),
                "full_diff_pctp": round(f_alt - f_base, 2),
            }
        out[arm] = {
            "total_coins": len(coins),
            "dev_main_positive_count": dev_pos,
            "holdout_main_positive_count": ho_pos,
            "full_main_positive_count": full_pos,
            "per_coin": per_coin,
        }
    return out


def sha256_file(path: Path) -> str:
    """파일의 SHA-256 16진수 해시를 계산한다."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_evaluation(base_dir: Path = SCRIPT_DIR) -> dict[str, Any]:
    """DAILY_SMA20 확장 백테스트 산출물을 로드해 평가 JSON 및 체크섬을 생성한다."""
    frozen_path = base_dir / "frozen" / "daily_sma_roster_freeze.json"
    frozen = json.loads(frozen_path.read_text(encoding="utf-8"))

    cache_dir = base_dir / "cache"
    results_dir = base_dir / "results"

    dev_eq = pd.read_csv(cache_dir / "daily_dev_equity_daily.csv.gz", parse_dates=["date"])
    ho_eq = pd.read_csv(cache_dir / "daily_holdout_equity_daily.csv.gz", parse_dates=["date"])
    dev_tr = pd.read_csv(cache_dir / "daily_dev_trades.csv.gz")
    ho_tr = pd.read_csv(cache_dir / "daily_holdout_trades.csv.gz")
    dev_sum = pd.read_csv(results_dir / "daily_dev_summary.csv")
    ho_sum = pd.read_csv(results_dir / "daily_holdout_summary.csv")
    dev_meta = json.loads((results_dir / "daily_dev_run_meta.json").read_text(encoding="utf-8"))
    ho_meta = json.loads((results_dir / "daily_holdout_run_meta.json").read_text(encoding="utf-8"))

    g_strict = evaluate_panel_subset(
        dev_eq, ho_eq, dev_tr, ho_tr, dev_sum, ho_sum,
        "G", frozen["panel_g_dev_strict"], frozen["panel_g_holdout_strict"],
    )
    g_all = evaluate_panel_subset(
        dev_eq, ho_eq, dev_tr, ho_tr, dev_sum, ho_sum,
        "G", frozen["panel_g_dev_all"], frozen["panel_g_holdout_all"],
    )
    m_exbtc = evaluate_panel_subset(
        dev_eq, ho_eq, dev_tr, ho_tr, dev_sum, ho_sum,
        "M", frozen["panel_m_exbtc"], frozen["panel_m_exbtc"],
    )
    btc_ref = evaluate_panel_subset(
        dev_eq, ho_eq, dev_tr, ho_tr, dev_sum, ho_sum,
        "M", ["KRW-BTC"], ["KRW-BTC"],
    )

    g_strict_boot = compute_panel_bootstrap_suite(
        dev_eq, ho_eq, "G", frozen["panel_g_dev_strict"], frozen["panel_g_holdout_strict"],
        seed=DAILY_BOOTSTRAP_SEED,
    )
    g_all_boot = compute_panel_bootstrap_suite(
        dev_eq, ho_eq, "G", frozen["panel_g_dev_all"], frozen["panel_g_holdout_all"],
        seed=DAILY_BOOTSTRAP_SEED,
    )
    m_exbtc_dir = compute_m_exbtc_direction(
        dev_sum, ho_sum, dev_eq, ho_eq, frozen["panel_m_exbtc"],
    )
    verdict = judge_daily_expansion(g_strict, g_strict_boot, m_exbtc_dir, btc_ref)

    # 3요소 단계적 인과 분해 요약 (Panel G_strict, Panel M_exBTC, KRW-BTC)
    def _decompose(panel_dict: Mapping[str, Any]) -> dict[str, Any]:
        res_d: dict[str, Any] = {}
        for cost in COSTS:
            b0 = float(panel_dict[cost]["B0_L_TP_FIRST"]["FULL"]["portfolio"]["cum_return_pct"])
            a1 = float(panel_dict[cost]["A1_D"]["FULL"]["portfolio"]["cum_return_pct"])
            a3 = float(panel_dict[cost]["A3_D"]["FULL"]["portfolio"]["cum_return_pct"])
            a2 = float(panel_dict[cost]["A2_D"]["FULL"]["portfolio"]["cum_return_pct"])
            res_d[cost] = {
                "tp_cap_removal_a1_minus_b0_pctp": round(a1 - b0, 2),
                "sl_5pct_fixed_a3_minus_a1_pctp": round(a3 - a1, 2),
                "gate_removal_a2_minus_a3_pctp": round(a2 - a3, 2),
                "total_bundle_a2_minus_b0_pctp": round(a2 - b0, 2),
            }
        return res_d

    decomposition = _decompose(g_strict)
    decomposition_m_exbtc = _decompose(m_exbtc)
    decomposition_btc = _decompose(btc_ref)

    payload: dict[str, Any] = {
        "evaluated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prereg_doc": "docs/DAILY_SMA20_EXPANSION_PREREG_20261208.md",
        "bootstrap_seed": DAILY_BOOTSTRAP_SEED,
        "bootstrap_b": BOOTSTRAP_B,
        "dev_runner_sha": dev_meta.get("runner_git_sha") or dev_meta.get("gitSha"),
        "holdout_runner_sha": ho_meta.get("runner_git_sha") or ho_meta.get("gitSha"),
        "roster_counts": {
            "panel_g_dev_strict": len(frozen["panel_g_dev_strict"]),
            "panel_g_holdout_strict": len(frozen["panel_g_holdout_strict"]),
            "panel_g_dev_all": len(frozen["panel_g_dev_all"]),
            "panel_g_holdout_all": len(frozen["panel_g_holdout_all"]),
            "panel_m_exbtc": len(frozen["panel_m_exbtc"]),
        },
        "panel_g_strict": g_strict,
        "panel_g_all": g_all,
        "panel_m_exbtc": m_exbtc,
        "btc_ref": btc_ref,
        "bootstrap_g_strict": g_strict_boot,
        "bootstrap_g_all": g_all_boot,
        "m_exbtc_direction": m_exbtc_dir,
        "factor_decomposition_g_strict": decomposition,
        "factor_decomposition_m_exbtc": decomposition_m_exbtc,
        "factor_decomposition_btc": decomposition_btc,
        "official_verdict": verdict,
    }

    eval_out = results_dir / "daily_evaluation_summary.json"
    eval_out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 체크섬 기록 (results + cache 입력 4개)
    result_files = [
        results_dir / "daily_dev_run_meta.json",
        results_dir / "daily_dev_summary.csv",
        results_dir / "daily_holdout_run_meta.json",
        results_dir / "daily_holdout_summary.csv",
        eval_out,
    ]
    cache_files = [
        cache_dir / "daily_dev_equity_daily.csv.gz",
        cache_dir / "daily_dev_trades.csv.gz",
        cache_dir / "daily_holdout_equity_daily.csv.gz",
        cache_dir / "daily_holdout_trades.csv.gz",
    ]
    sha_lines = [f"{sha256_file(p)}  results/{p.name}" for p in result_files]
    sha_lines.extend(f"{sha256_file(p)}  cache/{p.name}" for p in cache_files)
    (results_dir / "SHA256SUMS_DAILY_EXPANSION.txt").write_text(
        "\n".join(sha_lines) + "\n", encoding="utf-8"
    )
    return payload


def main() -> None:
    payload = run_evaluation()
    v = payload["official_verdict"]
    print(f"selected_candidate={v['selected_candidate']} | matrix_decision={v['matrix_decision']}")
    for arm in ALTERNATIVE_ARMS:
        info = v["per_arm"][arm]
        print(
            f"  {arm}: verdict={info['verdict']} | delta={info['gate_a']['delta_main_l30_pctp']:+.2f}%p "
            f"| p_raw={info['gate_a']['holm']['raw_p']:.4f} | p_holm={info['gate_a']['holm']['p_holm']:.4f} "
            f"| mdd_ratio={info['gate_a']['mdd_ratio']:.3f} | ho_rt={info['gate_b']['ho_completed_round_trips']}"
        )


if __name__ == "__main__":
    main()
