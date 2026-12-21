package com.cryptoautotrader.api.service;

import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.test.util.ReflectionTestUtils;

import java.net.InetSocketAddress;
import java.net.URI;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

/**
 * 2026-12-21 03:45 오탐 회귀 — 상태 점검 요청만 연속 실패하고 다른 시세 경로(공개 REST·실제 WS 틱)가 살아 있으면
 * DOWN(비상정지·청산)을 선언하지 않고 DEGRADED + 신규 진입 보류만 한다. 근거가 없으면 종전대로 DOWN.
 * 근거: docs/evidence/exchange-health-false-positive-20261221/README.md
 */
class ExchangeHealthProbeOnlyFailureTest {

    private final List<Object> events = new ArrayList<>();
    private final ExchangeHealthMonitor monitor = new ExchangeHealthMonitor((ApplicationEventPublisher) events::add);
    private final ExchangeOutageEntryHold hold = new ExchangeOutageEntryHold();
    private final ExchangeOutageNotifications notifications = mock(ExchangeOutageNotifications.class);
    private final AtomicInteger code = new AtomicInteger(503);
    private HttpServer server;

    @BeforeEach
    void setUp() throws Exception {
        ReflectionTestUtils.setField(monitor, "exchangeOutageEntryHold", hold);
        ReflectionTestUtils.setField(monitor, "exchangeOutageNotifications", notifications);
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", ex -> {
            byte[] body = "[]".getBytes();
            ex.sendResponseHeaders(code.get(), body.length);
            ex.getResponseBody().write(body);
            ex.close();
        });
        server.start();
        monitor.healthCheckUriForTest(URI.create("http://127.0.0.1:" + server.getAddress().getPort() + "/"));
    }

    @AfterEach
    void tearDown() {
        server.stop(0);
    }

    private long down() {
        return events.stream().filter(e -> e instanceof ExchangeDownEvent).count();
    }

    private long recovered() {
        return events.stream().filter(e -> e instanceof ExchangeRecoveredEvent).count();
    }

    private void fail(int n) {
        for (int i = 0; i < n; i++) monitor.checkHealth();
    }

    @Test
    @DisplayName("🔴 12-21 재현 — 점검만 3회 실패, 공개 REST 10초 전 성공 → DOWN 없음·진입 보류·알림 1회, 점검 성공 시 해제(복구 이벤트 없음)")
    void probeOnlyFailureWithRecentRestDoesNotDeclareDown() {
        monitor.quotationEvidenceForTest(Instant.now().minusSeconds(10), null);
        fail(5);
        assertThat(down()).as("점검 경로 단독 실패는 비상정지 사유가 아니다").isZero();
        assertThat(monitor.getStatus()).isEqualTo("DEGRADED");
        assertThat(hold.preCheckBlockReason()).as("신규 진입은 보류").isNotNull();
        verify(notifications, times(1)).probeOnlyFailure(anyInt(), anyString());

        code.set(200);
        monitor.checkHealth();
        assertThat(monitor.getStatus()).isEqualTo("UP");
        assertThat(hold.preCheckBlockReason()).isNull();
        assertThat(recovered()).as("DOWN 이 없었으므로 복구 이벤트도 없다").isZero();
    }

    @Test
    @DisplayName("실제 WS 틱 20초 전도 생존 근거다")
    void recentRealWsTickIsEvidence() {
        monitor.quotationEvidenceForTest(null, Instant.now().minusSeconds(20));
        fail(3);
        assertThat(down()).isZero();
    }

    @Test
    @DisplayName("12-17 형태 — 모든 시세 경로가 멈춤(REST 200초 전·WS 근거 없음) → 종전대로 3회째 DOWN, 단독 실패 알림 없음")
    void staleEvidenceStillDeclaresDown() {
        monitor.quotationEvidenceForTest(Instant.now().minusSeconds(200), Instant.now().minusSeconds(200));
        fail(2);
        assertThat(down()).isZero();
        fail(1);
        assertThat(down()).isEqualTo(1);
        assertThat(monitor.getStatus()).isEqualTo("DOWN");
        verify(notifications, never()).probeOnlyFailure(anyInt(), anyString());
    }

    @Test
    @DisplayName("근거가 있다가 사라지면 그다음 실패에서 DOWN")
    void evidenceDisappearsThenDown() {
        monitor.quotationEvidenceForTest(Instant.now().minusSeconds(5), null);
        fail(3);
        assertThat(down()).isZero();
        monitor.quotationEvidenceForTest(null, null);
        fail(1);
        assertThat(down()).isEqualTo(1);
    }

    @Test
    @DisplayName("WS 연결 성립·부팅 리셋은 생존 근거가 아니고, 실제 틱(markWsTick)만 근거다")
    void wsConnectIsNotEvidenceButTickIs() {
        monitor.quotationEvidenceForTest(null, null);
        monitor.setWebSocketConnected(false);
        monitor.setWebSocketConnected(true);
        assertThat(monitor.quotationAliveEvidence()).isNull();
        monitor.markWsTick();
        assertThat(monitor.quotationAliveEvidence()).contains("WS 틱");
    }

    @Test
    @DisplayName("실패 구간마다 알림은 1회 — UP 뒤 새 구간에서 다시 1회")
    void notificationOncePerEpisode() {
        monitor.quotationEvidenceForTest(Instant.now().minusSeconds(1), null);
        fail(4);
        code.set(200);
        monitor.checkHealth();
        code.set(503);
        monitor.quotationEvidenceForTest(Instant.now().minusSeconds(1), null);
        fail(4);
        verify(notifications, times(2)).probeOnlyFailure(anyInt(), anyString());
    }
}
