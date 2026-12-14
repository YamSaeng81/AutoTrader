<#
.SYNOPSIS
    전향 A/B 9쌍 완성: 기존 F1+F2 실험군 9세션(#607..615)에 대응하는 필터 OFF 대조군 9세션 착수

.DESCRIPTION
    - 대상: COMPOSITE_MTF_BTC, COMPOSITE_MTF_MOMENTUM, COMPOSITE_MOMENTUM_ICHIMOKU_V2 × KRW-BTC, KRW-ETH, KRW-SOL
    - 조건: 실험군(#607..615)과 100% 동일(H1, LIVE_ALIGNED, 10,000,000 KRW, maxHoldHours=24,
            stopLossPct=5.0, enableTelegram=false)하되 entryFilter만 OFF.
    - 표식: strategyParams에 {"paperExecutionMode": "LIVE_ALIGNED", "abGroup": "F1F2_CTRL_20261215"} 기록.
      (abGroup은 전략 로직·청산·진입 필터에 0% 영향이며 A/B 리포트 매칭용 메타 태그로만 사용)
    - 안전장치: 이미 abGroup=F1F2_CTRL_20261215 RUNNING 세션이 있으면 중복 생성 방지.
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

Write-Host "=== H1 F1+F2 전향 A/B 필터 OFF 대조군 9세션 착수 ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

echo "=== [1/3] 헬스 · 기존 대조군 중복 세션 확인 ==="
HEALTH=$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=$HEALTH | PROD_HEAD=$(git rev-parse --short HEAD)"

EXISTING=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT count(*) FROM paper_trading.virtual_balance
WHERE status = 'RUNNING'
  AND strategy_params->>'abGroup' = 'F1F2_CTRL_20261215';
COMMIT;
" | grep -E '^[0-9]+$' | head -n 1)
echo "EXISTING_CTRL_RUNNING=$EXISTING"
if [[ "$EXISTING" != "0" ]]; then
  echo "ABORT: 이미 RUNNING 중인 F1F2_CTRL_20261215 대조군 세션이 ${EXISTING}건 있습니다." >&2
  exit 12
fi

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
if [[ -z "$TOKEN" ]]; then
  echo "ABORT: .env에서 NEXT_PUBLIC_API_TOKEN을 찾을 수 없습니다." >&2
  exit 13
fi

echo ""
echo "=== [2/3] 필터 OFF 대조군 9세션 생성 (H1 LIVE_ALIGNED, 24h/SL5%) ==="
export TOKEN
python3 - <<'PY'
import json, os, sys, urllib.error, urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]

STRATEGIES = [
    "COMPOSITE_MTF_BTC",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
]
COINS = ["KRW-BTC", "KRW-ETH", "KRW-SOL"]

created = []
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
                "abGroup": "F1F2_CTRL_20261215",
            },
        }
        req = urllib.request.Request(
            f"{BASE}/api/v1/paper-trading/sessions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                if body.get("success"):
                    sid = body.get("data", {}).get("id")
                    created.append(sid)
                    print(f"  [OK] #{sid}: {strat} / {coin} H1 (LIVE_ALIGNED, CTRL OFF)")
                else:
                    print(f"  [ERR] {strat} / {coin}: {body}", file=sys.stderr)
                    sys.exit(20)
        except urllib.error.HTTPError as e:
            print(f"  [HTTP {e.code}] {strat} / {coin}: {e.read().decode('utf-8','replace')[:300]}", file=sys.stderr)
            sys.exit(20)

print(f"\nCREATED_CTRL_TOTAL={len(created)} (ID: {min(created)}..{max(created)})")
PY

echo ""
echo "=== [3/3] 사후 검증 (전체 슬롯 / 실험군 9 / 대조군 9 / 기존 66세션·실거래 불변) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT
  count(*) FILTER (WHERE status = 'RUNNING') AS total_paper_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 607 AND 615) AS f1f2_on_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND strategy_params->>'abGroup' = 'F1F2_CTRL_20261215') AS f1f2_off_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 522 AND 587) AS legacy66_running
FROM paper_trading.virtual_balance;
COMMIT;
SQL
'@

$tmpRemote = "/tmp/start_h1_f1f2_ctrl_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "대조군 9세션 착수 실패 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 F1+F2 전향 A/B 대조군 9세션 착수 완료! (총 9쌍 가동) ===" -ForegroundColor Green
