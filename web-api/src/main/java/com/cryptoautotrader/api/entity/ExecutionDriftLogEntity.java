package com.cryptoautotrader.api.entity;

import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.CreationTimestamp;

import java.math.BigDecimal;
import java.time.Instant;

/**
 * 20260415_analy.md Tier 3 §14 — 실전/백테스트 drift 트래커.
 *
 * <p>실전 매매 체결가와 신호 생성 시점의 가정 체결가 간 편차를 거래별로 저장한다.
 * 누적 drift 가 임계치를 초과하면 알림을 발생시켜 백테스트-실전 갭을 조기 감지한다.</p>
 */
@Entity
@Table(name = "execution_drift_log")
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ExecutionDriftLogEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /**
     * 세션 출처 (V73, 2026-08-19). {@code dynamic_session} 과 {@code live_trading_session} 은
     * 별도 시퀀스라 {@code session_id} 만으로는 어느 엔진의 세션인지 알 수 없다.
     */
    @Column(name = "session_kind", length = 20)
    private String sessionKind;

    @Column(name = "session_id", nullable = false)
    private Long sessionId;

    @Column(name = "coin_pair", nullable = false, length = 20)
    private String coinPair;

    @Column(name = "strategy_type", nullable = false, length = 80)
    private String strategyType;

    /** BUY 또는 SELL */
    @Column(name = "side", nullable = false, length = 10)
    private String side;

    /** 신호 생성 시 가정 체결가 (예: 캔들 종가) — V102에서 소수점 8자리로 확장 */
    @Column(name = "signal_price", nullable = false, precision = 20, scale = 8)
    private BigDecimal signalPrice;

    /** 실제 체결가 — V102에서 소수점 8자리로 확장 */
    @Column(name = "fill_price", nullable = false, precision = 20, scale = 8)
    private BigDecimal fillPrice;

    /**
     * 원본 주문 ID (V102, FK 없음, 부분 유니크 인덱스).
     * 부분 체결/정정 재시도 및 경로 간 중복 드리프트 기록을 차단한다. 레거시 행은 NULL.
     */
    @Column(name = "order_id")
    private Long orderId;

    /** slippage(%) = (fillPrice - signalPrice) / signalPrice × 100 */
    @Column(name = "slippage_pct", nullable = false, precision = 10, scale = 6)
    private BigDecimal slippagePct;

    /**
     * 거래소 주문 제출 HTTP 왕복 지연(ms, V104, nullable).
     * {@code System.nanoTime()} 단조 시계로 측정하며, 계측 전 행·PAPER·재기동 복구 정산은 {@code NULL}.
     */
    @Column(name = "latency_ms")
    private Long latencyMs;

    @Column(name = "executed_at", nullable = false)
    private Instant executedAt;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;
}
