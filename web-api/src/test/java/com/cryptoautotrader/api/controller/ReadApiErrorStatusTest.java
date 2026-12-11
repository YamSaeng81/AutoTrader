package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.support.IntegrationTestBase;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 읽기 API 오류 응답 계약 (overnight-order-20261201 §1).
 *
 * <p>종전 전역 처리기는 {@code ResponseStatusException}(컨트롤러가 선언한 400·401·404·502·503)과
 * 경로 변수 형 변환 실패를 {@code Exception → 500} 으로 바꿨다. 선언된 상태 코드를 보존하되
 * 원인 예외 원문·스택·예외 클래스 이름은 응답에 넣지 않고, 의도하지 않은 예외는 기존 500 을 유지하는지 본다.</p>
 *
 * <p>DYNAMIC 의 HTTP200/{@code success=false} 기존 계약(없는 ID)은 바꾸지 않았는지도 대조한다.
 * DB 초기화는 비밀번호 미설정 상태로 고정해 실제 삭제 경로에 닿지 않는다(BACKTEST 대상, 503 에서 멈춤).</p>
 */
@DisplayName("읽기 API 오류 응답 — 선언 상태 보존·원문 미노출·의도 외 500 유지·DYNAMIC 기존 계약 불변")
@TestPropertySource(properties = "db-reset.password=")
class ReadApiErrorStatusTest extends IntegrationTestBase {

    private static final long MISSING_ID = 987_654_321L;
    /** 원인 예외에만 넣는 가짜 비밀 값 — 응답 어디에도 나오면 안 된다. */
    private static final String CAUSE_SECRET = "FIXTURE-CAUSE-SECRET-token-eyJhbGciOiJ9";
    private static final String BOOM_SECRET = "FIXTURE-BOOM-SECRET-upbit-raw-9c1d";
    private static final List<String> LEAK_MARKERS = List.of(
            "Exception", "at com.", "at org.", "\tat ", "FIXTURE-", "eyJhbGci", "upbit-raw",
            "ResponseStatusException", "Failed to convert", "NumberFormatException", "For input string");

    /** 시험 전용 컨트롤러 — 원인 예외 포함 RSE·5xx RSE·의도하지 않은 예외를 만든다. 제품 코드가 아니다. */
    @TestConfiguration
    static class ErrorProbeConfig {
        @Bean
        ErrorProbeController errorProbeController() {
            return new ErrorProbeController();
        }
    }

    @RestController
    @RequestMapping("/api/v1/test-only-error-probe")
    static class ErrorProbeController {
        @GetMapping("/rse-with-cause")
        public Object rseWithCause() {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "대상을 찾을 수 없습니다.",
                    new RuntimeException(CAUSE_SECRET));
        }

        @GetMapping("/rse-no-reason")
        public Object rseNoReason() {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }

