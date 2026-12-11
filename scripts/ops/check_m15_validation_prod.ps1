<#
.SYNOPSIS
운영 서버에서 실행 중인 M15 백테스트·Walk-Forward 배치 진행률과 M15 LIVE_ALIGNED 27세션 현황만 읽기 전용으로 확인합니다.

.DESCRIPTION
- 완전 읽기 전용(BEGIN TRANSACTION READ ONLY).
- 기존 H1 검증 66세션의 중간 성과는 절대 조회하지 않습니다 (timeframe='M15' AND paperExecutionMode='LIVE_ALIGNED'만 필터링).
- 백테스트/Walk-Forward 배치 Job 상태 및 진행률, 완료된 M15 Walk-Forward 판정 요약, M15 LIVE_ALIGNED 모의 세션 경과시간·포지션·손익 요약을 표시합니다.
#>
[CmdletBinding()]
param(
    [string]$HostName = "yhpapa.iptime.org",
    [int]$Port = 1822,
    [string]$UserName = "manicstr"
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

$remoteScript = @'
set -euo pipefail
cd ~/crypto_trader/AutoTrader

echo "=== 1. 조회 시각 (KST) 및 헬스 ==="
TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST'
curl -fsS http://127.0.0.1:8080/actuator/health
echo ""

echo "=== 2. 최근 비동기 백테스트 / Walk-Forward Job 진행률 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -c "
BEGIN TRANSACTION READ ONLY;
SELECT id,
       job_type,
       status,
       timeframe,
       completed_chunks || '/' || COALESCE(total_chunks::text, '-') AS progress,
       to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS created_kst,
       to_char(updated_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS updated_kst,
       LEFT(COALESCE(error_message, ''), 60) AS err
FROM backtest_job
WHERE timeframe = 'M15'
ORDER BY id DESC
LIMIT 10;
COMMIT;
" < /dev/null

echo "=== 3. M15 LIVE_ALIGNED 모의투자 세션 현황 (기존 H1 66세션 제외, READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader <<'SQL'
BEGIN TRANSACTION READ ONLY;
SELECT vb.id,
       vb.coin_pair,
       vb.strategy_name,
       ROUND(EXTRACT(EPOCH FROM (NOW() - vb.started_at)) / 3600.0, 1) AS hours,
       COALESCE(o.order_cnt, 0) AS orders,
       COALESCE(p.open_pos, 0) AS open_pos,
       ROUND(((vb.total_krw - vb.initial_capital) / NULLIF(vb.initial_capital, 0)) * 100.0, 2) AS ret_pct,
       ROUND(vb.realized_pnl, 0) AS realized_krw
FROM paper_trading.virtual_balance vb
LEFT JOIN (
    SELECT session_id, count(*) AS order_cnt
    FROM paper_trading."order"
    GROUP BY session_id
) o ON o.session_id = vb.id
LEFT JOIN (
    SELECT session_id, count(*) AS open_pos
    FROM paper_trading.position
    WHERE status = 'OPEN'
    GROUP BY session_id
) p ON p.session_id = vb.id
WHERE vb.status = 'RUNNING'
  AND vb.timeframe = 'M15'
  AND vb.strategy_params->>'paperExecutionMode' = 'LIVE_ALIGNED'
  AND vb.id NOT BETWEEN 522 AND 587
ORDER BY ret_pct DESC NULLS LAST, vb.coin_pair, vb.strategy_name;
COMMIT;
SQL

echo "=== 4. 실자금 RUNNING 세션 안전 확인 (READ ONLY) ==="
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -c "
BEGIN TRANSACTION READ ONLY;
SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, '-', timeframe
FROM dynamic_session WHERE status = 'RUNNING' AND trading_mode = 'REAL';
COMMIT;
" < /dev/null
'@

Write-Host "운영 서버 M15 검증 현황을 읽기 전용으로 조회합니다..." -ForegroundColor Cyan
$rc = Invoke-RemoteBash -ScriptText $remoteScript -RemoteTempPath "/tmp/check_m15_val.sh"
if ($rc -ne 0) {
    throw "M15 검증 현황 조회 실패 (exit=$rc)"
}
