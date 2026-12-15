<#
.SYNOPSIS
    D1_DUAL_MOM_VT 회계 정합 검증 + 4군 절제(Ablation) + 비용 0.60% 스트레스 사전 실증 (100% READ ONLY)

.DESCRIPTION
    운영 DB candle_data(H1)에서 2024-10-01 ~ 2026-12-09 구간을 UTC 일봉(D1)으로 집계(READ ONLY)한 뒤,
    고정 8코인 + 공통 날짜축(Forward-Fill) 회계 정합성(8 * port_ret == sum(pnl))을 검증하고
    D1_DUAL_MOM_VT의 3대 구성요소(BTC>SMA20, ret20>0, 1.5% VT)의 한계 기여도와
    왕복 0.60% 비용 스트레스, 코인별 LOO(Leave-One-Out), 청산 사유 분해를 10초 내로 진단한다.
      - FULL      : BTC>SMA20 ON(진입+청산) + ret20>0 ON + 1.5% VT ON (왕복 0.30%)
      - NO_BTC    : BTC>SMA20 OFF(진입+청산) + ret20>0 ON + 1.5% VT ON (왕복 0.30%)
      - NO_RET20  : BTC>SMA20 ON + ret20>0 OFF + 1.5% VT ON (왕복 0.30%)
      - NO_VT     : BTC>SMA20 ON + ret20>0 ON + 1.5% VT OFF(비중 100%) (왕복 0.30%)
      - FULL_060  : FULL 동일 조건 + 왕복 비용 0.60% 스트레스 테스트

.EXAMPLE
    .\scripts\ops\prestudy_d1_dualmom_ablation_prod.ps1 -SavePath .\docs\evidence\d1-dualmom-ablation-20261215.txt
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$SavePath = ""
)

$ErrorActionPreference = "Stop"

function Invoke-RemoteBashCapture {
    param(
        [Parameter(Mandatory = $true)][string]$ScriptText,
        [Parameter(Mandatory = $true)][string]$RemoteTempPath
    )
    $lf = $ScriptText -replace "`r`n", "`n"
    if (-not $lf.EndsWith("`n")) { $lf += "`n" }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $b64 = [Convert]::ToBase64String($utf8NoBom.GetBytes($lf))
    $remoteCmd = "tr -d '\r\n' | base64 -d > $RemoteTempPath && bash $RemoteTempPath; rc=`$?; rm -f $RemoteTempPath; exit `$rc"
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = $b64 | & ssh -p $SshPort "${SshUser}@${SshHost}" $remoteCmd 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    $textLines = $output | ForEach-Object { $_.ToString() }
    return @{ ExitCode = $exitCode; Output = ($textLines -join "`n") }
}

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

echo "========================================================================"
echo "  D1_DUAL_MOM_VT 회계 정합 검증 & 4군 절제(Ablation) 실증 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  평가 구간: 2024-12-01 ~ 2026-12-09 (워밍업 2024-10-01~, 기본 왕복 0.30%)"
echo "========================================================================"

TMP_CSV=$(mktemp /tmp/d1_ablation_XXXXXX.csv)
trap 'rm -f "$TMP_CSV"' EXIT

