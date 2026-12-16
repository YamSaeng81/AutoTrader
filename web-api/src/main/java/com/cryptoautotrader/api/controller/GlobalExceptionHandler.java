package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.exception.SessionNotFoundException;
import com.cryptoautotrader.api.exception.SessionStateException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.server.ResponseStatusException;

import java.util.stream.Collectors;

@RestControllerAdvice
@Slf4j
public class GlobalExceptionHandler {

    @ExceptionHandler(SessionNotFoundException.class)
    @ResponseStatus(HttpStatus.NOT_FOUND)
    public ApiResponse<Void> handleSessionNotFound(SessionNotFoundException e) {
        log.warn("세션 없음: {}", e.getMessage());
        return ApiResponse.error("NOT_FOUND", e.getMessage());
    }

    @ExceptionHandler(SessionStateException.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    public ApiResponse<Void> handleSessionState(SessionStateException e) {
        log.warn("세션 상태 오류: {}", e.getMessage());
        return ApiResponse.error("CONFLICT", e.getMessage());
    }

    /** 기대 실행 식별자 불일치 — 취소·청산·상태 전이 전에 거절했다 (12-02 야간 §1). */
    @ExceptionHandler(com.cryptoautotrader.api.exception.ExecutionChangedException.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    public ApiResponse<Void> handleExecutionChanged(com.cryptoautotrader.api.exception.ExecutionChangedException e) {
        log.warn("기대 실행 불일치: {}", e.getMessage());
        return ApiResponse.error("EXECUTION_CHANGED", e.getMessage());
    }

    /**
     * 기대 실행 확인 불가 — 잠금 대기 제한·확인 읽기 실패 (12-03 §1). 성공도 실행 변경도 아니다. 응답은 고정 문구이며 원인(SQL·잠금 원문)은
     * 서버 로그에만 남긴다. 이 예외는 기대값 있는 정지·비상정지의 확인 단계에서만 나오므로 다른 경로의 일반 예외 처리는 바뀌지 않는다.
     */
    @ExceptionHandler(com.cryptoautotrader.api.exception.ExecutionCheckUnavailableException.class)
    @ResponseStatus(HttpStatus.SERVICE_UNAVAILABLE)
    public ApiResponse<Void> handleExecutionCheckUnavailable(com.cryptoautotrader.api.exception.ExecutionCheckUnavailableException e) {
        log.warn("기대 실행 확인 불가: {}", e.getMessage(), e);
        return ApiResponse.error("EXECUTION_CHECK_UNAVAILABLE",
                "기대 실행을 지금 확인할 수 없습니다 — 정지·취소·청산을 하지 않았습니다. 현재 실행을 다시 읽은 뒤 판단하세요.");
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    public ApiResponse<Void> handleValidation(MethodArgumentNotValidException e) {
        String message = e.getBindingResult().getFieldErrors().stream()
                .map(fe -> fe.getField() + ": " + fe.getDefaultMessage())
                .collect(Collectors.joining(", "));
        log.warn("유효성 검사 실패: {}", message);
        return ApiResponse.error("VALIDATION_ERROR", message);
    }

    @ExceptionHandler(MissingServletRequestParameterException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    public ApiResponse<Void> handleMissingParam(MissingServletRequestParameterException e) {
        log.warn("필수 파라미터 누락: {}", e.getMessage());
        return ApiResponse.error("BAD_REQUEST", e.getParameterName() + " 파라미터가 필요합니다.");
    }

    @ExceptionHandler(IllegalArgumentException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    public ApiResponse<Void> handleBadRequest(IllegalArgumentException e) {
        log.warn("잘못된 요청: {}", e.getMessage());
        return ApiResponse.error("BAD_REQUEST", e.getMessage());
    }

    @ExceptionHandler(IllegalStateException.class)
    @ResponseStatus(HttpStatus.CONFLICT)
    public ApiResponse<Void> handleConflict(IllegalStateException e) {
        log.warn("상태 충돌: {}", e.getMessage());
        return ApiResponse.error("CONFLICT", e.getMessage());
    }

    /**
     * 컨트롤러가 상태 코드를 선언해 던진 예외 — 선언한 상태 그대로 응답한다(overnight-order-20261201 §1).
     *
     * <p>종전에는 이 타입 처리가 없어 아래 {@code Exception → 500} 으로 잡혀 404·400·401·502·503 이 모두 500 이 됐다.
     * 응답 문구는 선언된 사유({@link ResponseStatusException#getReason()})만 쓴다. {@code getMessage()}(상태·사유를 합친 형식)·
     * 원인 예외 원문·스택은 응답에 넣지 않고 서버 로그에만 남긴다. 사유가 없으면 고정 문구를 쓴다.</p>
     */
    @ExceptionHandler(ResponseStatusException.class)
    public ResponseEntity<ApiResponse<Void>> handleResponseStatus(ResponseStatusException e) {
        HttpStatusCode statusCode = e.getStatusCode();
        HttpStatus known = HttpStatus.resolve(statusCode.value());
        String code = known != null ? known.name() : "HTTP_" + statusCode.value();
        String reason = e.getReason();
        String message = (reason == null || reason.isBlank()) ? "요청을 처리할 수 없습니다." : reason;
        if (statusCode.is5xxServerError()) {
            log.error("선언된 오류 응답 {}: {}", statusCode.value(), reason, e);
        } else {
            log.warn("선언된 오류 응답 {}: {}", statusCode.value(), reason);
        }
        return ResponseEntity.status(statusCode).headers(e.getHeaders()).body(ApiResponse.error(code, message));
    }

    /**
     * 경로 변수·쿼리 파라미터 형 변환 실패(예: 숫자 ID 자리에 {@code abc}) — 400.
     *
     * <p>종전에는 {@code Exception → 500} 이었다. 입력값과 변환 예외 원문은 응답에 넣지 않고 파라미터 이름만 알린다.</p>
     */
    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    public ApiResponse<Void> handleTypeMismatch(MethodArgumentTypeMismatchException e) {
        log.warn("파라미터 형식 오류: {}", e.getName());
        return ApiResponse.error("BAD_REQUEST", e.getName() + " 값의 형식이 올바르지 않습니다.");
    }

    /**
     * 비동기 작업 대기열 포화 — 503. Spring {@code TaskRejectedException} 은 {@link java.util.concurrent.RejectedExecutionException}
     * 하위 클래스라 함께 처리된다. 스레드풀 정보·예외 원문은 서버 로그에만 남기고 응답은 고정 문구다.
     */
    @ExceptionHandler(java.util.concurrent.RejectedExecutionException.class)
    @ResponseStatus(HttpStatus.SERVICE_UNAVAILABLE)
    public ApiResponse<Void> handleQueueFull(java.util.concurrent.RejectedExecutionException e) {
        log.warn("비동기 작업 대기열 포화: {}", e.getMessage());
        return ApiResponse.error("QUEUE_FULL", "비동기 작업 대기열이 가득 찼습니다. 잠시 후 다시 시도해 주세요.");
    }

    @ExceptionHandler(Exception.class)
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    public ApiResponse<Void> handleInternalError(Exception e) {
        log.error("내부 오류: {}", e.getMessage(), e);
        return ApiResponse.error("INTERNAL_ERROR", "서버 내부 오류가 발생했습니다.");
    }
}
