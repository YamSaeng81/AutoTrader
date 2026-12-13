<#
.SYNOPSIS
운영 서버(yhpapa.iptime.org)의 M15 24/7 검증(Job #70 백테스트, Job #71 Walk-Forward, LIVE_ALIGNED M15 모의투자) 및
주말 실거래 무사고 상태를 단일 SSH 접속으로 읽기 전용 종합 리포트로 출력합니다.

.DESCRIPTION
- 100% 읽기 전용(BEGIN TRANSACTION READ ONLY). 서버 파일·DB·세션을 일절 변경하지 않습니다.
- 기존 H1 검증 66세션(ID 522~587)은 RUNNING 상태 건수만 확인하며 중간 성과는 절대 열람하지 않습니다.
- Phase 2 신규 M15 결과만 정확히 집계하기 위해:
  * 백테스트·Walk-Forward: timeframe = 'M15' AND exit_rules_version = 6 AND created_at >= SinceKst (조합별 최신 1건)
  * 모의투자: timeframe = 'M15' AND strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED' AND id NOT BETWEEN 522 AND 587
- API 토큰·비밀번호 등 민감 정보는 일절 출력하거나 저장하지 않습니다.

.EXAMPLE
.\scripts\ops\report_m15_weekend_prod.ps1
.\scripts\ops\report_m15_weekend_prod.ps1 -SavePath .\docs\evidence\m15-weekend-report-20261214.txt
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

# SQL 인젝션/형식 오류 방지를 위해 SinceKst 타임스탬프 형식 엄격 검증
if ($SinceKst -notmatch '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$') {
    throw "SinceKst 형식이 올바르지 않습니다 (예: 2026-12-11 14:10:00): $SinceKst"
}

$remoteScript = @"
set -euo pipefail
cd ~/crypto_trader/AutoTrader

SINCE_KST="$SinceKst"

echo "========================================================================"
echo "  M15 24/7 검증 및 주말 운영 종합 판정 리포트 (READ ONLY)"
echo "  조회 시각 (KST): `$(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  집계 기준 (KST): `$SINCE_KST 이후"
echo "========================================================================"

echo ""
echo "=== [1/6] 운영 인프라 · 백업 · 실거래 주말 무사고 헬스 ==="
curl -fsS http://127.0.0.1:8080/actuator/health
echo ""
docker compose -f docker-compose.prod.yml ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"
echo "--- db-backup 최근 완료 기록 (최대 5건) ---"
docker compose -f docker-compose.prod.yml logs --tail=80 db-backup 2>&1 \
  | grep -E '백업 완료|오류|ERROR|FAIL' | tail -n 5 || echo "(로그 없음)"
echo "--- backend ERROR/OOM 카운트 (최근 72시간) ---"
ERR_CNT=`$(docker compose -f docker-compose.prod.yml logs --since 72h backend 2>&1 \
  | grep -cE 'OutOfMemoryError|Uncaught|ERROR ' || true)
echo "BACKEND_ERROR_LINES_72H=`$ERR_CNT"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe, initial_capital, available_krw
  FROM live_trading_session
 WHERE status = 'RUNNING' AND session_type = 'REAL'
UNION ALL
SELECT 'DYNAMIC' AS kind, id, status, strategy_type, COALESCE(current_coin_pair, '-') AS coin_pair, timeframe, initial_capital, available_krw
  FROM dynamic_session
 WHERE status = 'RUNNING' AND trading_mode = 'REAL'
ORDER BY kind, id;

SELECT
  (SELECT count(*) FROM position p
    LEFT JOIN live_trading_session l ON p.session_kind = 'LIVE' AND l.id = p.session_id
    LEFT JOIN dynamic_session d ON p.session_kind = 'DYNAMIC' AND d.id = p.session_id
   WHERE p.status IN ('OPEN', 'CLOSING')
     AND (l.session_type = 'REAL' OR d.trading_mode = 'REAL')) AS real_open_pos,
  (SELECT count(*) FROM "order" o
    LEFT JOIN live_trading_session l ON o.session_kind = 'LIVE' AND l.id = o.session_id
    LEFT JOIN dynamic_session d ON o.session_kind = 'DYNAMIC' AND d.id = o.session_id
   WHERE o.state IN ('PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED')
     AND (l.session_type = 'REAL' OR d.trading_mode = 'REAL')) AS real_unresolved_ord,
  (SELECT count(*) FROM position_cleanup WHERE done_at IS NULL) AS cleanup_pending,
  (SELECT count(*) FROM order_settlement_discrepancy WHERE resolved_at IS NULL) AS settlement_unresolved;

-- 기존 H1 검증 66세션(522~587): 상태 건수만 확인 (중간 성과 비열람 준수)
SELECT status AS legacy66_status, count(*) AS cnt
  FROM paper_trading.virtual_balance
 WHERE id BETWEEN 522 AND 587
 GROUP BY status
 ORDER BY status;

-- 실거래 LIVE #216 / DYNAMIC #95 주말 전략 로그 요약
SELECT session_type, session_id, signal, was_executed,
       COALESCE(left(blocked_reason, 60), '-') AS blocked_reason,
       count(*) AS cnt,
       to_char(max(created_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS last_kst
  FROM strategy_log
 WHERE ((session_type = 'LIVE' AND session_id = 216)
     OR (session_type = 'DYNAMIC' AND session_id = 95))
   AND created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
 GROUP BY 1, 2, 3, 4, 5
 ORDER BY 1, 2, last_kst DESC;

COMMIT;
SQL

echo ""
echo "=== [2/6] M15 비동기 배치 Job 진행·완료 현황 (Job #70 / #71) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT id,
       job_type,
       status,
       timeframe,
       completed_chunks || '/' || COALESCE(total_chunks::text, '-') AS progress,
       to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst,
       to_char(updated_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS updated_kst,
       ROUND(EXTRACT(EPOCH FROM (updated_at - created_at)) / 60.0, 1) AS elapsed_min,
       LEFT(COALESCE(error_message, '-'), 60) AS err
  FROM backtest_job
 WHERE timeframe = 'M15'
 ORDER BY id DESC
 LIMIT 6;

-- 기준 시각 이후 M15 backtest_run 버전별 누적 건수 확인 (v6 = Phase 2)
SELECT exit_rules_version, COALESCE(is_walk_forward, false) AS is_wf, count(*) AS runs
  FROM backtest_run
 WHERE timeframe = 'M15'
   AND created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
 GROUP BY 1, 2
 ORDER BY 1 DESC NULLS LAST, 2;
COMMIT;
SQL

echo ""
echo "=== [3/6] M15 배치 백테스트 v6 결과 (8코인 × 9전략, exit_rules_version = 6) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH latest_bt AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
           r.id, r.strategy_name, r.coin_pair,
           m.total_return_pct, m.sharpe_ratio, m.profit_factor,
           m.mdd_pct, m.win_rate_pct, m.total_trades
      FROM backtest_run r
      JOIN backtest_metrics m
        ON m.backtest_run_id = r.id AND m.segment = 'FULL'
     WHERE r.timeframe = 'M15'
       AND COALESCE(r.is_walk_forward, false) = false
       AND r.exit_rules_version = 6
       AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
     ORDER BY r.strategy_name, r.coin_pair, r.id DESC
)
SELECT strategy_name,
       count(*) AS coins,
       count(*) FILTER (WHERE total_return_pct > 0) AS pos_coins,
       count(*) FILTER (WHERE profit_factor >= 1.2 AND total_trades >= 20) AS pass_pf12,
       ROUND(AVG(total_return_pct), 2) AS avg_ret_pct,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY total_return_pct)::numeric, 2) AS med_ret_pct,
       ROUND(AVG(sharpe_ratio), 2) AS avg_sharpe,
       ROUND(AVG(profit_factor), 2) AS avg_pf,
       ROUND(AVG(mdd_pct), 2) AS avg_mdd_pct,
       SUM(total_trades) AS sum_trades
  FROM latest_bt
 GROUP BY strategy_name
 ORDER BY avg_pf DESC NULLS LAST, avg_ret_pct DESC NULLS LAST;

WITH latest_bt AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
           r.id, r.strategy_name, r.coin_pair,
           m.total_return_pct, m.sharpe_ratio, m.profit_factor,
           m.mdd_pct, m.win_rate_pct, m.total_trades
      FROM backtest_run r
      JOIN backtest_metrics m
        ON m.backtest_run_id = r.id AND m.segment = 'FULL'
     WHERE r.timeframe = 'M15'
       AND COALESCE(r.is_walk_forward, false) = false
       AND r.exit_rules_version = 6
       AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
     ORDER BY r.strategy_name, r.coin_pair, r.id DESC
)
SELECT strategy_name, coin_pair,
       ROUND(total_return_pct, 2) AS ret_pct,
       ROUND(profit_factor, 2) AS pf,
       ROUND(sharpe_ratio, 2) AS sharpe,
       ROUND(mdd_pct, 2) AS mdd_pct,
       ROUND(win_rate_pct, 1) AS win_pct,
       total_trades AS trades
  FROM latest_bt
 ORDER BY profit_factor DESC NULLS LAST, total_return_pct DESC NULLS LAST
 LIMIT 15;