        @GetMapping("/rse-502")
        public Object rse502() {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY, "외부 연동 실패",
                    new IllegalStateException(CAUSE_SECRET));
        }

        @GetMapping("/boom")
        public Object boom() {
            throw new RuntimeException(BOOM_SECRET);
        }
    }

    private MvcResult call(org.springframework.test.web.servlet.RequestBuilder rb) throws Exception {
        return mockMvc.perform(rb).andReturn();
    }

    private static void assertNoLeak(MvcResult r) throws Exception {
        String body = r.getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
        for (String m : LEAK_MARKERS) {
            assertThat(body).as("응답 본문에 원문 표지 '%s' 가 없어야 한다: %s", m, body).doesNotContain(m);
        }
    }

    // ── 1. LIVE 읽기 ─────────────────────────────────────────────────────

    @Test
    @DisplayName("LIVE 주문 단건 — 없는 ID 는 컨트롤러 선언대로 404 NOT_FOUND (종전 500)")
    void live_order_missing_404() throws Exception {
        MvcResult r = call(get("/api/v1/trading/orders/" + MISSING_ID).accept(MediaType.APPLICATION_JSON));
        assertThat(r.getResponse().getStatus()).isEqualTo(404);
        mockMvc.perform(get("/api/v1/trading/orders/" + MISSING_ID))
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"))
                .andExpect(jsonPath("$.error.message").value("주문을 찾을 수 없습니다: id=" + MISSING_ID));
        assertNoLeak(r);
    }

    @Test
    @DisplayName("LIVE 세션 단건 — 숫자가 아닌 ID 는 400 BAD_REQUEST, 입력값·변환 원문 미노출 (종전 500)")
    void live_session_non_numeric_400() throws Exception {
        MvcResult r = call(get("/api/v1/trading/sessions/abc"));
        assertThat(r.getResponse().getStatus()).isEqualTo(400);
        mockMvc.perform(get("/api/v1/trading/sessions/abc"))
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("BAD_REQUEST"))
                .andExpect(jsonPath("$.error.message").value("id 값의 형식이 올바르지 않습니다."));
        assertNoLeak(r);
        assertThat(r.getResponse().getContentAsString()).doesNotContain("abc");
    }

    @Test
    @DisplayName("LIVE 세션 단건 — 없는 숫자 ID 는 기존 SessionNotFoundException 404 유지 (대조)")
    void live_session_missing_404_unchanged() throws Exception {
        mockMvc.perform(get("/api/v1/trading/sessions/" + MISSING_ID))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }

    // ── 2. DYNAMIC 읽기 ──────────────────────────────────────────────────

    @Test
    @DisplayName("DYNAMIC 세션 단건 — 숫자가 아닌 ID 는 400 (종전 500), 컨트롤러 진입 전 형 변환 실패")
    void dynamic_session_non_numeric_400() throws Exception {
        MvcResult r = call(get("/api/v1/dynamic-sessions/abc"));
        assertThat(r.getResponse().getStatus()).isEqualTo(400);
        mockMvc.perform(get("/api/v1/dynamic-sessions/abc/positions"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("BAD_REQUEST"));
        assertNoLeak(r);
    }

    @Test
    @DisplayName("DYNAMIC 세션 단건 — 없는 ID 는 기존 HTTP200 + success=false NOT_FOUND 계약 그대로 (일괄 교체 안 함)")
    void dynamic_session_missing_contract_unchanged() throws Exception {
        mockMvc.perform(get("/api/v1/dynamic-sessions/" + MISSING_ID))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }

    // ── 3. 모의 잘못된 ID ────────────────────────────────────────────────

    @Test
    @DisplayName("모의 세션 단건 — 숫자가 아닌 ID 는 400 (종전 500)")
    void paper_session_non_numeric_400() throws Exception {
        MvcResult r = call(get("/api/v1/paper-trading/sessions/abc"));
        assertThat(r.getResponse().getStatus()).isEqualTo(400);
        mockMvc.perform(get("/api/v1/paper-trading/sessions/abc/positions"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/paper-trading/sessions/1.5/orders"))
                .andExpect(status().isBadRequest());
        assertNoLeak(r);
    }

    @Test
    @DisplayName("모의 세션 단건 — 없는 숫자 ID 의 기존 응답 코드는 바꾸지 않는다 (대조)")
    void paper_session_missing_unchanged() throws Exception {
        MvcResult r = call(get("/api/v1/paper-trading/sessions/" + MISSING_ID));
        // 서비스가 IllegalArgumentException 을 던지고 기존 전역 처리기가 400 으로 응답한다 — 이번 보완과 무관.
        assertThat(r.getResponse().getStatus()).isEqualTo(400);
        assertNoLeak(r);
    }

    @Test
    @DisplayName("모의 세션 주문 — 숫자가 아닌 page 쿼리도 400 (종전 500)")
    void paper_orders_bad_query_400() throws Exception {
        mockMvc.perform(get("/api/v1/paper-trading/sessions/1/orders").param("page", "x"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.message").value("page 값의 형식이 올바르지 않습니다."));
    }

    // ── 4. 설정 (DB 초기화 비활성) ───────────────────────────────────────

    @Test
    @DisplayName("설정 DB 초기화 — 비밀번호 미설정이면 선언대로 503 SERVICE_UNAVAILABLE (종전 500), 실행 경로 미도달")
    void settings_db_reset_disabled_503() throws Exception {
        MvcResult r = call(post("/api/v1/settings/db/reset")
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"target\":\"BACKTEST\",\"password\":\"x\"}"));
        assertThat(r.getResponse().getStatus()).isEqualTo(503);
        mockMvc.perform(post("/api/v1/settings/db/reset")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"target\":\"BACKTEST\",\"password\":\"x\"}"))
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("SERVICE_UNAVAILABLE"));
        assertNoLeak(r);
    }

    @Test
    @DisplayName("읽기 필수 파라미터 누락은 기존 MissingServletRequestParameter 400 유지 (대조)")
    void missing_required_param_unchanged() throws Exception {
        // r1 시험기 결함 정정: settings/upbit/order-chance 는 market 기본값이 있어 누락이 아니었다(200). 실제 필수 파라미터로 바꾼다.
        mockMvc.perform(get("/api/v1/backtest/available-coins"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("BAD_REQUEST"))
                .andExpect(jsonPath("$.error.message").value("timeframe 파라미터가 필요합니다."));
    }

    // ── 5. 원문 미노출·의도 외 예외 ──────────────────────────────────────

    @Test
    @DisplayName("RSE 원인 예외 — 상태 404 보존, 선언 사유만 응답, 원인 원문·예외 이름 미노출")
    void rse_cause_not_leaked() throws Exception {
        MvcResult r = call(get("/api/v1/test-only-error-probe/rse-with-cause"));
        assertThat(r.getResponse().getStatus()).isEqualTo(404);
        mockMvc.perform(get("/api/v1/test-only-error-probe/rse-with-cause"))
                .andExpect(jsonPath("$.error.message").value("대상을 찾을 수 없습니다."));
        assertNoLeak(r);
    }

    @Test
    @DisplayName("RSE 사유 없음 — 상태 400 보존, 표준 문구")
    void rse_without_reason() throws Exception {
        mockMvc.perform(get("/api/v1/test-only-error-probe/rse-no-reason"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("BAD_REQUEST"))
                .andExpect(jsonPath("$.error.message").value("요청을 처리할 수 없습니다."));
    }

    @Test
    @DisplayName("RSE 5xx — 선언된 502 보존(500 으로 뭉개지 않음), 원인 원문 미노출")
    void rse_502_preserved() throws Exception {
        MvcResult r = call(get("/api/v1/test-only-error-probe/rse-502"));
        assertThat(r.getResponse().getStatus()).isEqualTo(502);
        assertNoLeak(r);
    }

    @Test
    @DisplayName("의도하지 않은 예외 — 기존 500 INTERNAL_ERROR 고정 문구 유지, 원문 미노출")
    void unexpected_exception_stays_500() throws Exception {
        MvcResult r = call(get("/api/v1/test-only-error-probe/boom"));
        assertThat(r.getResponse().getStatus()).isEqualTo(500);
        mockMvc.perform(get("/api/v1/test-only-error-probe/boom"))
                .andExpect(jsonPath("$.error.code").value("INTERNAL_ERROR"))
                .andExpect(jsonPath("$.error.message").value("서버 내부 오류가 발생했습니다."));
        assertNoLeak(r);
    }
}
