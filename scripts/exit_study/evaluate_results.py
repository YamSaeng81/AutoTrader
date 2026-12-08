# -*- coding: utf-8 -*-
"""청산 구조 비교 오프라인 실험 통계 평가 및 판정 스크립트.

사전 등록 문서(docs/EXIT_EXPERIMENT_PREREG_20261208.md §5) 기준으로:
1. Dev / Hold-out / Full 구간의 동일 비중 포트폴리오 일별 자산곡선과 성과 지표 산출
2. 거래 단위 지표, 청산 사유 비중, ambiguous 건수, SignalExitGate 차단 건수 집계
3. 참고 기준선(현금 0%, KRW-BTC B&H, Panel G 동일비중 B&H) 산출
4. 전체 기간(Dev+Hold-out) 패널 시간블록 부트스트랩(L=30 주 판정, L=14/60 민감도, B=2000, seed=20261208)
   및 Holm-Bonferroni 단측 p-value 보정
5. 공식 판정 게이트 (가) 개선 가치 · (나) 수익 후보 자격 · Calmar 타이브레이커 판정

실행 예:
    python scripts/exit_study/evaluate_results.py
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Final, Mapping, Optional, Sequence

import numpy as np
import pandas as pd

from scripts.exit_study.collect_candles import (
    DEV_END_UTC,
    DEV_START_UTC,
    HOLDOUT_END_UTC,
    HOLDOUT_START_UTC,
    read_market_cache,
)

# ── 사전 등록 고정 상수 (docs/EXIT_EXPERIMENT_PREREG_20261208.md §5) ──────────

INITIAL_CAPITAL: Final[float] = 10_000_000.0
TRADING_DAYS_PER_YEAR: Final[float] = 365.0
SQRT_YEAR: Final[float] = math.sqrt(TRADING_DAYS_PER_YEAR)

MAIN_BLOCK_DAYS: Final[int] = 30
SENS_BLOCK_DAYS: Final[tuple[int, ...]] = (14, 60)
BOOTSTRAP_B: Final[int] = 2000
BOOTSTRAP_SEED: Final[int] = 20261208

MDD_RATIO_LIMIT: Final[float] = 1.25
MIN_HOLDOUT_ROUND_TRIPS: Final[int] = 50
MAX_TOP_MONTH_CONCENTRATION_PCT: Final[float] = 80.0

TRACK_A_ARMS: Final[tuple[str, ...]] = ("B0_SL_FIRST", "B0_TP_FIRST", "A1", "A2")
TRACK_B_ARMS: Final[tuple[str, ...]] = ("B0_L_SL_FIRST", "B0_L_TP_FIRST", "A1_L")
COSTS: Final[tuple[str, ...]] = ("MAIN", "STRESS")
EXIT_REASONS: Final[tuple[str, ...]] = (
    "SL",
    "TP",
    "TIME_STOP",
    "TRAILING",
    "STRATEGY_SELL",
    "PERIOD_END",
)

SCRIPT_DIR: Final[Path] = Path(__file__).resolve().parent


def compute_portfolio_metrics_from_returns(
    dates: Sequence[pd.Timestamp],
    daily_returns: np.ndarray,
    coin_mdd_pcts: Sequence[float] = (),
) -> dict[str, Any]:
    """일별 단순수익률 시계열로부터 포트폴리오 단위 성과 지표를 계산한다.

    Args:
        dates: 각 수익률에 대응하는 UTC 날짜 시퀀스(길이 N, 시간 오름차순).
        daily_returns: 일별 단순수익률(비율 단위, 예: 0.01 = +1%) 배열(길이 N).
        coin_mdd_pcts: 코인별 개별 MDD(%) 목록(보조 표기용).

    Returns:
        누적수익률, CAGR, MDD, Calmar, Sharpe, Sortino, 월별 분포 및 최고 월 기여 비중 사전.
    """
    n_days = len(daily_returns)
    if n_days == 0:
        return {
            "days": 0,
            "cum_return_pct": 0.0,
            "cagr_pct": 0.0,
            "portfolio_mdd_pct": 0.0,
            "avg_coin_mdd_pct": 0.0,
            "calmar": 0.0,
            "sharpe_daily": 0.0,
            "sortino_daily": 0.0,
            "monthly_count": 0,
            "monthly_positive_count": 0,
            "monthly_best_pct": 0.0,
            "monthly_worst_pct": 0.0,
            "monthly_median_pct": 0.0,
            "top_month_conc_positive_pct": 0.0,
            "top_month_conc_net_pct": None,
        }

    wealth = np.empty(n_days + 1, dtype=float)
    wealth[0] = 1.0
    for i, r in enumerate(daily_returns):
        wealth[i + 1] = wealth[i] * (1.0 + float(r))

    final_wealth = float(wealth[-1])
    cum_return_pct = (final_wealth - 1.0) * 100.0

    if final_wealth <= 0.0:
        cagr_pct = -100.0
    elif n_days < 1:
        cagr_pct = cum_return_pct
    else:
        years = n_days / TRADING_DAYS_PER_YEAR
        cagr_pct = ((final_wealth ** (1.0 / years)) - 1.0) * 100.0

    peaks = np.maximum.accumulate(wealth)
    drawdowns = np.where(peaks > 0.0, (wealth - peaks) / peaks * 100.0, 0.0)
    portfolio_mdd_pct = float(np.min(drawdowns))
    avg_coin_mdd_pct = float(np.mean(coin_mdd_pcts)) if len(coin_mdd_pcts) > 0 else 0.0

    calmar = (
        cagr_pct / abs(portfolio_mdd_pct)
        if abs(portfolio_mdd_pct) > 1e-12
        else 0.0
    )

    if n_days >= 2:
        mean_r = float(np.mean(daily_returns))
        std_r = float(np.std(daily_returns, ddof=1))
        sharpe_daily = (mean_r / std_r) * SQRT_YEAR if std_r > 1e-12 else 0.0
        downside = np.where(daily_returns < 0.0, daily_returns, 0.0)
        downside_dev = float(np.sqrt(np.mean(downside * downside)))
        sortino_daily = (mean_r / downside_dev) * SQRT_YEAR if downside_dev > 1e-12 else 0.0
    else:
        sharpe_daily = 0.0
        sortino_daily = 0.0

    # UTC 월별 복리 수익률(%) 및 절대 자산 증분 계산
    df_daily = pd.DataFrame(
        {
            "date": pd.to_datetime(list(dates)),
            "ret": daily_returns,
            "w_prev": wealth[:-1],
            "w_curr": wealth[1:],
        }
    )
    df_daily["month"] = df_daily["date"].dt.strftime("%Y-%m")
    df_daily["delta_w"] = df_daily["w_curr"] - df_daily["w_prev"]

    monthly_grp = df_daily.groupby("month", sort=True)
    monthly_rets_pct = monthly_grp["ret"].apply(lambda s: (float(np.prod(1.0 + s.to_numpy())) - 1.0) * 100.0)
    monthly_deltas = monthly_grp["delta_w"].sum()

    positive_delta_sum = float(monthly_deltas[monthly_deltas > 0.0].sum())
    max_delta = float(monthly_deltas.max()) if not monthly_deltas.empty else 0.0
    if positive_delta_sum > 1e-12 and max_delta > 0.0:
        top_month_conc_positive_pct = (max_delta / positive_delta_sum) * 100.0
    else:
        top_month_conc_positive_pct = 0.0

    net_gain = final_wealth - 1.0
    if net_gain > 1e-12 and max_delta > 0.0:
        top_month_conc_net_pct: Optional[float] = (max_delta / net_gain) * 100.0
    else:
        top_month_conc_net_pct = None

    return {
        "days": n_days,
        "cum_return_pct": cum_return_pct,
        "cagr_pct": cagr_pct,
        "portfolio_mdd_pct": portfolio_mdd_pct,
        "avg_coin_mdd_pct": avg_coin_mdd_pct,
        "calmar": calmar,
        "sharpe_daily": sharpe_daily,
        "sortino_daily": sortino_daily,
        "monthly_count": int(len(monthly_rets_pct)),
        "monthly_positive_count": int((monthly_rets_pct > 0.0).sum()),
        "monthly_best_pct": float(monthly_rets_pct.max()) if not monthly_rets_pct.empty else 0.0,
        "monthly_worst_pct": float(monthly_rets_pct.min()) if not monthly_rets_pct.empty else 0.0,
        "monthly_median_pct": float(monthly_rets_pct.median()) if not monthly_rets_pct.empty else 0.0,
        "top_month_conc_positive_pct": top_month_conc_positive_pct,
        "top_month_conc_net_pct": top_month_conc_net_pct,
    }


def compute_coin_daily_returns(
    equity_df: pd.DataFrame,
    initial_capital: float = INITIAL_CAPITAL,
) -> pd.DataFrame:
    """일별 평가자산 DataFrame에 전일 대비 일별 단순수익률(`dret_simple`)과 초기자본 대비 차분(`dret_init`)을 추가한다.

    각 `(phase, panel, coin, arm, cost)` 그룹별로 날짜 오름차순 정렬 후 첫날은
    `initial_capital` 대비 변화율을 계산하여 구간 전환 시 가짜 점프를 방지한다.
    """
    if equity_df.empty:
        out = equity_df.copy()
        out["dret_simple"] = np.nan
        out["dret_init"] = np.nan
        return out

    df = equity_df.sort_values(["phase", "panel", "coin", "arm", "cost", "date"]).copy()
    grp_keys = ["phase", "panel", "coin", "arm", "cost"]
    prev_eq = df.groupby(grp_keys)["equity"].shift(1).fillna(initial_capital)
    df["dret_simple"] = np.where(prev_eq > 0.0, (df["equity"] - prev_eq) / prev_eq, 0.0)
    df["dret_init"] = (df["equity"] - prev_eq) / initial_capital
    return df


def build_portfolio_returns_from_equity(
    equity_df: pd.DataFrame,
    initial_capital: float = INITIAL_CAPITAL,
) -> tuple[list[pd.Timestamp], np.ndarray]:
    """동일 초기자본을 독립 배분한 코인별 자산 합산 곡선에서 일별 포트폴리오 수익률을 계산한다.

    매일 리밸런싱을 가정하지 않고, 실제 독립 계좌 평균 자산 ``P_d = mean_c(E[c, d])``를
    구축한 뒤 ``(P_d - P_{d-1}) / P_{d-1}`` (첫날 기준 ``P_0 = initial_capital``)로 반환한다.
    """
    if equity_df.empty:
        return [], np.array([], dtype=float)
    piv = equity_df.pivot_table(index="date", columns="coin", values="equity", aggfunc="mean")
    piv = piv.sort_index()
    dates = list(piv.index)
    port_eq = np.nanmean(piv.to_numpy(dtype=float), axis=1)
    seq = np.concatenate([[initial_capital], port_eq])
    port_rets = np.where(seq[:-1] > 0.0, (seq[1:] - seq[:-1]) / seq[:-1], 0.0)
    return dates, port_rets


def compute_coin_mdds(
    equity_df: pd.DataFrame,
    initial_capital: float = INITIAL_CAPITAL,
) -> dict[str, float]:
    """각 코인의 일별 평가자산 시계열(첫 날 전일=초기자본 포함)로부터 MDD(%)를 계산한다."""
    mdds: dict[str, float] = {}
    for coin, sub in equity_df.groupby("coin"):
        sub_sorted = sub.sort_values("date")
        seq = np.concatenate([[initial_capital], sub_sorted["equity"].to_numpy(dtype=float)])
        peaks = np.maximum.accumulate(seq)
        dd = np.where(peaks > 0.0, (seq - peaks) / peaks * 100.0, 0.0)
        mdds[str(coin)] = float(np.min(dd))
    return mdds


def compute_chained_coin_mdds(
    dev_eq: pd.DataFrame,
    holdout_eq: pd.DataFrame,
) -> dict[str, float]:
    """Dev와 Hold-out을 단순수익률 체인으로 연결해 코인별 전체 기간 MDD(%)를 계산한다."""
    dev_ret = compute_coin_daily_returns(dev_eq)
    ho_ret = compute_coin_daily_returns(holdout_eq)
    combined = pd.concat([dev_ret, ho_ret], ignore_index=True)
    mdds: dict[str, float] = {}
    for coin, sub in combined.groupby("coin"):
        sub_sorted = sub.sort_values("date")
        rets = sub_sorted["dret_simple"].to_numpy(dtype=float)
        wealth = np.concatenate([[1.0], np.cumprod(1.0 + rets)])
        peaks = np.maximum.accumulate(wealth)
        dd = np.where(peaks > 0.0, (wealth - peaks) / peaks * 100.0, 0.0)
        mdds[str(coin)] = float(np.min(dd))
    return mdds


def build_equal_weight_daily_returns(
    equity_with_rets: pd.DataFrame,
    ret_col: str = "dret_simple",
) -> tuple[list[pd.Timestamp], np.ndarray]:
    """날짜별 활성 코인들의 동일 비중 일별 포트폴리오 수익률 시계열을 생성한다."""
    if equity_with_rets.empty:
        return [], np.array([], dtype=float)
    piv = equity_with_rets.pivot_table(index="date", columns="coin", values=ret_col, aggfunc="mean")
    piv = piv.sort_index()
    dates = list(piv.index)
    # 행별 유효 코인(해당 구간 로스터에 속한 코인) 평균
    port_rets = np.nanmean(piv.to_numpy(dtype=float), axis=1)
    return dates, port_rets


def panel_block_bootstrap(
    diff_series: np.ndarray,
    dates: Sequence[pd.Timestamp],
    block_days: int = MAIN_BLOCK_DAYS,
    n_boot: int = BOOTSTRAP_B,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """패널 일별 짝지은 수익률 차이 시계열에 비중첩 공통 시간 블록 부트스트랩을 수행한다.

    Args:
        diff_series: 날짜별 동일 비중 패널 평균 수익률 차이 ``mean_coin(r_A - r_B)`` (%p 단위).
        dates: 각 행의 UTC 날짜 시퀀스(오름차순).
        block_days: 비중첩 시간 블록 길이(일).
        n_boot: 부트스트랩 반복 횟수.
        seed: 고정 난수 시드.

    Returns:
        관측 짝차이 합계(``theta``), 중심화 단측 p값(``p_one_sided``),
        95% 백분위 신뢰구간(``ci_low``, ``ci_high``), 블록 수(``k_blocks``)를 담은 사전.
    """
    if len(diff_series) == 0 or len(diff_series) != len(dates):
        raise ValueError("diff_series와 dates의 길이가 비어 있거나 일치하지 않습니다.")
    if block_days <= 0 or n_boot <= 0:
        raise ValueError("block_days와 n_boot는 양수여야 합니다.")

    day_arr = pd.to_datetime(list(dates)).to_numpy(dtype="datetime64[D]")
    origin = day_arr.min()
    block_ids = ((day_arr - origin) / np.timedelta64(1, "D") // block_days).astype(int)
    unique_blocks = np.unique(block_ids)
    groups = [np.flatnonzero(block_ids == b) for b in unique_blocks]
    k_blocks = len(groups)

    obs = float(np.sum(diff_series))
    rng = np.random.default_rng(seed)
    rep = np.empty(n_boot, dtype=float)
    for b_idx in range(n_boot):
        picked = rng.integers(0, k_blocks, size=k_blocks)
        idx = np.concatenate([groups[p] for p in picked])
        rep[b_idx] = float(np.sum(diff_series[idx]))

    ci_low, ci_high = np.percentile(rep, [2.5, 97.5])
    # 귀무가설(H0: delta <= 0) 하에서 분포를 0 중심으로 평행 이동하여 단측 p값 산출
    centered = rep - obs
    p_one_sided = (1 + int(np.sum(centered >= obs))) / (n_boot + 1)
    return {
        "block_days": block_days,
        "k_blocks": k_blocks,
        "n_days": len(diff_series),
        "n_boot": n_boot,
        "seed": seed,
        "theta_pct_pt": obs,
        "ci_low_pct_pt": float(ci_low),
        "ci_high_pct_pt": float(ci_high),
        "p_one_sided": float(p_one_sided),
    }


def holm_bonferroni_two_tests(
    p_by_arm: Mapping[str, float],
    alpha: float = 0.05,
) -> dict[str, dict[str, Any]]:
    """2개 대안(A1, A2)의 단측 p값에 Holm-Bonferroni 스텝다운 보정을 적용한다.

    Args:
        p_by_arm: ``{"A1": p1, "A2": p2}`` 형태의 원시 단측 p값 맵.
        alpha: 가족오류율 유의수준 (기본 0.05 -> 작은 쪽 0.025, 둘째 0.05).

    Returns:
        팔별 원시 p값, 임계값, 보정 p값(``p_holm``), 통과 여부(``passed``) 사전.
    """
    if len(p_by_arm) != 2:
        raise ValueError(f"Holm-Bonferroni는 정확히 2개 검정이 필요합니다: {list(p_by_arm)}")
    ordered = sorted(p_by_arm.items(), key=lambda kv: kv[1])
    m = len(ordered)
    results: dict[str, dict[str, Any]] = {}
    prev_adj = 0.0
    prev_passed = True

    for rank_idx, (arm, raw_p) in enumerate(ordered):
        step_factor = m - rank_idx  # 1순위: 2, 2순위: 1
        threshold = alpha / step_factor  # 0.025, 0.05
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


def summarize_trades(
    trades_df: pd.DataFrame,
    summary_df: pd.DataFrame,
) -> dict[str, Any]:
    """거래 단위 지표 및 청산 사유 비중을 집계한다."""
    total_rt = len(trades_df)
    ambiguous_count = int(summary_df["ambiguousCount"].sum()) if not summary_df.empty else 0
    gate_blocked = int(summary_df["signalExitBlockedCount"].sum()) if not summary_df.empty else 0
    gate_blocked_min_hold = (
        int(summary_df["signalExitBlockedMinHoldCount"].sum())
        if "signalExitBlockedMinHoldCount" in summary_df.columns and not summary_df.empty
        else 0
    )
    gate_blocked_breakeven = (
        int(summary_df["signalExitBlockedBreakevenCount"].sum())
        if "signalExitBlockedBreakevenCount" in summary_df.columns and not summary_df.empty
        else 0
    )

    evaluated_bars = int(summary_df["evaluatedBars"].sum()) if not summary_df.empty else 0
    in_pos_bars = int(summary_df["inPositionBars"].sum()) if not summary_df.empty else 0
    exposure_pct = (in_pos_bars / evaluated_bars * 100.0) if evaluated_bars > 0 else 0.0

    reason_counts = {r: 0 for r in EXIT_REASONS}
    reason_pcts = {r: 0.0 for r in EXIT_REASONS}

    if total_rt == 0:
        return {
            "round_trips": 0,
            "completed_non_period_end": 0,
            "win_rate_pct": 0.0,
            "win_loss_ratio": 0.0,
            "profit_factor": 0.0,
            "expectancy_entry_pct": 0.0,
            "expectancy_capital_pct": 0.0,
            "avg_hold_hours": 0.0,
            "median_hold_hours": 0.0,
            "exposure_pct": exposure_pct,
            "ambiguous_count": ambiguous_count,
            "signal_exit_blocked_count": gate_blocked,
            "signal_exit_blocked_min_hold_count": gate_blocked_min_hold,
            "signal_exit_blocked_breakeven_count": gate_blocked_breakeven,
            "exit_counts": reason_counts,
            "exit_pcts": reason_pcts,
        }

    net_pnl = trades_df["netPnl"].to_numpy(dtype=float)
    ret_entry = trades_df["returnOnEntryPct"].to_numpy(dtype=float)
    hold_hours = trades_df["holdHours"].to_numpy(dtype=float)

    wins = net_pnl[net_pnl > 0.0]
    losses = net_pnl[net_pnl <= 0.0]
    win_rate_pct = float(len(wins) / total_rt * 100.0)

    avg_win = float(np.mean(wins)) if len(wins) > 0 else 0.0
    avg_loss_abs = float(np.abs(np.mean(losses))) if len(losses) > 0 else 0.0
    win_loss_ratio = (avg_win / avg_loss_abs) if avg_loss_abs > 1e-12 else 0.0

    gross_profit = float(np.sum(wins)) if len(wins) > 0 else 0.0
    gross_loss_abs = float(np.abs(np.sum(losses))) if len(losses) > 0 else 0.0
    profit_factor = (
        gross_profit / gross_loss_abs
        if gross_loss_abs > 1e-12
        else (999.9999 if gross_profit > 0 else 0.0)
    )

    expectancy_entry_pct = float(np.mean(ret_entry))
    expectancy_capital_pct = float(np.mean(net_pnl) / INITIAL_CAPITAL * 100.0)

    vc = trades_df["exitReason"].value_counts().to_dict()
    for r in EXIT_REASONS:
        cnt = int(vc.get(r, 0))
        reason_counts[r] = cnt
        reason_pcts[r] = cnt / total_rt * 100.0

    return {
        "round_trips": int(total_rt),
        "completed_non_period_end": int(total_rt - reason_counts["PERIOD_END"]),
        "win_rate_pct": win_rate_pct,
        "win_loss_ratio": win_loss_ratio,
        "profit_factor": profit_factor,
        "expectancy_entry_pct": expectancy_entry_pct,
        "expectancy_capital_pct": expectancy_capital_pct,
        "avg_hold_hours": float(np.mean(hold_hours)),
        "median_hold_hours": float(np.median(hold_hours)),
        "exposure_pct": exposure_pct,
        "ambiguous_count": ambiguous_count,
        "signal_exit_blocked_count": gate_blocked,
        "signal_exit_blocked_min_hold_count": gate_blocked_min_hold,
        "signal_exit_blocked_breakeven_count": gate_blocked_breakeven,
        "exit_counts": reason_counts,
        "exit_pcts": reason_pcts,
    }


def compute_buy_and_hold_baseline(
    coins: Sequence[str],
    cache_dir: Path,
    eval_start: datetime,
    eval_end: datetime,
    round_trip_cost_pct: float = 0.0,
) -> tuple[list[pd.Timestamp], np.ndarray, dict[str, Any]]:
    """지정 코인 집합의 동일 비중 Buy & Hold 참고 기준선 수익률과 지표를 계산한다.

    각 코인은 구간 내 첫 유효 봉 시가(``open``)에 매수(편도 비용 적용)하여
    일별 마지막 종가로 평가하고, 구간 마지막 날에는 매도 편도 비용을 차감한다.
    """
    one_way_frac = (round_trip_cost_pct / 2.0) / 100.0
    start_date = pd.Timestamp(eval_start.date())
    end_date = pd.Timestamp((eval_end - pd.Timedelta(seconds=1)).date())
    all_dates = list(pd.date_range(start_date, end_date, freq="D"))

    coin_eq_rows: list[pd.DataFrame] = []
    coin_mdds: list[float] = []

    for coin in coins:
        ds = read_market_cache(cache_dir / f"{coin}.json.gz")
        bars = [c for c in ds.candles if eval_start <= c.time_utc < eval_end]
        if not bars:
            continue
        buy_price = float(bars[0].open) * (1.0 + one_way_frac)
        qty = INITIAL_CAPITAL / buy_price if buy_price > 0 else 0.0

        daily_close: dict[pd.Timestamp, float] = {}
        for c in bars:
            d = pd.Timestamp(c.time_utc.date())
            daily_close[d] = float(c.close)

        last_bar_date = pd.Timestamp(bars[-1].time_utc.date())
        eq_series: list[float] = []
        curr_eq = INITIAL_CAPITAL
        for d in all_dates:
            if d in daily_close:
                price_mark = daily_close[d]
                if d == last_bar_date and one_way_frac > 0.0:
                    price_mark *= 1.0 - one_way_frac
                curr_eq = qty * price_mark
            eq_series.append(curr_eq)

        eq_arr = np.array(eq_series, dtype=float)
        seq_with_init = np.concatenate([[INITIAL_CAPITAL], eq_arr])
        peaks = np.maximum.accumulate(seq_with_init)
        dd = np.where(peaks > 0.0, (seq_with_init - peaks) / peaks * 100.0, 0.0)
        coin_mdds.append(float(np.min(dd)))

        coin_eq_rows.append(
            pd.DataFrame({"date": all_dates, "coin": coin, "equity": eq_arr})
        )

    if not coin_eq_rows:
        return all_dates, np.zeros(len(all_dates), dtype=float), compute_portfolio_metrics_from_returns(
            all_dates, np.zeros(len(all_dates), dtype=float)
        )

    combined = pd.concat(coin_eq_rows, ignore_index=True)
    dates_out, port_rets = build_portfolio_returns_from_equity(combined, INITIAL_CAPITAL)
    metrics = compute_portfolio_metrics_from_returns(dates_out, port_rets, coin_mdds)
    metrics["exposure_pct"] = 100.0
    return dates_out, port_rets, metrics


def evaluate_official_verdict(
    full_metrics_main: Mapping[str, Mapping[str, Any]],
    dev_metrics_stress: Mapping[str, Mapping[str, Any]],
    holdout_metrics_main: Mapping[str, Mapping[str, Any]],
    holdout_metrics_stress: Mapping[str, Mapping[str, Any]],
    holdout_trades_main: Mapping[str, Mapping[str, Any]],
    holdout_trades_stress: Mapping[str, Mapping[str, Any]],
    dev_trades_stress: Mapping[str, Mapping[str, Any]],
    bootstrap_l30: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """PREREG §5-3 단일 공식 판정 기준에 따라 (가)·(나) 게이트와 Calmar 타이브레이커를 판정한다."""
    b0_tp_full_mdd = abs(full_metrics_main["B0_TP_FIRST"]["portfolio_mdd_pct"])
    b0_tp_ho_main = holdout_metrics_main["B0_TP_FIRST"]["cum_return_pct"]
    b0_tp_ho_stress = holdout_metrics_stress["B0_TP_FIRST"]["cum_return_pct"]

    holm = holm_bonferroni_two_tests(
        {
            "A1": float(bootstrap_l30["A1"]["p_one_sided"]),
            "A2": float(bootstrap_l30["A2"]["p_one_sided"]),
        }
    )

    arm_verdicts: dict[str, dict[str, Any]] = {}
    for arm in ("A1", "A2"):
        bs = bootstrap_l30[arm]
        delta_full_gt_zero = float(bs["theta_pct_pt"]) > 0.0
        holm_pass = bool(holm[arm]["passed"])

        ho_diff_main = float(holdout_metrics_main[arm]["cum_return_pct"] - b0_tp_ho_main)
        ho_diff_stress = float(holdout_metrics_stress[arm]["cum_return_pct"] - b0_tp_ho_stress)
        ho_point_pass = (ho_diff_main > 0.0) and (ho_diff_stress > 0.0)

        arm_full_mdd = abs(float(full_metrics_main[arm]["portfolio_mdd_pct"]))
        mdd_ratio = (
            (arm_full_mdd / b0_tp_full_mdd)
            if b0_tp_full_mdd > 1e-12
            else (1.0 if arm_full_mdd <= 1e-12 else float("inf"))
        )
        mdd_pass = mdd_ratio <= MDD_RATIO_LIMIT

        gate_a_pass = delta_full_gt_zero and holm_pass and ho_point_pass and mdd_pass

        # (나) 수익 후보 자격 (스트레스 0.50% 기준)
        dev_stress_ret = float(dev_metrics_stress[arm]["cum_return_pct"])
        ho_stress_ret = float(holdout_metrics_stress[arm]["cum_return_pct"])
        dev_stress_exp = float(dev_trades_stress[arm]["expectancy_entry_pct"])
        ho_stress_exp = float(holdout_trades_stress[arm]["expectancy_entry_pct"])
        stress_positive_pass = (
            dev_stress_ret > 0.0
            and ho_stress_ret > 0.0
            and dev_stress_exp > 0.0
            and ho_stress_exp > 0.0
        )

        ho_rt_main = int(holdout_trades_main[arm]["round_trips"])
        ho_rt_stress = int(holdout_trades_stress[arm]["round_trips"])
        sample_size_pass = min(ho_rt_main, ho_rt_stress) >= MIN_HOLDOUT_ROUND_TRIPS

        # 최고 1개월 기여 비중 (< 80%): Full MAIN/STRESS 및 Hold-out/Dev 중 판정 지표
        top_month_full_main = float(full_metrics_main[arm]["top_month_conc_positive_pct"])
        top_month_ho_stress = float(holdout_metrics_stress[arm]["top_month_conc_positive_pct"])
        top_month_dev_stress = float(dev_metrics_stress[arm]["top_month_conc_positive_pct"])
        top_month_pass = top_month_full_main < MAX_TOP_MONTH_CONCENTRATION_PCT

        gate_b_pass = stress_positive_pass and sample_size_pass and top_month_pass

        if gate_a_pass and gate_b_pass:
            summary_label = "PASS_BOTH_A_AND_B"
        elif gate_a_pass and not sample_size_pass:
            summary_label = "INSUFFICIENT_SAMPLE_OR_FAIL_B"
        elif gate_a_pass:
            summary_label = "PASS_A_ONLY_NOT_PROFITABLE"
        else:
            summary_label = "REJECT_OR_HOLD"

        arm_verdicts[arm] = {
            "gate_a": {
                "passed": gate_a_pass,
                "full_delta_gt_zero": delta_full_gt_zero,
                "full_delta_pct_pt": float(bs["theta_pct_pt"]),
                "holm_bonferroni": holm[arm],
                "holdout_diff_main_pct_pt": ho_diff_main,
                "holdout_diff_stress_pct_pt": ho_diff_stress,
                "holdout_point_pass": ho_point_pass,
                "full_mdd_abs_pct": arm_full_mdd,
                "b0_tp_full_mdd_abs_pct": b0_tp_full_mdd,
                "mdd_ratio_vs_b0_tp": mdd_ratio,
                "mdd_pass": mdd_pass,
            },
            "gate_b": {
                "passed": gate_b_pass,
                "dev_stress_cum_return_pct": dev_stress_ret,
                "holdout_stress_cum_return_pct": ho_stress_ret,
                "dev_stress_expectancy_entry_pct": dev_stress_exp,
                "holdout_stress_expectancy_entry_pct": ho_stress_exp,
                "stress_positive_pass": stress_positive_pass,
                "holdout_round_trips_main": ho_rt_main,
                "holdout_round_trips_stress": ho_rt_stress,
                "sample_size_pass": sample_size_pass,
                "top_month_conc_full_main_pct": top_month_full_main,
                "top_month_conc_dev_stress_pct": top_month_dev_stress,
                "top_month_conc_holdout_stress_pct": top_month_ho_stress,
                "top_month_pass": top_month_pass,
            },
            "holdout_stress_calmar": float(holdout_metrics_stress[arm]["calmar"]),
            "summary_label": summary_label,
        }

    both_passed = [arm for arm in ("A1", "A2") if arm_verdicts[arm]["gate_a"]["passed"] and arm_verdicts[arm]["gate_b"]["passed"]]
    selected_candidate: Optional[str] = None
    if len(both_passed) == 1:
        selected_candidate = both_passed[0]
    elif len(both_passed) == 2:
        c_a1 = arm_verdicts["A1"]["holdout_stress_calmar"]
        c_a2 = arm_verdicts["A2"]["holdout_stress_calmar"]
        selected_candidate = "A1" if c_a1 >= c_a2 else "A2"

    return {
        "arms": arm_verdicts,
        "selected_candidate": selected_candidate,
        "tiebreaker_applied": len(both_passed) == 2,
    }


def run_evaluation(base_dir: Path = SCRIPT_DIR) -> dict[str, Any]:
    """Dev 및 Hold-out Java 백테스트 산출물을 통합 분석해 ``evaluation_summary.json``을 생성한다."""
    cache_dir = base_dir / "cache"
    frozen_dir = base_dir / "frozen"
    results_dir = base_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    roster = json.loads((frozen_dir / "roster_freeze.json").read_text(encoding="utf-8"))

    dev_sum = pd.read_csv(results_dir / "dev_summary.csv")
    ho_sum = pd.read_csv(results_dir / "holdout_summary.csv")
    dev_eq = pd.read_csv(cache_dir / "dev_equity_daily.csv.gz", parse_dates=["date"])
    ho_eq = pd.read_csv(cache_dir / "holdout_equity_daily.csv.gz", parse_dates=["date"])
    dev_tr = pd.read_csv(cache_dir / "dev_trades.csv.gz")
    ho_tr = pd.read_csv(cache_dir / "holdout_trades.csv.gz")

    dev_eq_rets = compute_coin_daily_returns(dev_eq)
    ho_eq_rets = compute_coin_daily_returns(ho_eq)

    # Panel G, Panel M, Track B(B_BTC) 포트폴리오 및 거래 지표 계산
    metrics_out: dict[str, Any] = {}
    for panel_name, arm_list in (
        ("G", TRACK_A_ARMS),
        ("M", TRACK_A_ARMS),
        ("B_BTC", TRACK_B_ARMS),
    ):
        panel_dict: dict[str, Any] = {}
        for cost in COSTS:
            cost_dict: dict[str, Any] = {}
            for arm in arm_list:
                # DEV
                d_eq_sub = dev_eq_rets[(dev_eq_rets["panel"] == panel_name) & (dev_eq_rets["cost"] == cost) & (dev_eq_rets["arm"] == arm)]
                d_tr_sub = dev_tr[(dev_tr["panel"] == panel_name) & (dev_tr["cost"] == cost) & (dev_tr["arm"] == arm)]
                d_sum_sub = dev_sum[(dev_sum["panel"] == panel_name) & (dev_sum["cost"] == cost) & (dev_sum["arm"] == arm)]
                d_dates, d_rets = build_portfolio_returns_from_equity(d_eq_sub, INITIAL_CAPITAL)
                d_coin_mdds = compute_coin_mdds(d_eq_sub)
                d_port = compute_portfolio_metrics_from_returns(d_dates, d_rets, list(d_coin_mdds.values()))
                d_trade_stats = summarize_trades(d_tr_sub, d_sum_sub)

                # HOLDOUT
                h_eq_sub = ho_eq_rets[(ho_eq_rets["panel"] == panel_name) & (ho_eq_rets["cost"] == cost) & (ho_eq_rets["arm"] == arm)]
                h_tr_sub = ho_tr[(ho_tr["panel"] == panel_name) & (ho_tr["cost"] == cost) & (ho_tr["arm"] == arm)]
                h_sum_sub = ho_sum[(ho_sum["panel"] == panel_name) & (ho_sum["cost"] == cost) & (ho_sum["arm"] == arm)]
                h_dates, h_rets = build_portfolio_returns_from_equity(h_eq_sub, INITIAL_CAPITAL)
                h_coin_mdds = compute_coin_mdds(h_eq_sub)
                h_port = compute_portfolio_metrics_from_returns(h_dates, h_rets, list(h_coin_mdds.values()))
                h_trade_stats = summarize_trades(h_tr_sub, h_sum_sub)

                # FULL (DEV + HOLDOUT 체인)
                f_dates = d_dates + h_dates
                f_rets = np.concatenate([d_rets, h_rets])
                f_coin_mdds = compute_chained_coin_mdds(d_eq_sub, h_eq_sub)
                f_port = compute_portfolio_metrics_from_returns(f_dates, f_rets, list(f_coin_mdds.values()))
                f_tr_sub = pd.concat([d_tr_sub, h_tr_sub], ignore_index=True)
                f_sum_sub = pd.concat([d_sum_sub, h_sum_sub], ignore_index=True)
                f_trade_stats = summarize_trades(f_tr_sub, f_sum_sub)

                cost_dict[arm] = {
                    "DEV": {"portfolio": d_port, "trades": d_trade_stats},
                    "HOLDOUT": {"portfolio": h_port, "trades": h_trade_stats},
                    "FULL": {"portfolio": f_port, "trades": f_trade_stats},
                }
            panel_dict[cost] = cost_dict
        metrics_out[panel_name] = panel_dict

    # 참고 기준선: 현금(0%), KRW-BTC B&H, Panel G 동일비중 B&H (무비용 / 0.30% / 0.50%)
    baselines: dict[str, Any] = {}
    for label, coins_dev, coins_ho in (
        ("BTC_BH", ["KRW-BTC"], ["KRW-BTC"]),
        ("PANEL_G_EW_BH", roster["panel_g_dev"], roster["panel_g_holdout"]),
    ):
        b_costs: dict[str, Any] = {}
        for cost_label, rt_cost_pct in (("GROSS", 0.0), ("MAIN", 0.30), ("STRESS", 0.50)):
            d_dates_b, d_rets_b, d_m_b = compute_buy_and_hold_baseline(
                coins_dev, cache_dir, DEV_START_UTC, DEV_END_UTC, rt_cost_pct
            )
            h_dates_b, h_rets_b, h_m_b = compute_buy_and_hold_baseline(
                coins_ho, cache_dir, HOLDOUT_START_UTC, HOLDOUT_END_UTC, rt_cost_pct
            )
            f_dates_b = d_dates_b + h_dates_b
            f_rets_b = np.concatenate([d_rets_b, h_rets_b])
            f_m_b = compute_portfolio_metrics_from_returns(f_dates_b, f_rets_b)
            f_m_b["exposure_pct"] = 100.0
            b_costs[cost_label] = {"DEV": d_m_b, "HOLDOUT": h_m_b, "FULL": f_m_b}
        baselines[label] = b_costs

    # 패널 시간블록 부트스트랩 (Panel G × A1/A2 vs B0_TP_FIRST × Full)
    intersection_g = sorted(set(roster["panel_g_dev"]) & set(roster["panel_g_holdout"]))
    bootstrap_results: dict[str, Any] = {}
    for cost in COSTS:
        cost_bs: dict[str, Any] = {}
        for arm in ("A1", "A2"):
            arm_bs: dict[str, Any] = {}
            for mode_name, ret_col, coin_filter in (
                ("active_roster_simple_pct", "dret_simple", None),
                ("active_roster_init_pct", "dret_init", None),
                ("intersection18_simple_pct", "dret_simple", set(intersection_g)),
            ):
                d_a = dev_eq_rets[(dev_eq_rets["panel"] == "G") & (dev_eq_rets["cost"] == cost) & (dev_eq_rets["arm"] == arm)]
                d_b = dev_eq_rets[(dev_eq_rets["panel"] == "G") & (dev_eq_rets["cost"] == cost) & (dev_eq_rets["arm"] == "B0_TP_FIRST")]
                h_a = ho_eq_rets[(ho_eq_rets["panel"] == "G") & (ho_eq_rets["cost"] == cost) & (ho_eq_rets["arm"] == arm)]
                h_b = ho_eq_rets[(ho_eq_rets["panel"] == "G") & (ho_eq_rets["cost"] == cost) & (ho_eq_rets["arm"] == "B0_TP_FIRST")]
                if coin_filter is not None:
                    d_a = d_a[d_a["coin"].isin(coin_filter)]
                    d_b = d_b[d_b["coin"].isin(coin_filter)]
                    h_a = h_a[h_a["coin"].isin(coin_filter)]
                    h_b = h_b[h_b["coin"].isin(coin_filter)]

                da_dates, da_rets = build_equal_weight_daily_returns(d_a, ret_col)
                db_dates, db_rets = build_equal_weight_daily_returns(d_b, ret_col)
                ha_dates, ha_rets = build_equal_weight_daily_returns(h_a, ret_col)
                hb_dates, hb_rets = build_equal_weight_daily_returns(h_b, ret_col)
                assert da_dates == db_dates and ha_dates == hb_dates

                full_dates = da_dates + ha_dates
                diff_pct_pt = np.concatenate([da_rets - db_rets, ha_rets - hb_rets]) * 100.0

                mode_bs: dict[str, Any] = {}
                for L in (MAIN_BLOCK_DAYS, *SENS_BLOCK_DAYS):
                    mode_bs[f"L{L}"] = panel_block_bootstrap(diff_pct_pt, full_dates, block_days=L)
                arm_bs[mode_name] = mode_bs
            cost_bs[arm] = arm_bs
        bootstrap_results[cost] = cost_bs

    # 공식 판정: Panel G × MAIN(0.30%) × L=30 (active_roster_simple_pct)
    verdict = evaluate_official_verdict(
        full_metrics_main={arm: metrics_out["G"]["MAIN"][arm]["FULL"]["portfolio"] for arm in ("B0_TP_FIRST", "A1", "A2")},
        dev_metrics_stress={arm: metrics_out["G"]["STRESS"][arm]["DEV"]["portfolio"] for arm in ("B0_TP_FIRST", "A1", "A2")},
        holdout_metrics_main={arm: metrics_out["G"]["MAIN"][arm]["HOLDOUT"]["portfolio"] for arm in ("B0_TP_FIRST", "A1", "A2")},
        holdout_metrics_stress={arm: metrics_out["G"]["STRESS"][arm]["HOLDOUT"]["portfolio"] for arm in ("B0_TP_FIRST", "A1", "A2")},
        holdout_trades_main={arm: metrics_out["G"]["MAIN"][arm]["HOLDOUT"]["trades"] for arm in ("A1", "A2")},
        holdout_trades_stress={arm: metrics_out["G"]["STRESS"][arm]["HOLDOUT"]["trades"] for arm in ("A1", "A2")},
        dev_trades_stress={arm: metrics_out["G"]["STRESS"][arm]["DEV"]["trades"] for arm in ("A1", "A2")},
        bootstrap_l30={
            arm: bootstrap_results["MAIN"][arm]["active_roster_simple_pct"]["L30"]
            for arm in ("A1", "A2")
        },
    )

    # 코인별 요약 분해 (Panel G)
    per_coin_summary: dict[str, Any] = {}
    for phase_name, df_s in (("DEV", dev_sum), ("HOLDOUT", ho_sum)):
        sub = df_s[df_s["panel"] == "G"]
        per_coin_summary[phase_name] = sub.to_dict(orient="records")

    payload: dict[str, Any] = {
        "evaluated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prereg_doc": "docs/EXIT_EXPERIMENT_PREREG_20261208.md",
        "roster": {
            "panel_g_dev": roster["panel_g_dev"],
            "panel_g_holdout": roster["panel_g_holdout"],
            "panel_m": roster["panel_m_holdout"],
            "excluded_dev": roster["excluded_dev"],
            "excluded_holdout": roster["excluded_holdout"],
        },
        "metrics": metrics_out,
        "baselines": baselines,
        "bootstrap": bootstrap_results,
        "official_verdict": verdict,
        "per_coin_panel_g": per_coin_summary,
    }

    eval_json_path = results_dir / "evaluation_summary.json"
    eval_json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    # 산출물 SHA-256 체크섬 파일 기록
    checksum_targets = sorted(
        p for p in results_dir.iterdir()
        if p.is_file() and p.name != "SHA256SUMS_RESULTS.txt"
    )
    sha_lines: list[str] = []
    for p in checksum_targets:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        sha_lines.append(f"{h}  {p.name}")
    (results_dir / "SHA256SUMS_RESULTS.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    return payload


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """CLI 인수를 파싱한다."""
    parser = argparse.ArgumentParser(description="청산 구조 비교 오프라인 실험 통계 평가")
    parser.add_argument("--base-dir", type=Path, default=SCRIPT_DIR, help="exit_study 디렉터리 경로")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """스크립트 진입점."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = parse_args(argv)
    res = run_evaluation(args.base_dir)
    v = res["official_verdict"]
    print("=== 공식 판정 요약 (Panel G × MAIN 0.30% × L=30) ===")
    for arm in ("A1", "A2"):
        av = v["arms"][arm]
        print(
            f"  {arm}: label={av['summary_label']}, "
            f"delta={av['gate_a']['full_delta_pct_pt']:+.3f}%p, "
            f"p_raw={av['gate_a']['holm_bonferroni']['raw_p']:.4f}, "
            f"p_holm={av['gate_a']['holm_bonferroni']['p_holm']:.4f}, "
            f"mdd_ratio={av['gate_a']['mdd_ratio_vs_b0_tp']:.3f}, "
            f"gateA={av['gate_a']['passed']}, gateB={av['gate_b']['passed']}"
        )
    print(f"  선정 후보: {v['selected_candidate']} (타이브레이커 적용={v['tiebreaker_applied']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