COMMIT;
SQL

echo ""
echo "=== [4/6] M15 Walk-Forward v6 판정 매트릭스 및 스킵 3종 부활 적격표 ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH latest_wf AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
           r.id,
           r.strategy_name,
           r.coin_pair,
           COALESCE(r.wf_result_json->>'verdict', 'UNKNOWN') AS verdict,
           NULLIF(r.wf_result_json->>'overfittingScore', '')::numeric AS overfit_score,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalReturn', '')::numeric AS oos_ret_pct,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'profitFactor', '')::numeric AS oos_pf,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'sharpeRatio', '')::numeric AS oos_sharpe,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'maxDrawdown', '')::numeric AS oos_mdd_pct,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalTrades', '')::int AS oos_trades
      FROM backtest_run r
     WHERE r.timeframe = 'M15'
       AND r.is_walk_forward = true
       AND r.exit_rules_version = 6
       AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
     ORDER BY r.strategy_name, r.coin_pair, r.id DESC
)
SELECT strategy_name,
       count(*) AS coins,
       count(*) FILTER (WHERE verdict = 'ACCEPTABLE') AS ok,
       count(*) FILTER (WHERE verdict = 'CAUTION') AS caution,
       count(*) FILTER (WHERE verdict = 'OVERFITTING') AS overfit,
       count(*) FILTER (WHERE verdict = 'INSUFFICIENT_DATA') AS insuff,
       ROUND(AVG(oos_ret_pct), 2) AS avg_oos_ret,
       ROUND(AVG(oos_pf), 2) AS avg_oos_pf,
       SUM(COALESCE(oos_trades, 0)) AS sum_oos_trades
  FROM latest_wf
 GROUP BY strategy_name
 ORDER BY ok DESC, avg_oos_pf DESC NULLS LAST, avg_oos_ret DESC NULLS LAST;

