<#
.SYNOPSIS
    H1 상위 4추세 전략(v6 대조군 24h/SL5% 및 무제한 보유 SL5%/TP8%)의 진입 손절 원인 6축 정밀 진단 (100% READ ONLY)

.DESCRIPTION
    운영 DB의 backtest_run / backtest_trade / market_data_cache를 순수 READ ONLY SELECT(CTE)로 조인해
    63.1% 손절이 어느 조건에서 집중되는지 6개 축으로 분해한다:
      [1/6] 진입 시점 레짐별(entry_regime) 성과·손절률
      [2/6] 분기별(연-분기) 성과 추이 (강세장 vs 약세장 편중 여부)
      [3/6] 진입 시점 BTC 매크로 추세별 (BTC > 20일선(480H) / 7일선(168H)) 성과
      [4/6] 진입 시점 해당 코인 단기 과열도(직전 24h 수익률 구간별 — 추격 매수 여부) 성과
      [5/6] 진입 시점 거래량 급증 배수(직전 20봉 평균 대비) 성과 (CTRL_24H)
      [6/6] 전략별 순수 TP/SL 승률(UNLIM) vs CTRL_24H 성과
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$ControlSinceKst = "2026-12-14 08:20:00",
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
CONTROL_SINCE="$ControlSinceKst"
"@ + @'

echo "========================================================================"
echo "  H1 상위 4추세 전략 진입 손절 원인 6축 정밀 진단 (READ ONLY)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "========================================================================"

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader \
  -v control_since="$CONTROL_SINCE" <<'SQL'
BEGIN TRANSACTION READ ONLY;

\echo ''
\echo '=== [1/6] 진입 레짐별(entry_regime) 성과 및 손절률 ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id, r.strategy_name, r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN 'CTRL_24H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'
           AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN 'UNLIM'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
  SELECT lr.arm, t.side, COALESCE(t.pnl, 0) AS net_pnl, t.signal_reason,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    COALESCE(LAG(t.market_regime) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id), 'UNKNOWN') AS entry_regime
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE lr.arm IN ('CTRL_24H', 'UNLIM')
),
paired AS (
  SELECT arm, entry_regime, net_pnl,
    CASE WHEN signal_reason LIKE '시간 초과 청산%' THEN 'TIME_STOP'
         WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS'
         WHEN signal_reason LIKE '%익절%' THEN 'TAKE_PROFIT'
         ELSE 'OTHER' END AS exit_type
  FROM ordered WHERE side = 'SELL' AND prev_side = 'BUY'
)
SELECT arm, entry_regime, count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(100.0 * count(*) FILTER (WHERE exit_type = 'STOP_LOSS') / NULLIF(count(*), 0), 1) AS sl_pct,
  round(100.0 * count(*) FILTER (WHERE exit_type = 'TAKE_PROFIT') / NULLIF(count(*), 0), 1) AS tp_pct,
  round(SUM(CASE WHEN net_pnl > 0 THEN net_pnl ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN net_pnl < 0 THEN net_pnl ELSE 0 END)), 0), 2) AS net_pf,
  round(SUM(net_pnl)::numeric, 0) AS sum_pnl_krw
FROM paired GROUP BY arm, entry_regime ORDER BY arm, trades DESC;

\echo ''
\echo '=== [2/6] 분기별 성과 추이 (CTRL_24H vs UNLIM) ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN 'CTRL_24H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'
           AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN 'UNLIM'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
  SELECT lr.arm, t.side, COALESCE(t.pnl, 0) AS net_pnl, t.signal_reason,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS entry_at
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE lr.arm IN ('CTRL_24H', 'UNLIM')
),
paired AS (
  SELECT arm, to_char(entry_at AT TIME ZONE 'UTC', 'YYYY-"Q"Q') AS quarter, net_pnl,
    CASE WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS' ELSE 'OTHER' END AS exit_type
  FROM ordered WHERE side = 'SELL' AND prev_side = 'BUY'
)
SELECT arm, quarter, count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(100.0 * count(*) FILTER (WHERE exit_type = 'STOP_LOSS') / NULLIF(count(*), 0), 1) AS sl_pct,
  round(SUM(CASE WHEN net_pnl > 0 THEN net_pnl ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN net_pnl < 0 THEN net_pnl ELSE 0 END)), 0), 2) AS net_pf,
  round(SUM(net_pnl)::numeric, 0) AS sum_pnl_krw
