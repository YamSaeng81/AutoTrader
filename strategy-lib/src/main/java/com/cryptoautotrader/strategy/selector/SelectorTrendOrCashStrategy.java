package com.cryptoautotrader.strategy.selector;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;

import java.math.BigDecimal;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;

/**
 * FD14 Gate 2 — 전략 선택형 국면 게이트 프로토타입 ({@code SELECTOR_TREND_OR_CASH}, PAPER 전용).
 *
 * <p>설계서({@code docs/FD14_STRATEGY_SELECTOR_DESIGN_20261221.md} §2~§6) 및 오프라인
 * Python 시뮬레이터({@code scripts/fd14_selector_study/simulator.py})의
 * {@code SELECTOR_TREND_OR_CASH} 정책과 수식·국면 분류·6봉 전환 쿨다운·청산 규약이 1:1로 일치한다.
 * 봉인 Holdout(2025~2026) 1회 개방 검증을 {@code PASS_HOLDOUT} 으로 통과해
 * Gate 2(PAPER 전용 격리 프로토타입, {@code LiveReadiness.BLOCKED}) 착수 자격을 얻었다.</p>
 *
 * <h3>핵심 계약 (룩어헤드 0건, FORCE_ROTATE 원천 금지, 재기동 무손실 쿨다운)</h3>
 * <ul>
 *   <li><b>타임프레임:</b> {@code H4} 전용, 최소 닫힌 관측 봉 180개(EMA180 시드 최소 요건).</li>
 *   <li><b>사전 고정 국면 분류({@link #classifyRegime(double, Indicators)}):</b>
 *       <ol>
 *         <li>{@code UNSPECIFIED}: EMA20/EMA60/EMA180/ATR20% 중 미계산·NaN·Inf·0이하 종가 → 신규 진입 차단(CASH).</li>
 *         <li>{@code HIGH_VOL_BEAR}: {@code close < EMA180} 또는 {@code ATR20 / close >= 0.045} → 신규 진입 차단(CASH).</li>
 *         <li>{@code TREND_UP}: {@code close >= EMA180 && EMA20 > EMA60 && (EMA20 - EMA60) / EMA60 >= 0.008} → 추세 전략({@code TREND}) 목표.</li>
 *         <li>{@code RANGE_CALM}: 그 외(장기 상승 레짐 내 저변동 횡보) → 현금 방어(CASH).</li>
 *       </ol>
 *   </li>
 *   <li><b>6봉 전환 쿨다운({@value #SWITCH_COOLDOWN_BARS}봉, {@code simulator.py:69,553-561} 1:1 동일):</b>
 *       방어/현금({@code CASH}) 전환은 쿨다운 없이 즉시 반영하며, {@code CASH → TREND} 복귀는
 *       직전 전환으로부터 최소 6봉({@code t - lastSwitchIdx >= 6}) 경과 전까지 억제한다.
 *       쿨다운 상태는 닫힌 캔들 시계열({@code <= t})에서 결정론적으로 재구성되므로 별도 DB 컬럼이 필요 없고
 *       서버 재기동 시에도 상태 유실이 발생하지 않는다.</li>
 *   <li><b>기존 보유 처리({@code HOLD_EXISTING}):</b> 국면이 {@code RANGE_CALM} 또는
 *       고변동 {@code HIGH_VOL_BEAR} 로 전환되었다는 이유만으로 강제 시장가 청산({@code FORCE_ROTATE})하지 않는다.
 *       오직 소유 추세 전략의 정상 청산 조건({@code EMA20 < EMA60 || close < EMA180})에서만 {@code SELL} 을 반환한다.</li>
 * </ul>
 */
public class SelectorTrendOrCashStrategy implements Strategy {

    public static final String NAME = "SELECTOR_TREND_OR_CASH";

    public static final int EMA_SHORT_PERIOD = 20;
    public static final int EMA_MID_PERIOD = 60;
    public static final int EMA_LONG_PERIOD = 180;
    public static final int ATR_PERIOD = 20;
    public static final int MIN_CANDLE_COUNT = EMA_LONG_PERIOD;
    /** 공격 전략 복귀 최소 전환 쿨다운 (H4 6봉 = 24시간) — {@code simulator.py::SimulationConfig.switch_cooldown_bars} 동일. */
    public static final int SWITCH_COOLDOWN_BARS = 6;