-- ACCEPTABLE 통과 조합 전체 목록
WITH latest_wf AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
           r.strategy_name, r.coin_pair,
           COALESCE(r.wf_result_json->>'verdict', 'UNKNOWN') AS verdict,
           NULLIF(r.wf_result_json->>'overfittingScore', '')::numeric AS overfit_score,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalReturn', '')::numeric AS oos_ret_pct,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'profitFactor', '')::numeric AS oos_pf,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'maxDrawdown', '')::numeric AS oos_mdd_pct,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalTrades', '')::int AS oos_trades
      FROM backtest_run r
     WHERE r.timeframe = 'M15'
       AND r.is_walk_forward = true
       AND r.exit_rules_version = 6
       AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
     ORDER BY r.strategy_name, r.coin_pair, r.id DESC
)
SELECT strategy_name, coin_pair, verdict,
       ROUND(oos_ret_pct, 2) AS oos_ret,
       ROUND(oos_pf, 2) AS oos_pf,
       ROUND(oos_mdd_pct, 2) AS oos_mdd,
       oos_trades,
       ROUND(overfit_score, 3) AS ovf
  FROM latest_wf
 WHERE verdict = 'ACCEPTABLE'
 ORDER BY oos_pf DESC NULLS LAST, oos_ret_pct DESC NULLS LAST;

