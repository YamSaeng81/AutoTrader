package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.PositionEntity;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

@Repository
public interface PositionRepository extends JpaRepository<PositionEntity, Long> {

    /** 특정 상태의 포지션 조회 (예: "OPEN") */
    List<PositionEntity> findByStatus(String status);

    /** 특정 세션 종류(LIVE/DYNAMIC) + 상태의 포지션 조회 — reconcile 로직의 세션 테이블 혼선 방지용 */
    List<PositionEntity> findBySessionKindAndStatus(String sessionKind, String status);

    /**
     * §15-역 미추적 잔고 대조용 실자금 활성 포지션 조회 (OPEN/CLOSING, size &gt; 0).
     *
     * <p>{@code DYN_PAPER} 및 {@code PAPER} 세션 소속 포지션을 DB 단계에서 배제해
     * 모의 보유량이 실자금 추적량({@code trackedByCurrency})을 부풀리는 거짓 음성을 방지한다.
     * OPEN↔CLOSING 전환 중 누락을 막기 위해 단일 SQL로 조회한다.</p>
     */
    @Query("SELECT p FROM PositionEntity p WHERE p.status IN ('OPEN', 'CLOSING') "
            + "AND p.size > 0 "
            + "AND ("
            + "  (p.sessionKind = 'LIVE' AND NOT EXISTS ("
            + "    SELECT 1 FROM LiveTradingSessionEntity l "
            + "    WHERE l.id = p.sessionId AND (l.sessionType IS NULL OR l.sessionType <> 'REAL')"
            + "  )) "
            + "  OR "
            + "  (p.sessionKind = 'DYNAMIC' AND NOT EXISTS ("
            + "    SELECT 1 FROM DynamicSessionEntity d "
            + "    WHERE d.id = p.sessionId AND (d.tradingMode IS NULL OR d.tradingMode <> 'REAL')"
            + "  ))"
            + ")")
    List<PositionEntity> findActiveRealPositionsForReconcile();

    /**
     * 특정 코인+상태의 포지션 조회.
     *
     * <p>⚠️ 여러 세션(실전 N개 + 동적 N개)이 <b>같은 코인을 동시에 보유</b>할 수 있으므로 이 조회는
     * 다건을 반환할 수 있다. Optional 시그니처는 그 경우 {@code NonUniqueResultException} 을 던지거나
     * (LIMIT 적용 시) 다른 세션의 포지션을 잘못 채택한다. 신규 코드는
     * {@link #findAllByCoinPairAndStatus} 또는 sessionKind/sessionId 를 포함한 조회를 사용할 것.
     */
    @Deprecated
    Optional<PositionEntity> findByCoinPairAndStatus(String coinPair, String status);

    /** 특정 코인+상태의 포지션 전체 조회 — 세션 간 동일 코인 동시 보유를 정상 처리 */
    List<PositionEntity> findAllByCoinPairAndStatus(String coinPair, String status);

    /** 전체 포지션 최신순 조회 */
    List<PositionEntity> findAllByOrderByOpenedAtDesc();

    /** 전체 포지션 페이징 조회 */
    Page<PositionEntity> findAllByOrderByOpenedAtDesc(Pageable pageable);

    /** 열린 포지션 수 카운트 (전체 — RiskManagementService용) */
    long countByStatus(String status);

    /** 실제 체결된 포지션 수 카운트 (size > 0 — 고아 포지션 제외, 리스크 한도 계산용) */
    @Query("SELECT COUNT(p) FROM PositionEntity p WHERE p.status = :status AND p.size > 0")
    long countRealPositionsByStatus(@Param("status") String status);

    /**
     * 공유 풀의 <b>점유 슬롯 수</b> — 실자금 포지션(LIVE·DYNAMIC) 중 열린 것 (2026-10-12).
     *
     * <p>🔴 {@code size > 0} 으로 거르지 <b>않는다.</b> 체결 전 포지션(size=0)이 바로 예약된 슬롯이다 —
     * 걸러내면 미체결 매수가 슬롯을 차지하지 않아 동시 보유 상한을 넘는다(2026-10-06 검토 §1.5-②).
     * 철회·실패한 매수의 size=0 포지션은 고아 정리가 닫을 때까지 점유로 센다 — 과소 승인 쪽이다.</p>
     *
     * <p>{@code excludeId} 는 같은 트랜잭션에서 방금 만든 자기 슬롯을 빼기 위해서다.</p>
     */
    @Query("SELECT COUNT(p) FROM PositionEntity p WHERE p.status IN ('OPEN', 'CLOSING') "
            + "AND p.sessionKind IN ('LIVE', 'DYNAMIC') AND p.id <> :excludeId")
    long countPoolSlots(@Param("excludeId") Long excludeId);