FROM paired GROUP BY arm, quarter ORDER BY arm, quarter;

\echo ''
\echo '=== [3/6] 진입 시점 BTC 매크로 추세별 (BTC > 20일선(480H) / 7일선(168H)) 성과 ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN 'CTRL_24H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'
           AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN 'UNLIM'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
  SELECT lr.arm, t.side, COALESCE(t.pnl, 0) AS net_pnl, t.signal_reason,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    date_trunc('hour', LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id)) AS entry_hour
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE lr.arm IN ('CTRL_24H', 'UNLIM')
),
paired AS (
  SELECT arm, entry_hour, net_pnl,
    CASE WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS'
         WHEN signal_reason LIKE '%익절%' THEN 'TAKE_PROFIT' ELSE 'OTHER' END AS exit_type
  FROM ordered WHERE side = 'SELL' AND prev_side = 'BUY'
),
btc_raw AS (
  SELECT time AS h, close,
    AVG(close) OVER (ORDER BY time ROWS BETWEEN 479 PRECEDING AND CURRENT ROW) AS sma_480h,
    AVG(close) OVER (ORDER BY time ROWS BETWEEN 167 PRECEDING AND CURRENT ROW) AS sma_168h
  FROM candle_data
  WHERE coin_pair = 'KRW-BTC' AND timeframe = 'H1' AND time >= '2024-10-01T00:00:00Z'
),
btc_macro AS (
  SELECT h, (close > sma_480h) AS btc_above_20d, (close > sma_168h) AS btc_above_7d FROM btc_raw
)
SELECT p.arm,
  CASE
    WHEN m.btc_above_20d AND m.btc_above_7d THEN '1_BTC_BULL (20d+ & 7d+)'
    WHEN m.btc_above_20d AND NOT m.btc_above_7d THEN '2_BTC_PULLBACK (20d+ & 7d-)'
    WHEN NOT m.btc_above_20d AND m.btc_above_7d THEN '3_BTC_BOUNCE (20d- & 7d+)'
    WHEN NOT m.btc_above_20d AND NOT m.btc_above_7d THEN '4_BTC_BEAR (20d- & 7d-)'
    ELSE '5_UNKNOWN'
  END AS btc_macro,
  count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE p.net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(100.0 * count(*) FILTER (WHERE p.exit_type = 'STOP_LOSS') / NULLIF(count(*), 0), 1) AS sl_pct,
  round(100.0 * count(*) FILTER (WHERE p.exit_type = 'TAKE_PROFIT') / NULLIF(count(*), 0), 1) AS tp_pct,
  round(SUM(CASE WHEN p.net_pnl > 0 THEN p.net_pnl ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN p.net_pnl < 0 THEN p.net_pnl ELSE 0 END)), 0), 2) AS net_pf,
  round(SUM(p.net_pnl)::numeric, 0) AS sum_pnl_krw
FROM paired p LEFT JOIN btc_macro m ON m.h = p.entry_hour - INTERVAL '1 hour'
GROUP BY p.arm, btc_macro ORDER BY p.arm, btc_macro;

