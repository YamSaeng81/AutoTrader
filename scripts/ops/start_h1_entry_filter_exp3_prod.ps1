<#
.SYNOPSIS
    운영 24/7 서버 H1 진입 품질 필터 3차 실험 비동기 착수
    (Codex 사전 등록 설계: 상위 4추세 전략 × 8코인 × 3단독군 F1 / F2(>=+3.0%) / F3(>=3.0x))

.DESCRIPTION
    청산 규칙(24h TIME_STOP, SL 5%, TP 8%, 트레일링 OFF)은 v6 기본값으로 완전 고정하고,
    오직 옵트인 진입 품질 필터만 단독 적용해 효과를 검증한다.
      - Arm F1: blockBtcBearMacro = true (BTC H1 < 480H SMA & < 168H SMA 차단)
      - Arm F2: minCoinRet24hPct  = 3.0  (신호 봉 기준 24h 수익률 >= +3.0%)
      - Arm F3: minVolumeRatio20  = 3.0  (신호 봉 거래량 >= 직전 20봉 평균 × 3.0)
    옵션 -IncludeControl 지정 시 동일 빌드에서 v6 대조군(32+32)도 함께 재실행한다.
#>
[CmdletBinding()]
param(
    [switch]$IncludeControl,
    [switch]$ComboF1F2,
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

$includeControlFlag = if ($IncludeControl) { "1" } else { "0" }
$comboF1F2Flag = if ($ComboF1F2) { "1" } else { "0" }

Write-Host "=== 운영 24/7 H1 진입 품질 필터 3차 실험 착수 (ComboF1F2=$ComboF1F2, IncludeControl=$IncludeControl) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
INCLUDE_CONTROL="$includeControlFlag"
COMBO_F1F2="$comboF1F2Flag"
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
  echo "ABORT: 이미 RUNNING/PENDING 중인 백테스트 Job이 ${RUNNING_JOBS}건 있습니다." >&2
  exit 12
fi

TOKEN=$(grep -E '^NEXT_PUBLIC_API_TOKEN=' .env | head -n 1 | cut -d= -f2- | tr -d '\r')
if [[ -z "$TOKEN" ]]; then
  echo "ABORT: .env에서 NEXT_PUBLIC_API_TOKEN을 찾을 수 없습니다." >&2
  exit 13
fi

export TOKEN INCLUDE_CONTROL COMBO_F1F2 START_DATE END_DATE
python3 - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]
INCLUDE_CONTROL = os.environ["INCLUDE_CONTROL"] == "1"
COMBO_F1F2 = os.environ["COMBO_F1F2"] == "1"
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

ARMS = []
if COMBO_F1F2:
    ARMS.append(("Arm F1+F2: BTC 약세 차단 + 코인 24h >= +3.0%", {
        "entryFilter": {"blockBtcBearMacro": True, "minCoinRet24hPct": 3.0}
    }))
else:
    if INCLUDE_CONTROL:
        ARMS.append(("Arm CTRL: v6 기본 진입(필터 OFF)", {}))
    ARMS.extend([
        ("Arm F1: BTC 약세 매크로 차단 (480H & 168H)", {"entryFilter": {"blockBtcBearMacro": True}}),
        ("Arm F2: 코인 24h 모멘텀 >= +3.0%", {"entryFilter": {"minCoinRet24hPct": 3.0}}),
        ("Arm F3: 신호 봉 거래량 >= 20봉 평균 × 3.0", {"entryFilter": {"minVolumeRatio20": 3.0}}),
    ])

print("\n=== [2/3] 진입 필터 실험군 비동기 제출 (군당 BT 32 + WF 32) ===")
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
SELECT id, job_type, status, timeframe, strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst
FROM backtest_job ORDER BY id DESC LIMIT 10;
COMMIT;
SQL
'@

$tmpRemote = "/tmp/start_h1_exp3_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "H1 진입 필터 3차 실험 착수 중 오류 발생 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 진입 품질 필터 3차 실험 착수 완료! (완료 시 텔레그램 알림) ===" -ForegroundColor Green
Write-Host "완료 후 리포트: .\scripts\ops\report_h1_entry_filter_exp3_prod.ps1 -SavePath .\docs\evidence\h1-entry-filter-exp3-20261214.txt" -ForegroundColor Cyan
