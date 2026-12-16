package com.cryptoautotrader.exchange.upbit;

import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Wave 25/26 UpbitRestClient 공개 GET 일시 오류(429·502·503·504) 지수 백오프 재시도 회귀 테스트.
 *
 * <p>로컬 루프백 HttpServer만 사용하여 외부 네트워크 호출 없이 다음 계약을 검증한다:
 * <ul>
 *   <li>429 또는 503 일시 오류 후 200 응답 시 최대 2회 재시도로 정상 복구한다.</li>
 *   <li>404·400 등 비일시 오류는 재시도 없이 즉시 반환·예외 처리한다(상장폐지 404 폴백 보존).</li>
 *   <li>최대 재시도 횟수(2회, 총 3회 시도)를 초과하면 즉시 실패 예외를 던진다.</li>
 * </ul>
 */
class UpbitRestClientRetryTest {

    @Test
    @DisplayName("공개 GET(getMarkets)이 429·503 두 번 뒤 200을 반환하면 3번째 시도에서 정상 복구한다")
    void transientErrorsRecoverWithinMaxRetries() throws Exception {
        AtomicInteger attempts = new AtomicInteger(0);
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/v1/market/all", exchange -> {
            int n = attempts.incrementAndGet();
            int status = (n == 1) ? 429 : (n == 2) ? 503 : 200;
            byte[] body = (status == 200
                    ? "[{\"market\":\"KRW-BTC\",\"korean_name\":\"비트코인\",\"english_name\":\"Bitcoin\"}]"
                    : "{\"error\":{\"name\":\"too_many_requests\"}}")
                    .getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(status, body.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(body);
            }
        });
        server.start();
        try {
            String baseUrl = "http://127.0.0.1:" + server.getAddress().getPort() + "/v1";
            UpbitRestClient client = new UpbitRestClient(baseUrl, new UpbitRequestLimiter(1L, ms -> {}), 5L);

            List<Map<String, Object>> markets = client.getMarkets();

            assertEquals(3, attempts.get(), "429 → 503 → 200 총 3회 시도해야 한다");
            assertEquals(1, markets.size());
            assertEquals("KRW-BTC", markets.get(0).get("market"));
        } finally {
            server.stop(0);
        }
    }

    @Test
    @DisplayName("getCandles 404 오류는 재시도하지 않고 1회 시도 후 즉시 예외를 던진다")
    void clientError404IsNotRetried() throws Exception {
        AtomicInteger attempts = new AtomicInteger(0);
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/v1/candles/minutes/60", exchange -> {
            attempts.incrementAndGet();
            byte[] body = "{\"error\":{\"name\":404,\"message\":\"Code not found\"}}"
                    .getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(404, body.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(body);
            }
        });
        server.start();
        try {
            String baseUrl = "http://127.0.0.1:" + server.getAddress().getPort() + "/v1";
            UpbitRestClient client = new UpbitRestClient(baseUrl, new UpbitRequestLimiter(1L, ms -> {}), 5L);

            RuntimeException ex = assertThrows(RuntimeException.class,
                    () -> client.getCandles("KRW-DELISTED", "minutes", 60, null, 10));

            assertEquals(1, attempts.get(), "404는 재시도하지 않고 정확히 1회만 호출해야 한다");
            assertTrue(ex.getMessage().contains("404"));
        } finally {
            server.stop(0);
        }
    }

    @Test
    @DisplayName("503이 3회 연속 발생하면 최대 재시도(2회) 후 총 3회 시도하고 예외를 던진다")
    void persistent503FailsAfterMaxRetries() throws Exception {
        AtomicInteger attempts = new AtomicInteger(0);
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/v1/orderbook", exchange -> {
            attempts.incrementAndGet();
            byte[] body = "{\"error\":\"service_unavailable\"}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(503, body.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(body);
            }
        });
        server.start();
        try {
            String baseUrl = "http://127.0.0.1:" + server.getAddress().getPort() + "/v1";
            UpbitRestClient client = new UpbitRestClient(baseUrl, new UpbitRequestLimiter(1L, ms -> {}), 5L);

            RuntimeException ex = assertThrows(RuntimeException.class,
                    () -> client.getOrderbook("KRW-BTC"));

            assertEquals(3, attempts.get(), "최초 1회 + 재시도 2회 = 총 3회만 시도해야 한다");
            assertTrue(ex.getMessage().contains("503"));
        } finally {
            server.stop(0);
        }
    }
}
