"""FD14 전략 선택형 LIVE 봉인 Holdout(2025~2026) 사전등록 1회 개방 실행 스크립트.

원칙:
  - simulator.py 의 지표·국면·진입/청산·파라미터는 변경하지 않는다(튜닝 0회).
  - SimulationConfig 는 Dev(run_dev_study.py)와 동일: 수수료 0.05%, 슬리피지 0.10%/0.20%,
    전환 쿨다운 6봉, 손절 5%.
  - 워밍업: Dev 캐시와 Holdout 캐시를 시간순으로 합쳐(중복 시각은 Holdout 값 사용) 지표를
    인과적으로 계산하고, 평가는 eval_start_ts=2025-01-01T00:00:00+00:00 부터 Holdout 마지막 봉까지만 한다.
    simulator.run_simulation 은 t < eval_start_ts 인 봉을 건너뛰므로 Dev 구간은 지표 워밍업에만 쓰인다.
  - 판정은 설계서 §5 Gate 1 사전등록 4조건(judge_fd14_holdout)을 그대로 적용한다.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.fd14_selector_study.simulator import (  # noqa: E402
    Candle,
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
SLIPPAGE_SCENARIOS: List[float] = [0.0010, 0.0020]
EVAL_START_TS: str = "2025-01-01T00:00:00+00:00"
CANDIDATE: str = SwitchPolicy.SELECTOR_TREND_OR_CASH.value
BASELINE: str = SwitchPolicy.BASELINE_SINGLE_TREND.value
MIN_TOTAL_TRADES: int = 20


def merge_warmup(dev: List[Candle], holdout: List[Candle]) -> List[Candle]:
    """Dev 와 Holdout 캔들을 시각 기준으로 합친다(중복 시각은 Holdout 값 우선)."""

    by_ts: Dict[str, Candle] = {c.timestamp: c for c in dev}
    for c in holdout:
        by_ts[c.timestamp] = c
    return [by_ts[k] for k in sorted(by_ts)]


def judge_fd14_holdout(summary: Dict[str, Any]) -> Dict[str, Any]:
    """설계서 §5 Gate 1 핵심 3지표(Sharpe·MDD·실행비용)와 12/28 평가 추가 안전 조건(평균수익>0·최소 20거래)으로 판정한다.

    설계서 §5 원문(비용·MDD·Sharpe 우위)을 4코인 평균/합계 기준으로 구체화하고,
    과소표본·음수수익 통과를 막기 위한 보조 조건(4번)을 추가해 10bps·20bps 모두 통과 시에만 PASS_HOLDOUT:
      1) [설계서 §5] 후보 avg_sharpe > 기준선 avg_sharpe
      2) [설계서 §5] 후보 avg_mdd_pct <= 기준선 avg_mdd_pct
      3) [설계서 §5] 후보 total_exec_cost_krw < 기준선 total_exec_cost_krw
      4) [12/28 실행 추가 보조] 후보 avg_total_return_pct > 0 그리고 total_trades >= 20
    """

    checks: Dict[str, Dict[str, Any]] = {}
    reasons: List[str] = []
    for scen_key in ("slip_10bps", "slip_20bps"):
        aggs = summary["scenarios"][scen_key]["policy_averages"]
        cand, base = aggs[CANDIDATE], aggs[BASELINE]
        g = {
            "gate1_sharpe": cand["avg_sharpe"] > base["avg_sharpe"],
            "gate2_mdd": cand["avg_mdd_pct"] <= base["avg_mdd_pct"],
            "gate3_cost": cand["total_exec_cost_krw"] < base["total_exec_cost_krw"],
            "gate4_return_trades": cand["avg_total_return_pct"] > 0
            and cand["total_trades"] >= MIN_TOTAL_TRADES,
        }
        checks[scen_key] = g
        if not g["gate1_sharpe"]:
            reasons.append(f"{scen_key}: Sharpe {cand['avg_sharpe']} <= 기준선 {base['avg_sharpe']}")
        if not g["gate2_mdd"]:
            reasons.append(f"{scen_key}: MDD {cand['avg_mdd_pct']}% > 기준선 {base['avg_mdd_pct']}%")
        if not g["gate3_cost"]:
            reasons.append(
                f"{scen_key}: 비용 {cand['total_exec_cost_krw']} >= 기준선 {base['total_exec_cost_krw']}"
            )
        if not g["gate4_return_trades"]:
            reasons.append(
                f"{scen_key}: 수익률 {cand['avg_total_return_pct']}% / 거래수 {cand['total_trades']}"
                f" (요구: >0%, >={MIN_TOTAL_TRADES})"
            )
    passed = all(all(g.values()) for g in checks.values())
    return {
        "candidate": CANDIDATE,
        "baseline": BASELINE,
        "verdict": "PASS_HOLDOUT" if passed else "DROP_HOLDOUT",
        "checks": checks,
        "failure_reasons": reasons,
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_holdout_comparison(cache_dir: Path, output_path: Path) -> Dict[str, Any]:
    """Holdout 4종목 × 7정책 × 2비용 시나리오를 1회 실행하고 판정 포함 JSON 으로 저장한다."""

    loaded: Dict[str, List[Candle]] = {}
    inputs: Dict[str, Dict[str, Any]] = {}
    eval_end_ts = ""
    for coin in COINS:
        dev_p = cache_dir / f"{coin}_dev.json.gz"
        ho_p = cache_dir / f"{coin}_holdout.json.gz"
        dev = load_candles_gz(dev_p, allow_holdout=False)
        ho = load_candles_gz(ho_p, allow_holdout=True)
        merged = merge_warmup(dev, ho)
        loaded[coin] = merged
        eval_end_ts = max(eval_end_ts, ho[-1].timestamp)
        inputs[coin] = {
            "holdout_file_sha256": _sha256(ho_p),
            "dev_file_sha256": _sha256(dev_p),
            "holdout_first_ts": ho[0].timestamp,
            "holdout_last_ts": ho[-1].timestamp,
            "merged_bars": len(merged),
            "warmup_bars_before_eval": sum(1 for c in merged if c.timestamp < EVAL_START_TS),
        }

    summary: Dict[str, Any] = {
        "study": "FD14_STRATEGY_SELECTOR_HOLDOUT_ONE_SHOT",
        "period": f"{EVAL_START_TS} ~ {eval_end_ts} (Holdout, 1회 개방)",
        "warmup_method": "dev+holdout 시간순 병합, eval_start_ts 이전 봉은 지표 워밍업에만 사용",
        "timeframe": "H4",
        "fee_rate_one_way": 0.0005,
        "coins": COINS,
        "inputs": inputs,
        "scenarios": {},
    }

    for slip in SLIPPAGE_SCENARIOS:
        scen_key = f"slip_{int(round(slip * 10000))}bps"
        cfg = SimulationConfig(
            fee_rate=0.0005,
            slippage_rate=slip,
            switch_cooldown_bars=6,
            stop_loss_pct=0.05,
            eval_start_ts=EVAL_START_TS,
            eval_end_ts=eval_end_ts,
        )
        rows: List[Dict[str, Any]] = []
        policy_agg: Dict[str, Dict[str, Any]] = {}
        for policy in POLICIES:
            results = [run_simulation(coin, loaded[coin], policy, cfg) for coin in COINS]
            for res in results:
                d = asdict(res)
                d.pop("trades", None)
                rows.append(d)
            n = len(results)
            policy_agg[policy.value] = {
                "avg_total_return_pct": round(sum(r.total_return_pct for r in results) / n, 2),
                "avg_cagr_pct": round(sum(r.cagr_pct for r in results) / n, 2),
                "avg_mdd_pct": round(sum(r.max_drawdown_pct for r in results) / n, 2),
                "max_mdd_pct": round(max(r.max_drawdown_pct for r in results), 2),
                "avg_sharpe": round(sum(r.sharpe_annualized for r in results) / n, 3),
                "total_trades": sum(r.round_trip_trades for r in results),
                "total_exec_cost_krw": round(sum(r.total_execution_cost_krw for r in results), 2),
                "total_forced_rotations": sum(r.forced_rotations for r in results),
                "total_conflict_blocked": sum(r.conflict_blocked_count for r in results),
                "avg_exposure_pct": round(sum(r.exposure_pct for r in results) / n, 1),
            }
        summary["scenarios"][scen_key] = {
            "slippage_rate_one_way": slip,
            "policy_averages": policy_agg,
            "by_coin": rows,
        }

    summary["judgement"] = judge_fd14_holdout(summary)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    """Holdout 1회 실행 후 요약을 출력한다."""

    cache_dir = ROOT / "scripts" / "alpha6_h4_trend" / "cache"
    out = ROOT / "docs" / "evidence" / "fd14-holdout-20261228" / "holdout_simulation_results.json"
    summary = run_holdout_comparison(cache_dir, out)
    for scen_key, scen in summary["scenarios"].items():
        print(f"=== {scen_key} ===")
        for pol, a in scen["policy_averages"].items():
            print(
                f"  {pol:<32} ret={a['avg_total_return_pct']:>7.2f}% mdd={a['avg_mdd_pct']:>5.2f}% "
                f"sharpe={a['avg_sharpe']:>6.3f} trades={a['total_trades']:>4d} "
                f"cost={a['total_exec_cost_krw']:>9.0f} exp={a['avg_exposure_pct']:>4.1f}%"
            )
    print(json.dumps(summary["judgement"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