\echo ''
\echo '=== [4/6] 진입 코인 직전 24h 수익률 구간별 (추격 매수 여부) 성과 ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id, r.coin_pair,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN 'CTRL_24H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'
           AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN 'UNLIM'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
  SELECT lr.arm, lr.coin_pair, t.side, COALESCE(t.pnl, 0) AS net_pnl, t.signal_reason,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    date_trunc('hour', LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id)) AS entry_hour
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE lr.arm IN ('CTRL_24H', 'UNLIM')
),
paired AS (
  SELECT arm, coin_pair, entry_hour, net_pnl,
    CASE WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS' ELSE 'OTHER' END AS exit_type
  FROM ordered WHERE side = 'SELL' AND prev_side = 'BUY'
),
coin_raw AS (
  SELECT coin_pair, time AS h, close,
    LAG(close, 24) OVER (PARTITION BY coin_pair ORDER BY time) AS close_24h_ago
  FROM candle_data
  WHERE timeframe = 'H1'
    AND coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND time >= '2024-11-01T00:00:00Z'
),
coin_ctx AS (
  SELECT coin_pair, h, CASE WHEN close_24h_ago > 0 THEN 100.0 * (close - close_24h_ago) / close_24h_ago END AS coin_ret_24h FROM coin_raw
)
SELECT p.arm,
  CASE
    WHEN c.coin_ret_24h < -2 THEN '1_DROP (< -2%)'
    WHEN c.coin_ret_24h < 0  THEN '2_MILD_NEG (-2~0%)'
    WHEN c.coin_ret_24h < 3  THEN '3_EARLY_UP (0~+3%)'
    WHEN c.coin_ret_24h < 6  THEN '4_MID_UP (+3~+6%)'
    WHEN c.coin_ret_24h >= 6 THEN '5_EXTENDED (>= +6%)'
    ELSE '6_UNKNOWN'
  END AS ret24_bucket,
  count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE p.net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(100.0 * count(*) FILTER (WHERE p.exit_type = 'STOP_LOSS') / NULLIF(count(*), 0), 1) AS sl_pct,
  round(SUM(CASE WHEN p.net_pnl > 0 THEN p.net_pnl ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN p.net_pnl < 0 THEN p.net_pnl ELSE 0 END)), 0), 2) AS net_pf,
  round(SUM(p.net_pnl)::numeric, 0) AS sum_pnl_krw
FROM paired p LEFT JOIN coin_ctx c ON c.coin_pair = p.coin_pair AND c.h = p.entry_hour - INTERVAL '1 hour'
GROUP BY p.arm, ret24_bucket ORDER BY p.arm, ret24_bucket;

\echo ''
\echo '=== [5/6] 진입 시점 거래량 배수(20봉 평균 대비, CTRL_24H) ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (r.strategy_name, r.coin_pair)
    r.id AS run_id, r.coin_pair
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.config_json->'_exitOverrides' IS NULL
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
  SELECT lr.coin_pair, t.side, COALESCE(t.pnl, 0) AS net_pnl, t.signal_reason,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side,
    date_trunc('hour', LAG(t.executed_at) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id)) AS entry_hour
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
),
paired AS (
  SELECT coin_pair, entry_hour, net_pnl,
    CASE WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS' ELSE 'OTHER' END AS exit_type
  FROM ordered WHERE side = 'SELL' AND prev_side = 'BUY'
),
vol_raw AS (
  SELECT coin_pair, time AS h, volume,
    AVG(volume) OVER (PARTITION BY coin_pair ORDER BY time ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) AS avg_vol_20
  FROM candle_data
  WHERE timeframe = 'H1'
    AND coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND time >= '2024-11-01T00:00:00Z'
),
vol_ctx AS (
  SELECT coin_pair, h, CASE WHEN avg_vol_20 > 0 THEN volume / avg_vol_20 END AS vol_ratio_20 FROM vol_raw
)
SELECT
  CASE
    WHEN c.vol_ratio_20 < 0.8 THEN '1_LOW_VOL (<0.8x)'
    WHEN c.vol_ratio_20 < 1.5 THEN '2_NORM_VOL (0.8~1.5x)'
    WHEN c.vol_ratio_20 < 3.0 THEN '3_HIGH_VOL (1.5~3.0x)'
    WHEN c.vol_ratio_20 >= 3.0 THEN '4_CLIMAX (>=3.0x)'
    ELSE '5_UNKNOWN'
  END AS vol_bucket,
  count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE p.net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(100.0 * count(*) FILTER (WHERE p.exit_type = 'STOP_LOSS') / NULLIF(count(*), 0), 1) AS sl_pct,
  round(SUM(CASE WHEN p.net_pnl > 0 THEN p.net_pnl ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN p.net_pnl < 0 THEN p.net_pnl ELSE 0 END)), 0), 2) AS net_pf,
  round(SUM(p.net_pnl)::numeric, 0) AS sum_pnl_krw
