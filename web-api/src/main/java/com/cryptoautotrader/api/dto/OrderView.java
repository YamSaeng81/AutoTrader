package com.cryptoautotrader.api.dto;

import com.cryptoautotrader.api.entity.OrderEntity;
import com.fasterxml.jackson.annotation.JsonInclude;

import java.math.BigDecimal;
import java.time.Instant;

/**
 * 세션 주문 1행의 <b>허용 필드 응답</b> — LIVE {@code GET /trading/sessions/{id}/orders}·DYNAMIC {@code GET /dynamic-sessions/{id}/orders} 공용
 * (읽기 API 1단계, 2026-11-29).
 *
 * <p>엔티티를 그대로 직렬화하지 않는다. 아래 필드만 나간다. 새 필드는 여기에 명시적으로 더해야만 나간다.</p>
 *
 * <ul>
 *   <li>🔴 <b>나가지 않는 것</b>: {@code responseJson}(거래소 응답 원문), {@code clientOrderId}·{@code intentOwner}(내부 식별·소유 토큰),
 *       {@code failedReason}(거래소 오류 원문 — 대신 {@link #failureCode()} 와 원문 존재 여부 {@link #hasFailedReason()}),
 *       {@code exchangeOrderId} 전체값(대신 존재 여부 {@link #hasExchangeOrderId()}와 끝 6자리 {@link #exchangeOrderIdTail()}), 정산 재시도 내부 상태.</li>
 *   <li>🔴 값은 DB 원문 그대로다. NULL 은 NULL 로 나간다(0·종결로 바꾸지 않는다 — {@link JsonInclude.Include#ALWAYS}).
 *       {@code settlementFinal=false} 는 "확정 표시 없음"이지 미정산 확정이 아니다(정산 서비스가 이 표시를 세우지 않는 경로가 있다).</li>
 *   <li>{@code filledAt} 은 앱이 체결을 확인한 시각이다(거래소 체결 시각 아님). {@code reportedObservedAt} 은 거래소 보고를 관측한 시각.</li>
 *   <li>{@code positionId} 는 행의 원값이다. 이 세션의 포지션인지 다시 검증하거나 바로잡지 않는다.</li>
 * </ul>
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record OrderView(
        Long id,
        String sessionKind,
        Long sessionId,
        Long positionId,
        String coinPair,
        String side,
        String orderType,
        String state,
        BigDecimal price,
        BigDecimal quantity,
        BigDecimal filledQuantity,
        BigDecimal reservedKrw,
        BigDecimal executedFunds,
        BigDecimal appliedExecutedFunds,
        BigDecimal appliedPaidFee,
        BigDecimal reportedExecutedFunds,
        BigDecimal reportedPaidFee,
        BigDecimal reportedExecutedVolume,
        String reportedState,
        String feeSource,
        String fillPriceSource,
        Boolean fillAccountingPending,
        Boolean settlementFinal,
        String failureCode,
        boolean hasFailedReason,
        String unknownReason,
        String signalReason,
        boolean hasExchangeOrderId,
        String exchangeOrderIdTail,
        Instant createdAt,
        Instant intentCommittedAt,
        Instant claimedAt,
        Instant submittedAt,
        Instant filledAt,
        Instant cancelledAt,
        Instant cancelRequestedAt,
        Instant cancelConfirmedAt,
        Instant sellAppliedAt,
        Instant reportedObservedAt) {

    /** 거래소 주문번호는 끝 이 자리수만 보인다. 이보다 짧으면 아예 보이지 않는다. */
    public static final int EXCHANGE_ID_TAIL = 6;

    public static OrderView from(OrderEntity o) {
        return new OrderView(
                o.getId(),
                o.getSessionKind(),
                o.getSessionId(),
                o.getPositionId(),
                o.getCoinPair(),
                o.getSide(),
                o.getOrderType(),
                o.getState(),
                o.getPrice(),
                o.getQuantity(),
                o.getFilledQuantity(),
                o.getReservedKrw(),
                o.getExecutedFunds(),
                o.getAppliedExecutedFunds(),
                o.getAppliedPaidFee(),
                o.getReportedExecutedFunds(),
                o.getReportedPaidFee(),
                o.getReportedExecutedVolume(),
                o.getReportedState(),
                o.getFeeSource(),
                o.getFillPriceSource(),
                o.getFillAccountingPending(),
                o.getSettlementFinal(),
                o.getFailureCode(),
                o.getFailedReason() != null && !o.getFailedReason().isBlank(),
                o.getUnknownReason(),
                o.getSignalReason(),
                o.getExchangeOrderId() != null && !o.getExchangeOrderId().isBlank(),
                tail(o.getExchangeOrderId()),
                o.getCreatedAt(),
                o.getIntentCommittedAt(),
                o.getClaimedAt(),
                o.getSubmittedAt(),
                o.getFilledAt(),
                o.getCancelledAt(),
                o.getCancelRequestedAt(),
                o.getCancelConfirmedAt(),
                o.getSellAppliedAt(),
                o.getReportedObservedAt());
    }

    /** 끝 {@value #EXCHANGE_ID_TAIL}자리 앞에 "…" — 원문 전체를 다시 노출하지 않는다. NULL·빈 값·짧은 값은 NULL. */
    static String tail(String exchangeOrderId) {
        if (exchangeOrderId == null) return null;
        String v = exchangeOrderId.strip();
        if (v.length() <= EXCHANGE_ID_TAIL) return null;
        return "…" + v.substring(v.length() - EXCHANGE_ID_TAIL);
    }
}
