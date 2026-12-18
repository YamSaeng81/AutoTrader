package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.*;
import com.cryptoautotrader.api.repository.*;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import java.time.Instant;
import java.util.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

/** 장애 관문·노출 판정과 DOWN 전용 분기 계약. */
class ExchangeOutageHoldTest {
    @Test void failedRequestHoldsButLatencyAloneDoesNot() {
        ExchangeOutageEntryHold hold = new ExchangeOutageEntryHold();
        hold.update("DEGRADED", 0);
        assertThat(hold.preCheckBlockReason()).isNull();
        hold.update("DEGRADED", 1);
        assertThat(hold.checkForEntry().code()).isEqualTo("EXCHANGE_OUTAGE_HOLD");
        hold.update("DOWN", 3);
        hold.update("DEGRADED", 0);
        assertThat(hold.preCheckBlockReason()).isNotNull();
        assertThat(hold.update("UP", 0)).isTrue();
        assertThat(hold.checkForEntry()).isNull();
    }
    @Test void allUnfinishedPositionsAndOrdersAreExposureAndReadFailureStops() {
        PositionRepository positions = mock(PositionRepository.class);
        OrderRepository orders = mock(OrderRepository.class);
        ExchangeExposureService exposure = new ExchangeExposureService(positions, orders);
        assertThat(exposure.hasExposure("LIVE", 1L)).isFalse();
        for (String state : List.of("OPEN", "CLOSING", "UNKNOWN")) {
            PositionEntity pos = new PositionEntity(); pos.setStatus(state);
            when(positions.findBySessionKindAndSessionId("LIVE", 1L)).thenReturn(List.of(pos));
            assertThat(exposure.hasExposure("LIVE", 1L)).isTrue();
        }
        when(positions.findBySessionKindAndSessionId("LIVE", 1L)).thenReturn(List.of());
        for (String state : OrderExecutionEngine.ACTIVE_STATES) {
            OrderEntity order = new OrderEntity(); order.setState(state);
            when(orders.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", 1L)).thenReturn(List.of(order));
            assertThat(exposure.hasExposure("LIVE", 1L)).as(state).isTrue();
        }
        OrderEntity historicalBuy = new OrderEntity(); historicalBuy.setState("FILLED"); historicalBuy.setSide("BUY");
        when(orders.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", 1L)).thenReturn(List.of(historicalBuy));
        assertThat(exposure.hasExposure("LIVE", 1L)).isFalse();
        when(positions.findBySessionKindAndSessionId("LIVE", 1L)).thenThrow(new IllegalStateException("조회 실패"));
        assertThat(exposure.hasExposure("LIVE", 1L)).isTrue();
    }
    @Test void flatLimitedLivePreservesStateAndStartedAtAndOnlyExposedSessionsAreStopped() {
        LiveTradingService service = mock(LiveTradingService.class, CALLS_REAL_METHODS);
        LiveTradingService proxy = mock(LiveTradingService.class);
        LiveTradingSessionRepository sessions = mock(LiveTradingSessionRepository.class);
        ExchangeExposureService exposure = mock(ExchangeExposureService.class);
        TelegramNotificationService telegram = mock(TelegramNotificationService.class);
        ExchangeOutageEntryHold hold = new ExchangeOutageEntryHold();
        ReflectionTestUtils.setField(service, "self", proxy);
        ReflectionTestUtils.setField(service, "sessionRepository", sessions);
        ReflectionTestUtils.setField(service, "exchangeExposureService", exposure);
        ReflectionTestUtils.setField(service, "exchangeOutageEntryHold", hold);
        ReflectionTestUtils.setField(service, "telegramService", telegram);
        ReflectionTestUtils.setField(service, "exchangeStoppedSessionIds", new HashSet<Long>());
        Instant started = Instant.parse("2026-12-10T06:02:00Z");
        LiveTradingSessionEntity flat = LiveTradingSessionEntity.builder().sessionType("REAL").strategyType("DAILY_SMA20")
                .status("RUNNING").startedAt(started).initialCapital(java.math.BigDecimal.ONE).totalAssetKrw(java.math.BigDecimal.ONE).build();
        ReflectionTestUtils.setField(flat, "id", 1L);
        LiveTradingSessionEntity exposed = LiveTradingSessionEntity.builder().sessionType("REAL").status("RUNNING").initialCapital(java.math.BigDecimal.ONE).totalAssetKrw(java.math.BigDecimal.ONE).build();
        ReflectionTestUtils.setField(exposed, "id", 2L);
        when(sessions.findByStatus("RUNNING")).thenReturn(List.of(flat, exposed));
        when(exposure.hasExposure("LIVE", 2L)).thenReturn(true);
        service.onExchangeDown(new ExchangeDownEvent(this, "시세 API 무응답"));
        verify(proxy, never()).stopOneForEmergency(1L, false);
        verify(proxy).stopOneForEmergency(2L, false);
        assertThat(flat.getStatus()).isEqualTo("RUNNING");
        assertThat(flat.getStartedAt()).isEqualTo(started);
        assertThat(hold.preCheckBlockReason()).isNotNull();
        hold.update("UP", 0);
        assertThat(flat.getStartedAt()).isEqualTo(started);
        assertThat(hold.preCheckBlockReason()).isNull();
    }
    @Test void liveBuyPrecheckUsesHoldAfterFd01() {
        LiveTradingService live = mock(LiveTradingService.class, CALLS_REAL_METHODS);
        OrderRepository orders = mock(OrderRepository.class);
        RiskManagementService risk = mock(RiskManagementService.class);
        EntryPauseService fd01 = mock(EntryPauseService.class);
        ExchangeOutageEntryHold hold = new ExchangeOutageEntryHold(); hold.hold();
        ReflectionTestUtils.setField(live, "orderRepository", orders);
        ReflectionTestUtils.setField(live, "riskManagementService", risk);
        ReflectionTestUtils.setField(live, "entryPauseService", fd01);
        ReflectionTestUtils.setField(live, "exchangeOutageEntryHold", hold);
        LiveTradingSessionEntity session = LiveTradingSessionEntity.builder().id(1L).sessionType("REAL").build();
        String blocked = ReflectionTestUtils.invokeMethod(live, "executeSessionBuy", session, "KRW-BTC",
                java.math.BigDecimal.ONE, "시험", null, "TREND", List.of(), null);
        assertThat(blocked).contains("시세 API");
        when(fd01.preCheckBlockReason()).thenReturn("FD01 우선");
        String first = ReflectionTestUtils.invokeMethod(live, "executeSessionBuy", session, "KRW-BTC",
                java.math.BigDecimal.ONE, "시험", null, "TREND", List.of(), null);
        assertThat(first).isEqualTo("FD01 우선");
    }

    @Test void recoveryEventReleasesSynchronouslyAndNotifiesOnce() {
        ExchangeOutageEntryHold hold = new ExchangeOutageEntryHold(); hold.hold();
        ExchangeOutageNotifications notifications = mock(ExchangeOutageNotifications.class);
        var listener = new ExchangeOutageRecoveryListener(hold, notifications);
        listener.onRecovered(new ExchangeRecoveredEvent(this, "DOWN"));
        listener.onRecovered(new ExchangeRecoveredEvent(this, "DOWN"));
        assertThat(hold.preCheckBlockReason()).isNull();
        verify(notifications, times(1)).released();
    }

}
