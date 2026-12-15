package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.service.AccountReconciliationService;
import com.cryptoautotrader.api.service.AccountReconciliationService.AccountReconciliationResponse;
import com.cryptoautotrader.api.service.AccountReconciliationService.ReconciliationResult;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * <b>FD06 1차 — 읽기 전용 공유 계좌 ↔ 실자금 세션 자본 대조 API</b> (2026-12-15).
 *
 * <p>{@code SecurityConfig}의 {@code anyRequest().authenticated()} 정책에 자동 포함된다.
 * 거래소 조회가 불가한 경우 0원으로 대체하지 않고 HTTP 503({@code ApiResponse.error})을 반환한다.</p>
 */
@RestController
@RequestMapping("/api/v1/trading")
@RequiredArgsConstructor
public class AccountReconciliationController {

    private final AccountReconciliationService accountReconciliationService;

    /**
     * 공유 Upbit 계좌와 실자금 세션(LIVE·DYNAMIC REAL)의 원화·코인 수량 대조 결과를 조회한다.
     *
     * @param refresh {@code true}이면 30초 캐시를 우회해 거래소·DB를 강제 재조회
     * @return 정상 시 HTTP 200({@link AccountReconciliationResponse}), 거래소 불가 시 HTTP 503
     */
    @GetMapping("/account-reconciliation")
    public ResponseEntity<ApiResponse<AccountReconciliationResponse>> getAccountReconciliation(
            @RequestParam(defaultValue = "false") boolean refresh
    ) {
        ReconciliationResult result = accountReconciliationService.reconcile(refresh);
        if (!result.available()) {
            return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                    .body(ApiResponse.error(result.errorCode(), result.errorMessage()));
        }
        return ResponseEntity.ok(ApiResponse.ok(result.response()));
    }
}
