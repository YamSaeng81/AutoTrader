<#
.SYNOPSIS
운영 서버(yhpapa.iptime.org)에서 동일 v6 규칙 기준 M15 vs H1 백테스트·Walk-Forward 비교표를 읽기 전용으로 출력합니다.

.DESCRIPTION
- 100% READ ONLY (BEGIN TRANSACTION READ ONLY, API 토큰·비밀값·66개 기존 모의세션 성과 일절 미조회).
- exit_rules_version = 6 및 지정 기준 시각(기본 2026-12-11 14:10:00 KST) 이후 실행 결과만 대조.
- 출력 구성:
  [1/5] M15 / H1 배치 Job 상태 및 v6 실행 건수 확인
  [2/5] 전략별 M15 vs H1 백테스트 v6 나란히 비교표 (평균 수익률, PF, 양수 코인 수, 총 거래수)
  [3/5] 전략별 M15 vs H1 Walk-Forward v6 비교표 + 진짜 OOS 양수 합격(oos_ret > 0 AND oos_pf >= 1.1) 조합 목록
  [4/5] H1 백테스트 v6 상위 20개 조합 (DAILY_SMA20 포함)
  [5/5] 체결 원장(backtest_trade) 정밀 분해 — 비용 제거 전 Gross PF, 실제 비용(수수료+슬리피지) 기여액, 청산 사유별 손실 기여율, 진입 레짐별 성과

.EXAMPLE
.\scripts\ops\compare_m15_vs_h1_v6_prod.ps1
.\scripts\ops\compare_m15_vs_h1_v6_prod.ps1 -SavePath .\docs\evidence\m15-vs-h1-v6-20261214.txt
#>
[CmdletBinding()]
param(
    [string]$HostName = "yhpapa.iptime.org",
    [int]$Port = 1822,
    [string]$UserName = "manicstr",
    [string]$SinceKst = "2026-12-11 14:10:00",
    [string]$SavePath = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)

$remoteScript = @"
set -euo pipefail
cd ~/crypto_trader/AutoTrader

SINCE_KST="$SinceKst"

echo "========================================================================"
echo "  M15 vs H1 (v6 동일 엔진) 백테스트 · Walk-Forward 비교 리포트 (READ ONLY)"
echo "  조회 시각 (KST): `$(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  집계 기준 (KST): `$SINCE_KST 이후 (exit_rules_version = 6)"
echo "========================================================================"

echo ""
echo "=== [1/5] M15 · H1 배치 Job 현황 및 v6 저장 건수 ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

SELECT
  id,
  job_type,
  status,
  timeframe,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst,
  to_char(updated_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS updated_kst,
  round(EXTRACT(EPOCH FROM (COALESCE(updated_at, now()) - created_at)) / 60.0, 1) AS elapsed_min,
  COALESCE(left(error_message, 60), '-') AS err
FROM backtest_job
WHERE created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
ORDER BY id DESC;

SELECT
  timeframe,
  is_walk_forward AS is_wf,
  count(*) AS v6_runs
FROM backtest_run
WHERE exit_rules_version = 6
  AND created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY timeframe, is_walk_forward
ORDER BY timeframe, is_walk_forward;

COMMIT;
SQL

echo ""
echo "=== [2/5] 전략별 M15 vs H1 백테스트 v6 나란히 비교 (8코인 기준) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH latest_bt AS (
  SELECT DISTINCT ON (r.timeframe, r.strategy_name, r.coin_pair)
    r.timeframe,
    r.strategy_name,
    r.coin_pair,
    m.total_return_pct,
    m.profit_factor,
    m.sharpe_ratio,
    m.mdd_pct,
    m.total_trades
  FROM backtest_run r
  JOIN backtest_metrics m ON m.backtest_run_id = r.id AND m.segment = 'FULL'
  WHERE r.is_walk_forward = false
    AND r.timeframe IN ('M15', 'H1')
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.timeframe, r.strategy_name, r.coin_pair, r.id DESC
),
agg AS (
  SELECT
    strategy_name,
    timeframe,
    count(*) AS coins,
    count(*) FILTER (WHERE total_return_pct > 0) AS pos_coins,
    count(*) FILTER (WHERE profit_factor >= 1.2) AS pf12,
    round(avg(total_return_pct)::numeric, 2) AS avg_ret,
    round(avg(profit_factor)::numeric, 2) AS avg_pf,
    sum(total_trades) AS trades
  FROM latest_bt
  GROUP BY strategy_name, timeframe
),
agg_h1 AS (SELECT * FROM agg WHERE timeframe = 'H1'),
agg_m15 AS (SELECT * FROM agg WHERE timeframe = 'M15')
SELECT
  COALESCE(h.strategy_name, m.strategy_name) AS strategy_name,
  m.avg_ret AS m15_ret,
  h.avg_ret AS h1_ret,
  round((h.avg_ret - m.avg_ret)::numeric, 2) AS h1_minus_m15,
  m.avg_pf  AS m15_pf,
  h.avg_pf  AS h1_pf,
  h.pos_coins AS h1_pos,
  h.pf12      AS h1_pf12,
  m.trades    AS m15_trades,
  h.trades    AS h1_trades
