package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.ExecutionDriftLogEntity;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

public interface ExecutionDriftLogRepository extends JpaRepository<ExecutionDriftLogEntity, Long> {

    /** 전략별 최근 N건 drift 조회 */
    List<ExecutionDriftLogEntity> findTop50ByStrategyTypeOrderByExecutedAtDesc(String strategyType);

    /** 주문 ID 기준 중복 기록 여부 확인 (V102) */
    boolean existsByOrderId(Long orderId);

    /**
     * 전략별 기간 내 실거래 평균 slippage (V102: DYN_PAPER·PAPER 모의 슬리피지 오염 제외).
     * V73 이전 레거시 실거래 행은 session_kind IS NULL이므로 포함한다.
     */
    @Query("""
        SELECT COALESCE(AVG(d.slippagePct), 0)
          FROM ExecutionDriftLogEntity d
         WHERE d.strategyType = :strategyType
           AND d.executedAt >= :since
           AND (d.sessionKind IS NULL OR d.sessionKind IN ('LIVE', 'DYNAMIC'))
        """)
    BigDecimal avgSlippagePctSince(@Param("strategyType") String strategyType,
                                   @Param("since") Instant since);

    /** 기간 내 실거래 드리프트가 존재하는 전략 목록 (경보 점검용 — 모의 세션 제외) */
    @Query("""
        SELECT DISTINCT d.strategyType
          FROM ExecutionDriftLogEntity d
         WHERE d.executedAt >= :since
           AND (d.sessionKind IS NULL OR d.sessionKind IN ('LIVE', 'DYNAMIC'))
        """)
    List<String> findDistinctLiveStrategyTypesSince(@Param("since") Instant since);

    /** 세션별 최근 N건 drift 조회 */
    List<ExecutionDriftLogEntity> findTop20BySessionIdOrderByExecutedAtDesc(Long sessionId);

    /** FD13 3차 판단 근거 요약 — 세션 종류·번호·기간 내 drift(읽기 전용). */
    List<ExecutionDriftLogEntity> findAllBySessionKindAndSessionIdAndExecutedAtGreaterThanEqual(String sessionKind, Long sessionId, Instant from);
}
