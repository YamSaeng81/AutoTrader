<#
.SYNOPSIS
    실거래 비상정지(EMERGENCY_STOPPED) 원인 및 Alpha #6 4세션 현황 1-SSH 통합 읽기 전용 진단 스크립트.

.DESCRIPTION
    DB 쓰기 0건(BEGIN TRANSACTION READ ONLY + ROLLBACK), 보호 66세션(#522..587) 미조회.
    1) LIVE #216 · DYNAMIC #95 상태·중단시각·서킷브레이커 사유·최근 24h 주문/포지션
    2) 최근 6시간 telegram_notification_log 전체 원문 (DYN_EMERGENCY, LIVE_EMERGENCY, ERROR 등)
    3) 지정 UTC 구간의 backend 컨테이너 로그(EXCHANGE_DOWN / EMERGENCY / WebSocket / Upbit / ERROR 발췌)
    4) Alpha #6 (H4_TREND_EXPANSION) 4세션 ID · started_kst(T0) · H4 900봉 동기화 현황

.EXAMPLE
    .\scripts\ops\diagnose_emergency_stop_readonly.ps1
#>
[CmdletBinding()]
param(
    [string]$SshHost = $(if ($env:PROD_SSH_HOST) { $env:PROD_SSH_HOST } else { "yhpapa.iptime.org" }),
    [int]$SshPort = $(if ($env:PROD_SSH_PORT) { [int]$env:PROD_SSH_PORT } else { 1822 }),
    [string]$SshUser = $(if ($env:PROD_SSH_USER) { $env:PROD_SSH_USER } else { "manicstr" }),
    [string]$LogSinceUtc = "2026-12-16T20:35:00Z",
    [string]$LogUntilUtc = "2026-12-16T21:05:00Z"
)

$ErrorActionPreference = "Stop"

