<#
.SYNOPSIS
    Codex 연구 1순위: D1 크로스섹셔널 모멘텀(8코인, 20일 수익률, 주 1회 리밸런싱, 양수 1위 보유/없으면 현금)
    운영 DB candle_data 기반 10초 READ ONLY 사전 실증 스크립트

.DESCRIPTION
    코드 수정·배포 없이 운영 DB의 H1 candle_data를 UTC 일봉으로 집계해
    2024-12-01 ~ 2026-12-09 (기존 H1 v6 벤치마크와 완전 동일 기간·8코인·편도 0.15% 비용)에서
    Look-ahead Zero(d일 마감 판정 -> d+1일 시가 체결)로 아래를 한 번에 비교한다:
      - Bench 1: KRW-BTC Buy & Hold
      - Bench 2: 8코인 동일가중 Buy & Hold
      - Strat A: Codex 기본 (주 1회, 20일 수익률 > 0 인 1위 1종목, 없으면 현금)
      - Strat B: 7개 리밸런싱 요일(월~일) 전체 민감도 검증 (요일 우연 배제)
      - Strat C: Top-2 분산 (양수 상위 2종목 50:50, 1개만 양수면 50% 현금)
      - Strat D: Strat A + BTC > 20일선 매크로 필터
#>
[CmdletBinding()]
param(
    [string]$SshHost = "yhpapa.iptime.org",
    [int]$SshPort = 1822,
    [string]$SshUser = "manicstr",
    [string]$StartDate = "2024-12-01",
    [string]$EndDate = "2026-12-09",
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
START_DATE="$StartDate"
END_DATE="$EndDate"
"@ + "`n" + @'

echo "========================================================================"
echo "  D1 크로스섹셔널 모멘텀 사전 실증 리포트 (100% READ ONLY, Look-ahead Zero)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  평가 기간 (UTC): ${START_DATE} ~ ${END_DATE} | 편도 비용 0.15% (수수료 0.05% + 슬리피지 0.10%)"
echo "========================================================================"

TMP_CSV="/tmp/d1_csm_candles_$$.csv"
trap 'rm -f "$TMP_CSV"' EXIT

# H1 candle_data에서 8코인 UTC 일봉(open=첫 H1 open, close=마지막 H1 close) 추출 (앞 35일 워밍업 포함)
docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F',' \
  -v start_date="$START_DATE" -v end_date="$END_DATE" <<'SQL' > "$TMP_CSV"
BEGIN TRANSACTION READ ONLY;
WITH base AS (
  SELECT
    coin_pair,
    (time AT TIME ZONE 'UTC')::date AS dt,
    time,
    open,
    close,
    ROW_NUMBER() OVER (PARTITION BY coin_pair, (time AT TIME ZONE 'UTC')::date ORDER BY time ASC) AS rn_first,
    ROW_NUMBER() OVER (PARTITION BY coin_pair, (time AT TIME ZONE 'UTC')::date ORDER BY time DESC) AS rn_last
  FROM candle_data
  WHERE timeframe = 'H1'
    AND coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
    AND time >= ((:'start_date'::date - INTERVAL '35 days')::timestamp AT TIME ZONE 'UTC')
    AND time < ((:'end_date'::date + INTERVAL '2 days')::timestamp AT TIME ZONE 'UTC')
)
SELECT
  coin_pair,
  to_char(dt, 'YYYY-MM-DD'),
  MAX(CASE WHEN rn_first = 1 THEN open END),
  MAX(CASE WHEN rn_last = 1 THEN close END),
  count(*)
FROM base
GROUP BY coin_pair, dt
ORDER BY dt, coin_pair;
COMMIT;
SQL

export TMP_CSV START_DATE END_DATE
python3 - <<'PY'
import csv
import math
import os
from collections import defaultdict
from datetime import date, timedelta

COINS = ["KRW-BTC","KRW-ETH","KRW-SOL","KRW-XRP","KRW-DOGE","KRW-ADA","KRW-LINK","KRW-AVAX"]
COST_ONE_WAY = 0.0015  # 0.05% fee + 0.10% slippage
LOOKBACK = 20

start_dt = date.fromisoformat(os.environ["START_DATE"])
end_dt = date.fromisoformat(os.environ["END_DATE"])

# data[coin][dt] = (open, close, h1_cnt)
data = defaultdict(dict)
all_dates = set()
with open(os.environ["TMP_CSV"], "r", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line or line in ("BEGIN", "COMMIT"):
            continue
        parts = line.split(",")
        if len(parts) != 5:
            continue
        coin, dt_s, op_s, cl_s, cnt_s = parts
        if coin not in COINS:
            continue
        d = date.fromisoformat(dt_s)
        data[coin][d] = (float(op_s), float(cl_s), int(cnt_s))
        all_dates.add(d)

dates = sorted(d for d in all_dates if start_dt <= d <= end_dt)
print(f"\n로드된 UTC 일봉: {len(dates)}일 ({dates[0]} ~ {dates[-1]}), 코인 {len(COINS)}종")

def ret_20d(coin, d):
    d_prev = d - timedelta(days=LOOKBACK)
    if d in data[coin] and d_prev in data[coin]:
        c0 = data[coin][d_prev][1]
        c1 = data[coin][d][1]
        if c0 > 0:
            return (c1 - c0) / c0
    return None

def btc_above_sma20(d):
    closes = []
    for k in range(LOOKBACK):
        dk = d - timedelta(days=k)
        if dk in data["KRW-BTC"]:
            closes.append(data["KRW-BTC"][dk][1])
    if len(closes) < LOOKBACK:
        return False
    return data["KRW-BTC"][d][1] > (sum(closes) / LOOKBACK)

def calc_metrics(name, daily_eq, period_pnls, trades, cash_days, total_days):
    eq0 = daily_eq[0][1]
    eq_end = daily_eq[-1][1]
    tot_ret = (eq_end / eq0 - 1.0) * 100.0
    years = max(1e-6, (daily_eq[-1][0] - daily_eq[0][0]).days / 365.25)
    cagr = ((eq_end / eq0) ** (1.0 / years) - 1.0) * 100.0

    peak = eq0
    mdd = 0.0
    daily_rets = []
    prev_e = eq0
    for _, e in daily_eq:
        if e > peak:
            peak = e
        dd = (e / peak - 1.0) * 100.0
        if dd < mdd:
            mdd = dd
        daily_rets.append(e / prev_e - 1.0 if prev_e > 0 else 0.0)
        prev_e = e

    mean_r = sum(daily_rets) / len(daily_rets)
    var_r = sum((r - mean_r) ** 2 for r in daily_rets) / max(1, len(daily_rets) - 1)
    sharpe = (mean_r / math.sqrt(var_r) * math.sqrt(365.0)) if var_r > 0 else 0.0

    wins = [p for p in period_pnls if p > 0]
    losses = [p for p in period_pnls if p < 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    pf = (gross_win / gross_loss) if gross_loss > 0 else (99.99 if gross_win > 0 else 0.0)
    win_pct = (100.0 * len(wins) / len(period_pnls)) if period_pnls else 0.0
    cash_pct = 100.0 * cash_days / max(1, total_days)

    return {
        "name": name, "ret": tot_ret, "cagr": cagr, "mdd": mdd, "sharpe": sharpe,
        "pf": pf, "win_pct": win_pct, "trades": trades, "cash_pct": cash_pct,
        "daily_eq": daily_eq,
    }

def run_csm(rebal_weekday=0, top_n=1, require_btc_sma20=False):
    """
    Look-ahead Zero 일별 시뮬레이션:
    - 판정일 d (weekday == rebal_weekday) 마감 후 타겟 비중 결정
    - 체결일 d+1 시가(open)에 리밸런싱 (편도 0.15% 비용)
    - 평가: 매일 종가(close) 기준 포트폴리오 평가액 기록
    """
    cash = 10_000_000.0
    holdings = {}  # coin -> qty
    pending_target = None  # dict coin -> weight
    daily_eq = []
    period_pnls = []
    coin_pnl = defaultdict(float)
    last_rebal_eq = cash
    last_held_coins = []
    trades = 0
    cash_days = 0

    for idx, d in enumerate(dates):
        # 1) 전일 마감에서 예약된 리밸런싱을 오늘 시가(open)에 체결
        if pending_target is not None:
            # 직전 보유 구간 손익 기록 (실제 포지션이 있었을 때만)
            eq_before = cash + sum(qty * data[c][d][0] for c, qty in holdings.items() if d in data[c])
            if last_held_coins:
                seg_pnl = eq_before - last_rebal_eq
                period_pnls.append(seg_pnl)
                for hc in last_held_coins:
                    coin_pnl[hc] += seg_pnl / len(last_held_coins)

            # 기존 보유 중 타겟과 달라진 종목 매도 / 비중 조정
            if set(holdings.keys()) != set(pending_target.keys()) or top_n > 1:
                # 단순·정확: 타겟에 없는 종목 전량 매도, 타겟 비중 재조정
                # (1종목 유지 시에는 거래 0회!)
                if top_n == 1 and set(holdings.keys()) == set(pending_target.keys()):
                    pass
                else:
                    for c, qty in list(holdings.items()):
                        if qty <= 0:
                            continue
                        px = data[c][d][0]
                        cash += qty * px * (1.0 - COST_ONE_WAY)
                        trades += 1
                    holdings.clear()
                    eq_after_sell = cash
                    for c, w in pending_target.items():
                        alloc = eq_after_sell * w
                        if alloc > 0 and d in data[c]:
                            px = data[c][d][0]
                            holdings[c] = (alloc * (1.0 - COST_ONE_WAY)) / px
                            cash -= alloc
                            trades += 1

            last_rebal_eq = cash + sum(qty * data[c][d][0] for c, qty in holdings.items() if d in data[c])
            last_held_coins = list(holdings.keys())
            pending_target = None

        # 2) 오늘 종가 기준 포트폴리오 평가
        eq_close = cash + sum(qty * data[c][d][1] for c, qty in holdings.items() if d in data[c])
        daily_eq.append((d, eq_close))
        if not holdings:
            cash_days += 1

        # 3) 리밸런싱 요일 마감 시 다음 날 시가 체결 예약 (Look-ahead Zero)
        if d.weekday() == rebal_weekday and idx + 1 < len(dates):
            if require_btc_sma20 and not btc_above_sma20(d):
                pending_target = {}
            else:
                scored = []
                for c in COINS:
                    r = ret_20d(c, d)
                    if r is not None and r > 0:
                        scored.append((r, c))
                scored.sort(reverse=True)
                picks = [c for _, c in scored[:top_n]]
                if not picks:
                    pending_target = {}
                else:
                    w = 1.0 / top_n  # top_n=2인데 1개만 양수면 50% 투자 + 50% 현금
                    pending_target = {c: w for c in picks}

    # 마지막 보유 구간 손익 마감 반영
    if last_held_coins:
        seg_pnl = daily_eq[-1][1] - last_rebal_eq
        period_pnls.append(seg_pnl)
        for hc in last_held_coins:
            coin_pnl[hc] += seg_pnl / len(last_held_coins)

    return daily_eq, period_pnls, trades, cash_days, coin_pnl

def run_buy_and_hold(coins_subset):
    w = 1.0 / len(coins_subset)
    start_d = dates[0]
    qty = {c: (10_000_000.0 * w * (1.0 - COST_ONE_WAY)) / data[c][start_d][0] for c in coins_subset}
    daily_eq = [(d, sum(qty[c] * data[c][d][1] for c in coins_subset)) for d in dates]
    return daily_eq

# 벤치마크 및 전략 실행
btc_eq = run_buy_and_hold(["KRW-BTC"])
ew8_eq = run_buy_and_hold(COINS)

a_eq, a_pnls, a_tr, a_cash, a_coin_pnl = run_csm(rebal_weekday=0, top_n=1, require_btc_sma20=False)
c_eq, c_pnls, c_tr, c_cash, _ = run_csm(rebal_weekday=0, top_n=2, require_btc_sma20=False)
d_eq, d_pnls, d_tr, d_cash, _ = run_csm(rebal_weekday=0, top_n=1, require_btc_sma20=True)

rows = [
    calc_metrics("Bench1_BTC_B&H", btc_eq, [], 1, 0, len(dates)),
    calc_metrics("Bench2_EW8_B&H", ew8_eq, [], 8, 0, len(dates)),
    calc_metrics("StratA_Top1_Mon", a_eq, a_pnls, a_tr, a_cash, len(dates)),
    calc_metrics("StratC_Top2_Mon", c_eq, c_pnls, c_tr, c_cash, len(dates)),
    calc_metrics("StratD_Top1+BTC20d", d_eq, d_pnls, d_tr, d_cash, len(dates)),
]

print("\n=== [1/4] 전체기간(2024-12-01 ~ 2026-12-09) 전략 vs 벤치마크 요약 ===")
print(f"{'전략/벤치마크':<20} | {'누적수익':>8} | {'CAGR':>7} | {'MDD':>7} | {'Sharpe':>6} | {'주간PF':>6} | {'주간승률':>7} | {'매매수':>5} | {'현금비중':>7}")
print("-" * 100)
for r in rows:
    print(f"{r['name']:<20} | {r['ret']:>+7.2f}% | {r['cagr']:>+6.2f}% | {r['mdd']:>+6.2f}% | {r['sharpe']:>6.2f} | {r['pf']:>6.2f} | {r['win_pct']:>6.1f}% | {r['trades']:>5d} | {r['cash_pct']:>6.1f}%")

print("\n=== [2/4] Strat A (Top1) 7개 리밸런싱 요일 민감도 검증 (과적합·요일 우연 방어) ===")
DAYS = ["월(Mon)", "화(Tue)", "수(Wed)", "목(Thu)", "금(Fri)", "토(Sat)", "일(Sun)"]
print(f"{'요일':<10} | {'누적수익':>8} | {'CAGR':>7} | {'MDD':>7} | {'Sharpe':>6} | {'주간PF':>6} | {'주간승률':>7} | {'매매수':>5} | {'현금비중':>7}")
print("-" * 90)
wd_rets, wd_pfs, wd_mdds = [], [], []
for wd in range(7):
    eq, pnls, tr, cash_d, _ = run_csm(rebal_weekday=wd, top_n=1, require_btc_sma20=False)
    m = calc_metrics(DAYS[wd], eq, pnls, tr, cash_d, len(dates))
    wd_rets.append(m["ret"]); wd_pfs.append(m["pf"]); wd_mdds.append(m["mdd"])
    print(f"{DAYS[wd]:<10} | {m['ret']:>+7.2f}% | {m['cagr']:>+6.2f}% | {m['mdd']:>+6.2f}% | {m['sharpe']:>6.2f} | {m['pf']:>6.2f} | {m['win_pct']:>6.1f}% | {m['trades']:>5d} | {m['cash_pct']:>6.1f}%")
print("-" * 90)
print(f"{'7요일 평균':<10} | {sum(wd_rets)/7:>+7.2f}% | {'':>7} | {sum(wd_mdds)/7:>+6.2f}% | {'':>6} | {sum(wd_pfs)/7:>6.2f} | {'양수요일: ' + str(sum(1 for x in wd_rets if x > 0)) + '/7'}")

print("\n=== [3/4] 분기별 수익률 비교 (BTC B&H vs EW8 B&H vs Strat A / C / D) ===")
def quarterly_returns(daily_eq):
    by_q = defaultdict(list)
    for d, e in daily_eq:
        q = f"{d.year}-Q{(d.month - 1)//3 + 1}"
        by_q[q].append(e)
    out = {}
    prev_end = daily_eq[0][1]
    for q in sorted(by_q.keys()):
        end_e = by_q[q][-1]
        out[q] = (end_e / prev_end - 1.0) * 100.0
        prev_end = end_e
    return out

q_btc = quarterly_returns(btc_eq)
q_ew8 = quarterly_returns(ew8_eq)
q_a = quarterly_returns(a_eq)
q_c = quarterly_returns(c_eq)
q_d = quarterly_returns(d_eq)

print(f"{'분기':<8} | {'BTC B&H':>9} | {'EW8 B&H':>9} | {'StratA_Top1':>11} | {'StratC_Top2':>11} | {'StratD_BTC20':>12}")
print("-" * 74)
for q in sorted(q_btc.keys()):
    print(f"{q:<8} | {q_btc[q]:>+8.2f}% | {q_ew8[q]:>+8.2f}% | {q_a[q]:>+10.2f}% | {q_c[q]:>+10.2f}% | {q_d[q]:>+11.2f}%")

print("\n=== [4/4] Strat A (Top1, 월요일) 코인별 누적 손익 기여도 (원) ===")
for c, pnl in sorted(a_coin_pnl.items(), key=lambda x: x[1], reverse=True):
    print(f"  {c:<10}: {pnl:>+12,.0f} KRW")
PY

echo ""
echo "=== D1 크로스섹셔널 모멘텀 사전 실증 완료 ==="
'@

$tmpRemote = "/tmp/eval_d1_csm_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "사전 실증 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($SavePath, $res.Output, $utf8NoBom)
    Write-Host "사전 실증 리포트 저장 완료: $SavePath" -ForegroundColor Green
}
