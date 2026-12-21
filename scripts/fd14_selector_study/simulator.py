"""FD14 전략 선택형 LIVE(가칭) 오프라인 전환 시뮬레이터.

목적:
    - 특정 코인을 고정하고 사전 시점(lookahead-free) 시장 국면 분류에 따라
      단일 전략군(추세 추종 / 평균회귀 / 현금 방어) 중 하나를 선택할 때 발생하는
      전환 비용(수수료+슬리피지), 충돌 신호, 기존 보유 처리, UNSPECIFIED 폴백,
      단일 주문/자본 소유자 계약을 정량 검증한다.
    - 본 모듈은 연구·설계 검증 전용이며 운영 DB/매매 엔진에 일절 접속하지 않는다.
"""

from __future__ import annotations

import gzip
import json
import math
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


class Regime(str, Enum):
    """사전 시점(<= t) 데이터만으로 판정하는 시장 국면 분류."""

    TREND_UP = "TREND_UP"
    RANGE_CALM = "RANGE_CALM"
    HIGH_VOL_BEAR = "HIGH_VOL_BEAR"
    UNSPECIFIED = "UNSPECIFIED"


class Signal(str, Enum):
    """전략 평가 신호."""

    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class SwitchPolicy(str, Enum):
    """FD14 전략 선택 및 기준선 정책."""

    BASELINE_BUY_HOLD = "BASELINE_BUY_HOLD"
    BASELINE_SINGLE_TREND = "BASELINE_SINGLE_TREND"
    BASELINE_SINGLE_MR = "BASELINE_SINGLE_MR"
    SELECTOR_HOLD_EXISTING = "SELECTOR_HOLD_EXISTING"
    SELECTOR_FORCE_ROTATE = "SELECTOR_FORCE_ROTATE"
    SELECTOR_TREND_OR_CASH = "SELECTOR_TREND_OR_CASH"
    SELECTOR_CONSERVATIVE_FALLBACK = "SELECTOR_CONSERVATIVE_FALLBACK"


@dataclass(frozen=True)
class Candle:
    """OHLC 단일 봉 데이터."""

    timestamp: str
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class SimulationConfig:
    """FD14 시뮬레이션 실행 파라미터(사전 고정값)."""

    initial_capital_krw: float = 1_000_000.0
    fee_rate: float = 0.0005
    slippage_rate: float = 0.0010
    switch_cooldown_bars: int = 6
    stop_loss_pct: float = 0.05
    bars_per_year: float = 2190.0  # H4 기준 (6봉/일 * 365일)
    eval_start_ts: str = "2021-01-01T00:00:00+00:00"
    eval_end_ts: str = "2024-12-31T23:59:59+00:00"
    warmup_bars: int = 180


@dataclass
class OpenPosition:
    """단일 자본/주문 소유자 계약 하의 단일 보유 포지션."""

    owner_strategy: str
    entry_index: int
    entry_timestamp: str
    entry_price: float
    quantity: float
    invested_krw: float
    entry_fee_krw: float
    entry_slippage_krw: float


@dataclass(frozen=True)
class TradeRecord:
    """완료된 왕복 거래 기록."""

    owner_strategy: str
    entry_timestamp: str
    exit_timestamp: str
    entry_price: float
    exit_price: float
    pnl_krw: float
    return_pct: float
    fee_krw: float
    slippage_krw: float
    exit_reason: str


@dataclass(frozen=True)
class YearlyMetric:
    """연도별 성과 및 최대 낙폭 요약."""

    year: int
    return_pct: float
    max_drawdown_pct: float
    bars: int


