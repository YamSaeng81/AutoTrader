package com.cryptoautotrader.api.controller;

import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import java.time.Instant;
import java.time.format.DateTimeParseException;

/**
 * stop·emergency-stop 의 선택 파라미터 {@code expectedStartedAt} 해석 (12-02 야간 §1).
 *
 * <p>파라미터가 <b>없을 때만</b> 기대값 없음(기존 수동 계약)이다. 있는데 비었거나 ISO-8601 Instant 가 아니면 400 — 빈 값이 "기대값 없음" 으로
 * 바뀌어 기존 정지가 실행되면 안 되기 때문이다. 문자열로 받아 여기서 직접 해석한다(프레임워크 변환은 빈 값을 {@code null} 로 바꾼다).</p>
 */
final class ExpectedExecutionParam {

    static final String NAME = "expectedStartedAt";

    private ExpectedExecutionParam() {
    }

    static Instant parse(String raw) {
        if (raw == null) {
            return null;
        }
        if (raw.isBlank()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, NAME + " 값이 비었습니다 — 생략하거나 ISO-8601 Instant 를 주세요.");
        }
        try {
            return Instant.parse(raw.trim());
        } catch (DateTimeParseException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    NAME + " 형식이 올바르지 않습니다 — ISO-8601 Instant(예: 2026-12-02T07:29:27.594155Z)여야 합니다.");
        }
    }
}
