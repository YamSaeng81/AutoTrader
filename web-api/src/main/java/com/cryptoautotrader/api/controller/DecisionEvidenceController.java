package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.service.DecisionEvidenceService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * FD13 3차 — 세션 판단 근거·설정 출처·국면/차단/실행비용 통합 요약 읽기 API.
 *
 * <p>보호 66세션({@code PAPER #522..587})은 HTTP 403, 잘못된 파라미터는 400, 없는 세션은 404
 * ({@link GlobalExceptionHandler} 표준 처리).</p>
 */
@RestController
@RequestMapping("/api/v1/logs")
@RequiredArgsConstructor
public class DecisionEvidenceController {

    private final DecisionEvidenceService service;

    @GetMapping("/decision-evidence")
    public ApiResponse<DecisionEvidenceService.Evidence> decisionEvidence(
            @RequestParam String sessionType,
            @RequestParam Long sessionId,
            @RequestParam(defaultValue = "30") int days) {
        return ApiResponse.ok(service.summarize(sessionType, sessionId, days));
    }
}