    /**
     * 공유 풀의 <b>노출</b> — 열린 실자금 포지션의 배정액({@code investedKrw}) 합 (2026-10-12).
     *
     * <p>🔴 평가액이 아니라 <b>배정액</b>이다. 가격이 움직여도 한도가 움직이지 않게 하고, 체결 전
     * 예약분(size=0)과 보유분을 같은 기준으로 센다. 배정액이 없는 과거 포지션은 평균단가 × 수량으로
     * 대신한다 — 빼먹으면 그 노출이 0 으로 보인다.</p>
     */
    @Query("SELECT COALESCE(SUM(COALESCE(p.investedKrw, p.avgPrice * p.size)), 0) FROM PositionEntity p WHERE p.status IN ('OPEN', 'CLOSING') "
            + "AND p.sessionKind IN ('LIVE', 'DYNAMIC') AND p.id <> :excludeId")
    BigDecimal sumPoolExposureKrw(@Param("excludeId") Long excludeId);

    /** 실전매매 세션에 연결된 포지션 수 카운트 (session_id가 있는 것만) */
    long countBySessionIdIsNotNullAndStatus(String status);

    /**
     * 세션 종류별 포지션 수 카운트 — 실전매매(LIVE) 요약에 동적 세션(DYNAMIC) 포지션이
     * 섞여 집계되는 것을 막는다. session_id가 없는 수동/전역 포지션은 제외.
     */
    long countBySessionKindAndSessionIdIsNotNullAndStatus(String sessionKind, String status);

    /** 세션 종류 + ID의 전체 포지션 최신순 조회 — 동적 세션 보유 이력 화면용 */
    List<PositionEntity> findBySessionKindAndSessionIdOrderByOpenedAtDesc(String sessionKind, Long sessionId);

    /**
     * 세션 종류별 실현+미실현 손익 합계 — 손익 요약이 세션 종류를 넘나들지 않도록 DB에서 집계.
     * 실현손익은 전 기간 누적, 미실현은 OPEN 포지션만 반영한다.
     */
    @Query("SELECT COALESCE(SUM(p.realizedPnl), 0) + " +
           "       COALESCE(SUM(CASE WHEN p.status = 'OPEN' THEN p.unrealizedPnl ELSE 0 END), 0) " +
           "FROM PositionEntity p WHERE p.sessionKind = :sessionKind")
    BigDecimal sumTotalPnlBySessionKind(@Param("sessionKind") String sessionKind);

    /** 특정 세션의 특정 상태 포지션 조회 */
    List<PositionEntity> findBySessionIdAndStatus(Long sessionId, String status);

    /**
     * 세션 종류(LIVE/DYNAMIC) + ID + 상태 포지션 조회 — live_trading_session과 dynamic_session이
     * 별도 BIGSERIAL이라 같은 sessionId가 겹칠 수 있으므로(2026-07-02 감사 D-2), 세션 ID만으로
     * 조회하면 다른 종류 세션의 포지션을 잘못 채택할 위험이 있다. 신규 코드는 이 메서드를 사용한다.
     */
    List<PositionEntity> findBySessionKindAndSessionIdAndStatus(String sessionKind, Long sessionId, String status);

    /**
     * 세션 종류 + ID + 여러 상태를 <b>한 SQL</b>({@code status IN (…)})로 조회한다 (2026-10-29, #5 리뷰 29차).
     * 정지의 정리 대기 등록용 — 상태별로 따로 읽으면 두 조회 사이에 OPEN↔CLOSING 이 바뀐 포지션을 둘 다 놓친다.
     */
    List<PositionEntity> findBySessionKindAndSessionIdAndStatusIn(String sessionKind, Long sessionId, Collection<String> statuses);

    /** 특정 세션의 전체 포지션 조회 */
    List<PositionEntity> findBySessionId(Long sessionId);

    /** 세션 종류 + ID의 전체 포지션 조회 (D-2 sessionId 충돌 방지) */
    List<PositionEntity> findBySessionKindAndSessionId(String sessionKind, Long sessionId);

