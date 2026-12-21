package com.cryptoautotrader.api.entity;

import jakarta.persistence.*;
import lombok.*;

import java.math.BigDecimal;
import java.time.Instant;

/**
 * 포지션 엔티티 — V4 position 테이블 매핑
 */
@Entity
@Table(name = "position")
// 바뀐 열만 UPDATE 한다 (2026-10-16, 재시작 시험 S18b) — <b>보조 방어</b>다. 이중 매도의 직접 수정은 평가 루프의 조건부 단일 UPDATE
// (PositionRepository.updateUnrealizedPnlIfOpen)이다. 🔴 보호 범위: 같은 영속성 컨텍스트가 관리하는 엔티티의 변경 감지에서 손대지 않은 열을
// 쓰지 않는 것뿐이다. 낡은 분리(detached) 엔티티를 merge/save 하는 경로는 그 엔티티의 값을 현재 행과 비교해 다른 열을 모두 쓰므로 갱신 유실을
// 막지 못한다 — 버전 열(낙관적 잠금)이 없는 한 그 경로들의 갱신 유실은 남는다.
@org.hibernate.annotations.DynamicUpdate
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class PositionEntity {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "coin_pair", nullable = false, length = 20)
    private String coinPair;

    @Column(nullable = false, length = 4)
    private String side;

    @Column(name = "entry_price", nullable = false, precision = 20, scale = 8)
    private BigDecimal entryPrice;

    @Column(name = "avg_price", nullable = false, precision = 20, scale = 8)
    private BigDecimal avgPrice;

    @Column(nullable = false, precision = 20, scale = 8)
    private BigDecimal size;

    @Column(name = "unrealized_pnl", precision = 20, scale = 8)
    private BigDecimal unrealizedPnl;

    @Column(name = "realized_pnl", precision = 20, scale = 8)
    private BigDecimal realizedPnl;

    @Column(name = "strategy_config_id")
    private Long strategyConfigId;

    @Column(length = 10)
    private String status;

    @Column(name = "opened_at")
    private Instant openedAt;

    @Column(name = "closed_at")
    private Instant closedAt;

    /** CLOSING 상태 진입 시각 — 5분 초과 시 reconcileClosingPositions()에서 OPEN 롤백 */
    @Column(name = "closing_at")
    private Instant closingAt;

    @Column(name = "session_id")
    private Long sessionId;

    /**
     * 소속 세션 테이블 구분 — LIVE(live_trading_session) / DYNAMIC(dynamic_session).
     * 두 세션 테이블 모두 BIGSERIAL 이라 session_id 값이 겹칠 수 있어 이 컬럼 없이는
     * 어느 세션 소속인지 구분할 수 없다.
     */
    @Column(name = "session_kind", nullable = false, length = 10)
    private String sessionKind;

    @Column(name = "position_fee", precision = 20, scale = 2)
    private BigDecimal positionFee;

    /** 매수 시 차감된 KRW 금액 — 주문 엔티티 없이도 KRW 복원 가능하도록 포지션에 직접 저장 */
    @Column(name = "invested_krw", precision = 20, scale = 8)
    private BigDecimal investedKrw;

    /**
     * 진입 배정액 (V90, 2026-10-15) — 포지션별 {@code CAPITAL_LOSS} 의 분모. 실자금 매수 예약 때 한 번 쓴다.
     *
     * <p>🔴 {@code updatable = false} — 엔티티 저장으로는 바뀌지 않는다. {@link #investedKrw} 는 체결 정산이 실제 사용액으로
     * 덮어쓰므로(추가 체결·수수료 정정) 분모가 될 수 없다.</p>
     */
    @Column(name = "entry_allocation_krw", precision = 20, scale = 8, updatable = false)
    private BigDecimal entryAllocationKrw;

    /**
     * 포지션 고점 평가액 (V90) — 포지션별 {@code MAX_DRAWDOWN} 의 분모. 🔴 엔티티는 읽기만 한다 — {@code PositionLimitGuard} 가
     * 조건부 UPDATE(더 클 때만)로 올린다. 엔진이 먼저 읽어 둔 엔티티를 저장해도 고점이 되돌아가지 않는다.
     */
    @Column(name = "peak_value_krw", precision = 24, scale = 8, insertable = false, updatable = false)
    private BigDecimal peakValueKrw;

    /** 진입 시 계산된 손절가 (null이면 세션 stopLossPct 기반 % 비교로 대체) */
    @Column(name = "stop_loss_price", precision = 20, scale = 8)
    private BigDecimal stopLossPrice;

    /** 진입 시 계산된 익절가 (null이면 익절 자동 청산 미적용) */
    @Column(name = "take_profit_price", precision = 20, scale = 8)
    private BigDecimal takeProfitPrice;

    /** 진입 시점 시장 레짐 (TREND / RANGE / VOLATILITY / TRANSITIONAL) */
    @Column(name = "market_regime", length = 20)
    private String marketRegime;

    @PrePersist
    void prePersist() {
        if (status == null) status = "OPEN";
        if (openedAt == null) openedAt = Instant.now();
        if (unrealizedPnl == null) unrealizedPnl = BigDecimal.ZERO;
        if (realizedPnl == null) realizedPnl = BigDecimal.ZERO;
        if (positionFee == null) positionFee = BigDecimal.ZERO;
        if (sessionKind == null) sessionKind = "LIVE";
    }

    /**
     * 이 행을 만든 매매 규칙 지문 (V71, 2026-08-19).
     *
     * <p>규칙이 바뀌어도 과거 데이터를 버리지 않기 위한 라벨이다 — 같은 지문끼리만 합산하면
     * 표본이 오염되지 않는다. NULL 은 V71 이전 데이터로 <b>규칙 미상</b>을 뜻하며,
     * 소급 추정하지 않는다(근거가 없다). 원문은 {@code ruleset_snapshot} 에서 역참조한다.</p>
     */
    @Column(name = "ruleset_hash", length = 16)
    private String rulesetHash;

    public String getRulesetHash() { return rulesetHash; }
    public void setRulesetHash(String rulesetHash) { this.rulesetHash = rulesetHash; }

    /**
     * 이 포지션이 <b>왜</b> 청산됐는가 (V73, 2026-08-19). {@link ExitReason} 참조.
     *
     * <p>{@code order.signal_reason} 자유 텍스트는 사람이 읽을 정보(구체적 가격·지표값)를,
     * 이 컬럼은 집계 가능한 축을 담당한다. NULL 은 V73 이전 데이터이거나 아직 미청산이다.</p>
     */
    @Convert(converter = ExitReasonAttributeConverter.class)
    @Column(name = "exit_reason", length = 20)
    private ExitReason exitReason;

    public ExitReason getExitReason() { return exitReason; }
    public void setExitReason(ExitReason exitReason) { this.exitReason = exitReason; }
}
