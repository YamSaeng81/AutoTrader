<#
.SYNOPSIS
    Next Alpha #6 (H4_TREND_EXPANSION) 4종목 전향 모의투자 세션(KRW-BTC/ETH/SOL/XRP) 1-SSH 안전 생성 스크립트.

.DESCRIPTION
    사전 등록서(docs/ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md) 고정 규칙에 따라
    운영 서버(127.0.0.1:8080) API를 통해 4종목 PAPER 세션을 각 1,000,000 KRW로 생성한다.
    - 멱등 가드: H4_TREND_EXPANSION RUNNING 세션이 이미 1건 이상 있으면 중복 생성을 즉시 차단한다.
    - 용량 가드: 현재 RUNNING 모의 세션 + 4 <= 120 확인.
    - 무간섭: LIVE #216 · DYNAMIC #95 · A/B(#607..624) · Arm C(#625..633) · 보호 66세션(#522..587) 일체 미변경.
    - 비밀값 보호: API_AUTH_TOKEN은 backend 컨테이너 메모리에서 읽어 curl 헤더로만 전달하며 절대 출력하지 않는다.
    - 생성 후 생성된 4개 세션 ID와 T0 시각(UTC/KST)을 출력한다.

.EXAMPLE
    .\scripts\ops\start_alpha6_h4_forward_prod.ps1 -DryRun
    .\scripts\ops\start_alpha6_h4_forward_prod.ps1
