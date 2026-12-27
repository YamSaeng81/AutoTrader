package com.cryptoautotrader.strategy.selector;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;

import java.math.BigDecimal;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;

/**
 * FD14 Gate 2 — 전략 선택형 국면 게이트 프로토타입 ({@code SELECTOR_TREND_OR_CASH}, PAPER 전용).
 *
 * <p>설계서({@code docs/FD14_STRATEGY_SELECTOR_DESIGN_20261221.md} §2~§6) 및 오프라인
 * Python 시뮬레이터({@code scripts/fd14_selector_study/simulator.py})의
 * {@code SELECTOR_TREND_OR_CASH} 정책과 수식·국면 분류·청산 규약이 1:1로 일치한다.
 * 봉인 Holdout(2025~2026) 1회 개방 검증을 {@code PASS_HOLDOUT} 으로 통과해
 * Gate 2(PAPER 전용 격리 프로토타입, {@code LiveReadiness.BLOCKED}) 착수 자격을 얻었다.</p>
 *
 * <h3>핵심 계약 (룩어헤드 0건, FORCE_ROTATE 원천 금지)</h3>
 * <ul>
 *   <li><b>타임프레임:</b> {@code H4} 전용, 최소 닫힌 관측 봉 180개(EMA180 시드 최소 요건).</li>
 *   <li><b>사전 고정 국면 분류({@link #classifyRegime(double, Indicators)}):</b>
 *       <ol>
 *         <li>{@code UNSPECIFIED}: EMA20/EMA60/EMA180/ATR20% 중 미계산·NaN·Inf·0이하 종가 → 신규 진입 차단(CASH).</li>
 *         <li>{@code HIGH_VOL_BEAR}: {@code close < EMA180} 또는 {@code ATR20 / close >= 0.045} → 신규 진입 차단(CASH).</li>
 *         <li>{@code TREND_UP}: {@code close >= EMA180 && EMA20 > EMA60 && (EMA20 - EMA60) / EMA60 >= 0.008} → 추세 전략({@code TREND}) 진입 허용.</li>
 *         <li>{@code RANGE_CALM}: 그 외(장기 상승 레짐 내 저변동 횡보) → 현금 방어(신규 진입 차단).</li>
 *       </ol>
 *   </li>
 *   <li><b>신규 진입({@code BUY}):</b> {@code regime == TREND_UP} 이고
 *       {@code close > EMA180 && EMA20 > EMA60 && close > EMA20} 일 때만 생성한다.</li>
 *   <li><b>기존 보유 처리({@code HOLD_EXISTING}):</b> 국면이 {@code RANGE_CALM} 또는
 *       고변동 {@code HIGH_VOL_BEAR} 로 전환되었다는 이유만으로 강제 시장가 청산({@code FORCE_ROTATE})하지 않는다.
 *       오직 소유 추세 전략의 정상 청산 조건({@code EMA20 < EMA60 || close < EMA180})에서만 {@code SELL} 을 반환하며,
 *       그 외 보유 손절 보호는 세션의 기존 {@code ExitRuleChecker} 에 맡긴다.</li>
 * </ul>
 */
public class SelectorTrendOrCashStrategy implements Strategy {

    public static final String NAME = "SELECTOR_TREND_OR_CASH";

    public static final int EMA_SHORT_PERIOD = 20;
    public static final int EMA_MID_PERIOD = 60;
    public static final int EMA_LONG_PERIOD = 180;
    public static final int ATR_PERIOD = 20;
    public static final int MIN_CANDLE_COUNT = EMA_LONG_PERIOD;

    /** 방어 국면 전환 ATR 비율 임계 (4.5%) — {@code simulator.py} 동일. */
    public static final double HIGH_VOL_ATR_PCT_THRESHOLD = 0.045;
    /** 상승 추세 확인 EMA20/EMA60 괴리 임계 (0.8%) — {@code simulator.py} 동일. */
    public static final double TREND_SPREAD_THRESHOLD = 0.008;

    /** 시점 t 확정 종가(<= t)만으로 판정하는 시장 국면. */
    public enum Regime {
        TREND_UP,
        RANGE_CALM,
        HIGH_VOL_BEAR,
        UNSPECIFIED
    }