docker compose -f docker-compose.prod.yml exec -T db psql -q -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 <<'SQL' > "$TMP_CSV"
BEGIN TRANSACTION READ ONLY;
COPY (
WITH in_univ AS (
    SELECT unnest(ARRAY[
        'KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP',
        'KRW-ADA','KRW-DOGE','KRW-LINK','KRW-AVAX'
    ]) AS coin_pair
),
out_candidates AS (
    SELECT
        coin_pair,
        COUNT(*) AS h1_cnt,
        SUM(close * volume) AS turnover_krw
    FROM candle_data
    WHERE timeframe = 'H1'
      AND time >= TIMESTAMPTZ '2024-10-01 00:00:00+00'
      AND time <  TIMESTAMPTZ '2026-12-10 00:00:00+00'
      AND coin_pair LIKE 'KRW-%'
      AND coin_pair NOT IN (SELECT coin_pair FROM in_univ)
    GROUP BY coin_pair
    HAVING COUNT(*) >= 18000
    ORDER BY turnover_krw DESC
    LIMIT 8
),
target_coins AS (
    SELECT coin_pair, 'IN' AS grp FROM in_univ
    UNION ALL
    SELECT coin_pair, 'OUT' AS grp FROM out_candidates
),
h1_filtered AS (
    SELECT
        c.coin_pair,
        t.grp,
        date_trunc('day', c.time AT TIME ZONE 'UTC')::date AS d_utc,
        c.time,
        c.open,
        c.high,
        c.low,
        c.close,
        c.volume
    FROM candle_data c
    JOIN target_coins t ON t.coin_pair = c.coin_pair
    WHERE c.timeframe = 'H1'
      AND c.time >= TIMESTAMPTZ '2024-10-01 00:00:00+00'
      AND c.time <  TIMESTAMPTZ '2026-12-10 00:00:00+00'
),
daily_agg AS (
    SELECT DISTINCT ON (coin_pair, d_utc)
        coin_pair,
        grp,
        d_utc,
        FIRST_VALUE(open)  OVER w AS open,
        MAX(high)          OVER w AS high,
        MIN(low)           OVER w AS low,
        LAST_VALUE(close)  OVER w AS close,
        SUM(volume)        OVER w AS volume,
        COUNT(*)           OVER w AS h1_bars
    FROM h1_filtered
    WINDOW w AS (
        PARTITION BY coin_pair, d_utc
        ORDER BY time ASC
        ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
    )
)
SELECT grp, coin_pair, d_utc, open, high, low, close, volume, h1_bars
FROM daily_agg
ORDER BY grp, coin_pair, d_utc
) TO STDOUT WITH CSV HEADER;
COMMIT;
SQL

python3 - "$TMP_CSV" <<'PY'
import csv
import math
import sys
from collections import defaultdict
from datetime import date, timedelta

csv_path = sys.argv[1]
EVAL_START = "2024-12-01"
EVAL_END = "2026-12-09"
TARGET_DAILY_VOL = 0.015

# 평가 기간 달력 일수 (2024-12-01 ~ 2026-12-09)
d0 = date.fromisoformat(EVAL_START)
d1 = date.fromisoformat(EVAL_END)
CALENDAR_DATES = [(d0 + timedelta(days=k)).isoformat() for k in range((d1 - d0).days + 1)]
CALENDAR_DAY_COUNT = len(CALENDAR_DATES)

# 1) 일봉 로드
bars_by_coin = defaultdict(list)
grp_by_coin = {}
h1_sum_by_coin = defaultdict(int)
with open(csv_path, "r", encoding="utf-8") as f:
    lines = [ln for ln in f if ln.strip() and not ln.startswith("BEGIN") and not ln.startswith("COMMIT")]
    reader = csv.DictReader(lines)
    for row in reader:
        if not row or row.get("grp") not in ("IN", "OUT"):
            continue
        c = row["coin_pair"]
        grp_by_coin[c] = row["grp"]
        hb = int(row["h1_bars"])
        if EVAL_START <= row["d_utc"] <= EVAL_END:
            h1_sum_by_coin[c] += hb
        bars_by_coin[c].append({
            "d": row["d_utc"],
            "o": float(row["open"]),
            "h": float(row["high"]),
            "l": float(row["low"]),
            "c": float(row["close"]),
            "v": float(row["volume"]),
            "h1_bars": hb,
        })

in_coins = sorted([c for c, g in grp_by_coin.items() if g == "IN"])
out_coins = sorted([c for c, g in grp_by_coin.items() if g == "OUT"])
print(f"In-Universe  ({len(in_coins)}): {', '.join(in_coins)}")
print(f"Out-Universe ({len(out_coins)}): {', '.join(out_coins)}")
print(f"공통 달력 평가 일수: {CALENDAR_DAY_COUNT}일 ({EVAL_START} ~ {EVAL_END})")
print()