    /** 특정 세션 + 코인 + 상태 포지션 조회 */
    Optional<PositionEntity> findBySessionIdAndCoinPairAndStatus(Long sessionId, String coinPair, String status);

    /** 세션 종류 + ID + 코인 + 상태 포지션 조회 (D-2 sessionId 충돌 방지) */
    Optional<PositionEntity> findBySessionKindAndSessionIdAndCoinPairAndStatus(
            String sessionKind, Long sessionId, String coinPair, String status);

    /**
     * 위와 같은 조건의 <b>List</b> 버전 — 중복이 있어도 예외를 던지지 않는다.
     *
     * <p><b>왜 필요한가 (2026-08-27 P0)</b>: {@code Optional} 버전은 결과가 2건이면
     * {@code IncorrectResultSizeDataAccessException} 을 던진다. 동적 세션 tick 루프는 세션별로
     * 예외를 삼키므로 앱은 살아 있지만 <b>해당 세션만 매 틱 실패해 영구 정지</b>한다 — 세션 60이
     * (DYN_PAPER, KRW-STX, OPEN) 2건 때문에 21시간 멈춰 있었고 그동안 SL/TP/time stop 이 전부
     * 무효였다. 감시 루프처럼 "죽으면 안 되는" 경로는 이 메서드를 쓴다.</p>
     */
    @Query("SELECT p FROM PositionEntity p WHERE p.sessionKind = :sessionKind "
            + "AND p.sessionId = :sessionId AND p.coinPair = :coinPair AND p.status = :status "
            + "ORDER BY p.openedAt ASC")
    List<PositionEntity> findBySessionKindAndSessionIdAndCoinPairAndStatusList(
            @Param("sessionKind") String sessionKind, @Param("sessionId") Long sessionId,
            @Param("coinPair") String coinPair, @Param("status") String status);

    /** 서킷 브레이커용: 세션의 체결 완료 포지션을 closedAt 역순으로 조회 (연속 손실 계산) */
    List<PositionEntity> findBySessionIdAndStatusOrderByClosedAtDesc(Long sessionId, String status);

    /** 서킷 브레이커용 (D-2 sessionId 충돌 방지): 세션 종류까지 필터한 closedAt 역순 조회 */
    List<PositionEntity> findBySessionKindAndSessionIdAndStatusOrderByClosedAtDesc(
            String sessionKind, Long sessionId, String status);

    /** 손실 청산 쿨다운용: 세션+코인의 가장 최근 청산 포지션 1건 */
    Optional<PositionEntity> findTopBySessionKindAndSessionIdAndCoinPairAndStatusOrderByClosedAtDesc(
            String sessionKind, Long sessionId, String coinPair, String status);

    /**
     * 세션 간 동일코인 노출 상한용: 같은 종류의 <b>다른</b> 세션이 이 코인을 이미 들고 있는 수.
     *
     * <p>2026-08-06 실측: 세션 39와 45가 4초 간격으로 같은 가격(101)·같은 수량의 KRW-DOGE를
     * 동시 매수해 단일 코인에 16,000원(동적 자본의 23%)이 몰렸다. 세션은 각자 독립적으로
     * 판단하므로 워치리스트가 겹치면 같은 신호에 같은 tick 에서 동시에 반응한다.</p>
     */
    long countBySessionKindAndCoinPairAndStatusAndSessionIdNot(
            String sessionKind, String coinPair, String status, Long sessionId);

    /** N+1 방지: 여러 세션의 포지션을 한 번에 일괄 조회 */
    @Query("SELECT p FROM PositionEntity p WHERE p.sessionId IN :sessionIds")
    List<PositionEntity> findBySessionIdIn(@Param("sessionIds") List<Long> sessionIds);

    /** 분석 구간 청산 포지션 조회 (LogAnalyzerService용 — DB에서 기간 필터) */
    @Query("SELECT p FROM PositionEntity p WHERE p.status = 'CLOSED' AND p.closedAt >= :from AND p.closedAt <= :to ORDER BY p.closedAt DESC")
    List<PositionEntity> findClosedByPeriod(@Param("from") java.time.Instant from, @Param("to") java.time.Instant to);

