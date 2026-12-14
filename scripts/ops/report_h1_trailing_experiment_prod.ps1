<#
.SYNOPSIS
    H1 개선 검증 배치(실험 1: DAILY_SMA20 maxHoldHours=0, 실험 2: 상위 5전략 트레일링 2.5/1.5/0.5 vs 3.0/2.0/0.5 vs v6 대조군)
    종합 비교 리포트 (100% READ ONLY)

.DESCRIPTION
    운영 서버 DB의 backtest_job / backtest_run / backtest_metrics / backtest_trade를 읽어
    Codex 사전 등록 기준(2026-12-14) 대비 실험 1·2 결과를 한 번에 비교 출력한다.
    -SavePath 지정 시 결과를 로컬 파일(UTF-8)로도 보존한다.
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ControlSinceKst = "2026-12-14 08:20:00",
    [string]$ExpSinceKst = "2026-12-14 09:40:00",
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
echo "  H1 개선 검증 배치 종합 비교 리포트 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  대조군 기준(KST): ${CONTROL_SINCE} 이후 | 실험군 기준(KST): ${EXP_SINCE} 이후"
echo "========================================================================"

echo ""
echo "=== [1/5] 배치 Job 진행/완료 현황 (#72~최신) ==="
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
WHERE id >= 72
ORDER BY id DESC;
COMMIT;
SQL

echo ""
echo "=== [2/5] 실험 1: DAILY_SMA20 (H1) — v6 기본(24h) vs maxHoldHours=0(무제한) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" -v exp_since="$EXP_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;

-- 2-A. 전체기간 백테스트 코인별 비교 + TIME_STOP 건수
WITH tagged AS (
  SELECT
    r.id AS run_id,
    r.coin_pair,
    CASE
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0' THEN 'EXP_NO_TIMESTOP'
      WHEN r.config_json->'_exitOverrides' IS NULL THEN 'CTRL_V6_24H'
      ELSE 'OTHER'
    END AS arm,
    m.total_return_pct,
    m.profit_factor,
    m.expectancy_pct,
    m.mdd_pct,
    m.total_trades,
    (SELECT count(*) FROM backtest_trade t
      WHERE t.backtest_run_id = r.id AND t.side = 'SELL' AND t.signal_reason LIKE '시간 초과 청산%') AS time_stop_cnt
  FROM backtest_run r
  JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false
    AND r.strategy_name = 'DAILY_SMA20'
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
),
latest AS (
  SELECT DISTINCT ON (arm, coin_pair) *
  FROM tagged
  WHERE arm IN ('CTRL_V6_24H', 'EXP_NO_TIMESTOP')
  ORDER BY arm, coin_pair, run_id DESC
)
SELECT
  arm,
  count(*) AS coins,
  count(*) FILTER (WHERE total_return_pct > 0) AS pos_coins,
  round(AVG(total_return_pct)::numeric, 2) AS avg_ret_pct,
  round(AVG(profit_factor)::numeric, 2) AS avg_pf,
  round(AVG(expectancy_pct)::numeric, 3) AS avg_exp_pct,
  round(AVG(mdd_pct)::numeric, 2) AS avg_mdd_pct,
  SUM(total_trades) AS sum_trades,
  SUM(time_stop_cnt) AS sum_time_stop
FROM latest
GROUP BY arm
ORDER BY arm;

