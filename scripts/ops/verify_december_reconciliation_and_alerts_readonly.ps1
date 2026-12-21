<#
.SYNOPSIS
    12월 말 평가 전 FD04 알림 전달·실거래 정산 대조·0원 CLOSED 포지션 원인 1-SSH 읽기 전용 점검 스크립트.

.DESCRIPTION
    FD08 공용 실행 경계(lib/ops_exec_guard.ps1)를 통해 단일 SSH + 단일
    BEGIN TRANSACTION READ ONLY ... ROLLBACK 안에서 아래 5개 항목을 정밀 확인한다:
      [1/5] 12월 telegram_notification_log 유형별 성공/실패 집계 및 최근 실패 상세(있을 경우)
      [2/5] 최근 LookbackHours(기본 72시간) 실거래 CLOSED/OPEN/CLOSING 포지션 상세
            (예: DYNAMIC #96 07:05 0원 CLOSED 포지션의 exit_reason=ENTRY_REJECTED 여부 확인)
      [3/5] 실거래(LIVE·DYNAMIC REAL) 수량·잔액·FD02 원장·미해결 불일치(order_settlement_discrepancy)·
            미완료 정리(position_cleanup) 통합 정산 대조
      [4/5] 12월 실거래 누적 매수 원가+수수료 집계 (시험 누적 한도 50,000원 대비 참고치, prior 별도)
      [5/5] 최근 LookbackHours daily_health_snapshot 및 EXCHANGE_OUTAGE/EMERGENCY 알림 타임라인

    🔴 보호 66세션(PAPER #522..587)은 본 스크립트에서 아예 조회하지 않는다(실거래·공통 건전성·알림만 조회,
       telegram_notification_log는 보호 세션 라벨/본문을 제외).

.EXAMPLE
    .\scripts\ops\verify_december_reconciliation_and_alerts_readonly.ps1 -DryRun
    .\scripts\ops\verify_december_reconciliation_and_alerts_readonly.ps1 -SavePath docs\evidence\december-reconciliation-alerts-20261222.txt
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
    [int]$LookbackHours = 72,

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

if ($PeriodStartKst -notmatch '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\z') {
    throw "PeriodStartKst 형식이 올바르지 않습니다(YYYY-MM-DD HH:MM:SS 필요): $PeriodStartKst"
}
[void][datetime]::ParseExact($PeriodStartKst, "yyyy-MM-dd HH:mm:ss", $null)
if ($LookbackHours -lt 1 -or $LookbackHours -gt 744) {
    throw "LookbackHours는 1~744 범위여야 합니다: $LookbackHours"
}

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"
echo "========================================================================"
echo "  12월 알림 전달·실거래 정산 대조 통합 점검 (1-SSH, 100% READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  누적 기준 (KST): __PERIOD_START_KST__ 이후 / 상세 구간: 최근 __LOOKBACK_HOURS__시간"
echo "========================================================================"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 \
  -v p_start_kst='__PERIOD_START_KST__' \
  -v lookback_h='__LOOKBACK_HOURS__' <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/5-A] 12월 텔레그램 알림(telegram_notification_log) 유형별 전달률 (보호 세션 라벨 제외) ==='
