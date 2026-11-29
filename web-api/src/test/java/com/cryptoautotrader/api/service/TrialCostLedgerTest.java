package com.cryptoautotrader.api.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@DisplayName("시험 누적 원가 — 주문 1행 상한·설정 해석(순수)")
class TrialCostLedgerTest {

    private static final BigDecimal RATE = new BigDecimal("0.0025");
    private static final BigDecimal Q = new BigDecimal("5500");
    private static final BigDecimal BOUND = new BigDecimal("5513.7500");

    private static TrialCostLedger.Row row(String state, BigDecimal funds, BigDecimal fee, Boolean pending,
                                           String code, BigDecimal vol, boolean cancelConfirmed) {
        return new TrialCostLedger.Row(1L, state, "MARKET", Q, null, Q, funds, fee, pending, code, vol, cancelConfirmed);
    }

    private static BigDecimal bound(TrialCostLedger.Row r) {
        return TrialCostLedger.cost(r, RATE).bound();
    }

    @Test
    @DisplayName("진행·UNKNOWN·모르는 상태·회계 대기는 약정 상한, 확정 원가 없음")
    void unresolvedAreBound() {
        for (String st : new String[]{"PENDING", "INTENT_READY", "SUBMITTING", "UNKNOWN", "SUBMITTED", "PARTIAL_FILLED", "WEIRD", null}) {
            TrialCostLedger.Cost c = TrialCostLedger.cost(row(st, null, null, false, null, null, false), RATE);
            assertThat(c.bound()).as(st).isEqualByComparingTo(BOUND);
            assertThat(c.confirmed()).as(st).isNull();
            assertThat(c.provenZero()).isFalse();
        }
        assertThat(bound(row("FILLED", new BigDecimal("5499"), new BigDecimal("2.75"), true, null, null, false))).isEqualByComparingTo(BOUND);
        assertThat(bound(row("FILLED", new BigDecimal("5499"), new BigDecimal("2.75"), null, null, null, false))).as("회계 표시 NULL = 대기").isEqualByComparingTo(BOUND);
    }

    @Test
    @DisplayName("FILLED 확정도 상한으로 센다(정정 대비), 확정 원가는 따로 보고. 반영값이 상한보다 크면 반영값")
    void filledCountsBoundAndReportsConfirmed() {
        TrialCostLedger.Cost c = TrialCostLedger.cost(row("FILLED", new BigDecimal("5499.5"), new BigDecimal("2.74975"), false, null, null, false), RATE);
        assertThat(c.bound()).isEqualByComparingTo(BOUND);
        assertThat(c.confirmed()).isEqualByComparingTo("5502.24975");
        TrialCostLedger.Cost big = TrialCostLedger.cost(row("FILLED", new BigDecimal("6000"), new BigDecimal("3"), false, null, null, false), RATE);
        assertThat(big.bound()).isEqualByComparingTo("6003");
        TrialCostLedger.Cost noFee = TrialCostLedger.cost(row("FILLED", new BigDecimal("5499"), null, false, null, null, false), RATE);
        assertThat(noFee.confirmed()).as("수수료 NULL 은 0 이 아니다").isNull();
    }

    @Test
    @DisplayName("무체결 입증만 0 — 근거 코드 FAILED(체결 0/NULL·반영 없음), 취소 확인 + 보고 체결량 0")
    void provenZeroOnly() {
        for (String code : TrialCostLedger.NO_EXECUTION_PROOF) {
            assertThat(bound(row("FAILED", null, null, false, code, null, false))).as(code).isZero();
            assertThat(bound(row("FAILED", null, null, false, code, BigDecimal.ZERO, false))).as(code + " vol0").isZero();
            assertThat(bound(row("FAILED", null, null, false, code, new BigDecimal("0.1"), false))).as(code + " 체결 있음").isEqualByComparingTo(BOUND);
            assertThat(bound(row("FAILED", null, null, true, code, null, false))).as(code + " 회계 대기").isEqualByComparingTo(BOUND);
            assertThat(bound(row("FAILED", new BigDecimal("10"), null, false, code, null, false))).as(code + " 반영 있음").isEqualByComparingTo(BOUND);
        }
        assertThat(bound(row("FAILED", null, null, false, null, null, false))).as("근거 없음").isEqualByComparingTo(BOUND);
        assertThat(bound(row("FAILED", null, null, false, "SOMETHING", null, false))).as("모르는 근거").isEqualByComparingTo(BOUND);
        assertThat(bound(row("CANCELLED", null, null, false, null, BigDecimal.ZERO, true))).isZero();
        assertThat(bound(row("CANCELLED", null, null, false, null, null, true))).as("보고 체결량 NULL").isEqualByComparingTo(BOUND);
        assertThat(bound(row("CANCELLED", null, null, false, null, BigDecimal.ZERO, false))).as("취소 미확인").isEqualByComparingTo(BOUND);
        assertThat(bound(row("CANCELLED", new BigDecimal("4000"), new BigDecimal("2"), false, null, new BigDecimal("0.5"), true)))
                .as("부분 체결 취소").isEqualByComparingTo(BOUND);
    }