FROM agg_h1 h
FULL OUTER JOIN agg_m15 m
  ON m.strategy_name = h.strategy_name
ORDER BY COALESCE(h.avg_pf, -999) DESC, COALESCE(h.avg_ret, -999) DESC;

COMMIT;
SQL

echo ""
echo "=== [3/5] 전략별 M15 vs H1 Walk-Forward v6 비교 및 진짜 OOS 양수 합격 조합 ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH latest_wf AS (
  SELECT DISTINCT ON (r.timeframe, r.strategy_name, r.coin_pair)
    r.timeframe,
    r.strategy_name,
    r.coin_pair,
    r.wf_result_json->>'verdict' AS verdict,
    (r.wf_result_json->>'overfittingScore')::numeric AS ovf_score,
    (r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric AS oos_ret,
    (r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric AS oos_pf,
    (r.wf_result_json->'aggregatedOutSample'->>'maxDrawdown')::numeric AS oos_mdd,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true
    AND r.timeframe IN ('M15', 'H1')
    AND r.exit_rules_version = 6
    AND r.wf_result_json IS NOT NULL
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.timeframe, r.strategy_name, r.coin_pair, r.id DESC
),
agg AS (
  SELECT
    strategy_name,
    timeframe,
    count(*) AS coins,
    count(*) FILTER (WHERE verdict = 'ACCEPTABLE' AND oos_ret > 0 AND oos_pf >= 1.1) AS true_pass,
    count(*) FILTER (WHERE oos_ret > 0) AS oos_pos,
    round(avg(oos_ret)::numeric, 2) AS avg_oos_ret,
    round(avg(oos_pf)::numeric, 2) AS avg_oos_pf,
    sum(oos_trades) AS oos_trades
  FROM latest_wf
  GROUP BY strategy_name, timeframe
),
agg_h1 AS (SELECT * FROM agg WHERE timeframe = 'H1'),
agg_m15 AS (SELECT * FROM agg WHERE timeframe = 'M15')
SELECT
  COALESCE(h.strategy_name, m.strategy_name) AS strategy_name,
  m.avg_oos_ret AS m15_oos_ret,
  h.avg_oos_ret AS h1_oos_ret,
  m.avg_oos_pf  AS m15_oos_pf,
  h.avg_oos_pf  AS h1_oos_pf,
  h.oos_pos     AS h1_oos_pos,
  h.true_pass   AS h1_true_pass,
  h.oos_trades  AS h1_oos_tr
FROM agg_h1 h
FULL OUTER JOIN agg_m15 m
  ON m.strategy_name = h.strategy_name
ORDER BY COALESCE(h.true_pass, 0) DESC, COALESCE(h.avg_oos_pf, -999) DESC;

-- 진짜 OOS 양수 조합 목록 (M15/H1 모두 포함: oos_ret > 0 AND oos_pf >= 1.1)
WITH latest_wf AS (
  SELECT DISTINCT ON (r.timeframe, r.strategy_name, r.coin_pair)
    r.timeframe,
    r.strategy_name,
    r.coin_pair,
    r.wf_result_json->>'verdict' AS verdict,
    round(((r.wf_result_json->>'overfittingScore')::numeric), 3) AS ovf,
    round(((r.wf_result_json->'aggregatedOutSample'->>'totalReturn')::numeric), 2) AS oos_ret,
    round(((r.wf_result_json->'aggregatedOutSample'->>'profitFactor')::numeric), 2) AS oos_pf,
    round(((r.wf_result_json->'aggregatedOutSample'->>'maxDrawdown')::numeric), 2) AS oos_mdd,
    (r.wf_result_json->'aggregatedOutSample'->>'totalTrades')::int AS oos_trades
  FROM backtest_run r
  WHERE r.is_walk_forward = true
    AND r.timeframe IN ('M15', 'H1')
    AND r.exit_rules_version = 6
    AND r.wf_result_json IS NOT NULL
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.timeframe, r.strategy_name, r.coin_pair, r.id DESC
)
SELECT timeframe, strategy_name, coin_pair, verdict, oos_ret, oos_pf, oos_mdd, oos_trades, ovf
FROM latest_wf
WHERE oos_ret > 0 AND oos_pf >= 1.1
ORDER BY oos_pf DESC, oos_ret DESC;

COMMIT;
SQL

echo ""
echo "=== [4/5] H1 백테스트 v6 상위 20개 조합 (DAILY_SMA20 포함) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH latest_h1 AS (
  SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
    r.strategy_name,
    r.coin_pair,
    round(m.total_return_pct::numeric, 2) AS ret_pct,
    round(m.profit_factor::numeric, 2) AS pf,
    round(m.sharpe_ratio::numeric, 2) AS sharpe,
    round(m.mdd_pct::numeric, 2) AS mdd_pct,
    round(m.win_rate_pct::numeric, 1) AS win_pct,
    m.total_trades AS trades
  FROM backtest_run r
  JOIN backtest_metrics m ON m.backtest_run_id = r.id AND m.segment = 'FULL'
  WHERE r.is_walk_forward = false
    AND r.timeframe = 'H1'
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.strategy_name, r.coin_pair, r.id DESC
)
SELECT *
FROM latest_h1
ORDER BY pf DESC, ret_pct DESC
LIMIT 20;