    /** 분석 구간 청산 포지션 조회 — 세션 타입(REAL/PAPER) 필터 (live_trading_session 조인) */
    @Query(value = "SELECT p.* FROM position p " +
            "JOIN live_trading_session s ON p.session_id = s.id " +
            "WHERE p.status = 'CLOSED' " +
            "  AND p.closed_at >= :from AND p.closed_at <= :to " +
            "  AND s.session_type = :sessionType " +
            "ORDER BY p.closed_at DESC",
            nativeQuery = true)
    List<PositionEntity> findClosedByPeriodAndSessionType(
            @Param("sessionType") String sessionType,
            @Param("from") java.time.Instant from,
            @Param("to") java.time.Instant to);

    /** 최근 청산 포지션 조회 (closedAt 역순) — 연속 손실 계산용 */
    @Query("SELECT p FROM PositionEntity p WHERE p.status = 'CLOSED' ORDER BY p.closedAt DESC")
    List<PositionEntity> findRecentClosed(org.springframework.data.domain.Pageable pageable);

    /**
     * 원자적 포지션 CLOSE — status='OPEN'인 경우에만 CLOSED로 변경.
     * 반환값 1: 이 트랜잭션이 성공적으로 닫음 → KRW 복원 진행.
     * 반환값 0: 다른 스레드(reconcile or executeSessionSell)가 이미 처리함 → KRW 복원 스킵.
     * 동시에 두 경로(reconcileOrphanBuyPositions + executeSessionSell)가 같은 포지션을 처리할 때
     * 이중 KRW 복원을 방지하는 용도로 사용한다.
     */
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE PositionEntity p SET p.status = 'CLOSED', p.closedAt = :now WHERE p.id = :id AND p.status = 'OPEN'")
    int closeIfOpen(@Param("id") Long id, @Param("now") java.time.Instant now);

    /**
     * 원자적 CLOSING 전환 — status='OPEN'인 경우에만 CLOSING으로 변경.
     * 반환값 1: 이 트랜잭션이 매도 주문 제출 진행.
     * 반환값 0: 다른 경로가 이미 CLOSING/CLOSED 처리함 → 매도 주문 제출 스킵.
     * 동적 세션에서 WS 실시간 SL/TP와 60초 폴링 tick이 같은 포지션에 동시 매도를
     * 제출하는 race(시장가 이중 매도)를 방지하는 용도.
     */
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE PositionEntity p SET p.status = 'CLOSING', p.closingAt = :now WHERE p.id = :id AND p.status = 'OPEN'")
    int markClosingIfOpen(@Param("id") Long id, @Param("now") java.time.Instant now);

    /**
     * 평가손익(표시용) 한 열만, 포지션이 아직 {@code OPEN} 일 때만 쓴다 (2026-10-16, 재시작 시험 S18b).
     *
     * <p>🔴 평가 루프는 회차 시작에 읽은 포지션 엔티티를 {@code save} 했다 — 버전 열이 없어 행 전체가 그 시점 값으로 덮였다. 그 사이 다른
     * 경로(유령 정산)가 같은 포지션을 CLOSED 로 커밋하면 평가 루프가 OPEN·{@code closed_at = NULL} 로 되돌렸고, 다음 정지가 그 포지션을 다시
     * 팔았다(이중 매도, 잔액 12,936.17). 관리 중인 엔티티는 바꾸지 않는다 — 바꾸면 커밋 때 행 전체가 다시 쓰인다.</p>
     *
     * <p>{@code @Transactional}: 바깥 트랜잭션이 있으면 그 안에서, 없으면 스스로 연다 — 종전 {@code save} 와 같은 호출 조건(LIVE 평가는
     * 트랜잭션 밖에서도 불린다. 첫 수정에서 이것이 빠져 엔진 경로 시험 3건이 실패했다).</p>
     */
    @org.springframework.transaction.annotation.Transactional
    @Modifying(flushAutomatically = true)
    @Query("UPDATE PositionEntity p SET p.unrealizedPnl = :v WHERE p.id = :id AND p.status = 'OPEN'")
    int updateUnrealizedPnlIfOpen(@Param("id") Long id, @Param("v") java.math.BigDecimal v);