-- 게이트 스킵 3종(COMPOSITE_BREAKOUT, COMPOSITE_REGIME_ROUTER, HEIKIN_ASHI_STOCH) 부활 적격 전용표
WITH latest_wf AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
           r.strategy_name, r.coin_pair,
           COALESCE(r.wf_result_json->>'verdict', 'UNKNOWN') AS verdict,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalReturn', '')::numeric AS oos_ret_pct,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'profitFactor', '')::numeric AS oos_pf,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalTrades', '')::int AS oos_trades
      FROM backtest_run r
     WHERE r.timeframe = 'M15'
       AND r.is_walk_forward = true
       AND r.exit_rules_version = 6
       AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
       AND r.strategy_name IN ('COMPOSITE_BREAKOUT', 'COMPOSITE_REGIME_ROUTER', 'HEIKIN_ASHI_STOCH')
     ORDER BY r.strategy_name, r.coin_pair, r.id DESC
)
SELECT strategy_name AS gated_strategy, coin_pair, verdict,
       ROUND(oos_ret_pct, 2) AS oos_ret,
       ROUND(oos_pf, 2) AS oos_pf,
       oos_trades
  FROM latest_wf
 ORDER BY strategy_name,
          CASE verdict WHEN 'ACCEPTABLE' THEN 1 WHEN 'CAUTION' THEN 2 WHEN 'OVERFITTING' THEN 3 ELSE 4 END,
          oos_pf DESC NULLS LAST;

COMMIT;
SQL

echo ""
echo "=== [5/6] M15 LIVE_ALIGNED 모의투자 18세션 실전 관찰 요약 (기존 H1 66세션 제외) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH m15_sessions AS (
    SELECT vb.id, vb.coin_pair, vb.strategy_name, vb.status,
           vb.initial_capital, vb.total_krw, vb.realized_pnl, vb.started_at,
           ROUND(EXTRACT(EPOCH FROM (NOW() - vb.started_at)) / 3600.0, 1) AS hours,
           ROUND(((vb.total_krw - vb.initial_capital) / NULLIF(vb.initial_capital, 0)) * 100.0, 2) AS ret_pct
      FROM paper_trading.virtual_balance vb
     WHERE vb.timeframe = 'M15'
       AND vb.strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED'
       AND vb.id NOT BETWEEN 522 AND 587
),
ord_stats AS (
    SELECT session_id,
           count(*) FILTER (WHERE side = 'BUY' AND state = 'FILLED') AS buys,
           count(*) FILTER (WHERE side = 'SELL' AND state = 'FILLED') AS sells
      FROM paper_trading."order"
     WHERE session_id IN (SELECT id FROM m15_sessions)
     GROUP BY session_id
),
pos_stats AS (
    SELECT session_id,
           count(*) FILTER (WHERE status = 'OPEN') AS open_pos,
           count(*) FILTER (WHERE status = 'CLOSED') AS closed_pos,
           count(*) FILTER (WHERE status = 'CLOSED' AND realized_pnl > 0) AS win_pos
      FROM paper_trading.position
     WHERE session_id IN (SELECT id FROM m15_sessions)
     GROUP BY session_id
)
-- (a) 전략별 합산 요약
SELECT s.strategy_name,
       count(*) AS sessions,
       MIN(s.hours) AS min_hrs,
       SUM(COALESCE(o.buys, 0)) AS sum_buys,
       SUM(COALESCE(o.sells, 0)) AS sum_sells,
       SUM(COALESCE(p.open_pos, 0)) AS open_pos,
       SUM(COALESCE(p.win_pos, 0)) || '/' || SUM(COALESCE(p.closed_pos, 0)) AS win_closed,
       ROUND(AVG(s.ret_pct), 2) AS avg_ret_pct,
       ROUND(SUM(s.realized_pnl), 0) AS sum_realized_krw
  FROM m15_sessions s
  LEFT JOIN ord_stats o ON o.session_id = s.id
  LEFT JOIN pos_stats p ON p.session_id = s.id
 GROUP BY s.strategy_name
 ORDER BY avg_ret_pct DESC NULLS LAST, sum_buys DESC;