    /** 방어 국면 전환 ATR 비율 임계 (4.5%) — {@code simulator.py} 동일. */
    public static final double HIGH_VOL_ATR_PCT_THRESHOLD = 0.045;
    /** 상승 추세 확인 EMA20/EMA60 괴리 임계 (0.8%) — {@code simulator.py} 동일. */
    public static final double TREND_SPREAD_THRESHOLD = 0.008;

    private static final String STRATEGY_TREND = "TREND";
    private static final String STRATEGY_CASH = "CASH";

    /** 시점 t 확정 종가(<= t)만으로 판정하는 시장 국면. */
    public enum Regime {
        TREND_UP,
        RANGE_CALM,
        HIGH_VOL_BEAR,
        UNSPECIFIED
    }

    /** 특정 닫힌 봉 시점의 인과적 확정 지표 묶음. */
    public record Indicators(
            double ema20,
            double ema60,
            double ema180,
            double atrPct20
    ) {
    }

    /** 마지막 닫힌 봉 시점의 국면·쿨다운 반영 선택 상태 ({@code simulator.py:553-561} 결정론적 재구성 결과). */
    public record SelectorState(
            Regime regime,
            String desiredStrategy,
            String activeStrategy,
            int cooldownRemaining,
            boolean cooldownSuppressed,
            Indicators indicators
    ) {
    }

    @Override
    public String getName() {
        return NAME;
    }

    @Override
    public int getMinimumCandleCount() {
        return MIN_CANDLE_COUNT;
    }

    /**
     * 닫힌 캔들 시퀀스(시간 오름차순)의 마지막 봉 시점 인과적 지표를 계산한다.
     * Python {@code simulator.py} 의 {@code _compute_ema_series} · {@code _compute_atr_pct_series} 와 1:1 일치한다.
     */
    public static Optional<Indicators> calculateLatestIndicators(List<Candle> candles) {
        return resolveLatestState(candles).map(SelectorState::indicators);
    }

