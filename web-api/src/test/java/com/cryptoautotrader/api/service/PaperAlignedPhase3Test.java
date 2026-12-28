package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.RiskCheckResult;
import com.cryptoautotrader.core.risk.RiskEngine;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * {@link PaperTradingService} Phase 3 — {@link PaperAlignedRiskGuard} · {@link PaperAlignedSettlement} 단위 검증.
 */
class PaperAlignedPhase3Test {

    @Test
    @DisplayName("(1) PaperAlignedRiskGuard: MDD 피크 영속화(올리기만) 및 서킷 브레이커 호출 계약")
    void circuitBreakerPersistsRaisedPeakOnly() {
        VirtualBalanceRepository balanceRepo = mock(VirtualBalanceRepository.class);
        PaperPositionRepository posRepo = mock(PaperPositionRepository.class);
        RiskManagementService riskService = mock(RiskManagementService.class);
        PaperAlignedRiskGuard guard = new PaperAlignedRiskGuard(balanceRepo, posRepo, riskService);

        VirtualBalanceEntity s = VirtualBalanceEntity.builder()
                .id(10L).initialCapital(new BigDecimal("1000000")).totalKrw(new BigDecimal("1100000"))
                .availableKrw(new BigDecimal("1100000")).build();
        when(posRepo.findBySessionIdAndStatus(10L, "CLOSED")).thenReturn(List.of());
        when(balanceRepo.findMddPeakKrw(10L)).thenReturn(new BigDecimal("1050000.00"));
        CircuitBreakerResult okCb = mock(CircuitBreakerResult.class);
        when(okCb.isTriggered()).thenReturn(false);
        when(riskService.checkCircuitBreakerFromValues(any(), any(), any(), any())).thenReturn(okCb);

        Map<Long, BigDecimal> peakMap = new ConcurrentHashMap<>();
        Map<Long, BigDecimal> persistedMap = new ConcurrentHashMap<>();
        CircuitBreakerResult res = guard.alignedCircuitBreaker(s, peakMap, persistedMap, null);

        assertThat(res.isTriggered()).isFalse();
        assertThat(peakMap.get(10L)).isEqualByComparingTo("1100000");
        assertThat(persistedMap.get(10L)).isEqualByComparingTo("1100000.00");
        verify(balanceRepo).raiseMddPeakKrw(eq(10L), eq(new BigDecimal("1100000.00")));
    }

    @Test
    @DisplayName("(2) PaperAlignedRiskGuard: risk_config 미존재·초기자본 0 차단 및 일/주/월 gross loss 산출")
    void alignedRiskCheckGuardsAndGrossLoss() {
        VirtualBalanceRepository balanceRepo = mock(VirtualBalanceRepository.class);
        PaperPositionRepository posRepo = mock(PaperPositionRepository.class);
        RiskManagementService riskService = mock(RiskManagementService.class);
        PaperAlignedRiskGuard guard = new PaperAlignedRiskGuard(balanceRepo, posRepo, riskService);

        VirtualBalanceEntity s = VirtualBalanceEntity.builder()
                .id(11L).initialCapital(new BigDecimal("1000000")).availableKrw(new BigDecimal("800000"))
                .totalKrw(new BigDecimal("950000")).build();

        when(riskService.hasRiskConfig()).thenReturn(false);
        assertThat(guard.alignedRiskCheck(s, null, null).isApproved()).isFalse();

        when(riskService.hasRiskConfig()).thenReturn(true);
        RiskEngine engine = mock(RiskEngine.class);
        when(riskService.riskEngineForPaper()).thenReturn(engine);
        when(engine.check(any(), any(), any(), eq(1), any(), any())).thenReturn(RiskCheckResult.approve());

        Instant now = Instant.parse("2026-12-28T00:00:00Z");
        PaperPositionEntity loss1 = PaperPositionEntity.builder()
                .realizedPnl(new BigDecimal("-20000")).closedAt(now.minus(2, ChronoUnit.HOURS)).build();
        PaperPositionEntity gain1 = PaperPositionEntity.builder()
                .realizedPnl(new BigDecimal("50000")).closedAt(now.minus(1, ChronoUnit.HOURS)).build();
        when(posRepo.findBySessionIdAndStatus(11L, "CLOSED")).thenReturn(List.of(loss1, gain1));
        when(posRepo.findBySessionIdAndStatus(11L, "OPEN")).thenReturn(List.of(PaperPositionEntity.builder().build()));

        EntryClock fixedClock = mock(EntryClock.class);
        when(fixedClock.now()).thenReturn(now);
        RiskCheckResult ok = guard.alignedRiskCheck(s, fixedClock, null);
        assertThat(ok.isApproved()).isTrue();
        // 손실만 합산(20,000 / 1,000,000 = 2.0000%)
        verify(engine).check(
                eq(new BigDecimal("2.0000")), eq(new BigDecimal("2.0000")), eq(new BigDecimal("2.0000")),
                eq(1), eq(new BigDecimal("20.0000")), eq(new BigDecimal("5.0000")));
    }

    @Test
    @DisplayName("(3) PaperAlignedRiskGuard: alignedSpikeRate 30초 창 급변율 계산")
    void alignedSpikeRateMatchesOriginalFormula() {
        Deque<long[]> history = new ArrayDeque<>();
        long t0 = 100_000L;
        history.addLast(new long[]{t0, 100_000_000_000L});       // 1000
        assertThat(PaperAlignedRiskGuard.alignedSpikeRate(history, t0)).isEqualByComparingTo("0");

        history.addLast(new long[]{t0 + 10_000L, 98_000_000_000L}); // 980 (-2.0%)
        assertThat(PaperAlignedRiskGuard.alignedSpikeRate(history, t0 + 10_000L))
                .isEqualByComparingTo("-2.000000");
    }

