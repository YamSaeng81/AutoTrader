<#
.SYNOPSIS
    하락장 방어/반등 알파 후보: 단기 과매도 급락 반등(Mean Reversion) 10초 READ ONLY 사전 실증

.DESCRIPTION
    코드 수정·배포 없이 운영 DB candle_data(H1, 8코인, 2024-12-01 ~ 2026-12-09)에서
    Look-ahead Zero(닫힌 H1 봉 i 판정 -> i+1 시가 체결, 편도 0.15% 비용, SL -5% / TP +6% / 24h TIME_STOP)로
    4개 과매도 반등 규칙을 전수 검증한다:
      - MR1: 24h 수익률 <= -8% AND RSI(14) <= 30
      - MR2: 24h 수익률 <= -10% AND RSI(14) <= 25 (강한 투매)
      - MR3: 종가 < BB(20, 2.5σ) 하단 AND 거래량 >= 직전 20봉 평균 × 2.5 (투매 클라이맥스)
      - MR4: MR1 + BTC > 20일선(480H SMA) (상승장 눌림목만)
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
echo "  단기 과매도 급락 반등(Mean Reversion) 10초 사전 실증 (READ ONLY, Look-ahead Zero)"
echo "  조회 시각 (KST): $(TZ=Asia/Seoul date '+%Y-%m-%d %H:%M:%S KST')"
echo "  기간: ${START_DATE} ~ ${END_DATE} | H1 8코인 | 편도 0.15% | SL -5% / TP +6% / 24h TIME_STOP"
echo "========================================================================"

TMP_CSV="/tmp/h1_mr_candles_$$.csv"
trap 'rm -f "$TMP_CSV"' EXIT

docker compose -f docker-compose.prod.yml exec -T db psql -U trader -d crypto_auto_trader -tA -F',' \
  -v start_date="$START_DATE" -v end_date="$END_DATE" <<'SQL' > "$TMP_CSV"
BEGIN TRANSACTION READ ONLY;
SELECT
  coin_pair,
  EXTRACT(EPOCH FROM time)::bigint,
  open, high, low, close, volume
FROM candle_data
WHERE timeframe = 'H1'
  AND coin_pair IN ('KRW-BTC','KRW-ETH','KRW-SOL','KRW-XRP','KRW-DOGE','KRW-ADA','KRW-LINK','KRW-AVAX')
  AND time >= ((:'start_date'::date - INTERVAL '25 days')::timestamp AT TIME ZONE 'UTC')
  AND time < ((:'end_date'::date + INTERVAL '1 day')::timestamp AT TIME ZONE 'UTC')
ORDER BY coin_pair, time;
COMMIT;
SQL

export TMP_CSV START_DATE END_DATE
python3 - <<'PY'
import math
import os
from collections import defaultdict
from datetime import datetime, timezone

COINS = ["KRW-BTC","KRW-ETH","KRW-SOL","KRW-XRP","KRW-DOGE","KRW-ADA","KRW-LINK","KRW-AVAX"]
COST = 0.0015  # 편도 0.15%
SL_PCT = -0.05
TP_PCT = 0.06
MAX_HOLD_BARS = 24
INIT_CAP = 10_000_000.0
INVEST_RATIO = 0.80

start_ts = int(datetime.fromisoformat(os.environ["START_DATE"]).replace(tzinfo=timezone.utc).timestamp())
end_ts = int(datetime.fromisoformat(os.environ["END_DATE"]).replace(tzinfo=timezone.utc).timestamp())

