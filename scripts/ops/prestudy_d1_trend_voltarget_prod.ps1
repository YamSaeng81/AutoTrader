<#
.SYNOPSIS
    신규 알파 가설 2종(D1 듀얼 모멘텀+변동성 타게팅 / D1 돈치안 터틀+ATR 청산) 초고속 사전 실증 (100% READ ONLY)

.DESCRIPTION
    운영 DB candle_data(H1)에서 2024-10-01 ~ 2026-12-09 구간을 UTC 일봉(D1)으로 집계(READ ONLY)한 뒤,
    Look-ahead Zero(t일 마감 신호 -> t+1일 시가 체결, 편도 0.15% / 왕복 0.30% 비용) 조건으로
    기존 8코인(In-Universe)과 미열람 8코인(Out-of-Universe)에 대해 6개 군을 동시 비교한다.
      - BH_EW: 8코인 동일비중 Buy & Hold
      - D1_SMA20_BASE: 기존 DAILY_SMA20 (종가 > SMA20, 비중 100%)
      - D1_DUAL_MOM_VT: 듀얼 모멘텀(SMA20 + 20d>0 + BTC>SMA20) + 1.5% 일변동성 타게팅
      - D1_DUAL_MOM_SLOW_VT: 중기 듀얼 모멘텀(SMA50/20 + BTC>SMA50) + 1.5% 일변동성 타게팅
      - D1_TURTLE_20_10: 돈치안 20일 고가 돌파 / 10일 저가 이탈(또는 2*ATR 손절) + BTC>SMA20 + VT
      - D1_TURTLE_20_ATR2: 돈치안 20일 고가 돌파 / 샹들리에 2*ATR 트레일링 청산 + BTC>SMA20 + VT

.EXAMPLE
    .\scripts\ops\prestudy_d1_trend_voltarget_prod.ps1 -SavePath .\docs\evidence\d1-trend-voltarget-prestudy-20261215.txt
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
echo "  신규 알파 사전 실증: D1 듀얼 모멘텀+변동성타게팅 & 돈치안 터틀 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  평가 구간: 2024-12-01 ~ 2026-12-09 (워밍업 2024-10-01~, 왕복 비용 0.30%)"
echo "========================================================================"

TMP_CSV=$(mktemp /tmp/d1_prestudy_XXXXXX.csv)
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

csv_path = sys.argv[1]
EVAL_START = "2024-12-01"
EVAL_END = "2026-12-09"
ONE_WAY_COST = 0.0015  # 0.05% fee + 0.10% slippage (왕복 0.30%)
TARGET_DAILY_VOL = 0.015

# 1) Load daily bars
bars_by_coin = defaultdict(list)
grp_by_coin = {}
with open(csv_path, "r", encoding="utf-8") as f:
    lines = [ln for ln in f if ln.strip() and not ln.startswith("BEGIN") and not ln.startswith("COMMIT")]
    reader = csv.DictReader(lines)
    for row in reader:
        if not row or row.get("grp") not in ("IN", "OUT"):
            continue
        c = row["coin_pair"]
        grp_by_coin[c] = row["grp"]
        bars_by_coin[c].append({
            "d": row["d_utc"],
            "o": float(row["open"]),
            "h": float(row["high"]),
            "l": float(row["low"]),
            "c": float(row["close"]),
            "v": float(row["volume"]),
        })

in_coins = sorted([c for c, g in grp_by_coin.items() if g == "IN"])
out_coins = sorted([c for c, g in grp_by_coin.items() if g == "OUT"])
print(f"In-Universe  ({len(in_coins)}): {', '.join(in_coins)}")
print(f"Out-Universe ({len(out_coins)}): {', '.join(out_coins)}")
print()