    @Test
    @DisplayName("(4) PaperAlignedSettlement: 보호 66세션(#522..#587) 정지 요청은 조회·잠금 전에 즉시 거절된다")
    void protectedPaperStopIsRejectedImmediately() {
        PaperAlignedSettlement settlement = new PaperAlignedSettlement(
                mock(VirtualBalanceRepository.class), mock(PaperPositionRepository.class),
                mock(TelegramNotificationService.class), mock(OptimisticRetry.class),
                mock(RiskManagementService.class));
        PaperAlignedSettlement.Context ctx = new PaperAlignedSettlement.Context(
                new ConcurrentHashMap<>(), new ConcurrentHashMap<>(), new ConcurrentHashMap<>(),
                new ConcurrentHashMap<>(), new ConcurrentHashMap<>(), new ConcurrentHashMap<>(),
                new ConcurrentHashMap<>(), new ConcurrentHashMap<>(), new ConcurrentHashMap<>(),
                Set::of, System::currentTimeMillis, null, null, c -> BigDecimal.ZERO, id -> 0L,
                (pos, px, s, why, r) -> {});

        assertThatThrownBy(() -> settlement.stopWithOutcome(522L, ctx))
                .isInstanceOf(SessionDeletionGuard.DeletionBlockedException.class);
        assertThatThrownBy(() -> settlement.stopWithOutcome(587L, ctx))
                .isInstanceOf(SessionDeletionGuard.DeletionBlockedException.class);
    }

    @Test
    @DisplayName("(5) PaperAlignedSettlement: alignedPriceExits 익절 우선 순서 및 markClosingInTx CLOSING 전환")
    void alignedPriceExitsTakeProfitFirstAndMarkClosing() {
        VirtualBalanceRepository balanceRepo = mock(VirtualBalanceRepository.class);
        PaperPositionRepository posRepo = mock(PaperPositionRepository.class);
        OptimisticRetry retry = mock(OptimisticRetry.class);
        RiskManagementService riskService = mock(RiskManagementService.class);
        when(riskService.getExitRuleChecker()).thenReturn(new ExitRuleChecker(ExitRuleConfig.defaults()));
        when(retry.inNewTransaction(any(), any())).thenAnswer(inv -> {
            org.springframework.transaction.support.TransactionCallback<?> cb = inv.getArgument(1);
            return cb.doInTransaction(null);
        });

        PaperAlignedSettlement settlement = new PaperAlignedSettlement(
                balanceRepo, posRepo, mock(TelegramNotificationService.class), retry, riskService);

        VirtualBalanceEntity s = VirtualBalanceEntity.builder()
                .id(20L).coinPair("KRW-BTC").status("RUNNING").maxHoldHours(0)
                .strategyParams(Map.of(PaperExecutionMode.KEY, PaperExecutionMode.LIVE_ALIGNED)).build();
        PaperPositionEntity pos = PaperPositionEntity.builder()
                .id(200L).sessionId(20L).coinPair("KRW-BTC").status("OPEN")
                .avgPrice(new BigDecimal("1000")).takeProfitPrice(new BigDecimal("1050"))
                .stopLossPrice(new BigDecimal("950")).openedAt(Instant.now()).build();
        when(posRepo.findById(200L)).thenReturn(Optional.of(pos));
        when(balanceRepo.findById(20L)).thenReturn(Optional.of(s));

        AtomicReference<ExitReason> closedReason = new AtomicReference<>();
        Map<Long, Instant> decidedAt = new ConcurrentHashMap<>();
        Map<String, Set<Long>> byCoin = new ConcurrentHashMap<>();
        PaperAlignedSettlement.Context ctx = new PaperAlignedSettlement.Context(
                new ConcurrentHashMap<>(), decidedAt, byCoin,
                new ConcurrentHashMap<>(), new ConcurrentHashMap<>(), new ConcurrentHashMap<>(),
                new ConcurrentHashMap<>(), new ConcurrentHashMap<>(), new ConcurrentHashMap<>(),
                Set::of, System::currentTimeMillis, null, null, c -> BigDecimal.ZERO, id -> 0L,
                (p, px, ses, why, r) -> closedReason.set(r));

        boolean exited = settlement.alignedPriceExits(s, pos, new BigDecimal("1060"), "", ctx);
        assertThat(exited).isTrue();
        assertThat(closedReason.get()).isEqualTo(ExitReason.TAKE_PROFIT);

        // markClosingInTx 검증
        settlement.markClosingInTx(pos, ExitReason.FORCED_STOP, "정지 — 유효 시세 없음", ctx);
        assertThat(pos.getStatus()).isEqualTo("CLOSING");
        assertThat(pos.getExitReason()).isEqualTo(ExitReason.FORCED_STOP);
        assertThat(pos.getExitDecidedAt()).isNotNull();
        assertThat(byCoin.get("KRW-BTC")).contains(200L);
    }

    @Test
    @DisplayName("(6) isAligned 는 잘못된 executionMode 값에서 IllegalStateException 을 삼키고 false 로 격리한다")
    void isAlignedIsolatesInvalidExecutionMode() {
        VirtualBalanceEntity bad = VirtualBalanceEntity.builder()
                .id(99L).strategyParams(Map.of(PaperExecutionMode.KEY, "INVALID_UNKNOWN_MODE")).build();
        VirtualBalanceEntity aligned = VirtualBalanceEntity.builder()
                .id(100L).strategyParams(Map.of(PaperExecutionMode.KEY, PaperExecutionMode.LIVE_ALIGNED)).build();
        assertThat(PaperTradingService.isAligned(bad)).isFalse();
        assertThat(PaperTradingService.isAligned(null)).isFalse();
        assertThat(PaperTradingService.isAligned(aligned)).isTrue();
    }
}