# 2) 지표 계산 (완전 마감 봉 기준, Look-ahead Zero)
def build_indicators(bars):
    n = len(bars)
    ind = [{} for _ in range(n)]
    rets = [0.0] * n
    for i in range(n):
        c = bars[i]["c"]
        if i > 0:
            pc = bars[i - 1]["c"]
            rets[i] = (c / pc - 1.0) if pc > 0 else 0.0
        sma20 = sum(bars[j]["c"] for j in range(i - 19, i + 1)) / 20.0 if i >= 19 else None
        ret20 = (c / bars[i - 20]["c"] - 1.0) if i >= 20 and bars[i - 20]["c"] > 0 else None
        vol20 = None
        if i >= 20:
            window = rets[i - 19:i + 1]
            mean = sum(window) / 20.0
            var = sum((x - mean) ** 2 for x in window) / 19.0
            vol20 = math.sqrt(var)
        ind[i] = {
            "d": bars[i]["d"],
            "o": bars[i]["o"],
            "c": c,
            "sma20": sma20,
            "ret20": ret20,
            "vol20": vol20,
            "h1_bars": bars[i]["h1_bars"],
        }
    return ind

ind_by_coin = {c: build_indicators(bars) for c, bars in bars_by_coin.items()}
btc_by_date = {row["d"]: row for row in ind_by_coin["KRW-BTC"]}

# 3) 실험군 정의
ARMS = [
    {"name": "FULL",     "btc": True,  "ret20": True,  "vt": True,  "cost": 0.0015},
    {"name": "NO_BTC",   "btc": False, "ret20": True,  "vt": True,  "cost": 0.0015},
    {"name": "NO_RET20", "btc": True,  "ret20": False, "vt": True,  "cost": 0.0015},
    {"name": "NO_VT",    "btc": True,  "ret20": True,  "vt": False, "cost": 0.0015},
    {"name": "FULL_060", "btc": True,  "ret20": True,  "vt": True,  "cost": 0.0030},
]

