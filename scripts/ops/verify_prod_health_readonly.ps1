<#
.SYNOPSIS
    운영 서버(yhpapa.iptime.org) 통합 읽기 전용 건전성·세션·FD05·백업 1-SSH 점검 스크립트.

.DESCRIPTION
    단일 읽기 전용 SSH 접속으로 다음 6개 축을 한 번에 점검한다 (DB 쓰기 0건, 보호 #522..587 성과 비열람):
      1) 서버 HEAD · Flyway 최신 버전 · Stage-C compose SHA-256 · /actuator/health
      2) 실거래 LIVE #216 이후 · DYNAMIC #95 이후 세션 상태 및 활성 포지션/미결 주문 수
      3) 전향 모의 A/B(#607..624) · Arm C(#625..633) · Alpha #6(H4_TREND_EXPANSION) 상태 요약
      4) 보호 66세션(#522..587)은 비열람 정책에 따라 상태별 건수(COUNT)만 출력
      5) FD05 최근 -Hours(기본 48)시간 건전성 스냅샷 및 브리핑·워치독·비상정지·시세 장애 보류 텔레그램 로그 요약
      ※ 실거래 세션은 시작·정지 시각·가용 원화, 최근 -Hours 시간 주문(방향·상태별)·포지션(열림/최근 청산, 실현 손익)도 출력
      6) DB 백업 최신 파일·.last_success 경과·디스크 사용률 요약

.EXAMPLE
    .\scripts\ops\verify_prod_health_readonly.ps1
    .\scripts\ops\verify_prod_health_readonly.ps1 -Hours 80   # 주말 뒤 월요일 등 48시간보다 긴 공백 확인
    .\scripts\ops\verify_prod_health_readonly.ps1 -SavePath "docs/evidence/prod-health-readonly.txt"
#>
[CmdletBinding()]
param(
    [string]$SshHost = $(if ($env:PROD_SSH_HOST) { $env:PROD_SSH_HOST } else { "yhpapa.iptime.org" }),
    [int]$SshPort = $(if ($env:PROD_SSH_PORT) { [int]$env:PROD_SSH_PORT } else { 1822 }),
    [string]$SshUser = $(if ($env:PROD_SSH_USER) { $env:PROD_SSH_USER } else { "manicstr" }),
    [string]$SavePath = "",
    [ValidateRange(1, 336)]
    [int]$Hours = 48
)

$ErrorActionPreference = "Stop"

if ($SshHost -notmatch '^[a-zA-Z0-9._-]+$' -or $SshUser -notmatch '^[a-zA-Z0-9._-]+$') {
    throw "유효하지 않은 SSH 호스트 또는 사용자 형식입니다."
}
if ($SshPort -lt 1 -or $SshPort -gt 65535) {
    throw "유효하지 않은 SSH 포트입니다: $SshPort"
}

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

echo "========================================================================"
echo "  운영 서버 통합 읽기 전용 점검 (100% READ ONLY)"
echo "  점검 시각(UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "========================================================================"

echo ""
echo "--- [1] Git HEAD · Compose SHA · Backend Health ---"
echo "HEAD=$(git rev-parse --short HEAD)"
echo "COMPOSE_SHA=$(sha256sum docker-compose.prod.yml | awk '{print $1}')"
curl -fsS --max-time 5 http://127.0.0.1:8080/actuator/health || echo "ACTUATOR_HEALTH=UNREACHABLE"
echo ""

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '--- [2] Flyway 최신 버전 ---'
SELECT version, description, success, installed_on
FROM public.flyway_schema_history
ORDER BY installed_rank DESC
LIMIT 3;

