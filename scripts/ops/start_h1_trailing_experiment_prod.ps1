<#
.SYNOPSIS
    운영 24/7 서버에서 H1 개선 검증 배치(실험 1: DAILY_SMA20 maxHoldHours=0, 실험 2: 상위 5전략 트레일링 프리셋) 비동기 착수

.DESCRIPTION
    Codex 사전 등록 기준(2026-12-14)에 따라 기존 H1 v6 벤치마크와 완전히 동일한 기간·8코인·수수료·슬리피지·WF 조건으로
    운영 서버(yhpapa.iptime.org)에 비동기 배치 백테스트 및 Walk-Forward 배치를 제출한다.

    - Experiment = "sma20":
      DAILY_SMA20 × 8코인, H1, maxHoldHours=0, 트레일링 OFF (BT 8조합 + WF 8조합)
    - Experiment = "trailing":
      상위 5전략(COMPOSITE_MTF_BTC, COMPOSITE_BREAKOUT, COMPOSITE_MTF_MOMENTUM,
      COMPOSITE_MOMENTUM_ICHIMOKU_V2, HEIKIN_ASHI_STOCH) × 8코인 × 2군:
      보수형(2.5/1.5/0.5) BT 40 + WF 40, 표준형(3.0/2.0/0.5) BT 40 + WF 40
    - Experiment = "all" (기본값):
      실험 1 + 실험 2 일괄 제출 (선택 옵션 -IncludeControl 시 v6 대조군 40조합도 동일 빌드에서 재실행)
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "sma20", "trailing")]
    [string]$Experiment = "all",
    [switch]$IncludeControl,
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

Write-Host "=== 운영 24/7 H1 개선 검증 배치 착수 (Experiment=$Experiment, IncludeControl=$IncludeControl) ===" -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
EXPERIMENT="$Experiment"
INCLUDE_CONTROL="$includeControlFlag"
START_DATE="$StartDate"
END_DATE="$EndDate"
"@ + @'

echo "=== [1/3] 운영 서버 헬스 · 실거래 세션 · 기존 실행 중 Job 확인 ==="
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

export TOKEN EXPERIMENT INCLUDE_CONTROL START_DATE END_DATE
python3 - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["TOKEN"]
EXPERIMENT = os.environ["EXPERIMENT"]
INCLUDE_CONTROL = os.environ["INCLUDE_CONTROL"] == "1"
START_DATE = os.environ["START_DATE"]
END_DATE = os.environ["END_DATE"]

COINS_8 = [
    "KRW-BTC", "KRW-ETH", "KRW-SOL", "KRW-XRP",
    "KRW-DOGE", "KRW-ADA", "KRW-LINK", "KRW-AVAX",
]

TOP5_STRATEGIES = [
    "COMPOSITE_MTF_BTC",
    "COMPOSITE_BREAKOUT",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
    "HEIKIN_ASHI_STOCH",
]

COMMON_BT = {
    "coinPairs": COINS_8,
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

def submit_pair(label, strategies, extra_fields):
    print(f"\n--- [{label}] 배치 백테스트 & WF 제출 ({len(strategies)}전략 × {len(COINS_8)}코인) ---")
    _, bt_body = api_post("/api/v1/backtest/batch-async", {
        **COMMON_BT,
        "strategyTypes": strategies,
        **extra_fields,
    })
    bt = bt_body.get("data", {})
    print(f"  BT_JOB_ID={bt.get('jobId')} | total={bt.get('total')} | {bt.get('message')}")

    _, wf_body = api_post("/api/v1/backtest/walk-forward-batch-async", {
        **COMMON_WF,
        "strategyTypes": strategies,
        **extra_fields,
    })
    wf = wf_body.get("data", {})
    print(f"  WF_JOB_ID={wf.get('jobId')} | total={wf.get('total')} | {wf.get('message')}")

print("\n=== [2/3] 비동기 검증 배치 제출 ===")
if EXPERIMENT in ("all", "sma20"):
    submit_pair("실험 1: DAILY_SMA20 maxHoldHours=0", ["DAILY_SMA20"], {"maxHoldHours": 0})

if EXPERIMENT in ("all", "trailing"):
    if INCLUDE_CONTROL:
        submit_pair("실험 2-대조군: 상위 5전략 v6 기본(트레일링 OFF)", TOP5_STRATEGIES, {})
    submit_pair("실험 2-보수형: 상위 5전략 트레일링 2.5/1.5/0.5", TOP5_STRATEGIES, {
        "profitTrailing": {"activationPct": 2.5, "distancePct": 1.5, "breakevenBufferPct": 0.5}
    })
    submit_pair("실험 2-표준형: 상위 5전략 트레일링 3.0/2.0/0.5", TOP5_STRATEGIES, {
        "profitTrailing": {"activationPct": 3.0, "distancePct": 2.0, "breakevenBufferPct": 0.5}
    })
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
  coin_pair,
  strategy_name,
  completed_chunks || '/' || COALESCE(total_chunks::text, '?') AS progress,
  to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst
FROM backtest_job
ORDER BY id DESC
LIMIT 10;
COMMIT;
SQL
'@

$tmpRemote = "/tmp/start_h1_trailing_exp_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "H1 개선 검증 배치 착수 중 오류 발생 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 개선 검증 배치 착수 완료! (완료 시 텔레그램 알림이 전송됩니다) ===" -ForegroundColor Green
