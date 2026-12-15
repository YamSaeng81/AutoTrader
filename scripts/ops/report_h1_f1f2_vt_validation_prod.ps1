<#
.SYNOPSIS
    운영 24/7 H1 F1+F2(3.0%) × VolTarget(2.5% / 3.0%) 정식 검증 비교 리포트 (100% READ ONLY)

.DESCRIPTION
    기존 F1+F2(3.0%, VT OFF) 대조군과 신규 F1+F2(3.0%) + VT(2.5% / 3.0%, minScale=0.25)의
    In-Universe 8코인 및 Out-of-Universe 8코인 백테스트(거래 손익 합산 순 PF·평균 MDD·Calmar 포함)와
    Walk-Forward OOS 성과를 정량 비교한다.
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$SinceKst = "2026-12-14 08:20:00",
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
SINCE_KST="$SinceKst"
"@ + "`n" + @'

echo "========================================================================"
echo "  H1 F1+F2(3.0%) × VolTarget(2.5% / 3.0%) 정식 검증 리포트 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v since_kst="$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/4] 최근 배치 Job 상태 (최신 10건) ==='
SELECT id, job_type, status, timeframe, coin_pair, strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst,
  round(EXTRACT(EPOCH FROM (updated_at - created_at)) / 60.0, 1) AS elapsed_min
FROM backtest_job ORDER BY id DESC LIMIT 10;

\echo ''
\echo '=== [2/4] In-Universe 8코인 × 4전략: 전체 백테스트 비교 (거래 손익 합산 순 PF 포함) ==='
WITH bt_raw AS (
  SELECT r.id, r.strategy_name, r.coin_pair,
    CASE
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND r.config_json->'_exitOverrides'->'volTarget' IS NULL THEN '0_F1F2_VT_OFF'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 2.5 THEN '1_F1F2_VT_2.5'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 3.0 THEN '2_F1F2_VT_3.0'
      ELSE 'OTHER'
    END AS arm,
    m.total_return_pct, m.expectancy_pct, m.mdd_pct, m.sharpe_ratio, m.total_trades
  FROM backtest_run r JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
bt AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM bt_raw WHERE arm <> 'OTHER' ORDER BY arm, strategy_name, coin_pair, id DESC
),
tr AS (
  SELECT bt.arm,
    SUM(CASE WHEN t.pnl > 0 THEN t.pnl ELSE 0 END) AS gross_win,
    ABS(SUM(CASE WHEN t.pnl < 0 THEN t.pnl ELSE 0 END)) AS gross_loss,
    SUM(t.pnl) AS net_pnl
  FROM bt JOIN backtest_trade t ON t.backtest_run_id = bt.id AND t.side = 'SELL'
  GROUP BY bt.arm
)
SELECT bt.arm, count(*) AS combos,
  count(*) FILTER (WHERE bt.total_return_pct > 0) AS pos_combos,
  round(AVG(bt.total_return_pct)::numeric, 2) AS avg_bt_ret,
  round(AVG(bt.mdd_pct)::numeric, 2) AS avg_bt_mdd,
  round((AVG(bt.total_return_pct) / NULLIF(ABS(AVG(bt.mdd_pct)), 0))::numeric, 2) AS calmar,
  round((tr.gross_win / NULLIF(tr.gross_loss, 0))::numeric, 2) AS sum_net_pf,
  round(AVG(bt.expectancy_pct)::numeric, 3) AS avg_bt_exp,
  round(AVG(bt.sharpe_ratio)::numeric, 2) AS avg_sharpe,
  SUM(bt.total_trades) AS sum_trades,
  round(tr.net_pnl::numeric, 0) AS sum_net_pnl_krw
FROM bt LEFT JOIN tr ON tr.arm = bt.arm
GROUP BY bt.arm, tr.gross_win, tr.gross_loss, tr.net_pnl
ORDER BY bt.arm;

\echo ''
\echo '=== [3/4] In-Universe 8코인 × 4전략: Walk-Forward OOS 비교 ==='
WITH wf_raw AS (
  SELECT r.id, r.strategy_name, r.coin_pair,
    CASE
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND r.config_json->'_exitOverrides'->'volTarget' IS NULL THEN '0_F1F2_VT_OFF'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 2.5 THEN '1_F1F2_VT_2.5'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 3.0 THEN '2_F1F2_VT_3.0'
      ELSE 'OTHER'
    END AS arm,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'maxDrawdown')::numeric AS oos_mdd,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
wf AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM wf_raw WHERE arm <> 'OTHER' ORDER BY arm, strategy_name, coin_pair, id DESC
)
SELECT arm, count(*) AS combos,
  count(*) FILTER (WHERE verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10) AS strict_pass,
  count(*) FILTER (WHERE verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5) AS gate_elig,
  round(AVG(oos_ret), 2) AS avg_oos_ret,
  round(AVG(oos_mdd), 2) AS avg_oos_mdd,
  round(AVG(oos_exp), 3) AS avg_oos_exp,
  SUM(oos_trades) AS sum_oos_trades
FROM wf GROUP BY arm ORDER BY arm;

\echo ''
\echo '=== [4/4] Out-of-Universe 8코인 × 4전략: BT & WF OOS 비교 ==='
WITH oou_bt_raw AS (
  SELECT r.id, r.strategy_name, r.coin_pair,
    CASE
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND r.config_json->'_exitOverrides'->'volTarget' IS NULL THEN '0_F1F2_VT_OFF'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 2.5 THEN '1_F1F2_VT_2.5'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 3.0 THEN '2_F1F2_VT_3.0'
      ELSE 'OTHER'
    END AS arm,
    m.total_return_pct, m.expectancy_pct, m.mdd_pct, m.total_trades
  FROM backtest_run r JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair NOT IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
oou_bt AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM oou_bt_raw WHERE arm <> 'OTHER' ORDER BY arm, strategy_name, coin_pair, id DESC
),
oou_tr AS (
  SELECT oou_bt.arm,
    SUM(CASE WHEN t.pnl > 0 THEN t.pnl ELSE 0 END) AS gross_win,
    ABS(SUM(CASE WHEN t.pnl < 0 THEN t.pnl ELSE 0 END)) AS gross_loss
  FROM oou_bt JOIN backtest_trade t ON t.backtest_run_id = oou_bt.id AND t.side = 'SELL'
  GROUP BY oou_bt.arm
)
SELECT oou_bt.arm, count(*) AS combos,
  round(AVG(oou_bt.total_return_pct)::numeric, 2) AS avg_bt_ret,
  round(AVG(oou_bt.mdd_pct)::numeric, 2) AS avg_bt_mdd,
  round((oou_tr.gross_win / NULLIF(oou_tr.gross_loss, 0))::numeric, 2) AS sum_net_pf,
  round(AVG(oou_bt.expectancy_pct)::numeric, 3) AS avg_bt_exp,
  SUM(oou_bt.total_trades) AS sum_trades
FROM oou_bt LEFT JOIN oou_tr ON oou_tr.arm = oou_bt.arm
GROUP BY oou_bt.arm, oou_tr.gross_win, oou_tr.gross_loss
ORDER BY oou_bt.arm;

WITH oou_wf_raw AS (
  SELECT r.id, r.strategy_name, r.coin_pair,
    CASE
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND r.config_json->'_exitOverrides'->'volTarget' IS NULL THEN '0_F1F2_VT_OFF'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 2.5 THEN '1_F1F2_VT_2.5'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct')::numeric = 3.0
           AND (r.config_json->'_exitOverrides'->'volTarget'->>'targetDailyVolPct')::numeric = 3.0 THEN '2_F1F2_VT_3.0'
      ELSE 'OTHER'
    END AS arm,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'maxDrawdown')::numeric AS oos_mdd,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair NOT IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
oou_wf AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM oou_wf_raw WHERE arm <> 'OTHER' ORDER BY arm, strategy_name, coin_pair, id DESC
)
SELECT arm, count(*) AS combos,
  count(*) FILTER (WHERE verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10) AS strict_pass,
  count(*) FILTER (WHERE verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5) AS gate_elig,
  round(AVG(oos_ret), 2) AS avg_oos_ret,
  round(AVG(oos_mdd), 2) AS avg_oos_mdd,
  round(AVG(oos_exp), 3) AS avg_oos_exp,
  SUM(oos_trades) AS sum_oos_trades
FROM oou_wf GROUP BY arm ORDER BY arm;

COMMIT;
SQL
'@

$tmpRemote = "/tmp/report_h1_f1f2_vt_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "리포트 조회 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $parent = Split-Path -Parent $SavePath
    if ($parent -and -not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText((Join-Path (Get-Location) $SavePath), $res.Output, $utf8NoBom)
    Write-Host ""
    Write-Host "리포트 저장 완료: $SavePath" -ForegroundColor Green
}