\echo ''
\echo '--- [3] 실거래 세션(LIVE #216 이후 · DYNAMIC #95 이후, 새 재개 세션 포함) 및 활성 포지션/미결 주문 ---'
SELECT id, status, strategy_type, coin_pair, timeframe, initial_capital, available_krw,
       to_char(started_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS started_kst,
       to_char(stopped_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS stopped_kst
FROM public.live_trading_session
WHERE id >= 216
ORDER BY id;

SELECT id, status, strategy_type, timeframe, trading_mode, initial_capital, available_krw,
       to_char(started_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS started_kst,
       to_char(stopped_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS stopped_kst
FROM public.dynamic_session
WHERE id >= 95
ORDER BY id;

SELECT
    (SELECT COUNT(*) FROM public.position WHERE status IN ('OPEN', 'CLOSING')) AS real_open_or_closing_pos,
    (SELECT COUNT(*) FROM public."order" WHERE state IN ('PENDING', 'SUBMITTING', 'SUBMITTED', 'PARTIAL', 'PARTIAL_FILLED', 'UNKNOWN')) AS active_or_unknown_orders,
    (SELECT COUNT(*) FROM public."order" WHERE fill_accounting_pending = TRUE) AS pending_accounting_orders;

\echo ''
\echo '--- [3b] 실거래 세션 최근 __HOURS__h 주문(방향·상태별) ---'
SELECT session_kind, session_id, side, state, COUNT(*) AS cnt,
       to_char(MAX(created_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS latest_kst
FROM public."order"
WHERE ((session_kind = 'LIVE' AND session_id >= 216) OR (session_kind = 'DYNAMIC' AND session_id >= 95))
  AND created_at >= NOW() - INTERVAL '__HOURS__ hours'
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4;

\echo ''
\echo '--- [3c] 실거래 세션 포지션(열림/청산중 전체 + 최근 __HOURS__h 청산, 실현 손익 KRW) ---'
SELECT session_kind, session_id, status, COUNT(*) AS cnt,
       ROUND(COALESCE(SUM(realized_pnl), 0), 0) AS realized_krw,
       to_char(MAX(COALESCE(closed_at, opened_at)) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS latest_kst
FROM public.position
WHERE ((session_kind = 'LIVE' AND session_id >= 216) OR (session_kind = 'DYNAMIC' AND session_id >= 95))
  AND (status <> 'CLOSED' OR closed_at >= NOW() - INTERVAL '__HOURS__ hours')
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;

\echo ''
\echo '--- [4] 전향 모의 A/B(#607..624) · Arm C(#625..633) · Alpha #6 상태 요약 ---'
SELECT
    CASE
        WHEN id BETWEEN 607 AND 615 THEN 'AB_ON_607_615'
        WHEN id BETWEEN 616 AND 624 THEN 'AB_OFF_616_624'
        WHEN id BETWEEN 625 AND 633 THEN 'ARMC_VT_625_633'
        WHEN strategy_name = 'H4_TREND_EXPANSION' AND id NOT BETWEEN 522 AND 587 THEN 'ALPHA6_H4_TREND'
        ELSE 'OTHER_UNPROTECTED'
    END AS cohort,
    status,
    COUNT(*) AS session_count
FROM paper_trading.virtual_balance
WHERE id NOT BETWEEN 522 AND 587
GROUP BY 1, 2
ORDER BY 1, 2;

\echo ''
\echo '--- [5] 보호 66세션(#522..587) 건수 전용 확인 (성과/자산 비열람) ---'
SELECT status, COUNT(*) AS protected_count
FROM paper_trading.virtual_balance
WHERE id BETWEEN 522 AND 587
GROUP BY status
ORDER BY status;

\echo ''
\echo '--- [6] FD05 최근 __HOURS__h 건전성 스냅샷 및 브리핑·워치독·비상정지·시세 장애 보류 알림 ---'
SELECT
    to_char(checked_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS checked_kst,
    status,
    trigger_source,
    COALESCE(error_type, '-') AS error_type
FROM public.daily_health_snapshot
WHERE checked_at >= NOW() - INTERVAL '__HOURS__ hours'
ORDER BY checked_at DESC
LIMIT 20;

SELECT
    type,
    success,
    COUNT(*) AS cnt,
    to_char(MAX(sent_at) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS latest_kst
FROM public.telegram_notification_log
WHERE sent_at >= NOW() - INTERVAL '__HOURS__ hours'
  AND type IN ('BRIEFING_DAILY', 'HEALTH_CHECK_ALERT', 'WATCHDOG_ALERT', 'LIVE_EMERGENCY', 'DYN_EMERGENCY',
               'EXCHANGE_DOWN', 'EXCHANGE_OUTAGE_HOLD', 'EXCHANGE_OUTAGE_HOLD_RELEASED')
GROUP BY type, success
ORDER BY type, success;

ROLLBACK;
SQL

echo ""
echo "--- [7] 백업 및 디스크 여유 요약 ---"
BACKUP_DIR="$HOME/crypto_trader/AutoTrader/backups"
if [[ -d "$BACKUP_DIR" ]]; then
  LATEST=$(ls -1t "$BACKUP_DIR"/backup_*.sql.gz 2>/dev/null | head -n 1 || true)
  echo "BACKUP_COUNT=$(ls -1 "$BACKUP_DIR"/backup_*.sql.gz 2>/dev/null | wc -l)"
  echo "LATEST_BACKUP=${LATEST:-NONE}"
  if [[ -n "$LATEST" ]]; then
    ls -1t "$BACKUP_DIR"/backup_*.sql.gz 2>/dev/null | head -n 4 | xargs -r ls -lh || true
  fi
  if [[ -f "$BACKUP_DIR/.last_success" ]]; then
    echo "LAST_SUCCESS_EPOCH=$(cat "$BACKUP_DIR/.last_success")"
  fi
fi
df -h "$HOME/crypto_trader/AutoTrader" | tail -n 1
'@

$lf = ($remoteScript -replace "`r`n", "`n").Replace('__HOURS__', [string]$Hours)
if (-not $lf.EndsWith("`n")) { $lf += "`n" }
$b64 = [Convert]::ToBase64String([System.Text.UTF8Encoding]::new($false).GetBytes($lf))
$remoteTempPath = "/tmp/verify_prod_health_readonly.sh"
$remoteCmd = "tr -d '\r\n' | base64 -d > $remoteTempPath && bash $remoteTempPath; rc=`$?; rm -f $remoteTempPath; exit `$rc"

Write-Host "※ OpenSSH가 비밀번호를 직접 요청할 수 있습니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$prevPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $lines = $b64 | & ssh -p $SshPort -o ConnectTimeout=15 "${SshUser}@${SshHost}" $remoteCmd 2>&1
    $exitCode = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $prevPref
}

$text = ($lines | ForEach-Object { "$_" }) -join "`n"
Write-Host $text

if (-not [string]::IsNullOrWhiteSpace($SavePath)) {
    $dir = Split-Path -Parent $SavePath
    if (-not [string]::IsNullOrWhiteSpace($dir) -and -not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    [System.IO.File]::WriteAllText($SavePath, $text, [System.Text.UTF8Encoding]::new($false))
    Write-Host "[INFO] 점검 결과 저장 완료: $SavePath" -ForegroundColor Gray
}

if ($exitCode -ne 0) {
    Write-Host "[FAIL] 통합 읽기 전용 점검 실패 (exit=$exitCode)" -ForegroundColor Red
    exit $exitCode
}