SELECT type,
       count(*) AS total_cnt,
       count(*) FILTER (WHERE success) AS ok_cnt,
       count(*) FILTER (WHERE NOT success) AS fail_cnt,
       to_char(MIN(sent_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS first_kst,
       to_char(MAX(sent_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS latest_kst
FROM telegram_notification_log
WHERE sent_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  AND COALESCE(session_label, '') !~ 'PAPER\s*#?(52[2-9]|5[3-7][0-9]|58[0-7])\b'
GROUP BY type
ORDER BY fail_cnt DESC, type;

\echo ''
\echo '=== [1/5-B] 12월 텔레그램 전송 실패 최근 15건 (본문 길이·라벨만, 보호 세션 제외) ==='
SELECT id,
       to_char(sent_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS sent_kst,
       type,
       COALESCE(session_label, '-') AS session_label,
       length(COALESCE(message_text, '')) AS msg_len
FROM telegram_notification_log
WHERE sent_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  AND NOT success
  AND COALESCE(session_label, '') !~ 'PAPER\s*#?(52[2-9]|5[3-7][0-9]|58[0-7])\b'
ORDER BY sent_at DESC
LIMIT 15;

\echo ''
\echo '=== [2/5] 최근 실거래 포지션 상세 (열림/청산중 전체 + 최근 LookbackHours 종료, exit_reason 확인) ==='
SELECT p.id, p.session_kind AS kind, p.session_id AS sid, p.coin_pair, p.status,
       COALESCE(p.exit_reason, '-') AS exit_reason,
       round(COALESCE(p.size, 0)::numeric, 8) AS size,
       round(COALESCE(p.invested_krw, 0)::numeric, 2) AS invested_krw,
       round(COALESCE(p.realized_pnl, 0)::numeric, 2) AS realized_pnl,
       round(COALESCE(p.position_fee, 0)::numeric, 2) AS fee_krw,
       to_char(p.opened_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS opened_kst,
       to_char(p.closed_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS closed_kst
FROM position p
WHERE p.session_kind IN ('LIVE', 'DYNAMIC')
  AND (
    p.status IN ('OPEN', 'CLOSING')
    OR p.closed_at >= NOW() - make_interval(hours => :lookback_h)
    OR p.opened_at >= NOW() - make_interval(hours => :lookback_h)
  )
ORDER BY COALESCE(p.closed_at, p.opened_at) DESC, p.id DESC
LIMIT 20;

\echo ''
\echo '=== [3/5-A] 실거래(RUNNING) 수량·잔액·FD02 원장 통합 정산 대조 ==='
WITH rs AS (
  SELECT 'LIVE'::text AS kind, id, status, initial_capital, available_krw, total_asset_krw
  FROM live_trading_session WHERE status = 'RUNNING'
  UNION ALL
  SELECT 'DYNAMIC'::text AS kind, id, status, initial_capital, available_krw, total_asset_krw
  FROM dynamic_session WHERE status = 'RUNNING' AND trading_mode <> 'PAPER'
),
ord_qty AS (
  SELECT o.session_kind AS kind, o.session_id AS sid,
         COALESCE(SUM(o.filled_quantity) FILTER (WHERE o.side = 'BUY'), 0)
         - COALESCE(SUM(o.filled_quantity) FILTER (WHERE o.side = 'SELL'), 0) AS net_order_qty
  FROM "order" o
  WHERE o.session_kind IN ('LIVE', 'DYNAMIC')
  GROUP BY o.session_kind, o.session_id
),
pos_qty AS (
  SELECT p.session_kind AS kind, p.session_id AS sid,
         COALESCE(SUM(p.size) FILTER (WHERE p.status IN ('OPEN', 'CLOSING')), 0) AS held_pos_qty,
         count(*) FILTER (WHERE p.status IN ('OPEN', 'CLOSING')) AS open_closing_cnt
  FROM position p
  WHERE p.session_kind IN ('LIVE', 'DYNAMIC')
  GROUP BY p.session_kind, p.session_id
),
ledger_last AS (
  SELECT DISTINCT ON (session_kind, session_id)
         session_kind AS kind, session_id AS sid, available_after_krw,
         to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS ledger_kst
  FROM capital_ledger_event
  WHERE session_kind IN ('LIVE', 'DYNAMIC')
  ORDER BY session_kind, session_id, id DESC
)
SELECT rs.kind, rs.id AS sid, rs.status,
       round(rs.initial_capital::numeric, 2) AS init_krw,
       round(rs.available_krw::numeric, 2) AS avail_krw,
       round(l.available_after_krw::numeric, 2) AS ledger_after_krw,
       round((rs.available_krw - l.available_after_krw)::numeric, 2) AS avail_vs_ledger,
       COALESCE(pq.open_closing_cnt, 0) AS open_pos,
       round(COALESCE(oq.net_order_qty, 0)::numeric, 8) AS net_ord_qty,
       round(COALESCE(pq.held_pos_qty, 0)::numeric, 8) AS held_pos_qty,
       round((COALESCE(oq.net_order_qty, 0) - COALESCE(pq.held_pos_qty, 0))::numeric, 8) AS qty_diff,
       COALESCE(l.ledger_kst, '-') AS last_ledger_kst
FROM rs
LEFT JOIN ord_qty oq ON oq.kind = rs.kind AND oq.sid = rs.id
LEFT JOIN pos_qty pq ON pq.kind = rs.kind AND pq.sid = rs.id
LEFT JOIN ledger_last l ON l.kind = rs.kind AND l.sid = rs.id
ORDER BY rs.kind, rs.id;

\echo ''
\echo '=== [3/5-B] 미해결 정산 불일치 · 미완료 정리 · 미결 주문 전역 건수 ==='
SELECT
  (SELECT count(*) FROM order_settlement_discrepancy WHERE resolved_at IS NULL) AS open_discrepancies,
  (SELECT count(*) FROM position_cleanup WHERE done_at IS NULL) AS pending_cleanups,
  (SELECT count(*) FROM "order" WHERE session_kind IN ('LIVE', 'DYNAMIC')
      AND state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')) AS unresolved_real_orders,
  (SELECT count(*) FROM "order" WHERE session_kind IN ('LIVE', 'DYNAMIC') AND fill_accounting_pending) AS accounting_pending_orders,
  (SELECT count(*) FROM "order" WHERE session_kind IN ('LIVE', 'DYNAMIC') AND COALESCE(filled_quantity, 0) > 0
      AND (reported_executed_funds <> applied_executed_funds OR reported_paid_fee <> applied_paid_fee)) AS reported_ne_applied;

\echo ''
\echo '=== [4/5] 12월 실거래 누적 매수 원가+수수료 (50,000원 시험 한도 참고 — prior 별도) ==='
SELECT o.session_kind AS kind, o.session_id AS sid,
       count(*) FILTER (WHERE o.side = 'BUY' AND COALESCE(o.filled_quantity, 0) > 0) AS buy_fills,
       round(COALESCE(SUM(o.applied_executed_funds + o.applied_paid_fee) FILTER (WHERE o.side = 'BUY' AND COALESCE(o.filled_quantity, 0) > 0), 0)::numeric, 2) AS dec_buy_cost_krw
FROM "order" o
WHERE o.session_kind IN ('LIVE', 'DYNAMIC')
  AND o.created_at >= (:'p_start_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY o.session_kind, o.session_id
ORDER BY o.session_kind, o.session_id;

\echo ''
\echo '=== [5/5] 최근 LookbackHours 운영 건전성 및 장애/비상 알림 타임라인 ==='
SELECT to_char(checked_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS checked_kst,
       status, trigger_source, balance_mismatch_count AS bal_mis,
       order_sequence_gap AS seq_gap, ghost_position_count AS ghost, stuck_position_count AS stuck,
       COALESCE(error_type, '-') AS error_type
FROM daily_health_snapshot
WHERE checked_at >= NOW() - make_interval(hours => :lookback_h)
ORDER BY checked_at DESC
LIMIT 10;

SELECT to_char(sent_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS sent_kst,
       type, success, COALESCE(session_label, '-') AS session_label
FROM telegram_notification_log
WHERE sent_at >= NOW() - make_interval(hours => :lookback_h)
  AND type IN ('EXCHANGE_DOWN','EXCHANGE_RECOVERED','EXCHANGE_OUTAGE_HOLD','EXCHANGE_OUTAGE_HOLD_RELEASED','LIVE_EMERGENCY','DYN_EMERGENCY','HEALTH_CHECK_ALERT','WATCHDOG_ALERT','SESSION_STOP')
  AND COALESCE(session_label, '') !~ 'PAPER\s*#?(52[2-9]|5[3-7][0-9]|58[0-7])\b'
ORDER BY sent_at DESC
LIMIT 20;

ROLLBACK;
SQL
'@

$remoteScript = $remoteScript.Replace("__PERIOD_START_KST__", $PeriodStartKst)
$remoteScript = $remoteScript.Replace("__LOOKBACK_HOURS__", "$LookbackHours")

$res = Invoke-OpsRemoteBashReadOnly -ScriptText $remoteScript -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -DryRun:$DryRun -TestMode:$TestMode

if (-not $DryRun -and -not [string]::IsNullOrEmpty($res.Output)) {
    Write-Host $res.Output
}

if (-not [string]::IsNullOrWhiteSpace($SavePath)) {
    $toSave = if ($DryRun) { $res.ScriptText } else { $res.Output }
    $saved = Save-OpsReportUtf8 -Path $SavePath -Text $toSave
    Write-Host "[INFO] 알림·정산 대조 점검 리포트 저장 완료: $saved" -ForegroundColor Gray
}

if ($res.ExitCode -ne 0) {
    throw "알림·정산 대조 점검 실패 (exit=$($res.ExitCode))"
}

if ($DryRun) {
    Write-Host "[PASS] 12월 알림·정산 대조 점검 DryRun 완료 (SSH 호출 0회)" -ForegroundColor Green
} else {
    Write-Host "[PASS] 12월 알림·정산 대조 점검 완료" -ForegroundColor Green
}
return $res
