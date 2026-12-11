package com.cryptoautotrader.api.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import org.springframework.data.domain.Page;

import java.time.Instant;
import java.util.List;

/**
 * DYNAMIC 세션 주문 페이지 응답 — {@code GET /api/v1/dynamic-sessions/{id}/orders} (읽기 API 1단계, 2026-11-29).
 *
 * <pre>
 * { sessionKind: "DYNAMIC"|"DYN_PAPER", sessionId, tradingMode: "REAL"|"PAPER", asOf, sort,
 *   page: { number, size, totalElements, totalPages }, content: [OrderView] }
 * </pre>
 *
 * <p>{@code sessionKind} 는 세션 행의 모드에서 정한 조회 범위다(경로 ID 와 함께 이 쌍의 주문만 들어 있다).
 * {@code asOf} 는 서버가 이 응답을 만든 시각이며 각 주문 값의 원천 시각이 아니다.</p>
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record SessionOrderPageView(String sessionKind, Long sessionId, String tradingMode, Instant asOf, String sort,
                                   PageInfo page, List<OrderView> content) {

    public record PageInfo(int number, int size, long totalElements, int totalPages) {
    }

    public static SessionOrderPageView of(String sessionKind, Long sessionId, String tradingMode, Instant asOf, String sort,
                                          Page<OrderView> p) {
        return new SessionOrderPageView(sessionKind, sessionId, tradingMode, asOf, sort,
                new PageInfo(p.getNumber(), p.getSize(), p.getTotalElements(), p.getTotalPages()), p.getContent());
    }
}
