"""로컬 캐시로 고정 펀딩·베이시스 가설을 검증하고 JSON을 표준출력에 기록한다.

캔들의 t는 봉 시작, funding의 t는 확정 정산 시각이다. 선택적 published_at_utc는
실제 공개 시각이다. 기준 CSV는 UTC timestamp(또는 date/time_utc), equity 열을 쓰며
각 UTC 자정의 순자산을 포함한다. 포트폴리오는 구간 시작에 배분하고 재조정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import random
import statistics
from bisect import bisect_right
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from collect_funding_basis import CACHE_DIR, HOUR, IN_SYMBOLS, UTC, format_utc, parse_markets, parse_utc

DAY = timedelta(days=1)
SETTLEMENT = timedelta(hours=8)
DEV_START = datetime(2024, 12, 1, tzinfo=UTC)
HOLDOUT_START = datetime(2025, 12, 1, tzinfo=UTC)
HOLDOUT_END = datetime(2026, 12, 1, tzinfo=UTC)
MAX_FUNDING_RATE = Decimal("-0.0001")
MIN_NARROWING = Decimal("0.0005")
MIN_NUMERICAL_VOLATILITY = 1e-12
SUMMARY_REASONS = (
    "funding_missing", "funding_waiting", "funding_off_schedule", "basis_missing",
    "entry_close_missing", "entry_outside_period", "exit_delayed", "exit_delay_hours",
    "position_open_at_period_end", "repeated_signal", "signal_while_holding",
)


class LookAheadError(ValueError):
    """아직 공개되지 않은 값을 평가 입력에 사용하려고 했다."""


@dataclass(frozen=True)
class Observation:
    """정산 또는 봉 마감 시각에 대응하는 값과 실제 공개 시각을 보존한다."""

    value: Decimal
    published_at: datetime | None = None

    def available(self, decision: datetime, earliest: datetime) -> Decimal:
        """입력이 결정 시점까지 공개됐는지 검증하고 값을 반환한다."""
        if earliest > decision or (self.published_at is not None and self.published_at > decision):
            raise LookAheadError(f"미공개 입력: 결정={decision}, 최소 공개={earliest}, 실제 공개={self.published_at}")
        return self.value


@dataclass(frozen=True)
class MarketData:
    """시간대별 로컬 입력과 캐시 상태를 보존한다."""

    funding: Mapping[datetime, Observation] = field(default_factory=dict)
    mark: Mapping[datetime, Observation] = field(default_factory=dict)
    index: Mapping[datetime, Observation] = field(default_factory=dict)
    spot: Mapping[datetime, Observation] = field(default_factory=dict)
    status: str = "OK"


@dataclass(frozen=True)
class Trade:
    """왕복 거래의 시각, 비용 차감 순손익과 청산 지연을 보존한다."""

    entry: datetime
    exit: datetime
    net_pnl: float
    exit_delay_hours: int


@dataclass
class Simulation:
    """한 종목의 완료 거래, 시간별 순자산과 데이터 집계를 담는다."""

    equity: dict[datetime, float] = field(default_factory=dict)
    trades: list[Trade] = field(default_factory=list)
    reasons: Counter[str] = field(default_factory=Counter)
    coverage: dict[str, dict[str, int | float]] = field(default_factory=dict)
    status: str = "OK"


def hourly(start: datetime, end: datetime) -> Iterator[datetime]:
    """시작 포함, 종료 제외 UTC 시간 격자를 순회한다."""
    while start < end:
        yield start
        start += HOUR


def settlement_slot(stamp: datetime) -> datetime:
    """UTC 00·08·16시의 정산 구간 시작점을 반환한다."""
    return stamp.replace(hour=stamp.hour // 8 * 8, minute=0, second=0, microsecond=0)


def load_series(
    rows: Sequence[Mapping[str, str]], key: str, close_offset: timedelta, cutoff: datetime,
) -> dict[datetime, Observation]:
    """평가 종료까지의 입력만 읽고 중복, 비정상 시각 및 가격을 거부한다."""
    series: dict[datetime, Observation] = {}
    for row in rows:
        stamp = parse_utc(row["t"]) + close_offset
        if stamp > cutoff or (stamp == cutoff and key == "rate"):
            continue
        if close_offset and (stamp.minute or stamp.second or stamp.microsecond):
            raise ValueError(f"H1 정각이 아닌 봉: {stamp}")
        value = Decimal(row[key])
        if not value.is_finite() or (key == "c" and value <= 0) or stamp in series:
            raise ValueError(f"중복 또는 유효하지 않은 입력: {stamp} {key}")
        published_at = row.get("published_at_utc")
        series[stamp] = Observation(value, parse_utc(published_at) if published_at else None)
    return series


def load_market(cache: Path, coin: str, cutoff: datetime) -> MarketData:
    """캐시 한 건을 읽고 누락 또는 미매핑 종목의 자본을 현금으로 남긴다."""
    path = cache / f"KRW-{coin}.json.gz"
    if not path.is_file():
        return MarketData(status="CACHE_MISSING")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        raw = json.load(stream)
    if raw["market"] != f"KRW-{coin}":
        raise ValueError(f"파일명과 마켓 불일치: {path}")
    if raw["status"] != "OK":
        return MarketData(status=raw["status"])
    return MarketData(
        funding=load_series(raw["funding"], "rate", timedelta(0), cutoff),
        mark=load_series(raw["mark"], "c", HOUR, cutoff),
        index=load_series(raw["index"], "c", HOUR, cutoff),
        spot=load_series(raw["candles"], "c", HOUR, cutoff),
    )


def funding_schedule(data: MarketData) -> dict[datetime, datetime]:
    """정각 후 1분 미만의 거래소 기록 오차를 수용해 정산 회차를 매핑한다."""
    slots: dict[datetime, datetime] = {}
    for stamp in sorted(data.funding):
        slot = settlement_slot(stamp)
        if stamp - slot < timedelta(minutes=1):
            if slot in slots:
                raise ValueError(f"정산 회차에 둘 이상의 확정값: {slot}")
            slots[slot] = stamp
    return slots


def source_coverage(
    data: MarketData, slots: Mapping[datetime, datetime], start: datetime, end: datetime,
) -> dict[str, dict[str, int | float]]:
    """정산·봉·결합 베이시스의 기대 관측 수 대비 실측 수를 센다."""
    closes = list(hourly(start + HOUR, end + HOUR))
    settlements = [stamp for stamp in hourly(start, end) if stamp == settlement_slot(stamp)]
    counts = {
        "funding": (sum(stamp in slots for stamp in settlements), len(settlements)),
        "mark": (sum(stamp in data.mark for stamp in closes), len(closes)),
        "index": (sum(stamp in data.index for stamp in closes), len(closes)),
        "basis": (sum(stamp in data.mark and stamp in data.index for stamp in closes), len(closes)),
        "upbit": (sum(stamp in data.spot for stamp in closes), len(closes)),
    }
    return {
        name: {"observed": observed, "expected": expected, "missing": expected - observed,
               "ratio": observed / expected if expected else 0.0}
        for name, (observed, expected) in counts.items()
    }


def is_signal(
    data: MarketData, decision: datetime, delay: timedelta, funding_stamp: datetime, slot: datetime,
) -> bool:
    """공개 시각을 먼저 검증하고 나눗셈 없이 고정 임계값을 비교한다."""
    rate = data.funding[funding_stamp].available(decision, max(slot + delay, funding_stamp))
    close = decision - delay
    previous = close - HOUR
    mark_now = data.mark[close].available(decision, close + delay)
    index_now = data.index[close].available(decision, close + delay)
    mark_previous = data.mark[previous].available(decision, previous + delay)
    index_previous = data.index[previous].available(decision, previous + delay)
    return (
        rate <= MAX_FUNDING_RATE
        and mark_now < index_now and mark_previous < index_previous
        and mark_now * index_previous - mark_previous * index_now >= MIN_NARROWING * index_now * index_previous
    )


def simulate(
    data: MarketData, start: datetime, end: datetime, delay_hours: int = 1, roundtrip_bps: int = 30,
) -> Simulation:
    """한 종목을 시간순으로 평가하며 구간 말 미청산 포지션은 시가평가만 한다."""
    if delay_hours not in (1, 2) or roundtrip_bps not in (30, 45) or end <= start:
        raise ValueError("평가 구간, 공개 지연 또는 비용이 유효하지 않습니다.")
    delay = HOUR * delay_hours
    side_cost = roundtrip_bps / 20_000
    result = Simulation(status=data.status)
    slots = funding_schedule(data)
    off_schedule = sorted(set(data.funding) - set(slots.values()))
    result.coverage = source_coverage(data, slots, start, end)
    consumed: set[datetime] = set()
    cash, quantity, last_mark = 1.0, 0.0, 0.0
    entry: datetime | None = None
    pending: datetime | None = None

    for stamp in hourly(start, end + HOUR):
        spot = data.spot.get(stamp) if entry is not None or pending == stamp else None
        if spot is not None:
            last_mark = float(spot.available(stamp, stamp))
        if pending == stamp:
            pending = None
            if spot is None:
                result.reasons["entry_close_missing"] += 1
            else:
                entry = stamp
                quantity = cash / (last_mark * (1 + side_cost))
        if entry is not None and stamp >= entry + DAY and spot is not None:
            proceeds = quantity * last_mark * (1 - side_cost)
            wait = int((stamp - entry - DAY) / HOUR)
            result.trades.append(Trade(entry, stamp, proceeds - cash, wait))
            if wait:
                result.reasons["exit_delayed"] += 1
                result.reasons["exit_delay_hours"] += wait
            cash, quantity, entry = proceeds, 0.0, None
        result.equity[stamp] = cash if entry is None else quantity * last_mark
        if stamp == end or data.status != "OK":
            continue

        slot = settlement_slot(stamp)
        funding_stamp = slots.get(slot)
        irregular = bisect_right(off_schedule, stamp)
        # 직전 회차 중간 정산도 현재 확정값이 8시간 펀딩이 아니라는 증거다.
        if irregular and off_schedule[irregular - 1] > slot - SETTLEMENT:
            result.reasons["funding_off_schedule"] += 1
            continue
        if funding_stamp is None:
            result.reasons["funding_missing"] += 1
            continue
        if stamp < max(slot + delay, funding_stamp):
            result.reasons["funding_waiting"] += 1
            continue
        close = stamp - delay
        if any(time not in series for time in (close - HOUR, close) for series in (data.mark, data.index)):
            result.reasons["basis_missing"] += 1
            continue
        if not is_signal(data, stamp, delay, funding_stamp, slot):
            continue
        if slot in consumed:
            result.reasons["repeated_signal"] += 1
            continue
        consumed.add(slot)
        if entry is not None:
            result.reasons["signal_while_holding"] += 1
        elif stamp + HOUR >= end:
            result.reasons["entry_outside_period"] += 1
        else:
            pending = stamp + HOUR

    if entry is not None:
        result.reasons["position_open_at_period_end"] += 1
    return result


def daily_equity(equity: Mapping[datetime, float], start: datetime, end: datetime) -> list[float]:
    """UTC 자정 순자산을 오름차순 벡터로 가져온다."""
    return [equity[stamp] for stamp in hourly(start, end + HOUR) if stamp.hour == 0]


def daily_returns(equity: Sequence[float]) -> list[float]:
    """인접한 UTC 일말 순자산에서 복리 일별 수익률을 계산한다."""
    return [current / previous - 1 for previous, current in zip(equity, equity[1:])]


def drawdown(equity: Sequence[float]) -> float:
    """양수로 표현한 최대 낙폭을 입력 해상도에서 계산한다."""
    peak, maximum = equity[0], 0.0
    for value in equity:
        peak = max(peak, value)
        maximum = max(maximum, 1 - value / peak)
    return maximum


def risk_metrics(equity: Sequence[float], days: int) -> dict[str, float | None]:
    """순수익률, 최대 낙폭 및 연환산 수익률 기준 Calmar를 반환한다."""
    growth = equity[-1] / equity[0]
    mdd = drawdown(equity)
    return {"net_return": growth - 1, "mdd": mdd, "calmar": (growth ** (365 / days) - 1) / mdd if mdd else None}


def quarterly_returns(equity: Mapping[datetime, float], start: datetime, end: datetime) -> dict[str, float]:
    """평가 시작월부터 고정 3개월 단위의 복리 순수익을 계산한다."""
    quarters: dict[str, float] = {}
    cursor = start
    while cursor < end:
        year, month = divmod(cursor.month - 1 + 3, 12)
        boundary = min(datetime(cursor.year + year, month + 1, 1, tzinfo=UTC), end)
        quarters[f"{cursor:%Y-%m-%d}/{boundary:%Y-%m-%d}"] = equity[boundary] / equity[cursor] - 1
        cursor = boundary
    return quarters


def read_baseline(path: Path, start: datetime, end: datetime) -> dict[datetime, float]:
    """기준 CSV에서 구간 내 행만 읽고 중복·잘못된 순자산·자정 결측을 검증한다."""
    baseline: dict[datetime, float] = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        time_key = next((key for key in ("timestamp", "date", "time_utc") if key in fields), None)
        if time_key is None or "equity" not in fields:
            raise ValueError("기준 CSV에 timestamp/date/time_utc 및 equity 열이 필요합니다.")
        for row in reader:
            stamp = parse_utc(row[time_key])
            if not start <= stamp <= end:
                continue
            value = float(row["equity"])
            if not math.isfinite(value) or value <= 0 or stamp in baseline:
                raise ValueError(f"중복 또는 유효하지 않은 기준 순자산: {stamp}")
            baseline[stamp] = value
    for stamp in hourly(start, end + HOUR):
        if stamp.hour == 0 and stamp not in baseline:
            raise ValueError(f"기준 CSV에 UTC 자정 순자산이 없습니다: {stamp}")
    return baseline


def weekly_lower_bound(mix: Sequence[float], control: Sequence[float], samples: int = 2_000) -> float:
    """동일 시작점을 뽑는 7일 이동 블록 부트스트랩으로 복리 순기여의 10% 분위수를 계산한다."""
    if len(mix) != len(control) or len(mix) < 7 or samples < 1:
        raise ValueError("부트스트랩은 짝지어진 일별 수익률 7개 이상과 양수 표본 수가 필요합니다.")
    rng = random.Random(20261215)
    paired = list(zip(mix, control, strict=True))
    weekly = [
        (math.prod(1 + a for a, _ in paired[i:i + 7]), math.prod(1 + b for _, b in paired[i:i + 7]))
        for i in range(len(paired) - 6)
    ]
    blocks, remainder = divmod(len(paired), 7)
    draws: list[float] = []
    for _ in range(samples):
        growth_mix, growth_control = 1.0, 1.0
        for _ in range(blocks):
            left, right = rng.choice(weekly)
            growth_mix *= left
            growth_control *= right
        if remainder:
            offset = rng.randrange(len(weekly))
            for left, right in paired[offset:offset + remainder]:
                growth_mix *= 1 + left
                growth_control *= 1 + right
        draws.append(growth_mix - growth_control)
    draws.sort()
    return draws[math.ceil(samples * 0.10) - 1]


def portfolio_comparison(
    alpha: Mapping[datetime, float], baseline: Mapping[datetime, float], start: datetime, end: datetime,
) -> dict[str, Any]:
    """공통 해상도로 위험을 비교하고 UTC 일별 상관 및 주 단위 신뢰하한을 계산한다."""
    hours = list(hourly(start, end + HOUR))
    use_hourly = all(stamp in baseline for stamp in hours)
    grid = hours if use_hourly else [stamp for stamp in hours if stamp.hour == 0]
    base = {stamp: baseline[stamp] / baseline[start] for stamp in grid}
    alpha_values = {stamp: alpha[stamp] / alpha[start] for stamp in grid}
    mix = {stamp: 0.8 * base[stamp] + 0.2 * alpha_values[stamp] for stamp in grid}
    control = {stamp: 0.8 * base[stamp] + 0.2 for stamp in grid}
    alpha_returns = daily_returns(daily_equity(alpha_values, start, end))
    baseline_returns = daily_returns(daily_equity(base, start, end))
    corr = None
    if len(alpha_returns) > 1 and min(
        statistics.pstdev(alpha_returns), statistics.pstdev(baseline_returns),
    ) > MIN_NUMERICAL_VOLATILITY:
        corr = statistics.correlation(alpha_returns, baseline_returns)
    days = (end - start).days
    mix_metrics = risk_metrics(list(mix.values()), days)
    cash_metrics = risk_metrics(list(control.values()), days)
    return {
        "risk_resolution": "H1" if use_hourly else "D1",
        "daily_return_correlation": corr,
        "baseline_100": risk_metrics(list(base.values()), days),
        "baseline_80_alpha_20": mix_metrics,
        "baseline_80_cash_20": cash_metrics,
        "incremental_net_return_vs_cash": mix[end] - control[end],
        "mdd_improvement_vs_cash": drawdown(list(control.values())) - drawdown(list(mix.values())),
        "calmar_improvement_vs_cash": (
            mix_metrics["calmar"] - cash_metrics["calmar"]
            if mix_metrics["calmar"] is not None and cash_metrics["calmar"] is not None else None
        ),
        "weekly_block_one_sided_90pct_lower_bound": weekly_lower_bound(
            daily_returns(daily_equity(mix, start, end)), daily_returns(daily_equity(control, start, end)),
        ) if days >= 7 else None,
    }


def trade_metrics(pnl: Sequence[float]) -> dict[str, float | int | str | None]:
    """동일 초기 자본 단위의 거래 손익에서 합산 순 PF와 왕복 수를 계산한다."""
    gains = math.fsum(value for value in pnl if value > 0)
    losses = -math.fsum(value for value in pnl if value < 0)
    return {
        "net_profit_factor": gains / losses if losses else ("Infinity" if gains else None),
        "roundtrip_trades": len(pnl),
    }


def evaluate_period(
    markets: Mapping[str, MarketData], start: datetime, end: datetime,
    delay_hours: int, roundtrip_bps: int, baseline_path: Path | None = None,
) -> dict[str, Any]:
    """고정 구간의 종목별 결과를 동일 초기 KRW 배분으로 합산한다."""
    runs = {coin: simulate(data, start, end, delay_hours, roundtrip_bps) for coin, data in markets.items()}
    equity = {
        stamp: statistics.fmean(run.equity[stamp] for run in runs.values())
        for stamp in hourly(start, end + HOUR)
    }
    pnl: dict[str, list[float]] = {"IN": [], "OOU": []}
    for coin, run in runs.items():
        pnl["IN" if coin in IN_SYMBOLS else "OOU"].extend(trade.net_pnl / len(runs) for trade in run.trades)
    returns = daily_returns(daily_equity(equity, start, end))
    deviation = statistics.stdev(returns) if len(returns) > 1 else 0.0
    quarters = quarterly_returns(equity, start, end)
    reasons: Counter[str] = Counter(dict.fromkeys(SUMMARY_REASONS, 0))
    for run in runs.values():
        reasons.update(run.reasons)
    report: dict[str, Any] = {
        "start_utc": format_utc(start),
        "end_utc": format_utc(end),
        **risk_metrics(list(equity.values()), (end - start).days),
        **trade_metrics(pnl["IN"] + pnl["OOU"]),
        "daily_sharpe": (
            math.sqrt(365) * statistics.fmean(returns) / deviation if deviation > MIN_NUMERICAL_VOLATILITY else None
        ),
        "panels": {panel: trade_metrics(values) for panel, values in pnl.items()},
        "quarter_net_returns": quarters,
        "quarter_return_variance": statistics.pvariance(quarters.values()),
        "positive_quarters": sum(value > 0 for value in quarters.values()),
        "reasons": dict(reasons),
        "excluded_by_status": dict(Counter(run.status for run in runs.values() if run.status != "OK")),
        "symbols": {
            coin: {"panel": "IN" if coin in IN_SYMBOLS else "OOU", "status": run.status,
                   "trades": len(run.trades), "coverage": run.coverage, "reasons": dict(run.reasons)}
            for coin, run in runs.items()
        },
    }
    if baseline_path is not None:
        report["portfolio"] = portfolio_comparison(equity, read_baseline(baseline_path, start, end), start, end)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    """허용된 구간만 계산하며 홀드아웃은 명시적 플래그가 있을 때에만 출력한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=CACHE_DIR)
    parser.add_argument("--symbols", nargs="+", default=IN_SYMBOLS)
    parser.add_argument("--delay-hours", type=int, choices=(1, 2), default=1)
    parser.add_argument("--roundtrip-bps", type=int, choices=(30, 45), default=30)
    parser.add_argument("--allow-holdout", action="store_true")
    parser.add_argument("--baseline-equity", type=Path)
    args = parser.parse_args(argv)
    coins = [market.coin for market in parse_markets(args.symbols)]
    markets = {coin: load_market(args.cache_dir, coin, HOLDOUT_START) for coin in coins}
    report = {
        "delay_hours": args.delay_hours,
        "roundtrip_bps": args.roundtrip_bps,
        "development": evaluate_period(
            markets, DEV_START, HOLDOUT_START, args.delay_hours, args.roundtrip_bps, args.baseline_equity,
        ),
    }
    if args.allow_holdout:
        markets = {coin: load_market(args.cache_dir, coin, HOLDOUT_END) for coin in coins}
        report["holdout"] = evaluate_period(
            markets, HOLDOUT_START, HOLDOUT_END, args.delay_hours, args.roundtrip_bps, args.baseline_equity,
        )
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
