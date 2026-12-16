package com.cryptoautotrader.api.controller;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.core.task.TaskRejectedException;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.RejectedExecutionException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * {@link GlobalExceptionHandler} 비동기 대기열 포화(503) 처리와 기존 핸들러 회귀를 검증한다.
 * 컨트롤러 스텁 + Standalone MockMvc 로 스프링 컨텍스트 없이 실행한다.
 */
class GlobalExceptionHandlerQueueTest {

    private static final String SECRET = "secret-pool-info: pool size=4, queue=100, ThreadPoolTaskExecutor@1a2b";
    private static final String FIXED = "비동기 작업 대기열이 가득 찼습니다. 잠시 후 다시 시도해 주세요.";

    /** 지정 예외를 던지는 테스트 전용 컨트롤러 스텁. */
    @RestController
    static class ThrowingController {
        @GetMapping("/t/task-rejected")
        String taskRejected() { throw new TaskRejectedException(SECRET); }

        @GetMapping("/t/rejected")
        String rejected() { throw new RejectedExecutionException(SECRET); }

        @GetMapping("/t/illegal-arg")
        String illegalArg() { throw new IllegalArgumentException("잘못된 값"); }

        @GetMapping("/t/illegal-state")
        String illegalState() { throw new IllegalStateException("상태 충돌 사유"); }

        @GetMapping("/t/runtime")
        String runtime() { throw new RuntimeException(SECRET); }
    }

    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        mvc = MockMvcBuilders.standaloneSetup(new ThrowingController())
                .setControllerAdvice(new GlobalExceptionHandler())
                .build();
    }

    private String body(String path, int expectedStatus) throws Exception {
        return mvc.perform(get(path)).andExpect(status().is(expectedStatus))
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
    }

    @Test
    @DisplayName("(1) TaskRejectedException → 503 QUEUE_FULL 고정 문구, 내부 스레드풀 원문 미노출")
    void taskRejected() throws Exception {
        mvc.perform(get("/t/task-rejected"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("QUEUE_FULL"));
        String body = body("/t/task-rejected", 503);
        assertThat(body).contains(FIXED).doesNotContain("secret-pool-info").doesNotContain("ThreadPoolTaskExecutor");
    }

    @Test
    @DisplayName("(2) RejectedExecutionException → 503 QUEUE_FULL, 내부 원문 미노출")
    void rejectedExecution() throws Exception {
        mvc.perform(get("/t/rejected"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("QUEUE_FULL"));
        assertThat(body("/t/rejected", 503)).contains(FIXED).doesNotContain("secret-pool-info");
    }

    @Test
    @DisplayName("(3) 기존 핸들러 회귀 없음 — IllegalArgument 400·IllegalState 409·RuntimeException 500 고정 문구")
    void existingHandlersUnchanged() throws Exception {
        mvc.perform(get("/t/illegal-arg")).andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("BAD_REQUEST"));
        assertThat(body("/t/illegal-arg", 400)).contains("잘못된 값");
        mvc.perform(get("/t/illegal-state")).andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("CONFLICT"));
        assertThat(body("/t/illegal-state", 409)).contains("상태 충돌 사유");
        mvc.perform(get("/t/runtime")).andExpect(status().isInternalServerError())
                .andExpect(jsonPath("$.error.code").value("INTERNAL_ERROR"));
        assertThat(body("/t/runtime", 500)).contains("서버 내부 오류가 발생했습니다.").doesNotContain("secret-pool-info");
    }
}