    /**
     * CLOSING 전환과 <b>청산 사유 기록을 한 UPDATE 로</b> 처리한다 (V73).
     *
     * <p>사유를 엔티티에 세팅해 {@code save()} 하면 위 네이티브 UPDATE 가 이미 바꾼
     * {@code status} 를 낡은 값(OPEN)으로 덮어써 CLOSING 가드가 무력해진다. 그래서 한 문장에 담는다.</p>
     *
     * <p>실거래 경로는 매도 주문이 비동기라 사유를 아는 시점(여기)과 포지션이 CLOSED 로
     * 확정되는 시점(reconcile)이 다르다. 여기서 미리 남겨두면 reconcile 이 DB 에서 새로 읽어도
     * 사유가 보존된다.</p>
     */
    @Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE PositionEntity p SET p.status = 'CLOSING', p.closingAt = :now, p.exitReason = :reason "
            + "WHERE p.id = :id AND p.status = 'OPEN'")
    int markClosingIfOpen(@Param("id") Long id, @Param("now") java.time.Instant now,
                          @Param("reason") com.cryptoautotrader.api.entity.ExitReason reason);

    /**
     * StrategyWeightOptimizer §6 — 종료 포지션의 실현 수익률을 (전략, 레짐) 기준으로 집계.
     *
     * <p>각 행: [strategyType(String), marketRegime(String), sumRealizedPnl(BigDecimal),
     * sumInvestedKrw(BigDecimal), tradeCount(Long)]</p>
     *
     * <p>수수료·슬리피지는 이미 {@code realizedPnl} 에 반영되어 있음
     * ({@code finalizeSellPosition} 이 (실체결가 × 수량 − 수수료 − entryFee) 로 기록).
     * {@code investedKrw > 0} 필터로 고아(빈) 포지션 제외.</p>
     */
    @Query(value = "SELECT s.strategy_type AS strategy, " +
            "       p.market_regime AS regime, " +
            "       COALESCE(SUM(p.realized_pnl), 0) AS sum_pnl, " +
            "       COALESCE(SUM(p.invested_krw), 0) AS sum_invested, " +
            "       COUNT(p.id) AS trade_count " +
            "FROM position p " +
            "JOIN live_trading_session s ON p.session_id = s.id " +
            "WHERE p.status = 'CLOSED' " +
            "  AND p.closed_at >= :since " +
            "  AND p.invested_krw > 0 " +
            "  AND COALESCE(p.exit_reason, '') <> 'ENTRY_REJECTED' " +
            "  AND p.market_regime IS NOT NULL " +
            "  AND s.session_type = 'REAL' " +
            "GROUP BY s.strategy_type, p.market_regime",
            nativeQuery = true)
    List<Object[]> aggregateRealizedReturnsByStrategyAndRegime(@Param("since") java.time.Instant since);

    /**
     * 지수 가중 최적화용 — 개별 CLOSED 포지션을 전략·레짐·closed_at 과 함께 반환.
     * StrategyWeightOptimizer 가 exp(-days/halfLife) 가중치를 Java 에서 적용한다.
     *
     * <p>각 행: [strategyType, marketRegime, timeframe, realizedPnl, investedKrw, closedAt]</p>
     *
     * <p><b>2026-09-08: timeframe 추가.</b> 없으면 같은 전략·레짐의 H1 과 M15 성적이 한 가중치로
     * 합쳐져 서로 상쇄된다(둘의 부호가 반대인 경우가 실제로 있다). 세션 조인이 이미 있어
     * 컬럼 하나만 더 고르면 된다.</p>
     */
    @Query(value = "SELECT s.strategy_type, p.market_regime, s.timeframe, p.realized_pnl, p.invested_krw, p.closed_at " +
            "FROM position p " +
            "JOIN live_trading_session s ON p.session_id = s.id " +
            "WHERE p.status = 'CLOSED' " +
            "  AND p.closed_at >= :since " +
            "  AND p.invested_krw > 0 " +
            "  AND COALESCE(p.exit_reason, '') <> 'ENTRY_REJECTED' " +
            "  AND p.market_regime IS NOT NULL " +
            "  AND s.session_type = 'REAL'",
            nativeQuery = true)
    List<Object[]> findClosedPositionsForWeighting(@Param("since") java.time.Instant since);

    /**
     * 지수 가중 최적화용 (코인별) — coin_pair 컬럼 포함.
     *
     * <p>각 행: [strategyType, marketRegime, coinPair, timeframe, realizedPnl, investedKrw, closedAt]</p>
     */
    @Query(value = "SELECT s.strategy_type, p.market_regime, p.coin_pair, s.timeframe, p.realized_pnl, p.invested_krw, p.closed_at " +
            "FROM position p " +
            "JOIN live_trading_session s ON p.session_id = s.id " +
            "WHERE p.status = 'CLOSED' " +
            "  AND p.closed_at >= :since " +
            "  AND p.invested_krw > 0 " +
            "  AND COALESCE(p.exit_reason, '') <> 'ENTRY_REJECTED' " +
            "  AND p.market_regime IS NOT NULL " +
            "  AND s.session_type = 'REAL'",
            nativeQuery = true)
    List<Object[]> findClosedPositionsForWeightingByCoin(@Param("since") java.time.Instant since);

    /**
     * 코인×전략×레짐 3차원 실현 수익률 집계 — StrategyWeightOptimizer 코인별 가중치 최적화용.
     *
     * <p>각 행: [strategyType, marketRegime, coinPair, sumRealizedPnl, sumInvestedKrw, tradeCount]</p>
     */
    @Query(value = "SELECT s.strategy_type AS strategy, " +
            "       p.market_regime AS regime, " +
            "       p.coin_pair AS coin, " +
            "       COALESCE(SUM(p.realized_pnl), 0) AS sum_pnl, " +
            "       COALESCE(SUM(p.invested_krw), 0) AS sum_invested, " +
            "       COUNT(p.id) AS trade_count " +
            "FROM position p " +
            "JOIN live_trading_session s ON p.session_id = s.id " +
            "WHERE p.status = 'CLOSED' " +
            "  AND p.closed_at >= :since " +
            "  AND p.invested_krw > 0 " +
            "  AND COALESCE(p.exit_reason, '') <> 'ENTRY_REJECTED' " +
            "  AND p.market_regime IS NOT NULL " +
            "  AND s.session_type = 'REAL' " +
            "GROUP BY s.strategy_type, p.market_regime, p.coin_pair",
            nativeQuery = true)
    List<Object[]> aggregateRealizedReturnsByCoinStrategyAndRegime(@Param("since") java.time.Instant since);

    /**
     * 세션별 실현 거래 집계 — kill criteria 판정용 (docs/KILL_CRITERIA.md §4.B).
     *
     * <p>세션 하나당 한 행. LIVE·DYNAMIC 세션 테이블이 각각 별도 BIGSERIAL 이라
     * {@code sessionId} 만으로는 구분되지 않으므로 {@code sessionKind} 까지 묶는다(D-2).
     * 전체 세션을 한 번에 집계하므로 판정 1회당 쿼리 1회로 끝난다.</p>
     *
     * <p>{@code investedKrw > 0} 필터는 체결되지 않은 고아 포지션을 표본에서 제외한다 —
     * 이게 없으면 최소 표본 {@code minTradesForEdgeTest} 가 빈 포지션으로 채워진다.</p>
     *
     * <p><b>규칙 지문별로 나눠 집계한다</b>(V71). 규칙이 바뀌면 그 이전 거래는 다른 조건의
     * 관측이므로 같은 표본에 합산하면 안 된다 — 이 분리가 없으면 규칙을 바꿀 때마다
     * 과거 데이터를 버려야 한다.</p>
     *
     * <p>각 행: [sessionKind(String), sessionId(Long), tradeCount(Long),
     * sumRealizedPnl(BigDecimal), sumInvestedKrw(BigDecimal), winCount(Long),
     * rulesetHash(String, V71 이전 데이터는 null)]</p>
     */
    @Query("SELECT p.sessionKind, p.sessionId, COUNT(p), " +
           "       COALESCE(SUM(p.realizedPnl), 0), " +
           "       COALESCE(SUM(p.investedKrw), 0), " +
           "       SUM(CASE WHEN p.realizedPnl > 0 THEN 1L ELSE 0L END), " +
           "       p.rulesetHash " +
           "FROM PositionEntity p " +
           "WHERE p.status = 'CLOSED' AND p.investedKrw > 0 AND p.sessionId IS NOT NULL " +
           "  AND (p.exitReason IS NULL OR p.exitReason <> com.cryptoautotrader.api.entity.ExitReason.ENTRY_REJECTED) " +
           "GROUP BY p.sessionKind, p.sessionId, p.rulesetHash")
    List<Object[]> aggregateClosedTradesPerSession();
}
