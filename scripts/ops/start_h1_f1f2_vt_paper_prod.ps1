<#
.SYNOPSIS
    운영 24/7 서버에 H1 F1+F2(3.0%) + VolTarget(2.5%, minScale=0.25) 전향 모의투자 Arm C 9세션 착수

.DESCRIPTION
    사전 등록 부속서(docs/F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)에 따라
    BTC·ETH·SOL × 3전략(COMPOSITE_MTF_BTC, COMPOSITE_MTF_MOMENTUM, COMPOSITE_MOMENTUM_ICHIMOKU_V2) = 9세션을
    H1 LIVE_ALIGNED, 24h/SL5%, F1+F2(3.0%) + VolTarget(2.5%, minScale=0.25) 조건으로 생성한다.

    안전 가드 (G4/G7):
      1) 헬스 UP 및 진행 중 백테스트 Job 없음 확인(선택 경고)
      2) 기존 RUNNING 중인 F1+F2+VT 세션 0건 확인 (중복 생성 차단)
      3) 기존 전체 RUNNING 모의 세션 수 <= 111 확인 (생성 후 120 슬롯 상한 준수)
      4) 기존 Arm B(#607..615) 9건 · 대조군(#616..624) 9건 · 실거래(#216/#95) 불변 사후 검증
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr"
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

Write-Host "=== H1 F1+F2(3.0%) + VolTarget(2.5%) 전향 모의투자 Arm C 9세션 착수 ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

echo "=== [1/3] 헬스 · 슬롯 상한(G7) · 기존 VT 중복 세션(G4) 사전 검증 ==="
HEALTH=$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=$HEALTH | PROD_HEAD=$(git rev-parse --short HEAD)"

COUNTS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT
  count(*) FILTER (WHERE status = 'RUNNING') || '|' ||
  count(*) FILTER (WHERE status = 'RUNNING' AND timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')) || '|' ||
  count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 607 AND 615) || '|' ||
  count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 616 AND 624)
FROM paper_trading.virtual_balance;
COMMIT;
" | grep -E '^[0-9]+\|[0-9]+\|[0-9]+\|[0-9]+$' | head -n 1)

IFS='|' read -r TOTAL_RUNNING EXISTING_VT ARMB_RUNNING CTRL_RUNNING <<< "$COUNTS"
echo "TOTAL_RUNNING=$TOTAL_RUNNING | EXISTING_VT=$EXISTING_VT | ARMB_RUNNING=$ARMB_RUNNING | CTRL_RUNNING=$CTRL_RUNNING"

if [[ "$EXISTING_VT" != "0" ]]; then
  echo "ABORT: 이미 RUNNING 중인 H1 F1+F2+VT 모의투자 세션이 ${EXISTING_VT}건 있습니다. 중복 생성 방지를 위해 중단합니다." >&2
  exit 12
fi
if (( TOTAL_RUNNING + 9 > 120 )); then
  echo "ABORT: Arm C 9세션 추가 시 슬롯 상한(120)을 초과합니다 (${TOTAL_RUNNING} + 9)." >&2
  exit 13
fi
if [[ "$ARMB_RUNNING" != "9" || "$CTRL_RUNNING" != "9" ]]; then
  echo "ABORT: 기존 A/B 9쌍 상태가 예상(9/9)과 다릅니다 (ArmB=${ARMB_RUNNING}, Ctrl=${CTRL_RUNNING})." >&2
  exit 14
fi

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
if [[ -z "$TOKEN" ]]; then
  echo "ABORT: .env에서 NEXT_PUBLIC_API_TOKEN을 찾을 수 없습니다." >&2
  exit 15
fi

echo ""
echo "=== [2/3] Arm C 9세션 생성 (H1 LIVE_ALIGNED, 24h/SL5%, F1+F2 3.0% + VT 2.5% / minScale 0.25) ==="
export TOKEN
python3 - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]

STRATEGIES = [
    "COMPOSITE_MTF_BTC",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
]
COINS = ["KRW-BTC", "KRW-ETH", "KRW-SOL"]

created_ids = []

for coin in COINS:
    for strat in STRATEGIES:
        payload = {
            "strategyType": strat,
            "coinPair": coin,
            "timeframe": "H1",
            "initialCapital": 10000000,
            "maxHoldHours": 24,
            "stopLossPct": 5.0,
            "enableTelegram": False,
            "strategyParams": {
                "paperExecutionMode": "LIVE_ALIGNED",
                "entryFilter.blockBtcBearMacro": True,
                "entryFilter.minCoinRet24hPct": 3.0,
                "volTarget.targetDailyVolPct": 2.5,
                "volTarget.minScale": 0.25,
            },
        }
        req = urllib.request.Request(
            f"{BASE}/api/v1/paper-trading/sessions",
            data=json.dumps(payload).encode("utf-8"),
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
                    sid = body.get("data", {}).get("id")
                    created_ids.append(sid)
                    print(f"  [OK] #{sid}: {strat} / {coin} H1 (LIVE_ALIGNED + F1+F2 3.0% + VT 2.5%)")
                else:
                    print(f"  [FAIL] {strat} / {coin}: {body}", file=sys.stderr)
                    sys.exit(20)
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            print(f"  [HTTP {e.code}] {strat} / {coin}: {err_body[:300]}", file=sys.stderr)
            sys.exit(21)

ids_csv = ",".join(str(x) for x in created_ids)
print(f"\nCREATED_ARMC_TOTAL={len(created_ids)} (ID: {min(created_ids)}..{max(created_ids)} | CSV: {ids_csv})")
if len(created_ids) != 9:
    sys.exit(22)
PY

T0_VT_KST=$(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S')
echo "T0_VT_KST=${T0_VT_KST}"

echo ""
echo "=== [3/3] 사후 검증 (전체 슬롯 / Arm B 9 / Ctrl 9 / Arm C 9 / 기존 66세션 및 실거래 불변) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT
  count(*) FILTER (WHERE status = 'RUNNING') AS total_paper_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 607 AND 615) AS arm_b_f1f2_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 616 AND 624) AS ctrl_off_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')) AS arm_c_vt_running,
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

$tmpRemote = "/tmp/start_h1_f1f2_vt_paper_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "Arm C 전향 모의투자 착수 실패 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 F1+F2 + VolTarget(2.5%) 전향 모의투자 Arm C 9세션 착수 완료! ===" -ForegroundColor Green
Write-Host "※ 출력된 CREATED_ARMC_TOTAL ID 목록과 T0_VT_KST를 docs/F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md에 기록하세요." -ForegroundColor Yellow
