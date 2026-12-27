package com.cryptoautotrader.strategy.selector;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.strategy.selector.SelectorTrendOrCashStrategy.Indicators;
import com.cryptoautotrader.strategy.selector.SelectorTrendOrCashStrategy.Regime;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

/**
 * FD14 Gate 2 {@link SelectorTrendOrCashStrategy} 단위·계약 회귀 테스트.
 *
 * <p>오프라인 Python 시뮬레이터({@code scripts/fd14_selector_study/simulator.py})의
 * 국면 분류·신규 진입·HOLD_EXISTING(강제 교체 금지)·UNSPECIFIED 폴백·룩어헤드 차단을 고정한다.</p>
 */
class SelectorTrendOrCashStrategyTest {

    private final SelectorTrendOrCashStrategy strategy = new SelectorTrendOrCashStrategy();

    private static List<Candle> buildSeries(double[] closes, double halfRangeRatio) {
        List<Candle> out = new ArrayList<>(closes.length);
        Instant base = Instant.parse("2025-01-01T00:00:00Z");
        for (int i = 0; i < closes.length; i++) {
            double c = closes[i];
            BigDecimal close = BigDecimal.valueOf(c).setScale(4, RoundingMode.HALF_UP);
            BigDecimal high = BigDecimal.valueOf(c * (1.0 + halfRangeRatio)).setScale(4, RoundingMode.HALF_UP);
            BigDecimal low = BigDecimal.valueOf(c * (1.0 - halfRangeRatio)).setScale(4, RoundingMode.HALF_UP);
            out.add(Candle.builder()
                    .time(base.plus(4L * i, ChronoUnit.HOURS))
                    .open(close)
                    .high(high)
                    .low(low)
                    .close(close)
                    .volume(BigDecimal.TEN)
                    .build());
        }
        return out;
    }

    @Test
    @DisplayName("StrategyRegistry 에 SELECTOR_TREND_OR_CASH 가 등록되어 있다")
    void registeredInStrategyRegistry() {
        assertThat(StrategyRegistry.get(SelectorTrendOrCashStrategy.NAME))
                .isInstanceOf(SelectorTrendOrCashStrategy.class);
        assertThat(strategy.getMinimumCandleCount()).isEqualTo(180);
    }

