package com.cryptoautotrader.api.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotEmpty;
import lombok.Getter;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

/**
 * 다수 코인 × 다수 전략 Walk-Forward 배치 실행 요청 DTO.
 * 모든 (coinPair × strategyType) 조합에 대해 순차적으로 Walk-Forward가 실행된다.
 */
@Getter
@Setter
public class WalkForwardBatchRequest {

    /** 테스트할 코인 목록 (예: ["KRW-BTC", "KRW-ETH"]) */
    @NotEmpty(message = "coinPairs는 1개 이상이어야 합니다")
    private List<String> coinPairs;

    /** 테스트할 전략 목록 (예: ["COMPOSITE_BREAKOUT", "COMPOSITE_MOMENTUM"]) */
    @NotEmpty(message = "strategyTypes는 1개 이상이어야 합니다")
    private List<String> strategyTypes;

    private String timeframe;

    private LocalDate startDate;

    private LocalDate endDate;

    /** 학습 기간 비율 (기본 0.7 = 70%) */
    private double inSampleRatio = 0.7;

    /** 윈도우 분할 수 (기본 5) */
    private int windowCount = 5;

    private BigDecimal initialCapital;
    private BigDecimal slippagePct;
    private BigDecimal feePct;

    /**
     * 선택적 최대 보유 시간(시간). 0이면 TIME_STOP 비활성(예: DAILY_SMA20).
     * null이면 기존 기본값(24시간)을 유지한다.
     */
    @Min(value = 0, message = "maxHoldHours는 0 이상이어야 합니다")
    private Integer maxHoldHours;

    /**
     * 선택적 손절 하한(%). null이면 기본값(5.0%)을 유지한다.
     */
    @DecimalMin(value = "0.1", message = "stopLossPct는 0.1% 이상이어야 합니다")
    @DecimalMax(value = "50.0", message = "stopLossPct는 50.0% 이하여야 합니다")
    private BigDecimal stopLossPct;

    /**
     * 선택적 전략 SELL 청산 허용 스위치. null이면 전역 설정/전략 기본값을 따른다.
     */
    private Boolean signalExitEnabled;

    /**
     * 옵트인 이익 구간 전용 트레일링 SL 프로파일. null이면 비활성(기존 v6 동일).
     */
    @Valid
    private ProfitTrailingRequest profitTrailing;

    /**
     * 옵트인 진입 품질 필터 프로파일(F1·F2·F3). null이면 비활성(기존 v6 동일).
     */
    @Valid
    private EntryFilterRequest entryFilter;

    /**
     * 옵트인 역변동성 포지션 사이징 프로파일(H1 전용). null이면 비활성(기존 v6 동일).
     */
    @Valid
    private VolTargetRequest volTarget;
}
