<#
.SYNOPSIS
    H1 청산 레버 2차 실험(v6 대조군 24h/SL5% vs maxHoldHours 48h/72h/무제한 vs stopLossPct 3%)
    종합 비교 리포트 (100% READ ONLY)
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ControlSinceKst = "2026-12-14 08:20:00",
    [string]$ExpSinceKst = "2026-12-14 10:40:00",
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
    $output = $b64 | & ssh -p $SshPort "${SshUser}@${SshHost}" $remoteCmd 2>&1
    return @{ ExitCode = $LASTEXITCODE; Output = ($output -join "`n") }
}

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
CONTROL_SINCE="$ControlSinceKst"
EXP_SINCE="$ExpSinceKst"
"@ + @'

echo "========================================================================"
echo "  H1 청산 레버 2차 실험 종합 비교 리포트 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

echo ""
echo "=== [1/4] 배치 Job 진행/완료 현황 (#80~최신) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT
  id,
  job_type,
  status,
  timeframe,
  strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst,
  to_char(updated_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS updated_kst,
  round(EXTRACT(EPOCH FROM (updated_at - created_at)) / 60.0, 1) AS elapsed_min
FROM backtest_job
WHERE id >= 80
ORDER BY id DESC;
COMMIT;
SQL

echo ""
echo "=== [2/4] 5군 합산 요약 (상위 4추세 전략 × 8코인 = 32조합/군) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;

-- 2-A. 전체기간 BT 합산
WITH bt_raw AS (
  SELECT
    r.id,
    r.strategy_name,
    r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_24H_SL5'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '48' AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '2_HOLD_48H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '72' AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '3_HOLD_72H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'  AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '4_HOLD_UNLIM'
      WHEN (r.config_json->'_exitOverrides'->>'stopLossPct') IN ('3', '3.0') AND (r.config_json->'_exitOverrides'->>'maxHoldHours') IS NULL THEN '5_SL_3PCT'
      ELSE 'OTHER'
    END AS arm,
    m.total_return_pct,
    m.profit_factor,
    m.expectancy_pct,
    m.mdd_pct,
    m.total_trades
  FROM backtest_run r
  JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.strategy_name IN (
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT',
      'COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2'
    )
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
),
bt AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM bt_raw WHERE arm <> 'OTHER'
  ORDER BY arm, strategy_name, coin_pair, id DESC
)
SELECT
  arm,
  count(*) AS combos,
  count(*) FILTER (WHERE total_return_pct > 0) AS pos_combos,
  round(AVG(total_return_pct)::numeric, 2) AS avg_bt_ret,
  round(AVG(profit_factor)::numeric, 2) AS avg_bt_pf,
  round(AVG(expectancy_pct)::numeric, 3) AS avg_bt_exp,
  round(AVG(mdd_pct)::numeric, 2) AS avg_bt_mdd,
  SUM(total_trades) AS sum_bt_trades
FROM bt
GROUP BY arm
ORDER BY arm;

-- 2-B. WF OOS 합산 (강화 기준: ACCEPTABLE & ret>0 & pf>=1.10 & exp>0 & trades>=10)
WITH wf_raw AS (
  SELECT
    r.id,
    r.strategy_name,
    r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_24H_SL5'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '48' AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '2_HOLD_48H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '72' AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '3_HOLD_72H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'  AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '4_HOLD_UNLIM'
      WHEN (r.config_json->'_exitOverrides'->>'stopLossPct') IN ('3', '3.0') AND (r.config_json->'_exitOverrides'->>'maxHoldHours') IS NULL THEN '5_SL_3PCT'
      ELSE 'OTHER'
    END AS arm,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.strategy_name IN (
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT',
      'COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2'
    )
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
),
wf AS (
  SELECT DISTINCT ON (arm, strategy_name, coin_pair) *
  FROM wf_raw WHERE arm <> 'OTHER'
  ORDER BY arm, strategy_name, coin_pair, id DESC
),
scored AS (
  SELECT *,
    (verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10) AS strict_pass,
    (verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5) AS gate_eligible
  FROM wf
)
SELECT
  arm,
  count(*) AS combos,
  count(*) FILTER (WHERE strict_pass) AS strict_pass_cnt,
  count(DISTINCT strategy_name) FILTER (WHERE strict_pass) AS pass_strats,
  count(DISTINCT coin_pair) FILTER (WHERE strict_pass) AS pass_coins,
  count(*) FILTER (WHERE gate_eligible) AS gate_elig_cnt,
  round(AVG(oos_ret), 2) AS avg_oos_ret,
  round(AVG(oos_pf), 2) AS avg_oos_pf,
  round(AVG(oos_exp), 3) AS avg_oos_exp,
  SUM(oos_trades) AS sum_oos_trades
