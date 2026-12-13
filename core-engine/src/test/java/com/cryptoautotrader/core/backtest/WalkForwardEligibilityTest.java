package com.cryptoautotrader.core.backtest;

import com.cryptoautotrader.core.metrics.PerformanceReport;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Walk-Forward 승격 적격성({@link WalkForwardTestRunner#evaluateEligibility}) 회귀 테스트.
 *
 * <p>2026-12-14 감사에서 확인된 오탐 패턴(IS 양수 1개 윈도우 + 다수 손실 윈도우 →
 * overfittingScore 0.000 / ACCEPTABLE 이지만 OOS 전체 손실)을 재현하고,
 * verdict 의 기존 의미("과적합 정도")는 유지하면서 승격 적격 여부가 정확히 차단되는지 검증한다.</p>
 */
class WalkForwardEligibilityTest {

    @Test
    @DisplayName("IS 양수 1윈도우 + 다수 손실 윈도우에서 score=0(ACCEPTABLE)이어도 OOS 손실이면 부적격")
    void singlePositiveIsWindowWithNegativeAggregatedOosIsNotEligible() {
        // 윈도우 0: IS +1% (700봉), OOS +0.5% (300봉) → 봉당 로그 성장률 g_OOS > g_IS → drop 0
        // 윈도우 1~3: IS -10%, OOS -15% → score() 가 IS <= 0 윈도우를 스킵하므로 score=0, samples=1
        List<WalkForwardTestRunner.WindowResult> windows = List.of(
                window(0, "1.0", 700, "0.5", 300),
                window(1, "-10.0", 700, "-15.0", 300),
                window(2, "-12.0", 700, "-18.0", 300),
                window(3, "-8.0", 700, "-14.0", 300)
        );

        WalkForwardTestRunner.Score score = WalkForwardTestRunner.score(windows);
        assertThat(score.samples()).isEqualTo(1);
        assertThat(score.value()).isEqualByComparingTo("0.0000");

        // 병합 OOS 는 전체 손실 (-30%, 거래 20건, 기대값 -1.5%)
        PerformanceReport negativeAggregated = PerformanceReport.builder()
                .totalReturnPct(new BigDecimal("-30.00"))
                .expectancyPct(new BigDecimal("-1.50"))
                .totalTrades(20)
                .build();

        WalkForwardTestRunner.PromotionEligibility eligibility =
                WalkForwardTestRunner.evaluateEligibility("ACCEPTABLE", negativeAggregated);

        assertThat(eligibility.oosProfitable()).isFalse();
        assertThat(eligibility.promotionEligible()).isFalse();
        assertThat(eligibility.reason()).contains("기대값이 0 이하");
    }

    @Test
    @DisplayName("ACCEPTABLE 또는 CAUTION + OOS 기대값 양수 + 거래 5건 이상이면 승격 적격")
    void acceptableAndCautionWithPositiveOosAndEnoughTradesAreEligible() {
        PerformanceReport positiveAgg = PerformanceReport.builder()
                .totalReturnPct(new BigDecimal("12.50"))
                .expectancyPct(new BigDecimal("0.50"))
                .totalTrades(25)
                .build();

        WalkForwardTestRunner.PromotionEligibility acc =
                WalkForwardTestRunner.evaluateEligibility("ACCEPTABLE", positiveAgg);
        WalkForwardTestRunner.PromotionEligibility cau =
                WalkForwardTestRunner.evaluateEligibility("CAUTION", positiveAgg);

        assertThat(acc.oosProfitable()).isTrue();
        assertThat(acc.promotionEligible()).isTrue();
        assertThat(cau.oosProfitable()).isTrue();
        assertThat(cau.promotionEligible()).isTrue();
    }

    @Test
    @DisplayName("OVERFITTING + OOS 양수이면 oosProfitable=true 이지만 promotionEligible=false")
    void overfittingWithPositiveOosDistinguishesProfitabilityFromEligibility() {
        PerformanceReport positiveAgg = PerformanceReport.builder()
                .totalReturnPct(new BigDecimal("4.32"))
                .expectancyPct(new BigDecimal("0.36"))
                .totalTrades(12)
                .build();

        WalkForwardTestRunner.PromotionEligibility elig =
                WalkForwardTestRunner.evaluateEligibility("OVERFITTING", positiveAgg);

        assertThat(elig.oosProfitable()).isTrue();
        assertThat(elig.promotionEligible()).isFalse();
        assertThat(elig.reason()).contains("OVERFITTING");
    }

    @Test
    @DisplayName("INSUFFICIENT_DATA, HOLD_OUT_FAILED, 거래 부족, null 판정은 모두 부적격")
    void invalidVerdictsAndLowSamplesAreIneligible() {
        PerformanceReport positiveAgg = PerformanceReport.builder()
                .totalReturnPct(new BigDecimal("5.00"))
                .expectancyPct(new BigDecimal("0.50"))
                .totalTrades(10)
                .build();
        PerformanceReport lowTradeAgg = PerformanceReport.builder()
                .totalReturnPct(new BigDecimal("5.00"))
                .expectancyPct(new BigDecimal("1.25"))
                .totalTrades(4)
                .build();

        assertThat(WalkForwardTestRunner.evaluateEligibility(null, positiveAgg).promotionEligible()).isFalse();
        assertThat(WalkForwardTestRunner.evaluateEligibility(
                WalkForwardTestRunner.VERDICT_INSUFFICIENT_DATA, positiveAgg).promotionEligible()).isFalse();
        assertThat(WalkForwardTestRunner.evaluateEligibility(
                WalkForwardTestRunner.VERDICT_HOLD_OUT_FAILED, positiveAgg).promotionEligible()).isFalse();
        assertThat(WalkForwardTestRunner.evaluateEligibility("ACCEPTABLE", lowTradeAgg).promotionEligible()).isFalse();
    }

    private static WalkForwardTestRunner.WindowResult window(int idx, String isRet, int isBars,
                                                              String oosRet, int oosBars) {
        BigDecimal isPct = new BigDecimal(isRet);
        BigDecimal oosPct = new BigDecimal(oosRet);
        return WalkForwardTestRunner.WindowResult.builder()
                .windowIndex(idx)
                .inSampleMetrics(PerformanceReport.builder().totalReturnPct(isPct).build())
                .outSampleMetrics(PerformanceReport.builder().totalReturnPct(oosPct).build())
                .inSampleEvaluatedBars(isBars)
                .outSampleEvaluatedBars(oosBars)
                .inSamplePerBarLogGrowth(WalkForwardTestRunner.perBarLogGrowth(isPct, isBars))
                .outSamplePerBarLogGrowth(WalkForwardTestRunner.perBarLogGrowth(oosPct, oosBars))
                .build();
    }
}
