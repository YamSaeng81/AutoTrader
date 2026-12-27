package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.Mockito.*;

/** PaperTradingService 분해 Phase 1 — 조회·진단·삭제 위임, 격리 수준, 삭제 보호, 수식 동등성, 10-인자 폴백. */
class PaperSessionPhase1DecompositionTest {

    VirtualBalanceRepository balanceRepo;
    PaperPositionRepository positionRepo;
    PaperOrderRepository orderRepo;
    MarketDataCacheRepository cacheRepo;
    PaperTradingService service;

    @BeforeEach
    void setUp() {
        balanceRepo = mock(VirtualBalanceRepository.class);
        positionRepo = mock(PaperPositionRepository.class);
        orderRepo = mock(PaperOrderRepository.class);
        cacheRepo = mock(MarketDataCacheRepository.class);
        service = new PaperTradingService(balanceRepo, positionRepo, orderRepo, cacheRepo,
                mock(TelegramNotificationService.class), mock(OptimisticRetry.class), mock(RulesetRegistry.class),
                mock(StrategyLogRepository.class), mock(RiskManagementService.class), mock(StrategyEnablementGate.class));
    }

    private static VirtualBalanceEntity session(long id) {
        VirtualBalanceEntity s = new VirtualBalanceEntity();
        s.setId(id);
        s.setStatus("STOPPED");
        s.setInitialCapital(new BigDecimal("1000"));
        return s;
    }

    @Test
    void 조회_진단은_Spring_쿼리서비스로_위임된다() {
        PaperSessionQueryService q = mock(PaperSessionQueryService.class);
        ReflectionTestUtils.setField(service, "paperSessionQueryService", q);
        PaperTradingService.SessionValuation v = new PaperTradingService.SessionValuation(session(1), 2);
        when(q.getSessionValuation(1L)).thenReturn(v);
        when(q.listSessionValuations()).thenReturn(List.of(v));
        PerformanceSummaryResponse perf = PerformanceSummaryResponse.builder().build();
        when(q.getOverallPerformance()).thenReturn(perf);
        when(q.getOpenPositions(1L)).thenReturn(List.of());
        when(q.pendingCloseCount(1L)).thenReturn(2L);

        assertThat(service.getSessionValuation(1L)).isSameAs(v);
        assertThat(service.listSessionValuations()).containsExactly(v);
        assertThat(service.getOverallPerformance()).isSameAs(perf);
        assertThat(service.getOpenPositions(1L)).isEmpty();
        assertThat(service.pendingCloseCount(1L)).isEqualTo(2L);
        verifyNoInteractions(balanceRepo, positionRepo);
    }

    @Test
    void 삭제는_Spring_삭제서비스로_위임된다() {
        PaperSessionDeletionService d = mock(PaperSessionDeletionService.class);
        ReflectionTestUtils.setField(service, "paperSessionDeletionService", d);
        service.deleteSession(9L);
        service.bulkDeleteSessions(List.of(9L, 10L));
        verify(d).deleteSession(9L);
        verify(d).bulkDeleteSessions(List.of(9L, 10L));
        verifyNoInteractions(orderRepo, positionRepo, balanceRepo);
    }

    @Test
    void REPEATABLE_READ_읽기전용_격리수준이_두_클래스에서_유지된다() throws Exception {
        for (Class<?> c : List.of(PaperTradingService.class, PaperSessionQueryService.class)) {
            for (String m : List.of("getSessionValuation", "listSessionValuations", "getOverallPerformance")) {
                Transactional t = Arrays.stream(c.getMethods()).filter(x -> x.getName().equals(m)).findFirst()
                        .orElseThrow().getAnnotation(Transactional.class);
                assertThat(t).as(c.getSimpleName() + "." + m).isNotNull();
                assertThat(t.readOnly()).isTrue();
                assertThat(t.isolation()).isEqualTo(Isolation.REPEATABLE_READ);
            }
        }
        assertThat(PaperSessionDeletionService.class.getMethod("deleteSession", Long.class)
                .getAnnotation(Transactional.class).readOnly()).isFalse();
    }

    @Test
    void 보호_66세션_삭제는_거절되고_아무것도_지우지_않는다() {
        JdbcTemplate jdbc = mock(JdbcTemplate.class);
        PaperSessionDeletionService d = new PaperSessionDeletionService(balanceRepo, positionRepo, orderRepo, new SessionDeletionGuard(jdbc));
        for (long id = 522; id <= 587; id++) {
            long fid = id;
            assertThatThrownBy(() -> d.deleteSession(fid)).isInstanceOf(IllegalStateException.class);
        }
        assertThatThrownBy(() -> d.bulkDeleteSessions(List.of(600L, 522L))).isInstanceOf(IllegalStateException.class);
        verifyNoInteractions(jdbc, orderRepo, positionRepo, balanceRepo);
    }

