<#
.SYNOPSIS
    FD17 — 운영 DB 전략 키 사용 현황 최소 식별 집계 (1회 SSH, 100% READ ONLY)

.DESCRIPTION
    STRATEGY_REVIEW_PLAN.md §3(코드 삭제 완료 조건)의 "운영 DB 사용 여부 확인"을 위한 최소 식별 조회.
    금액·잔고·수익률·손익 컬럼과 보호 세션(#522..587) 성과는 조회하지 않는다. 건수·상태·최근 시각만 집계한다.
      [1] live_trading_session  전략별·상태별 세션 수 + 열린/청산중(OPEN/CLOSING) 포지션 수 (session_kind='LIVE')
      [2] dynamic_session       전략별·상태별 세션 수 + 열린/청산중 포지션 수 (session_kind='DYNAMIC')
      [3] paper_trading.virtual_balance 전략별·상태별 세션 수 (보호 #522..587 여부는 is_protected_66 건수로만 분리)
      [4] public.strategy_log   전략별 로그 건수·최근 시각 (LEGACY_HIDDEN 6종 + 전체 분포)
      [5] backtest_run          전략별 백테스트 이력 건수·최근 시각

    단일 트랜잭션 BEGIN TRANSACTION READ ONLY; ... ROLLBACK; 과 psql -v ON_ERROR_STOP=1 로 실행한다.
    SSH 접속은 원격 임시 스크립트 1회 실행(Invoke-RemoteBashCapture)으로 끝난다.

.EXAMPLE
    .\scripts\ops\check_strategy_usage_readonly.ps1 -SavePath docs\evidence\fd17-strategy-review-20261221\usage-readonly.txt
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$SavePath = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)

function Invoke-RemoteBashCapture {
    param(
        [Parameter(Mandatory = $true)][string]$ScriptText,
        [Parameter(Mandatory = $true)][string]$RemoteTempPath
    )
    $lf = $ScriptText -replace "`r`n", "`n"
    if (-not $lf.EndsWith("`n")) { $lf += "`n" }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $b64 = [Convert]::ToBase64String($utf8NoBom.GetBytes($lf))
    $remoteCmd = "tr -d '\r\n' | base64 -d > $RemoteTempPath && bash $RemoteTempPath; rc=`$?; rm -f $RemoteTempPath; exit `$rc"
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = $b64 | & ssh -p $SshPort "${SshUser}@${SshHost}" $remoteCmd 2>&1
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
    }
    $textLines = $output | ForEach-Object { $_.ToString() }
    return @{ ExitCode = $exitCode; Output = ($textLines -join "`n") }
}

# 저장 경로는 SSH 전에 해석한다(상대경로는 현재 PowerShell 위치 기준).
$resolvedSavePath = ""
if ($SavePath) {
    $resolvedSavePath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($SavePath)
}

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"

echo "========================================================================"
echo "  FD17 전략 키 사용 현황 최소 식별 집계 (READ ONLY, 금액·손익 미조회)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v ON_ERROR_STOP=1 -P pager=off <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1] live_trading_session 전략별·상태별 세션 수 / 열린·청산중 포지션 수 ==='
SELECT s.strategy_type, s.status, count(*) AS sessions,
  COALESCE(SUM(p.open_positions), 0) AS open_or_closing_positions
FROM live_trading_session s
LEFT JOIN (
  SELECT session_id, count(*) AS open_positions
  FROM position
  WHERE session_kind = 'LIVE' AND status IN ('OPEN', 'CLOSING')
  GROUP BY session_id
) p ON p.session_id = s.id
GROUP BY s.strategy_type, s.status
ORDER BY s.strategy_type, s.status;

\echo ''
\echo '=== [2] dynamic_session 전략별·상태별 세션 수 / 열린·청산중 포지션 수 ==='
SELECT s.strategy_type, s.status, count(*) AS sessions,
  COALESCE(SUM(p.open_positions), 0) AS open_or_closing_positions
FROM dynamic_session s
LEFT JOIN (
  SELECT session_id, count(*) AS open_positions
  FROM position
  WHERE session_kind = 'DYNAMIC' AND status IN ('OPEN', 'CLOSING')
  GROUP BY session_id
) p ON p.session_id = s.id
GROUP BY s.strategy_type, s.status
ORDER BY s.strategy_type, s.status;

\echo ''
\echo '=== [3] paper_trading.virtual_balance 전략별·상태별 세션 수 (보호 #522..587 은 건수만) ==='
SELECT v.strategy_name, v.status,
  (v.id BETWEEN 522 AND 587) AS is_protected_66,
  count(*) AS sessions
FROM paper_trading.virtual_balance v
GROUP BY v.strategy_name, v.status, (v.id BETWEEN 522 AND 587)
ORDER BY v.strategy_name, v.status, is_protected_66;

\echo ''
\echo '=== [4a] public.strategy_log LEGACY_HIDDEN 6종 로그 건수·최근 시각 (0건 포함) ==='
SELECT k.strategy_name, count(l.strategy_name) AS log_rows,
  to_char(max(l.created_at) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS last_kst
FROM (VALUES ('COMPOSITE_MTF_BTC_STRICT'), ('TEST_TIMED'), ('H4_SQUEEZE_BREAKOUT'),
             ('COMPOSITE_MOMENTUM'), ('COMPOSITE_MOMENTUM_ICHIMOKU'), ('COMPOSITE_MTF_MOMENTUM_CLOSED')) AS k(strategy_name)
LEFT JOIN public.strategy_log l ON l.strategy_name = k.strategy_name
GROUP BY k.strategy_name
ORDER BY k.strategy_name;

\echo ''
\echo '=== [4b] public.strategy_log 전체 전략 분포 ==='
SELECT strategy_name, count(*) AS log_rows,
  to_char(max(created_at) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS last_kst
FROM public.strategy_log
GROUP BY strategy_name
ORDER BY log_rows DESC;

\echo ''
\echo '=== [5] backtest_run 전략별 백테스트 이력 건수·최근 시각 ==='
SELECT strategy_name, count(*) AS runs,
  to_char(max(created_at) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS last_kst
FROM backtest_run
GROUP BY strategy_name
ORDER BY runs DESC;

ROLLBACK;
SQL

echo ""
echo "=== FD17 전략 키 사용 현황 집계 완료 ==="
'@

$tmpRemote = "/tmp/fd17_strategy_usage_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "전략 사용 현황 조회 실패 (exit=$($res.ExitCode))"
}

if ($resolvedSavePath) {
    $parentDir = Split-Path -Parent $resolvedSavePath
    if ($parentDir -and -not (Test-Path -LiteralPath $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($resolvedSavePath, $res.Output, $utf8NoBom)
    Write-Host "집계 결과 저장 완료: $resolvedSavePath" -ForegroundColor Green
}
