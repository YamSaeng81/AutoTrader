<#
.SYNOPSIS
    Next Alpha #6 (H4_TREND_EXPANSION) 전향 모의투자 4종목 주간 점검 리포트 (100% READ ONLY).

.DESCRIPTION
    사전 등록서(docs/ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md) 기준으로
    단일 읽기 전용 SSH 접속을 통해 운영 서버 DB의 H4_TREND_EXPANSION PAPER 세션 상태,
    종료 거래 집계, H4 900봉 동기화 현황, 최근 신호 로그를 조회한다.
    - DB 트랜잭션은 BEGIN TRANSACTION READ ONLY 강제 (쓰기 0건)
    - 보호 66세션(PAPER #522..587)은 이중 필터로 절대 미조회

.EXAMPLE
    .\scripts\ops\report_alpha6_h4_forward_prod.ps1
    .\scripts\ops\report_alpha6_h4_forward_prod.ps1 -SavePath "docs/evidence/alpha6-forward-check.txt"
#>
[CmdletBinding()]
param(
    [string]$SshHost = $(if ($env:PROD_SSH_HOST) { $env:PROD_SSH_HOST } else { "yhpapa.iptime.org" }),
    [int]$SshPort = $(if ($env:PROD_SSH_PORT) { [int]$env:PROD_SSH_PORT } else { 1822 }),
    [string]$SshUser = $(if ($env:PROD_SSH_USER) { $env:PROD_SSH_USER } else { "manicstr" }),
    [string]$SavePath = "",
    [switch]$DryRun,
    [switch]$TestMode
)

$ErrorActionPreference = "Stop"

# FD08 공용 실행 경계: 입력 검증·시험 중 운영 대상 차단은 DryRun 에서도 먼저 수행한다.
. (Join-Path $PSScriptRoot "lib/ops_exec_guard.ps1")
Initialize-OpsUtf8Console
Assert-OpsTargetSafe -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -TestMode:$TestMode

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

echo "========================================================================"
echo "  Next Alpha #6 (H4_TREND_EXPANSION) 전향 모의 점검 (100% READ ONLY)"
echo "  점검 시각(UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '--- [1] H4_TREND_EXPANSION PAPER 세션 현황 (보호 522..587 제외) ---'
SELECT
    id,
    coin_pair,
    timeframe,
    status,
    ROUND(initial_capital::numeric, 0) AS init_krw,
    ROUND(available_krw::numeric, 0)   AS avail_krw,
    ROUND(total_krw::numeric, 0)     AS asset_krw,
    to_char(started_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS started_kst
FROM paper_trading.virtual_balance
WHERE strategy_name = 'H4_TREND_EXPANSION'
  AND id NOT BETWEEN 522 AND 587
ORDER BY id;

\echo ''
\echo '--- [2] 종료 포지션 성과 집계 (H4_TREND_EXPANSION 전용) ---'
SELECT
    vb.coin_pair,
    COUNT(p.id) AS closed_trades,
    COUNT(p.id) FILTER (WHERE p.realized_pnl > 0) AS wins,
    ROUND(COALESCE(SUM(p.realized_pnl), 0)::numeric, 0) AS sum_pnl_krw,
    CASE
        WHEN COALESCE(SUM(ABS(p.realized_pnl)) FILTER (WHERE p.realized_pnl < 0), 0) > 0
        THEN ROUND((COALESCE(SUM(p.realized_pnl) FILTER (WHERE p.realized_pnl > 0), 0)
                    / SUM(ABS(p.realized_pnl)) FILTER (WHERE p.realized_pnl < 0))::numeric, 3)
        ELSE NULL
    END AS net_pf
FROM paper_trading.virtual_balance vb
LEFT JOIN paper_trading.position p
       ON p.session_id = vb.id AND p.status = 'CLOSED'
WHERE vb.strategy_name = 'H4_TREND_EXPANSION'
  AND vb.id NOT BETWEEN 522 AND 587
GROUP BY vb.coin_pair
ORDER BY vb.coin_pair;

\echo ''
\echo '--- [3] 열린 포지션 현황 (stop_loss/take_profit NULL 확인) ---'
SELECT
    p.session_id,
    p.coin_pair,
    p.status,
    ROUND(p.avg_price::numeric, 2) AS entry_price,
    ROUND(p.invested_krw::numeric, 0) AS invested_krw,
    p.stop_loss_price,
    p.take_profit_price,
    to_char(p.opened_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS opened_kst
FROM paper_trading.position p
JOIN paper_trading.virtual_balance vb ON vb.id = p.session_id
WHERE vb.strategy_name = 'H4_TREND_EXPANSION'
  AND vb.id NOT BETWEEN 522 AND 587
  AND p.status = 'OPEN'
ORDER BY p.opened_at DESC;

\echo ''
\echo '--- [4] H4 캔들 동기화 현황 (900봉 워밍업 충족 확인) ---'
SELECT
    coin_pair,
    timeframe,
    COUNT(*) AS bar_count,
    CASE WHEN COUNT(*) >= 900 THEN 'PASS' ELSE 'FAIL' END AS bars_900,
    to_char(MIN(time) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS oldest_kst,
    to_char(MAX(time) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS latest_kst
FROM public.market_data_cache  -- 실시간·모의 세션용 캐시(V13). candle_data는 백테스트용
WHERE timeframe = 'H4'
  AND coin_pair IN ('KRW-BTC', 'KRW-ETH', 'KRW-SOL', 'KRW-XRP')
GROUP BY coin_pair, timeframe
ORDER BY coin_pair;

\echo ''
\echo '--- [5] 최근 H4_TREND_EXPANSION 신호 로그 15건 ---'
SELECT
    to_char(created_at AT TIME ZONE 'Asia/Seoul', 'MM-DD HH24:MI') AS kst,
    session_id,
    coin_pair,
    signal,
    was_executed,
    LEFT(COALESCE(blocked_reason, reason, ''), 70) AS summary
FROM public.strategy_log
WHERE strategy_name = 'H4_TREND_EXPANSION'
  AND session_type = 'PAPER'
  AND session_id NOT BETWEEN 522 AND 587
ORDER BY created_at DESC
LIMIT 15;

ROLLBACK;
SQL
'@

$tmpRemote = "/tmp/report_alpha6_h4_forward_" + [Guid]::NewGuid().ToString("N") + ".sh"
if (-not $DryRun) { Write-Host "※ OpenSSH가 비밀번호를 직접 요청할 수 있습니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow }
$res = Invoke-OpsRemoteBashReadOnly -ScriptText $remoteScript -RemoteTempPath $tmpRemote -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -DryRun:$DryRun -TestMode:$TestMode
$text = if ($DryRun) { $res.ScriptText } else { $res.Output }
if (-not $DryRun) { Write-Host $text }

if (-not [string]::IsNullOrWhiteSpace($SavePath)) {
    $saved = Save-OpsReportUtf8 -Path $SavePath -Text $text
    Write-Host "[INFO] 리포트 저장 완료: $saved" -ForegroundColor Gray
}

if ($DryRun) {
    Write-Host "[PASS] DryRun 완료 (SSH 호출 0회, 원격 본문 $($res.ScriptText.Length)자)" -ForegroundColor Green
    exit 0
}
if ($res.ExitCode -ne 0) {
    Write-Host "[FAIL] Alpha #6 전향 모의 점검 실패 (exit=$($res.ExitCode))" -ForegroundColor Red
    exit $res.ExitCode
}
exit 0
