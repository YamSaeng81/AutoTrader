package com.cryptoautotrader.strategy.h4trend;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategySignal;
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
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;

/**
 * Next Alpha #6 ({@link H4TrendExpansionStrategy}) 1단계 {@code strategy-lib} 단위·교차 Parity 검증.
 *
 * <p>오프라인 Python 평가기({@code scripts/alpha6_h4_trend/evaluate_alpha6_h4.py})와 동일 수열에서
 * 산출한 소수점 12자리 골든 기대값과 1e-9 이내로 일치하는지 고정하고, 진입 당봉 청산 금지·
 * BTC 레짐 시각 불일치 fail-closed·재기동 시 {@code highest_close} 재계산을 검증한다.</p>
 */
@DisplayName("Next Alpha #6 — H4_TREND_EXPANSION 전략 단위 및 Python 교차 Parity 검증")
class H4TrendExpansionStrategyTest {

    private final H4TrendExpansionStrategy strategy = new H4TrendExpansionStrategy();

    private static List<Candle> buildGoldenSeries() {
        Instant start = Instant.parse("2024-01-01T00:00:00Z");
        List<Candle> candles = new ArrayList<>(200);
        for (int i = 0; i < 200; i++) {
            double base = i < 188 ? 1000.0 + i * 1.5 + (i % 5) * 2.0 : 1300.0 + (i - 187) * 35.0;
            double amp = i < 188 ? 10.0 : 60.0;
            BigDecimal o = BigDecimal.valueOf(base - amp * 0.2).setScale(4, RoundingMode.HALF_UP);
            BigDecimal c = BigDecimal.valueOf(base + amp * 0.3).setScale(4, RoundingMode.HALF_UP);
            BigDecimal h = o.max(c).add(BigDecimal.valueOf(amp * 0.5)).setScale(4, RoundingMode.HALF_UP);
            BigDecimal l = o.min(c).subtract(BigDecimal.valueOf(amp * 0.5)).setScale(4, RoundingMode.HALF_UP);
            candles.add(Candle.builder()
                    .time(start.plus(4L * i, ChronoUnit.HOURS))
                    .open(o)
                    .high(h)
                    .low(l)
                    .close(c)
                    .volume(BigDecimal.TEN)
                    .build());
        }
        return candles;
    }

    private static List<Candle> buildBearBtcSeries(Instant start, int count) {
        List<Candle> candles = new ArrayList<>(count);
        for (int i = 0; i < count; i++) {
            double base = 100_000_000.0 - i * 100_000.0;
            BigDecimal p = BigDecimal.valueOf(base).setScale(2, RoundingMode.HALF_UP);
            candles.add(Candle.builder()
                    .time(start.plus(4L * i, ChronoUnit.HOURS))
                    .open(p)
                    .high(p.add(BigDecimal.valueOf(50_000)))
                    .low(p.subtract(BigDecimal.valueOf(50_000)))
                    .close(p)
                    .volume(BigDecimal.TEN)
                    .build());
        }
        return candles;
    }

    @Test
    @DisplayName("Python evaluate_alpha6_h4.py 골든 수열과 지표·신호·목표비중·청산판정이 1e-9 이내로 1:1 일치한다")
    void matchesPythonEvaluatorGoldenValues() {
        List<Candle> series = buildGoldenSeries();
        H4TrendExpansionStrategy.Indicators ind = H4TrendExpansionStrategy.calculateLatestIndicators(series).orElseThrow();
        double lastClose = series.get(series.size() - 1).getClose().doubleValue();

        assertThat(ind.ema180()).isCloseTo(1202.737129086204, within(1e-9));
        assertThat(ind.hh48Prev()).isCloseTo(1703.0, within(1e-9));
        assertThat(ind.ll24Prev()).isCloseTo(1265.5, within(1e-9));
        assertThat(ind.atr12()).isCloseTo(90.458333333333, within(1e-9));
        assertThat(ind.atr24()).isCloseTo(52.854166666667, within(1e-9));
        assertThat(ind.atr72()).isCloseTo(27.826388888889, within(1e-9));

        assertThat(H4TrendExpansionStrategy.isEntrySignal(lastClose, ind, true)).isTrue();
        assertThat(H4TrendExpansionStrategy.isEntrySignal(lastClose, ind, false)).isFalse();
        assertThat(H4TrendExpansionStrategy.computeTargetWeight(lastClose, ind.atr24()))
                .isCloseTo(0.107395208147, within(1e-9));
        assertThat(H4TrendExpansionStrategy.evaluateExitReason(lastClose, lastClose + 400.0, ind))
                .isEqualTo("CHANDELIER");
        assertThat(H4TrendExpansionStrategy.evaluateExitReason(ind.ll24Prev() - 1.0, lastClose + 400.0, ind))
                .isEqualTo("LL24+CHANDELIER");
    }