    /** 마지막 닫힌 봉 시점의 인과적 확정 지표 묶음. */
    public record Indicators(
            double ema20,
            double ema60,
            double ema180,
            double atrPct20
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
     * Python {@code simulator.py} 의 {@code _compute_ema_series} · {@code _compute_atr_pct_series} 와
     * 수식(첫 period SMA 시드 후 표준 재귀 {@code 2/(period+1)}, 단순평균 True Range / close)이 1:1 일치한다.
     *
     * @param candles 시간 오름차순 닫힌 캔들 목록
     * @return 180봉 이상이며 모든 값이 유효하면 확정 지표, 아니면 {@link Optional#empty()}
     */
    public static Optional<Indicators> calculateLatestIndicators(List<Candle> candles) {
        if (candles == null || candles.size() < MIN_CANDLE_COUNT) {
            return Optional.empty();
        }
        int n = candles.size();
        double[] closes = new double[n];
        for (int i = 0; i < n; i++) {
            Candle c = candles.get(i);
            if (c == null || c.getClose() == null || c.getHigh() == null || c.getLow() == null) {
                return Optional.empty();
            }
            double close = c.getClose().doubleValue();
            if (!Double.isFinite(close) || close <= 0.0) {
                return Optional.empty();
            }
            closes[i] = close;
        }

        double ema20 = computeLastEma(closes, EMA_SHORT_PERIOD);
        double ema60 = computeLastEma(closes, EMA_MID_PERIOD);
        double ema180 = computeLastEma(closes, EMA_LONG_PERIOD);

        // ATR20 / close (마지막 봉 기준 최근 20개 True Range 평균 / 마지막 종가)
        int last = n - 1;
        double trSum = 0.0;
        for (int i = last - ATR_PERIOD + 1; i <= last; i++) {
            Candle cur = candles.get(i);
            double prevClose = closes[i - 1];
            double high = cur.getHigh().doubleValue();
            double low = cur.getLow().doubleValue();
            if (!Double.isFinite(high) || !Double.isFinite(low)) {
                return Optional.empty();
            }
            double tr = Math.max(high - low, Math.max(Math.abs(high - prevClose), Math.abs(low - prevClose)));
            trSum += tr;
        }
        double atrPct20 = (trSum / ATR_PERIOD) / closes[last];

        if (!Double.isFinite(ema20) || !Double.isFinite(ema60)
                || !Double.isFinite(ema180) || !Double.isFinite(atrPct20)) {
            return Optional.empty();
        }
        return Optional.of(new Indicators(ema20, ema60, ema180, atrPct20));
    }

    /** 첫 {@code period} 봉 단순평균 시드 후 표준 EMA 재귀 계산의 마지막 값을 반환한다. */
    static double computeLastEma(double[] values, int period) {
        double sum = 0.0;
        for (int i = 0; i < period; i++) {
            sum += values[i];
        }
        double prev = sum / period;
        double alpha = 2.0 / (period + 1.0);
        for (int i = period; i < values.length; i++) {
            prev = alpha * values[i] + (1.0 - alpha) * prev;
        }
        return prev;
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

        Optional<Indicators> opt = calculateLatestIndicators(candles);
        if (opt.isEmpty()) {
            return StrategySignal.hold("[FD14 regime=UNSPECIFIED selected=CASH] 데이터 부족(최소 180봉)");
        }

        Indicators ind = opt.get();
        double close = candles.get(candles.size() - 1).getClose().doubleValue();
        Regime regime = classifyRegime(close, ind);
        String selected = (regime == Regime.TREND_UP) ? "TREND" : "CASH";

        String meta = String.format(
                Locale.US,
                "[FD14 regime=%s selected=%s close=%.2f ema20=%.2f ema60=%.2f ema180=%.2f atrPct=%.4f]",
                regime.name(), selected, close, ind.ema20(), ind.ema60(), ind.ema180(), ind.atrPct20());

        if (regime == Regime.UNSPECIFIED) {
            return StrategySignal.hold(meta + " 판정 불가 국면 — 신규 진입 차단(CASH)");
        }

        // 소유 추세 전략(TREND)의 정상 추세 이탈 청산 신호 (HOLD_EXISTING: 국면 변경만으로 강제 청산하지 않음)
        if (ind.ema20() < ind.ema60() || close < ind.ema180()) {
            return StrategySignal.sell(BigDecimal.valueOf(80), meta + " TREND 정상 청산(EMA20<EMA60 또는 종가<EMA180)");
        }

        // TREND_UP 국면에서만 신규 추세 진입(BUY) 허용 — RANGE_CALM·HIGH_VOL_BEAR 는 현금 방어(HOLD)
        if (regime == Regime.TREND_UP && close > ind.ema180() && ind.ema20() > ind.ema60() && close > ind.ema20()) {
            return StrategySignal.buy(BigDecimal.valueOf(80), meta + " TREND_UP 국면 추세 진입(close>EMA20>EMA60, >=EMA180)");
        }

        return StrategySignal.hold(meta + " 신규 진입 보류(현금 방어 또는 추세 확인 대기)");
    }
}
