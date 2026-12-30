# FD07 compatibility gate. This script never executes a rollback deployment.
[CmdletBinding()]
param(
    [string]$SshHost = 'yhpapa.iptime.org',
    [string]$SshUser = 'manicstr',
    [int]$SshPort = 1822,
    [string]$ReportPath,
    [switch]$DryRun,
    [switch]$TestMode
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib/ops_exec_guard.ps1')
$remoteScript = @'
set -euo pipefail
cd ~/crypto_trader/AutoTrader
docker compose -f docker-compose.prod.yml exec -T db psql -X -q -A -t -v ON_ERROR_STOP=1 -U trader -d crypto_auto_trader <<'SQL'
\set ON_ERROR_STOP 1
BEGIN TRANSACTION READ ONLY;
SELECT coalesce((SELECT version FROM flyway_schema_history WHERE success AND version IS NOT NULL ORDER BY installed_rank DESC LIMIT 1), 'missing') AS latest_version,
       (SELECT count(*) FROM flyway_schema_history WHERE NOT success) AS failed_migrations
\gset
SELECT 'SCHEMA|latest_version=' || :'latest_version' || '|failed_migrations=' || :'failed_migrations';
SELECT (EXISTS (SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'paper_trading' AND table_name = 'position' AND column_name = 'exit_decided_at'))::int AS v96
\gset
WITH nm AS (
    SELECT id, status FROM paper_trading.virtual_balance
    WHERE strategy_params IS NOT NULL AND strategy_params ->> 'paperExecutionMode' = 'LIVE_ALIGNED'
), pos AS (
    SELECT p.session_id, p.status FROM paper_trading.position p JOIN nm ON nm.id = p.session_id
), rs AS (
    SELECT 'LIVE' AS kind, id, initial_capital, available_krw FROM live_trading_session WHERE status = 'RUNNING'
    UNION ALL
    SELECT 'DYNAMIC', id, initial_capital, available_krw FROM dynamic_session WHERE status = 'RUNNING' AND trading_mode <> 'PAPER'
), qty AS (
    SELECT rs.kind, rs.id,
        (SELECT coalesce(sum(o.filled_quantity) FILTER (WHERE o.side = 'BUY'), 0) - coalesce(sum(o.filled_quantity) FILTER (WHERE o.side = 'SELL'), 0)
                  FROM "order" o WHERE o.session_kind = rs.kind AND o.session_id = rs.id) AS net,
        coalesce((SELECT sum(p.size) FROM position p WHERE p.session_kind = rs.kind AND p.session_id = rs.id AND p.status IN ('OPEN', 'CLOSING')), 0) AS held
    FROM rs
), bal AS (
    SELECT rs.id, rs.available_krw,
        rs.initial_capital
          - coalesce((SELECT sum(o.quantity - round(o.quantity - o.applied_executed_funds - o.applied_paid_fee, 2)) FROM "order" o
                      WHERE o.session_kind = 'LIVE' AND o.session_id = rs.id AND o.side = 'BUY' AND o.filled_quantity > 0), 0)
          + coalesce((SELECT sum(round(o.applied_executed_funds - o.applied_paid_fee, 2)) FROM "order" o
                      WHERE o.session_kind = 'LIVE' AND o.session_id = rs.id AND o.side = 'SELL' AND o.filled_quantity > 0), 0) AS expect
    FROM rs WHERE rs.kind = 'LIVE'
), reasons AS (
    SELECT exit_reason FROM position
    UNION ALL
    SELECT exit_reason FROM paper_trading.position
)
SELECT 'GATE'
    || '|v96=' || :v96
    || '|created=' || (SELECT count(*) FROM nm)
    || '|running=' || (SELECT count(*) FROM nm WHERE status = 'RUNNING')
    || '|odd_session=' || (SELECT count(*) FROM nm WHERE status IS NULL OR status NOT IN ('RUNNING', 'STOPPED'))
    || '|open=' || (SELECT count(*) FROM pos WHERE status = 'OPEN')
    || '|closing=' || (SELECT count(*) FROM pos WHERE status = 'CLOSING')
    || '|odd_position=' || (SELECT count(*) FROM pos WHERE status IS NULL OR status NOT IN ('OPEN', 'CLOSING', 'CLOSED'))
    || '|stopped_with_open=' || (SELECT count(*) FROM pos JOIN nm ON nm.id = pos.session_id WHERE nm.status <> 'RUNNING' AND pos.status = 'OPEN')
    || '|unresolved_orders=' || (SELECT count(*) FROM "order" WHERE state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED'))
    || '|acct_pending=' || (SELECT count(*) FROM "order" WHERE fill_accounting_pending)
    || '|applied_missing=' || (SELECT count(*) FROM "order" WHERE coalesce(filled_quantity, 0) > 0
                                 AND (applied_executed_funds IS NULL OR applied_paid_fee IS NULL OR reported_executed_funds IS NULL OR reported_paid_fee IS NULL))
    || '|reported_ne_applied=' || (SELECT count(*) FROM "order" WHERE coalesce(filled_quantity, 0) > 0
                                 AND (reported_executed_funds <> applied_executed_funds OR reported_paid_fee <> applied_paid_fee))
    || '|cleanup=' || (SELECT count(*) FROM position_cleanup WHERE done_at IS NULL)
    || '|discrepancy=' || (SELECT count(*) FROM order_settlement_discrepancy WHERE resolved_at IS NULL)
    || '|real_closing=' || (SELECT count(*) FROM position WHERE status = 'CLOSING' AND session_kind IN ('LIVE', 'DYNAMIC'))
    || '|real_running=' || (SELECT count(*) FROM rs)
    || '|real_held=' || (SELECT count(*) FROM position WHERE status IN ('OPEN', 'CLOSING') AND session_kind IN ('LIVE', 'DYNAMIC') AND size > 0)
    || '|qty_mismatch=' || (SELECT count(*) FROM qty WHERE net <> held)
    || '|balance_mismatch=' || (SELECT count(*) FROM bal WHERE available_krw IS DISTINCT FROM expect)
    || '|exit_reason_unknown_to_old8=' || (SELECT count(*) FROM reasons WHERE exit_reason IS NOT NULL AND exit_reason NOT IN ('STOP_LOSS','TAKE_PROFIT','TRAILING_STOP','TIME_STOP','STRATEGY_SIGNAL','BLACK_SWAN','FORCED_STOP','UNKNOWN'))
    || '|exit_reason_unknown_to_v103=' || (SELECT count(*) FROM reasons WHERE exit_reason IS NOT NULL AND exit_reason NOT IN ('STOP_LOSS','TAKE_PROFIT','TRAILING_STOP','TIME_STOP','STRATEGY_SIGNAL','BLACK_SWAN','FORCED_STOP','UNKNOWN','ENTRY_REJECTED'))
    AS gate
\gset
SELECT :'gate' AS gate;
\if :v96
SELECT 'DECIDED|closing_without_decided_at='
    || (SELECT count(*) FROM paper_trading.position p
          JOIN paper_trading.virtual_balance v ON v.id = p.session_id
         WHERE v.strategy_params ->> 'paperExecutionMode' = 'LIVE_ALIGNED' AND p.status = 'CLOSING' AND p.exit_decided_at IS NULL)
    AS decided
\gset
\else
SELECT 'DECIDED|closing_without_decided_at=unknown' AS decided
\gset
\endif
SELECT :'decided' AS decided;
SELECT CASE
 WHEN :'latest_version' NOT IN ('103', '104') OR :failed_migrations <> 0 OR :v96 <> 1
   OR EXISTS (SELECT 1 FROM regexp_matches(:'gate', '(exit_reason_unknown_to_old8|exit_reason_unknown_to_v103)=([0-9]+)', 'g') m WHERE m[2]::bigint <> 0)
   OR :'decided' LIKE '%=unknown' THEN 'STOP_INCOMPATIBLE'
 WHEN EXISTS (SELECT 1 FROM regexp_matches(:'gate', '([a-z0-9_]+)=([0-9]+)', 'g') m
              WHERE m[1] NOT IN ('created','v96','exit_reason_unknown_to_old8','exit_reason_unknown_to_v103') AND m[2]::bigint <> 0)
   OR :'decided' <> 'DECIDED|closing_without_decided_at=0' THEN 'STOP_ACTIVE_STATE'
 ELSE 'ROLLBACK_COMPAT_OK' END AS verdict;
ROLLBACK;
SQL
'@
$result = Invoke-OpsRemoteBashReadOnly -ScriptText $remoteScript -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -DryRun:$DryRun -TestMode:$TestMode
if ($ReportPath) {
    $report = if ($DryRun) { $result.ScriptText } else { $result.Output }
    Save-OpsReportUtf8 -Path $ReportPath -Text $report | Out-Null
}
if ($result.ExitCode -ne 0) { throw "Rollback compatibility query failed: $($result.ExitCode)" }
if (-not $DryRun -and $result.Output -notmatch '(?m)^(ROLLBACK_COMPAT_OK|STOP_INCOMPATIBLE|STOP_ACTIVE_STATE)\r?$') { throw 'Missing compatibility verdict' }
$result