COMMIT;
SQL

echo ""
echo "=== [5/5] 체결 원장 정밀 분해 (Gross vs Net PF · 실측 비용 · 청산 사유 · 진입 레짐) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH latest_runs AS (
  SELECT DISTINCT ON (r.timeframe, r.strategy_name, r.coin_pair)
    r.id AS run_id,
    r.timeframe,
    r.strategy_name,
    r.coin_pair
  FROM backtest_run r
  WHERE r.is_walk_forward = false
    AND r.timeframe IN ('M15', 'H1')
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.timeframe, r.strategy_name, r.coin_pair, r.id DESC
),
ordered_trades AS (
  SELECT
    lr.timeframe,
    lr.strategy_name,
    lr.coin_pair,
    t.backtest_run_id,
    t.side,
    t.price,
    t.quantity,
    COALESCE(t.fee, 0) AS fee,
    COALESCE(t.slippage, 0) AS slippage,
    COALESCE(t.pnl, 0) AS net_pnl,
    t.signal_reason,
    t.market_regime,
    t.executed_at,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    LAG(t.price) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS buy_price,
    LAG(COALESCE(t.fee, 0)) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS buy_fee,
    LAG(COALESCE(t.slippage, 0)) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS buy_slippage,
    LAG(t.market_regime) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_regime,
    LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_at
  FROM backtest_trade t
  JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
),
paired AS (
  SELECT
    timeframe,
    strategy_name,
    coin_pair,
    net_pnl,
    (buy_fee + fee) AS total_fee,
    ((price / NULLIF(1.0 - slippage / 100.0, 0)) - (buy_price / NULLIF(1.0 + buy_slippage / 100.0, 0))) * quantity AS gross_pnl,
    EXTRACT(EPOCH FROM (executed_at - entry_at)) / 3600.0 AS held_hours,
    COALESCE(entry_regime, 'UNKNOWN') AS entry_regime,
    CASE
      WHEN signal_reason LIKE '트레일링%' OR signal_reason LIKE '%TRAILING_STOP%' THEN 'TRAILING_STOP'
      WHEN signal_reason LIKE '시간 초과 청산%' THEN 'TIME_STOP'
      WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS'
      WHEN signal_reason LIKE '%익절%' THEN 'TAKE_PROFIT'
      WHEN signal_reason LIKE '기간 종료 강제청산%' THEN 'FORCED_END'
      ELSE 'STRATEGY_SELL'
    END AS exit_type
  FROM ordered_trades
  WHERE side = 'SELL' AND prev_side = 'BUY'
)
-- 5-A. 전략별 비용 제거 전(Gross) vs 비용 반영 후(Net) 분해
SELECT
  timeframe AS tf,
  strategy_name,
  count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS net_win_pct,
  round(100.0 * count(*) FILTER (WHERE gross_pnl > 0) / NULLIF(count(*), 0), 1) AS gross_win_pct,
  round(
    SUM(CASE WHEN gross_pnl > 0 THEN gross_pnl ELSE 0 END)
    / NULLIF(ABS(SUM(CASE WHEN gross_pnl < 0 THEN gross_pnl ELSE 0 END)), 0),
    2
  ) AS gross_pf,
  round(
    SUM(CASE WHEN net_pnl > 0 THEN net_pnl ELSE 0 END)
    / NULLIF(ABS(SUM(CASE WHEN net_pnl < 0 THEN net_pnl ELSE 0 END)), 0),
    2
  ) AS net_pf,
  round(SUM(gross_pnl)::numeric, 0) AS gross_pnl_krw,
  round(SUM(gross_pnl - net_pnl)::numeric, 0) AS cost_drag_krw,
  round(SUM(net_pnl)::numeric, 0) AS net_pnl_krw,
  round(AVG(held_hours)::numeric, 1) AS avg_hold_h
