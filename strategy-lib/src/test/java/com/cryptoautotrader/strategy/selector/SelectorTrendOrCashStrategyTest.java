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

    @Test
    @DisplayName("6봉 전환 쿨다운: CASH 전환 직후 1~5봉 조기 TREND_UP 복귀는 억제(HOLD)되고 6봉 경과 시 BUY 복귀한다 (simulator.py 패리티)")
    void cooldownSuppressesEarlyTrendReturnAndAllowsAfterSixBars() {
        // 0..179: 평탄 1000, 180..209: 상승 추세(TREND_UP 진입), 210: 고변동 1봉(ATR 급등으로 즉시 CASH 전환),
        // 이후 211..235: 저변동 상승 지속으로 다시 TREND_UP 복귀
        int total = 240;
        List<Candle> candles = new ArrayList<>(total);
        Instant base = Instant.parse("2025-01-01T00:00:00Z");
        for (int i = 0; i < total; i++) {
            double c = (i < 160) ? 1000.0 : 1000.0 + (i - 159) * 8.0;
            // 인덱스 205~207에서 큰 장중 변동(TR 100% 급등)으로 205에서 atrPct20 >= 0.045 -> 즉시 CASH 전환,
            // 206~224는 평온하게 복귀(하지만 205의 큰 TR이 20봉 창에서 빠지기 전까지 atrPct20을 조절하기 위해
            // 205 한 봉만 정확히 0.045를 살짝 넘도록 TR=0.80*c 부여하면 206에서는 바로 0.045 미만으로 내려오게 설계할 수 없다 -> 대신 19봉 0.002 + 205봉 0.87 -> 205봉 atr=(19*0.004+0.87)/20=0.0473, 206봉에도 창에 남음)
            // 따라서 확실하고 깨끗한 시나리오:
            //   180..204: TREND_UP 확정
            //   205: 종가를 EMA180 바로 아래로 1봉 이탈(close < EMA180 -> 즉시 CASH 전환, lastSwitchIdx=205)
            //   206..215: 즉시 상승 추세 복귀(close > EMA20 > EMA60, spread >= 0.8%, close >= EMA180)
            //   -> 206..210(경과 1..5봉): desired=TREND 이지만 쿨다운 억제(active=CASH, HOLD, cooldownRemaining=5..1)
            //   -> 211(경과 6봉): 쿨다운 만료(active=TREND, BUY!)
            BigDecimal close;
            BigDecimal high;
            BigDecimal low;
            if (i == 205) {
                // EMA180(~1070) 아래인 1020으로 1봉 급락 후 즉시 반등 -> 205봉에서 HIGH_VOL_BEAR(CASH) 즉시 전환
                double dip = 1020.0;
                close = BigDecimal.valueOf(dip).setScale(4, RoundingMode.HALF_UP);
                high = BigDecimal.valueOf(dip * 1.002).setScale(4, RoundingMode.HALF_UP);
                low = BigDecimal.valueOf(dip * 0.998).setScale(4, RoundingMode.HALF_UP);
            } else {
                close = BigDecimal.valueOf(c).setScale(4, RoundingMode.HALF_UP);
                high = BigDecimal.valueOf(c * 1.002).setScale(4, RoundingMode.HALF_UP);
                low = BigDecimal.valueOf(c * 0.998).setScale(4, RoundingMode.HALF_UP);
            }
            candles.add(Candle.builder()
                    .time(base.plus(4L * i, ChronoUnit.HOURS))
                    .open(close)
                    .high(high)
                    .low(low)
                    .close(close)
                    .volume(BigDecimal.TEN)
                    .build());
        }

        // 1) 인덱스 204(길이 205): TREND_UP 활성 상태 확인
        var s204 = SelectorTrendOrCashStrategy.resolveLatestState(candles.subList(0, 205)).orElseThrow();
        assertThat(s204.regime()).isEqualTo(Regime.TREND_UP);
        assertThat(s204.activeStrategy()).isEqualTo("TREND");
        assertThat(s204.cooldownSuppressed()).isFalse();

        // 2) 인덱스 205(길이 206): 방어(CASH) 전환은 쿨다운 없이 즉시 반영됨
        var s205 = SelectorTrendOrCashStrategy.resolveLatestState(candles.subList(0, 206)).orElseThrow();
        assertThat(s205.regime()).isEqualTo(Regime.HIGH_VOL_BEAR);
        assertThat(s205.activeStrategy()).isEqualTo("CASH");
        assertThat(s205.cooldownSuppressed()).isFalse();

        // 3) 인덱스 206..210(전환 후 1..5봉): 국면은 TREND_UP 이지만 6봉 쿨다운으로 active=CASH 유지 및 BUY 억제
        for (int idx = 206; idx <= 210; idx++) {
            List<Candle> slice = candles.subList(0, idx + 1);
            var st = SelectorTrendOrCashStrategy.resolveLatestState(slice).orElseThrow();
            assertThat(st.regime()).as("idx=%d regime", idx).isEqualTo(Regime.TREND_UP);
            assertThat(st.desiredStrategy()).as("idx=%d desired", idx).isEqualTo("TREND");
            assertThat(st.activeStrategy()).as("idx=%d active", idx).isEqualTo("CASH");
            assertThat(st.cooldownSuppressed()).as("idx=%d suppressed", idx).isTrue();
            assertThat(st.cooldownRemaining()).as("idx=%d remaining", idx).isEqualTo(6 - (idx - 205));

            StrategySignal sig = strategy.evaluate(slice, Map.of("timeframe", "H4"));
            assertThat(sig.getAction()).as("idx=%d action", idx).isEqualTo(StrategySignal.Action.HOLD);
            assertThat(sig.getReason()).contains("쿨다운 억제");
        }

        // 4) 인덱스 211(전환 후 정확히 6봉 경과): TREND 복귀 허용 및 BUY 생성
        List<Candle> slice211 = candles.subList(0, 212);
        var s211 = SelectorTrendOrCashStrategy.resolveLatestState(slice211).orElseThrow();
        assertThat(s211.regime()).isEqualTo(Regime.TREND_UP);
        assertThat(s211.activeStrategy()).isEqualTo("TREND");
        assertThat(s211.cooldownSuppressed()).isFalse();
        assertThat(s211.cooldownRemaining()).isZero();

        StrategySignal sig211 = strategy.evaluate(slice211, Map.of("timeframe", "H4"));
        assertThat(sig211.getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(sig211.getReason()).contains("selected=TREND").contains("cooldownRemaining=0");
    }

    @Test
    @DisplayName("방어(CASH) 전환은 직전 TREND 진입 후 1봉 만에 발생해도 쿨다운 없이 즉시 반영된다")
    void defenseSwitchToCashIsImmediateWithoutCooldown() {
        List<Candle> candles = new ArrayList<>(220);
        Instant base = Instant.parse("2025-01-01T00:00:00Z");
        for (int i = 0; i < 210; i++) {
            double c;
            if (i < 185) {
                c = 1000.0;
            } else if (i < 200) {
                c = 1000.0 + (i - 184) * 5.0; // 서서히 상승 -> 약 190대 후반에 첫 TREND_UP 전환
            } else {
                c = 900.0; // 즉시 EMA180 하회
            }
            BigDecimal close = BigDecimal.valueOf(c).setScale(4, RoundingMode.HALF_UP);
            candles.add(Candle.builder()
                    .time(base.plus(4L * i, ChronoUnit.HOURS))
                    .open(close)
                    .high(close.multiply(BigDecimal.valueOf(1.002)))
                    .low(close.multiply(BigDecimal.valueOf(0.998)))
                    .close(close)
                    .volume(BigDecimal.TEN)
                    .build());
        }
        // 첫 TREND 전환 봉을 찾은 뒤 그 다음 봉을 즉시 900으로 급락시켜 쿨다운 무관 CASH 전환 확인
        int firstTrendIdx = -1;
        for (int i = 185; i < 200; i++) {
            var st = SelectorTrendOrCashStrategy.resolveLatestState(candles.subList(0, i + 1)).orElseThrow();
            if ("TREND".equals(st.activeStrategy())) {
                firstTrendIdx = i;
                break;
            }
        }
        assertThat(firstTrendIdx).isGreaterThan(0);

        List<Candle> immediateDrop = new ArrayList<>(candles.subList(0, firstTrendIdx + 1));
        BigDecimal dropPx = BigDecimal.valueOf(900.0);
        immediateDrop.add(Candle.builder()
                .time(base.plus(4L * (firstTrendIdx + 1), ChronoUnit.HOURS))
                .open(dropPx)
                .high(dropPx)
                .low(dropPx)
                .close(dropPx)
                .volume(BigDecimal.TEN)
                .build());

        var afterDrop = SelectorTrendOrCashStrategy.resolveLatestState(immediateDrop).orElseThrow();
        assertThat(afterDrop.regime()).isEqualTo(Regime.HIGH_VOL_BEAR);
        assertThat(afterDrop.activeStrategy()).isEqualTo("CASH");
        assertThat(afterDrop.cooldownSuppressed()).isFalse();
    }
}
