<#
.SYNOPSIS
    H1 F1+F2(3.0%) Arm B(#607..615) vs F1+F2+VT(2.5%) Arm C 9쌍 비교 리포트 (100% READ ONLY)

.DESCRIPTION
    사전 등록 부속서(docs/F1F2_VT_FORWARD_ARM_C_PREREG_20261215.md)의 가드 G2·G3·G5·G6·G8에 따라
    공통 기준 시각 T0_VT 이후 신규 진입한 거래만 집계해 Arm B vs Arm C를 정량 비교한다.
      - G2: 기존 A/B 리포트(report_h1_f1f2_ab_prod.ps1, T0=08:29)와 완전 분리
      - G3: 명시적 Arm C ID 목록(-ArmCIds 지정 시) + strategy_params ? 'volTarget.targetDailyVolPct' 이중 검증
      - G5: Arm B·Arm C 공통 T0_VT 이후 opened_at 슬라이싱
      - G6: KRW 가중 합산 순 PF, 합산 실현손익, 진입 정합성 및 VT 실제 비중 축소(invested_krw < initial*0.8) 확인
      - G8: strategy_log 기준 회차 마감 뒤 도착 / 승인 실행 만료 건수 비교
      - 기존 66세션(#522..587) 중간 성과 비열람 준수
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$T0VtKst = "2026-12-15 12:58:00",
    [string]$ArmCIds = "625,626,627,628,629,630,631,632,633",
    [string]$SavePath = ""
)

$ErrorActionPreference = "Stop"

if ($ArmCIds -and ($ArmCIds -notmatch '^[0-9]+(,[0-9]+)*$')) {
    throw "ArmCIds는 쉼표로 구분된 양의 정수 목록이어야 합니다 (예: 625,626,627)."
}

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
T0_VT_KST="$T0VtKst"
ARMC_IDS="$ArmCIds"
"@ + "`n" + @'

if [[ -z "$T0_VT_KST" ]]; then
  T0_VT_KST=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
  BEGIN TRANSACTION READ ONLY;
  SELECT to_char(MAX(started_at) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI:SS')
  FROM paper_trading.virtual_balance
  WHERE timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct');
  COMMIT;
  " | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}' | head -n 1 || true)
fi

if [[ -z "$ARMC_IDS" ]]; then
  ARMC_IDS=$(docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -c "
  BEGIN TRANSACTION READ ONLY;
  SELECT string_agg(id::text, ',' ORDER BY id)
  FROM paper_trading.virtual_balance
  WHERE timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct');
  COMMIT;
  " | grep -E '^[0-9]+(,[0-9]+)*$' | head -n 1 || true)
fi

if [[ -z "$T0_VT_KST" ]]; then
  echo "ABORT: Arm C(F1+F2+VT) 세션을 찾을 수 없으며 T0VtKst도 지정되지 않았습니다." >&2
  exit 11
fi

echo "========================================================================"
echo "  H1 F1+F2(3.0%) Arm B(#607..615) vs Arm C(VT 2.5%) 9쌍 비교 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  공통 기준 시각 T0_VT (KST): ${T0_VT_KST} 이후 신규 진입 거래만 집계"
echo "  Arm C ID 필터(G3): ${ARMC_IDS:-AUTO(volTarget.targetDailyVolPct 보유 H1 F1+F2)}"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v t0_kst="$T0_VT_KST" \
  -v armc_ids="$ARMC_IDS" <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/4] 군별 합산 요약 (Arm B #607..615 vs Arm C VT 2.5%, T0_VT 이후 진입 청산 기준, G5/G6) ==='
WITH arm_sessions AS (
  SELECT id, '1_ARM_B_F1F2' AS arm, strategy_name, coin_pair, status, initial_capital, total_krw
  FROM paper_trading.virtual_balance
  WHERE id BETWEEN 607 AND 615
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
  UNION ALL
  SELECT id, '2_ARM_C_F1F2_VT' AS arm, strategy_name, coin_pair, status, initial_capital, total_krw
  FROM paper_trading.virtual_balance
  WHERE timeframe = 'H1'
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
    AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
),
open_or_closed_vt AS (
  SELECT s.arm,
    count(*) AS total_entries,
    count(*) FILTER (WHERE COALESCE(p.invested_krw, 0) > 0 AND p.invested_krw < s.initial_capital * 0.79) AS scaled_down_cnt,
    round(AVG(p.invested_krw)::numeric, 0) AS avg_invested_krw
  FROM paper_trading.position p
  JOIN arm_sessions s ON s.id = p.session_id
  WHERE p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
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
  WHERE id BETWEEN 607 AND 615
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
  UNION ALL
  SELECT id, 'C_VT25' AS arm, strategy_name, coin_pair, status
  FROM paper_trading.virtual_balance
  WHERE timeframe = 'H1'
    AND strategy_params->>'entryFilter.blockBtcBearMacro' = 'true'
    AND (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
    AND (:'armc_ids' = '' OR id = ANY(string_to_array(:'armc_ids', ',')::bigint[]))
)
SELECT s.coin_pair, s.strategy_name, s.arm, s.id, s.status,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id = s.id AND p.status = 'OPEN'
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS open_cnt,
  (SELECT count(*) FROM paper_trading.position p
    WHERE p.session_id = s.id AND p.status = 'CLOSED'
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS closed_cnt,
  (SELECT round(COALESCE(SUM(p.realized_pnl), 0)::numeric, 0) FROM paper_trading.position p
    WHERE p.session_id = s.id AND p.status = 'CLOSED'
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS t0_closed_pnl_krw,
  (SELECT round(AVG(p.invested_krw)::numeric, 0) FROM paper_trading.position p
    WHERE p.session_id = s.id
      AND p.opened_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')) AS avg_inv_krw,
  (SELECT count(*) FROM strategy_log l
    WHERE l.session_type = 'PAPER' AND l.session_id = s.id
      AND l.created_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
      AND l.reason LIKE 'ENTRY_FILTER_%') AS ef_blocks
FROM arm_sessions s
ORDER BY s.coin_pair, s.strategy_name, s.arm;

\echo ''
\echo '=== [3/4] 가드 G8 — strategy_log 지연/만료 점검 (T0_VT 이후 Arm B vs Arm C) ==='
WITH arm_sessions AS (
  SELECT id, '1_ARM_B_F1F2' AS arm
  FROM paper_trading.virtual_balance
  WHERE id BETWEEN 607 AND 615
    AND NOT (COALESCE(strategy_params, '{}'::jsonb) ? 'volTarget.targetDailyVolPct')
  UNION ALL
  SELECT id, '2_ARM_C_F1F2_VT' AS arm
  FROM paper_trading.virtual_balance
  WHERE timeframe = 'H1'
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
  ON l.session_type = 'PAPER' AND l.session_id = s.id
 AND l.created_at >= (:'t0_kst'::timestamp AT TIME ZONE 'Asia/Seoul')
GROUP BY s.arm
ORDER BY s.arm;

\echo ''
\echo '=== [4/4] 운영 헬스 요약 (전체 모의 슬롯 / 실거래 #216·#95 상태) ==='
SELECT count(*) FILTER (WHERE status = 'RUNNING') AS total_paper_running,
       count(*) FILTER (WHERE status = 'RUNNING' AND id BETWEEN 522 AND 587) AS legacy66_running
FROM paper_trading.virtual_balance;

SELECT 'LIVE' AS kind, id, status, strategy_type, coin_pair, timeframe
  FROM live_trading_session WHERE status = 'RUNNING'
UNION ALL
SELECT 'DYNAMIC', id, status, strategy_type, COALESCE(current_coin_pair, '-'), timeframe
  FROM dynamic_session WHERE status = 'RUNNING'
ORDER BY 1, 2;

COMMIT;
SQL

echo ""
echo "=== Arm B vs Arm C (VT 2.5%) 비교 리포트 출력 완료 ==="
'@

$tmpRemote = "/tmp/report_h1_f1f2_vt_armc_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "Arm B vs Arm C 리포트 조회 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText((Join-Path (Get-Location) $SavePath), $res.Output, $utf8NoBom)
    Write-Host "리포트 저장 완료: $SavePath" -ForegroundColor Green
}
