<#
.SYNOPSIS
운영 서버(yhpapa.iptime.org)에서 24/7 M15 검증(백테스트 배치 + Walk-Forward 배치 + LIVE_ALIGNED 모의투자 27세션)을 안전하게 착수합니다.

.DESCRIPTION
- 대상 전략(9종): DAILY_SMA20(H1 전용)을 제외한 TRADABLE 9종
  COMPOSITE_MOMENTUM_ICHIMOKU_V2, COMPOSITE_BREAKOUT, COMPOSITE_REGIME_ROUTER,
  COMPOSITE_MTF_BTC, COMPOSITE_MTF_MOMENTUM, COMPOSITE_MTF_CONFIRMED,
  COMPOSITE_MEANREV_BB, COMPOSITE_PULLBACK_MTF, HEIKIN_ASHI_STOCH
- 백테스트·Walk-Forward 배치 범위: 최근 2년(2024-12-01 ~ 2026-12-09) × 8코인(BTC/ETH/SOL/XRP/DOGE/ADA/LINK/AVAX) × 9전략 = 각 72조합 (비동기 실행, 완료 시 텔레그램 알림)
- LIVE_ALIGNED M15 모의투자: 3코인(BTC/ETH/SOL) × 9전략 = 27세션 (초기자본 1,000,000원, enableTelegram=false, paperExecutionMode=LIVE_ALIGNED)
- 안전장치:
  1) /actuator/health UP 확인
  2) 실거래 세션(LIVE #216, DYNAMIC #95) RUNNING 유지 확인
  3) 모의투자 상한(120세션) 여유 확인 및 동일 M15 LIVE_ALIGNED 중복 생성 방지
  4) API 토큰·비밀값 절대 출력 금지, 기존 66개 검증 세션 성과 미열람

.EXAMPLE
.\scripts\ops\start_m15_validation_prod.ps1
.\scripts\ops\start_m15_validation_prod.ps1 -DryRun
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
    [switch]$SkipWalkForward,
    [switch]$SkipPaper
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
$skipPaperFlag = if ($SkipPaper) { "1" } else { "0" }

$remoteScript = @"
set -euo pipefail
cd ~/crypto_trader/AutoTrader

START_DATE="$StartDate"
END_DATE="$EndDate"
DRY_RUN="$dryRunFlag"
SKIP_BT="$skipBtFlag"
SKIP_WF="$skipWfFlag"
SKIP_PAPER="$skipPaperFlag"

echo "=== [1/4] 운영 서버 헬스 및 사전 안전 점검 (READ ONLY) ==="
HEALTH=`$(curl -fsS http://127.0.0.1:8080/actuator/health)
echo "HEALTH=`$HEALTH"
echo "`$HEALTH" | grep -q '"status":"UP"' || { echo "ABORT: backend 헬스 비정상" >&2; exit 10; }

TOKEN=`$(grep -E '^API_TOKEN=' .env 2>/dev/null | head -n1 | cut -d= -f2- || true)
if [ -z "`$TOKEN" ]; then
  echo "ABORT: .env에서 API_TOKEN을 찾지 못했습니다." >&2
  exit 11
fi

RUNNING_PAPER=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "
SELECT count(*) FROM paper_trading.virtual_balance WHERE status = 'RUNNING';
" < /dev/null | tr -d '[:space:]')

EXISTING_M15_ALIGNED=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "
SELECT count(*) FROM paper_trading.virtual_balance
WHERE status = 'RUNNING'
  AND timeframe = 'M15'
  AND strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED';
" < /dev/null | tr -d '[:space:]')

