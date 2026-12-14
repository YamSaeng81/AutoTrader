<#
.SYNOPSIS
    H1 진입 품질 필터 3차 실험(v6 대조군 vs F1 BTC 매크로 vs F2 24h>=3% vs F3 거래량>=3x)
    Codex 사전 등록 기준 종합 비교 리포트 (100% READ ONLY)
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ControlSinceKst = "2026-12-14 08:20:00",
    [string]$ExpSinceKst = "2026-12-14 13:00:00",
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
EXP_SINCE="$ExpSinceKst"
"@ + @'

echo "========================================================================"
echo "  H1 진입 품질 필터 3차 실험 종합 비교 리포트 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" -v exp_since="$EXP_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/4] 배치 Job 진행/완료 현황 (#88~최신) ==='
SELECT id, job_type, status, timeframe, strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst,
  round(EXTRACT(EPOCH FROM (updated_at - created_at)) / 60.0, 1) AS elapsed_min
FROM backtest_job WHERE id >= 88 ORDER BY id DESC;

\echo ''
\echo '=== [2/4] 4군 합산 요약 (BT 32조합 + WF 32조합, Codex 강화 기준) ==='
WITH bt_raw AS (
  SELECT r.id, r.strategy_name, r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '5_F1_F2_COMBO'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true' THEN '2_F1_BTC_MACRO'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '3_F2_RET24_3PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minVolumeRatio20') IN ('3','3.0') THEN '4_F3_VOL_3X'
      ELSE 'OTHER'
    END AS arm,
    m.total_return_pct, m.profit_factor, m.expectancy_pct, m.mdd_pct, m.total_trades
  FROM backtest_run r JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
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
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '5_F1_F2_COMBO'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true' THEN '2_F1_BTC_MACRO'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '3_F2_RET24_3PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minVolumeRatio20') IN ('3','3.0') THEN '4_F3_VOL_3X'
      ELSE 'OTHER'
    END AS arm,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
),
wf AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM wf_raw WHERE arm <> 'OTHER' ORDER BY arm, strategy_name, coin_pair, id DESC
),
scored AS (
  SELECT *,
    (verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10) AS strict_pass,
    (verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5) AS gate_eligible
  FROM wf
)
SELECT arm, count(*) AS combos,
  count(*) FILTER (WHERE strict_pass) AS strict_pass_cnt,
  count(DISTINCT strategy_name) FILTER (WHERE strict_pass) AS pass_strats,
  count(DISTINCT coin_pair) FILTER (WHERE strict_pass) AS pass_coins,
  count(*) FILTER (WHERE gate_eligible) AS gate_elig_cnt,
  round(AVG(oos_ret), 2) AS avg_oos_ret,
  round(AVG(oos_pf), 2) AS avg_oos_pf,
  round(AVG(oos_exp), 3) AS avg_oos_exp,
  SUM(oos_trades) AS sum_oos_trades
FROM scored GROUP BY arm ORDER BY arm;

\echo ''
\echo '=== [3/4] 군별 분기 분산 · 코인 편중 검증 (Codex 사전 등록 기준) ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id, r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '5_F1_F2_COMBO'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true' THEN '2_F1_BTC_MACRO'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN '3_F2_RET24_3PCT'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minVolumeRatio20') IN ('3','3.0') THEN '4_F3_VOL_3X'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
  SELECT lr.arm, lr.coin_pair, t.side, COALESCE(t.pnl, 0) AS net_pnl,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_at
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE lr.arm <> 'OTHER'
),
paired AS (
  SELECT arm, coin_pair, to_char(entry_at AT TIME ZONE 'UTC', 'YYYY-"Q"Q') AS qtr, net_pnl
  FROM ordered WHERE side = 'SELL' AND prev_side = 'BUY'
),
q_cnt AS (
  SELECT arm, qtr, count(*) AS cnt FROM paired GROUP BY arm, qtr
),
c_cnt AS (
  SELECT arm, coin_pair, count(*) AS cnt FROM paired GROUP BY arm, coin_pair
),
tot AS (
  SELECT arm, count(*) AS total_trades,
    round(SUM(CASE WHEN net_pnl > 0 THEN net_pnl ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN net_pnl < 0 THEN net_pnl ELSE 0 END)), 0), 2) AS sum_net_pf,
    round(SUM(net_pnl)::numeric, 0) AS sum_pnl_krw
  FROM paired GROUP BY arm
)
SELECT t.arm, t.total_trades, t.sum_net_pf, t.sum_pnl_krw,
  (SELECT count(*) FROM q_cnt q WHERE q.arm = t.arm AND q.cnt >= 25) AS qtrs_ge_25,
  round(100.0 * (SELECT MAX(cnt) FROM q_cnt q WHERE q.arm = t.arm) / NULLIF(t.total_trades, 0), 1) AS max_qtr_share_pct,
  round(100.0 * (SELECT MAX(cnt) FROM c_cnt c WHERE c.arm = t.arm) / NULLIF(t.total_trades, 0), 1) AS max_coin_share_pct
FROM tot t ORDER BY t.arm;

\echo ''
\echo '=== [4/4] 3차 실험 WF 강화 OOS 통과 / 적격 개별 조합 Top 20 ==='
WITH wf_exp AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    CASE
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true'
           AND (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN 'F1_F2'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'blockBtcBearMacro') = 'true' THEN 'F1_BTC'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minCoinRet24hPct') IN ('3','3.0') THEN 'F2_RET24'
      WHEN (r.config_json->'_exitOverrides'->'entryFilter'->>'minVolumeRatio20') IN ('3','3.0') THEN 'F3_VOL3X'
      ELSE 'OTHER'
    END AS arm,
    r.strategy_name, r.coin_pair,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.created_at >= (:'exp_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
)
SELECT arm, strategy_name, coin_pair, verdict,
  round(oos_ret, 2) AS oos_ret, round(oos_pf, 2) AS oos_pf,
  round(oos_exp, 3) AS oos_exp, oos_trades,
  CASE
    WHEN verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10 THEN 'STRICT_PASS'
    WHEN verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5 THEN 'GATE_ELIGIBLE'
    ELSE '-'
  END AS grade
FROM wf_exp
WHERE arm <> 'OTHER' AND oos_exp > 0 AND oos_trades >= 5
ORDER BY
  CASE WHEN verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10 THEN 0 ELSE 1 END,
  oos_pf DESC NULLS LAST, oos_ret DESC NULLS LAST
LIMIT 20;

COMMIT;
SQL

echo ""
echo "=== H1 진입 품질 필터 3차 실험 리포트 출력 완료 ==="
'@

$tmpRemote = "/tmp/report_h1_exp3_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "리포트 조회 실패 (exit=$($res.ExitCode))"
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