-- (b) 18세션 개별 상세
WITH m15_sessions AS (
    SELECT vb.id, vb.coin_pair, vb.strategy_name, vb.status,
           vb.initial_capital, vb.total_krw, vb.realized_pnl, vb.started_at,
           ROUND(EXTRACT(EPOCH FROM (NOW() - vb.started_at)) / 3600.0, 1) AS hours,
           ROUND(((vb.total_krw - vb.initial_capital) / NULLIF(vb.initial_capital, 0)) * 100.0, 2) AS ret_pct
      FROM paper_trading.virtual_balance vb
     WHERE vb.timeframe = 'M15'
       AND vb.strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED'
       AND vb.id NOT BETWEEN 522 AND 587
),
ord_stats AS (
    SELECT session_id,
           count(*) FILTER (WHERE side = 'BUY' AND state = 'FILLED') AS buys,
           count(*) FILTER (WHERE side = 'SELL' AND state = 'FILLED') AS sells
      FROM paper_trading."order"
     WHERE session_id IN (SELECT id FROM m15_sessions)
     GROUP BY session_id
),
pos_stats AS (
    SELECT session_id,
           count(*) FILTER (WHERE status = 'OPEN') AS open_pos
      FROM paper_trading.position
     WHERE session_id IN (SELECT id FROM m15_sessions)
     GROUP BY session_id
)
SELECT s.id, s.coin_pair, s.strategy_name, s.status, s.hours,
       COALESCE(o.buys, 0) AS buys,
       COALESCE(o.sells, 0) AS sells,
       COALESCE(p.open_pos, 0) AS open_pos,
       s.ret_pct,
       ROUND(s.realized_pnl, 0) AS realized_krw
  FROM m15_sessions s
  LEFT JOIN ord_stats o ON o.session_id = s.id
  LEFT JOIN pos_stats p ON p.session_id = s.id
 ORDER BY s.ret_pct DESC NULLS LAST, s.coin_pair, s.strategy_name;

