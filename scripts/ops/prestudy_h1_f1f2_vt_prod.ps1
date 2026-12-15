<#
.SYNOPSIS
    H1 추세 4전략 + F1+F2(3.0%) 체결 원장에 역변동성 포지션 사이징(VT) 결합 사전 실증 (100% READ ONLY)

.DESCRIPTION
    운영 DB에 이미 저장된 H1 F1+F2(3.0%) 백테스트 런(IN 8코인×4전략=32조합, OOU 8코인×4전략=32조합)의
    실제 BUY-SELL 체결 원장과 진입 직전 마감 H1 캔들(Look-ahead Zero, 168시간=7일 실현 변동성)을
    READ ONLY로 조회해, 기존 고정 비중(BASE 100% 스케일) 대비 역변동성 타게팅(VT 1.5% / 2.0% / 2.5%)의
    수익률·MDD·Calmar(수익/MDD)·합산 Net PF·가중 기대값 변화를 10초 내로 검증한다.

.EXAMPLE
    .\scripts\ops\prestudy_h1_f1f2_vt_prod.ps1 -SavePath .\docs\evidence\h1-f1f2-vt-prestudy-20261215.txt
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ControlSinceKst = "2026-12-14 00:00:00",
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

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
CONTROL_SINCE="$ControlSinceKst"
"@ + "`n" + @'

echo "========================================================================"
echo "  H1 추세 4전략 + F1+F2(3.0%) × 역변동성 사이징(VT) 사전 실증 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

TMP_TRADES=$(mktemp /tmp/h1_vt_trades_XXXXXX.csv)
TMP_CANDLES=$(mktemp /tmp/h1_vt_candles_XXXXXX.csv)
trap 'rm -f "$TMP_TRADES" "$TMP_CANDLES"' EXIT

# 1) F1+F2(3.0%) 최신 H1 백테스트 BUY-SELL 체결 페어 추출 (IN 8코인 + OOU 코인)
docker compose -f docker-compose.prod.yml exec -T db psql -q -U trader -d crypto_auto_trader \
  -v ON_ERROR_STOP=1 -v control_since="$CONTROL_SINCE" <<'SQL' > "$TMP_TRADES"
BEGIN TRANSACTION READ ONLY;
COPY (
WITH in_univ AS (
    SELECT unnest(ARRAY[
        'KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP',
        'KRW-ADA','KRW-DOGE','KRW-LINK','KRW-AVAX'
    ]) AS coin_pair
),
latest_runs AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
        r.id AS run_id,
        r.strategy_name,
        r.coin_pair,
        CASE WHEN r.coin_pair IN (SELECT coin_pair FROM in_univ) THEN 'IN' ELSE 'OUT' END AS grp
    FROM backtest_run r
    WHERE r.is_walk_forward = false
      AND r.timeframe = 'H1'
      AND r.exit_rules_version = 6
      AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
      AND (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
      AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0')
      AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
    ORDER BY r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
    SELECT
        lr.grp,
        lr.run_id,
        lr.strategy_name,
        lr.coin_pair,
        t.id AS trade_id,
        t.side,
        t.executed_at,
        t.price,
        t.quantity,
        COALESCE(t.pnl, 0) AS net_pnl,
        LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
        LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_at,
        LAG(t.price) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_price,
        LAG(t.quantity) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_qty
    FROM backtest_trade t
    JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
)
SELECT
    grp,
    run_id,
    strategy_name,
    coin_pair,
    to_char(entry_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS entry_utc,
    to_char(executed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS exit_utc,
    round((entry_price * entry_qty)::numeric, 4) AS entry_notional,
    round(net_pnl::numeric, 4) AS net_pnl
FROM ordered
WHERE side = 'SELL' AND prev_side = 'BUY' AND (entry_price * entry_qty) > 0
ORDER BY grp, strategy_name, coin_pair, entry_at
) TO STDOUT WITH CSV HEADER;
COMMIT;
SQL

# 2) 대상 코인 H1 종가 추출 (진입 직전 마감 168시간 실현 변동성 계산용)
docker compose -f docker-compose.prod.yml exec -T db psql -q -U trader -d crypto_auto_trader \
  -v ON_ERROR_STOP=1 -v control_since="$CONTROL_SINCE" <<'SQL' > "$TMP_CANDLES"
BEGIN TRANSACTION READ ONLY;
COPY (
WITH target_coins AS (
    SELECT DISTINCT r.coin_pair
    FROM backtest_run r
    WHERE r.is_walk_forward = false
      AND r.timeframe = 'H1'
      AND r.exit_rules_version = 6
      AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
      AND (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
      AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0')
      AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
)
SELECT
    c.coin_pair,
    to_char(c.time AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS ts_utc,
    c.close
FROM candle_data c
JOIN target_coins t ON t.coin_pair = c.coin_pair
WHERE c.timeframe = 'H1'
  AND c.time >= TIMESTAMPTZ '2024-11-15 00:00:00+00'
  AND c.time <  TIMESTAMPTZ '2026-12-10 00:00:00+00'
ORDER BY c.coin_pair, c.time
) TO STDOUT WITH CSV HEADER;
COMMIT;
SQL

python3 - "$TMP_TRADES" "$TMP_CANDLES" <<'PY'
import bisect
import csv
import math
import sys
from collections import defaultdict

trades_path, candles_path = sys.argv[1], sys.argv[2]

# 1) H1 캔들 로드 및 마감봉 기준 168시간(7일) 일환산 실현변동성 사전 계산
ts_by_coin = defaultdict(list)
vol7d_by_coin = defaultdict(list)  # index i = i번 봉 마감 시점 직전 168개 H1 수익률 표준편차 * sqrt(24)

raw_c = defaultdict(list)
with open(candles_path, "r", encoding="utf-8") as f:
    lines = [ln for ln in f if ln.strip() and not ln.startswith("BEGIN") and not ln.startswith("COMMIT")]
    for row in csv.DictReader(lines):
        if not row or not row.get("coin_pair"):
            continue
        raw_c[row["coin_pair"]].append((row["ts_utc"], float(row["close"])))

for coin, seq in raw_c.items():
    n = len(seq)
    rets = [0.0] * n
    for i in range(1, n):
        pc = seq[i - 1][1]
        rets[i] = (seq[i][1] / pc - 1.0) if pc > 0 else 0.0
    # Rolling sum & sum_sq over 168 bars
    W = 168
    s = 0.0
    s2 = 0.0
    for i in range(n):
        r = rets[i]
        s += r
        s2 += r * r
        if i >= W:
            old = rets[i - W]
            s -= old
            s2 -= old * old
        ts_by_coin[coin].append(seq[i][0])
        if i >= W:
            mu = s / W
            var = max(0.0, (s2 - W * mu * mu) / (W - 1))
            vol7d_by_coin[coin].append(math.sqrt(var) * math.sqrt(24.0))
        else:
            vol7d_by_coin[coin].append(None)

def lookup_vol7d_before(coin, entry_utc):
    # Look-ahead Zero: entry_utc보다 엄격히 이전(< entry_utc)에 시작한 마지막 마감 H1 봉 사용
    # (H1 봉은 open_time + 1h에 마감되므로 entry_utc 시점에 확실히 마감된 봉은 ts < entry_utc의 직전 봉)
    ts_list = ts_by_coin.get(coin)
    if not ts_list:
        return None
    idx = bisect.bisect_left(ts_list, entry_utc) - 1
    if idx < 0:
        return None
    return vol7d_by_coin[coin][idx]

# 2) 체결 로드
runs_by_grp = defaultdict(lambda: defaultdict(list))
with open(trades_path, "r", encoding="utf-8") as f:
    lines = [ln for ln in f if ln.strip() and not ln.startswith("BEGIN") and not ln.startswith("COMMIT")]
    for row in csv.DictReader(lines):
        if not row or row.get("grp") not in ("IN", "OUT"):
            continue
        notional = float(row["entry_notional"])
        pnl = float(row["net_pnl"])
        r_net = pnl / notional if notional > 0 else 0.0
        vol7d = lookup_vol7d_before(row["coin_pair"], row["entry_utc"])
        key = (row["strategy_name"], row["coin_pair"])
        runs_by_grp[row["grp"]][key].append({
            "entry_utc": row["entry_utc"],
            "exit_utc": row["exit_utc"],
            "r_net": r_net,
            "vol7d": vol7d,
        })

BASE_INVEST_RATIO = 0.80  # 백테스트 기본 투자 비중 80%
ARMS = [
    ("BASE_80%", None),
    ("VT_1.5%",  0.015),
    ("VT_2.0%",  0.020),
    ("VT_2.5%",  0.025),
    ("VT_3.0%",  0.030),
]

def eval_group(grp_label, grp_key):
    combos = runs_by_grp.get(grp_key, {})
    n_combos = len(combos)
    total_trades = sum(len(v) for v in combos.values())
    print(f"========================================================================")
    print(f"  [{grp_label}] F1+F2(3.0%) {n_combos}조합 ({total_trades}건 체결) × 역변동성 사이징 비교")
    print(f"========================================================================")
    if n_combos == 0:
        print("  (해당 구간 F1+F2 3.0% 백테스트 체결 데이터 없음)")
        print()
        return

    hdr = f"{'사이징군':<10} | {'평균수익':>8} | {'평균MDD':>8} | {'Calmar':>6} | {'합산PF':>6} | {'가중E':>7} | {'흑자조합':>8} | {'평균비중':>7} | {'변동성캡%':>8}"
    print(hdr)
    print("-" * len(hdr))

    for arm_name, vt_target in ARMS:
        combo_rets = []
        combo_mdds = []
        pos_cnt = 0
        gross_win = 0.0
        gross_loss = 0.0
        total_alloc = 0.0
        total_pnl = 0.0
        weights = []
        capped_cnt = 0

        for (strat, coin), trs in combos.items():
            eq = 1.0
            peak = 1.0
            mdd = 0.0
            for t in trs:
                scale = 1.0
                if vt_target is not None and t["vol7d"] is not None and t["vol7d"] > 1e-6:
                    raw_scale = vt_target / t["vol7d"]
                    if raw_scale < 1.0:
                        capped_cnt += 1
                    scale = min(1.0, raw_scale)
                w = BASE_INVEST_RATIO * scale
                alloc = eq * w
                pnl = alloc * t["r_net"]
                eq += pnl
                if eq > peak:
                    peak = eq
                dd = (eq / peak - 1.0) * 100.0
                if dd < mdd:
                    mdd = dd
                weights.append(w * 100.0)
                total_alloc += alloc
                total_pnl += pnl
                if pnl > 0:
                    gross_win += pnl
                else:
                    gross_loss += abs(pnl)
            ret = (eq - 1.0) * 100.0
            combo_rets.append(ret)
            combo_mdds.append(mdd)
            if ret > 0:
                pos_cnt += 1

        avg_ret = sum(combo_rets) / n_combos
        avg_mdd = sum(combo_mdds) / n_combos
        calmar = (avg_ret / abs(avg_mdd)) if abs(avg_mdd) > 1e-9 else 0.0
        pf = (gross_win / gross_loss) if gross_loss > 1e-12 else 0.0
        w_exp = (total_pnl / total_alloc * 100.0) if total_alloc > 1e-12 else 0.0
        avg_w = sum(weights) / len(weights) if weights else 0.0
        cap_pct = (capped_cnt / len(weights) * 100.0) if weights else 0.0

        print(
            f"{arm_name:<10} | {avg_ret:+7.2f}% | {avg_mdd:7.2f}% | {calmar:6.2f} | {pf:6.2f} | "
            f"{w_exp:+6.3f}% | {pos_cnt:2d}/{n_combos:<5d} | {avg_w:6.1f}% | {cap_pct:7.1f}%"
        )
    print()

eval_group("IN-UNIVERSE (기존 8코인 × 4전략)", "IN")
eval_group("OUT-OF-UNIVERSE (미열람 8코인 × 4전략)", "OUT")

print("=== 해석 기준 ===")
print("  - Calmar(평균수익/|평균MDD|)과 합산 Net PF가 BASE 대비 동시 개선(IN+OOU)되면 4엔진 옵트인 VT 구현 후보.")
print("  - 단, 이 실증은 기존 F1+F2 체결 원장에 포지션 크기만 가중한 1차 사전 검증(Look-ahead Zero)임.")
PY
'@

$tmpRemote = "/tmp/prestudy_h1_vt_$([guid]::NewGuid().ToString('N')).sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote

Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "H1 F1+F2 VT 사전 실증 실행 실패 (exit=$($res.ExitCode))"
}

if ($SavePath -and $SavePath.Trim().Length -gt 0) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText((Resolve-Path -Path $parentDir).Path + "\" + (Split-Path -Leaf $SavePath), $res.Output, $utf8)
    Write-Host ""
    Write-Host "H1 F1+F2 VT 사전 실증 리포트 저장 완료: $SavePath" -ForegroundColor Green
}
