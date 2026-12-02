package com.cryptoautotrader.api.exception;

import java.time.Instant;

/**
 * 기대 실행 식별자 불일치 — 정지 요청이 기대한 실행(started_at)이 서버의 현재 RUNNING 실행이 아니다 (409 {@code EXECUTION_CHANGED}).
 *
 * <p>🔴 이 예외는 취소·청산·상태 전이 <b>전에</b> 던진다. 거절된 요청은 아무것도 바꾸지 않는다. {@link IllegalStateException} 을 상속하지
 * 않는다 — DYNAMIC 컨트롤러가 그 계열을 200+본문 오류로 바꾸므로, 409 를 지키려고 별도 계열로 둔다.</p>
 */
public class ExecutionChangedException extends RuntimeException {

    private final String currentStatus;
    private final Instant currentStartedAt;

    public ExecutionChangedException(String message, String currentStatus, Instant currentStartedAt) {
        super(message);
        this.currentStatus = currentStatus;
        this.currentStartedAt = currentStartedAt;
    }

    public String getCurrentStatus() {
        return currentStatus;
    }

    public Instant getCurrentStartedAt() {
        return currentStartedAt;
    }
}