    @Test
    @DisplayName("180봉 미만이면 UNSPECIFIED 국면으로 판정해 신규 진입을 100% 차단(HOLD)한다")
    void insufficientCandlesReturnHoldUnspecified() {
        double[] closes = new double[179];
        for (int i = 0; i < closes.length; i++) {
            closes[i] = 1000.0 + i * 2.0;
        }
        StrategySignal sig = strategy.evaluate(buildSeries(closes, 0.005), Map.of("timeframe", "H4"));
        assertThat(sig.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(sig.getReason()).contains("UNSPECIFIED");
    }

    @Test
    @DisplayName("H4 외 타임프레임(H1·M15)은 즉시 HOLD 로 차단한다")
    void nonH4TimeframeIsBlocked() {
        double[] closes = new double[220];
        for (int i = 0; i < closes.length; i++) {
            closes[i] = 1000.0 + i * 5.0;
        }
        List<Candle> candles = buildSeries(closes, 0.005);
        assertThat(strategy.evaluate(candles, Map.of("timeframe", "H1")).getAction())
                .isEqualTo(StrategySignal.Action.HOLD);
        assertThat(strategy.evaluate(candles, Map.of("timeframe", "M15")).getAction())
                .isEqualTo(StrategySignal.Action.HOLD);
    }

    @Test
    @DisplayName("TREND_UP 상승 추세(close>EMA20>EMA60, 괴리>=0.8%, ATR<4.5%)에서 BUY 를 생성한다")
    void trendUpGeneratesBuy() {
        double[] closes = new double[220];
        for (int i = 0; i < 160; i++) {
            closes[i] = 1000.0;
        }
        for (int i = 160; i < 220; i++) {
            closes[i] = 1000.0 + (i - 159) * 6.0;
        }
        List<Candle> candles = buildSeries(closes, 0.005);
        Indicators ind = SelectorTrendOrCashStrategy.calculateLatestIndicators(candles).orElseThrow();
        double lastClose = closes[closes.length - 1];

        assertThat(SelectorTrendOrCashStrategy.classifyRegime(lastClose, ind)).isEqualTo(Regime.TREND_UP);
        StrategySignal sig = strategy.evaluate(candles, Map.of("timeframe", "H4"));
        assertThat(sig.getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(sig.getReason()).contains("regime=TREND_UP").contains("selected=TREND");
    }

    @Test
    @DisplayName("RANGE_CALM 국면(상승 레짐 내 저변동 횡보)은 신규 BUY 를 차단하고 강제 SELL 도 하지 않는다(HOLD_EXISTING)")
    void rangeCalmBlocksBuyWithoutForcedSell() {
        // 190봉 완만한 횡보로 close >= EMA180, EMA20 >= EMA60 이지만 괴리 < 0.8% 구성
        double[] closes = new double[220];
        for (int i = 0; i < 200; i++) {
            closes[i] = 1000.0;
        }
        for (int i = 200; i < 220; i++) {
            closes[i] = 1004.0;
        }
        List<Candle> candles = buildSeries(closes, 0.003);
        Indicators ind = SelectorTrendOrCashStrategy.calculateLatestIndicators(candles).orElseThrow();
        double lastClose = closes[closes.length - 1];

        assertThat(SelectorTrendOrCashStrategy.classifyRegime(lastClose, ind)).isEqualTo(Regime.RANGE_CALM);
        StrategySignal sig = strategy.evaluate(candles, Map.of("timeframe", "H4"));
        assertThat(sig.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(sig.getReason()).contains("regime=RANGE_CALM").contains("selected=CASH");
    }

    @Test
    @DisplayName("고변동 HIGH_VOL_BEAR(ATR20%>=4.5%, 추세 미이탈)는 신규 BUY 를 차단하되 강제 교체 SELL 을 내지 않는다(HOLD_EXISTING)")
    void highVolAboveTrendBlocksBuyWithoutForceRotate() {
        double[] closes = new double[220];
        for (int i = 0; i < 160; i++) {
            closes[i] = 1000.0;
        }
        for (int i = 160; i < 220; i++) {
            closes[i] = 1000.0 + (i - 159) * 5.0;
        }
        // halfRangeRatio=0.03 -> high-low = 6% -> atrPct20 >= 0.045
        List<Candle> candles = buildSeries(closes, 0.03);
        Indicators ind = SelectorTrendOrCashStrategy.calculateLatestIndicators(candles).orElseThrow();
        double lastClose = closes[closes.length - 1];

        assertThat(ind.atrPct20()).isGreaterThanOrEqualTo(SelectorTrendOrCashStrategy.HIGH_VOL_ATR_PCT_THRESHOLD);
        assertThat(SelectorTrendOrCashStrategy.classifyRegime(lastClose, ind)).isEqualTo(Regime.HIGH_VOL_BEAR);
        StrategySignal sig = strategy.evaluate(candles, Map.of("timeframe", "H4"));
        assertThat(sig.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(sig.getReason()).contains("regime=HIGH_VOL_BEAR").contains("selected=CASH");
    }

    @Test
    @DisplayName("추세 이탈(close < EMA180 또는 EMA20 < EMA60) 시 소유 추세 전략의 정상 청산 SELL 을 반환한다")
    void trendBreakdownGeneratesNormalSell() {
        double[] closes = new double[220];
        for (int i = 0; i < 180; i++) {
            closes[i] = 1200.0;
        }
        for (int i = 180; i < 220; i++) {
            closes[i] = 1200.0 - (i - 179) * 10.0;
        }
        List<Candle> candles = buildSeries(closes, 0.005);
        StrategySignal sig = strategy.evaluate(candles, Map.of("timeframe", "H4"));
        assertThat(sig.getAction()).isEqualTo(StrategySignal.Action.SELL);
        assertThat(sig.getReason()).contains("regime=HIGH_VOL_BEAR").contains("TREND 정상 청산");
    }

    @Test
    @DisplayName("국면 분류 경계값(NaN·Inf·정확한 임계값 0.045 / 0.008)이 simulator.py 와 1:1 일치한다")
    void classifyRegimeMatchesExactThresholds() {
        assertThat(SelectorTrendOrCashStrategy.classifyRegime(1000.0, null)).isEqualTo(Regime.UNSPECIFIED);
        assertThat(SelectorTrendOrCashStrategy.classifyRegime(Double.NaN, new Indicators(100, 99, 90, 0.01)))
                .isEqualTo(Regime.UNSPECIFIED);
        assertThat(SelectorTrendOrCashStrategy.classifyRegime(1000.0, new Indicators(100, 99, 90, Double.POSITIVE_INFINITY)))
                .isEqualTo(Regime.UNSPECIFIED);
        // atrPct20 == 0.045 -> HIGH_VOL_BEAR
        assertThat(SelectorTrendOrCashStrategy.classifyRegime(1000.0, new Indicators(1050, 1000, 950, 0.045)))
                .isEqualTo(Regime.HIGH_VOL_BEAR);
        // spread == 0.008 -> TREND_UP
        assertThat(SelectorTrendOrCashStrategy.classifyRegime(1000.0, new Indicators(1008.0, 1000.0, 950.0, 0.02)))
                .isEqualTo(Regime.TREND_UP);
        // spread == 0.0079 -> RANGE_CALM
        assertThat(SelectorTrendOrCashStrategy.classifyRegime(1000.0, new Indicators(1007.9, 1000.0, 950.0, 0.02)))
                .isEqualTo(Regime.RANGE_CALM);
    }

    @Test
    @DisplayName("EMA·ATR20% 계산이 결정론적 상수 수열에서 정확한 해석해를 산출한다 (룩어헤드 0)")
    void indicatorCalculationExactOnConstantSeries() {
        double[] closes = new double[200];
        for (int i = 0; i < 200; i++) {
            closes[i] = 500.0;
        }
        List<Candle> candles = buildSeries(closes, 0.01); // high=505, low=495, TR=10 -> atrPct=10/500=0.02
        Indicators ind = SelectorTrendOrCashStrategy.calculateLatestIndicators(candles).orElseThrow();
        assertThat(ind.ema20()).isCloseTo(500.0, within(1e-9));
        assertThat(ind.ema60()).isCloseTo(500.0, within(1e-9));
        assertThat(ind.ema180()).isCloseTo(500.0, within(1e-9));
        assertThat(ind.atrPct20()).isCloseTo(0.02, within(1e-9));
    }
}
