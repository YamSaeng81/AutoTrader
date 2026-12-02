package com.cryptoautotrader.api.exception;

/**
 * 기대 실행 확인 불가 — 세션 실행 잠금을 제한 시간 안에 잡지 못했거나 확인용 DB 읽기가 실패했다 (503 {@code EXECUTION_CHECK_UNAVAILABLE}, 12-03 §1).
 *
 * <p>🔴 이 예외는 기대값이 있는 정지·비상정지의 <b>확인 단계에서만</b> 던진다. 취소·청산·상태 전이 전이고 트랜잭션은 롤백된다. 성공도 실행 변경
 * ({@link ExecutionChangedException})도 아니다 — 호출자는 같은 실행인지 모른다. 응답 문구는 고정이며 원인 예외(SQL·잠금 원문)는 서버 로그에만
 * 남긴다. {@link IllegalStateException} 을 상속하지 않는다 — DYNAMIC 컨트롤러가 그 계열을 200+본문 오류로 바꾸기 때문이다.</p>
 */
public class ExecutionCheckUnavailableException extends RuntimeException {

    public ExecutionCheckUnavailableException(String message, Throwable cause) {
        super(message, cause);
    }
}
