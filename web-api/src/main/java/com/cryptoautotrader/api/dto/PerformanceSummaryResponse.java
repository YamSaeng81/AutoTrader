package com.cryptoautotrader.api.dto;

import lombok.Builder;
import lombok.Data;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

@Data
@Builder
public class PerformanceSummaryResponse {

    private BigDecimal totalRealizedPnl;
    private BigDecimal totalUnrealizedPnl;
    private BigDecimal totalPnl;
    private BigDecimal totalInitialCapital;
    private BigDecimal returnRatePct;
    private BigDecimal totalFee;
    private int totalTrades;
    private int winCount;
    private int lossCount;
    private BigDecimal winRatePct;

    // 리스크 조정 지표
    private BigDecimal mddPct;
    private BigDecimal sharpeRatio;
    private BigDecimal sortinoRatio;
    private BigDecimal calmarRatio;
    private BigDecimal winLossRatio;
    private BigDecimal recoveryFactor;
    private BigDecimal avgProfitPct;
    private BigDecimal avgLossPct;
    private int maxConsecutiveLoss;
    private Map<String, BigDecimal> monthlyReturns;

    /** 전체 레짐별 성과 요약 */
    private Map<String, RegimeStat> regimeBreakdown;

    /**
     * 전체 청산 경로별 성과 요약 — 실제 청산이 SL/TP/전략SELL/강제청산 중 무엇으로 이뤄졌는지 분포.
     * 카테고리: STOP_LOSS(손절) / TAKE_PROFIT(익절) / STRATEGY_SELL(전략 신호) /
     * FORCED_STOP(세션정지·비상정지 강제청산) / PHANTOM(§15 거래소 잔고 대조 자동정리) /
     * BUY_FAILED(매수 실패로 인한 무효 포지션 — 실제 거래 아님) / OTHER(분류 불가)
     */
    private Map<String, RegimeStat> exitReasonBreakdown;

    private List<SessionPerformance> sessions;

    /** 청산 대기(미정산 보유) 수 — 0 보다 크면 미실현·총손익·수익률은 null(평가 불가)이다 (2026-11-11, v1.148 W4). */
    private int pendingCloseCount;
    private String valuationStatus;

    /**
     * (2026-12-22 1월 준비, 선택) DYNAMIC REAL 세션별 요약 — dynamic_session.tradingMode='REAL' 이고 DELETED 가 아닌 세션만.
     * 위 LIVE 집계 필드(totalPnl·sessions 등)에는 합산하지 않는다. PAPER(DYN_PAPER)·paper_trading 은 포함하지 않는다.
     */
    private List<SessionPerformance> dynamicRealSessions;

    /** (2026-12-22 1월 준비, 선택) DYNAMIC REAL 합산 요약. */
    private DynamicSummary dynamicSummary;

    @Data
    @Builder
    public static class DynamicSummary {
        private int sessionCount;
        private BigDecimal totalInitialCapital;
        private BigDecimal totalRealizedPnl;
        private BigDecimal totalUnrealizedPnl;
        private BigDecimal totalPnl;
        private BigDecimal returnRatePct;
        private int totalTrades;
        private int winCount;
        private BigDecimal winRatePct;
    }

    /** 레짐별 집계 통계 */
    @Data
    @Builder
    public static class RegimeStat {
        private int trades;
        private int wins;
        private BigDecimal winRatePct;
        private BigDecimal totalPnl;
    }

    @Data
    @Builder
    public static class SessionPerformance {
        private Long sessionId;
        private String strategyType;
        private String coinPair;
        private String timeframe;
        private String status;
        private BigDecimal initialCapital;
        /** 현재 총자산 — 청산 대기가 있으면 null(평가 불가). 그때 마지막 기록 총자산은 lastRecordedTotalKrw (v1.150 §3-3). */
        private BigDecimal currentAsset;
        /** 청산 대기가 있을 때만 — 기록된 총자산(기록 시각 미상, 현재 평가 아님). 대기가 없으면 null. */
        private BigDecimal lastRecordedTotalKrw;
        private BigDecimal realizedPnl;
        private BigDecimal unrealizedPnl;
        private BigDecimal totalPnl;
        private BigDecimal returnRatePct;
        private BigDecimal totalFee;
        private int totalTrades;
        private int winCount;
        private BigDecimal winRatePct;
        private String startedAt;
        private String stoppedAt;
        /** 청산 대기 수 — 0 보다 크면 unrealizedPnl·totalPnl·returnRatePct 는 null(평가 불가) (v1.148 W4). */
        private int pendingCloseCount;
        private String valuationStatus;

        // 리스크 조정 지표
        private BigDecimal mddPct;
        private BigDecimal sharpeRatio;
        private BigDecimal sortinoRatio;
        private BigDecimal winLossRatio;
        private BigDecimal avgProfitPct;
        private BigDecimal avgLossPct;
        private int maxConsecutiveLoss;
        private Map<String, BigDecimal> monthlyReturns;

        /** 세션 내 레짐별 성과 */
        private Map<String, RegimeStat> regimeBreakdown;

        /** 세션 내 청산 경로별 성과 */
        private Map<String, RegimeStat> exitReasonBreakdown;
    }
}
