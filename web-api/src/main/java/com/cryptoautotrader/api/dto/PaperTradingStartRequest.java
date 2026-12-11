package com.cryptoautotrader.api.dto;

import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import lombok.Getter;
import lombok.Setter;

import java.math.BigDecimal;
import java.util.Map;

@Getter
@Setter
public class PaperTradingStartRequest {

    @NotBlank
    private String strategyType;

    @NotBlank
    private String coinPair;

    @NotBlank
    private String timeframe;

    /**
     * 최소 원금은 {@link com.cryptoautotrader.api.service.PaperMaxInvestment#capitalViolation} 이 정한다 —
     * 종전과 같이 100,000원, {@code strategyParams.paperMaxInvestment} 를 지정한 세션만 5,000원부터 (2026-11-10).
     */
    @NotNull
    @DecimalMin("5000")
    private BigDecimal initialCapital;

    private Map<String, Object> strategyParams;

    /**
     * 손절률(%) — 미지정 시 {@code risk_config} 기본값(5.0).
     * LIVE 세션과 동일 조건으로 검증하려면 그 세션의 값을 그대로 넣을 것. (2026-08-06 LIVE 정렬)
     */
    private BigDecimal stopLossPct;

    /** 투자 비율(0.1~1.0) — 미지정 시 {@code risk_config} 기본값(0.80). */
    private BigDecimal investRatio;

    /** 최대 보유시간(시) — time stop. 미지정·0 이하면 비활성(LIVE 기본값과 동일). */
    private Integer maxHoldHours;

    /**
     * 편도 체결 슬리피지(%) — 0.1 = 0.1%. 미지정이면 종전 상수(0.1%)를 쓰고 세션에 저장하지 않는다(V95).
     * 새 후보 B 검증의 STRESS 팔(0.2)을 위해 추가했다. 허용 범위 0~1%.
     */
    @DecimalMin("0")
    @jakarta.validation.constraints.DecimalMax("1")
    @jakarta.validation.constraints.Digits(integer = 1, fraction = 4)   // 저장 비율이 소수 6자리 안에 정확히 들어가도록
    private BigDecimal slippagePct;

    private boolean enableTelegram = false;

    @AssertTrue(message = "초기 자본은 100,000원 이상이어야 한다 (strategyParams.paperMaxInvestment 를 지정한 세션만 5,000원부터 허용, 상한은 5,000원 이상의 숫자, 명시적 null 불가)")
    @com.fasterxml.jackson.annotation.JsonIgnore
    public boolean isCapitalWithinPaperFloor() {
        return com.cryptoautotrader.api.service.PaperMaxInvestment.capitalViolation(initialCapital, strategyParams) == null;
    }

    @AssertTrue(message = "strategyParams.paperExecutionMode 의 허용 값은 LIVE_ALIGNED 뿐이다 (종전 모드는 키를 뺀다)")
    @com.fasterxml.jackson.annotation.JsonIgnore
    public boolean isExecutionModeValid() {
        return com.cryptoautotrader.api.service.PaperExecutionMode.violation(strategyParams) == null;
    }
}
