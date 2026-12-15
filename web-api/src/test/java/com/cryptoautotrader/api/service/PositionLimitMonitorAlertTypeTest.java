package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * FD04 최종 마감 (2026-12-15): {@link PositionLimitMonitor}의 포지션 한도 판정 불가 경보가
 * 세션 종류에 따라 재시도 대상({@code LIVE_EMERGENCY} / {@code DYN_EMERGENCY})으로 분기 발송되고,
 * 판정 재개 회복 안내는 일반 알림({@code CUSTOM})을 유지하는지 검증한다.
 */
@DisplayName("FD04 — PositionLimitMonitor 판정 불가 경보 유형 분기 및 회복 안내 유지")
class PositionLimitMonitorAlertTypeTest {

    private PositionLimitGuard guard;
    private TelegramNotificationService telegram;
    private PositionLimitMonitor monitor;

    @BeforeEach
    void setUp() {
        guard = mock(PositionLimitGuard.class);
        telegram = mock(TelegramNotificationService.class);
        monitor = new PositionLimitMonitor(
                guard,
                mock(LiveTradingService.class),
                mock(DynamicTradingService.class),
                mock(LiveTradingSessionRepository.class),
                mock(DynamicSessionRepository.class));
        ReflectionTestUtils.setField(monitor, "telegram", telegram);
        ReflectionTestUtils.setField(monitor, "unjudgedAlertSeconds", 180L);
        when(guard.pendingBreaches()).thenReturn(List.of());
    }

    private static PositionLimitGuard.Evaluation eval(long posId, String kind, long sessionId, String coin, String code) {
        return new PositionLimitGuard.Evaluation(
                posId, kind, sessionId, coin,
                new BigDecimal("10000"), new BigDecimal("10000"), new BigDecimal("10000"), "ENTRY_ALLOC",
                new BigDecimal("10000"), "NONE", code, "테스트 상세", false);
    }

    @Test
    @DisplayName("LIVE 판정 불가 180초 초과 시 LIVE_EMERGENCY로 1회 발송하고, 회복 시 CUSTOM으로 안내한다")
    void liveUnjudgedUsesLiveEmergencyAndRecoveryUsesCustom() {
        Instant t0 = Instant.parse("2026-12-15T04:00:00Z");
        when(guard.evaluateAll(any())).thenReturn(List.of(
                eval(101L, "LIVE", 216L, "KRW-BTC", PositionLimitGuard.MARK_UNAVAILABLE)));

        // 최초 감지 — 아직 180초 미만이라 경보 없음
        monitor.runOnce(t0);
        verify(telegram, never()).notifyLiveEmergency(any());
        verify(telegram, never()).notifyDynamicEmergency(any());
        verify(telegram, never()).sendCustomNotification(any());

        // 180초 도달 — LIVE_EMERGENCY 1회 발송
        monitor.runOnce(t0.plusSeconds(180));
        verify(telegram, times(1)).notifyLiveEmergency(contains("LIVE#216"));
        verify(telegram, never()).notifyDynamicEmergency(any());
        verify(telegram, never()).sendCustomNotification(any());

        // 지속 중 중복 발송 없음
        monitor.runOnce(t0.plusSeconds(240));
        verify(telegram, times(1)).notifyLiveEmergency(any());

        // 정상 판정 재개 — 회복 안내는 CUSTOM 유지
        when(guard.evaluateAll(any())).thenReturn(List.of(
                eval(101L, "LIVE", 216L, "KRW-BTC", null)));
        monitor.runOnce(t0.plusSeconds(300));
        verify(telegram, times(1)).sendCustomNotification(contains("판정 재개"));
        verify(telegram, times(1)).notifyLiveEmergency(any());
    }

    @Test
    @DisplayName("DYNAMIC 판정 불가 180초 초과 시 DYN_EMERGENCY로 1회 발송하고, 회복 시 CUSTOM으로 안내한다")
    void dynamicUnjudgedUsesDynamicEmergencyAndRecoveryUsesCustom() {
        Instant t0 = Instant.parse("2026-12-15T04:00:00Z");
        when(guard.evaluateAll(any())).thenReturn(List.of(
                eval(202L, "DYNAMIC", 95L, "KRW-ETH", PositionLimitGuard.MARK_STALE)));

        monitor.runOnce(t0);
        monitor.runOnce(t0.plusSeconds(180));

        verify(telegram, times(1)).notifyDynamicEmergency(contains("DYNAMIC#95"));
        verify(telegram, never()).notifyLiveEmergency(any());
        verify(telegram, never()).sendCustomNotification(any());

        // 정상 판정 재개 — 회복 안내는 CUSTOM 유지
        when(guard.evaluateAll(any())).thenReturn(List.of(
                eval(202L, "DYNAMIC", 95L, "KRW-ETH", null)));
        monitor.runOnce(t0.plusSeconds(210));
        verify(telegram, times(1)).sendCustomNotification(contains("판정 재개"));
        verify(telegram, times(1)).notifyDynamicEmergency(any());
    }
}
