<#
.SYNOPSIS
    H1 F1+F2 전향 모의투자 A/B 9쌍(#607..615 ON vs #616..624 OFF) 비교 리포트 (100% READ ONLY)

.DESCRIPTION
    사전 등록서(docs/F1F2_FORWARD_AB_PREREG_20261215.md)에 따라 공통 시작 시각 T0
    (2026-12-15 08:29:00 KST) 이후 신규 진입한 거래만 집계해 ON vs OFF 성과를 비교한다.
    기존 66세션(#522..587) 및 실거래(#216/#95)의 중간 성과는 조회하지 않는다.
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$T0Kst = "2026-12-15 08:29:00",
    [string]$SavePath = ""
)

$ErrorActionPreference = "Stop"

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

$remoteScript = @"
set -euo pipefail
cd "`$HOME/crypto_trader/AutoTrader"
T0_KST="$T0Kst"
"@ + "`n" + @'

echo "========================================================================"
echo "  H1 F1+F2 전향 모의투자 A/B 9쌍 비교 리포트 (100% READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  공통 기준 시각 T0 (KST): ${T0_KST} 이후 신규 진입 거래만 집계"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v t0_kst="$T0_KST" <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/3] 군별 합산 요약 (ON #607..615 vs OFF #616..624, T0 이후 진입 청산 기준) ==='
WITH ab_sessions AS (
  SELECT id,
    CASE WHEN id BETWEEN 607 AND 615 THEN '1_ON_F1F2' ELSE '2_OFF_CTRL' END AS arm,
    strategy_name, coin_pair, status, initial_capital, total_krw, realized_pnl
  FROM paper_trading.virtual_balance
  WHERE id BETWEEN 607 AND 624
),
closed_pos AS (
  SELECT s.arm, p.session_id, s.strategy_name, s.coin_pair,
    COALESCE(p.realized_pnl, 0) AS pnl_krw,
    CASE WHEN COALESCE(p.invested_krw, 0) > 0
         THEN 100.0 * COALESCE(p.realized_pnl, 0) / p.invested_krw
         ELSE NULL END AS pnl_pct
  FROM paper_trading.position p
  JOIN ab_sessions s ON s.id = p.session_id
  WHERE p.status = 'CLOSED'
    AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
arm_pos AS (
  SELECT arm,
    count(*) AS closed_trades,
    count(DISTINCT strategy_name) AS active_strats,
    count(DISTINCT coin_pair) AS active_coins,
    round(100.0 * count(*) FILTER (WHERE pnl_krw > 0) / NULLIF(count(*), 0), 1) AS win_pct,
    round(SUM(CASE WHEN pnl_krw > 0 THEN pnl_krw ELSE 0 END)
          / NULLIF(ABS(SUM(CASE WHEN pnl_krw < 0 THEN pnl_krw ELSE 0 END)), 0), 2) AS net_pf,
    round(AVG(pnl_pct)::numeric, 3) AS exp_pct_per_trade,
    round(SUM(pnl_krw)::numeric, 0) AS sum_closed_pnl_krw
  FROM closed_pos
  GROUP BY arm
),
arm_eq AS (
  SELECT arm,
    count(*) FILTER (WHERE status = 'RUNNING') AS running_cnt,
    round(SUM(total_krw - initial_capital)::numeric, 0) AS net_equity_pnl_krw,
    round(100.0 * SUM(total_krw - initial_capital) / NULLIF(SUM(initial_capital), 0), 2) AS eq_ret_pct
  FROM ab_sessions
  GROUP BY arm
)
SELECT e.arm, e.running_cnt,
  COALESCE(p.closed_trades, 0) AS closed_trades,
  COALESCE(p.active_strats, 0) AS strats,
  COALESCE(p.active_coins, 0) AS coins,
  p.win_pct, p.net_pf, p.exp_pct_per_trade,
  COALESCE(p.sum_closed_pnl_krw, 0) AS closed_pnl_krw,
  e.net_equity_pnl_krw AS total_eq_pnl_krw,
  e.eq_ret_pct
FROM arm_eq e
LEFT JOIN arm_pos p ON p.arm = e.arm
ORDER BY e.arm;

\echo ''
\echo '=== [2/3] 9쌍별 상세 비교 (ON vs OFF, 필터 차단 건수 포함) ==='
WITH ab_sessions AS (
  SELECT id,
    CASE WHEN id BETWEEN 607 AND 615 THEN 'ON' ELSE 'OFF' END AS arm,
    strategy_name, coin_pair, status, total_krw, initial_capital
  FROM paper_trading.virtual_balance
  WHERE id BETWEEN 607 AND 624
)
SELECT s.coin_pair, s.strategy_name, s.arm, s.id, s.status,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id = s.id AND p.status = 'OPEN'
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS open_cnt,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id = s.id AND p.status = 'CLOSED'
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS closed_cnt,
  round((s.total_krw - s.initial_capital)::numeric, 0) AS eq_pnl_krw,
  (SELECT count(*) FROM strategy_log l
    WHERE l.session_type = 'PAPER' AND l.session_id = s.id
      AND l.created_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
      AND l.reason LIKE 'ENTRY_FILTER_%') AS ef_blocks
FROM ab_sessions s
ORDER BY s.coin_pair, s.strategy_name, s.arm DESC;

\echo ''
\echo '=== [3/3] 운영 헬스 요약 (실거래 #216/#95 상태 및 열린 포지션) ==='
SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
  FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, COALESCE(current_coin_pair, '-'), timeframe
  FROM dynamic_session WHERE status = 'RUNNING'
ORDER BY 1, 2;

COMMIT;
SQL

echo ""
echo "=== 전향 A/B 9쌍 비교 리포트 출력 완료 ==="
'@

$tmpRemote = "/tmp/report_h1_f1f2_ab_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "A/B 리포트 조회 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($SavePath, $res.Output, $utf8NoBom)
    Write-Host "리포트 저장 완료: $SavePath" -ForegroundColor Green
}
