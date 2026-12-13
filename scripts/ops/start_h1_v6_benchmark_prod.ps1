<#
.SYNOPSIS
운영 서버(yhpapa.iptime.org)에서 동일 v6 엔진 기준 H1 벤치마크(8코인 × 핵심 전략 10종 = 80조합 백테스트 + Walk-Forward)를 비동기 착수합니다.

.DESCRIPTION
- 목적: M15 v6 전멸(-23.6% ~ -65.7%) 원인이 "M15 노이즈/과매매" 때문인지, "v6(look-ahead 제거) 후 현행 전략 자체 기대값 문제"인지 동일 조건(2024-12-01 ~ 2026-12-09, 8코인, 수수료 0.05%, 슬리피지 0.1%)으로 정밀 대조.
- 대상 전략(10종): 핵심(TRADABLE) 전략 전원 (DAILY_SMA20 포함)
  COMPOSITE_MOMENTUM_ICHIMOKU_V2, COMPOSITE_BREAKOUT, COMPOSITE_REGIME_ROUTER,
  COMPOSITE_MTF_BTC, COMPOSITE_MTF_MOMENTUM, COMPOSITE_MTF_CONFIRMED,
  COMPOSITE_MEANREV_BB, COMPOSITE_PULLBACK_MTF, HEIKIN_ASHI_STOCH, DAILY_SMA20
- 추가 점검: 사전 단계에서 8코인 H1 캔들 커버리지와 최근 72시간 backend ERROR/Exception 상위 25줄을 읽기 전용으로 함께 출력.
- 안전장치:
  1) /actuator/health UP 확인 및 실거래 RUNNING 세션 확인
  2) 이미 RUNNING/PENDING 중인 H1 배치/WF Job이 있으면 중복 제출 방지
  3) API 토큰·비밀값 절대 출력 금지, 기존 실거래·모의투자 세션(66세션 및 M15 18세션) 일절 미변경

.EXAMPLE
.\scripts\ops\start_h1_v6_benchmark_prod.ps1
.\scripts\ops\start_h1_v6_benchmark_prod.ps1 -DryRun
#>
[CmdletBinding()]
param(
    [string]$HostName = "yhpapa.iptime.org",
    [int]$Port = 1822,
    [string]$UserName = "manicstr",
    [string]$StartDate = "2024-12-01",
    [string]$EndDate = "2026-12-09",
    [switch]$DryRun,
    [switch]$SkipBacktest,
    [switch]$SkipWalkForward
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)

function Invoke-RemoteBash {
    param(
        [Parameter(Mandatory = $true)][string]$ScriptText,
        [Parameter(Mandatory = $true)][string]$RemoteTempPath
    )
    $normalized = $ScriptText -replace "`r`n", "`n"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $b64 = [Convert]::ToBase64String($utf8NoBom.GetBytes($normalized))
    $remoteCmd = "tr -d '\r\n' | base64 -d > '$RemoteTempPath' && bash '$RemoteTempPath'; rc=`$?; rm -f '$RemoteTempPath'; exit `$rc"
    $b64 | & ssh -p $Port "${UserName}@${HostName}" $remoteCmd | Out-Host
    return $LASTEXITCODE
}

$dryRunFlag = if ($DryRun) { "1" } else { "0" }
$skipBtFlag = if ($SkipBacktest) { "1" } else { "0" }
$skipWfFlag = if ($SkipWalkForward) { "1" } else { "0" }

$remoteScript = @"
set -euo pipefail
cd ~/crypto_trader/AutoTrader

START_DATE="$StartDate"
END_DATE="$EndDate"
DRY_RUN="$dryRunFlag"
SKIP_BT="$skipBtFlag"
SKIP_WF="$skipWfFlag"

echo "=== [1/4] 운영 서버 헬스 · H1 캔들 커버리지 · 최근 72h 에러 요약 (READ ONLY) ==="
HEALTH=`$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=`$HEALTH"
echo "`$HEALTH" | grep -q '"status":"UP"' || { echo "ABORT: backend 헬스 비정상" >&2; exit 10; }

TOKEN=`$(grep -E '^API_TOKEN=' .env 2>/dev/null | head -n1 | cut -d= -f2- || true)
if [ -z "`$TOKEN" ]; then
  echo "ABORT: .env에서 API_TOKEN을 찾지 못했습니다." >&2
  exit 11
fi

echo "--- 최근 72시간 backend ERROR/Exception/OOM (최대 25줄) ---"
docker compose -f docker-compose.prod.yml logs --since 72h backend 2>&1 \
  | grep -iE 'ERROR|OutOfMemoryError|Exception' \
  | tail -n 25 || true

