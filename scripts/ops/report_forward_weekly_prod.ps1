# Fixed preregistered report; one SSH and read-only transaction.
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$SavePath = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
if ($SshHost -notmatch '^[a-zA-Z0-9._-]+$' -or $SshUser -notmatch '^[a-zA-Z0-9._-]+$' -or $SshPort -lt 1 -or $SshPort -gt 65535) { throw "Invalid SSH target" }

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

$remoteScript = @'
set -euo pipefail
cd "$HOME/crypto_trader/AutoTrader"
echo "========================================================================"
echo "  전향 모의 통합 주간 리포트 (1-SSH, 100% READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -v ON_ERROR_STOP=1 -v t0_kst='2026-12-15 08:29:00' -v vt_kst='2026-12-15 12:58:00' -v armc_ids='625,626,627,628,629,630,631,632,633' <<'SQL'
BEGIN TRANSACTION READ ONLY;
\echo [A]


\echo ''
\echo '=== [1/3] 군별 합산 요약 (ON #607..615 vs OFF #616..624, T0 이후 진입 청산 기준) ==='
WITH ab_sessions AS (
  SELECT id,
    CASE WHEN id BETWEEN 607 AND 615 THEN '1_ON_F1F2' ELSE '2_OFF_CTRL' END AS arm,
    strategy_name, coin_pair, status, initial_capital, total_krw, realized_pnl
  FROM paper_trading.virtual_balance
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 607 AND 624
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
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 607 AND 624
)
SELECT s.coin_pair, s.strategy_name, s.arm, s.id, s.status,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = s.id AND p.status = 'OPEN'
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS open_cnt,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = s.id AND p.status = 'CLOSED'
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS closed_cnt,
  round((s.total_krw - s.initial_capital)::numeric, 0) AS eq_pnl_krw,
  (SELECT count(*) FROM strategy_log l
    WHERE l.session_type = 'PAPER' AND l.session_id NOT BETWEEN 522 AND 587 AND l.session_id = s.id
      AND l.created_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
      AND l.reason LIKE 'ENTRY_FILTER_%') AS ef_blocks
FROM ab_sessions s
ORDER BY s.coin_pair, s.strategy_name, s.arm DESC;


\echo [B]