def simulate_coin(coin, arm):
    ind = ind_by_coin[coin]
    n = len(ind)
    use_btc = arm["btc"]
    use_ret20 = arm["ret20"]
    use_vt = arm["vt"]
    one_way_cost = arm["cost"]

    cash = 1.0
    qty = 0.0
    entry_price = 0.0
    entry_alloc = 0.0
    entry_weight = 0.0
    entry_d = ""
    in_pos = False

    trades = []
    daily_eq = {}
    daily_inv_ratio = {}
    hold_days = 0
    eval_days = 0
    last_eval_date = ""

    for i in range(n - 1):
        cur = ind[i]
        nxt = ind[i + 1]
        d_cur = cur["d"]
        d_nxt = nxt["d"]

        if d_cur < EVAL_START:
            continue
        if d_cur > EVAL_END:
            break

        eval_days += 1
        last_eval_date = d_cur
        pos_val = qty * cur["c"]
        eq = cash + pos_val
        daily_eq[d_cur] = eq
        daily_inv_ratio[d_cur] = (pos_val / eq) if (eq > 1e-12 and in_pos) else 0.0
        if in_pos:
            hold_days += 1

        btc = btc_by_date.get(d_cur)
        btc_ok = (btc is not None and btc["sma20"] is not None and btc["c"] > btc["sma20"])

        want_buy = False
        want_sell = False
        exit_reason = ""

        if cur["sma20"] is not None:
            cond_sma = cur["c"] > cur["sma20"]
            cond_ret = (cur["ret20"] is not None and cur["ret20"] > 0.0) if use_ret20 else True
            cond_btc = btc_ok if use_btc else True

            if not in_pos and cond_sma and cond_ret and cond_btc:
                want_buy = True
            elif in_pos:
                sma_break = cur["c"] < cur["sma20"]
                btc_break = (not btc_ok) if use_btc else False
                if sma_break or btc_break:
                    want_sell = True
                    if sma_break and btc_break:
                        exit_reason = "BOTH"
                    elif sma_break:
                        exit_reason = "SMA20"
                    else:
                        exit_reason = "BTC_GATE"

        # 다음 봉 시가 체결 (Look-ahead Zero)
        if want_buy and not in_pos and d_nxt <= EVAL_END:
            weight = 1.0
            if use_vt and cur["vol20"] is not None and cur["vol20"] > 1e-6:
                weight = min(1.0, TARGET_DAILY_VOL / cur["vol20"])
            alloc = cash * weight
            buy_px = nxt["o"] * (1.0 + one_way_cost)
            qty = alloc / buy_px
            cash -= alloc
            entry_price = buy_px
            entry_alloc = alloc
            entry_weight = weight
            entry_d = d_nxt
            in_pos = True

        elif want_sell and in_pos and d_nxt <= EVAL_END:
            sell_px = nxt["o"] * (1.0 - one_way_cost)
            proceeds = qty * sell_px
            pnl = proceeds - entry_alloc
            ret_pct = (sell_px / entry_price - 1.0) * 100.0
            trades.append({
                "coin": coin,
                "entry_d": entry_d,
                "exit_d": d_nxt,
                "alloc": entry_alloc,
                "weight": entry_weight,
                "pnl": pnl,
                "ret_pct": ret_pct,
                "reason": exit_reason,
            })
            cash += proceeds
            qty = 0.0
            in_pos = False

    # 마지막 유효 봉 강제청산 & 마크투마켓
    last_bar = None
    for row in ind:
        if EVAL_START <= row["d"] <= EVAL_END:
            last_bar = row
    if last_bar is not None:
        last_eval_date = last_bar["d"]
        if in_pos:
            sell_px = last_bar["c"] * (1.0 - one_way_cost)
            proceeds = qty * sell_px
            pnl = proceeds - entry_alloc
            ret_pct = (sell_px / entry_price - 1.0) * 100.0
            trades.append({
                "coin": coin,
                "entry_d": entry_d,
                "exit_d": last_bar["d"],
                "alloc": entry_alloc,
                "weight": entry_weight,
                "pnl": pnl,
                "ret_pct": ret_pct,
                "reason": "END_FORCE",
            })
            cash += proceeds
            qty = 0.0
            in_pos = False
        daily_eq[last_bar["d"]] = cash
        daily_inv_ratio[last_bar["d"]] = 0.0

    final_eq = cash
    return {
        "coin": coin,
        "daily_eq": daily_eq,
        "daily_inv_ratio": daily_inv_ratio,
        "trades": trades,
        "final_eq": final_eq,
        "hold_pct": (hold_days / eval_days * 100.0) if eval_days > 0 else 0.0,
        "eval_days": eval_days,
        "last_date": last_eval_date,
    }

