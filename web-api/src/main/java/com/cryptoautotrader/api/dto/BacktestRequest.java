package com.cryptoautotrader.api.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import lombok.Getter;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Map;

@Getter
@Setter
public class BacktestRequest {

    @NotBlank
    private String strategyType;

    @NotBlank
    private String coinPair;

    @NotBlank
    private String timeframe;

    @NotNull
    private LocalDate startDate;

    @NotNull
    private LocalDate endDate;

    private BigDecimal initialCapital;
    private BigDecimal slippagePct;
    private BigDecimal feePct;
    private Map<String, Object> config;

    /** 시간 초과 청산 기준(시간) — 미지정(null) 시 운영 기본값(24h), 0이면 비활성화 */
    private Integer maxHoldHours;
    /** 세션별 손절 하한(%) 오버라이드 — 미지정 시 risk_config 기본값 */
    private BigDecimal stopLossPct;
    /** 전략 SELL 청산 사용 여부 오버라이드 — 미지정 시 전역 설정 */
    private Boolean strategySignalExitEnabled;
    /** true이면 동적 엔진(DynamicTradingService)의 진입 문턱/감액/쿨다운 프로파일 재현 */
    private Boolean dynamicEntryProfile;
    /** 옵트인 이익 구간 전용 트레일링 SL 프로파일 — null이면 비활성 */
    @Valid
    private ProfitTrailingRequest profitTrailing;

    /** 옵트인 진입 품질 필터 프로파일(F1·F2·F3) — null이면 비활성 */
    @Valid
    private EntryFilterRequest entryFilter;

    /** 옵트인 역변동성 포지션 사이징 프로파일(H1 전용) — null이면 비활성 */
    @Valid
    private VolTargetRequest volTarget;

    // Fill Simulation
    private FillSimulationConfig fillSimulation;

    @Getter
    @Setter
    public static class FillSimulationConfig {
        private boolean enabled;
        private BigDecimal impactFactor;
        private BigDecimal fillRatio;
    }
}