-- (c) M15 LIVE_ALIGNED 세션 신호·차단 사유 상위 15건
SELECT sl.strategy_name,
       sl.signal,
       sl.was_executed,
       COALESCE(LEFT(sl.blocked_reason, 55), '-') AS blocked_reason,
       count(*) AS cnt,
       to_char(max(sl.created_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS last_kst
  FROM strategy_log sl
 WHERE sl.session_type = 'PAPER'
   AND sl.timeframe = 'M15'
   AND sl.session_id IN (
       SELECT id FROM paper_trading.virtual_balance
        WHERE timeframe = 'M15'
          AND strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED'
          AND id NOT BETWEEN 522 AND 587
   )
 GROUP BY 1, 2, 3, 4
 ORDER BY cnt DESC
 LIMIT 15;

COMMIT;
SQL

echo ""
echo "=== [6/6] 3축 교차 종합 판정표 (백테스트 v6 × Walk-Forward v6 × M15 LIVE_ALIGNED) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -v since_kst="`$SINCE_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

WITH latest_bt AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
           r.strategy_name, r.coin_pair,
           m.total_return_pct, m.profit_factor, m.total_trades
      FROM backtest_run r
      JOIN backtest_metrics m ON m.backtest_run_id = r.id AND m.segment = 'FULL'
     WHERE r.timeframe = 'M15'
       AND COALESCE(r.is_walk_forward, false) = false
       AND r.exit_rules_version = 6
       AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
     ORDER BY r.strategy_name, r.coin_pair, r.id DESC
),
bt_agg AS (
    SELECT strategy_name,
           count(*) FILTER (WHERE profit_factor >= 1.2 AND total_trades >= 20) AS bt_pass_coins,
           ROUND(AVG(profit_factor), 2) AS bt_avg_pf,
           ROUND(AVG(total_return_pct), 2) AS bt_avg_ret
      FROM latest_bt
     GROUP BY strategy_name
),
latest_wf AS (
    SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
           r.strategy_name, r.coin_pair,
           COALESCE(r.wf_result_json->>'verdict', 'UNKNOWN') AS verdict,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalReturn', '')::numeric AS oos_ret,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'profitFactor', '')::numeric AS oos_pf,
           NULLIF(r.wf_result_json->'aggregatedOutSample'->>'totalTrades', '')::int AS oos_trades
      FROM backtest_run r
     WHERE r.timeframe = 'M15'
       AND r.is_walk_forward = true
       AND r.exit_rules_version = 6
       AND r.created_at >= (:'since_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
     ORDER BY r.strategy_name, r.coin_pair, r.id DESC
),
wf_agg AS (
    SELECT strategy_name,
           -- 승격 적격 기준: ACCEPTABLE/CAUTION + OOS 수익률 > 0 + 표본 >= 5 (양쪽 음수 ACCEPTABLE 오탐 제외)
           count(*) FILTER (
               WHERE verdict IN ('ACCEPTABLE', 'CAUTION')
                 AND COALESCE(oos_ret, 0) > 0
                 AND COALESCE(oos_trades, 0) >= 5
           ) AS wf_ok_coins,
           count(*) FILTER (WHERE verdict = 'ACCEPTABLE') AS wf_acc_raw,
           ROUND(AVG(oos_pf), 2) AS wf_avg_oos_pf
      FROM latest_wf
     GROUP BY strategy_name
),
paper_agg AS (
    SELECT vb.strategy_name,
           count(*) AS p_sessions,
           ROUND(AVG(((vb.total_krw - vb.initial_capital) / NULLIF(vb.initial_capital, 0)) * 100.0), 2) AS p_avg_ret
      FROM paper_trading.virtual_balance vb
     WHERE vb.timeframe = 'M15'
       AND vb.strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED'
       AND vb.id NOT BETWEEN 522 AND 587
     GROUP BY vb.strategy_name
),
all_strats AS (
    SELECT strategy_name FROM bt_agg
    UNION SELECT strategy_name FROM wf_agg
    UNION SELECT strategy_name FROM paper_agg
)
SELECT a.strategy_name,
       CASE
         WHEN a.strategy_name IN ('COMPOSITE_MOMENTUM_ICHIMOKU_V2', 'COMPOSITE_MTF_MOMENTUM', 'COMPOSITE_MTF_MOMENTUM_CLOSED') THEN 'GRP_CMI_V2'
         WHEN a.strategy_name IN ('COMPOSITE_MTF_CONFIRMED', 'COMPOSITE_REGIME_ROUTER') THEN 'GRP_ROUTER'
         ELSE '-'
       END AS dup_grp,
       COALESCE(b.bt_pass_coins, 0) AS bt_pf12,
       b.bt_avg_pf,
       b.bt_avg_ret,
       COALESCE(w.wf_ok_coins, 0) AS wf_elig,
       COALESCE(w.wf_acc_raw, 0) AS wf_acc,
       w.wf_avg_oos_pf,
       COALESCE(p.p_sessions, 0) AS paper_cnt,
       p.p_avg_ret,
       CASE
         WHEN COALESCE(w.wf_ok_coins, 0) >= 2 AND COALESCE(b.bt_pass_coins, 0) >= 2 AND COALESCE(p.p_sessions, 0) > 0
           THEN '1차 후보 (모의 검토 후 승격 판단)'
         WHEN COALESCE(w.wf_ok_coins, 0) >= 2 AND COALESCE(p.p_sessions, 0) = 0
           THEN '부활 후보 (게이트 해제 후 모의 착수)'
         WHEN COALESCE(w.wf_ok_coins, 0) >= 1
           THEN '보류 (특정 코인 한정 관찰)'
         ELSE '탈락/대기 (WF 적격 0)'
       END AS recommendation
  FROM all_strats a
  LEFT JOIN bt_agg b ON b.strategy_name = a.strategy_name
  LEFT JOIN wf_agg w ON w.strategy_name = a.strategy_name
  LEFT JOIN paper_agg p ON p.strategy_name = a.strategy_name
 ORDER BY COALESCE(w.wf_ok_coins, 0) DESC, COALESCE(b.bt_pass_coins, 0) DESC, b.bt_avg_pf DESC NULLS LAST;

COMMIT;
SQL

echo ""
echo "=== 종합 판정 리포트 출력 완료 ==="
"@

Write-Host "운영 서버(${UserName}@${HostName}:${Port}) M15 종합 판정 리포트를 조회합니다 (READ ONLY)..." -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor DarkGray

$normalized = $remoteScript -replace "`r`n", "`n"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$b64 = [Convert]::ToBase64String($utf8NoBom.GetBytes($normalized))
$remoteCmd = "tr -d '\r\n' | base64 -d > '/tmp/report_m15_weekend.sh' && bash '/tmp/report_m15_weekend.sh'; rc=`$?; rm -f '/tmp/report_m15_weekend.sh'; exit `$rc"

if ([string]::IsNullOrWhiteSpace($SavePath)) {
    $b64 | & ssh -p $Port "${UserName}@${HostName}" $remoteCmd | Out-Host
    $rc = $LASTEXITCODE
} else {
    $parentDir = Split-Path -Parent $SavePath
    if (-not [string]::IsNullOrWhiteSpace($parentDir) -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $lines = $b64 | & ssh -p $Port "${UserName}@${HostName}" $remoteCmd
    $rc = $LASTEXITCODE
    $lines | Out-Host
    [System.IO.File]::WriteAllLines($SavePath, [string[]]$lines, $utf8NoBom)
    Write-Host "리포트 저장 완료: $SavePath" -ForegroundColor Green
}

if ($rc -ne 0) {
    throw "M15 종합 리포트 조회 실패 (exit=$rc)"
}