def evaluate_portfolio(coins, arm):
    coin_results = {c: simulate_coin(c, arm) for c in coins}
    n_coins = len(coins)

    # 고정 8코인 + 공통 달력 날짜축 (Forward-Fill 직전 유효 잔고)
    last_eq = {c: 1.0 for c in coins}
    port_eq = []
    present_counts = []
    inv_ratios = []

    for d in CALENDAR_DATES:
        present = 0
        day_inv_sum = 0.0
        for c in coins:
            deq = coin_results[c]["daily_eq"]
            if d in deq:
                last_eq[c] = deq[d]
                present += 1
                day_inv_sum += coin_results[c]["daily_inv_ratio"].get(d, 0.0)
        port_eq.append((d, sum(last_eq.values()) / n_coins))
        present_counts.append(present)
        inv_ratios.append(day_inv_sum / n_coins * 100.0)

    final_port_eq = port_eq[-1][1]
    total_ret = (final_port_eq - 1.0) * 100.0

    # 회계 정합성 대사: n_coins * (final_port_eq - 1) == sum(pnl)
    all_trades = []
    for c in coins:
        all_trades.extend(coin_results[c]["trades"])
    sum_pnl = sum(t["pnl"] for t in all_trades)
    port_pnl_units = n_coins * (final_port_eq - 1.0)
    acct_diff = abs(port_pnl_units - sum_pnl)

    # MDD & Sharpe
    peak = 1.0
    mdd = 0.0
    daily_rets = []
    for idx, (_, eq) in enumerate(port_eq):
        if eq > peak:
            peak = eq
        dd = (eq / peak - 1.0) * 100.0
        if dd < mdd:
            mdd = dd
        if idx > 0 and port_eq[idx - 1][1] > 0:
            daily_rets.append(eq / port_eq[idx - 1][1] - 1.0)

    sharpe = 0.0
    if len(daily_rets) > 2:
        mu = sum(daily_rets) / len(daily_rets)
        sd = math.sqrt(sum((r - mu) ** 2 for r in daily_rets) / (len(daily_rets) - 1))
        if sd > 1e-12:
            sharpe = (mu / sd) * math.sqrt(365.0)

    # 거래·자본 지표
    n_tr = len(all_trades)
    gross_win = sum(t["pnl"] for t in all_trades if t["pnl"] > 0)
    gross_loss = abs(sum(t["pnl"] for t in all_trades if t["pnl"] < 0))
    pf = (gross_win / gross_loss) if gross_loss > 1e-12 else (99.99 if gross_win > 0 else 0.0)
    win_rate = (sum(1 for t in all_trades if t["pnl"] > 0) / n_tr * 100.0) if n_tr > 0 else 0.0
    unw_exp = (sum(t["ret_pct"] for t in all_trades) / n_tr) if n_tr > 0 else 0.0
    total_alloc = sum(t["alloc"] for t in all_trades)
    w_exp = (sum_pnl / total_alloc * 100.0) if total_alloc > 1e-12 else 0.0
    avg_weight = (sum(t["weight"] for t in all_trades) / n_tr * 100.0) if n_tr > 0 else 0.0
    avg_hold_pct = sum(coin_results[c]["hold_pct"] for c in coins) / n_coins
    avg_inv_pct = sum(inv_ratios) / len(inv_ratios) if inv_ratios else 0.0

    # LOO (Leave-One-Out): 코인 1개 제외 시 포트폴리오 순수익률 최솟값
    loo_rets = {}
    for drop_c in coins:
        rem = [c for c in coins if c != drop_c]
        rem_eq = sum(coin_results[c]["final_eq"] for c in rem) / len(rem)
        loo_rets[drop_c] = (rem_eq - 1.0) * 100.0
    min_loo_ret = min(loo_rets.values())
    min_loo_coin = min(loo_rets, key=loo_rets.get)

    # 청산 사유 분해
    reason_stats = defaultdict(lambda: {"cnt": 0, "pnl": 0.0})
    for t in all_trades:
        r = t["reason"]
        reason_stats[r]["cnt"] += 1
        reason_stats[r]["pnl"] += t["pnl"]

    return {
        "arm": arm["name"],
        "ret": total_ret,
        "mdd": mdd,
        "sharpe": sharpe,
        "pf": pf,
        "n_tr": n_tr,
        "win_rate": win_rate,
        "unw_exp": unw_exp,
        "w_exp": w_exp,
        "gross_win": gross_win,
        "gross_loss": gross_loss,
        "sum_pnl": sum_pnl,
        "acct_diff": acct_diff,
        "avg_weight": avg_weight,
        "avg_inv_pct": avg_inv_pct,
        "avg_hold_pct": avg_hold_pct,
        "min_present": min(present_counts),
        "last_present": present_counts[-1],
        "min_loo_ret": min_loo_ret,
        "min_loo_coin": min_loo_coin,
        "loo_rets": loo_rets,
        "reason_stats": reason_stats,
        "coin_results": coin_results,
        "all_trades": all_trades,
    }