-- 2-B. DAILY_SMA20 코인별 상세 (BT + WF OOS)
WITH bt AS (
  SELECT DISTINCT ON (arm, r.coin_pair)
    CASE
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0' THEN 'NO_TS'
      ELSE 'V6_24H'
    END AS arm,
    r.coin_pair,
    m.total_return_pct AS bt_ret,
    m.profit_factor AS bt_pf,
    m.mdd_pct AS bt_mdd,
    m.total_trades AS bt_trades
  FROM backtest_run r
  JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false
    AND r.strategy_name = 'DAILY_SMA20'
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND (r.config_json->'_exitOverrides' IS NULL OR (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0')
  ORDER BY arm, r.coin_pair, r.id DESC
),
wf AS (
  SELECT DISTINCT ON (arm, r.coin_pair)
    CASE
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0' THEN 'NO_TS'
      ELSE 'V6_24H'
    END AS arm,
    r.coin_pair,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'expectancyPct')::numeric AS oos_exp,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true
    AND r.strategy_name = 'DAILY_SMA20'
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND (r.config_json->'_exitOverrides' IS NULL OR (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0')
  ORDER BY arm, r.coin_pair, r.id DESC
)
SELECT
  COALESCE(bt.coin_pair, wf.coin_pair) AS coin,
  COALESCE(bt.arm, wf.arm) AS arm,
  round(bt.bt_ret::numeric, 2) AS bt_ret,
  round(bt.bt_pf::numeric, 2) AS bt_pf,
  round(bt.bt_mdd::numeric, 2) AS bt_mdd,
  bt.bt_trades,
  wf.verdict,
  round(wf.oos_ret, 2) AS oos_ret,
  round(wf.oos_pf, 2) AS oos_pf,
  round(wf.oos_exp, 3) AS oos_exp,
  wf.oos_trades
FROM bt
FULL OUTER JOIN wf ON bt.arm = wf.arm AND bt.coin_pair = wf.coin_pair
ORDER BY coin, arm;
COMMIT;
SQL

echo ""
echo "=== [3/5] 실험 2: 상위 5전략 × 8코인 × 3군 (v6 대조군 vs 보수형 2.5/1.5/0.5 vs 표준형 3.0/2.0/0.5) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" -v exp_since="$EXP_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;

-- 3-A. 실험군 전체 40조합 합산 요약 (BT + WF, Codex 강화 OOS 기준 적용)
WITH bt_raw AS (
  SELECT
    r.id,
    r.strategy_name,
    r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') = '2.5' THEN '2_TRAIL_2.5_1.5_0.5'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') IN ('3', '3.0') THEN '3_TRAIL_3.0_2.0_0.5'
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
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM',
      'COMPOSITE_MOMENTUM_ICHIMOKU_V2','HEIKIN_ASHI_STOCH'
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

-- 3-B. WF 40조합 합산 요약 (Codex 강화 OOS 통과: ACCEPTABLE & ret>0 & pf>=1.10 & exp>0 & trades>=10)
WITH wf_raw AS (
  SELECT
    r.id,
    r.strategy_name,
    r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') = '2.5' THEN '2_TRAIL_2.5_1.5_0.5'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') IN ('3', '3.0') THEN '3_TRAIL_3.0_2.0_0.5'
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
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM',
      'COMPOSITE_MOMENTUM_ICHIMOKU_V2','HEIKIN_ASHI_STOCH'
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

-- 3-C. 전략 × 실험군별 상세 (BT 평균 + WF OOS 평균/통과)
WITH bt_raw AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') = '2.5' THEN '2_T25'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') IN ('3', '3.0') THEN '3_T30'
      ELSE 'OTHER'
    END AS arm,
    r.strategy_name,
    r.coin_pair,
    m.total_return_pct,
    m.profit_factor,
    m.expectancy_pct
  FROM backtest_run r
  JOIN backtest_metrics m ON m.backtest_run_id = r.id
  WHERE r.is_walk_forward = false
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.strategy_name IN (
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM',
      'COMPOSITE_MOMENTUM_ICHIMOKU_V2','HEIKIN_ASHI_STOCH'
    )
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
wf_raw AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') = '2.5' THEN '2_T25'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') IN ('3', '3.0') THEN '3_T30'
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
    AND r.strategy_name IN (
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM',
      'COMPOSITE_MOMENTUM_ICHIMOKU_V2','HEIKIN_ASHI_STOCH'
    )
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
)
SELECT
  b.strategy_name,
  b.arm,
  round(AVG(b.total_return_pct)::numeric, 2) AS bt_ret,
  round(AVG(b.profit_factor)::numeric, 2) AS bt_pf,
  round(AVG(w.oos_ret), 2) AS oos_ret,
  round(AVG(w.oos_pf), 2) AS oos_pf,
  round(AVG(w.oos_exp), 3) AS oos_exp,
  count(*) FILTER (
    WHERE w.verdict = 'ACCEPTABLE' AND w.oos_ret > 0 AND w.oos_pf >= 1.10 AND w.oos_exp > 0 AND w.oos_trades >= 10
  ) AS strict_pass
FROM bt_raw b
LEFT JOIN wf_raw w ON b.arm = w.arm AND b.strategy_name = w.strategy_name AND b.coin_pair = w.coin_pair
WHERE b.arm <> 'OTHER'
GROUP BY b.strategy_name, b.arm
ORDER BY b.strategy_name, b.arm;
COMMIT;
SQL

echo ""
echo "=== [4/5] 실험 2 청산 사유 분해 (TRAILING_STOP vs TIME_STOP 감소폭 확인) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN '1_CTRL_V6'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') = '2.5' THEN '2_TRAIL_2.5'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') IN ('3', '3.0') THEN '3_TRAIL_3.0'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.strategy_name IN (
      'COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM',
      'COMPOSITE_MOMENTUM_ICHIMOKU_V2','HEIKIN_ASHI_STOCH'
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
echo "=== [5/5] 실험군별 WF 승격 적격 / 강화 OOS 통과 개별 조합 Top 20 ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v exp_since="$EXP_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;
WITH wf_exp AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    CASE
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0' THEN 'SMA20_NO_TS'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') = '2.5' THEN 'TRAIL_2.5'
      WHEN (r.config_json->'_exitOverrides'->'profitTrailing'->>'activationPct') IN ('3', '3.0') THEN 'TRAIL_3.0'
      ELSE 'CTRL'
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
WHERE oos_exp > 0 AND oos_trades >= 5
ORDER BY
  CASE WHEN verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.10 AND oos_exp > 0 AND oos_trades >= 10 THEN 0 ELSE 1 END,
  oos_pf DESC NULLS LAST,
  oos_ret DESC NULLS LAST
LIMIT 20;
COMMIT;
SQL

echo ""
echo "=== H1 개선 검증 종합 비교 리포트 출력 완료 ==="
'@

$tmpRemote = "/tmp/report_h1_trailing_exp_" + [Guid]::NewGuid().ToString("N") + ".sh"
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