FROM paired p LEFT JOIN vol_ctx c ON c.coin_pair = p.coin_pair AND c.h = p.entry_hour - INTERVAL '1 hour'
GROUP BY vol_bucket ORDER BY vol_bucket;

\echo ''
\echo '=== [6/6] 전략별 순수 TP/SL 승률(UNLIM) vs CTRL_24H 성과 ==='
WITH latest_runs AS (
  SELECT DISTINCT ON (arm, r.strategy_name, r.coin_pair)
    r.id AS run_id, r.strategy_name,
    CASE
      WHEN r.config_json->'_exitOverrides' IS NULL THEN 'CTRL_24H'
      WHEN (r.config_json->'_exitOverrides'->>'maxHoldHours') = '0'
           AND (r.config_json->'_exitOverrides'->'profitTrailing') IS NULL THEN 'UNLIM'
      ELSE 'OTHER'
    END AS arm
  FROM backtest_run r
  WHERE r.is_walk_forward = false AND r.timeframe = 'H1' AND r.exit_rules_version = 6
    AND r.strategy_name IN ('COMPOSITE_MTF_BTC','COMPOSITE_BREAKOUT','COMPOSITE_MTF_MOMENTUM','COMPOSITE_MOMENTUM_ICHIMOKU_V2')
    AND r.created_at >= (:'control_since'::timestamp AT TIME ZONE 'Asia/Seoul')
  ORDER BY arm, r.strategy_name, r.coin_pair, r.id DESC
),
ordered AS (
  SELECT lr.arm, lr.strategy_name, t.side, COALESCE(t.pnl, 0) AS net_pnl, t.signal_reason,
    LAG(t.side) OVER (PARTITION BY t.backtest_run_id ORDER BY t.id) AS prev_side
  FROM backtest_trade t JOIN latest_runs lr ON lr.run_id = t.backtest_run_id
  WHERE lr.arm IN ('CTRL_24H', 'UNLIM')
),
paired AS (
  SELECT arm, strategy_name, net_pnl,
    CASE WHEN signal_reason LIKE '%손절%' THEN 'STOP_LOSS'
         WHEN signal_reason LIKE '%익절%' THEN 'TAKE_PROFIT' ELSE 'OTHER' END AS exit_type
  FROM ordered WHERE side = 'SELL' AND prev_side = 'BUY'
)
SELECT arm, strategy_name, count(*) AS trades,
  round(100.0 * count(*) FILTER (WHERE net_pnl > 0) / NULLIF(count(*), 0), 1) AS win_pct,
  round(100.0 * count(*) FILTER (WHERE exit_type = 'TAKE_PROFIT') / NULLIF(count(*), 0), 1) AS tp_pct,
  round(100.0 * count(*) FILTER (WHERE exit_type = 'STOP_LOSS') / NULLIF(count(*), 0), 1) AS sl_pct,
  round(SUM(CASE WHEN net_pnl > 0 THEN net_pnl ELSE 0 END) / NULLIF(ABS(SUM(CASE WHEN net_pnl < 0 THEN net_pnl ELSE 0 END)), 0), 2) AS net_pf,
  round(SUM(net_pnl)::numeric, 0) AS sum_pnl_krw
FROM paired GROUP BY arm, strategy_name ORDER BY arm, net_pf DESC NULLS LAST;

COMMIT;
SQL

echo ""
echo "=== H1 진입 손절 원인 6축 정밀 진단 완료 ==="
'@

$tmpRemote = "/tmp/diagnose_h1_entry_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "진단 조회 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($SavePath, $res.Output, $utf8NoBom)
    Write-Host "진단 리포트 저장 완료: $SavePath" -ForegroundColor Green
}