    @Test
    @DisplayName("185봉 미만은 데이터 부족 HOLD, 185봉 이상 빈 params는 '데이터 부족' 대신 BTC 입력 누락 HOLD를 반환한다")
    void enforcesWarmupAndEmptyParamsContract() {
        List<Candle> series = buildGoldenSeries();
        StrategySignal shortHold = strategy.evaluate(series.subList(0, 184), Map.of());
        assertThat(shortHold.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(shortHold.getReason()).contains("데이터 부족");

        StrategySignal missingBtc = strategy.evaluate(series, Map.of());
        assertThat(missingBtc.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(missingBtc.getReason()).doesNotContain("데이터 부족").contains("btcCandles");

        StrategySignal wrongTf = strategy.evaluate(series, Map.of("timeframe", "H1"));
        assertThat(wrongTf.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(wrongTf.getReason()).contains("H4 전용");
    }

    @Test
    @DisplayName("BTC 상승 레짐·시각 일치 시 BUY, BTC 하락 또는 시각 불일치 시 fail-closed HOLD를 반환한다")
    void evaluatesBtcRegimeAndTimestampAlignment() {
        List<Candle> series = buildGoldenSeries();
        StrategySignal buy = strategy.evaluate(series, Map.of(
                "timeframe", "H4",
                H4TrendExpansionStrategy.PARAM_BTC_CANDLES, series
        ));
        assertThat(buy.getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(buy.getStrength()).isEqualByComparingTo("10.74");

        // BTC 하락 레짐 → 차단
        List<Candle> bearBtc = buildBearBtcSeries(Instant.parse("2024-01-01T00:00:00Z"), 200);
        StrategySignal bearHold = strategy.evaluate(series, Map.of(
                "timeframe", "H4",
                H4TrendExpansionStrategy.PARAM_BTC_CANDLES, bearBtc
        ));
        assertThat(bearHold.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(bearHold.getReason()).contains("하락 레짐");

        // BTC 마지막 봉 시각 불일치 → fail-closed 차단
        StrategySignal misaligned = strategy.evaluate(series, Map.of(
                "timeframe", "H4",
                H4TrendExpansionStrategy.PARAM_BTC_CANDLES, series.subList(0, 199)
        ));
        assertThat(misaligned.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(misaligned.getReason()).contains("시각 불일치");
    }

    @Test
    @DisplayName("보유 중 진입 당봉 청산 금지 및 재기동 시 entryBarTime 기준 highest_close 재계산으로 Chandelier 청산을 수행한다")
    void enforcesNoSameBarExitAndReconstructsHighestCloseOnRestart() {
        List<Candle> series = new ArrayList<>(buildGoldenSeries());
        // 마지막 봉(index 199)이 진입 봉이면 당봉 청산 금지
        Instant lastTime = series.get(series.size() - 1).getTime();
        StrategySignal sameBar = strategy.evaluate(series, Map.of(
                "timeframe", "H4",
                H4TrendExpansionStrategy.PARAM_IN_POSITION, true,
                H4TrendExpansionStrategy.PARAM_ENTRY_BAR_TIME, lastTime,
                H4TrendExpansionStrategy.PARAM_HIGHEST_CLOSE, 999_999.0
        ));
        assertThat(sameBar.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(sameBar.getReason()).contains("진입 당봉");

        // 진입 봉 이후 고점(1738.0)을 찍은 뒤 다음 봉에서 1450.0으로 급락(Chandelier 이탈, LL24 1265.5는 위)
        Instant entryTime = series.get(195).getTime();
        Instant dropTime = lastTime.plus(4, ChronoUnit.HOURS);
        series.add(Candle.builder()
                .time(dropTime)
                .open(new BigDecimal("1730.0000"))
                .high(new BigDecimal("1735.0000"))
                .low(new BigDecimal("1440.0000"))
                .close(new BigDecimal("1450.0000"))
                .volume(BigDecimal.TEN)
                .build());

        // explicit highestClose 없이 entryBarTime만으로 재계산 → highest=1738.0 복원 후 CHANDELIER SELL
        double reconstructed = H4TrendExpansionStrategy.reconstructHighestClose(series, entryTime);
        assertThat(reconstructed).isCloseTo(1738.0, within(1e-6));

        StrategySignal chandelierExit = strategy.evaluate(series, Map.of(
                "timeframe", "H4",
                H4TrendExpansionStrategy.PARAM_IN_POSITION, true,
                H4TrendExpansionStrategy.PARAM_ENTRY_BAR_TIME, entryTime
        ));
        assertThat(chandelierExit.getAction()).isEqualTo(StrategySignal.Action.SELL);
        assertThat(chandelierExit.getReason()).contains("CHANDELIER");

        // 빈 목록·null entryBarTime 방어
        assertThatThrownBy(() -> H4TrendExpansionStrategy.reconstructHighestClose(List.of(), entryTime))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> H4TrendExpansionStrategy.reconstructHighestClose(series, null))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    @DisplayName("권장 900봉 워밍업 창은 2,000봉 장기 누적 EMA180 대비 오차 0.05% 미만으로 수렴하고, 혼합 타입 btcCandles는 안전 차단한다")
    void ema180ConvergesWithinRecommendedWarmupAndRejectsMalformedBtcList() {
        Instant start = Instant.parse("2023-01-01T00:00:00Z");
        List<Candle> longHistory = new ArrayList<>(2000);
        for (int i = 0; i < 2000; i++) {
            double price = 1000.0 + (i < 1100 ? i * 0.8 : 880.0 + (i - 1100) * 1.5);
            BigDecimal p = BigDecimal.valueOf(price).setScale(4, RoundingMode.HALF_UP);
            longHistory.add(Candle.builder()
                    .time(start.plus(4L * i, ChronoUnit.HOURS))
                    .open(p).high(p.add(BigDecimal.TEN)).low(p.subtract(BigDecimal.TEN)).close(p)
                    .volume(BigDecimal.TEN).build());
        }
        double longEma = H4TrendExpansionStrategy.calculateLatestIndicators(longHistory).orElseThrow().ema180();
        List<Candle> windowed = longHistory.subList(longHistory.size() - H4TrendExpansionStrategy.RECOMMENDED_EMA_WARMUP_BARS, longHistory.size());
        double windowedEma = H4TrendExpansionStrategy.calculateLatestIndicators(windowed).orElseThrow().ema180();

        double relDiff = Math.abs(windowedEma - longEma) / longEma;
        assertThat(relDiff).as("900봉 창 EMA180 수렴 상대오차 < 0.05%").isLessThan(0.0005);

        // 첫 원소만 Candle이고 뒤 원소가 비정상 타입인 목록 안전 차단
        List<Object> mixed = new ArrayList<>(buildGoldenSeries());
        mixed.set(10, "not-a-candle");
        StrategySignal rejected = strategy.evaluate(buildGoldenSeries(), Map.of(
                "timeframe", "H4",
                H4TrendExpansionStrategy.PARAM_BTC_CANDLES, mixed
        ));
        assertThat(rejected.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(rejected.getReason()).contains("btcCandles");
    }
}
