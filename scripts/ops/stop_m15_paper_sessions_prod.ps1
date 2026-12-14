<#
.SYNOPSIS
    운영 서버의 M15 모의투자 검증 18세션(#589..606)만 안전 정지하는 스크립트

.DESCRIPTION
    1) 운영 DB에서 id BETWEEN 589 AND 606 AND timeframe = 'M15' AND status = 'RUNNING' 조건으로
       대상 세션 목록만 정확히 추출한다. (기존 H1 전향 검증 66세션 #522..587 및 실거래 #216/#95 절대 불변)
    2) 각 세션에 대해 POST /api/v1/paper-trading/sessions/{id}/stop 호출
    3) 사후 검증:
       - M15 RUNNING 세션 = 0 확인
       - 전체 모의투자 RUNNING 세션 수(94 -> 76) 및 기존 66세션(#522..587) RUNNING 수 불변 확인
       - 실거래 LIVE #216 & DYNAMIC #95 RUNNING 불변 확인
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [int]$MinSessionId = 589,
    [int]$MaxSessionId = 606
)

$ErrorActionPreference = "Stop"

function Invoke-RemoteBash {
    param(
        [Parameter(Mandatory = $true)][string]$ScriptText,
        [Parameter(Mandatory = $true)][string]$RemoteTempPath
    )
    $lf = $ScriptText -replace "`r`n", "`n"
    if (-not $lf.EndsWith("`n")) { $lf += "`n" }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $b64 = [Convert]::ToBase64String($utf8NoBom.GetBytes($lf))
    $remoteCmd = "tr -d '\r\n' | base64 -d > $RemoteTempPath && bash $RemoteTempPath; rc=`$?; rm -f $RemoteTempPath; exit `$rc"
    $b64 | & ssh -p $SshPort "${SshUser}@${SshHost}" $remoteCmd | Out-Host
    return $LASTEXITCODE
}

Write-Host "=== 운영 M15 모의투자 세션(#$MinSessionId..#$MaxSessionId) 안전 정지 ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
MIN_ID="$MinSessionId"
MAX_ID="$MaxSessionId"
"@ + @'

echo "=== [1/3] 정지 대상 M15 RUNNING 세션 조회 (READ ONLY) ==="
TARGET_IDS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT id FROM paper_trading.virtual_balance
WHERE id BETWEEN ${MIN_ID} AND ${MAX_ID}
  AND timeframe = 'M15'
  AND status = 'RUNNING'
ORDER BY id;
COMMIT;
" | grep -E '^[0-9]+$' || true)

if [[ -z "$TARGET_IDS" ]]; then
  echo "정지 대상 M15 RUNNING 세션이 0건입니다 (이미 모두 정지됨)."
  exit 0
fi

TARGET_COUNT=$(echo "$TARGET_IDS" | wc -l | tr -d ' ')
echo "대상 세션 수: ${TARGET_COUNT}건 (ID: $(echo "$TARGET_IDS" | tr '\n' ' '))"

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
if [[ -z "$TOKEN" ]]; then
  echo "ABORT: .env에서 NEXT_PUBLIC_API_TOKEN을 찾을 수 없습니다." >&2
  exit 13
fi

echo ""
echo "=== [2/3] 개별 정지 API 호출 (POST /api/v1/paper-trading/sessions/{id}/stop) ==="
export TOKEN TARGET_IDS
python3 - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]
IDS = [x.strip() for x in os.environ["TARGET_IDS"].splitlines() if x.strip()]

stopped = 0
failed = 0
for sid in IDS:
    req = urllib.request.Request(
        f"{BASE}/api/v1/paper-trading/sessions/{sid}/stop",
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {TOKEN}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if body.get("success"):
                d = body.get("data", {})
                print(f"  [OK] #{sid}: status={d.get('status')}, pendingClose={d.get('pendingCloseCount')}, settlement={d.get('settlement')}")
                stopped += 1
            else:
                print(f"  [ERR] #{sid}: {body}", file=sys.stderr)
                failed += 1
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"  [HTTP {e.code}] #{sid}: {err_body[:300]}", file=sys.stderr)
        failed += 1

print(f"\n정지 결과: 성공={stopped}, 실패={failed}")
if failed > 0:
    sys.exit(20)
PY

echo ""
echo "=== [3/3] 사후 검증 (M15=0, 기존 66세션 불변, 실거래 #216/#95 불변) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT
  count(*) FILTER (WHERE status = 'RUNNING') AS total_paper_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND timeframe = 'M15') AS m15_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 522 AND 587) AS legacy66_running
FROM paper_trading.virtual_balance;

SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
  FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, COALESCE(current_coin_pair, '-'), timeframe
  FROM dynamic_session WHERE status = 'RUNNING'
ORDER BY 1, 2;
COMMIT;
SQL
'@

$tmpRemote = "/tmp/stop_m15_paper_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "M15 모의투자 정지 중 오류 발생 (exit=$rc)"
}

Write-Host ""
Write-Host "=== M15 모의투자 18세션 정리 완료! ===" -ForegroundColor Green