# 2) Build indicators per coin (Strictly closed up to index i)
def build_indicators(bars):
    n = len(bars)
    ind = [{} for _ in range(n)]
    rets = [0.0] * n
    trs = [0.0] * n
    for i in range(n):
        c = bars[i]["c"]
        h = bars[i]["h"]
        l = bars[i]["l"]
        if i > 0:
            pc = bars[i - 1]["c"]
            rets[i] = (c / pc - 1.0) if pc > 0 else 0.0
            trs[i] = max(h - l, abs(h - pc), abs(l - pc))
        else:
            trs[i] = h - l

        sma20 = sum(bars[j]["c"] for j in range(i - 19, i + 1)) / 20.0 if i >= 19 else None
        sma50 = sum(bars[j]["c"] for j in range(i - 49, i + 1)) / 50.0 if i >= 49 else None
        ret20 = (c / bars[i - 20]["c"] - 1.0) if i >= 20 and bars[i - 20]["c"] > 0 else None
        atr14 = sum(trs[j] for j in range(i - 13, i + 1)) / 14.0 if i >= 14 else None

        # 20일 실현 일변동성 (표준편차)
        vol20 = None
        if i >= 20:
            window = rets[i - 19:i + 1]
            mean = sum(window) / 20.0
            var = sum((x - mean) ** 2 for x in window) / 19.0
            vol20 = math.sqrt(var)

        # Donchian: 직전 20일 고가(신호봉 제외), 직전 10일 저가(신호봉 제외)
        dc_high20 = max(bars[j]["h"] for j in range(i - 20, i)) if i >= 20 else None
        dc_low10 = min(bars[j]["l"] for j in range(i - 10, i)) if i >= 10 else None

        ind[i] = {
            "d": bars[i]["d"],
            "o": bars[i]["o"],
            "c": c,
            "sma20": sma20,
            "sma50": sma50,
            "ret20": ret20,
            "atr14": atr14,
            "vol20": vol20,
            "dc_high20": dc_high20,
            "dc_low10": dc_low10,
        }
    return ind

ind_by_coin = {c: build_indicators(bars) for c, bars in bars_by_coin.items()}
btc_by_date = {row["d"]: row for row in ind_by_coin["KRW-BTC"]}

STRATEGIES = [
    "BH_EW",
    "D1_SMA20_BASE",
    "D1_DUAL_MOM_VT",
    "D1_DUAL_MOM_SLOW_VT",
    "D1_TURTLE_20_10",
    "D1_TURTLE_20_ATR2",
]