@dataclass
class SimulationResult:
    """단일 코인·단일 정책 시뮬레이션 결과 요약."""

    coin_pair: str
    policy: str
    fee_rate: float
    slippage_rate: float
    eval_bars: int
    initial_capital_krw: float
    final_equity_krw: float
    total_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float
    sharpe_annualized: float
    round_trip_trades: int
    win_rate_pct: float
    net_profit_factor: Optional[float]
    total_fee_krw: float
    total_slippage_krw: float
    total_execution_cost_krw: float
    regime_switches: int
    forced_rotations: int
    forced_rotation_cost_krw: float
    conflict_blocked_count: int
    unspecified_blocked_count: int
    cooldown_suppressed_count: int
    exposure_pct: float
    regime_bar_counts: Dict[str, int] = field(default_factory=dict)
    yearly_metrics: List[YearlyMetric] = field(default_factory=list)
    trades: List[TradeRecord] = field(default_factory=list)


def assert_dev_only_path(path: Path) -> None:
    """Holdout 봉인 데이터 오접근을 원천 차단한다."""

    lowered = path.name.lower()
    if "holdout" in lowered:
        raise ValueError(f"봉인된 Holdout 데이터 접근 금지: {path}")


def load_candles_gz(path: Path, *, allow_holdout: bool = False) -> List[Candle]:
    """로컬 gzip JSON 캔들 캐시를 시간순 Candle 리스트로 로드한다."""

    if not allow_holdout:
        assert_dev_only_path(path)
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        raw = json.load(fh)
    candles: List[Candle] = []
    for row in raw:
        ts = str(row["day"])
        o = float(row["opening_price"])
        h = float(row["high_price"])
        l = float(row["low_price"])
        c = float(row["trade_price"])
        if o <= 0.0 or h <= 0.0 or l <= 0.0 or c <= 0.0:
            continue
        candles.append(Candle(timestamp=ts, open=o, high=h, low=l, close=c))
    candles.sort(key=lambda item: item.timestamp)
    return candles


