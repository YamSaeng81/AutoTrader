<#
.SYNOPSIS
    아침 08:00 종합 리포트 (100% READ ONLY):
    1) 야간 F1+F2 임계값 평원(2/3/4/5%) 비교
    2) 미열람 코인(Out-of-Universe) v6 대조군 vs F1+F2(3.0%) 비교
    3) 전향 모의투자 F1+F2 9세션(#607..615) 실시간 신호·필터 차단·체결 현황
    4) 운영 서버 헬스 · 백업 · 실거래(#216/#95) 야간 무사고 확인
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ControlSinceKst = "2026-12-14 08:20:00",
    [string]$OvernightSinceKst = "2026-12-14 16:20:00",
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
OVERNIGHT_SINCE="$OvernightSinceKst"
"@ + "`n" + @'

echo "========================================================================"
echo "  야간 F1+F2 평원 · 미열람 코인 · 전향 모의투자 아침 종합 리포트 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

echo ""
echo "=== [1/5] 운영 서버 헬스 · 백업 · 실거래(#216/#95) 야간 무사고 확인 ==="
curl -fsS http://127.0.0.1:8080/actuator/health; echo ""
docker compose -f docker-compose.prod.yml ps --format "table {{.Service}}\t{{.Status}}"
echo "--- db-backup 최근 완료 3건 ---"
docker compose -f docker-compose.prod.yml logs --tail=50 db-backup 2>&1 | grep "백업 완료" | tail -n 3 || true

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" -v overnight_since="$OVERNIGHT_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;

SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe, available_krw
  FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, COALESCE(current_coin_pair, '-'), timeframe, available_krw
  FROM dynamic_session WHERE status = 'RUNNING'
ORDER BY 1, 2;

SELECT
  (SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND status IN ('OPEN','CLOSING')) AS real_open_pos,
  (SELECT count(*) FROM "order" WHERE state IN ('PENDING','SUBMITTED','PARTIAL')) AS real_unresolved_ord;

\echo ''
\echo '=== [2/5] 야간 배치 Job 완료 현황 (#104~최신) ==='
SELECT id, job_type, status, timeframe, coin_pair, strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst,
  round(EXTRACT(EPOCH FROM (updated_at - created_at)) / 60.0, 1) AS elapsed_min
FROM backtest_job WHERE id >= 104 ORDER BY id DESC;

\echo ''
\echo '=== [3/5] F1+F2 임계값 평원(Plateau) 비교 — 기존 8코인 × 4전략 (CTRL vs 2% / 3% / 4% / 5%) ==='
WITH bt_raw AS (
  SELECT r.id, r.strategy_name, r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '0_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('2','2.0') THEN '1_F1_F2_2PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '2_F1_F2_3PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('4','4.0') THEN '3_F1_F2_4PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('5','5.0') THEN '4_F1_F2_5PCT'
      ELSE 'OTHER'
    END AS arm,
    m.total_return_pct, m.profit_factor, m.expectancy_pct, m.mdd_pct, m.total_trades
  FROM backtest_run r JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
),
bt AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM bt_raw WHERE arm <> 'OTHER' ORDER BY arm, strategy_name, coin_pair, id DESC
)
SELECT arm, count(*) AS combos,
  count(*) FILTER (WHERE total_return_pct > 0) AS pos_combos,
  round(AVG(total_return_pct)::numeric, 2) AS avg_bt_ret,
  round(AVG(profit_factor)::numeric, 2) AS avg_bt_pf,
  round(AVG(expectancy_pct)::numeric, 3) AS avg_bt_exp,
  round(AVG(mdd_pct)::numeric, 2) AS avg_bt_mdd,
  SUM(total_trades) AS sum_bt_trades
FROM bt GROUP BY arm ORDER BY arm;

WITH wf_raw AS (
  SELECT r.id, r.strategy_name, r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '0_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('2','2.0') THEN '1_F1_F2_2PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '2_F1_F2_3PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('4','4.0') THEN '3_F1_F2_4PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('5','5.0') THEN '4_F1_F2_5PCT'
      ELSE 'OTHER'
    END AS arm,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
),
wf AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM wf_raw WHERE arm <> 'OTHER' ORDER BY arm, strategy_name, coin_pair, id DESC
)
SELECT arm, count(*) AS combos,
  count(*) FILTER (WHERE verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10) AS strict_pass,
  count(*) FILTER (WHERE verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5) AS gate_elig,
  round(AVG(oos_ret), 2) AS avg_oos_ret,
  round(AVG(oos_exp), 3) AS avg_oos_exp,
  SUM(oos_trades) AS sum_oos_trades
FROM wf GROUP BY arm ORDER BY arm;

\echo ''
\echo '=== [4/5] 미열람 코인(Out-of-Universe) 검증: v6 대조군 vs F1+F2(3.0% 고정) ==='
WITH oou_bt AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    CASE WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_OOU_CTRL_V6'
         WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
              AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '2_OOU_F1_F2_3PCT'
         ELSE 'OTHER' END AS arm,
    r.strategy_name, r.coin_pair,
    m.total_return_pct, m.profit_factor, m.expectancy_pct, m.mdd_pct, m.total_trades
  FROM backtest_run r JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair NOT IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.created_at >= (:'overnight_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
)
SELECT arm, count(*) AS combos,
  count(DISTINCT coin_pair) AS coins,
  count(*) FILTER (WHERE total_return_pct > 0) AS pos_combos,
  round(AVG(total_return_pct)::numeric, 2) AS avg_bt_ret,
  round(AVG(profit_factor)::numeric, 2) AS avg_bt_pf,
  round(AVG(expectancy_pct)::numeric, 3) AS avg_bt_exp,
  round(AVG(mdd_pct)::numeric, 2) AS avg_bt_mdd,
  SUM(total_trades) AS sum_bt_trades
FROM oou_bt WHERE arm <> 'OTHER' GROUP BY arm ORDER BY arm;

WITH oou_wf AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    CASE WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_OOU_CTRL_V6'
         WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
              AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '2_OOU_F1_F2_3PCT'
         ELSE 'OTHER' END AS arm,
    r.strategy_name, r.coin_pair,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.coin_pair NOT IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND r.created_at >= (:'overnight_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
)
SELECT arm, count(*) AS combos,
  count(*) FILTER (WHERE verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10) AS strict_pass,
  count(*) FILTER (WHERE verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5) AS gate_elig,
  round(AVG(oos_ret), 2) AS avg_oos_ret,
  round(AVG(oos_exp), 3) AS avg_oos_exp,
  SUM(oos_trades) AS sum_oos_trades
FROM oou_wf WHERE arm <> 'OTHER' GROUP BY arm ORDER BY arm;

\echo ''
\echo '=== [5/5] 전향 모의투자 F1+F2 9세션(#607..615) 실시간 가동·필터 차단·체결 현황 ==='
SELECT
  v.id,
  v.strategy_type,
  v.coin_pair,
  v.status,
  round(v.total_krw::numeric, 0) AS total_krw,
  round(v.realized_pnl::numeric, 0) AS realized_pnl,
  (SELECT count(*) FROM paper_trading.position p WHERE p.session_id = v.id AND p.status = 'OPEN') AS open_pos,
  (SELECT count(*) FROM paper_trading.position p WHERE p.session_id = v.id AND p.status = 'CLOSED') AS closed_pos,
  (SELECT count(*) FROM strategy_log l WHERE l.session_type = 'PAPER' AND l.session_id = v.id AND l.reason LIKE 'ENTRY_FILTER_%') AS ef_blocks
FROM paper_trading.virtual_balance v
WHERE v.id BETWEEN 607 AND 615
ORDER BY v.id;

COMMIT;
SQL

echo ""
echo "=== 아침 08:00 종합 리포트 출력 완료 ==="
'@

$tmpRemote = "/tmp/report_overnight_f1f2_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "아침 리포트 조회 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($SavePath, $res.Output, $utf8NoBom)
    Write-Host "리포트 저장 완료: $SavePath" -ForegroundColor Green
}