\echo ''
\echo '=== [1/4] 군별 합산 요약 (Arm B #607..615 vs Arm C VT 2.5%, T0_VT 이후 진입 청산 기준, G5/G6) ==='
WITH arm_sessions AS (
  SELECT id, '1_ARM_B_F1F2' AS arm, strategy_name, coin_pair, status, initial_capital, total_krw
  FROM paper_trading.virtual_balance
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 607 AND 615
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
  UNION ALL
  SELECT id, '2_ARM_C_F1F2_VT' AS arm, strategy_name, coin_pair, status, initial_capital, total_krw
  FROM paper_trading.virtual_balance
  WHERE id BETWEEN 625 AND 633 AND id NOT BETWEEN 522 AND 587 AND timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
    AND (:'armc_ids' = '' OR id = ANY(string_to_array(:'armc_ids', ',')::bigint[]))
),
closed_pos AS (
  SELECT s.arm, p.session_id, s.strategy_name, s.coin_pair,
    COALESCE(p.invested_krw, 0) AS invested_krw,
    COALESCE(p.realized_pnl, 0) AS pnl_krw,
    CASE WHEN COALESCE(p.invested_krw, 0) > 0
         THEN 100.0 * COALESCE(p.realized_pnl, 0) / p.invested_krw
         ELSE NULL END AS pnl_pct
  FROM paper_trading.position p
  JOIN arm_sessions s ON s.id = p.session_id
  WHERE p.status = 'CLOSED'
    AND p.opened_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
open_or_closed_vt AS (
  SELECT s.arm,
    count(*) AS total_entries,
    count(*) FILTER (WHERE COALESCE(p.invested_krw, 0) > 0 AND p.invested_krw < s.initial_capital * 0.79) AS scaled_down_cnt,
    round(AVG(p.invested_krw)::numeric, 0) AS avg_invested_krw
  FROM paper_trading.position p
  JOIN arm_sessions s ON s.id = p.session_id
  WHERE p.opened_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
  GROUP BY s.arm
),
arm_pos AS (
  SELECT arm,
    count(*) AS closed_trades,
    count(DISTINCT strategy_name) AS strats,
    count(DISTINCT coin_pair) AS coins,
    round(100.0 * count(*) FILTER (WHERE pnl_krw > 0) / NULLIF(count(*), 0), 1) AS win_pct,
    round(SUM(CASE WHEN pnl_krw > 0 THEN pnl_krw ELSE 0 END)
          / NULLIF(ABS(SUM(CASE WHEN pnl_krw < 0 THEN pnl_krw ELSE 0 END)), 0), 2) AS krw_net_pf,
    round(AVG(pnl_pct)::numeric, 3) AS avg_ret_pct,
    round(SUM(pnl_krw)::numeric, 0) AS closed_pnl_krw
  FROM closed_pos
  GROUP BY arm
),
arm_meta AS (
  SELECT arm,
    count(*) AS total_cnt,
    count(*) FILTER (WHERE status = 'RUNNING') AS running_cnt
  FROM arm_sessions
  GROUP BY arm
)
SELECT m.arm, m.running_cnt || '/' || m.total_cnt AS running,
  COALESCE(p.closed_trades, 0) AS closed_trades,
  COALESCE(p.strats, 0) AS strats,
  COALESCE(p.coins, 0) AS coins,
  p.win_pct, p.krw_net_pf, p.avg_ret_pct,
  COALESCE(p.closed_pnl_krw, 0) AS closed_pnl_krw,
  COALESCE(v.total_entries, 0) AS entries_t0,
  COALESCE(v.scaled_down_cnt, 0) AS scaled_down_entries,
  v.avg_invested_krw
FROM arm_meta m
LEFT JOIN arm_pos p ON p.arm = m.arm
LEFT JOIN open_or_closed_vt v ON v.arm = m.arm
ORDER BY m.arm;

\echo ''
\echo '=== [2/4] 9쌍별 상세 비교 (Arm B vs Arm C, T0_VT 이후 진입/청산·평균 투자금·필터 차단) ==='
WITH arm_sessions AS (
  SELECT id, 'B_F1F2' AS arm, strategy_name, coin_pair, status
  FROM paper_trading.virtual_balance
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 607 AND 615
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
  UNION ALL
  SELECT id, 'C_VT25' AS arm, strategy_name, coin_pair, status
  FROM paper_trading.virtual_balance
  WHERE id BETWEEN 625 AND 633 AND id NOT BETWEEN 522 AND 587 AND timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
    AND (:'armc_ids' = '' OR id = ANY(string_to_array(:'armc_ids', ',')::bigint[]))
)
SELECT s.coin_pair, s.strategy_name, s.arm, s.id, s.status,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = s.id AND p.status = 'OPEN'
      AND p.opened_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS open_cnt,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = s.id AND p.status = 'CLOSED'
      AND p.opened_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS closed_cnt,
  (SELECT round(COALESCE(SUM(p.realized_pnl), 0)::numeric, 0) FROM paper_trading.position p
    WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = s.id AND p.status = 'CLOSED'
      AND p.opened_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS t0_closed_pnl_krw,
  (SELECT round(AVG(p.invested_krw)::numeric, 0) FROM paper_trading.position p
    WHERE p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = s.id
      AND p.opened_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS avg_inv_krw,
  (SELECT count(*) FROM strategy_log l
    WHERE l.session_type = 'PAPER' AND l.session_id NOT BETWEEN 522 AND 587 AND l.session_id = s.id
      AND l.created_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
      AND l.reason LIKE 'ENTRY_FILTER_%') AS ef_blocks
FROM arm_sessions s
ORDER BY s.coin_pair, s.strategy_name, s.arm;

\echo ''
\echo '=== [3/4] 가드 G8 — strategy_log 지연/만료 점검 (T0_VT 이후 Arm B vs Arm C) ==='
WITH arm_sessions AS (
  SELECT id, '1_ARM_B_F1F2' AS arm
  FROM paper_trading.virtual_balance
  WHERE id NOT BETWEEN 522 AND 587 AND id BETWEEN 607 AND 615
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
  UNION ALL
  SELECT id, '2_ARM_C_F1F2_VT' AS arm
  FROM paper_trading.virtual_balance
  WHERE id BETWEEN 625 AND 633 AND id NOT BETWEEN 522 AND 587 AND timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
    AND (:'armc_ids' = '' OR id = ANY(string_to_array(:'armc_ids', ',')::bigint[]))
)
SELECT s.arm,
  count(l.id) AS total_logs,
  count(l.id) FILTER (WHERE (COALESCE(l.blocked_reason,'') || ' ' || COALESCE(l.reason,'')) LIKE '%마감%') AS deadline_late_cnt,
  count(l.id) FILTER (WHERE (COALESCE(l.blocked_reason,'') || ' ' || COALESCE(l.reason,'')) LIKE '%만료%') AS expired_cnt,
  count(l.id) FILTER (WHERE l.was_executed = true) AS executed_cnt
FROM arm_sessions s
LEFT JOIN strategy_log l
  ON l.session_type = 'PAPER' AND l.session_id NOT BETWEEN 522 AND 587 AND l.session_id = s.id
 AND l.created_at >= (:'vt_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY s.arm
ORDER BY s.arm;


\echo [C]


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
WHERE id BETWEEN 634 AND 637 AND strategy_name = 'H4_TREND_EXPANSION'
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
       ON p.session_id NOT BETWEEN 522 AND 587 AND p.session_id = vb.id AND p.status = 'CLOSED'
WHERE vb.id BETWEEN 634 AND 637 AND vb.strategy_name = 'H4_TREND_EXPANSION'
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
WHERE vb.id BETWEEN 634 AND 637 AND vb.strategy_name = 'H4_TREND_EXPANSION'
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
WHERE session_id BETWEEN 634 AND 637 AND strategy_name = 'H4_TREND_EXPANSION'
  AND session_type = 'PAPER'
  AND session_id NOT BETWEEN 522 AND 587
ORDER BY created_at DESC
LIMIT 15;


\echo [D]
SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
  FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, COALESCE(current_coin_pair, '-'), timeframe
  FROM dynamic_session WHERE status = 'RUNNING'
ORDER BY 1, 2;


ROLLBACK;
SQL
'@
$tmpRemote = "/tmp/report_forward_weekly_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "전향 모의 통합 리포트 조회 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $resolvedSavePath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($SavePath)
    $parentDir = Split-Path -Parent $resolvedSavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($resolvedSavePath, $res.Output, $utf8NoBom)
    Write-Host "리포트 저장 완료: $resolvedSavePath" -ForegroundColor Green
}
