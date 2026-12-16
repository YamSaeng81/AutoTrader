package com.cryptoautotrader.exchange.upbit;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.lang.reflect.Field;
import java.net.http.WebSocket;
import java.nio.ByteBuffer;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Wave 25 UpbitWebSocketClient 재연결 중복 차단 및 반쯤 열린 소켓 abort 회귀 테스트.
 *
 * <p>외부 네트워크 접속 없이 {@link UpbitWebSocketClient#doConnect()}를 오버라이드하여
 * 중복 재연결 예약 방지, disconnect 시 예약 취소·소켓 abort, 재연결 완료 후 플래그 해제를 검증한다.</p>
 */
class UpbitWebSocketClientReconnectTest {

    /**
     * 테스트용 서브클래스 — 실제 Upbit WSS 연결 대신 doConnect 호출 횟수와 래치만 기록한다.
     */
    private static final class StubUpbitWebSocketClient extends UpbitWebSocketClient {
        final AtomicInteger connectCalls = new AtomicInteger(0);
        volatile CountDownLatch connectLatch = new CountDownLatch(1);

        @Override
        protected void doConnect() {
            connectCalls.incrementAndGet();
            connectLatch.countDown();
        }
    }

    /** abort 호출 여부만 기록하는 최소 WebSocket 스텁. */
    private static final class RecordingWebSocket implements WebSocket {
        final AtomicBoolean aborted = new AtomicBoolean(false);
        final AtomicBoolean closed = new AtomicBoolean(false);

        @Override
        public CompletableFuture<WebSocket> sendText(CharSequence data, boolean last) {
            return CompletableFuture.completedFuture(this);
        }

        @Override
        public CompletableFuture<WebSocket> sendBinary(ByteBuffer data, boolean last) {
            return CompletableFuture.completedFuture(this);
        }

        @Override
        public CompletableFuture<WebSocket> sendPing(ByteBuffer message) {
            return CompletableFuture.completedFuture(this);
        }

        @Override
        public CompletableFuture<WebSocket> sendPong(ByteBuffer message) {
            return CompletableFuture.completedFuture(this);
        }

        @Override
        public CompletableFuture<WebSocket> sendClose(int statusCode, String reason) {
            closed.set(true);
            return CompletableFuture.completedFuture(this);
        }

        @Override
        public void request(long n) {
        }

        @Override
        public String getSubprotocol() {
            return "";
        }

        @Override
        public boolean isOutputClosed() {
            return closed.get() || aborted.get();
        }

        @Override
        public boolean isInputClosed() {
            return closed.get() || aborted.get();
        }

        @Override
        public void abort() {
            aborted.set(true);
        }
    }

    @Test
    @DisplayName("onClose·onError·Pong 무응답이 동시에 scheduleReconnect를 호출해도 재연결은 단 1회만 예약된다")
    void duplicateScheduleReconnectIsCoalescedToSingleAttempt() throws Exception {
        StubUpbitWebSocketClient client = new StubUpbitWebSocketClient();
        try {
            // 초기 지연을 50ms로 줄여 빠르게 실행 검증
            setField(client, "currentReconnectDelay", 50L);

            client.scheduleReconnect();
            client.scheduleReconnect();
            client.scheduleReconnect();

            assertTrue(client.isReconnectPending(), "첫 예약 직후 reconnectPending=true 여야 한다");
            assertEquals(1, client.getReconnectCount(), "중복 호출은 reconnectCount를 1회만 증가시켜야 한다");

            assertTrue(client.connectLatch.await(2, TimeUnit.SECONDS), "예약된 재연결이 실행되어야 한다");
            // 스케줄러 콜백 실행 직후 추가 중복 호출이 없는지 짧게 대기 확인
            Thread.sleep(120);
            assertEquals(1, client.connectCalls.get(), "doConnect는 정확히 1회만 호출되어야 한다");
            assertFalse(client.isReconnectPending(), "재연결 콜백 실행 후 reconnectPending은 false로 해제되어야 한다");
        } finally {
            client.destroy();
        }
    }

    @Test
    @DisplayName("disconnect 호출 시 대기 중인 재연결 예약을 취소하고 기존 소켓을 sendClose+abort 처리한다")
    void disconnectCancelsPendingReconnectAndAbortsSocket() throws Exception {
        StubUpbitWebSocketClient client = new StubUpbitWebSocketClient();
        RecordingWebSocket stubWs = new RecordingWebSocket();
        try {
            setField(client, "webSocket", stubWs);
            setField(client, "currentReconnectDelay", 500L);

            client.scheduleReconnect();
            assertTrue(client.isReconnectPending());

            client.disconnect();

            assertFalse(client.isReconnectPending(), "disconnect 시 예약 플래그가 해제되어야 한다");
            assertTrue(stubWs.closed.get(), "기존 소켓에 정상 종료 프레임이 전송되어야 한다");
            assertTrue(stubWs.aborted.get(), "반쯤 열린 소켓이 남지 않도록 abort까지 호출되어야 한다");

            Thread.sleep(650);
            assertEquals(0, client.connectCalls.get(), "disconnect 이후 예약되었던 재연결은 실행되지 않아야 한다");
        } finally {
            client.destroy();
        }
    }

    @Test
    @DisplayName("connect 호출 시 shutdownRequested가 해제되고 구독 코인이 방어적으로 복사된다")
    void connectSetsSubscribedCoinsAndClearsShutdown() {
        StubUpbitWebSocketClient client = new StubUpbitWebSocketClient();
        try {
            client.disconnect();
            client.connect(List.of("KRW-BTC", "KRW-ETH"));

            assertEquals(1, client.connectCalls.get());
            assertEquals(List.of("KRW-BTC", "KRW-ETH"), client.getSubscribedCoins());
        } finally {
            client.destroy();
        }
    }

    private static void setField(Object target, String name, Object value) throws Exception {
        Field field = UpbitWebSocketClient.class.getDeclaredField(name);
        field.setAccessible(true);
        field.set(target, value);
    }
}