    /**
     * 닫힌 캔들 시퀀스 전체를 인과적으로 순회해 마지막 봉 시점의 국면·6봉 쿨다운 적용 활성 전략을 재구성한다.
     *
     * <p>{@code simulator.py:553-561} 과 동일하게 방어 전환({@code desired == CASH})은 즉시 반영하고,
     * {@code CASH -> TREND} 전환은 직전 전환으로부터 {@value #SWITCH_COOLDOWN_BARS}봉 이상 경과해야 허용한다.</p>
     *
     * @param candles 시간 오름차순 닫힌 캔들 목록
     * @return 180봉 이상이며 모든 값이 유효하면 마지막 봉의 {@link SelectorState}, 아니면 {@link Optional#empty()}
     */
    public static Optional<SelectorState> resolveLatestState(List<Candle> candles) {
        if (candles == null || candles.size() < MIN_CANDLE_COUNT) {
            return Optional.empty();
        }
        int n = candles.size();
        double[] closes = new double[n];
        double[] highs = new double[n];
        double[] lows = new double[n];
        for (int i = 0; i < n; i++) {
            Candle c = candles.get(i);
            if (c == null || c.getClose() == null || c.getHigh() == null || c.getLow() == null) {
                return Optional.empty();
            }
            double close = c.getClose().doubleValue();
            double high = c.getHigh().doubleValue();
            double low = c.getLow().doubleValue();
            if (!Double.isFinite(close) || close <= 0.0 || !Double.isFinite(high) || !Double.isFinite(low)) {
                return Optional.empty();
            }
            closes[i] = close;
            highs[i] = high;
            lows[i] = low;
        }

        double[] ema20 = computeEmaSeries(closes, EMA_SHORT_PERIOD);
        double[] ema60 = computeEmaSeries(closes, EMA_MID_PERIOD);
        double[] ema180 = computeEmaSeries(closes, EMA_LONG_PERIOD);
        double[] atrPct20 = computeAtrPctSeries(closes, highs, lows, ATR_PERIOD);

        // simulator.py: range(cfg.warmup_bars=180, len) 와 동일 경계 (정확히 180봉일 때만 인덱스 179 단일 평가)
        int startIdx = (n > EMA_LONG_PERIOD) ? EMA_LONG_PERIOD : (EMA_LONG_PERIOD - 1);
        String activeStrategy = null; // null == CASH
        int lastSwitchIdx = -10_000;

        Regime lastRegime = Regime.UNSPECIFIED;
        String lastDesired = null;
        boolean lastCooldownSuppressed = false;
        int lastCooldownRemaining = 0;
        Indicators lastIndicators = null;

        for (int t = startIdx; t < n; t++) {
            Indicators ind = new Indicators(ema20[t], ema60[t], ema180[t], atrPct20[t]);
            Regime regime = classifyRegime(closes[t], ind);
            String desired = (regime == Regime.TREND_UP) ? STRATEGY_TREND : null;
            boolean suppressed = false;
            int remaining = 0;

            if (!Objects.equals(desired, activeStrategy)) {
                // 방어(CASH) 전환은 쿨다운 없이 즉시 반영, TREND 복귀만 6봉 쿨다운 적용
                if (desired == null || (t - lastSwitchIdx) >= SWITCH_COOLDOWN_BARS) {
                    activeStrategy = desired;
                    lastSwitchIdx = t;
                } else {
                    suppressed = true;
                    remaining = SWITCH_COOLDOWN_BARS - (t - lastSwitchIdx);
                }
            }

            if (t == n - 1) {
                lastRegime = regime;
                lastDesired = desired;
                lastCooldownSuppressed = suppressed;
                lastCooldownRemaining = remaining;
                lastIndicators = ind;
            }
        }

        if (lastIndicators == null
                || !Double.isFinite(lastIndicators.ema20())
                || !Double.isFinite(lastIndicators.ema60())
                || !Double.isFinite(lastIndicators.ema180())
                || !Double.isFinite(lastIndicators.atrPct20())) {
            return Optional.empty();
        }

        return Optional.of(new SelectorState(
                lastRegime,
                lastDesired != null ? lastDesired : STRATEGY_CASH,
                activeStrategy != null ? activeStrategy : STRATEGY_CASH,
                lastCooldownRemaining,
                lastCooldownSuppressed,
                lastIndicators));
    }

    /** 인과적 O(N) EMA 시계열을 계산한다 (첫 {@code period}봉 SMA 시드, 이전 인덱스는 NaN). */
    static double[] computeEmaSeries(double[] values, int period) {
        int n = values.length;
        double[] out = new double[n];
        for (int i = 0; i < Math.min(period - 1, n); i++) {
            out[i] = Double.NaN;
        }
        if (period <= 0 || n < period) {
            return out;
        }
        double sum = 0.0;
        for (int i = 0; i < period; i++) {
            sum += values[i];
        }
        double prev = sum / period;
        out[period - 1] = prev;
        double alpha = 2.0 / (period + 1.0);
        for (int i = period; i < n; i++) {
            prev = alpha * values[i] + (1.0 - alpha) * prev;
            out[i] = prev;
        }
        return out;
    }

    /** 인과적 O(N) ATR/close 시계열을 계산한다 ({@code simulator.py::_compute_atr_pct_series} 1:1 동일). */
    static double[] computeAtrPctSeries(double[] closes, double[] highs, double[] lows, int period) {
        int n = closes.length;
        double[] out = new double[n];
        for (int i = 0; i < Math.min(period, n); i++) {
            out[i] = Double.NaN;
        }
        if (period <= 0 || n <= period) {
            return out;
        }
        double[] tr = new double[n];
        for (int i = 1; i < n; i++) {
            double prevClose = closes[i - 1];
            tr[i] = Math.max(highs[i] - lows[i],
                    Math.max(Math.abs(highs[i] - prevClose), Math.abs(lows[i] - prevClose)));
        }
        double running = 0.0;
        for (int i = 1; i <= period; i++) {
            running += tr[i];
        }
        out[period] = (running / period) / closes[period];
        for (int i = period + 1; i < n; i++) {
            running += tr[i] - tr[i - period];
            out[i] = (running / period) / closes[i];
        }
        return out;
    }

