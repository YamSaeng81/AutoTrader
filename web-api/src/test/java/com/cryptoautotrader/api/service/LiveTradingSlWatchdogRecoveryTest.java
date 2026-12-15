package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 2026-08-06 신규(P2) — §9 SL 미점검 워치독이 <b>경보만 보내던 것</b>에서
 * <b>그 코인 하나만 즉시 REST로 강제 복구를 시도</b>하도록 바꾼 변경의 회귀 테스트.
 *
 * <p>배경: {@code pollRestTickerFallback}의 전역 WS 폴백은 {@code isWsUnhealthy}(전역 틱
 * 신선도)로만 판단해, 다른 코인은 계속 틱이 오는데 <b>이 세션의 코인만</b> 조용히 구독이
 * 끊기면 발동하지 않는다. 그 사각지대에서 {@code warnStaleSlCheck}는 그동안 경보만 보내고
 * 사람이 조치할 때까지 SL 감시가 비어 있었다. 이제 {@link LiveTradingService#forceRefreshPrice}로
 * 즉시 그 코인만 REST 시세를 당겨와 {@code RealtimePriceEvent}를 발행한다(정상 WS 틱과
 * 동일 경로 — throttle·SL/TP 판정 로직을 그대로 탄다).</p>
 */
class LiveTradingSlWatchdogRecoveryTest extends IntegrationTestBase {

    @Autowired
    private LiveTradingService liveTradingService;

    @Autowired
    private LiveTradingSessionRepository sessionRepository;

    @Autowired
    private PositionRepository positionRepository;

    @MockBean
    private UpbitRestClient upbitRestClient;

    @MockBean
    private TelegramNotificationService telegramService;

    @BeforeEach
    @AfterEach
    void cleanup() {
        positionRepository.deleteAll();
        sessionRepository.deleteAll();
        slAlertCooldown().clear();
        lastSlCheckAt().clear();
    }

    private LiveTradingSessionEntity newRunningSession() {
        LiveTradingSessionEntity s = LiveTradingSessionEntity.builder()
                .sessionType("REAL")
                .strategyType("COMPOSITE_BREAKOUT")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .initialCapital(new BigDecimal("10000.00"))
                .availableKrw(new BigDecimal("2000.00"))
                .totalAssetKrw(new BigDecimal("10000.00"))
                .investRatio(new BigDecimal("0.8000"))
                .status("RUNNING")
                .maxHoldHours(0)
                .build();
        return sessionRepository.saveAndFlush(s);
    }

    private PositionEntity openPosition(Long sessionId) {
        return positionRepository.saveAndFlush(PositionEntity.builder()
                .coinPair("KRW-BTC").side("BUY")
                .entryPrice(new BigDecimal("90000000")).avgPrice(new BigDecimal("90000000"))
                .size(new BigDecimal("0.00008889")).investedKrw(new BigDecimal("8000"))
                .status("OPEN").sessionId(sessionId).sessionKind("LIVE")
                .build());
    }

    @SuppressWarnings("unchecked")
    private Map<Long, Instant> lastSlCheckAt() {
        return (Map<Long, Instant>) ReflectionTestUtils.getField(liveTradingService, "lastSlCheckAt");
    }

    @SuppressWarnings("unchecked")
    private Map<Long, LiveTradingService.SlAlertRecord> slAlertCooldown() {
        return (Map<Long, LiveTradingService.SlAlertRecord>) ReflectionTestUtils.getField(liveTradingService, "slAlertCooldown");
    }

    // ── forceRefreshPrice 단위 동작 ──────────────────────────────────

    @Test
    @DisplayName("forceRefreshPrice: REST 시세 조회 성공(신선한 체결 시각) 시 PUBLISHED 반환 — ~~true~~ (N02 보완)")
    void forceRefreshPrice_succeeds() throws Exception {
        // N02 보완(2026-11-01): 반환이 boolean → 조회·발행 결과. ~~기대 true~~ → 신선한 체결 시각이 있는 응답이면 PUBLISHED.
        when(upbitRestClient.getTicker("KRW-BTC")).thenReturn(List.of(
                Map.of("market", "KRW-BTC", "trade_price", "91000000", "trade_timestamp", System.currentTimeMillis())));

        ForceRefreshResult result = liveTradingService.forceRefreshPrice("KRW-BTC");

        assertThat(result.outcome()).isEqualTo(ForceRefreshResult.Outcome.PUBLISHED);
    }

    @Test
    @DisplayName("forceRefreshPrice: 거래소 API 오류 시 false 반환 (예외를 삼키고 다음 주기로 넘김)")
    void forceRefreshPrice_returnsFalse_onException() throws Exception {
        when(upbitRestClient.getTicker("KRW-BTC")).thenThrow(new RuntimeException("Upbit API timeout"));

        ForceRefreshResult result = liveTradingService.forceRefreshPrice("KRW-BTC");

        assertThat(result.outcome()).as("~~false~~ → FAILED (N02 보완)").isEqualTo(ForceRefreshResult.Outcome.FAILED);
    }

    @Test
    @DisplayName("forceRefreshPrice: 응답이 비어있으면 false 반환")
    void forceRefreshPrice_returnsFalse_onEmptyResponse() throws Exception {
        when(upbitRestClient.getTicker("KRW-BTC")).thenReturn(List.of());

        ForceRefreshResult result = liveTradingService.forceRefreshPrice("KRW-BTC");

        assertThat(result.outcome()).as("~~false~~ → FAILED (N02 보완)").isEqualTo(ForceRefreshResult.Outcome.FAILED);
    }

    // ── warnStaleSlCheck 통합 — 알림 문구로 복구 성공/실패 구분 ──────────────

    @Test
    @DisplayName("warnStaleSlCheck: SL 미점검 감지 시 강제 갱신을 시도하고 발행 문구를 보낸다 — ~~재개 성공 문구~~ (N02 보완)")
    void warnStaleSlCheck_attemptsRecovery_andReportsSuccess() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));

        when(upbitRestClient.getTicker(anyString())).thenReturn(List.of(
                Map.of("market", "KRW-BTC", "trade_price", "91000000", "trade_timestamp", System.currentTimeMillis())));

        liveTradingService.warnStaleSlCheck();

        // N02 보완(2026-11-01): 발행은 점검 재개가 아니다 — "재개했습니다"라고 말하지 않는다. 실제 점검 확인은 SlWatchdogFreshnessTest.
        verify(telegramService).notifyLiveEmergency(
                argThat(msg -> msg.contains("강제 갱신") && msg.contains("발행") && !msg.contains("재개했습니다")
                        && msg.contains("세션 " + session.getId())));
        verify(telegramService, never()).sendCustomNotification(any());
    }

    @Test
    @DisplayName("warnStaleSlCheck: 강제 복구 자체가 실패하면 사람 개입이 필요하다는 문구를 보낸다")
    void warnStaleSlCheck_reportsFailure_whenRecoveryFails() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));

        when(upbitRestClient.getTicker(anyString())).thenThrow(new RuntimeException("Upbit API timeout"));

        liveTradingService.warnStaleSlCheck();

        verify(telegramService).notifyLiveEmergency(
                argThat(msg -> msg.contains("자동 복구도 실패")));
        verify(telegramService, never()).sendCustomNotification(any());
    }

    @Test
    @DisplayName("warnStaleSlCheck: 방금 점검된 세션은 건드리지 않는다 (오탐 방지 회귀)")
    void warnStaleSlCheck_skipsFreshSession() {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now());

        liveTradingService.warnStaleSlCheck();

        verify(telegramService, never()).notifyLiveEmergency(any());
        verify(telegramService, never()).sendCustomNotification(any());
    }

    // ── FD04 3차 (2026-12-15): LIVE SL 워치독 15분 쿨다운 · 복구/포지션 종료 리셋 · 원인 변경 · N17 예외 ──

    @Test
    @DisplayName("FD04: 10주기 연속 조회 실패에도 15분 쿨다운 안에서는 LIVE_EMERGENCY 1건만 발송한다")
    void warnStaleSlCheck_repeatedFailures_throttledToOnceWithinCooldown() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));
        when(upbitRestClient.getTicker(anyString())).thenThrow(new RuntimeException("Upbit 500"));

        for (int i = 0; i < 10; i++) liveTradingService.warnStaleSlCheck();

        verify(telegramService, times(1)).notifyLiveEmergency(anyString());
        verify(telegramService, never()).sendCustomNotification(any());
    }

    @Test
    @DisplayName("FD04: 쿨다운 15분이 경과하면 동일 원인도 다시 발송한다")
    void warnStaleSlCheck_afterCooldownElapsed_notifiesAgain() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));
        when(upbitRestClient.getTicker(anyString())).thenThrow(new RuntimeException("Upbit 500"));

        liveTradingService.warnStaleSlCheck();
        verify(telegramService, times(1)).notifyLiveEmergency(anyString());

        LiveTradingService.SlAlertRecord prev = slAlertCooldown().get(session.getId());
        assertThat(prev).isNotNull();
        slAlertCooldown().put(session.getId(),
                new LiveTradingService.SlAlertRecord(prev.causeKey(), Instant.now().minus(16, ChronoUnit.MINUTES)));

        liveTradingService.warnStaleSlCheck();

        verify(telegramService, times(2)).notifyLiveEmergency(anyString());
        verify(telegramService, never()).sendCustomNotification(any());
    }

    @Test
    @DisplayName("FD04: 정상 점검이 기록되면 쿨다운이 지워져 다음 장애 때 즉시 발송한다")
    void warnStaleSlCheck_recoveryClearsCooldown_nextFailureNotifiesImmediately() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));
        when(upbitRestClient.getTicker(anyString())).thenThrow(new RuntimeException("Upbit 500"));

        liveTradingService.warnStaleSlCheck();
        verify(telegramService, times(1)).notifyLiveEmergency(anyString());

        // 정상 점검 복구 -> 쿨다운 제거
        lastSlCheckAt().put(session.getId(), Instant.now());
        liveTradingService.warnStaleSlCheck();
        assertThat(slAlertCooldown()).doesNotContainKey(session.getId());

        // 다시 미점검 + 장애 -> 15분 안이라도 즉시 재발송
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));
        liveTradingService.warnStaleSlCheck();

        verify(telegramService, times(2)).notifyLiveEmergency(anyString());
        verify(telegramService, never()).sendCustomNotification(any());
    }

    @Test
    @DisplayName("FD04: 쿨다운 중이라도 장애 원인이 바뀌면(FAILED -> STALE) 즉시 발송한다")
    void warnStaleSlCheck_causeChangeBypassesCooldown_notifiesImmediately() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));
        when(upbitRestClient.getTicker(anyString())).thenThrow(new RuntimeException("Upbit 500"));

        liveTradingService.warnStaleSlCheck();
        verify(telegramService, times(1)).notifyLiveEmergency(anyString());

        // FAILED -> STALE 전환 (doAnswer().when()으로 기존 thenThrow 스텁 교체)
        doAnswer(inv -> List.of(Map.of(
                "market", "KRW-BTC",
                "trade_price", "91000000",
                "trade_timestamp", Instant.now().minusSeconds(121).toEpochMilli())))
                .when(upbitRestClient).getTicker(anyString());

        liveTradingService.warnStaleSlCheck();

        verify(telegramService, times(2)).notifyLiveEmergency(anyString());
        verify(telegramService, never()).sendCustomNotification(any());
    }

    @Test
    @DisplayName("FD04: 포지션이 닫히면 쿨다운이 지워져 새 포지션 장애 시 즉시 발송한다")
    void warnStaleSlCheck_positionClosedClearsCooldown_nextFailureNotifiesImmediately() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        PositionEntity pos = openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));
        when(upbitRestClient.getTicker(anyString())).thenThrow(new RuntimeException("Upbit 500"));

        liveTradingService.warnStaleSlCheck();
        verify(telegramService, times(1)).notifyLiveEmergency(anyString());

        // 포지션 종료 -> 워치독이 쿨다운 제거
        pos.setStatus("CLOSED");
        positionRepository.saveAndFlush(pos);
        liveTradingService.warnStaleSlCheck();
        assertThat(slAlertCooldown()).doesNotContainKey(session.getId());

        // 새 포지션 오픈 + 장애 -> 즉시 2차 발송
        openPosition(session.getId());
        liveTradingService.warnStaleSlCheck();

        verify(telegramService, times(2)).notifyLiveEmergency(anyString());
        verify(telegramService, never()).sendCustomNotification(any());
    }

    @Test
    @DisplayName("FD04/N17: 가격 이상(INVALID_PRICE)은 기존 N17 계약 유지를 위해 쿨다운 없이 매 주기 발송한다")
    void warnStaleSlCheck_invalidPriceBypassesCooldown_notifiesEveryCycle() throws Exception {
        LiveTradingSessionEntity session = newRunningSession();
        openPosition(session.getId());
        lastSlCheckAt().put(session.getId(), Instant.now().minus(10, ChronoUnit.MINUTES));

        when(upbitRestClient.getTicker(anyString())).thenReturn(List.of(Map.of(
                "market", "KRW-BTC", "trade_price", "0", "trade_timestamp", System.currentTimeMillis())));
        liveTradingService.warnStaleSlCheck();

        doAnswer(inv -> List.of(Map.of(
                "market", "KRW-BTC", "trade_price", "-5", "trade_timestamp", System.currentTimeMillis())))
                .when(upbitRestClient).getTicker(anyString());
        liveTradingService.warnStaleSlCheck();

        verify(telegramService, times(2)).notifyLiveEmergency(argThat(msg -> msg.contains("가격으로 볼 수 없는 값")));
        verify(telegramService, never()).sendCustomNotification(any());
    }
}
