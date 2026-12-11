package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.dto.TrialCostCapView;
import com.cryptoautotrader.api.service.TrialCostCapReadService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 등록 시험 누적 매수 원가 한도 조회 — {@code GET /api/v1/trading/trial-cost-cap} (읽기 API 1단계, 2026-11-29).
 *
 * <p>인증은 기존 정책 그대로({@code SecurityConfig}: 공개 경로 목록 밖 → Bearer 토큰 필요). 응답 정의는 {@link TrialCostCapView}.
 * 조회 실패는 HTTP 503 + {@code TRIAL_COST_CAP_READ_FAILED} — 0·PASS 로 채운 값을 내지 않는다(오류 원문도 싣지 않는다).</p>
 */
@RestController
@RequestMapping("/api/v1/trading")
@RequiredArgsConstructor
@Slf4j
public class TrialCostCapController {

    public static final String READ_FAILED = "TRIAL_COST_CAP_READ_FAILED";

    private final TrialCostCapReadService readService;

    @GetMapping("/trial-cost-cap")
    public ResponseEntity<ApiResponse<TrialCostCapView>> get() {
        try {
            return ResponseEntity.ok(ApiResponse.ok(readService.read()));
        } catch (RuntimeException e) {
            log.error("🔴 시험 누적 한도 조회 실패 — 값 없이 오류로 응답: {}", e.toString(), e);
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(ApiResponse.error(READ_FAILED, "시험 누적 한도 조회 실패 — 값 없음(0 아님)"));
        }
    }
}