REAL_RUNNING=`$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tAc "
SELECT count(*) FROM (
  SELECT id FROM live_trading_session WHERE status = 'RUNNING' AND session_type = 'REAL'
  UNION ALL
  SELECT id FROM dynamic_session WHERE status = 'RUNNING' AND trading_mode = 'REAL'
) t;
" < /dev/null | tr -d '[:space:]')

echo "REAL_RUNNING=`$REAL_RUNNING (기대: 2 = LIVE #216 + DYNAMIC #95)"
if [ "`$REAL_RUNNING" -lt 1 ]; then
  echo "WARNING: 실거래 RUNNING 세션이 0개입니다. 의도된 상태인지 확인하세요." >&2
fi
echo "RUNNING_PAPER=`$RUNNING_PAPER / 120 (신규 예정: 27)"
echo "EXISTING_M15_LIVE_ALIGNED=`$EXISTING_M15_ALIGNED"

if [ "`$SKIP_PAPER" = "0" ]; then
  if [ "`$((RUNNING_PAPER + 27))" -gt 120 ]; then
    echo "ABORT: 모의투자 동시 세션 상한(120) 초과 예정 (`$RUNNING_PAPER + 27 > 120)" >&2
    exit 12
  fi
  if [ "`$EXISTING_M15_ALIGNED" -gt 0 ]; then
    echo "ABORT: 이미 RUNNING 중인 M15 LIVE_ALIGNED 모의 세션이 `$EXISTING_M15_ALIGNED개 있습니다. 중복 방지를 위해 중단합니다." >&2
    echo "       모의 세션을 건너뛰고 배치만 제출하려면 -SkipPaper 옵션을 사용하세요." >&2
    exit 13
  fi
fi

if [ "`$DRY_RUN" = "1" ]; then
  echo "DRY_RUN=1: 사전 점검 통과. 실제 API 요청을 보내지 않고 종료합니다."
  exit 0
fi

export API_TOKEN_INTERNAL="`$TOKEN"
export M15_START_DATE="`$START_DATE"
export M15_END_DATE="`$END_DATE"
export M15_SKIP_BT="`$SKIP_BT"
export M15_SKIP_WF="`$SKIP_WF"
export M15_SKIP_PAPER="`$SKIP_PAPER"

python3 - <<'PY'
import json
import os
import sys
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8080"
TOKEN = os.environ["API_TOKEN_INTERNAL"]
START_DATE = os.environ["M15_START_DATE"]
END_DATE = os.environ["M15_END_DATE"]
SKIP_BT = os.environ["M15_SKIP_BT"] == "1"
SKIP_WF = os.environ["M15_SKIP_WF"] == "1"
SKIP_PAPER = os.environ["M15_SKIP_PAPER"] == "1"

STRATEGIES = [
    "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
    "COMPOSITE_BREAKOUT",
    "COMPOSITE_REGIME_ROUTER",
    "COMPOSITE_MTF_BTC",
    "COMPOSITE_MTF_MOMENTUM",
    "COMPOSITE_MTF_CONFIRMED",
    "COMPOSITE_MEANREV_BB",
    "COMPOSITE_PULLBACK_MTF",
    "HEIKIN_ASHI_STOCH",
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

COINS_PAPER_3 = [
    "KRW-BTC",
    "KRW-ETH",
    "KRW-SOL",
]

def post_json(path: str, payload: dict) -> dict:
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
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_text = e.read().decode("utf-8", errors="replace")
        print(f"ERROR: POST {path} HTTP {e.code}: {err_text}", file=sys.stderr)
        sys.exit(20)
    if not body.get("success", False):
        print(f"ERROR: POST {path} success=false: {body.get('error')}", file=sys.stderr)
        sys.exit(21)
    return body.get("data")

if not SKIP_BT:
    print("\n=== [2/4] M15 배치 백테스트 비동기 제출 (8코인 × 9전략 = 72조합) ===")
    bt_res = post_json("/api/v1/backtest/batch-async", {
        "coinPairs": COINS_8,
        "strategyTypes": STRATEGIES,
        "timeframe": "M15",
        "startDate": START_DATE,
        "endDate": END_DATE,
        "initialCapital": 10000000,
        "slippagePct": 0.1,
        "feePct": 0.05,
    })
    print(f"BACKTEST_BATCH_JOB_ID={bt_res.get('jobId')} | total={bt_res.get('total')} | {bt_res.get('message')}")
else:
    print("\n=== [2/4] M15 배치 백테스트 생략 (-SkipBacktest) ===")

if not SKIP_WF:
    print("\n=== [3/4] M15 Walk-Forward 배치 비동기 제출 (8코인 × 9전략 = 72조합) ===")
    wf_res = post_json("/api/v1/backtest/walk-forward-batch-async", {
        "coinPairs": COINS_8,
        "strategyTypes": STRATEGIES,
        "timeframe": "M15",
        "startDate": START_DATE,
        "endDate": END_DATE,
        "inSampleRatio": 0.7,
        "windowCount": 5,
        "initialCapital": 10000000,
        "slippagePct": 0.1,
        "feePct": 0.05,
    })
    print(f"WALK_FORWARD_BATCH_JOB_ID={wf_res.get('jobId')} | total={wf_res.get('total')} | {wf_res.get('message')}")
else:
    print("\n=== [3/4] M15 Walk-Forward 배치 생략 (-SkipWalkForward) ===")

if not SKIP_PAPER:
    print("\n=== [4/4] LIVE_ALIGNED M15 모의투자 세션 개시 (BTC/ETH/SOL × 활성 TRADABLE 전략) ===")
    created_ids = []
    skipped = []
    for coin in COINS_PAPER_3:
        coin_ids = []
        for strat in STRATEGIES:
            payload = {
                "strategyType": strat,
                "coinPair": coin,
                "timeframe": "M15",
                "initialCapital": 1000000,
                "enableTelegram": False,
                "strategyParams": {
                    "paperExecutionMode": "LIVE_ALIGNED",
                },
            }
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                BASE + "/api/v1/paper-trading/sessions",
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {TOKEN}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                if not body.get("success", False):
                    err_msg = str(body.get("error"))
                    skipped.append((coin, strat, err_msg))
                    continue
                sid = body.get("data", {}).get("id")
                coin_ids.append(sid)
                created_ids.append(sid)
            except urllib.error.HTTPError as e:
                err_text = e.read().decode("utf-8", errors="replace")
                if e.code == 400:
                    skipped.append((coin, strat, err_text))
                else:
                    print(f"ERROR: POST /sessions ({coin}, {strat}) HTTP {e.code}: {err_text}", file=sys.stderr)
                    sys.exit(20)
        if coin_ids:
            print(f"  {coin}: {len(coin_ids)}세션 생성 (ID: {min(coin_ids)}..{max(coin_ids)})")
        else:
            print(f"  {coin}: 0세션 생성")
    if created_ids:
        print(f"CREATED_M15_PAPER_TOTAL={len(created_ids)} (ID 범위: {min(created_ids)}..{max(created_ids)})")
    else:
        print("CREATED_M15_PAPER_TOTAL=0")
    if skipped:
        seen_strats = {}
        for _, st, msg in skipped:
            seen_strats.setdefault(st, msg)
        print(f"SKIPPED_GATE_STRATEGIES={len(seen_strats)}종 (총 {len(skipped)}건 스킵):")
        for st, msg in seen_strats.items():
            print(f"  - {st}: {msg[:180]}")
else:
    print("\n=== [4/4] LIVE_ALIGNED M15 모의투자 개시 생략 (-SkipPaper) ===")
PY

echo ""
echo "=== 최종 사후 확인 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -c "
BEGIN TRANSACTION READ ONLY;
SELECT id, job_type, status, timeframe, coin_pair, strategy_name, completed_chunks, total_chunks
FROM backtest_job
ORDER BY id DESC
LIMIT 4;

SELECT
  count(*) FILTER (WHERE status = 'RUNNING') AS total_paper_running,
  count(*) FILTER (WHERE status = 'RUNNING' AND timeframe = 'M15' AND strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED') AS m15_aligned_running
FROM paper_trading.virtual_balance;

SELECT strategy_name, is_active, to_char(updated_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS updated_kst
FROM strategy_type_enabled
WHERE is_active = false
ORDER BY strategy_name;

SELECT strategy_name, timeframe, is_active, LEFT(COALESCE(disabled_reason, ''), 80) AS reason
FROM strategy_timeframe_enabled
WHERE is_active = false AND timeframe = 'M15'
ORDER BY strategy_name;
COMMIT;
" < /dev/null
echo "=== 운영 24/7 M15 검증 착수 완료! ==="
"@

Write-Host "운영 서버(${UserName}@${HostName}:${Port})에 24/7 M15 검증 착수를 실행합니다..." -ForegroundColor Cyan
Write-Host "※ OpenSSH가 비밀번호를 직접 요청합니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor DarkGray
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath "/tmp/start_m15_val.sh"
if ($rc -ne 0) {
    throw "M15 검증 착수 중 오류 발생 (exit=$rc)"
}
