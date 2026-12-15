package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.service.CapitalLedgerService;
import com.cryptoautotrader.api.service.CapitalLedgerService.SessionLedgerResponse;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.SessionKind;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * <b>FD02 — 실자금 세션별 자금 변동 원장 단건 조회 API</b> (2026-12-15).
 *
 * <p>{@code SecurityConfig} 의 {@code anyRequest().authenticated()} 정책에 자동 포함된다.
 * 일괄·집계 엔드포인트는 제공하지 않고 단건 조회({@code GET /api/v1/trading/capital-ledger/{kind}/{sessionId}})만 노출한다.
 * 보호 66세션({@code PAPER #522..587})은 서비스 계층에서 HTTP 403, 그 외 비실자금 세션은 HTTP 400, 미존재 세션은 HTTP 404로 거절한다.</p>
 */
@RestController
@RequestMapping("/api/v1/trading/capital-ledger")
@RequiredArgsConstructor
public class CapitalLedgerController {

    private final CapitalLedgerService capitalLedgerService;

    /**
     * 단건 실자금 세션의 원장 요약 및 이벤트 목록({@code id DESC})을 조회한다.
     *
     * @param kind      세션 종류({@code LIVE}, {@code DYNAMIC}; 보호 {@code PAPER #522..587}은 403, 그 외 모의는 400)
     * @param sessionId 세션 PK(양수)
     * @param eventType 이벤트 유형 필터(선택)
     * @param beforeId  이전 페이지 마지막 이벤트 ID 커서(선택, 양수)
     * @param limit     페이지 크기(1~500, 생략 시 100)
     * @return 단건 세션 원장 요약 및 이벤트 페이지
     */
    @GetMapping("/{kind}/{sessionId}")
    public ApiResponse<SessionLedgerResponse> getSessionCapitalLedger(
            @PathVariable SessionKind kind,
            @PathVariable long sessionId,
            @RequestParam(required = false) String eventType,
            @RequestParam(required = false) Long beforeId,
            @RequestParam(required = false) Integer limit
    ) {
        return ApiResponse.ok(
                capitalLedgerService.querySessionLedger(kind, sessionId, eventType, beforeId, limit));
    }
}