def _compute_ema_series(values: Sequence[float], period: int) -> List[Optional[float]]:
    """단순 선형 O(N) 인과적 EMA 시계열을 계산한다(미래 참조 0)."""

    out: List[Optional[float]] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    alpha = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(values)):
        prev = alpha * values[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def _compute_sma_series(values: Sequence[float], period: int) -> List[Optional[float]]:
    """단순 선형 O(N) 인과적 SMA 시계열을 계산한다(미래 참조 0)."""

    out: List[Optional[float]] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    running = sum(values[:period])
    out[period - 1] = running / period
    for i in range(period, len(values)):
        running += values[i] - values[i - period]
        out[i] = running / period
    return out


def _compute_rsi_series(closes: Sequence[float], period: int = 14) -> List[Optional[float]]:
    """Wilder 평활 인과적 RSI 시계열을 계산한다(미래 참조 0)."""

    out: List[Optional[float]] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        if diff >= 0.0:
            gains += diff
        else:
            losses -= diff
    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = 100.0 if avg_loss == 0.0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gain = diff if diff > 0.0 else 0.0
        loss = -diff if diff < 0.0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = 100.0 if avg_loss == 0.0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def _compute_atr_pct_series(candles: Sequence[Candle], period: int = 20) -> List[Optional[float]]:
    """종가 대비 인과적 ATR 비율(ATR / close)을 계산한다(미래 참조 0)."""

    out: List[Optional[float]] = [None] * len(candles)
    if len(candles) <= period:
        return out
    trs: List[float] = [0.0] * len(candles)
    for i in range(1, len(candles)):
        prev_c = candles[i - 1].close
        c = candles[i]
        trs[i] = max(c.high - c.low, abs(c.high - prev_c), abs(c.low - prev_c))
    running = sum(trs[1 : period + 1])
    out[period] = (running / period) / candles[period].close
    for i in range(period + 1, len(candles)):
        running += trs[i] - trs[i - period]
        out[i] = (running / period) / candles[i].close
    return out


@dataclass
class IndicatorCache:
    """인과적(<= t) 사전 계산 지표 묶음."""

    ema20: List[Optional[float]]
    ema60: List[Optional[float]]
    ema180: List[Optional[float]]
    sma20: List[Optional[float]]
    rsi14: List[Optional[float]]
    atr_pct20: List[Optional[float]]
    bb_lower20: List[Optional[float]]
    bb_mid20: List[Optional[float]]


def build_indicator_cache(candles: Sequence[Candle]) -> IndicatorCache:
    """전체 캔들 시계열에 대해 strictly causal(<= t) 지표만 계산한다."""

    closes = [c.close for c in candles]
    ema20 = _compute_ema_series(closes, 20)
    ema60 = _compute_ema_series(closes, 60)
    ema180 = _compute_ema_series(closes, 180)
    sma20 = _compute_sma_series(closes, 20)
    rsi14 = _compute_rsi_series(closes, 14)
    atr_pct20 = _compute_atr_pct_series(candles, 20)
    bb_lower20: List[Optional[float]] = [None] * len(closes)
    bb_mid20: List[Optional[float]] = list(sma20)
    for i in range(19, len(closes)):
        mean = sma20[i]
        if mean is None:
            continue
        var = sum((closes[j] - mean) ** 2 for j in range(i - 19, i + 1)) / 20.0
        bb_lower20[i] = mean - 2.0 * math.sqrt(var)
    return IndicatorCache(
        ema20=ema20,
        ema60=ema60,
        ema180=ema180,
        sma20=sma20,
        rsi14=rsi14,
        atr_pct20=atr_pct20,
        bb_lower20=bb_lower20,
        bb_mid20=bb_mid20,
    )


def classify_regime_at(candles: Sequence[Candle], cache: IndicatorCache, idx: int) -> Regime:
    """시점 idx의 확정 데이터(<= idx)만으로 시장 국면을 분류한다.

    규칙 (사전 고정, 사후 재분류 금지):
      1. 필수 지표(ema60, ema180, atr_pct20) 중 하나라도 None이거나 NaN이면 UNSPECIFIED.
      2. close < ema180 또는 atr_pct20 >= 0.045 이면 HIGH_VOL_BEAR (방어 국면).
      3. close >= ema180 이고 ema20 > ema60 이며 (ema20 - ema60) / ema60 >= 0.008 이면 TREND_UP.
      4. 그 외(장기 상승 레짐 내 저변동 횡보)는 RANGE_CALM.
    """

    if idx < 0 or idx >= len(candles):
        return Regime.UNSPECIFIED
    e20 = cache.ema20[idx]
    e60 = cache.ema60[idx]
    e180 = cache.ema180[idx]
    atr_pct = cache.atr_pct20[idx]
    close = candles[idx].close
    if e20 is None or e60 is None or e180 is None or atr_pct is None:
        return Regime.UNSPECIFIED
    if any(math.isnan(x) or math.isinf(x) for x in (e20, e60, e180, atr_pct, close)):
        return Regime.UNSPECIFIED
    if close < e180 or atr_pct >= 0.045:
        return Regime.HIGH_VOL_BEAR
    if e60 > 0.0 and e20 > e60 and ((e20 - e60) / e60) >= 0.008:
        return Regime.TREND_UP
    return Regime.RANGE_CALM


def evaluate_trend_signal(candles: Sequence[Candle], cache: IndicatorCache, idx: int) -> Signal:
    """추세 추종 전략(EMA20/EMA60 + EMA180 장기 추세 필터) 신호 평가."""

    e20 = cache.ema20[idx]
    e60 = cache.ema60[idx]
    e180 = cache.ema180[idx]
    close = candles[idx].close
    if e20 is None or e60 is None or e180 is None:
        return Signal.HOLD
    if close > e180 and e20 > e60 and close > e20:
        return Signal.BUY
    if e20 < e60 or close < e180:
        return Signal.SELL
    return Signal.HOLD


def evaluate_mr_signal(candles: Sequence[Candle], cache: IndicatorCache, idx: int) -> Signal:
    """평균회귀 전략(RSI14 + 볼린저 하단/중앙, 장기 하락 레짐 차단) 신호 평가."""

    rsi = cache.rsi14[idx]
    bb_low = cache.bb_lower20[idx]
    bb_mid = cache.bb_mid20[idx]
    e180 = cache.ema180[idx]
    close = candles[idx].close
    if rsi is None or bb_low is None or bb_mid is None or e180 is None:
        return Signal.HOLD
    if close >= e180 and rsi <= 35.0 and close <= bb_low * 1.005:
        return Signal.BUY
    if rsi >= 62.0 or close >= bb_mid or close < e180:
        return Signal.SELL
    return Signal.HOLD


def _target_strategy_for_regime(policy: SwitchPolicy, regime: Regime) -> Optional[str]:
    """정책과 현재 국면에 따라 신규 진입을 담당할 전략 키를 반환한다(None=현금 방어)."""

    if policy == SwitchPolicy.BASELINE_SINGLE_TREND:
        return "TREND"
    if policy == SwitchPolicy.BASELINE_SINGLE_MR:
        return "MR"
    if policy == SwitchPolicy.BASELINE_BUY_HOLD:
        return "BUY_HOLD"
    if policy == SwitchPolicy.SELECTOR_TREND_OR_CASH:
        return "TREND" if regime == Regime.TREND_UP else None
    if regime == Regime.TREND_UP:
        return "TREND"
    if regime == Regime.RANGE_CALM:
        return "MR"
    return None  # HIGH_VOL_BEAR 또는 UNSPECIFIED → 신규 진입 차단(현금 방어)


def _evaluate_named_strategy(
    strategy_name: Optional[str],
    candles: Sequence[Candle],
    cache: IndicatorCache,
    idx: int,
) -> Signal:
    """지정 전략 키에 대한 시점 idx 신호를 반환한다."""

    if strategy_name == "TREND":
        return evaluate_trend_signal(candles, cache, idx)
    if strategy_name == "MR":
        return evaluate_mr_signal(candles, cache, idx)
    if strategy_name == "BUY_HOLD":
        return Signal.BUY
    return Signal.HOLD


def _compute_mdd(equities: Sequence[float]) -> float:
    """평가 곡선 배열의 최대 낙폭(%)을 계산한다."""

    peak = 0.0
    mdd = 0.0
    for eq in equities:
        if eq > peak:
            peak = eq
        if peak > 0.0:
            dd = (peak - eq) / peak * 100.0
            if dd > mdd:
                mdd = dd
    return mdd


def _compute_sharpe(equities: Sequence[float], bars_per_year: float) -> float:
    """단순 봉 수익률 기반 연율화 샤프 비율을 계산한다."""

    if len(equities) < 3:
        return 0.0
    rets: List[float] = []
    for i in range(1, len(equities)):
        prev = equities[i - 1]
        if prev > 0.0:
            rets.append((equities[i] - prev) / prev)
    if len(rets) < 2:
        return 0.0
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    std = math.sqrt(var)
    if std <= 1e-12:
        return 0.0
    return (mean / std) * math.sqrt(bars_per_year)


def run_simulation(
    coin_pair: str,
    candles: Sequence[Candle],
    policy: SwitchPolicy,
    config: Optional[SimulationConfig] = None,
) -> SimulationResult:
    """단일 코인·단일 정책에 대해 lookahead-free 오프라인 시뮬레이션을 실행한다.

    체결 규칙:
      - 봉 t 종가 확정 후 국면 분류 및 신호 평가(오직 인덱스 <= t만 참조).
      - 주문 체결은 다음 봉 t+1의 시가(open)에서 수수료 + 슬리피지 반영 후 실행.
      - 손절(stop_loss_pct)은 보유 중 봉 t+1의 저가(low)가 손절가를 하회할 때
        min(open, stop_price)에 슬리피지·수수료를 적용해 체결(보수적 처리).
      - 단일 주문/자본 소유자 계약: 동시 보유 포지션은 항상 0 또는 1개.
    """

    cfg = config or SimulationConfig()
    if len(candles) < cfg.warmup_bars + 2:
        raise ValueError(f"캔들 수 부족: {len(candles)} < {cfg.warmup_bars + 2}")

    cache = build_indicator_cache(candles)

    cash_krw = cfg.initial_capital_krw
    pos: Optional[OpenPosition] = None
    trades: List[TradeRecord] = []

    active_strategy: Optional[str] = _target_strategy_for_regime(policy, Regime.UNSPECIFIED)
    last_switch_idx = -10_000
    regime_switches = 0
    forced_rotations = 0
    forced_rotation_cost_krw = 0.0
    conflict_blocked_count = 0
    unspecified_blocked_count = 0
    cooldown_suppressed_count = 0
    total_fee_krw = 0.0
    total_slippage_krw = 0.0

    eval_equities: List[float] = []
    eval_years: Dict[int, List[float]] = {}
    regime_counts: Dict[str, int] = {r.value: 0 for r in Regime}
    exposed_bars = 0

    def execute_buy(owner: str, exec_idx: int) -> None:
        nonlocal cash_krw, pos, total_fee_krw, total_slippage_krw
        assert pos is None, "단일 자본 소유자 위반: 중복 매수 시도"
        if cash_krw <= 0.0:
            return
        raw_open = candles[exec_idx].open
        fill_price = raw_open * (1.0 + cfg.slippage_rate)
        # cash_krw = qty * fill_price * (1 + fee_rate)
        notional = cash_krw / (1.0 + cfg.fee_rate)
        fee = cash_krw - notional
        qty = notional / fill_price
        slip_cost = qty * (fill_price - raw_open)
        invested = cash_krw
        cash_krw = 0.0
        total_fee_krw += fee
        total_slippage_krw += slip_cost
        pos = OpenPosition(
            owner_strategy=owner,
            entry_index=exec_idx,
            entry_timestamp=candles[exec_idx].timestamp,
            entry_price=fill_price,
            quantity=qty,
            invested_krw=invested,
            entry_fee_krw=fee,
            entry_slippage_krw=slip_cost,
        )

    def execute_sell(exec_idx: int, raw_price: float, reason: str) -> float:
        nonlocal cash_krw, pos, total_fee_krw, total_slippage_krw
        assert pos is not None
        fill_price = raw_price * (1.0 - cfg.slippage_rate)
        gross = pos.quantity * fill_price
        fee = gross * cfg.fee_rate
        net_proceeds = gross - fee
        slip_cost = pos.quantity * (raw_price - fill_price)
        total_fee_krw += fee
        total_slippage_krw += slip_cost
        pnl_krw = net_proceeds - pos.invested_krw
        ret_pct = (pnl_krw / pos.invested_krw * 100.0) if pos.invested_krw > 0.0 else 0.0
        trades.append(
            TradeRecord(
                owner_strategy=pos.owner_strategy,
                entry_timestamp=pos.entry_timestamp,
                exit_timestamp=candles[exec_idx].timestamp,
                entry_price=pos.entry_price,
                exit_price=fill_price,
                pnl_krw=pnl_krw,
                return_pct=ret_pct,
                fee_krw=pos.entry_fee_krw + fee,
                slippage_krw=pos.entry_slippage_krw + slip_cost,
                exit_reason=reason,
            )
        )
        cash_krw += net_proceeds
        pos = None
        return fee + slip_cost

    # 평가 루프: 시점 t 종가에서 결정 → t+1 시가에서 체결
    for t in range(cfg.warmup_bars, len(candles) - 1):
        ts = candles[t].timestamp
        if ts < cfg.eval_start_ts:
            continue
        if ts > cfg.eval_end_ts:
            break

        next_idx = t + 1
        next_candle = candles[next_idx]

        # 1) 시점 t 확정 종가 기준 국면 분류 (<= t)
        regime = classify_regime_at(candles, cache, t)
        regime_counts[regime.value] = regime_counts.get(regime.value, 0) + 1

        desired_strategy = _target_strategy_for_regime(policy, regime)

        # 2) 전략 선택기 전환 처리 (쿨다운 적용)
        is_selector = policy in (
            SwitchPolicy.SELECTOR_HOLD_EXISTING,
            SwitchPolicy.SELECTOR_FORCE_ROTATE,
            SwitchPolicy.SELECTOR_TREND_OR_CASH,
            SwitchPolicy.SELECTOR_CONSERVATIVE_FALLBACK,
        )
        if is_selector:
            if desired_strategy != active_strategy:
                # UNSPECIFIED / 방어 전환은 즉시 반영, 공격 전략 간 전환만 쿨다운 적용
                if desired_strategy is None or (t - last_switch_idx) >= cfg.switch_cooldown_bars:
                    active_strategy = desired_strategy
                    last_switch_idx = t
                    regime_switches += 1
                else:
                    cooldown_suppressed_count += 1
        else:
            active_strategy = desired_strategy

        # 3) t+1 시가(Open) 이벤트 먼저 실행 — 시점 t 확정 신호만 사용(미래 장중 저가 미참조)
        exited_at_open = False
        if pos is not None:
            if policy == SwitchPolicy.BASELINE_BUY_HOLD:
                pass
            elif policy == SwitchPolicy.SELECTOR_FORCE_ROTATE and active_strategy != pos.owner_strategy:
                # 강제 교체 정책: 기존 보유 즉시 시가 청산 후 전환 비용 별도 계상
                rot_cost = execute_sell(next_idx, next_candle.open, "FORCE_ROTATE")
                forced_rotations += 1
                forced_rotation_cost_krw += rot_cost
                exited_at_open = True
            else:
                # HOLD_EXISTING / TREND_OR_CASH / CONSERVATIVE_FALLBACK / 단일 전략:
                # 기존 보유는 소유 전략의 청산 신호로만 청산 (다른 전략의 중복 매수 충돌 차단)
                owner_sig = _evaluate_named_strategy(pos.owner_strategy, candles, cache, t)
                if owner_sig == Signal.SELL:
                    execute_sell(next_idx, next_candle.open, "STRATEGY_SIGNAL")
                    exited_at_open = True
                elif is_selector and active_strategy is not None and active_strategy != pos.owner_strategy:
                    alt_sig = _evaluate_named_strategy(active_strategy, candles, cache, t)
                    if alt_sig == Signal.BUY:
                        conflict_blocked_count += 1

        # 4) t+1 시가 신규 진입 평가 (시가 시점에 미보유인 경우; 단, FORCE_ROTATE 교체 시에만 동봉 시가 재진입 허용)
        if pos is None and (not exited_at_open or policy == SwitchPolicy.SELECTOR_FORCE_ROTATE):
            if is_selector and regime == Regime.UNSPECIFIED:
                unspecified_blocked_count += 1
            elif active_strategy is not None:
                sig = _evaluate_named_strategy(active_strategy, candles, cache, t)
                if sig == Signal.BUY:
                    execute_buy(active_strategy, next_idx)

        # 5) t+1 장중(Intraday) 손절 체크 — 시가 체결 이후 실행하므로 장중 손절 후 동봉 시가 재진입 원천 불가
        if pos is not None and policy != SwitchPolicy.BASELINE_BUY_HOLD and cfg.stop_loss_pct > 0.0:
            effective_sl = cfg.stop_loss_pct
            if policy == SwitchPolicy.SELECTOR_CONSERVATIVE_FALLBACK and regime in (
                Regime.HIGH_VOL_BEAR,
                Regime.UNSPECIFIED,
            ):
                effective_sl = min(cfg.stop_loss_pct, max(0.025, cfg.stop_loss_pct * 0.5))
            stop_price = pos.entry_price * (1.0 - effective_sl)
            if next_candle.low <= stop_price:
                exec_px = min(next_candle.open, stop_price)
                reason = "CONSERVATIVE_STOP_LOSS" if effective_sl < cfg.stop_loss_pct else "STOP_LOSS"
                execute_sell(next_idx, exec_px, reason)

        # 6) 시점 next_idx 종가 기준 평가자산 기록
        mark_equity = cash_krw + (pos.quantity * next_candle.close if pos is not None else 0.0)
        assert cash_krw >= -1e-6, f"현금 음수 불변식 위반: {cash_krw}"
        eval_equities.append(mark_equity)
        if pos is not None:
            exposed_bars += 1
        yr = int(next_candle.timestamp[:4])
        eval_years.setdefault(yr, []).append(mark_equity)

    eval_bars = len(eval_equities)
    final_equity = eval_equities[-1] if eval_equities else cfg.initial_capital_krw
    total_return_pct = (final_equity - cfg.initial_capital_krw) / cfg.initial_capital_krw * 100.0
    years_elapsed = eval_bars / cfg.bars_per_year if eval_bars > 0 else 0.0
    if years_elapsed > 0.0 and final_equity > 0.0:
        cagr_pct = ((final_equity / cfg.initial_capital_krw) ** (1.0 / years_elapsed) - 1.0) * 100.0
    else:
        cagr_pct = 0.0

    mdd_pct = _compute_mdd(eval_equities)
    sharpe = _compute_sharpe(eval_equities, cfg.bars_per_year)

    wins = [tr for tr in trades if tr.pnl_krw > 0.0]
    gross_win = sum(tr.pnl_krw for tr in trades if tr.pnl_krw > 0.0)
    gross_loss = abs(sum(tr.pnl_krw for tr in trades if tr.pnl_krw < 0.0))
    net_pf: Optional[float] = (gross_win / gross_loss) if gross_loss > 0.0 else None
    win_rate_pct = (len(wins) / len(trades) * 100.0) if trades else 0.0

    yearly_metrics: List[YearlyMetric] = []
    prev_yr_end = cfg.initial_capital_krw
    for yr in sorted(eval_years.keys()):
        series = eval_years[yr]
        yr_ret = ((series[-1] - prev_yr_end) / prev_yr_end * 100.0) if prev_yr_end > 0.0 else 0.0
        yr_mdd = _compute_mdd([prev_yr_end] + series)
        yearly_metrics.append(YearlyMetric(year=yr, return_pct=round(yr_ret, 2), max_drawdown_pct=round(yr_mdd, 2), bars=len(series)))
        prev_yr_end = series[-1]

    return SimulationResult(
        coin_pair=coin_pair,
        policy=policy.value,
        fee_rate=cfg.fee_rate,
        slippage_rate=cfg.slippage_rate,
        eval_bars=eval_bars,
        initial_capital_krw=cfg.initial_capital_krw,
        final_equity_krw=round(final_equity, 2),
        total_return_pct=round(total_return_pct, 2),
        cagr_pct=round(cagr_pct, 2),
        max_drawdown_pct=round(mdd_pct, 2),
        sharpe_annualized=round(sharpe, 3),
        round_trip_trades=len(trades),
        win_rate_pct=round(win_rate_pct, 1),
        net_profit_factor=round(net_pf, 3) if net_pf is not None else None,
        total_fee_krw=round(total_fee_krw, 2),
        total_slippage_krw=round(total_slippage_krw, 2),
        total_execution_cost_krw=round(total_fee_krw + total_slippage_krw, 2),
        regime_switches=regime_switches,
        forced_rotations=forced_rotations,
        forced_rotation_cost_krw=round(forced_rotation_cost_krw, 2),
        conflict_blocked_count=conflict_blocked_count,
        unspecified_blocked_count=unspecified_blocked_count,
        cooldown_suppressed_count=cooldown_suppressed_count,
        exposure_pct=round((exposed_bars / eval_bars * 100.0) if eval_bars > 0 else 0.0, 1),
        regime_bar_counts=regime_counts,
        yearly_metrics=yearly_metrics,
        trades=trades,
    )
