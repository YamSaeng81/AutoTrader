<#
.SYNOPSIS
    운영 24/7 서버 H1 청산 레버 2차 실험 비동기 착수
    (상위 4추세 전략 × 8코인 × 4군: maxHoldHours 48h / 72h / 0(무제한), stopLossPct 3.0%)

.DESCRIPTION
    1차 트레일링 실험에서 확인된 핵심 가설("추세 4전략은 +8% TP 꼬리 수익이 수익원이며,
    24h TIME_STOP(77%)이 추세 성장을 자르고 STOP_LOSS(-5%)가 손실을 키운다")을 검증한다.

    대상 전략 (H1 Gross PF ≥ 1.08 상위 4추세 전략):
      - COMPOSITE_MTF_BTC
      - COMPOSITE_BREAKOUT
      - COMPOSITE_MTF_MOMENTUM
      - COMPOSITE_MOMENTUM_ICHIMOKU_V2

    실험군 (모두 H1, 2024-12-01~2026-12-09, 8코인, fee 0.05%, slip 0.1%, WF 5창·IS 70%, 트레일링 OFF):
      - Arm A1: maxHoldHours = 48 (BT 32 + WF 32)
      - Arm A2: maxHoldHours = 72 (BT 32 + WF 32)
      - Arm A3: maxHoldHours = 0  (무제한, BT 32 + WF 32)
      - Arm B1: stopLossPct  = 3.0 (24h 유지 + 손절 하한 3.0%, BT 32 + WF 32)
    대조군은 동일 기간·동일 v6 조건으로 완료된 Job #72/#73 (24h, SL 5%)을 사용한다.
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$StartDate = "2024-12-01",
    [string]$EndDate = "2026-12-09"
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

Write-Host "=== 운영 24/7 H1 청산 레버 2차 실험 착수 (4전략 × 8코인 × 4군 = 8 Job / 256조합) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
START_DATE="$StartDate"
END_DATE="$EndDate"
"@ + @'

echo "=== [1/3] 운영 서버 헬스 · 기존 실행 중 Job 확인 ==="
HEALTH=$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=$HEALTH"
echo "PROD_HEAD=$(git rev-parse --short HEAD)"

RUNNING_JOBS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
BEGIN TRANSACTION READ ONLY;
SELECT count(*) FROM backtest_job WHERE status IN ('RUNNING','PENDING');
COMMIT;
" | grep -E '^[0-9]+$' | head -n 1)
echo "RUNNING_JOBS=$RUNNING_JOBS"
if [[ "$RUNNING_JOBS" != "0" ]]; then
  echo "ABORT: 이미 RUNNING/PENDING 중인 백테스트 Job이 ${RUNNING_JOBS}건 있습니다. 중복 제출 방지를 위해 중단합니다." >&2
  exit 12
fi

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
if [[ -z "$TOKEN" ]]; then
  echo "ABORT: .env에서 NEXT_PUBLIC_API_TOKEN을 찾을 수 없습니다." >&2
  exit 13
fi

export TOKEN START_DATE END_DATE
python3 - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]
START_DATE = os.environ["START_DATE"]
END_DATE = os.environ["END_DATE"]

COINS_8 = [
    "KRW-BTC", "KRW-ETH", "KRW-SOL", "KRW-XRP",
    "KRW-DOGE", "KRW-ADA", "KRW-LINK", "KRW-AVAX",
]

TREND4_STRATEGIES = [
    "COMPOSITE_MTF_BTC",
    "COMPOSITE_BREAKOUT",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
]

COMMON_BT = {
    "coinPairs": COINS_8,
    "strategyTypes": TREND4_STRATEGIES,
    "timeframe": "H1",
    "startDate": START_DATE,
    "endDate": END_DATE,
    "initialCapital": 10000000,
    "slippagePct": 0.1,
    "feePct": 0.05,
}

COMMON_WF = {
    **COMMON_BT,
    "inSampleRatio": 0.7,
    "windowCount": 5,
}

def api_post(path, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        BASE + path,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {TOKEN}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        print(f"HTTP_ERROR {e.code} on {path}: {body[:400]}", file=sys.stderr)
        sys.exit(20)

ARMS = [
    ("Arm A1: maxHoldHours=48", {"maxHoldHours": 48}),
    ("Arm A2: maxHoldHours=72", {"maxHoldHours": 72}),
    ("Arm A3: maxHoldHours=0 (무제한)", {"maxHoldHours": 0}),
    ("Arm B1: stopLossPct=3.0 (24h 유지)", {"stopLossPct": 3.0}),
]

print("\n=== [2/3] 4개 실험군 비동기 제출 (군당 BT 32 + WF 32) ===")
for label, extra in ARMS:
    print(f"\n--- [{label}] ---")
    _, bt_body = api_post("/api/v1/backtest/batch-async", {**COMMON_BT, **extra})
    bt = bt_body.get("data", {})
    print(f"  BT_JOB_ID={bt.get('jobId')} | total={bt.get('total')} | {bt.get('message')}")

    _, wf_body = api_post("/api/v1/backtest/walk-forward-batch-async", {**COMMON_WF, **extra})
    wf = wf_body.get("data", {})
    print(f"  WF_JOB_ID={wf.get('jobId')} | total={wf.get('total')} | {wf.get('message')}")
PY

echo ""
echo "=== [3/3] 제출 직후 Job 큐 확인 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT
  id,
  job_type,
  status,
  timeframe,
  strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst
FROM backtest_job
ORDER BY id DESC
LIMIT 10;
COMMIT;
SQL
'@

$tmpRemote = "/tmp/start_h1_exp2_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "H1 2차 실험 착수 중 오류 발생 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 청산 레버 2차 실험 착수 완료! (약 55~65분 예상, 완료 시 텔레그램 알림) ===" -ForegroundColor Green
Write-Host "완료 후 비교표 조회: .\scripts\ops\report_h1_exit_lever_exp2_prod.ps1 -SavePath .\docs\evidence\h1-exit-lever-exp2-20261214.txt" -ForegroundColor Cyan
