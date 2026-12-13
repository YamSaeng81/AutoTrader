package com.cryptoautotrader.api.service;

import com.cryptoautotrader.core.backtest.WalkForwardTestRunner;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * {@link WalkForwardTestRunner#evaluateEligibility} 와 {@link WalkForwardValidationGate#decide},
 * 그리고 {@link BacktestService#evaluateEligibilityFromJson} 의 기준 일치성을 검증한다.
 */
class WalkForwardEligibilityParityTest {

    @Test
    @DisplayName("실행기 evaluateEligibility 와 게이트 decide 가 모든 판정·기대값·거래수 조합에서 일치")
    void runnerEligibilityMatchesValidationGateDecision() {
        List<String> verdicts = List.of(
                "ACCEPTABLE",
                "CAUTION",
                "OVERFITTING",
                WalkForwardTestRunner.VERDICT_INSUFFICIENT_DATA,
                WalkForwardTestRunner.VERDICT_HOLD_OUT_FAILED
        );
        List<BigDecimal> expectancies = List.of(
                new BigDecimal("-1.50"),
                BigDecimal.ZERO,
                new BigDecimal("0.45")
        );
        List<Integer> tradeCounts = List.of(0, 4, 5, 25);

        for (String verdict : verdicts) {
            for (BigDecimal exp : expectancies) {
                for (Integer trades : tradeCounts) {
                    WalkForwardTestRunner.PromotionEligibility runnerElig =
                            WalkForwardTestRunner.evaluateEligibility(verdict, exp, trades);
                    WalkForwardValidationGate.GateDecision gateDecision =
                            WalkForwardValidationGate.decide("TEST_STRATEGY", verdict, exp, trades, "2026-12-14T00:00:00Z");

                    assertThat(gateDecision.passed())
                            .as("verdict=%s, exp=%s, trades=%d", verdict, exp, trades)
                            .isEqualTo(runnerElig.promotionEligible());
                    assertThat(gateDecision.reason()).isEqualTo(runnerElig.reason());
                }
            }
        }

        // null 판정 및 null 기대값/거래수 케이스
        WalkForwardTestRunner.PromotionEligibility nullVerdict =
                WalkForwardTestRunner.evaluateEligibility(null, new BigDecimal("1.0"), 10);
        WalkForwardValidationGate.GateDecision nullVerdictGate =
                WalkForwardValidationGate.decide("TEST_STRATEGY", null, new BigDecimal("1.0"), 10, null);
        assertThat(nullVerdictGate.passed()).isEqualTo(nullVerdict.promotionEligible()).isFalse();
        assertThat(nullVerdictGate.reason()).isEqualTo(nullVerdict.reason());
    }

    @Test
    @DisplayName("과거 저장 JSON(promotionEligible 키 없음)에서 aggregatedOutSample 로 적격성 즉석 판정")
    void legacyWfJsonEvaluatesEligibilityFromAggregatedOutSample() {
        Map<String, Object> negativeAgg = Map.of(
                "totalReturn", -23.55,
                "expectancyPct", -0.45,
                "totalTrades", 52
        );
        WalkForwardTestRunner.PromotionEligibility negElig =
                BacktestService.evaluateEligibilityFromJson("ACCEPTABLE", negativeAgg);
        assertThat(negElig.oosProfitable()).isFalse();
        assertThat(negElig.promotionEligible()).isFalse();

        Map<String, Object> positiveAgg = Map.of(
                "totalReturn", 1.05,
                "expectancyPct", 0.045,
                "totalTrades", 23
        );
        WalkForwardTestRunner.PromotionEligibility posElig =
                BacktestService.evaluateEligibilityFromJson("ACCEPTABLE", positiveAgg);
        assertThat(posElig.oosProfitable()).isTrue();
        assertThat(posElig.promotionEligible()).isTrue();
    }
}