if ($SshHost -notmatch '^[a-zA-Z0-9._-]+$' -or $SshUser -notmatch '^[a-zA-Z0-9._-]+$') {
    throw "유효하지 않은 SSH 호스트 또는 사용자 형식입니다."
}
if ($SshPort -lt 1 -or $SshPort -gt 65535) {
    throw "유효하지 않은 SSH 포트입니다: $SshPort"
}
if ($LogSinceUtc -notmatch '^[0-9T:Z-]+$' -or $LogUntilUtc -notmatch '^[0-9T:Z-]+$') {
    throw "유효하지 않은 UTC 시각 형식입니다."
}

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
LOG_SINCE="$LogSinceUtc"
LOG_UNTIL="$LogUntilUtc"
"@ + "`n" + @'

echo "========================================================================"
echo "  실거래 비상정지 원인 + Alpha #6 현황 통합 읽기 전용 진단"
echo "  조회 시각(KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 <<'SQL' || echo "[WARN] SQL section failed rc=$?; continuing backend logs"
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '--- [1] LIVE #216 · DYNAMIC #95 상세 상태 및 중단 시각 ---'
SELECT id, status,
       ROUND(initial_capital::numeric, 0) AS init_krw,
       ROUND(available_krw::numeric, 0)   AS avail_krw,
       ROUND(total_asset_krw::numeric, 0) AS asset_krw,
       circuit_breaker_trip_count AS cb_cnt,
       COALESCE(circuit_breaker_reason, '-') AS cb_reason,
       to_char(stopped_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS stopped_kst,
       to_char(updated_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS updated_kst
FROM public.live_trading_session
WHERE id = 216;

SELECT id, status, scan_state,
       ROUND(initial_capital::numeric, 0) AS init_krw,
       ROUND(available_krw::numeric, 0)   AS avail_krw,
       ROUND(total_asset_krw::numeric, 0) AS asset_krw,
       circuit_breaker_trip_count AS cb_cnt,
       COALESCE(circuit_breaker_reason, '-') AS cb_reason,
       to_char(stopped_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS stopped_kst,
       to_char(updated_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS updated_kst
FROM public.dynamic_session
WHERE id = 95;

\echo ''
\echo '--- [2] 최근 12시간 telegram_notification_log (비상·오류·브리핑 원문) ---'
SELECT id,
       to_char(sent_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS sent_kst,
       type,
       success,
       COALESCE(session_label, '-') AS label,
       CASE
         WHEN type = 'BRIEFING_DAILY' THEN '(브리핑 본문 생략: 보호 세션 성과 포함 가능)'
         WHEN message_text ~ '#(52[2-9]|5[3-7][0-9]|58[0-7])([^0-9]|$)' THEN '(본문 생략: 보호 세션 #522..587 언급)'
         ELSE REPLACE(message_text, E'\n', ' | ')
       END AS msg_text
FROM public.telegram_notification_log
WHERE sent_at >= NOW() - INTERVAL '12 hours'
  AND COALESCE(session_label, '') !~ '#(52[2-9]|5[3-7][0-9]|58[0-7])$'
ORDER BY sent_at DESC
LIMIT 30;

\echo ''
\echo '--- [3] 최근 24시간 실거래 주문/포지션 변동 ---'
SELECT id, session_kind, session_id, coin_pair, side, state,
       COALESCE(failed_reason, '') AS failed_reason,
       to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS created_kst
FROM public."order"
WHERE created_at >= NOW() - INTERVAL '24 hours'
  AND session_kind IN ('LIVE', 'DYNAMIC')
ORDER BY created_at DESC
LIMIT 15;

\echo ''
\echo '--- [4] Alpha #6 (H4_TREND_EXPANSION) 4세션 ID · T0 · H4 900봉 현황 ---'
SELECT id, coin_pair, timeframe, status,
       ROUND(initial_capital::numeric, 0) AS init_krw,
       ROUND(total_krw::numeric, 0) AS total_krw,
       max_hold_hours,
       to_char(started_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS started_kst
FROM paper_trading.virtual_balance
WHERE strategy_name = 'H4_TREND_EXPANSION'
  AND id NOT BETWEEN 522 AND 587
ORDER BY id;

SELECT expected.coin_pair, 'H4' AS timeframe, COUNT(c.time) AS bar_count,
       CASE WHEN COUNT(c.time) >= 900 THEN 'PASS' ELSE 'FAIL' END AS bars_900,
       MIN(c.time) AS oldest_utc, MAX(c.time) AS latest_utc
FROM (VALUES ('KRW-BTC'), ('KRW-ETH'), ('KRW-SOL'), ('KRW-XRP')) expected(coin_pair)
LEFT JOIN public.market_data_cache c ON c.coin_pair = expected.coin_pair AND c.timeframe = 'H4'  -- 실시간·모의 세션용 캐시(V13). candle_data는 백테스트용이라 쓰지 않는다
GROUP BY expected.coin_pair
ORDER BY expected.coin_pair;
ROLLBACK;
SQL

echo ""
echo "--- [5] Backend 로그 발췌 (${LOG_SINCE} ~ ${LOG_UNTIL} UTC = 05:35~06:05 KST) ---"
BACKEND_LOG="$(docker compose -f docker-compose.prod.yml logs --no-color --since "$LOG_SINCE" --until "$LOG_UNTIL" backend 2>&1 || true)"
PROTECTED_RE='#(52[2-9]|5[3-7][0-9]|58[0-7])([^0-9]|$)|[Ss]ession[^0-9]{0,12}(52[2-9]|5[3-7][0-9]|58[0-7])([^0-9]|$)|세션[^0-9]{0,6}(52[2-9]|5[3-7][0-9]|58[0-7])([^0-9]|$)'
echo "(구간 전체 로그 줄 수: $(printf '%s\n' "$BACKEND_LOG" | wc -l))"
echo ""
echo "--- [5a] 비상정지·거래소 장애 핵심 줄 (마지막 400줄, 보호 세션 언급 줄 제외) ---"
printf '%s\n' "$BACKEND_LOG" \
  | grep -E 'EXCHANGE_|EMERGENCY|SESSION_STOP|비상|장애|서킷|CircuitBreaker|emergencyStop|HealthMonitor|거래소|Exchange(Down|Recovered)Event|연속 실패|자동 재시작|DYN_|Hikari|SQLException|UnknownHost|ConnectException|TimedOut|OutOfMemory|TaskRejected|큐 진입 실패|이력 저장 실패' \
  | grep -Ev "$PROTECTED_RE" | tail -n 400 || true
echo ""
echo "--- [5b] WebSocket·Upbit·ERROR·WARN 일반 줄 (마지막 300줄, 보호 세션 언급 줄 제외) ---"
printf '%s\n' "$BACKEND_LOG" \
  | grep -E 'WebSocket|Pong|Ping|Upbit|거래소|DOWN|ERROR|WARN' \
  | grep -Ev "$PROTECTED_RE" | tail -n 300 || true
'@

$lf = ($remoteScript -replace "`r`n", "`n")
if (-not $lf.EndsWith("`n")) { $lf += "`n" }
$b64 = [Convert]::ToBase64String([System.Text.UTF8Encoding]::new($false).GetBytes($lf))
$remoteTempPath = "/tmp/diagnose_emergency_stop_readonly.sh"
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
if ($exitCode -ne 0) {
    Write-Host "[FAIL] 진단 실패 (exit=$exitCode)" -ForegroundColor Red
    exit $exitCode
}