FROM paired
GROUP BY timeframe, strategy_name
ORDER BY timeframe, gross_pf DESC NULLS LAST;

-- 5-B. 타임프레임 × 청산 사유별 건수·비중·순손익·평균 보유시간
WITH latest_runs AS (
  SELECT DISTINCT ON (r.timeframe, r.strategy_name, r.coin_pair)
    r.id AS run_id, r.timeframe, r.strategy_name
  FROM backtest_run r
  WHERE r.is_walk_forward = false
    AND r.timeframe IN ('M15', 'H1')
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.timeframe, r.strategy_name, r.coin_pair, r.id DESC
),
ordered_trades AS (
  SELECT
    lr.timeframe,
    lr.strategy_name,
    t.side,
    COALESCE(t.pnl, 0) AS net_pnl,
    t.signal_reason,
    t.executed_at,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_at
  FROM backtest_trade t
  JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
),
paired AS (
  SELECT
    timeframe,
    strategy_name,
    net_pnl,
    EXTRACT(EPOCH FROM (executed_at - entry_at)) / 3600.0 AS held_hours,
    CASE
      WHEN signal_reason LIKE '트레일링%' OR signal_reason LIKE '%TRAILING_STOP%' THEN 'TRAILING_STOP'
      WHEN signal_reason LIKE '시간 초과 청산%' THEN 'TIME_STOP'
      WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS'
      WHEN signal_reason LIKE '%익절%' THEN 'TAKE_PROFIT'
      WHEN signal_reason LIKE '기간 종료 강제청산%' THEN 'FORCED_END'
      ELSE 'STRATEGY_SELL'
    END AS exit_type
  FROM ordered_trades
  WHERE side = 'SELL' AND prev_side = 'BUY'
)
SELECT
  timeframe AS tf,
  exit_type,
  count(*) AS trades,
  round(100.0 * count(*) / SUM(count(*)) OVER (PARTITION BY timeframe), 1) AS share_pct,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(SUM(net_pnl)::numeric, 0) AS sum_net_pnl_krw,
  round(AVG(net_pnl)::numeric, 0) AS avg_net_pnl_krw,
  round(AVG(held_hours)::numeric, 1) AS avg_hold_h