#>
[CmdletBinding()]
param(
    [string]$SshHost = $(if ($env:PROD_SSH_HOST) { $env:PROD_SSH_HOST } else { "yhpapa.iptime.org" }),
    [int]$SshPort = $(if ($env:PROD_SSH_PORT) { [int]$env:PROD_SSH_PORT } else { 1822 }),
    [string]$SshUser = $(if ($env:PROD_SSH_USER) { $env:PROD_SSH_USER } else { "manicstr" }),
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if ($SshHost -notmatch '^[a-zA-Z0-9._-]+$' -or $SshUser -notmatch '^[a-zA-Z0-9._-]+$') {
    throw "유효하지 않은 SSH 호스트 또는 사용자 형식입니다."
}
if ($SshPort -lt 1 -or $SshPort -gt 65535) {
    throw "유효하지 않은 SSH 포트입니다: $SshPort"
}

$dryFlag = if ($DryRun) { "1" } else { "0" }

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
DRY_RUN="$dryFlag"
"@ + "`n" + @'

echo "========================================================================"
echo "  Next Alpha #6 (H4_TREND_EXPANSION) 4종목 PAPER 전향 모의 개시"
echo "  모드: $([[ "$DRY_RUN" == "1" ]] && echo 'DRY-RUN (읽기 전용 사전 점검)' || echo 'CREATE (실제 4세션 생성)')"
echo "  시각(KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST') | (UTC): $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "========================================================================"

echo ""
echo "--- [1/3] 사전 안전 점검 (HEAD · Health · 중복/용량 가드) ---"
HEAD_SHA=$(git rev-parse --short HEAD)
echo "SERVER_HEAD=$HEAD_SHA"
curl -fsS --max-time 5 http://127.0.0.1:8080/actuator/health | grep -q '"UP"' || {
  echo "ABORT: backend /actuator/health 가 UP 상태가 아닙니다." >&2
  exit 10
}

EXISTING_H4=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -At -c \
  "SELECT COUNT(*) FROM paper_trading.virtual_balance WHERE strategy_name = 'H4_TREND_EXPANSION' AND status = 'RUNNING' AND id NOT BETWEEN 522 AND 587;" < /dev/null)
DISABLED_GATE=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -At -c \
  "SELECT (SELECT COUNT(*) FROM public.strategy_type_enabled WHERE strategy_name = 'H4_TREND_EXPANSION' AND is_active = FALSE) + (SELECT COUNT(*) FROM public.strategy_timeframe_enabled WHERE strategy_name = 'H4_TREND_EXPANSION' AND timeframe = 'H4' AND is_active = FALSE);" < /dev/null)
RUNNING_PAPER=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -At -c \
  "SELECT COUNT(*) FROM paper_trading.virtual_balance WHERE status = 'RUNNING';" < /dev/null)

echo "EXISTING_H4_TREND_RUNNING=$EXISTING_H4"
echo "DISABLED_GATE_ROWS=$DISABLED_GATE"
echo "TOTAL_PAPER_RUNNING=$RUNNING_PAPER (한도 120)"

if [[ "$DISABLED_GATE" -gt 0 ]]; then
  echo "ABORT: strategy_type_enabled 또는 strategy_timeframe_enabled 에 H4_TREND_EXPANSION(H4) 비활성 행이 존재합니다." >&2
  exit 15
fi

if [[ "$EXISTING_H4" -gt 0 ]]; then
  echo "ABORT: 이미 RUNNING 중인 H4_TREND_EXPANSION 모의 세션이 ${EXISTING_H4}건 존재합니다. 중복 생성을 차단합니다." >&2
  echo "부분 생성 복구 확인: .\scripts\ops\report_alpha6_h4_forward_prod.ps1 로 기존 생성 세션을 확인하세요." >&2
  exit 11
fi

if [[ $((RUNNING_PAPER + 4)) -gt 120 ]]; then
  echo "ABORT: 4세션 추가 시 최대 동시 세션 한도(120)를 초과합니다 (현재 ${RUNNING_PAPER})." >&2
  exit 12
fi

if [[ "$DRY_RUN" == "1" ]]; then
  echo "[DRY-RUN PASS] 사전 가드 모두 통과. 실제 생성 없이 종료합니다."
  exit 0
fi

echo ""
echo "--- [2/3] 4종목 PAPER 세션 생성 (각 1,000,000 KRW · H4 · LIVE_ALIGNED) ---"
API_TOKEN=$(docker compose -f docker-compose.prod.yml exec -T backend printenv API_AUTH_TOKEN < /dev/null | tr -d '\r\n')
if [[ -z "$API_TOKEN" ]]; then
  echo "ABORT: backend 컨테이너에서 API_AUTH_TOKEN을 읽지 못했습니다." >&2
  exit 13
fi

T0_UTC=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
T0_KST=$(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')
echo "ALPHA6_T0_UTC=$T0_UTC"
echo "ALPHA6_T0_KST=$T0_KST"

CREATED_COINS=""
for COIN in KRW-BTC KRW-ETH KRW-SOL KRW-XRP; do
  PAYLOAD=$(printf '{"strategyType":"H4_TREND_EXPANSION","coinPair":"%s","timeframe":"H4","initialCapital":1000000,"maxHoldHours":0,"strategyParams":{"paperExecutionMode":"LIVE_ALIGNED"},"enableTelegram":false}' "$COIN")
  CURL_RC=0
  RAW_RESP=$(curl -sS --max-time 15 -w "\n%{http_code}" -X POST http://127.0.0.1:8080/api/v1/paper-trading/sessions \
    -H "Authorization: Bearer ${API_TOKEN}" \
    -H "Content-Type: application/json" \
    -d "$PAYLOAD") || CURL_RC=$?
  HTTP_CODE=$(printf '%s' "$RAW_RESP" | tail -n 1)
  BODY=$(printf '%s' "$RAW_RESP" | sed '$d')
  if [[ "$CURL_RC" -ne 0 || "$HTTP_CODE" -lt 200 || "$HTTP_CODE" -ge 300 ]] || ! printf '%s' "$BODY" | grep -q '"success":true'; then
    unset API_TOKEN
    echo "ERROR: ${COIN} 세션 생성 실패 (curl_rc=${CURL_RC}, http=${HTTP_CODE}): ${BODY}" >&2
    if [[ -n "$CREATED_COINS" ]]; then
      echo "부분 생성 발생 — 이미 생성된 코인: ${CREATED_COINS}. report_alpha6_h4_forward_prod.ps1 로 ID를 확인한 뒤 잔여 코인만 별도 처리하세요." >&2
    fi
    exit 14
  fi
  CREATED_COINS="${CREATED_COINS} ${COIN}"
  echo "CREATED ${COIN} (HTTP ${HTTP_CODE}): ${BODY}"
done

unset API_TOKEN

echo ""
echo "--- [3/3] 사후 검증 (생성 4세션 · LIVE #216 · DYNAMIC #95 · 보호 세션 건수) ---"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 <<'SQL'
BEGIN TRANSACTION READ ONLY;

SELECT id, coin_pair, timeframe, status,
       ROUND(initial_capital::numeric, 0) AS init_krw,
       max_hold_hours,
       to_char(started_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS') AS started_kst
FROM paper_trading.virtual_balance
WHERE strategy_name = 'H4_TREND_EXPANSION'
  AND status = 'RUNNING'
  AND id NOT BETWEEN 522 AND 587
ORDER BY id;

SELECT 'LIVE_216' AS target, status FROM public.live_trading_session WHERE id = 216
UNION ALL
SELECT 'DYNAMIC_95' AS target, status FROM public.dynamic_session WHERE id = 95;

SELECT status, COUNT(*) AS protected_522_587_cnt
FROM paper_trading.virtual_balance
WHERE id BETWEEN 522 AND 587
GROUP BY status
ORDER BY status;

ROLLBACK;
SQL

echo ""
echo "=== Next Alpha #6 4종목 전향 모의투자 개시 완료! ==="
echo "안내: 약 1~2분 후 MarketDataSyncService가 4종목 H4 900봉을 자동 동기화합니다."
echo "      .\scripts\ops\report_alpha6_h4_forward_prod.ps1 로 900봉 충족 및 신호를 확인하세요."
'@

$lf = ($remoteScript -replace "`r`n", "`n")
if (-not $lf.EndsWith("`n")) { $lf += "`n" }
$b64 = [Convert]::ToBase64String([System.Text.UTF8Encoding]::new($false).GetBytes($lf))
$remoteTempPath = "/tmp/start_alpha6_h4_forward.sh"
$remoteCmd = "tr -d '\r\n' | base64 -d > $remoteTempPath && bash $remoteTempPath; rc=`$?; rm -f $remoteTempPath; exit `$rc"

if (-not $DryRun) {
    Write-Host "Next Alpha #6 (H4_TREND_EXPANSION) 4종목 PAPER 세션(KRW-BTC/ETH/SOL/XRP, 각 100만원)을 생성합니다." -ForegroundColor Cyan
}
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
    Write-Host "[FAIL] Alpha #6 전향 모의 개시 실패 (exit=$exitCode)" -ForegroundColor Red
    exit $exitCode
}