def run_group(label, coins):
    print(f"========================================================================")
    print(f"  [{label}] 고정 {len(coins)}코인 4군 절제 + 0.60% 비용 스트레스")
    print(f"========================================================================")
    res = {}
    for arm in ARMS:
        res[arm["name"]] = evaluate_portfolio(coins, arm)

    base = res["FULL"]

    # 1) 종합 성과표
    hdr = f"{'실험군':<9} | {'순수익':>7} | {'Δ수익':>7} | {'MDD':>7} | {'ΔMDD':>6} | {'Sharpe':>6} | {'NetPF':>5} | {'거래':>4} | {'승률':>5} | {'비중E':>6} | {'가중E':>6} | {'LOO최소':>7} | {'회계오차':>8}"
    print(hdr)
    print("-" * len(hdr))
    for arm in ARMS:
        r = res[arm["name"]]
        d_ret = r["ret"] - base["ret"]
        d_mdd = r["mdd"] - base["mdd"]
        print(
            f"{r['arm']:<9} | {r['ret']:+6.2f}% | {d_ret:+6.2f}% | {r['mdd']:6.2f}% | {d_mdd:+5.2f}% | "
            f"{r['sharpe']:6.2f} | {r['pf']:5.2f} | {r['n_tr']:4d} | {r['win_rate']:4.1f}% | "
            f"{r['unw_exp']:+5.2f}% | {r['w_exp']:+5.2f}% | {r['min_loo_ret']:+6.2f}% | {r['acct_diff']:.2e}"
        )
    print()

    # 2) 자본·노출·회계 대사 검증
    print(f"--- [{label}] 자본 투입·노출 및 회계/신호 정합성 검증 ---")
    for arm in ARMS:
        r = res[arm["name"]]
        print(
            f"  {r['arm']:<9}: 총이익={r['gross_win']:+.4f}, 총손실=-{r['gross_loss']:.4f}, Σpnl={r['sum_pnl']:+.4f}, "
            f"평균진입비중={r['avg_weight']:.1f}%, 실투자자본비중={r['avg_inv_pct']:.1f}%, 보유일비중={r['avg_hold_pct']:.1f}%, "
            f"일별최소포함코인={r['min_present']}/{len(coins)}, 최종일포함={r['last_present']}/{len(coins)}"
        )

    # FULL vs NO_VT 체결 날짜·건수 일치 검증
    sig_full = [(t["coin"], t["entry_d"], t["exit_d"], t["reason"]) for t in res["FULL"]["all_trades"]]
    sig_novt = [(t["coin"], t["entry_d"], t["exit_d"], t["reason"]) for t in res["NO_VT"]["all_trades"]]
    parity_ok = (sig_full == sig_novt)
    print(f"  [검증] FULL vs NO_VT 체결 일자·사유 완전 일치: {'PASS' if parity_ok else 'MISMATCH'} (FULL={len(sig_full)}건, NO_VT={len(sig_novt)}건)")
    print()

    # 3) 청산 사유 분해
    print(f"--- [{label}] 청산 사유별 건수 및 합산 손익 (초기 코인자본=1.0 단위) ---")
    reasons = ["SMA20", "BTC_GATE", "BOTH", "END_FORCE"]
    rhdr = f"{'실험군':<9} | " + " | ".join(f"{rn:>18}" for rn in reasons)
    print(rhdr)
    print("-" * len(rhdr))
    for arm in ARMS[:4]:
        r = res[arm["name"]]
        cells = []
        for rn in reasons:
            st = r["reason_stats"][rn]
            pct = (st["cnt"] / r["n_tr"] * 100.0) if r["n_tr"] > 0 else 0.0
            cells.append(f"{st['cnt']:3d}({pct:4.1f}%) {st['pnl']:+6.3f}")
        print(f"{r['arm']:<9} | " + " | ".join(f"{c:>18}" for c in cells))
    print()

    # 4) 코인별 상세표 (FULL 기준)
    print(f"--- [{label}] 코인별 커버리지·성과·기여도·LOO (FULL 기준) ---")
    chdr = f"{'코인':<10} | {'마지막유효일':<10} | {'D1수':>4} | {'결측일':>6} | {'H1수':>6} | {'거래':>4} | {'평균비중':>7} | {'코인수익':>8} | {'포트기여':>8} | {'제외시LOO':>8}"
    print(chdr)
    print("-" * len(chdr))
    for c in coins:
        cr = base["coin_results"][c]
        d1_cnt = len(cr["daily_eq"])
        miss_d = CALENDAR_DAY_COUNT - d1_cnt
        c_ret = (cr["final_eq"] - 1.0) * 100.0
        contrib = (cr["final_eq"] - 1.0) / len(coins) * 100.0
        n_ct = len(cr["trades"])
        avg_w = (sum(t["weight"] for t in cr["trades"]) / n_ct * 100.0) if n_ct > 0 else 0.0
        loo_r = base["loo_rets"][c]
        print(
            f"{c:<10} | {cr['last_date']:<10} | {d1_cnt:4d} | {miss_d:6d} | {h1_sum_by_coin[c]:6d} | "
            f"{n_ct:4d} | {avg_w:6.1f}% | {c_ret:+7.2f}% | {contrib:+7.2f}% | {loo_r:+7.2f}%"
        )
    print()
    return res

