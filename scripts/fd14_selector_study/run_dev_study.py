"""FD14 전략 선택형 LIVE 오프라인 Dev 구간 비교 실행 스크립트.

원칙:
  - 오직 Dev 구간(2021-01-01 ~ 2024-12-31, scripts/alpha6_h4_trend/cache/*_dev.json.gz)만 사용한다.
  - Holdout(2025~2026) 파일은 일절 열지 않으며, 사후 최적 전략 선택 없이 사전 고정 규칙만 비교한다.
  - 기본 비용(편도 수수료 0.05% + 슬리피지 0.10%)과 스트레스 비용(슬리피지 0.20%)을 모두 측정한다.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.fd14_selector_study.simulator import (  # noqa: E402
    SimulationConfig,
    SwitchPolicy,
    load_candles_gz,
    run_simulation,
)


COINS: List[str] = ["KRW-BTC", "KRW-ETH", "KRW-SOL", "KRW-XRP"]
POLICIES: List[SwitchPolicy] = [
    SwitchPolicy.BASELINE_BUY_HOLD,
    SwitchPolicy.BASELINE_SINGLE_TREND,
    SwitchPolicy.BASELINE_SINGLE_MR,
    SwitchPolicy.SELECTOR_HOLD_EXISTING,
    SwitchPolicy.SELECTOR_FORCE_ROTATE,
    SwitchPolicy.SELECTOR_TREND_OR_CASH,
    SwitchPolicy.SELECTOR_CONSERVATIVE_FALLBACK,
]


def run_dev_comparison(
    cache_dir: Path,
    output_path: Path,
    slippage_scenarios: List[float],
) -> Dict[str, Any]:
    """Dev 캐시 4종목 × 6정책 × 슬리피지 시나리오를 비교 실행하고 JSON으로 저장한다."""

    summary: Dict[str, Any] = {
        "study": "FD14_STRATEGY_SELECTOR_DEV_BENCHMARK",
        "period": "2021-01-01 ~ 2024-12-31 (Dev only, Holdout sealed)",
        "timeframe": "H4",
        "fee_rate_one_way": 0.0005,
        "coins": COINS,
        "scenarios": {},
    }

    loaded = {
        coin: load_candles_gz(cache_dir / f"{coin}_dev.json.gz", allow_holdout=False)
        for coin in COINS
    }

    for slip in slippage_scenarios:
        scen_key = f"slip_{int(round(slip * 10000))}bps"
        cfg = SimulationConfig(
            fee_rate=0.0005,
            slippage_rate=slip,
            switch_cooldown_bars=6,
            stop_loss_pct=0.05,
            eval_start_ts="2021-01-01T00:00:00+00:00",
            eval_end_ts="2024-12-31T23:59:59+00:00",
        )
        rows: List[Dict[str, Any]] = []
        policy_agg: Dict[str, Dict[str, float]] = {}

        for policy in POLICIES:
            per_coin_results = []
            for coin in COINS:
                res = run_simulation(coin, loaded[coin], policy, cfg)
                d = asdict(res)
                d.pop("trades", None)  # JSON 크기 절감
                d["bear_2022_return_pct"] = next(
                    (ym.return_pct for ym in res.yearly_metrics if ym.year == 2022), None
                )
                d["bear_2022_mdd_pct"] = next(
                    (ym.max_drawdown_pct for ym in res.yearly_metrics if ym.year == 2022), None
                )
                rows.append(d)
                per_coin_results.append(res)

            n = len(per_coin_results)
            bear22_mdds = [
                ym.max_drawdown_pct
                for r in per_coin_results
                for ym in r.yearly_metrics
                if ym.year == 2022
            ]
            policy_agg[policy.value] = {
                "avg_total_return_pct": round(sum(r.total_return_pct for r in per_coin_results) / n, 2),
                "avg_cagr_pct": round(sum(r.cagr_pct for r in per_coin_results) / n, 2),
                "avg_mdd_pct": round(sum(r.max_drawdown_pct for r in per_coin_results) / n, 2),
                "max_mdd_pct": round(max(r.max_drawdown_pct for r in per_coin_results), 2),
                "avg_sharpe": round(sum(r.sharpe_annualized for r in per_coin_results) / n, 3),
                "avg_2022_mdd_pct": round(sum(bear22_mdds) / len(bear22_mdds), 2) if bear22_mdds else 0.0,
                "total_trades": sum(r.round_trip_trades for r in per_coin_results),
                "total_exec_cost_krw": round(sum(r.total_execution_cost_krw for r in per_coin_results), 2),
                "total_forced_rotations": sum(r.forced_rotations for r in per_coin_results),
                "total_forced_rotation_cost_krw": round(sum(r.forced_rotation_cost_krw for r in per_coin_results), 2),
                "total_conflict_blocked": sum(r.conflict_blocked_count for r in per_coin_results),
                "avg_exposure_pct": round(sum(r.exposure_pct for r in per_coin_results) / n, 1),
            }

        summary["scenarios"][scen_key] = {
            "slippage_rate_one_way": slip,
            "policy_averages": policy_agg,
            "by_coin": rows,
        }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    cache_dir = ROOT / "scripts" / "alpha6_h4_trend" / "cache"
    out_path = ROOT / "docs" / "evidence" / "fd14-selector-design-20261221" / "dev_simulation_results.json"
    summary = run_dev_comparison(cache_dir, out_path, [0.0010, 0.0020])
    for scen_key, scen in summary["scenarios"].items():
        print(f"=== Scenario {scen_key} (slip={scen['slippage_rate_one_way']*100:.2f}%) ===")
        for pol, agg in scen["policy_averages"].items():
            print(
                f"  {pol:<32} | ret={agg['avg_total_return_pct']:>7.2f}% | "
                f"cagr={agg['avg_cagr_pct']:>6.2f}% | mdd={agg['avg_mdd_pct']:>5.2f}% | "
                f"2022mdd={agg['avg_2022_mdd_pct']:>5.2f}% | sharpe={agg['avg_sharpe']:>5.3f} | "
                f"trades={agg['total_trades']:>4d} | cost={agg['total_exec_cost_krw']:>9.0f} | "
                f"rot={agg['total_forced_rotations']:>3d} | exp={agg['avg_exposure_pct']:>4.1f}%"
            )


if __name__ == "__main__":
    main()