    @Test
    void 다건삭제_중복제거_NULL원소_빈목록() {
        SessionDeletionGuard guard = mock(SessionDeletionGuard.class);
        PaperSessionDeletionService d = new PaperSessionDeletionService(balanceRepo, positionRepo, orderRepo, guard);

        d.bulkDeleteSessions(List.of(700L, 701L, 700L));
        verify(guard).requireNoProtectedPaper(List.of(700L, 701L));
        verify(guard).lockAndRequireDeletablePaper(List.of(700L, 701L));
        verify(orderRepo).deleteBySessionIdIn(List.of(700L, 701L));
        verify(positionRepo).deleteBySessionIdIn(List.of(700L, 701L));
        verify(balanceRepo).deleteAllByIdInBatch(List.of(700L, 701L));

        clearInvocations(guard, orderRepo, positionRepo, balanceRepo);
        assertThatThrownBy(() -> d.bulkDeleteSessions(Arrays.asList(700L, null))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> d.bulkDeleteSessions(List.of())).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> d.bulkDeleteSessions(null)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> d.deleteSession(null)).isInstanceOf(IllegalArgumentException.class);
        verifyNoInteractions(guard, orderRepo, positionRepo, balanceRepo);
    }

    @Test
    void 단건삭제_검증순서_유지() {
        SessionDeletionGuard guard = mock(SessionDeletionGuard.class);
        PaperSessionDeletionService d = new PaperSessionDeletionService(balanceRepo, positionRepo, orderRepo, guard);
        d.deleteSession(700L);
        var in = inOrder(guard, orderRepo, positionRepo, balanceRepo);
        in.verify(guard).requireNoProtectedPaper(List.of(700L));
        in.verify(guard).lockAndRequireDeletablePaper(List.of(700L));
        in.verify(orderRepo).deleteBySessionId(700L);
        in.verify(positionRepo).deleteBySessionId(700L);
        in.verify(balanceRepo).deleteById(700L);
    }

    private static PaperPositionEntity closed(String pnl, long sec) {
        return PaperPositionEntity.builder().status("CLOSED").entryPrice(new BigDecimal("100")).size(BigDecimal.ONE)
                .realizedPnl(new BigDecimal(pnl)).closedAt(Instant.ofEpochSecond(sec)).build();
    }

    @Test
    void 위험지표_수식_동등성() {
        PaperSessionQueryService q = new PaperSessionQueryService(balanceRepo, positionRepo, orderRepo, cacheRepo);
        // 입력 순서를 섞어도 closedAt 순으로 계산한다: 수익률 +10, -5, +20 (%)
        List<PaperPositionEntity> list = new ArrayList<>(List.of(closed("20", 3), closed("10", 1), closed("-5", 2)));
        PaperSessionQueryService.RiskMetrics m = q.computeRiskMetrics(list, new BigDecimal("1000"));

        double avg = 25.0 / 3;
        double std = Math.sqrt(((10 - avg) * (10 - avg) + (-5 - avg) * (-5 - avg) + (20 - avg) * (20 - avg)) / 3);
        double mdd = (1005.0 - 1010.0) / 1010.0 * 100.0;
        assertThat(m.mddPct).isEqualByComparingTo("-0.50");
        assertThat(m.sharpeRatio).isEqualByComparingTo(BigDecimal.valueOf(avg / std).setScale(4, java.math.RoundingMode.HALF_UP));
        assertThat(m.sharpeRatio).isEqualByComparingTo("0.8111");
        assertThat(m.sortinoRatio).isNull(); // 손실 1건 → 모집단 표준편차 0
        assertThat(m.calmarRatio).isEqualByComparingTo(BigDecimal.valueOf(avg / Math.abs(mdd)).setScale(4, java.math.RoundingMode.HALF_UP));
        assertThat(m.winLossRatio).isEqualByComparingTo("3.0000");
        assertThat(m.avgProfitPct).isEqualByComparingTo("15.00");
        assertThat(m.avgLossPct).isEqualByComparingTo("-5.00");
        assertThat(m.maxConsecutiveLoss).isEqualTo(1);
        assertThat(q.stdDevPopulation(List.of(1.0), 1.0)).isZero();

        // 성과 요약 승률·PF 성격 지표(전체 경로)
        VirtualBalanceEntity s = session(1);
        s.setRealizedPnl(new BigDecimal("25"));
        when(balanceRepo.findAllByOrderByIdDesc()).thenReturn(List.of(s));
        when(positionRepo.findBySessionId(1L)).thenReturn(list);
        PerformanceSummaryResponse r = q.getOverallPerformance();
        assertThat(r.getWinCount()).isEqualTo(2);
        assertThat(r.getTotalTrades()).isEqualTo(3);
        assertThat(r.getWinRatePct()).isEqualByComparingTo("66.7");
        assertThat(r.getWinLossRatio()).isEqualByComparingTo("3.0000");
        assertThat(r.getReturnRatePct()).isEqualByComparingTo("2.50");
    }

    @Test
    void Spring_없는_10인자_생성자에서_폴백_생성된다() {
        VirtualBalanceEntity s = session(5);
        when(balanceRepo.findById(5L)).thenReturn(Optional.of(s));
        when(balanceRepo.findAllByOrderByIdDesc()).thenReturn(List.of(s));
        when(positionRepo.countClosingPerSession()).thenReturn(List.<Object[]>of(new Object[]{5L, 3L}));
        when(positionRepo.findBySessionIdAndStatus(5L, "CLOSING")).thenReturn(List.of(new PaperPositionEntity()));

        assertThat(service.getSessionBalance(5L)).isSameAs(s);
        assertThat(service.getSessionValuation(5L).pendingCloseCount()).isEqualTo(1);
        assertThat(service.listSessionValuations().get(0).pendingCloseCount()).isEqualTo(3);
        assertThat(service.pendingCloseCount(5L)).isEqualTo(1);
        assertThatThrownBy(() -> service.getSessionBalance(99L)).isInstanceOf(IllegalArgumentException.class)
                .hasMessage("세션을 찾을 수 없습니다: id=99");

        // 삭제 폴백: 필드 주입된 삭제 보호를 그대로 넘긴다
        SessionDeletionGuard guard = mock(SessionDeletionGuard.class);
        ReflectionTestUtils.setField(service, "sessionDeletionGuard", guard);
        service.deleteSession(5L);
        verify(guard).requireNoProtectedPaper(List.of(5L));
        verify(balanceRepo).deleteById(5L);
        verify(guard, never()).requireDeletableSession(any(), any(), any(), any(), anyLong());
        verify(orderRepo, never()).deleteBySessionIdIn(anyList());
    }
}