in_res = run_group("IN-UNIVERSE", in_coins)
out_res = run_group("OUT-OF-UNIVERSE", out_coins)

# 5) 사전 등록 승격 기준 자동 판정
in_f = in_res["FULL"]
out_f = out_res["FULL"]
out_060 = out_res["FULL_060"]

print("========================================================================")
print("  사전 등록 승격 기준 최종 자동 판정 (FULL 기준)")
print("========================================================================")
checks = [
    ("회계 정합성 (IN & OOU 오차 < 1e-9)", in_f["acct_diff"] < 1e-9 and out_f["acct_diff"] < 1e-9,
     f"IN={in_f['acct_diff']:.1e}, OOU={out_f['acct_diff']:.1e}"),
    ("IN 순수익률 > +10.0%", in_f["ret"] > 10.0, f"{in_f['ret']:+.2f}%"),
    ("IN Net PF >= 1.30", in_f["pf"] >= 1.30, f"{in_f['pf']:.2f}"),
    ("IN MDD >= -15.0%", in_f["mdd"] >= -15.0, f"{in_f['mdd']:.2f}%"),
    ("IN Sharpe >= 0.70", in_f["sharpe"] >= 0.70, f"{in_f['sharpe']:.2f}"),
    ("IN 거래수 >= 40건", in_f["n_tr"] >= 40, f"{in_f['n_tr']}건"),
    ("OOU 순수익률 > 0.0%", out_f["ret"] > 0.0, f"{out_f['ret']:+.2f}%"),
    ("OOU Net PF >= 1.15", out_f["pf"] >= 1.15, f"{out_f['pf']:.2f}"),
    ("OOU 0.60% 비용 스트레스 순수익률 > 0.0%", out_060["ret"] > 0.0, f"{out_060['ret']:+.2f}%"),
    ("OOU LOO(코인 1개 제외 최소) > 0.0%", out_f["min_loo_ret"] > 0.0, f"{out_f['min_loo_ret']:+.2f}% (제외:{out_f['min_loo_coin']})"),
]
all_pass = True
for name, ok, val in checks:
    status = "PASS" if ok else "FAIL"
    if not ok:
        all_pass = False
    print(f"  [{status}] {name:<42} => {val}")
print()
print(f"  >>> 최종 판정: {'백엔드 구현 착수 GO' if all_pass else '승격 보류 / REJECT (기준 미달)'}")
PY
'@

$tmpRemote = "/tmp/prestudy_d1_abl_$([guid]::NewGuid().ToString('N')).sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote

Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "D1 절제 실증 실행 실패 (exit=$($res.ExitCode))"
}

if ($SavePath -and $SavePath.Trim().Length -gt 0) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText((Resolve-Path -Path $parentDir).Path + "\" + (Split-Path -Leaf $SavePath), $res.Output, $utf8)
    Write-Host ""
    Write-Host "절제 실증 리포트 저장 완료: $SavePath" -ForegroundColor Green
}
