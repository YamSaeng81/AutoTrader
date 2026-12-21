package com.cryptoautotrader.exchange.upbit;

import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;

/** 2026-12-21 — 공개 시세 REST 200 응답만 시세 생존 기록을 갱신한다(상태 점검 교차 확인 근거). */
class UpbitQuotationLivenessTest {

    @Test
    @DisplayName("공개 GET 실패(503 반복)는 기록을 바꾸지 않고, 200 응답은 지금 시각으로 갱신한다")
    void onlySuccessfulPublicGetMarksLiveness() throws Exception {
        AtomicInteger code = new AtomicInteger(503);
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/v1/market/all", exchange -> {
            byte[] body = (code.get() == 200 ? "[]" : "{}").getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(code.get(), body.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(body);
            }
        });
        server.start();
        try {
            String baseUrl = "http://127.0.0.1:" + server.getAddress().getPort() + "/v1";
            UpbitRestClient client = new UpbitRestClient(baseUrl, new UpbitRequestLimiter(1L, ms -> {}), 1L);

            Instant before = UpbitQuotationLiveness.lastSuccessAt();
            assertThrows(RuntimeException.class, client::getMarkets);
            assertEquals(before, UpbitQuotationLiveness.lastSuccessAt(), "실패 응답은 생존 근거가 아니다");

            Instant start = Instant.now().minusMillis(5);
            code.set(200);
            client.getMarkets();
            Instant after = UpbitQuotationLiveness.lastSuccessAt();
            assertNotNull(after);
            assertFalse(after.isBefore(start), "200 응답 시각으로 갱신돼야 한다");
        } finally {
            server.stop(0);
        }
    }
}
