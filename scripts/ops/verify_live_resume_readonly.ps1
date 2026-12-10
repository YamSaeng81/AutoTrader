<#
.SYNOPSIS
    2026-12-10 실거래 재개(LIVE #216 + DYNAMIC #95) 이후 운영 서버 정상 동작을
    SSH 1회 인증으로 읽기 전용 점검합니다.

.DESCRIPTION
    - 서버 파일, 컨테이너, DB 데이터를 일절 수정하지 않는 순수 읽기 전용 점검입니다.
    - 검증 66세션(522~587)은 상태별 건수만 조회하며 중간 성과(수익률/잔액/승률)는 절대 열람하지 않습니다.
    - 비밀번호는 OpenSSH가 매 실행 시 직접 요청하며, 스크립트·환경변수·파일에 저장하지 않습니다.
#>
[CmdletBinding()]
param(
    [string]$HostName = "yhpapa.iptime.org",
    [int]$Port = 1822,
    [string]$UserName = "manicstr",
    [string]$RepoDir = "~/crypto_trader/AutoTrader"
)

$ErrorActionPreference = "Stop"

$remoteScript = @"
set -euo pipefail
cd $RepoDir

echo "=== 1. 조회 시각 (KST) 및 헬스 체크 ==="
TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST'
curl -fsS http://127.0.0.1:8080/actuator/health
echo ""

echo "=== 2. 컨테이너 상태 및 포트 바인딩 ==="
docker compose -f docker-compose.prod.yml ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"

echo "=== 3. docker-compose.prod.yml SHA-256 및 Prometheus 타겟 ==="
sha256sum docker-compose.prod.yml
curl -fsS http://127.0.0.1:9091/api/v1/targets 2>/dev/null | grep -oE '"health":"(up|down)"' | head -n 5 || true

echo "=== 4. 실자금 RUNNING 세션 및 보유/미결/정리대기 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U postgres -d crypto_trader -v ON_ERROR_STOP=1 <<'SQL'
BEGIN TRANSACTION READ ONLY;

SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, initial_capital, available_krw
  FROM live_trading_session
 WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC' AS kind, id, status, strategy_type, COALESCE(coin_pair, '-') AS coin_pair, initial_capital, available_krw
  FROM dynamic_session
 WHERE status = 'RUNNING' AND COALESCE(is_paper, false) = false
ORDER BY kind, id;

SELECT
  (SELECT count(*) FROM position WHERE status IN ('OPEN', 'CLOSING')) AS open_or_closing_pos,
  (SELECT count(*) FROM trade_order WHERE state IN ('PENDING', 'SUBMITTED', 'PARTIALLY_FILLED')) AS active_orders,
  (SELECT count(*) FROM position_cleanup WHERE status IN ('PENDING', 'IN_PROGRESS', 'FAILED')) AS pending_cleanups;

COMMIT;
SQL

echo "=== 5. 재개(15:00 KST) 이후 LIVE #216 / DYNAMIC #95 전략 로그 요약 ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U postgres -d crypto_trader -v ON_ERROR_STOP=1 <<'SQL'
BEGIN TRANSACTION READ ONLY;

SELECT session_type, session_id, signal, was_executed,
       COALESCE(blocked_reason, '-') AS blocked_reason,
       count(*) AS cnt,
       to_char(max(created_at) AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI:SS') AS last_kst
  FROM strategy_log
 WHERE ((session_type = 'LIVE' AND session_id = 216)
     OR (session_type = 'DYNAMIC' AND session_id = 95))
   AND created_at >= (TIMESTAMP '2026-12-10 15:00:00' AT TIME ZONE 'Asia/Seoul')
 GROUP BY session_type, session_id, signal, was_executed, COALESCE(blocked_reason, '-')
 ORDER BY session_type, session_id, last_kst DESC;

COMMIT;
SQL

echo "=== 6. 검증 66세션(522~587) 상태 건수만 확인 (중간 성과 비열람 준수) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U postgres -d crypto_trader -v ON_ERROR_STOP=1 <<'SQL'
BEGIN TRANSACTION READ ONLY;

SELECT status, count(*) AS cnt
  FROM paper_trading.virtual_balance
 WHERE session_id BETWEEN 522 AND 587
 GROUP BY status
 ORDER BY status;

COMMIT;
SQL

echo "=== 7. backend 최근 로그 내 TrialCostCap / SupervisionLease / ERROR 점검 ==="
docker compose -f docker-compose.prod.yml logs --since 30m backend 2>&1 \
  | grep -E 'TrialCostCap|SupervisionLease|EXCHANGE_DOWN|ExchangeDown|ERROR|Exception' \
  | tail -n 30 || echo "(해당 키워드 없음)"
"@

$lfScript = ($remoteScript -replace "`r`n", "`n")
$b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($lfScript))
$remoteCmd = "TMP=/tmp/verify_live_ro_`$`$.sh; echo '$b64' | base64 -d > `"`$TMP`" && bash `"`$TMP`"; EC=`$?; rm -f `"`$TMP`"; exit `$EC"

Write-Host "=== 운영 서버 실거래 재개 1차 읽기 전용 점검 (SSH 1회 인증) ===" -ForegroundColor Cyan
& ssh -p $Port "${UserName}@${HostName}" $remoteCmd | Out-Host
if ($LASTEXITCODE -ne 0) {
    throw "점검 스크립트 실행 중 오류가 발생했습니다 (exit=$LASTEXITCODE)."
}
Write-Host "`n=== 점검 완료 ===" -ForegroundColor Green