def simulate_coin(coin, strat_name):
    ind = ind_by_coin[coin]
    n = len(ind)
    cash = 1.0
    qty = 0.0
    entry_price = 0.0
    entry_atr = 0.0
    highest_close = 0.0
    trades = []
    daily_eq = {}
    in_pos = False
    exposure_days = 0
    eval_days = 0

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
        if in_pos:
            exposure_days += 1
            if cur["c"] > highest_close:
                highest_close = cur["c"]

        # Mark-to-market at cur close
        eq = cash + qty * cur["c"]
        daily_eq[d_cur] = eq

        # Buy & Hold special case
        if strat_name == "BH_EW":
            if not in_pos:
                buy_px = nxt["o"] * (1.0 + ONE_WAY_COST)
                qty = cash / buy_px
                cash = 0.0
                entry_price = buy_px
                in_pos = True
            continue

        btc = btc_by_date.get(d_cur)
        btc_ok20 = (btc is not None and btc["sma20"] is not None and btc["c"] > btc["sma20"])
        btc_ok50 = (btc is not None and btc["sma50"] is not None and btc["c"] > btc["sma50"])

        want_buy = False
        want_sell = False
        use_vt = (strat_name != "D1_SMA20_BASE")

        if strat_name == "D1_SMA20_BASE":
            if cur["sma20"] is not None:
                if not in_pos and cur["c"] > cur["sma20"]:
                    want_buy = True
                elif in_pos and cur["c"] <= cur["sma20"]:
                    want_sell = True

        elif strat_name == "D1_DUAL_MOM_VT":
            if cur["sma20"] is not None and cur["ret20"] is not None:
                if not in_pos and cur["c"] > cur["sma20"] and cur["ret20"] > 0.0 and btc_ok20:
                    want_buy = True
                elif in_pos and (cur["c"] < cur["sma20"] or not btc_ok20):
                    want_sell = True

        elif strat_name == "D1_DUAL_MOM_SLOW_VT":
            if cur["sma20"] is not None and cur["sma50"] is not None:
                if not in_pos and cur["c"] > cur["sma50"] and cur["sma20"] > cur["sma50"] and btc_ok50:
                    want_buy = True
                elif in_pos and (cur["c"] < cur["sma20"] or not btc_ok50):
                    want_sell = True

        elif strat_name == "D1_TURTLE_20_10":
            if cur["dc_high20"] is not None and cur["dc_low10"] is not None and cur["atr14"] is not None:
                if not in_pos and cur["c"] > cur["dc_high20"] and btc_ok20:
                    want_buy = True
                elif in_pos and (cur["c"] < cur["dc_low10"] or cur["c"] < entry_price - 2.0 * entry_atr):
                    want_sell = True

        elif strat_name == "D1_TURTLE_20_ATR2":
            if cur["dc_high20"] is not None and cur["atr14"] is not None:
                if not in_pos and cur["c"] > cur["dc_high20"] and btc_ok20:
                    want_buy = True
                elif in_pos and cur["c"] < highest_close - 2.0 * cur["atr14"]:
                    want_sell = True

        # Execute at next bar open (Look-ahead Zero)
        if want_buy and not in_pos and d_nxt <= EVAL_END:
            weight = 1.0
            if use_vt and cur["vol20"] is not None and cur["vol20"] > 1e-6:
                weight = min(1.0, TARGET_DAILY_VOL / cur["vol20"])
            alloc = cash * weight
            buy_px = nxt["o"] * (1.0 + ONE_WAY_COST)
            qty = alloc / buy_px
            cash -= alloc
            entry_price = buy_px
            entry_atr = cur["atr14"] if cur["atr14"] is not None else 0.0
            highest_close = nxt["o"]
            in_pos = True

        elif want_sell and in_pos and d_nxt <= EVAL_END:
            sell_px = nxt["o"] * (1.0 - ONE_WAY_COST)
            proceeds = qty * sell_px
            cost_basis = qty * entry_price
            pnl = proceeds - cost_basis
            ret_pct = (sell_px / entry_price - 1.0) * 100.0
            trades.append({"pnl": pnl, "ret_pct": ret_pct, "exit_d": d_nxt})
            cash += proceeds
            qty = 0.0
            in_pos = False

    # Final mark-to-market on EVAL_END
    last_bar = None
    for row in ind:
        if row["d"] <= EVAL_END:
            last_bar = row
    if last_bar is not None:
        if in_pos and strat_name != "BH_EW":
            sell_px = last_bar["c"] * (1.0 - ONE_WAY_COST)
            proceeds = qty * sell_px
            cost_basis = qty * entry_price
            trades.append({"pnl": proceeds - cost_basis, "ret_pct": (sell_px / entry_price - 1.0) * 100.0, "exit_d": last_bar["d"]})
            cash += proceeds
            qty = 0.0
            in_pos = False
        daily_eq[last_bar["d"]] = cash + qty * last_bar["c"]

    return daily_eq, trades, (exposure_days / eval_days * 100.0 if eval_days > 0 else 0.0)

