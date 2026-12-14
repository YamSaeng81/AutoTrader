<#
.SYNOPSIS
    운영 24/7 서버에서 H4_SQUEEZE_BREAKOUT 신규 알파 8코인 검증 착수 및 결과 리포트 스크립트

.DESCRIPTION
    -Mode start  : H4_SQUEEZE_BREAKOUT × 8코인 H1 (v6 기본 24h/SL5% + 선택적 무제한 0h) BT + WF 비동기 제출 (~2분 소요)
    -Mode report : 완료된 H4_SQUEEZE_BREAKOUT 결과를 기존 v6 대조군 및 F1+F2 최강 비교군과 나란히 비교 출력 (100% READ ONLY)
#>
[CmdletBinding()]
param(
    [ValidateSet("start", "report")]
    [string]$Mode = "start",
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$StartDate = "2024-12-01",
    [string]$EndDate = "2026-12-09",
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

if ($Mode -eq "start") {
    Write-Host "=== H4_SQUEEZE_BREAKOUT 8코인 H1 검증 배치 착수 (v6 24h + 72h 비교) ===" -ForegroundColor Cyan
    $remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
START_DATE="$StartDate"
END_DATE="$EndDate"
"@ + "`n" + @'
HEALTH=$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=$HEALTH | PROD_HEAD=$(git rev-parse --short HEAD)"

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
export TOKEN START_DATE END_DATE
python3 - <<'PY'
import json, os, sys, urllib.error, urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]
COINS_8 = ["KRW-BTC","KRW-ETH","KRW-SOL","KRW-XRP","KRW-DOGE","KRW-ADA","KRW-LINK","KRW-AVAX"]

COMMON_BT = {
    "coinPairs": COINS_8, "strategyTypes": ["H4_SQUEEZE_BREAKOUT"], "timeframe": "H1",
    "startDate": os.environ["START_DATE"], "endDate": os.environ["END_DATE"],
    "initialCapital": 10000000, "slippagePct": 0.1, "feePct": 0.05,
}
COMMON_WF = {**COMMON_BT, "inSampleRatio": 0.7, "windowCount": 5}

def api_post(path, payload):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"HTTP_ERROR {e.code} on {path}: {e.read().decode('utf-8','replace')[:400]}", file=sys.stderr)
        sys.exit(20)

for label, extra in [("v6 기본(24h/SL5%)", {}), ("보유 72h(H4 추세 확장)", {"maxHoldHours": 72})]:
    print(f"\n--- [H4_SQUEEZE_BREAKOUT / {label}] ---")
    bt = api_post("/api/v1/backtest/batch-async", {**COMMON_BT, **extra}).get("data", {})
    wf = api_post("/api/v1/backtest/walk-forward-batch-async", {**COMMON_WF, **extra}).get("data", {})
    print(f"  BT_JOB_ID={bt.get('jobId')} | total={bt.get('total')}")
    print(f"  WF_JOB_ID={wf.get('jobId')} | total={wf.get('total')}")
PY

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT id, job_type, status, timeframe, strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress
FROM backtest_job ORDER BY id DESC LIMIT 6;
COMMIT;
SQL
'@
    $res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath ("/tmp/h4_sq_start_" + [Guid]::NewGuid().ToString("N") + ".sh")
    Write-Output $res.Output
    if ($res.ExitCode -ne 0) { throw "착수 실패 (exit=$($res.ExitCode))" }
} else {
    $remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"
echo "========================================================================"
echo "  H4_SQUEEZE_BREAKOUT 8코인 검증 리포트 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/3] H4_SQUEEZE_BREAKOUT 군별 합산 요약 (BT + WF) ==='
WITH bt AS (
  SELECT DISTINCT ON (arm, r.coin_pair)
    CASE WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_H4_SQ_V6_24H'
         WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '72' THEN '2_H4_SQ_72H'
         ELSE 'OTHER' END AS arm,
    r.coin_pair, m.total_return_pct, m.profit_factor, m.expectancy_pct, m.mdd_pct, m.total_trades
  FROM backtest_run r JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false AND r.strategy_name = 'H4_SQUEEZE_BREAKOUT' AND r.timeframe = 'H1'
  ORDER BY arm, r.coin_pair, r.id DESC
)
SELECT arm, count(*) AS coins,
  count(*) FILTER (WHERE total_return_pct > 0) AS pos_coins,
  round(AVG(total_return_pct)::numeric, 2) AS avg_bt_ret,
  round(AVG(profit_factor)::numeric, 2) AS avg_bt_pf,
  round(AVG(expectancy_pct)::numeric, 3) AS avg_bt_exp,
  round(AVG(mdd_pct)::numeric, 2) AS avg_bt_mdd,
  SUM(total_trades) AS sum_bt_trades
FROM bt WHERE arm <> 'OTHER' GROUP BY arm ORDER BY arm;

WITH wf AS (
  SELECT DISTINCT ON (arm, r.coin_pair)
    CASE WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_H4_SQ_V6_24H'
         WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '72' THEN '2_H4_SQ_72H'
         ELSE 'OTHER' END AS arm,
    r.coin_pair,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.strategy_name = 'H4_SQUEEZE_BREAKOUT' AND r.timeframe = 'H1'
  ORDER BY arm, r.coin_pair, r.id DESC
)
SELECT arm, count(*) AS coins,
  count(*) FILTER (WHERE verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10) AS strict_pass,
  count(*) FILTER (WHERE verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5) AS gate_elig,
  round(AVG(oos_ret), 2) AS avg_oos_ret,
  round(AVG(oos_exp), 3) AS avg_oos_exp,
  SUM(oos_trades) AS sum_oos_trades
FROM wf WHERE arm <> 'OTHER' GROUP BY arm ORDER BY arm;

\echo ''
\echo '=== [2/3] 코인별 상세 (BT + WF OOS) ==='
WITH bt AS (
  SELECT DISTINCT ON (arm, r.coin_pair)
    CASE WHEN r.config_json->'_exitOverrides' IS NULL THEN 'V6_24H' ELSE 'HOLD_72H' END AS arm,
    r.coin_pair, m.total_return_pct AS bt_ret, m.profit_factor AS bt_pf, m.mdd_pct AS bt_mdd, m.total_trades AS bt_trades
  FROM backtest_run r JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false AND r.strategy_name = 'H4_SQUEEZE_BREAKOUT' AND r.timeframe = 'H1'
  ORDER BY arm, r.coin_pair, r.id DESC
),
wf AS (
  SELECT DISTINCT ON (arm, r.coin_pair)
    CASE WHEN r.config_json->'_exitOverrides' IS NULL THEN 'V6_24H' ELSE 'HOLD_72H' END AS arm,
    r.coin_pair, r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.strategy_name = 'H4_SQUEEZE_BREAKOUT' AND r.timeframe = 'H1'
  ORDER BY arm, r.coin_pair, r.id DESC
)
SELECT bt.coin_pair AS coin, bt.arm, round(bt.bt_ret::numeric, 2) AS bt_ret, round(bt.bt_pf::numeric, 2) AS bt_pf,
  round(bt.bt_mdd::numeric, 2) AS bt_mdd, bt.bt_trades, wf.verdict,
  round(wf.oos_ret, 2) AS oos_ret, round(wf.oos_pf, 2) AS oos_pf, round(wf.oos_exp, 3) AS oos_exp, wf.oos_trades
FROM bt LEFT JOIN wf ON bt.arm = wf.arm AND bt.coin_pair = wf.coin_pair
ORDER BY coin, bt.arm;

\echo ''
\echo '=== [3/3] 청산 사유 분해 (H4_SQUEEZE_BREAKOUT) ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.coin_pair)
    r.id AS run_id,
    CASE WHEN r.config_json->'_exitOverrides' IS NULL THEN 'V6_24H' ELSE 'HOLD_72H' END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.strategy_name = 'H4_SQUEEZE_BREAKOUT' AND r.timeframe = 'H1'
  ORDER BY arm, r.coin_pair, r.id DESC
),
exits AS (
  SELECT lr.arm, COALESCE(t.pnl, 0) AS net_pnl,
    CASE WHEN t.signal_reason LIKE '시간 초과 청산%' THEN 'TIME_STOP'
         WHEN t.signal_reason LIKE '%손절%' THEN 'STOP_LOSS'
         WHEN t.signal_reason LIKE '%익절%' THEN 'TAKE_PROFIT'
         ELSE 'OTHER' END AS exit_type
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE t.side = 'SELL'
)
SELECT arm, exit_type, count(*) AS trades,
  round(100.0 * count(*) / SUM(count(*)) OVER (PARTITION BY arm), 1) AS share_pct,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(SUM(net_pnl)::numeric, 0) AS sum_pnl_krw
FROM exits GROUP BY arm, exit_type ORDER BY arm, trades DESC;

COMMIT;
SQL
'@
    $res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath ("/tmp/h4_sq_rep_" + [Guid]::NewGuid().ToString("N") + ".sh")
    Write-Output $res.Output
    if ($res.ExitCode -ne 0) { throw "리포트 실패 (exit=$($res.ExitCode))" }
    if ($SavePath) {
        $parentDir = Split-Path -Parent $SavePath
        if ($parentDir -and -not (Test-Path $parentDir)) { New-Item -ItemType Directory -Path $parentDir -Force | Out-Null }
        [System.IO.File]::WriteAllText($SavePath, $res.Output, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "리포트 저장 완료: $SavePath" -ForegroundColor Green
    }
}