series = defaultdict(list)
with open(os.environ["TMP_CSV"], "r", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line or line in ("BEGIN", "COMMIT"):
            continue
        p = line.split(",")
        if len(p) != 7:
            continue
        c = p[0]
        if c not in COINS:
            continue
        series[c].append((int(p[1]), float(p[2]), float(p[3]), float(p[4]), float(p[5]), float(p[6])))

# BTC 480H SMA 맵 (ts -> above_sma480)
btc_above_480 = {}
btc_bars = series["KRW-BTC"]
run_sum = 0.0
for i, (ts, o, h, l, cl, v) in enumerate(btc_bars):
    run_sum += cl
    if i >= 480:
        run_sum -= btc_bars[i - 480][4]
    if i >= 479:
        btc_above_480[ts] = (cl > run_sum / 480.0)

def compute_indicators(bars):
    n = len(bars)
    rsi = [None] * n
    ret24 = [None] * n
    bb_low = [None] * n
    vol_ratio = [None] * n

    # 단순평균 기반 RSI(14) (창 무관 결정성)
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = bars[i][4] - bars[i - 1][4]
        if diff > 0:
            gains[i] = diff
        else:
            losses[i] = -diff
        if i >= 14:
            avg_g = sum(gains[i - 13:i + 1]) / 14.0
            avg_l = sum(losses[i - 13:i + 1]) / 14.0
            rsi[i] = 100.0 if avg_l == 0 else (100.0 - 100.0 / (1.0 + avg_g / avg_l))
        if i >= 24 and bars[i - 24][4] > 0:
            ret24[i] = (bars[i][4] / bars[i - 24][4] - 1.0) * 100.0
        if i >= 20:
            closes20 = [bars[j][4] for j in range(i - 19, i + 1)]
            mean20 = sum(closes20) / 20.0
            std20 = math.sqrt(sum((x - mean20) ** 2 for x in closes20) / 20.0)
            bb_low[i] = mean20 - 2.5 * std20
            avg_v = sum(bars[j][5] for j in range(i - 20, i)) / 20.0  # 신호 봉 제외 직전 20봉
            if avg_v > 0:
                vol_ratio[i] = bars[i][5] / avg_v
    return rsi, ret24, bb_low, vol_ratio

def simulate_arm(arm_name, cond_fn):
    all_trades = []  # (coin, entry_ts, pnl_krw, pnl_pct, exit_type)
    coin_rets = {}
    coin_mdds = {}

    for coin in COINS:
        bars = series[coin]
        rsi, ret24, bb_low, vol_ratio = compute_indicators(bars)
        cap = INIT_CAP
        peak = cap
        mdd = 0.0
        pos_qty = 0.0
        entry_px = 0.0
        entry_cost = 0.0
        entry_idx = -1
        entry_ts = 0

        for i in range(25, len(bars) - 1):
            ts, o, h, l, cl, v = bars[i]
            if ts < start_ts or ts > end_ts:
                continue

            if pos_qty > 0:
                sl_px = entry_px * (1.0 + SL_PCT)
                tp_px = entry_px * (1.0 + TP_PCT)
                exit_px = None
                exit_type = None
                # 보수적 순서: 장중 SL 먼저 확인 (갭 시가 보정 포함)
                if l <= sl_px:
                    exit_px = min(o, sl_px)
                    exit_type = "STOP_LOSS"
                elif h >= tp_px:
                    exit_px = max(o, tp_px)
                    exit_type = "TAKE_PROFIT"
                elif (i - entry_idx) >= MAX_HOLD_BARS:
                    exit_px = cl
                    exit_type = "TIME_STOP"

                if exit_px is not None:
                    proceeds = pos_qty * exit_px * (1.0 - COST)
                    pnl = proceeds - entry_cost
                    pnl_pct = (pnl / entry_cost) * 100.0
                    cap += proceeds
                    if cap > peak:
                        peak = cap
                    dd = (cap / peak - 1.0) * 100.0
                    if dd < mdd:
                        mdd = dd
                    all_trades.append((coin, entry_ts, pnl, pnl_pct, exit_type))
                    pos_qty = 0.0
                continue

            # 미보유: 신호 봉 i 평가 -> 다음 봉 i+1 시가 체결 (Look-ahead Zero)
            if cond_fn(coin, ts, cl, rsi[i], ret24[i], bb_low[i], vol_ratio[i]):
                next_ts, next_o = bars[i + 1][0], bars[i + 1][1]
                if next_o > 0 and cap > 5000:
                    alloc = cap * INVEST_RATIO
                    pos_qty = (alloc * (1.0 - COST)) / next_o
                    entry_px = next_o
                    entry_cost = alloc
                    entry_idx = i + 1
                    entry_ts = next_ts
                    cap -= alloc

        # 기간 종료 잔여 포지션 강제 청산
        if pos_qty > 0:
            last_cl = bars[-1][4]
            proceeds = pos_qty * last_cl * (1.0 - COST)
            pnl = proceeds - entry_cost
            cap += proceeds
            all_trades.append((coin, entry_ts, pnl, (pnl / entry_cost) * 100.0, "FORCED_END"))

        coin_rets[coin] = (cap / INIT_CAP - 1.0) * 100.0
        coin_mdds[coin] = mdd

    wins = [t for t in all_trades if t[2] > 0]
    losses = [t for t in all_trades if t[2] < 0]
    gw = sum(t[2] for t in wins)
    gl = abs(sum(t[2] for t in losses))
    pf = (gw / gl) if gl > 0 else (99.99 if gw > 0 else 0.0)
    win_pct = 100.0 * len(wins) / len(all_trades) if all_trades else 0.0
    exp_pct = sum(t[3] for t in all_trades) / len(all_trades) if all_trades else 0.0
    avg_ret = sum(coin_rets.values()) / len(COINS)
    avg_mdd = sum(coin_mdds.values()) / len(COINS)
    pos_coins = sum(1 for r in coin_rets.values() if r > 0)
    sum_pnl = sum(t[2] for t in all_trades)
    return {
        "name": arm_name, "trades": len(all_trades), "pos_coins": pos_coins,
        "avg_ret": avg_ret, "pf": pf, "win_pct": win_pct, "exp_pct": exp_pct,
        "avg_mdd": avg_mdd, "sum_pnl": sum_pnl, "all_trades": all_trades,
        "coin_rets": coin_rets,
    }

ARMS = [
    ("MR1_Ret-8_RSI30", lambda c, ts, cl, r, r24, bb, vr: r24 is not None and r is not None and r24 <= -8.0 and r <= 30.0),
    ("MR2_Ret-10_RSI25", lambda c, ts, cl, r, r24, bb, vr: r24 is not None and r is not None and r24 <= -10.0 and r <= 25.0),
    ("MR3_BB2.5_Vol2.5x", lambda c, ts, cl, r, r24, bb, vr: bb is not None and vr is not None and cl < bb and vr >= 2.5),
    ("MR4_MR1+BTC480+", lambda c, ts, cl, r, r24, bb, vr: r24 is not None and r is not None and r24 <= -8.0 and r <= 30.0 and btc_above_480.get(ts, False)),
]

res_list = [simulate_arm(name, fn) for name, fn in ARMS]

print("\n=== [1/3] 단기 과매도 급락 반등 4군 합산 요약 (8코인 H1, 2024-12 ~ 2026-12) ===")
print(f"{'실험군':<20} | {'거래수':>6} | {'양수코인':>7} | {'평균수익':>8} | {'합산PF':>6} | {'승률':>6} | {'기대값':>7} | {'평균MDD':>8} | {'총순손익(원)':>13}")
print("-" * 104)
for r in res_list:
    print(f"{r['name']:<20} | {r['trades']:>6d} | {r['pos_coins']:>5d}/8 | {r['avg_ret']:>+7.2f}% | {r['pf']:>6.2f} | {r['win_pct']:>5.1f}% | {r['exp_pct']:>+6.3f}% | {r['avg_mdd']:>+7.2f}% | {r['sum_pnl']:>+13,.0f}")

print("\n=== [2/3] 최상위 군의 분기별 성과 (하락장 반등 분산 검증) ===")
best = max(res_list, key=lambda x: x["pf"] if x["trades"] >= 40 else -1)
print(f"(대상: {best['name']}, 총 {best['trades']}건)")
by_q = defaultdict(list)
for coin, ets, pnl, ppct, etype in best["all_trades"]:
    dt = datetime.fromtimestamp(ets, tz=timezone.utc)
    q = f"{dt.year}-Q{(dt.month - 1)//3 + 1}"
    by_q[q].append((pnl, ppct))
print(f"{'분기':<8} | {'거래수':>6} | {'승률':>6} | {'합산PF':>6} | {'순손익(원)':>13}")
print("-" * 52)
for q in sorted(by_q.keys()):
    ts_q = by_q[q]
    w = sum(p for p, _ in ts_q if p > 0)
    l = abs(sum(p for p, _ in ts_q if p < 0))
    pf = w / l if l > 0 else (99.99 if w > 0 else 0.0)
    wp = 100.0 * sum(1 for p, _ in ts_q if p > 0) / len(ts_q)
    print(f"{q:<8} | {len(ts_q):>6d} | {wp:>5.1f}% | {pf:>6.2f} | {sum(p for p, _ in ts_q):>+13,.0f}")

print(f"\n=== [3/3] {best['name']} 코인별 수익률 ===")
for c in COINS:
    cnt = sum(1 for t in best["all_trades"] if t[0] == c)
    print(f"  {c:<10}: {best['coin_rets'][c]:>+7.2f}% ({cnt}건)")
PY

echo ""
echo "=== 단기 과매도 급락 반등 사전 실증 완료 ==="
'@

$tmpRemote = "/tmp/eval_h1_mr_" + [Guid]::NewGuid().ToString("N") + ".sh"
$res = Invoke-RemoteBashCapture -ScriptText $remoteScript -RemoteTempPath $tmpRemote
Write-Output $res.Output
if ($res.ExitCode -ne 0) {
    throw "과매도 반등 실증 실패 (exit=$($res.ExitCode))"
}

if ($SavePath) {
    $parentDir = Split-Path -Parent $SavePath
    if ($parentDir -and -not (Test-Path $parentDir)) {
        New-Item -ItemType Directory -Path $parentDir -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($SavePath, $res.Output, $utf8NoBom)
    Write-Host "실증 리포트 저장 완료: $SavePath" -ForegroundColor Green
}