echo "--- 8코인 H1 캔들 커버리지 (2024-12-01 ~ 2026-12-09) ---"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT
  coin_pair,
  count(*) AS h1_bars,
  to_char(min(time) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD') AS min_kst,
  to_char(max(time) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD') AS max_kst
FROM candle_data
WHERE timeframe = 'H1'
  AND coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
  AND time >= '2024-12-01 00:00:00+09'::timestamptz
  AND time <= '2026-12-09 23:59:59+09'::timestamptz
GROUP BY coin_pair
ORDER BY coin_pair;
COMMIT;
SQL

RUNNING_H1_JOBS=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "
SELECT count(*) FROM backtest_job
WHERE status IN ('RUNNING','PENDING')
  AND timeframe = 'H1'
  AND job_type IN ('BATCH','WALK_FORWARD_BATCH');
" < /dev/null | tr -d '[:space:]')

REAL_RUNNING=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "
SELECT count(*) FROM (
  SELECT id FROM live_trading_session WHERE status = 'RUNNING' AND session_type = 'REAL'
  UNION ALL
  SELECT id FROM dynamic_session WHERE status = 'RUNNING' AND trading_mode = 'REAL'
) t;
" < /dev/null | tr -d '[:space:]')

echo "REAL_RUNNING=`$REAL_RUNNING (기대: 2 = LIVE #216 + DYNAMIC #95)"
echo "RUNNING_H1_BATCH_JOBS=`$RUNNING_H1_JOBS"

if [ "`$RUNNING_H1_JOBS" -gt 0 ]; then
  echo "ABORT: 이미 RUNNING/PENDING 중인 H1 배치/WF Job이 `$RUNNING_H1_JOBS건 있습니다. 중복 제출 방지를 위해 중단합니다." >&2
  exit 12
fi

if [ "`$DRY_RUN" = "1" ]; then
  echo "DRY_RUN=1: 사전 점검 통과. 실제 API 요청을 보내지 않고 종료합니다."
  exit 0
fi

export API_TOKEN_INTERNAL="`$TOKEN"
export H1_START_DATE="`$START_DATE"
export H1_END_DATE="`$END_DATE"
export H1_SKIP_BT="`$SKIP_BT"
export H1_SKIP_WF="`$SKIP_WF"

python3 - <<'PY'
import json
import os
import sys
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["API_TOKEN_INTERNAL"]
START_DATE = os.environ["H1_START_DATE"]
END_DATE = os.environ["H1_END_DATE"]
SKIP_BT = os.environ["H1_SKIP_BT"] == "1"
SKIP_WF = os.environ["H1_SKIP_WF"] == "1"

STRATEGIES_10 = [
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
    "COMPOSITE_BREAKOUT",
    "COMPOSITE_REGIME_ROUTER",
    "COMPOSITE_MTF_BTC",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MTF_CONFIRMED",
    "COMPOSITE_MEANREV_BB",
    "COMPOSITE_PULLBACK_MTF",
    "HEIKIN_ASHI_STOCH",
    "DAILY_SMA20",
]

COINS_8 = [
    "KRW-BTC",
    "KRW-ETH",
    "KRW-SOL",
    "KRW-XRP",
    "KRW-DOGE",
    "KRW-ADA",
    "KRW-LINK",
    "KRW-AVAX",
]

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
        print(f"HTTP_ERROR {e.code} on {path}: {body[:300]}", file=sys.stderr)
        sys.exit(20)

if not SKIP_BT:
    print("\n=== [2/4] H1 배치 백테스트 v6 비동기 제출 (8코인 × 10전략 = 80조합) ===")
    status, body = api_post("/api/v1/backtest/batch-async", {
        "coinPairs": COINS_8,
        "strategyTypes": STRATEGIES_10,
        "timeframe": "H1",
        "startDate": START_DATE,
        "endDate": END_DATE,
        "initialCapital": 10000000,
        "slippagePct": 0.1,
        "feePct": 0.05,
    })
    d = body.get("data", {})
    print(f"H1_BACKTEST_BATCH_JOB_ID={d.get('jobId')} | total={d.get('total')} | {d.get('message')}")
else:
    print("\n=== [2/4] H1 배치 백테스트 건너뜀 (-SkipBacktest) ===")

if not SKIP_WF:
    print("\n=== [3/4] H1 Walk-Forward v6 배치 비동기 제출 (8코인 × 10전략 = 80조합) ===")
    status, body = api_post("/api/v1/backtest/walk-forward-batch-async", {
        "coinPairs": COINS_8,
        "strategyTypes": STRATEGIES_10,
        "timeframe": "H1",
        "startDate": START_DATE,
        "endDate": END_DATE,
        "inSampleRatio": 0.7,
        "windowCount": 5,
        "initialCapital": 10000000,
        "slippagePct": 0.1,
        "feePct": 0.05,
    })
    d = body.get("data", {})
    print(f"H1_WALK_FORWARD_BATCH_JOB_ID={d.get('jobId')} | total={d.get('total')} | {d.get('message')}")
else:
    print("\n=== [3/4] H1 Walk-Forward 배치 건너뜀 (-SkipWalkForward) ===")
PY

echo ""
echo "=== [4/4] 제출 직후 Job 큐 확인 (READ ONLY) ==="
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
LIMIT 6;
COMMIT;
SQL
"@

$tmpRemote = "/tmp/start_h1_v6_benchmark_" + [Guid]::NewGuid().ToString("N") + ".sh"
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath $tmpRemote
if ($rc -ne 0) {
    throw "H1 v6 벤치마크 착수 중 오류 발생 (exit=$rc)"
}

Write-Host ""
Write-Host "=== H1 v6 벤치마크 착수 완료! (완료 시 텔레그램 알림, 약 35~50분 예상) ===" -ForegroundColor Green
Write-Host "완료 후 비교표 조회: .\scripts\ops\compare_m15_vs_h1_v6_prod.ps1" -ForegroundColor Cyan
