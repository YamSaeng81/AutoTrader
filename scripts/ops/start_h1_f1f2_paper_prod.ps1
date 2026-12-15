<#
.SYNOPSIS
    운영 24/7 서버에 H1 F1+F2(BTC 약세 차단 + 코인 24h >= +3.0%) LIVE_ALIGNED 전향 모의투자 세션 착수

.DESCRIPTION
    - 대상: 상위 4추세 전략(COMPOSITE_MTF_BTC, COMPOSITE_BREAKOUT, COMPOSITE_MTF_MOMENTUM,
            COMPOSITE_MOMENTUM_ICHIMOKU_V2) × 핵심 3코인(KRW-BTC, KRW-ETH, KRW-SOL) = 최대 12세션
    - 조건: H1, LIVE_ALIGNED, 초기자본 10,000,000원, maxHoldHours=24, stopLossPct=5.0,
            enableTelegram=false, strategyParams={paperExecutionMode: LIVE_ALIGNED,
            entryFilter.blockBtcBearMacro: true, entryFilter.minCoinRet24hPct: 3.0}
    - 안전장치:
      1) 이미 RUNNING 중인 H1 F1+F2 세션이 있으면 중복 생성 방지
      2) 비활성 전략은 스킵 로그만 남기고 나머지 활성 전략 세션 정상 생성
      3) 기존 H1 66세션(#522..587) 및 실거래(#216/#95) 절대 불변 확인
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

Write-Host "=== 운영 24/7 H1 F1+F2 LIVE_ALIGNED 전향 모의투자 착수 (최대 12세션) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

echo "=== [1/3] 헬스 · 기존 H1 F1+F2 중복 세션 확인 ==="
HEALTH=$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=$HEALTH | PROD_HEAD=$(git rev-parse --short HEAD)"

EXISTING=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT count(*) FROM paper_trading.virtual_balance
WHERE status = 'RUNNING'
  AND timeframe = 'H1'
  AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
  AND strategy_params->>'entryFilter.minCoinRet24hPct' IN ('3', '3.0')
  AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct');
COMMIT;
" | grep -E '^[0-9]+$' | head -n 1)
echo "EXISTING_H1_F1F2_RUNNING=$EXISTING"
if [[ "$EXISTING" != "0" ]]; then
  echo "ABORT: 이미 RUNNING 중인 H1 F1+F2 모의투자 세션이 ${EXISTING}건 있습니다. 중복 생성 방지를 위해 중단합니다." >&2
  exit 12
fi

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
if [[ -z "$TOKEN" ]]; then
  echo "ABORT: .env에서 NEXT_PUBLIC_API_TOKEN을 찾을 수 없습니다." >&2
  exit 13
fi

echo ""
echo "=== [2/3] H1 F1+F2 LIVE_ALIGNED 모의투자 세션 생성 ==="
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
    "COMPOSITE_BREAKOUT",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
]
COINS = ["KRW-BTC", "KRW-ETH", "KRW-SOL"]

created_ids = []
skipped = []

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
                    print(f"  [OK] #{sid}: {strat} / {coin} H1 (LIVE_ALIGNED + F1+F2)")
                else:
                    msg = str(body.get("error", body))
                    skipped.append((strat, coin, msg))
                    print(f"  [SKIP] {strat} / {coin}: {msg[:200]}")
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            if e.code == 400:
                skipped.append((strat, coin, err_body[:200]))
                print(f"  [SKIP 400] {strat} / {coin}: {err_body[:200]}")
            else:
                print(f"  [HTTP {e.code}] {strat} / {coin}: {err_body[:300]}", file=sys.stderr)
                sys.exit(20)

print(f"\nCREATED_TOTAL={len(created_ids)} (ID: {min(created_ids) if created_ids else '-'}..{max(created_ids) if created_ids else '-'})")
print(f"SKIPPED_TOTAL={len(skipped)}")
if not created_ids:
    sys.exit(21)
PY

echo ""
echo "=== [3/3] 사후 검증 (전체 슬롯 / H1 F1+F2 세션 수 / 기존 66세션 및 실거래 불변) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT
  count(*) FILTER (WHERE status = 'RUNNING') AS total_paper_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND strategy_params->>'entryFilter.minCoinRet24hPct' IN ('3', '3.0')
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')) AS h1_f1f2_running,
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

$tmpRemote = "/tmp/start_h1_f1f2_paper_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "H1 F1+F2 전향 모의투자 착수 실패 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 F1+F2 LIVE_ALIGNED 전향 모의투자 착수 완료! ===" -ForegroundColor Green
