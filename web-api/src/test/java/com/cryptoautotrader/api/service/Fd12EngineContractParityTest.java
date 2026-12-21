package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;

/** Contract edges absent from the existing engine wiring/behavior suites. */
class Fd12EngineContractParityTest {
    private static BigDecimal bd(String value) { return new BigDecimal(value); }

    @Test
    void reportedSettlementFundsAndZeroFeeOverrideSimulationEstimates() {
        OrderEntity order = new OrderEntity();
        order.setReportedExecutedFunds(bd("100.005"));
        order.setReportedPaidFee(BigDecimal.ZERO);
        var actual = OrderSettlementService.SellAmounts.of(order, bd("2"), bd("60"), bd("0.0005"));
        assertThat(actual.funds()).isEqualByComparingTo("100.005");
        assertThat(actual.fee()).isEqualByComparingTo("0");
        assertThat(actual.feeSource()).isEqualTo(OrderExecutionEngine.FEE_SOURCE_REPORTED);
        assertThat(actual.balanceCredit()).isEqualByComparingTo("100.01");
    }

    @Test
    void feeWithoutValidReportedFundsCannotOverrideEstimatedSettlement() {
        for (BigDecimal funds : new BigDecimal[]{null, BigDecimal.ZERO}) {
            OrderEntity order = new OrderEntity();
            order.setReportedExecutedFunds(funds);
            order.setReportedPaidFee(bd("99"));
            var actual = OrderSettlementService.SellAmounts.of(order, bd("2"), bd("60"), bd("0.0005"));
            assertThat(actual.funds()).isEqualByComparingTo("120");
            assertThat(actual.fee()).isEqualByComparingTo("0.06");
            assertThat(actual.net()).isEqualByComparingTo("119.94");
            assertThat(actual.feeSource()).isEqualTo(OrderExecutionEngine.FEE_SOURCE_ESTIMATED);
        }
    }

    @Test
    void entryRejectedIsTheOnlyNonTradeAndNullRetainsLegacyTradeClassification() {
        for (ExitReason reason : ExitReason.values()) {
            assertThat(ExitReason.isTrade(reason)).isEqualTo(reason != ExitReason.ENTRY_REJECTED);
        }
        assertThat(ExitReason.isTrade(null)).isTrue();
        assertThat(ExitReason.ENTRY_REJECTED.countsTowardStrategyPerformance()).isFalse();
        assertThat(ExitReason.isTrade(ExitReason.FORCED_STOP)).isTrue();
        assertThat(ExitReason.FORCED_STOP.countsTowardStrategyPerformance()).isFalse();
    }

    @Test
    void timeStopIsInclusiveAndIndependentOfPriceAndCosts() {
        Instant entry = Instant.parse("2026-12-21T00:00:00Z");
        assertThat(ExitRuleFormula.shouldTimeStop(24, entry, entry.plusSeconds(86400 - 1))).isFalse();
        assertThat(ExitRuleFormula.shouldTimeStop(24, entry, entry.plusSeconds(86400))).isTrue();
        assertThat(ExitRuleFormula.shouldTimeStop(0, entry, entry.plusSeconds(86400))).isFalse();
        assertThat(ExitRuleFormula.shouldTimeStop(null, entry, entry.plusSeconds(86400))).isFalse();
        assertThat(ExitRuleFormula.shouldTimeStop(24, null, entry)).isFalse();
    }

    @Test
    void takeProfitCeilingAndAtrUnavailableFallbackRemainDistinctContracts() {
        assertThat(ExitRuleFormula.resolveStopLossPct(bd("5"), null, bd("100"), null))
                .isEqualByComparingTo("5");
        assertThat(ExitRuleFormula.resolveTakeProfitPrice(bd("100"), bd("92"), bd("130"), null))
                .isEqualByComparingTo("108");
        assertThat(ExitRuleFormula.resolveTakeProfitPrice(BigDecimal.ZERO, bd("92"), null, null)).isNull();
    }
}