FROM scored
GROUP BY arm
ORDER BY arm;
COMMIT;
SQL

echo ""
echo "=== [3/4] 군별 청산 사유 분해 (TAKE_PROFIT 증가 / STOP_LOSS 축소 확인) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_24H_SL5'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '48' AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '2_HOLD_48H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '72' AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '3_HOLD_72H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'  AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN '4_HOLD_UNLIM'
      WHEN (r.config_json->'_exitOverrides'->>'stopLossPct') IN ('3', '3.0') AND (r.config_json->'_exitOverrides'->>'maxHoldHours') IS NULL THEN '5_SL_3PCT'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.strategy_name IN (
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT',
      'COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2'
    )
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
exits AS (
  SELECT
    lr.arm,
    COALESCE(t.pnl, 0) AS net_pnl,
    CASE
      WHEN t.signal_reason LIKE '트레일링%' OR t.signal_reason LIKE '%TRAILING_STOP%' THEN 'TRAILING_STOP'
      WHEN t.signal_reason LIKE '시간 초과 청산%' THEN 'TIME_STOP'
      WHEN t.signal_reason LIKE '%손절%' THEN 'STOP_LOSS'
      WHEN t.signal_reason LIKE '%익절%' THEN 'TAKE_PROFIT'
      WHEN t.signal_reason LIKE '기간 종료 강제청산%' THEN 'FORCED_END'
      ELSE 'STRATEGY_SELL'
    END AS exit_type
  FROM backtest_trade t
  JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE lr.arm <> 'OTHER' AND t.side = 'SELL'
)
SELECT
  arm,
  exit_type,
  count(*) AS trades,
  round(100.0 * count(*) / SUM(count(*)) OVER (PARTITION BY arm), 1) AS share_pct,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(SUM(net_pnl)::numeric, 0) AS sum_net_pnl_krw
FROM exits
GROUP BY arm, exit_type
ORDER BY arm, trades DESC;
COMMIT;
SQL

echo ""
echo "=== [4/4] 2차 실험 WF 강화 OOS 통과 / 적격 개별 조합 Top 20 ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v exp_since="$EXP_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;
WITH wf_exp AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    CASE
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '48' THEN 'HOLD_48H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '72' THEN 'HOLD_72H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'  THEN 'HOLD_UNLIM'
      WHEN (r.config_json->'_exitOverrides'->>'stopLossPct') IN ('3', '3.0') THEN 'SL_3PCT'
      ELSE 'OTHER'
    END AS arm,
    r.strategy_name,
    r.coin_pair,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'exp_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
)
SELECT
  arm,
  strategy_name,
  coin_pair,
  verdict,
  round(oos_ret, 2) AS oos_ret,
  round(oos_pf, 2) AS oos_pf,
  round(oos_exp, 3) AS oos_exp,
  oos_trades,
  CASE
    WHEN verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10 THEN 'STRICT_PASS'
    WHEN verdict IN ('ACCEPTABLE','CAUTION') AND oos_exp > 0 AND oos_trades >= 5 THEN 'GATE_ELIGIBLE'
    ELSE '-'
  END AS grade
FROM wf_exp
WHERE arm <> 'OTHER' AND oos_exp > 0 AND oos_trades >= 5
ORDER BY
  CASE WHEN verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10 THEN 0 ELSE 1 END,
  oos_pf DESC NULLS LAST,
  oos_ret DESC NULLS LAST
LIMIT 20;
COMMIT;
SQL

echo ""
echo "=== H1 청산 레버 2차 실험 리포트 출력 완료 ==="
'@

$tmpRemote = "/tmp/report_h1_exp2_" + [Guid]::NewGuid().ToString("N") + ".sh"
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
