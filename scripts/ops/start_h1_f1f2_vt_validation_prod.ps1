<#
.SYNOPSIS
    운영 24/7 H1 F1+F2(3.0%) × 역변동성 포지션 사이징(VolTarget 2.5% / 3.0%) 정식 백테스트 & Walk-Forward OOS 검증 착수

.DESCRIPTION
    4엔진 옵트인 VolTarget 배포 직후, 기존 F1+F2(3.0%, VT OFF) 대조군과 동일 조건(H1, 2024-12-01~2026-12-09,
    왕복비용 0.30%, 4개 추세 전략 × IN 8코인 + OOU 8코인)으로 VolTarget 2.5% / 3.0% (minScale=0.25)
    배치 백테스트 및 Walk-Forward OOS 검증을 비동기 제출한다.
    예상 소요 시간: IN+OOU 8 Job(256조합) 약 50~65분 (완료 시 텔레그램 알림).
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$StartDate = "2024-12-01",
    [string]$EndDate = "2026-12-09",
    [switch]$SkipOou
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

$skipOouFlag = if ($SkipOou) { "1" } else { "0" }
Write-Host "=== 운영 24/7 H1 F1+F2(3.0%) × VolTarget(2.5% / 3.0%) 정식 검증 배치 착수 ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
START_DATE="$StartDate"
END_DATE="$EndDate"
SKIP_OOU="$skipOouFlag"
"@ + "`n" + @'

echo "=== [1/4] 헬스 · 진행 중 Job 확인 · OOU 코인 선별 ==="
HEALTH=$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=$HEALTH | PROD_HEAD=$(git rev-parse --short HEAD)"

RUNNING_JOBS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT count(*) FROM backtest_job WHERE status IN ('RUNNING','PENDING');
COMMIT;
" | grep -E '^[0-9]+$' | head -n 1)
echo "RUNNING_JOBS=$RUNNING_JOBS"
if [[ "$RUNNING_JOBS" != "0" ]]; then
  echo "ABORT: 이미 RUNNING/PENDING 중인 Job이 ${RUNNING_JOBS}건 있습니다." >&2
  exit 12
fi

OOU_COINS=""
if [[ "$SKIP_OOU" != "1" ]]; then
  OOU_COINS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA \
    -v start_date="$START_DATE" -v end_date="$END_DATE" <<'SQL' | grep -E '^KRW-' | head -n 8 | paste -sd',' - || true
BEGIN TRANSACTION READ ONLY;
SELECT coin_pair
FROM candle_data
WHERE timeframe = 'H1'
  AND time >= (:'start_date'::date::timestamp AT TIME ZONE 'UTC')
  AND time < ((:'end_date'::date + INTERVAL '1 day')::timestamp AT TIME ZONE 'UTC')
  AND coin_pair NOT IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
GROUP BY coin_pair
HAVING count(*) >= 15000
ORDER BY SUM(volume * close) DESC
LIMIT 8;
COMMIT;
SQL
  )
fi
echo "OOU_COINS=${OOU_COINS:-SKIPPED_OR_NONE}"

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
if [[ -z "$TOKEN" ]]; then
  echo "ABORT: .env에서 NEXT_PUBLIC_API_TOKEN을 찾을 수 없습니다." >&2
  exit 13
fi

export TOKEN START_DATE END_DATE OOU_COINS
python3 - <<'PY'
import json, os, sys, urllib.error, urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]
START_DATE = os.environ["START_DATE"]
END_DATE = os.environ["END_DATE"]
OOU_RAW = os.environ.get("OOU_COINS", "").strip()
OOU_COINS = [c.strip() for c in OOU_RAW.split(",") if c.strip()] if OOU_RAW else []

BASE_COINS_8 = ["KRW-BTC","KRW-ETH","KRW-SOL","KRW-XRP","KRW-DOGE","KRW-ADA","KRW-LINK","KRW-AVAX"]
TREND4 = [
    "COMPOSITE_MTF_BTC",
    "COMPOSITE_BREAKOUT",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
]

def api_post(path, payload):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"HTTP_ERROR {e.code} on {path}: {e.read().decode('utf-8','replace')[:400]}", file=sys.stderr)
        sys.exit(20)

def submit_pair(label, coins, vt_pct):
    bt_req = {
        "coinPairs": coins,
        "strategyTypes": TREND4,
        "timeframe": "H1",
        "startDate": START_DATE,
        "endDate": END_DATE,
        "initialCapital": 10000000,
        "slippagePct": 0.1,
        "feePct": 0.05,
        "entryFilter": {"blockBtcBearMacro": True, "minCoinRet24hPct": 3.0},
        "volTarget": {"targetDailyVolPct": vt_pct, "minScale": 0.25},
    }
    wf_req = {**bt_req, "inSampleRatio": 0.7, "windowCount": 5}
    print(f"\n--- [{label}] ({len(TREND4)}전략 × {len(coins)}코인) ---")
    bt = api_post("/api/v1/backtest/batch-async", bt_req).get("data", {})
    wf = api_post("/api/v1/backtest/walk-forward-batch-async", wf_req).get("data", {})
    print(f"  BT_JOB_ID={bt.get('jobId')} | total={bt.get('total')}")
    print(f"  WF_JOB_ID={wf.get('jobId')} | total={wf.get('total')}")

print("\n=== [2/4] In-Universe 8코인 × 4전략: F1+F2(3.0%) × VT(2.5% / 3.0%) 제출 ===")
for vt in (2.5, 3.0):
    submit_pair(f"IN: F1+F2(3.0%) + VT({vt}%, minScale=0.25)", BASE_COINS_8, vt)

print("\n=== [3/4] Out-of-Universe 8코인 × 4전략: F1+F2(3.0%) × VT(2.5% / 3.0%) 제출 ===")
if OOU_COINS:
    print(f"선별된 OOU 코인 {len(OOU_COINS)}종: {', '.join(OOU_COINS)}")
    for vt in (2.5, 3.0):
        submit_pair(f"OOU: F1+F2(3.0%) + VT({vt}%, minScale=0.25)", OOU_COINS, vt)
else:
    print("OOU 생략됨")
PY

echo ""
echo "=== [4/4] 제출 직후 Job 큐 확인 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT id, job_type, status, timeframe, coin_pair, strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst
FROM backtest_job ORDER BY id DESC LIMIT 10;
COMMIT;
SQL
'@

$tmpRemote = "/tmp/start_h1_f1f2_vt_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "H1 F1+F2 × VT 검증 착수 실패 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 F1+F2 × VT 검증 배치 착수 완료! 완료 텔레그램 수신 후 아래 명령으로 리포트를 확인하세요 ===" -ForegroundColor Green
Write-Host ".\scripts\ops\report_h1_f1f2_vt_validation_prod.ps1 -SavePath .\docs\evidence\h1-f1f2-vt-validation-20261215.txt" -ForegroundColor Cyan