    /**
     * 확정 지표만으로 시점 t 의 시장 국면을 분류한다 ({@code simulator.py::classify_regime_at} 1:1 동일).
     */
    public static Regime classifyRegime(double close, Indicators indicators) {
        if (indicators == null || !Double.isFinite(close) || close <= 0.0) {
            return Regime.UNSPECIFIED;
        }
        double e20 = indicators.ema20();
        double e60 = indicators.ema60();
        double e180 = indicators.ema180();
        double atrPct = indicators.atrPct20();
        if (!Double.isFinite(e20) || !Double.isFinite(e60)
                || !Double.isFinite(e180) || !Double.isFinite(atrPct)) {
            return Regime.UNSPECIFIED;
        }
        if (close < e180 || atrPct >= HIGH_VOL_ATR_PCT_THRESHOLD) {
            return Regime.HIGH_VOL_BEAR;
        }
        if (e60 > 0.0 && e20 > e60 && ((e20 - e60) / e60) >= TREND_SPREAD_THRESHOLD) {
            return Regime.TREND_UP;
        }
        return Regime.RANGE_CALM;
    }

    @Override
    public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
        Map<String, Object> safeParams = params != null ? params : Map.of();
        Object tf = safeParams.get("timeframe");
        if (tf != null && !"H4".equalsIgnoreCase(String.valueOf(tf))) {
            return StrategySignal.hold("FD14 H4 전용 프로토타입: timeframe=" + tf);
        }

        Optional<SelectorState> opt = resolveLatestState(candles);
        if (opt.isEmpty()) {
            return StrategySignal.hold("[FD14 regime=UNSPECIFIED selected=CASH cooldownRemaining=0] 데이터 부족(최소 180봉)");
        }

        SelectorState state = opt.get();
        Indicators ind = state.indicators();
        double close = candles.get(candles.size() - 1).getClose().doubleValue();

        String meta = String.format(
                Locale.US,
                "[FD14 regime=%s selected=%s desired=%s cooldownRemaining=%d close=%.2f ema20=%.2f ema60=%.2f ema180=%.2f atrPct=%.4f]",
                state.regime().name(),
                state.activeStrategy(),
                state.desiredStrategy(),
                state.cooldownRemaining(),
                close,
                ind.ema20(),
                ind.ema60(),
                ind.ema180(),
                ind.atrPct20());

        if (state.regime() == Regime.UNSPECIFIED) {
            return StrategySignal.hold(meta + " 판정 불가 국면 — 신규 진입 차단(CASH)");
        }

        // 소유 추세 전략(TREND)의 정상 추세 이탈 청산 신호 (HOLD_EXISTING: 국면 변경·쿨다운과 무관하게 강제 청산 금지)
        if (ind.ema20() < ind.ema60() || close < ind.ema180()) {
            return StrategySignal.sell(BigDecimal.valueOf(80), meta + " TREND 정상 청산(EMA20<EMA60 또는 종가<EMA180)");
        }

        // 6봉 전환 쿨다운 억제 중 조기 TREND 복귀 차단 (simulator.py:553-561 1:1 동일)
        if (state.cooldownSuppressed()) {
            return StrategySignal.hold(meta + " 6봉 전환 쿨다운 억제 — 조기 TREND 복귀 차단(CASH 유지)");
        }

        // 활성 전략이 TREND 일 때만 신규 추세 진입(BUY) 허용
        if (STRATEGY_TREND.equals(state.activeStrategy())
                && close > ind.ema180()
                && ind.ema20() > ind.ema60()
                && close > ind.ema20()) {
            return StrategySignal.buy(BigDecimal.valueOf(80), meta + " TREND_UP 국면 추세 진입(close>EMA20>EMA60, >=EMA180)");
        }

        return StrategySignal.hold(meta + " 신규 진입 보류(현금 방어 또는 추세 확인 대기)");
    }
}