    @Test
    @DisplayName("약정액 — 예약액이 더 크면 예약액, 지정가는 가격×수량, 판단 불가 행은 예외")
    void commitmentAndInvalid() {
        TrialCostLedger.Row reservedBigger = new TrialCostLedger.Row(1L, "UNKNOWN", "MARKET", Q, null, new BigDecimal("6000"),
                null, null, false, null, null, false);
        assertThat(bound(reservedBigger)).isEqualByComparingTo("6015");
        TrialCostLedger.Row limit = new TrialCostLedger.Row(1L, "UNKNOWN", "LIMIT", new BigDecimal("2"), new BigDecimal("3000"), null,
                null, null, false, null, null, false);
        assertThat(bound(limit)).isEqualByComparingTo("6015");
        assertThatThrownBy(() -> bound(new TrialCostLedger.Row(1L, "UNKNOWN", "LIMIT", new BigDecimal("2"), null, null,
                null, null, false, null, null, false))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> bound(new TrialCostLedger.Row(1L, "UNKNOWN", "MARKET", BigDecimal.ZERO, null, null,
                null, null, false, null, null, false))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> bound(new TrialCostLedger.Row(1L, "UNKNOWN", "MARKET", null, null, null,
                null, null, false, null, null, false))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> bound(row("FILLED", new BigDecimal("-1"), BigDecimal.ZERO, false, null, null, false)))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    @DisplayName("설정 해석 — 전부 비면 비활성, 하나라도 있으면 전부 필요·형식 검사, 정상 해석")
    void parse() {
        assertThat(TrialCostCap.parse(null, null, null, null, null, null, null).enabled()).isFalse();
        assertThat(TrialCostCap.parse("", " ", "", "", "", "", "").enabled()).isFalse();
        TrialCostCap.Config partial = TrialCostCap.parse("t", null, null, null, null, null, null);
        assertThat(partial.enabled()).isTrue();
        assertThat(partial.problem()).contains("설정 누락");
        String ep = "2026-11-28T00:00:00+09:00";
        String[][] bad = {
                {"t t", "50000", "0", ep, "0.0025", "LIVE:1", "ALLOW"},
                {"t", "0", "0", ep, "0.0025", "LIVE:1", "ALLOW"},
                {"t", "50000", "50000", ep, "0.0025", "LIVE:1", "ALLOW"},
                {"t", "50000", "-1", ep, "0.0025", "LIVE:1", "ALLOW"},
                {"t", "50000", "0", "2026-11-28T00:00:00", "0.0025", "LIVE:1", "ALLOW"},
                {"t", "50000", "0", ep, "0.0004", "LIVE:1", "ALLOW"},
                {"t", "50000", "0", ep, "0.06", "LIVE:1", "ALLOW"},
                {"t", "50000", "0", ep, "0.0025", "LIVE:0", "ALLOW"},
                {"t", "50000", "0", ep, "0.0025", "PAPER:1", "ALLOW"},
                {"t", "50000", "0", ep, "0.0025", "LIVE:1,", "ALLOW"},
                {"t", "50000", "0", ep, "0.0025", "LIVE:1,LIVE:1", "ALLOW"},
                {"t", "50000", "0", ep, "0.0025", "LIVE:99999999999999999999", "ALLOW"},
                {"t", "50000", "0", ep, "0.0025", "LIVE:1", "allow"},
        };
        for (String[] b : bad) {
            TrialCostCap.Config c = TrialCostCap.parse(b[0], b[1], b[2], b[3], b[4], b[5], b[6]);
            assertThat(c.problem()).as(String.join("|", b)).isNotNull();
        }
        TrialCostCap.Config ok = TrialCostCap.parse("live-dynamic-20261129", "50000", "9954.18210375", ep, "0.0025",
                "LIVE:215, DYNAMIC:94", "REJECT");
        assertThat(ok.problem()).isNull();
        assertThat(ok.liveIds()).containsExactly(215L);
        assertThat(ok.dynamicIds()).containsExactly(94L);
        assertThat(ok.member("LIVE", 215L)).isTrue();
        assertThat(ok.member("DYNAMIC", 215L)).as("종류 분리").isFalse();
        assertThat(ok.rejectNonMembers()).isTrue();
        assertThat(ok.epoch().toString()).isEqualTo("2026-11-27T15:00:00Z");
    }
}
