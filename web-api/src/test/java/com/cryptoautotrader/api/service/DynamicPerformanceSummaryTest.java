package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

class DynamicPerformanceSummaryTest {

    private DynamicSessionRepository sessionRepo;
    private PositionRepository positionRepo;
    private DynamicPerformanceSummaryService service;

    private static final Instant T0 = Instant.parse("2026-12-01T00:00:00Z");

    @BeforeEach
    void setUp() {
        sessionRepo = mock(DynamicSessionRepository.class);
        positionRepo = mock(PositionRepository.class);
        service = new DynamicPerformanceSummaryService(sessionRepo, positionRepo);

        // 저장소가 REAL·비DELETED 만 돌려준다. PAPER(2)·DELETED(3) 는 저장소 조건에서 빠진다.
        when(sessionRepo.findByTradingModeAndStatusNot("REAL", "DELETED")).thenReturn(List.of(
                session(1L, "REAL", "RUNNING", "100000"),
                session(4L, "REAL", "STOPPED", "100000")));
        when(positionRepo.findBySessionKindAndSessionId(eq("DYNAMIC"), eq(1L))).thenReturn(List.of(
                closed("1000", ExitReason.TAKE_PROFIT, T0.plusSeconds(3600)),
                closed("-400", ExitReason.STOP_LOSS, T0.plusSeconds(7200)),
                closed("0", ExitReason.ENTRY_REJECTED, T0.plusSeconds(7300)),
                closed("5000", ExitReason.TAKE_PROFIT, T0.minusSeconds(3600)),   // closedSince 이전
                open("200")));
        when(positionRepo.findBySessionKindAndSessionId(eq("DYNAMIC"), eq(4L))).thenReturn(List.of(
                closed("300", ExitReason.TAKE_PROFIT, T0.plusSeconds(100))));
    }

    @Test
    void liveFieldsUnchanged() {
        PerformanceSummaryResponse live = PerformanceSummaryResponse.builder()
                .totalInitialCapital(new BigDecimal("123")).totalPnl(new BigDecimal("7"))
                .totalTrades(3).winCount(2).sessions(List.of()).build();
        service.enrich(live, null);
        assertThat(live.getTotalInitialCapital()).isEqualByComparingTo("123");
        assertThat(live.getTotalPnl()).isEqualByComparingTo("7");
        assertThat(live.getTotalTrades()).isEqualTo(3);
        assertThat(live.getWinCount()).isEqualTo(2);
        assertThat(live.getSessions()).isEmpty();
        assertThat(live.getDynamicSummary()).isNotNull();
    }

    @Test
    void onlyRealNonDeletedSessionsAggregated() {
        PerformanceSummaryResponse r = PerformanceSummaryResponse.builder().build();
        service.enrich(r, null);
        assertThat(r.getDynamicRealSessions()).extracting(PerformanceSummaryResponse.SessionPerformance::getSessionId)
                .containsExactly(1L, 4L);
        var sum = r.getDynamicSummary();
        assertThat(sum.getSessionCount()).isEqualTo(2);
        assertThat(sum.getTotalInitialCapital()).isEqualByComparingTo("200000");
        // ENTRY_REJECTED 제외: 세션1 거래 3건(1000,-400,5000) + 세션4 1건
        assertThat(sum.getTotalTrades()).isEqualTo(4);
        assertThat(sum.getWinCount()).isEqualTo(3);
        assertThat(sum.getTotalRealizedPnl()).isEqualByComparingTo("5900");
        assertThat(sum.getTotalUnrealizedPnl()).isEqualByComparingTo("200");
        assertThat(sum.getTotalPnl()).isEqualByComparingTo("6100");
        assertThat(sum.getReturnRatePct()).isEqualByComparingTo("3.05");
        // PAPER·DELETED 세션과 DYN_PAPER 포지션은 조회조차 하지 않는다
        verify(sessionRepo).findByTradingModeAndStatusNot("REAL", "DELETED");
        verify(sessionRepo, never()).findAll();
        verify(positionRepo, never()).findBySessionKindAndSessionId(eq("DYNAMIC"), eq(2L));
        verify(positionRepo, never()).findBySessionKindAndSessionId(eq("DYNAMIC"), eq(3L));
        verify(positionRepo, never()).findBySessionKindAndSessionId(eq("DYN_PAPER"), anyLong());
    }

    @Test
    void closedSinceFilterApplied() {
        PerformanceSummaryResponse r = PerformanceSummaryResponse.builder().build();
        service.enrich(r, T0);
        var s1 = r.getDynamicRealSessions().get(0);
        assertThat(s1.getTotalTrades()).isEqualTo(2);
        assertThat(s1.getRealizedPnl()).isEqualByComparingTo("600");
        assertThat(s1.getWinRatePct()).isEqualByComparingTo("50.0");
        assertThat(r.getDynamicSummary().getTotalTrades()).isEqualTo(3);
    }

    @Test
    void entryRejectedNotCountedAsTrade() {
        when(positionRepo.findBySessionKindAndSessionId(eq("DYNAMIC"), eq(4L))).thenReturn(List.of(
                closed("0", ExitReason.ENTRY_REJECTED, T0)));
        PerformanceSummaryResponse r = PerformanceSummaryResponse.builder().build();
        service.enrich(r, null);
        assertThat(r.getDynamicRealSessions().get(1).getTotalTrades()).isZero();
        assertThat(r.getDynamicRealSessions().get(1).getWinRatePct()).isEqualByComparingTo("0");
    }

    private static DynamicSessionEntity session(long id, String mode, String status, String capital) {
        return DynamicSessionEntity.builder().id(id).tradingMode(mode).status(status)
                .strategyType("TEST").timeframe("M60").initialCapital(new BigDecimal(capital)).build();
    }

    private static PositionEntity closed(String pnl, ExitReason reason, Instant closedAt) {
        PositionEntity p = PositionEntity.builder().status("CLOSED").sessionKind("DYNAMIC")
                .realizedPnl(new BigDecimal(pnl)).closedAt(closedAt).build();
        p.setExitReason(reason);
        return p;
    }

    private static PositionEntity open(String unrealized) {
        return PositionEntity.builder().status("OPEN").sessionKind("DYNAMIC")
                .unrealizedPnl(new BigDecimal(unrealized)).build();
    }
}