FROM paired
GROUP BY timeframe, exit_type
ORDER BY timeframe, trades DESC;

-- 5-C. 타임프레임 × 진입 레짐별 건수·승률·PF·순손익
WITH latest_runs AS (
  SELECT DISTINCT ON (r.timeframe, r.strategy_name, r.coin_pair)
    r.id AS run_id, r.timeframe
  FROM backtest_run r
  WHERE r.is_walk_forward = false
    AND r.timeframe IN ('M15', 'H1')
    AND r.exit_rules_version = 6
    AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.timeframe, r.strategy_name, r.coin_pair, r.id DESC
),
ordered_trades AS (
  SELECT
    lr.timeframe,
    t.side,
    COALESCE(t.pnl, 0) AS net_pnl,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    LAG(t.market_regime) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_regime
  FROM backtest_trade t
  JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
)
SELECT
  timeframe AS tf,
  COALESCE(entry_regime, 'UNKNOWN') AS entry_regime,
  count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(
    SUM(CASE WHEN net_pnl > 0 THEN net_pnl ELSE 0 END)
    / NULLIF(ABS(SUM(CASE WHEN net_pnl < 0 THEN net_pnl ELSE 0 END)), 0),
    2
  ) AS net_pf,
  round(SUM(net_pnl)::numeric, 0) AS sum_net_pnl_krw
FROM ordered_trades
WHERE side = 'SELL' AND prev_side = 'BUY'
GROUP BY timeframe, COALESCE(entry_regime, 'UNKNOWN')
ORDER BY timeframe, trades DESC;

COMMIT;
SQL

echo ""
echo "=== M15 vs H1 v6 비교 리포트 출력 완료 ==="
"@

$normalized = $remoteScript -replace "`r`n", "`n"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$b64 = [Convert]::ToBase64String($utf8NoBom.GetBytes($normalized))
$tmpRemote = "/tmp/compare_m15_h1_v6_" + [Guid]::NewGuid().ToString("N") + ".sh"
$remoteCmd = "tr -d '\r\n' | base64 -d > '$tmpRemote' && bash '$tmpRemote'; rc=`$?; rm -f '$tmpRemote'; exit `$rc"

if ([string]::IsNullOrWhiteSpace($SavePath)) {
    $b64 | & ssh -p $Port "${UserName}@${HostName}" $remoteCmd | Out-Host
    $rc = $LASTEXITCODE
} else {
    $output = $b64 | & ssh -p $Port "${UserName}@${HostName}" $remoteCmd
    $rc = $LASTEXITCODE
    $output | Out-Host
    $dir = Split-Path -Parent $SavePath
    if (-not [string]::IsNullOrWhiteSpace($dir) -and -not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    [System.IO.File]::WriteAllLines($SavePath, ($output | ForEach-Object { "$_" }), $utf8NoBom)
    Write-Host "리포트 저장 완료: $SavePath" -ForegroundColor Green
}

if ($rc -ne 0) {
    throw "M15 vs H1 비교 리포트 실행 중 오류 발생 (exit=$rc)"
}