def summarize_group(label, coins):
    print(f"=== [{label}] {len(coins)}코인 동일비중 포트폴리오 성과 (2024-12-01 ~ 2026-12-09) ===")
    header = f"{'전략군':<20} | {'순수익률':>8} | {'MDD':>7} | {'Sharpe':>6} | {'NetPF':>6} | {'거래수':>6} | {'승률':>6} | {'기대값':>7} | {'노출비중':>7}"
    print(header)
    print("-" * len(header))

    all_results = {}
    for strat in STRATEGIES:
        eq_maps = []
        all_trades = []
        exposures = []
        for c in coins:
            eq_map, trs, exp = simulate_coin(c, strat)
            eq_maps.append(eq_map)
            all_trades.extend(trs)
            exposures.append(exp)

        dates = sorted(set().union(*[m.keys() for m in eq_maps]))
        port_eq = []
        for d in dates:
            vals = [m[d] for m in eq_maps if d in m]
            if vals:
                port_eq.append((d, sum(vals) / len(vals)))

        total_ret = (port_eq[-1][1] - 1.0) * 100.0 if port_eq else 0.0
        peak = 1.0
        mdd = 0.0
        daily_rets = []
        for idx, (d, eq) in enumerate(port_eq):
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

        n_tr = len(all_trades)
        gross_win = sum(t["pnl"] for t in all_trades if t["pnl"] > 0)
        gross_loss = abs(sum(t["pnl"] for t in all_trades if t["pnl"] < 0))
        pf = (gross_win / gross_loss) if gross_loss > 1e-12 else (99.99 if gross_win > 0 else 0.0)
        win_rate = (sum(1 for t in all_trades if t["pnl"] > 0) / n_tr * 100.0) if n_tr > 0 else 0.0
        exp_pct = (sum(t["ret_pct"] for t in all_trades) / n_tr) if n_tr > 0 else 0.0
        avg_exp = sum(exposures) / len(exposures) if exposures else 0.0

        print(f"{strat:<20} | {total_ret:+7.2f}% | {mdd:6.2f}% | {sharpe:6.2f} | {pf:6.2f} | {n_tr:6d} | {win_rate:5.1f}% | {exp_pct:+6.2f}% | {avg_exp:6.1f}%")
        all_results[strat] = (port_eq, all_trades)
    print()

    # 분기별 수익률 점검 (주요 후보 4개)
    print(f"--- [{label}] 분기별 포트폴리오 수익률 (%) ---")
    cands = ["BH_EW", "D1_DUAL_MOM_VT", "D1_DUAL_MOM_SLOW_VT", "D1_TURTLE_20_10", "D1_TURTLE_20_ATR2"]
    q_eq = {s: {} for s in cands}
    all_qs = set()
    for s in cands:
        peq = all_results[s][0]
        by_q = defaultdict(list)
        for d, eq in peq:
            y, m = int(d[:4]), int(d[5:7])
            q = f"{y}-Q{(m - 1)//3 + 1}"
            by_q[q].append(eq)
            all_qs.add(q)
        prev_last = 1.0
        for q in sorted(by_q.keys()):
            last = by_q[q][-1]
            q_eq[s][q] = (last / prev_last - 1.0) * 100.0 if prev_last > 0 else 0.0
            prev_last = last

    q_header = f"{'분기':<8} | " + " | ".join(f"{s[:16]:>16}" for s in cands)
    print(q_header)
    print("-" * len(q_header))
    for q in sorted(all_qs):
        row = f"{q:<8} | " + " | ".join(f"{q_eq[s].get(q, 0.0):+15.2f}%" for s in cands)
        print(row)
    print()

summarize_group("IN-UNIVERSE (기존 8코인)", in_coins)
summarize_group("OUT-OF-UNIVERSE (미열람 유동성 상위 8코인)", out_coins)

print("=== 사전 등록 통과 기준 (백엔드 구현 착수 자격) ===")
print("  1) In-Universe 8코인: 순수익률 > +10%, Net PF >= 1.30, MDD >= -15%, Sharpe >= 0.70, 거래수 >= 40건")
print("  2) Out-of-Universe 8코인: 순수익률 > 0%, Net PF >= 1.15 동시 충족")
PY
'@

$tmpRemote = "/tmp/prestudy_d1_vt_$([guid]::NewGuid().ToString('N')).sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote

Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "D1 사전 실증 실행 실패 (exit=$($res.ExitCode))"
}

if ($SavePath -and $SavePath.Trim().Length -gt 0) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText((Resolve-Path -LiteralPath (Split-Path -Parent $SavePath)).Path + "\" + (Split-Path -Leaf $SavePath), $res.Output, $utf8)
    Write-Host ""
    Write-Host "사전 실증 리포트 저장 완료: $SavePath" -ForegroundColor Green
}
