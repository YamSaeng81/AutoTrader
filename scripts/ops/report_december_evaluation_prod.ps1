<#
.SYNOPSIS
    12월 말 종합 평가용 1-SSH 읽기 전용 통합 집계 스크립트 (FD08 실행 경계 연동).

.DESCRIPTION
    DECEMBER_SMALL_LIVE_PLAN.md §3·§5 평가 원칙에 따라 단일 SSH + 단일
    BEGIN TRANSACTION READ ONLY ... ROLLBACK 안에서 아래 7개 영역을 집계한다:
      [1/7] 12월 실거래 세션 전수 현황 (LIVE + DYNAMIC REAL, 정지·실패·무거래 포함)
      [2/7] 실거래 포지션·자연/강제 청산 분리·체결 비용 및 미결 주문 점검
      [3/7] FD02 자금 원장(capital_ledger_event) 체인 정합성 점검
      [4/7] FD03 자산 곡선(session_equity_snapshot) 12월 추이·최대 낙폭·미판정 공백
      [5/7] FD13 판단 흐름(strategy_log)·체결 드리프트(execution_drift_log) 요약
      [6/7] 전향 모의 3트랙(H1 A/B #607..624 · Arm C #625..633 · Alpha #6 #634..637) 현황
      [7/7] 운영 건전성(daily_health_snapshot)·BTC 12월 기준선·보호 66세션 상태 건수만

    🔴 보호 66세션(PAPER #522..587)의 성과·금액·손익은 모든 섹션에서 이중 제외(NOT BETWEEN 522 AND 587)한다.
    운영 DB·컨테이너·설정을 일절 변경하지 않는다.

.EXAMPLE
    .\scripts\ops\report_december_evaluation_prod.ps1 -DryRun
    .\scripts\ops\report_december_evaluation_prod.ps1 -SavePath docs\evidence\december-evaluation-20261231.txt
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SshHost = $(if ($env:PROD_SSH_HOST) { $env:PROD_SSH_HOST } else { "yhpapa.iptime.org" }),

    [Parameter(Mandatory = $false)]
    [int]$SshPort = $(if ($env:PROD_SSH_PORT) { [int]$env:PROD_SSH_PORT } else { 1822 }),

    [Parameter(Mandatory = $false)]
    [string]$SshUser = $(if ($env:PROD_SSH_USER) { $env:PROD_SSH_USER } else { "manicstr" }),

    [Parameter(Mandatory = $false)]
    [string]$PeriodStartKst = "2026-12-01 00:00:00",

    [Parameter(Mandatory = $false)]
    [string]$PeriodEndKst = "2027-01-01 00:00:00",

    [Parameter(Mandatory = $false)]
    [string]$SavePath = "",

    [Parameter(Mandatory = $false)]
    [switch]$DryRun,

    [Parameter(Mandatory = $false)]
    [switch]$TestMode
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib/ops_exec_guard.ps1")
Initialize-OpsUtf8Console

Assert-OpsTargetSafe -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -TestMode:$TestMode

$tsPattern = '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\z'
if ($PeriodStartKst -notmatch $tsPattern) {
    throw "PeriodStartKst 형식이 올바르지 않습니다(YYYY-MM-DD HH:MM:SS 필요): $PeriodStartKst"
}
if ($PeriodEndKst -notmatch $tsPattern) {
    throw "PeriodEndKst 형식이 올바르지 않습니다(YYYY-MM-DD HH:MM:SS 필요): $PeriodEndKst"
}
if ([datetime]::ParseExact($PeriodStartKst, "yyyy-MM-dd HH:mm:ss", $null) -ge [datetime]::ParseExact($PeriodEndKst, "yyyy-MM-dd HH:mm:ss", $null)) {
    throw "PeriodStartKst는 PeriodEndKst보다 이전 시각이어야 합니다: $PeriodStartKst >= $PeriodEndKst"
}

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"
echo "========================================================================"
echo "  12월 말 종합 평가 통합 리포트 (1-SSH, 100% READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  평가 구간 (KST): __PERIOD_START_KST__ ~ __PERIOD_END_KST__"
echo "========================================================================"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 \
  -v p_start_kst='__PERIOD_START_KST__' \
  -v p_end_kst='__PERIOD_END_KST__' \
  -v t0_ab_kst='2026-12-15 08:29:00' \
  -v t0_vt_kst='2026-12-15 12:58:00' \
  -v t0_a6_kst='2026-12-16 22:52:33' <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/7] 12월 실거래 세션 전수 현황 (LIVE + DYNAMIC REAL, 중단·무거래 포함) ==='
WITH real_sessions AS (
  SELECT 'LIVE'::text AS kind, id, status, strategy_type, coin_pair, timeframe,
         initial_capital, available_krw, total_asset_krw, started_at, stopped_at, created_at
  FROM live_trading_session
  WHERE COALESCE(started_at, created_at) < (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND (stopped_at IS NULL OR stopped_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul'))
    AND NOT (status <> 'RUNNING' AND stopped_at IS NULL AND COALESCE(started_at, created_at) < (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul'))
  UNION ALL
  SELECT 'DYNAMIC'::text AS kind, id, status, strategy_type, COALESCE(current_coin_pair, '-') AS coin_pair, timeframe,
         initial_capital, available_krw, total_asset_krw, started_at, stopped_at, created_at
  FROM dynamic_session
  WHERE trading_mode <> 'PAPER'
    AND COALESCE(started_at, created_at) < (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND (stopped_at IS NULL OR stopped_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul'))
    AND NOT (status <> 'RUNNING' AND stopped_at IS NULL AND COALESCE(started_at, created_at) < (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul'))
)
SELECT s.kind, s.id, s.status, s.strategy_type, s.coin_pair, s.timeframe,
       round(s.initial_capital::numeric, 0) AS init_krw,
       round(s.available_krw::numeric, 0) AS avail_krw,
       round(s.total_asset_krw::numeric, 0) AS asset_krw,
       round((s.total_asset_krw - s.initial_capital)::numeric, 2) AS eq_diff_krw,
       to_char(s.started_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS started_kst,
       to_char(s.stopped_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS stopped_kst,
       (SELECT count(*) FROM position p WHERE p.session_kind = s.kind AND p.session_id = s.id AND p.status = 'OPEN') AS open_cnt,
       (SELECT count(*) FROM position p WHERE p.session_kind = s.kind AND p.session_id = s.id AND p.status = 'CLOSING') AS closing_cnt,
       (SELECT count(*) FROM position p WHERE p.session_kind = s.kind AND p.session_id = s.id AND p.status = 'CLOSED'
          AND p.opened_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
          AND p.opened_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS closed_cnt
FROM real_sessions s
ORDER BY s.kind, s.id;

\echo ''
\echo '=== [2/7-A] 실거래 포지션·자연/강제 청산 분리 요약 (평가 구간 내 진입/청산) ==='
SELECT p.session_kind AS kind, p.session_id AS sid,
       count(*) FILTER (WHERE p.status = 'CLOSED') AS closed_cnt,
       count(*) FILTER (WHERE p.status = 'OPEN') AS open_cnt,
       count(*) FILTER (WHERE p.status = 'CLOSING') AS closing_cnt,
       count(*) FILTER (WHERE p.status = 'CLOSED' AND COALESCE(p.realized_pnl, 0) > 0) AS wins,
       round(COALESCE(SUM(p.realized_pnl) FILTER (WHERE p.status = 'CLOSED'), 0)::numeric, 2) AS realized_pnl_krw,
       round(COALESCE(SUM(p.position_fee) FILTER (WHERE p.status = 'CLOSED'), 0)::numeric, 2) AS closed_fee_krw,
       round(COALESCE(SUM(p.position_fee), 0)::numeric, 2) AS all_fee_krw,
       count(*) FILTER (WHERE p.status = 'CLOSED' AND p.exit_reason IN ('STOP_LOSS','TAKE_PROFIT','TRAILING_STOP','TIME_STOP','STRATEGY_SIGNAL')) AS natural_exits,
       count(*) FILTER (WHERE p.status = 'CLOSED' AND p.exit_reason IN ('FORCED_STOP','BLACK_SWAN')) AS forced_exits,
       count(*) FILTER (WHERE p.status = 'CLOSED' AND (p.exit_reason IS NULL OR p.exit_reason NOT IN ('STOP_LOSS','TAKE_PROFIT','TRAILING_STOP','TIME_STOP','STRATEGY_SIGNAL','FORCED_STOP','BLACK_SWAN'))) AS other_exits,
       round(AVG(EXTRACT(EPOCH FROM (p.closed_at - p.opened_at)) / 3600.0) FILTER (WHERE p.status = 'CLOSED' AND p.closed_at IS NOT NULL AND p.opened_at IS NOT NULL)::numeric, 2) AS avg_hold_h
FROM position p
WHERE p.session_kind IN ('LIVE', 'DYNAMIC')
  AND (
    (p.opened_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul') AND p.opened_at < (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul'))
    OR (p.closed_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul') AND p.closed_at < (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul'))
    OR p.status IN ('OPEN', 'CLOSING')
  )
GROUP BY p.session_kind, p.session_id
ORDER BY p.session_kind, p.session_id;

\echo ''
\echo '=== [2/7-B] 실거래 주문 체결 비용 및 미결/정산 상태 (평가 구간) ==='
SELECT o.session_kind AS kind, o.session_id AS sid,
       count(*) AS total_orders,
       count(*) FILTER (WHERE o.side = 'BUY' AND COALESCE(o.filled_quantity, 0) > 0) AS buy_fills,
       count(*) FILTER (WHERE o.side = 'SELL' AND COALESCE(o.filled_quantity, 0) > 0) AS sell_fills,
       round(COALESCE(SUM(o.applied_executed_funds) FILTER (WHERE o.side = 'BUY' AND COALESCE(o.filled_quantity, 0) > 0), 0)::numeric, 2) AS buy_funds_krw,
       round(COALESCE(SUM(o.applied_paid_fee) FILTER (WHERE o.side = 'BUY' AND COALESCE(o.filled_quantity, 0) > 0), 0)::numeric, 2) AS buy_fee_krw,
       round(COALESCE(SUM(o.applied_executed_funds) FILTER (WHERE o.side = 'SELL' AND COALESCE(o.filled_quantity, 0) > 0), 0)::numeric, 2) AS sell_funds_krw,
       round(COALESCE(SUM(o.applied_paid_fee) FILTER (WHERE o.side = 'SELL' AND COALESCE(o.filled_quantity, 0) > 0), 0)::numeric, 2) AS sell_fee_krw,
       count(*) FILTER (WHERE o.state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')) AS unresolved_cnt,
       count(*) FILTER (WHERE o.fill_accounting_pending) AS acct_pending_cnt
FROM "order" o
WHERE o.session_kind IN ('LIVE', 'DYNAMIC')
  AND o.created_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  AND o.created_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY o.session_kind, o.session_id
ORDER BY o.session_kind, o.session_id;

\echo ''
\echo '=== [3/7] FD02 자금 원장(capital_ledger_event) 체인 정합성 점검 ==='
WITH ordered AS (
  SELECT id, session_kind, session_id, event_type, delta_available_krw, available_before_krw, available_after_krw,
         row_number() OVER (PARTITION BY session_kind, session_id ORDER BY id ASC) AS rn_first,
         row_number() OVER (PARTITION BY session_kind, session_id ORDER BY id DESC) AS rn_last
  FROM capital_ledger_event
  WHERE session_kind IN ('LIVE', 'DYNAMIC')
    AND created_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND created_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
agg AS (
  SELECT session_kind AS kind, session_id AS sid,
         count(*) AS event_cnt,
         count(*) FILTER (WHERE available_before_krw IS NULL OR available_after_krw IS NULL) AS null_anchor_cnt,
         MAX(available_before_krw) FILTER (WHERE rn_first = 1) AS first_before_krw,
         SUM(delta_available_krw) AS sum_delta_krw,
         MAX(available_after_krw) FILTER (WHERE rn_last = 1) AS last_after_krw
  FROM ordered
  GROUP BY session_kind, session_id
),
cur_bal AS (
  SELECT 'LIVE'::text AS kind, id AS sid, available_krw FROM live_trading_session
  UNION ALL
  SELECT 'DYNAMIC'::text AS kind, id AS sid, available_krw FROM dynamic_session WHERE trading_mode <> 'PAPER'
)
SELECT a.kind, a.sid, a.event_cnt, a.null_anchor_cnt,
       round(a.first_before_krw::numeric, 2) AS first_before,
       round(a.sum_delta_krw::numeric, 2) AS sum_delta,
       round(a.last_after_krw::numeric, 2) AS last_after,
       round(((a.first_before_krw + a.sum_delta_krw) - a.last_after_krw)::numeric, 4) AS chain_diff,
       round((c.available_krw - a.last_after_krw)::numeric, 2) AS vs_session_avail
FROM agg a
LEFT JOIN cur_bal c ON c.kind = a.kind AND c.sid = a.sid
ORDER BY a.kind, a.sid;

\echo ''
\echo '=== [4/7] FD03 자산 곡선(session_equity_snapshot) 12월 추이·최대 낙폭·미판정 공백 ==='
WITH snaps AS (
  SELECT session_kind, session_id, granularity, bucket_at, equity_krw, judged,
         MAX(equity_krw) OVER (
           PARTITION BY session_kind, session_id
           ORDER BY bucket_at ASC
           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
         ) AS running_peak_krw,
         row_number() OVER (PARTITION BY session_kind, session_id ORDER BY bucket_at DESC) AS rn_last
  FROM session_equity_snapshot
  WHERE session_kind IN ('LIVE', 'DYNAMIC')
    AND granularity = 'M1'
    AND bucket_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND bucket_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
)
SELECT session_kind AS kind, session_id AS sid,
       count(*) AS snap_cnt,
       count(*) FILTER (WHERE judged) AS judged_cnt,
       count(*) FILTER (WHERE NOT judged) AS unjudged_cnt,
       round(MIN(equity_krw) FILTER (WHERE judged)::numeric, 2) AS min_eq_krw,
       round(MAX(equity_krw) FILTER (WHERE judged)::numeric, 2) AS max_eq_krw,
       round(MAX(equity_krw) FILTER (WHERE rn_last = 1)::numeric, 2) AS latest_eq_krw,
       round(MAX(CASE WHEN judged AND running_peak_krw > 0 THEN 100.0 * (running_peak_krw - equity_krw) / running_peak_krw ELSE NULL END)::numeric, 3) AS max_dd_pct,
       to_char(MIN(bucket_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS first_kst,
       to_char(MAX(bucket_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS last_kst
FROM snaps
GROUP BY session_kind, session_id
ORDER BY session_kind, session_id;

\echo ''
\echo '=== [5/7-A] FD13 실거래 판단 흐름(strategy_log) 요약 ==='
SELECT session_type AS kind, session_id AS sid,
       count(*) AS total_evals,
       count(*) FILTER (WHERE signal = 'BUY') AS buy_sig,
       count(*) FILTER (WHERE signal = 'SELL') AS sell_sig,
       count(*) FILTER (WHERE signal = 'HOLD') AS hold_sig,
       count(*) FILTER (WHERE was_executed) AS executed_cnt,
       count(*) FILTER (WHERE blocked_reason IS NOT NULL AND blocked_reason <> '') AS blocked_cnt
FROM strategy_log
WHERE session_type IN ('LIVE', 'DYNAMIC')
  AND created_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  AND created_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY session_type, session_id
ORDER BY session_type, session_id;

\echo ''
\echo '=== [5/7-B] FD13 체결 드리프트(execution_drift_log) 요약 (실거래) ==='
SELECT COALESCE(session_kind, 'UNKNOWN') AS kind, session_id AS sid, side,
       count(*) AS samples,
       count(order_id) AS with_order_id,
       round(AVG(slippage_pct)::numeric, 4) AS avg_slip_pct,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY slippage_pct))::numeric, 4) AS p50_slip_pct,
       round(MAX(ABS(slippage_pct))::numeric, 4) AS max_abs_slip_pct
FROM execution_drift_log
WHERE COALESCE(session_kind, '') IN ('LIVE', 'DYNAMIC')
  AND executed_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  AND executed_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY COALESCE(session_kind, 'UNKNOWN'), session_id, side
ORDER BY kind, sid, side;

\echo ''
\echo '=== [6/7-A] 전향 모의 Track A: H1 A/B 9쌍 (#607..615 ON vs #616..624 OFF, 보호 522..587 제외) ==='
WITH ab_sessions AS (
  SELECT id,
    CASE WHEN id BETWEEN 607 AND 615 THEN '1_ON_F1F2' ELSE '2_OFF_CTRL' END AS arm,
    strategy_name, coin_pair, status, initial_capital, total_krw
  FROM paper_trading.virtual_balance
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 607 AND 624
),
closed_pos AS (
  SELECT s.arm, COALESCE(p.realized_pnl, 0) AS pnl_krw,
    CASE WHEN COALESCE(p.invested_krw, 0) > 0 THEN 100.0 * COALESCE(p.realized_pnl, 0) / p.invested_krw ELSE NULL END AS pnl_pct
  FROM paper_trading.position p
  JOIN ab_sessions s ON s.id = p.session_id
  WHERE p.session_id NOT BETWEEN 522 AND 587
    AND p.status = 'CLOSED'
    AND p.opened_at >= (:'t0_ab_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND p.opened_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
)
SELECT e.arm,
       count(*) FILTER (WHERE e.status = 'RUNNING') || '/' || count(*) AS running,
       COALESCE(p.closed_trades, 0) AS closed_trades,
       p.win_pct, p.net_pf, p.exp_pct,
       COALESCE(p.closed_pnl_krw, 0) AS closed_pnl_krw,
       round(SUM(e.total_krw - e.initial_capital)::numeric, 0) AS total_eq_pnl_krw,
       round(100.0 * SUM(e.total_krw - e.initial_capital) / NULLIF(SUM(e.initial_capital), 0), 2) AS eq_ret_pct
FROM ab_sessions e
LEFT JOIN (
  SELECT arm,
         count(*) AS closed_trades,
         round(100.0 * count(*) FILTER (WHERE pnl_krw > 0) / NULLIF(count(*), 0), 1) AS win_pct,
         round(SUM(CASE WHEN pnl_krw > 0 THEN pnl_krw ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN pnl_krw < 0 THEN pnl_krw ELSE 0 END)), 0), 2) AS net_pf,
         round(AVG(pnl_pct)::numeric, 3) AS exp_pct,
         round(SUM(pnl_krw)::numeric, 0) AS closed_pnl_krw
  FROM closed_pos GROUP BY arm
) p ON p.arm = e.arm
GROUP BY e.arm, p.closed_trades, p.win_pct, p.net_pf, p.exp_pct, p.closed_pnl_krw
ORDER BY e.arm;

\echo ''
\echo '=== [6/7-B] 전향 모의 Track B: Arm B (#607..615) vs Arm C VT 2.5% (#625..633, 보호 522..587 제외) ==='
WITH arm_sessions AS (
  SELECT id, '1_ARM_B_F1F2' AS arm, status, initial_capital
  FROM paper_trading.virtual_balance
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 607 AND 615
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
  UNION ALL
  SELECT id, '2_ARM_C_F1F2_VT' AS arm, status, initial_capital
  FROM paper_trading.virtual_balance
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 625 AND 633 AND timeframe = 'H1'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
),
pos_t0 AS (
  SELECT s.arm, p.status, COALESCE(p.invested_krw, 0) AS invested_krw, COALESCE(p.realized_pnl, 0) AS pnl_krw,
         (COALESCE(p.invested_krw, 0) > 0 AND p.invested_krw < s.initial_capital * 0.79) AS scaled_down
  FROM paper_trading.position p
  JOIN arm_sessions s ON s.id = p.session_id
  WHERE p.session_id NOT BETWEEN 522 AND 587
    AND p.opened_at >= (:'t0_vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND p.opened_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
)
SELECT s.arm,
       count(*) FILTER (WHERE s.status = 'RUNNING') || '/' || count(*) AS running,
       COALESCE(p.entries_t0, 0) AS entries_t0,
       COALESCE(p.scaled_down_cnt, 0) AS scaled_down_entries,
       COALESCE(p.closed_trades, 0) AS closed_trades,
       p.avg_inv_krw,
       COALESCE(p.closed_pnl_krw, 0) AS closed_pnl_krw
FROM arm_sessions s
LEFT JOIN (
  SELECT arm,
         count(*) AS entries_t0,
         count(*) FILTER (WHERE scaled_down) AS scaled_down_cnt,
         count(*) FILTER (WHERE status = 'CLOSED') AS closed_trades,
         round(AVG(invested_krw)::numeric, 0) AS avg_inv_krw,
         round(COALESCE(SUM(pnl_krw) FILTER (WHERE status = 'CLOSED'), 0)::numeric, 0) AS closed_pnl_krw
  FROM pos_t0 GROUP BY arm
) p ON p.arm = s.arm
GROUP BY s.arm, p.entries_t0, p.scaled_down_cnt, p.closed_trades, p.avg_inv_krw, p.closed_pnl_krw
ORDER BY s.arm;

\echo ''
\echo '=== [6/7-C] 전향 모의 Track C: Alpha #6 H4_TREND_EXPANSION (#634..637, 보호 522..587 제외) ==='
SELECT v.id, v.coin_pair, v.status,
       (SELECT count(*) FROM paper_trading.position p WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = v.id AND p.status = 'OPEN') AS open_cnt,
       (SELECT count(*) FROM paper_trading.position p WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = v.id AND p.status = 'CLOSED' AND p.opened_at >= (:'t0_a6_kst'::timestamp AT TIME ZONE 'Asia/Seoul') AND p.opened_at < (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS closed_cnt,
       (SELECT round(COALESCE(SUM(p.realized_pnl), 0)::numeric, 0) FROM paper_trading.position p WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = v.id AND p.status = 'CLOSED' AND p.opened_at >= (:'t0_a6_kst'::timestamp AT TIME ZONE 'Asia/Seoul') AND p.opened_at < (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS closed_pnl_krw,
       (SELECT count(*) FROM market_data_cache m WHERE m.coin_pair = v.coin_pair AND m.timeframe = 'H4') AS h4_bars
FROM paper_trading.virtual_balance v
WHERE v.id NOT BETWEEN 522 AND 587
  AND v.id BETWEEN 634 AND 637
  AND v.strategy_name = 'H4_TREND_EXPANSION'
ORDER BY v.id;

\echo ''
\echo '=== [7/7-A] 운영 건전성(daily_health_snapshot) 12월 요약 ==='
SELECT status, trigger_source,
       count(*) AS snap_cnt,
       MAX(balance_mismatch_count) AS max_bal_mis,
       MAX(order_sequence_gap) AS max_seq_gap,
       MAX(ghost_position_count) AS max_ghost,
       MAX(stuck_position_count) AS max_stuck
FROM daily_health_snapshot
WHERE checked_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  AND checked_at <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY status, trigger_source
ORDER BY status, trigger_source;

\echo ''
\echo '=== [7/7-B] 12월 KRW-BTC 단순 보유 비교 기준선 (H1 market_data_cache) ==='
WITH btc_h1 AS (
  SELECT time, open, close,
         row_number() OVER (ORDER BY time ASC) AS rn_first,
         row_number() OVER (ORDER BY time DESC) AS rn_last
  FROM market_data_cache
  WHERE coin_pair = 'KRW-BTC' AND timeframe = 'H1'
    AND time >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
    AND time <  (:'p_end_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
)
SELECT count(*) AS h1_bars,
       to_char(MIN(time) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS first_bar_kst,
       to_char(MAX(time) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS last_bar_kst,
       round(MAX(open) FILTER (WHERE rn_first = 1)::numeric, 0) AS start_open_krw,
       round(MAX(close) FILTER (WHERE rn_last = 1)::numeric, 0) AS end_close_krw,
       round(100.0 * (MAX(close) FILTER (WHERE rn_last = 1) - MAX(open) FILTER (WHERE rn_first = 1))
             / NULLIF(MAX(open) FILTER (WHERE rn_first = 1), 0), 2) AS btc_bh_ret_pct
FROM btc_h1;

\echo ''
\echo '=== [7/7-C] 보호 66세션 (#522..587) 생존 상태 건수만 확인 (성과·금액 열 0조회) ==='
SELECT status, count(*) AS session_cnt
FROM paper_trading.virtual_balance
WHERE id BETWEEN 522 AND 587
GROUP BY status
ORDER BY status;

ROLLBACK;
SQL
'@

$remoteScript = $remoteScript.Replace("__PERIOD_START_KST__", $PeriodStartKst)
$remoteScript = $remoteScript.Replace("__PERIOD_END_KST__", $PeriodEndKst)

$res = Invoke-OpsRemoteBashReadOnly -ScriptText $remoteScript -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -DryRun:$DryRun -TestMode:$TestMode

if (-not $DryRun -and -not [string]::IsNullOrEmpty($res.Output)) {
    Write-Host $res.Output
}

if (-not [string]::IsNullOrWhiteSpace($SavePath)) {
    $toSave = if ($DryRun) { $res.ScriptText } else { $res.Output }
    $saved = Save-OpsReportUtf8 -Path $SavePath -Text $toSave
    Write-Host "[INFO] 12월 종합 평가 리포트 저장 완료: $saved" -ForegroundColor Gray
}

if ($res.ExitCode -ne 0) {
    throw "12월 종합 평가 리포트 조회 실패 (exit=$($res.ExitCode))"
}

if ($DryRun) {
    Write-Host "[PASS] 12월 종합 평가 리포트 DryRun 완료 (SSH 호출 0회)" -ForegroundColor Green
} else {
    Write-Host "[PASS] 12월 종합 평가 리포트 조회 완료" -ForegroundColor Green
}
return $res
