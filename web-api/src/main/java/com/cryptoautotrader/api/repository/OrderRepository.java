package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.OrderEntity;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

@Repository
public interface OrderRepository extends JpaRepository<OrderEntity, Long> {

    /** 특정 상태들에 해당하는 주문 조회 (활성 주문 폴링용) */
    List<OrderEntity> findByStateIn(List<String> states);

    /** 특정 포지션의 주문 내역 (최신순) */
    List<OrderEntity> findByPositionIdOrderByCreatedAtDesc(Long positionId);

    /** 다중 포지션의 주문 내역 일괄 조회 (청산 경로 분류용 — N+1 방지) */
    List<OrderEntity> findByPositionIdIn(List<Long> positionIds);

    /** 전체 주문 페이징 조회 (최신순) */
    Page<OrderEntity> findAllByOrderByCreatedAtDesc(Pageable pageable);

    /** 거래소 주문 ID로 조회 */
    Optional<OrderEntity> findByExchangeOrderId(String exchangeOrderId);

    /** 특정 코인+방향+상태의 주문 존재 여부 (중복 주문 방지 — 전역) */
    boolean existsByCoinPairAndSideAndStateIn(String coinPair, String side, List<String> states);

    /** 특정 세션+코인+방향+상태의 주문 존재 여부 (중복 주문 방지 — 세션 단위) */
    boolean existsBySessionIdAndCoinPairAndSideAndStateIn(Long sessionId, String coinPair, String side, List<String> states);

    /**
     * 특정 세션 종류+세션+코인+방향+상태의 주문 존재 여부 (중복 주문 방지 — 세션 단위, kind 구분).
     * live_trading_session과 dynamic_session의 sessionId가 우연히 같을 때 서로의 주문을
     * 활성 주문으로 오인해 상호 차단하는 것을 방지한다 (2026-07-02).
     */
    boolean existsBySessionKindAndSessionIdAndCoinPairAndSideAndStateIn(
            String sessionKind, Long sessionId, String coinPair, String side, List<String> states);

    /**
     * 🔴 이 포지션의 <b>아직 반영되지 않은 매도</b> 수 — 미결이거나, 체결됐는데 포지션에 반영 전 (2026-10-15, 이중 매도 방지).
     *
     * <p>재시작 시험 S18b(전량 정지 리허설): DYNAMIC 비상 정지가 매도를 낸 뒤 세션 갱신에서 실패해 롤백되면, CLOSING 표시만
     * 되돌아가고 거래소의 매도는 체결된 채 남는다. 다시 정지를 부르자 같은 수량을 <b>한 번 더 팔았다</b> — 중복 검사가 활성
     * 상태만 봐서 체결된 미반영 매도를 놓쳤다. 공유 계좌에서는 다른 세션의 코인을 팔 수 있다.</p>
     *
     * <p>🔴 V87 이전 매도도 센다 (2026-10-15 리뷰 7회차). 그때는 반영 표시({@code sell_applied_at})가 없어 NULL 이 "반영됨" 인지
     * "미반영" 인지 판별할 수 없다 — 판별할 수 없는 것을 안전하다고 간주하지 않는다. 열린 포지션에 그런 매도가 있으면 새 매도가
     * 막힌다(격리). 닫힌 포지션은 다시 팔 일이 없으므로 영향이 없다. 배포 전에 대조 SQL 로 찾아 사람이 판정한다.</p>
     */
    @Query("SELECT COUNT(o) FROM OrderEntity o WHERE o.positionId = :positionId AND o.side = 'SELL' AND o.sellAppliedAt IS NULL "
            + "AND (o.state IN ('PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED') "
            + "OR (o.filledQuantity > 0 AND o.state IN ('FILLED', 'CANCELLED')))")
    long countUnresolvedSellsForPosition(@Param("positionId") Long positionId);

    /**
     * 매도 제출 판정의 스냅숏 — [포지션 상태, 포지션 수량, 반영되지 않은 매도 수]를 <b>한 문장</b>으로 읽는다 (2026-10-15 리뷰 8회차 재시작 시험 S18b).
     *
     * <p>🔴 따로 읽으면 그 사이의 커밋이 끼어든다: 재시작 시험에서 정지 재호출이 CLOSING 을 표시한 직후 유령 포지션 정산이 같은 포지션의 체결된
     * 매도를 반영하고 포지션을 CLOSED 로 커밋했다 — 미반영 매도 수만 보던 가드는 "반영됐다" 만 보고 <b>이미 닫힌 포지션에 같은 수량을 한 번 더
     * 팔았다</b>. 정산은 반영 표시와 CLOSED 를 한 트랜잭션으로 쓰므로, 한 문장(같은 스냅숏)으로 읽으면 "미반영 + 열림" 이나 "반영 + 닫힘" 둘 중 하나만
     * 보이고 어느 쪽이든 거절된다. 행 잠금은 쓰지 않는다 — 정지·청산 경로가 그 행을 CLOSING 으로 바꾼 채 매도를 넘긴다.</p>
     */
    @Query(value = "SELECT p.status, p.size, (SELECT COUNT(*) FROM \"order\" o WHERE o.position_id = p.id AND o.side = 'SELL' "
            + "AND o.sell_applied_at IS NULL AND (o.state IN ('PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED') "
            + "OR (o.filled_quantity > 0 AND o.state IN ('FILLED', 'CANCELLED')))) FROM position p WHERE p.id = :positionId",
            nativeQuery = true)
    List<Object[]> sellSubmissionSnapshot(@Param("positionId") Long positionId);

    /** 특정 세션의 주문 내역 (최신순, 페이징) */
    Page<OrderEntity> findBySessionIdOrderByCreatedAtDesc(Long sessionId, Pageable pageable);

    /** 세션 종류 + ID의 주문 내역 (최신순, 페이징) — D-2 sessionId 충돌 방지 */
    Page<OrderEntity> findBySessionKindAndSessionIdOrderByCreatedAtDesc(
            String sessionKind, Long sessionId, Pageable pageable);

    /** 세션 종류 + ID의 주문 페이지 — 정렬은 {@link Pageable} 이 정한다({@code SessionOrderPages}: 허용 키 + id 보조 정렬). */
    Page<OrderEntity> findBySessionKindAndSessionId(String sessionKind, Long sessionId, Pageable pageable);

    /** 세션 종류 + ID의 전체 주문 내역 (최신순) — D-2 sessionId 충돌 방지 */
    List<OrderEntity> findBySessionKindAndSessionIdOrderByCreatedAtDesc(String sessionKind, Long sessionId);

    /** 날짜 범위 주문 조회 (최신순, 페이징) */
    Page<OrderEntity> findByCreatedAtBetweenOrderByCreatedAtDesc(Instant from, Instant to, Pageable pageable);

    /** 세션 + 날짜 범위 주문 조회 (최신순, 페이징) */
    Page<OrderEntity> findBySessionIdAndCreatedAtBetweenOrderByCreatedAtDesc(Long sessionId, Instant from, Instant to, Pageable pageable);

    /** 다중 세션 주문 조회 (최신순, 페이징) */
    Page<OrderEntity> findBySessionIdInOrderByCreatedAtDesc(List<Long> sessionIds, Pageable pageable);

    /** 다중 세션 + 날짜 범위 주문 조회 (최신순, 페이징) */
    Page<OrderEntity> findBySessionIdInAndCreatedAtBetweenOrderByCreatedAtDesc(List<Long> sessionIds, Instant from, Instant to, Pageable pageable);

    /** 특정 세션의 특정 상태 주문 조회 */
    List<OrderEntity> findBySessionIdAndStateIn(Long sessionId, List<String> states);

    // ── CSV export 용 (페이징 없이 전체 조회) ──────────────────────────────

    /** 세션 전체 주문 (최신순) */
    List<OrderEntity> findBySessionIdOrderByCreatedAtDesc(Long sessionId);

    /** 날짜 범위 주문 (최신순) */
    List<OrderEntity> findByCreatedAtBetweenOrderByCreatedAtDesc(Instant from, Instant to);

    /** 세션 + 날짜 범위 주문 (최신순) */
    List<OrderEntity> findBySessionIdAndCreatedAtBetweenOrderByCreatedAtDesc(Long sessionId, Instant from, Instant to);

    /** 다중 세션 주문 (최신순) */
    List<OrderEntity> findBySessionIdInOrderByCreatedAtDesc(List<Long> sessionIds);

    /** 다중 세션 + 날짜 범위 주문 (최신순) */
    List<OrderEntity> findBySessionIdInAndCreatedAtBetweenOrderByCreatedAtDesc(List<Long> sessionIds, Instant from, Instant to);

    /** 실전매매 세션에 연결된 활성 주문 수 카운트 (session_id가 있는 것만) */
    long countBySessionIdIsNotNullAndStateIn(List<String> states);

    /**
     * 세션 종류별 활성 주문 수 카운트 — 실전매매(LIVE) 요약에 동적 세션(DYNAMIC) 주문이
     * 섞여 집계되는 것을 막는다. session_id가 없는 수동/전역 주문은 제외.
     */
    long countBySessionKindAndSessionIdIsNotNullAndStateIn(String sessionKind, List<String> states);

    /**
     * 운영 건전성 점검용 — {@code public.order_id_seq.last_value}와 이 시퀀스를 공유하는 두 테이블
     * ({@code public."order"}·{@code paper_trading."order"})의 최대 {@code id} 차이.
     *
     * <p>V8({@code CREATE TABLE paper_trading."order" (LIKE public."order" INCLUDING ALL)})에서
     * {@code INCLUDING ALL}로 {@code DEFAULT nextval('public.order_id_seq')}가 복사돼 두 테이블이
     * 같은 시퀀스를 소비한다. 종전에는 {@code public."order"}의 {@code MAX(id)}만 차감해, 실거래
     * 주문이 없는 기간에 모의투자 주문이 쌓이면 시퀀스 갭 거짓 양성(2026-12-16 실측: 11→15→16→17)이
     * 매일 발생했다. 두 테이블의 {@code GREATEST(MAX(id))}와 비교하면 모의투자 정상 주문은 제외하고
     * 어느 테이블에도 커밋되지 않은 INSERT 롤백만 정확히 감지한다. 단일 스칼라 {@code MAX(id)}만
     * 조회하므로 개별 모의투자 세션의 성과·식별자는 열람하지 않는다.</p>
     *
     * <p>⚠️ Postgres 전용(named sequence 의존) — H2 테스트 환경에서는 예외가 발생하므로
     * 호출부({@code OperationalHealthCheckService})가 try-catch로 감싸 "확인 불가"로 처리한다.</p>
     */
    @Query(value = "SELECT (SELECT last_value FROM public.order_id_seq) "
            + "- GREATEST("
            + "COALESCE((SELECT MAX(id) FROM public.\"order\"), 0), "
            + "COALESCE((SELECT MAX(id) FROM paper_trading.\"order\"), 0)"
            + ")",
            nativeQuery = true)
    Long findOrderSequenceGap();
    /**
     * 정산 반영 — <b>정산 버전이 일치할 때만</b> 한 UPDATE 로 누적값과 출처를 함께 갱신한다
     * (V81·V82, 2026-10-12).
     *
     * <p>🔴 <b>동시 반영을 한쪽만 통과시키는 가드다.</b> 0 을 돌려받으면 그사이 다른 경로가 이미
     * 반영한 것이므로 <b>호출부는 아무것도 하지 않아야 한다</b> — 그렇지 않으면 같은 차액이 두 번
     * 잔액·포지션에 들어간다.</p>
     *
     * <p>🔴 이 가드는 <b>동시 쓰기만</b> 막는다. <b>응답의 최신성은 판단하지 못한다</b> — 오래된
     * 응답이 최신 버전을 읽고 통과할 수 있으므로, 누적 단조성·종결 역행 금지를 호출부에서 먼저 건다.</p>
     *
     * @return 1 이면 이 호출이 반영 권한을 얻었다. 0 이면 얻지 못했다.
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET "
            + "o.reportedExecutedFunds = :reportedFunds, "
            + "o.reportedPaidFee = :reportedFee, "
            + "o.appliedExecutedFunds = :appliedFunds, "
            + "o.appliedPaidFee = :appliedFee, "
            + "o.feeSource = :feeSource, "
            + "o.settlementVersion = o.settlementVersion + 1, "
            + "o.settlementAttempts = o.settlementAttempts + 1, "
            + "o.settlementNextCheckAt = :nextCheckAt, "
            + "o.settlementFinal = :settlementFinal "
            + "WHERE o.id = :id AND o.settlementVersion = :expectedVersion")
    int applySettlementIfVersionMatches(@Param("id") Long id,
                                        @Param("expectedVersion") Long expectedVersion,
                                        @Param("reportedFunds") java.math.BigDecimal reportedFunds,
                                        @Param("reportedFee") java.math.BigDecimal reportedFee,
                                        @Param("appliedFunds") java.math.BigDecimal appliedFunds,
                                        @Param("appliedFee") java.math.BigDecimal appliedFee,
                                        @Param("feeSource") String feeSource,
                                        @Param("nextCheckAt") java.time.Instant nextCheckAt,
                                        @Param("settlementFinal") Boolean settlementFinal);

    /**
     * 정산 <b>일정만</b> 갱신한다 — 반영할 차분이 없을 때 쓴다 (2026-10-12).
     *
     * <p>🔴 <b>정산 버전을 올리지 않는다.</b> 버전은 "반영이 일어났다" 는 가드이므로, 차분이 없는
     * 회차에 올리면 동시에 들어온 <b>진짜 반영</b>이 이유 없이 경합에서 밀린다. 올리는 것은 조회
     * 횟수와 다음 조회 시각, 그리고 확정 여부뿐이다.</p>
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET "
            + "o.settlementAttempts = o.settlementAttempts + 1, "
            + "o.settlementNextCheckAt = :nextCheckAt, "
            + "o.settlementFinal = :settlementFinal "
            + "WHERE o.id = :id AND o.settlementVersion = :expectedVersion")
    int touchSettlementSchedule(@Param("id") Long id,
                                 @Param("expectedVersion") Long expectedVersion,
                                 @Param("nextCheckAt") java.time.Instant nextCheckAt,
                                 @Param("settlementFinal") Boolean settlementFinal);

    /**
     * 정산 재조회 대상 — <b>"정산이 아직 확정되지 않았다"</b> 가 조건이다.
     *
     * <p>🔴 "보고값 ≠ 반영값" 으로 고르지 않는다. 둘이 같거나 둘 다 {@code null} 이어도 나중에
     * 체결금액·수수료가 도착할 수 있다. {@code fee_source IS NULL}(전환 이전 데이터)은 제외한다.</p>
     */
    @Query("SELECT o FROM OrderEntity o WHERE o.settlementFinal = false AND o.feeSource IS NOT NULL "
            + "AND (o.settlementNextCheckAt IS NULL OR o.settlementNextCheckAt <= :now) "
            + "AND o.exchangeOrderId IS NOT NULL")
    List<OrderEntity> findSettlementDue(@Param("now") java.time.Instant now);
    /**
     * 체결 회계 반영 — 주문 쪽 갱신을 <b>한 UPDATE</b> 로, <b>정산 버전이 일치할 때만</b> 수행한다
     * (V83, 2026-10-12).
     *
     * <p>상태·체결수량·체결가(평균단가)·보고값·반영값·출처를 함께 바꾼다. 🔴 0 을 돌려받으면 그사이
     * 다른 경로가 반영한 것이므로 <b>호출부는 포지션·잔액을 건드리지 않아야 한다.</b></p>
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET "
            + "o.state = 'FILLED', "
            + "o.filledQuantity = :volume, "
            + "o.price = :avgPrice, "
            + "o.filledAt = CASE WHEN o.filledAt IS NULL THEN :now ELSE o.filledAt END, "
            + "o.reportedExecutedFunds = :funds, "
            + "o.reportedPaidFee = :fee, "
            + "o.appliedExecutedFunds = :funds, "
            + "o.appliedPaidFee = :fee, "
            + "o.feeSource = :feeSource, "
            + "o.settlementVersion = o.settlementVersion + 1, "
            + "o.settlementAttempts = o.settlementAttempts + 1, "
            + "o.settlementNextCheckAt = :nextCheckAt "
            + "WHERE o.id = :id AND o.settlementVersion = :expectedVersion")
    int applyBuyFillIfVersionMatchesInternal(@Param("id") Long id,
                                             @Param("expectedVersion") Long expectedVersion,
                                             @Param("funds") java.math.BigDecimal funds,
                                             @Param("fee") java.math.BigDecimal fee,
                                             @Param("volume") java.math.BigDecimal volume,
                                             @Param("avgPrice") java.math.BigDecimal avgPrice,
                                             @Param("feeSource") String feeSource,
                                             @Param("nextCheckAt") Instant nextCheckAt,
                                             @Param("now") Instant now);

    default int applyBuyFillIfVersionMatches(Long id, Long expectedVersion,
                                              java.math.BigDecimal funds, java.math.BigDecimal fee,
                                              java.math.BigDecimal volume, java.math.BigDecimal avgPrice,
                                              String feeSource, Instant nextCheckAt) {
        return applyBuyFillIfVersionMatchesInternal(id, expectedVersion, funds, fee, volume,
                avgPrice, feeSource, nextCheckAt, Instant.now());
    }

    /**
     * 체결 관측 보존 + 회계 대기 표시 — <b>관측 열만</b> 쓴다 (2026-10-12, 시험 10).
     *
     * <p>🔴 종전에는 엔티티를 읽어 관측값을 넣고 {@code save} 했다. 엔티티 저장은 <b>모든 열</b>을
     * 쓰므로, 다른 작업자가 회계를 반영하는 동안 그 이전에 읽은 스냅숏이 잠금 해제 직후 덮어써
     * <b>정산 버전·반영값을 되돌렸다</b> — 버전 가드가 같은 체결을 다시 통과시켜 미사용액·수량이
     * 두 번 반영됐다(실측: 포지션 19.6, 잔액 7,117.06). 관측 단계는 반영 열을 건드리지 않는다.</p>
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.reportedExecutedVolume = :volume, o.reportedExecutedFunds = :funds, "
            + "o.reportedPaidFee = :fee, o.reportedState = :state, o.reportedObservedAt = :observedAt, "
            + "o.fillAccountingPending = true "
            + "WHERE o.id = :id AND o.feeSource IS NOT NULL")
    int recordBuyFillObservation(@Param("id") Long id,
                                 @Param("volume") java.math.BigDecimal volume,
                                 @Param("funds") java.math.BigDecimal funds,
                                 @Param("fee") java.math.BigDecimal fee,
                                 @Param("state") String state,
                                 @Param("observedAt") Instant observedAt);

    /**
     * 행을 배타 잠금으로 읽는다 — 엔티티 저장(전 열 쓰기)이 다른 작업자의 조건부 UPDATE 와 겹쳐
     * 그 결과를 되돌리지 않게 한다. 읽기부터 커밋까지 다른 쓰기가 기다린다.
     */
    @org.springframework.data.jpa.repository.Lock(jakarta.persistence.LockModeType.PESSIMISTIC_WRITE)
    @Query("SELECT o FROM OrderEntity o WHERE o.id = :id")
    Optional<OrderEntity> findByIdForUpdate(@Param("id") Long id);

    /** 회계 반영 대기 해제. */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.fillAccountingPending = false WHERE o.id = :id")
    int clearFillAccountingPending(@Param("id") Long id);

    // -- V84 : 주문 의도 · claim · 응답 불명 ---------------------------------

    /**
     * claim — {@code INTENT_READY} → {@code SUBMITTING} <b>조건부</b> 전환 (V84).
     *
     * <p>🔴 <b>1행을 돌려받은 작업자만 외부로 한 번 제출한다.</b> 상태를 <b>읽은</b> 것과 이 전환에
     * <b>성공한</b> 것은 다르다 — 상태는 재기동 후에도 보이지만 전환 성공은 한 번만 일어난다.
     * 복구 작업자가 {@code SUBMITTING} 을 보고 재제출하면 같은 의도가 두 번 나간다.</p>
     *
     * <p>🔴 <b>1행을 돌려받았다고 제출해도 되는 것은 아니다.</b> 이 UPDATE 를 담은 트랜잭션은 이후
     * 단계 실패·커밋 실패로 롤백될 수 있고, 그때 제출하면 아무도 claim 하지 않은 주문이 나간다.
     * 그래서 외부 호출은 <b>이 트랜잭션이 커밋된 뒤에</b> 한다.</p>
     *
     * @return 전환된 행 수 — {@code 1} 이면 이 호출이 claim 을 얻었다
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.state = 'SUBMITTING', o.claimedAt = :now "
            + "WHERE o.id = :id AND o.state = 'INTENT_READY'")
    int claimForSubmission(@Param("id") Long id, @Param("now") Instant now);

    /** 식별자로 주문을 찾는다 — 응답 유실 주문의 추적 경로다. */
    java.util.Optional<OrderEntity> findByClientOrderId(String clientOrderId);

    /**
     * 미해결 제출 — {@code INTENT_READY} · {@code SUBMITTING} · {@code UNKNOWN}.
     *
     * <p>🔴 <b>재제출 대상이 아니라 조회 대상이다.</b> 복구는 식별자로 묻기만 한다.</p>
     */
    @Query("SELECT o FROM OrderEntity o WHERE o.state IN ('INTENT_READY', 'SUBMITTING', 'UNKNOWN') "
            + "AND (o.unknownProbedAt IS NULL OR o.unknownProbedAt <= :before) "
            + "ORDER BY o.id")
    List<OrderEntity> findUnresolvedSubmissions(@Param("before") Instant before);

    /**
     * 세션의 미해결 제출 건수 — 정지가 <b>정리 완료</b>를 표시할 수 있는지 판단한다.
     *
     * <p>🔴 하나라도 남아 있으면 정리 완료가 아니다. 그 주문은 접수됐을 수 있고, 그렇다면 장부에
     * 없는 포지션이 거래소에 있다.</p>
     */
    @Query("SELECT COUNT(o) FROM OrderEntity o WHERE o.sessionKind = :kind AND o.sessionId = :sessionId "
            + "AND o.state IN ('INTENT_READY', 'SUBMITTING', 'UNKNOWN')")
    long countUnresolvedSubmissions(@Param("kind") String kind, @Param("sessionId") Long sessionId);

    /**
     * LIVE 세션의 <b>수명 전체</b> 매수 의도 수 (총괄 v1.241 §3, 1회 제한) — 상태·기간 필터 없음. 다른 종류(DYNAMIC)의 같은 ID 는 세지 않는다.
     * 계좌 잠금 안에서만 부른다({@code CapitalReservationService}).
     */
    @Query(value = "SELECT count(*) FROM \"order\" WHERE session_kind = 'LIVE' AND session_id = :sessionId AND UPPER(side) = 'BUY'",
            nativeQuery = true)
    long countLiveBuyIntentsLifetime(@Param("sessionId") Long sessionId);

    /**
     * 철회 — {@code INTENT_READY} → {@code FAILED} <b>조건부</b> 전환 (V84, V86).
     *
     * <p>🔴 <b>claim 과 같은 행·같은 조건을 다툰다.</b> 두 전환이 모두
     * {@code WHERE state = 'INTENT_READY'} 를 걸므로 <b>정확히 한쪽만 1행을 돌려받는다.</b>
     * 이것은 <b>경합</b>을 해결할 뿐이다.</p>
     *
     * <p>🔴 <b>철회의 정당성은 호출자가 확정해야 한다</b> (V86) — 이 질의는 "철회해도 되는가" 를
     * 판단하지 않는다. 정당한 사유는 {@code code} 로 남긴다({@code WITHDRAWN_STOPPED} ·
     * {@code WITHDRAWN_OWNER_LOST} · {@code WITHDRAWN_DISPATCH_LOST}). 경과 시간은 사유가 아니다.</p>
     *
     * @return 전환된 행 수 — {@code 1} 이면 이 호출이 철회에 성공했다(= claim 은 실패한다)
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.state = 'FAILED', o.failedReason = :reason, o.failureCode = :code "
            + "WHERE o.id = :id AND o.state = 'INTENT_READY'")
    int withdrawIntentIfStillReady(@Param("id") Long id, @Param("reason") String reason,
                                   @Param("code") String code);

    /**
     * 예약 원장 — <b>아직 결말이 나지 않은 주문이 붙잡고 있는 KRW 합계</b> (V85).
     *
     * <p>🔴 상한은 <b>거래소 계좌 잔고</b>이고, 이 합계가 그 상한을 넘지 않아야 한다. 세션별
     * 가용 KRW 검사는 "한 세션이 자기 배정을 넘지 않는가" 만 보므로, <b>여러 세션의 배정 합이
     * 계좌 잔고를 넘은 상태</b>(drift)에서는 각자 통과하고 계좌를 초과한다.</p>
     *
     * <p>🔴 <b>불명 주문도 센다.</b> 접수됐을 수 있으므로 그 돈은 묶인 것으로 본다.</p>
     */
    @Query("SELECT COALESCE(SUM(o.reservedKrw), 0) FROM OrderEntity o "
            + "WHERE o.reservedKrw IS NOT NULL AND o.state IN "
            + "('INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED')")
    java.math.BigDecimal sumOpenReservedKrw();

    /**
     * <b>계좌에 아직 남아 있으나 이미 주문에 묶인 KRW</b> — 열린 매수 주문의 약정액 합 (2026-10-12).
     *
     * <p>계좌 스냅숏은 <b>총잔고</b>(가용 + 주문 잠금)다. 열린 매수 주문의 돈은 아직 나가지 않았으므로
     * 그 스냅숏 <b>안에</b> 있다 — 제출 전이면 가용에, 접수 후 미체결이면 잠금에. 그래서 여기서
     * <b>한 번</b> 빼면 정확하고, 두 번 빠지는 일이 없다.</p>
     *
     * <p>🔴 {@code reserved_krw} 가 없는 주문(V85 이전, 아직 예약 경계를 지나지 않는 DYNAMIC)도 센다 —
     * 빼먹으면 그 돈을 두 번 승인한다. 시장가 매수는 {@code quantity} 가 KRW 총액이고, 그 외는
     * 가격 × 수량이다.</p>
     *
     * <p>🔴 거래소에서 이미 체결됐지만 로컬에 아직 반영되지 않은 주문은 스냅숏에서 빠졌는데 여기서도
     * 빠진다 — <b>과소 승인</b> 쪽 오차이고 과대 승인은 만들지 않는다.</p>
     */
    @Query("SELECT COALESCE(SUM(COALESCE(o.reservedKrw, "
            + "CASE WHEN o.orderType = 'MARKET' THEN o.quantity ELSE o.price * o.quantity END)), 0) "
            + "FROM OrderEntity o WHERE o.side = 'BUY' AND o.sessionKind IN ('LIVE', 'DYNAMIC') "
            + "AND o.state IN ('PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED')")
    java.math.BigDecimal sumOpenBuyCommitmentKrw();

    /**
     * 스냅숏 <b>이후에</b> 로컬에서 종결된 매수의 약정액 합 (2026-10-12).
     *
     * <p>🔴 스냅숏은 주기 동기화(5분)라 늦다. 스냅숏 뒤에 체결돼 로컬에서 {@code FILLED} 가 된 주문은
     * 열린 주문 합에서 빠지지만, 그 돈은 <b>스냅숏에는 아직 들어 있다</b>(스냅숏이 체결 전 값이다).
     * 그대로 두면 그만큼 <b>과대 승인</b>한다. 그래서 종결 시각이 스냅숏보다 늦은 매수는 여전히
     * 스냅숏 안의 돈을 쓴 것으로 센다. 체결이 실제로 스냅숏 전에 일어났다면 두 번 빠지지만, 그것은
     * 과소 승인 쪽이다.</p>
     *
     * <p>🔴 비교는 <b>포함(≥)</b>이다 — 기준 시각은 마이크로초로 내림돼 있고 DB 시각도 마이크로초다. 같은
     * 마이크로초의 사건은 스냅숏 뒤일 수 있으므로 센다(과소 승인 쪽).</p>
     */
    @Query("SELECT COALESCE(SUM(COALESCE(o.reservedKrw, "
            + "CASE WHEN o.orderType = 'MARKET' THEN o.quantity ELSE o.price * o.quantity END)), 0) "
            + "FROM OrderEntity o WHERE o.side = 'BUY' AND o.sessionKind IN ('LIVE', 'DYNAMIC') "
            + "AND o.state IN ('FILLED', 'CANCELLED') AND o.filledAt IS NOT NULL AND o.filledAt >= :since")
    java.math.BigDecimal sumBuyCommitmentFilledSince(@Param("since") Instant since);

    /** 불명 조회 시도를 기록한다 — 🔴 상태는 바꾸지 않는다(자동 종결 금지). */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.unknownProbeCount = o.unknownProbeCount + 1, "
            + "o.unknownProbedAt = :now WHERE o.id = :id")
    int touchUnknownProbe(@Param("id") Long id, @Param("now") Instant now);

    /**
     * 불명 조회 시도를 기록하되, <b>지금도 미해결인 행만</b> 바꾼다 (총괄 v1.167, 2026-11-15).
     *
     * <p>🔴 식별자 조회의 <b>응답을 받은 뒤</b> 부른다. 조회하는 동안 제출 스레드가 결과(SUBMITTED·주문번호)를 커밋했거나 다른
     * 경로가 체결·종결을 반영했으면 0행이다 — 호출자는 그 조회 결과로 아무것도 쓰지 않는다. 1행이면 이 갱신이 행 잠금을 잡았으므로,
     * 커밋까지 다른 경로가 이 행을 바꾸지 못한다. 영속성 컨텍스트를 비우므로 호출자는 다시 읽은 최신 행으로만 전이한다.</p>
     *
     * @return 1 = 아직 미해결(잠금 획득), 0 = 다른 경로가 먼저 해소했다
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.unknownProbeCount = o.unknownProbeCount + 1, o.unknownProbedAt = :now "
            + "WHERE o.id = :id AND o.state IN ('SUBMITTING', 'UNKNOWN') AND o.exchangeOrderId IS NULL")
    int touchUnknownProbeIfUnresolved(@Param("id") Long id, @Param("now") Instant now);

    /**
     * 🔴 그 세션에 <b>회계 미반영 체결</b>이 있는가 — 있으면 신규 매수를 막는다 (V83).
     *
     * <p>포지션 수량이 아직 0 이라 슬롯 점유로 보이지 않으므로, 평가 루프가 "포지션 없음" 으로 보고
     * 재진입하는 것을 이 조건으로 막는다. <b>추적과 위험 축소(청산·손절)는 막지 않는다.</b></p>
     */
    @Query("SELECT COUNT(o) FROM OrderEntity o WHERE o.sessionKind = :kind AND o.sessionId = :sessionId "
            + "AND o.fillAccountingPending = true")
    long countFillAccountingPending(@Param("kind") String kind, @Param("sessionId") Long sessionId);

    // -- V87 : 취소 요청 · 확인 -------------------------------------------------
    //
    // 🔴 모두 열 단위 조건부 문장이다. 취소는 폴러·정지·복구가 같은 주문에 동시에 닿는 경로라, 엔티티
    //    저장(전 열 쓰기)을 쓰면 원자 체결 회계가 쓴 관측·반영값을 이전 값으로 되돌릴 수 있다(시험 10).

    /** 취소를 요청했다고 적는다. 🔴 상태는 바꾸지 않는다 — 요청은 확정이 아니다. */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.cancelRequestedAt = :now WHERE o.id = :id "
            + "AND o.state IN ('PENDING', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED')")
    int markCancelRequested(@Param("id") Long id, @Param("now") Instant now);

    /**
     * 식별자 취소·조회로 찾은 미해결 제출에 거래소 주문번호를 붙이고 {@code SUBMITTED} 로 올린다.
     *
     * <p>🔴 조건부다 — 제출 스레드가 같은 응답을 먼저 기록했으면 0 이다(같은 값이므로 무해하다).</p>
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.state = 'SUBMITTED', o.exchangeOrderId = :uuid, "
            + "o.submittedAt = COALESCE(o.submittedAt, :now), o.unknownReason = NULL "
            + "WHERE o.id = :id AND o.state IN ('SUBMITTING', 'UNKNOWN') AND o.exchangeOrderId IS NULL")
    int attachFoundSubmission(@Param("id") Long id, @Param("uuid") String uuid, @Param("now") Instant now);

    /**
     * 체결 없는 취소를 확정한다 — 거래소가 {@code cancel} 과 <b>체결량 0</b> 을 보고했을 때만 부른다.
     *
     * <p>🔴 회계 대기가 있으면 0 이다 — 체결을 관측해 놓고 취소로 닫지 않는다.</p>
     */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.state = 'CANCELLED', o.cancelConfirmedAt = :now, "
            + "o.cancelledAt = COALESCE(o.cancelledAt, :now), o.filledQuantity = 0 "
            + "WHERE o.id = :id AND o.state IN ('PENDING', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED') "
            + "AND o.fillAccountingPending = false")
    int confirmUnfilledCancel(@Param("id") Long id, @Param("now") Instant now);

    /**
     * 체결된 매도를 포지션·잔액에 반영했다고 적는다 (V87).
     *
     * <p>🔴 부분 체결 뒤 남은 수량을 다시 팔면 한 포지션에 FILLED 매도가 둘 이상 생긴다. 청산 확정은 "FILLED 매도를
     * 먼저 본다" 는 규칙이라, 이 표시가 없으면 <b>이미 반영한 앞의 매도를 다시 집어</b> 대금을 두 번 넣거나 남은
     * 수량이 팔리기 전에 포지션을 닫는다. 포지션 저장과 같은 트랜잭션에서 부른다 — 함께 롤백된다.</p>
     *
     * <p>영속성 컨텍스트를 비우지 않는다 — 호출자(청산 확정 반복문)가 들고 있는 포지션 엔티티를 떼어내지 않는다.</p>
     */
    @org.springframework.data.jpa.repository.Modifying(flushAutomatically = true)
    @Query(value = "UPDATE \"order\" SET sell_applied_at = :now WHERE id = :id AND sell_applied_at IS NULL",
            nativeQuery = true)
    int markSellApplied(@Param("id") Long id, @Param("now") Instant now);

    /**
     * LIVE 세션 매도의 확정 실현 손실 합 — 손실 매도만(0 또는 음수) (총괄 v1.154 §3, 2026-11-12).
     *
     * <p>🔴 세션 매도는 {@code OrderExecutionEngine.handleSellFill} 이 trade_log FILL 을 쓰기 전에 반환하고 청산 확정
     * ({@code LiveTradingService.finalizeSellPosition})이 반영하므로, FILL 만 읽는 전역 일/주/월 손실 합산에 빠져 있었다.
     * 여기서는 확정이 남긴 주문 행 값으로 매도 한 건의 실현 손익을 다시 계산한다: 반영 대금 − 반영 수수료 − 체결 수량 × <b>확정 매수 단가</b>
     * (같은 포지션 BUY 반영 대금+매수 수수료 ÷ 체결 수량, {@link #BUY_COST_BY_POSITION}). 🔴 총괄 v1.191 §2 — 종전 식은 포지션 평균단가(대금 ÷ 수량,
     * 매수 수수료 제외)라 비용 뒤 손실인데 매수 수수료 이하의 가격 이익이 난 매도를 이익으로 분류해 손실 합에서 뺐다. 원가를 확정할 수 없는
     * 매도는 이 합에 없고 {@link #countRealSessionCostUndeterminedSince} 가 센다. 매도 한 건 = 한 행이라 재확정·재시도에도 한 번이고({@code sell_applied_at} 조건부 표시), 늦은 정정은
     * 반영값이 바뀌어 차분만 반영되며, 롤백된 확정은 표시도 함께 되돌아가 빠진다. 추정 청산(팬텀)·취소(체결 0)는 반영 행이 없어 빠진다.
     * 비세션 체결(FILL 기록)과는 {@code session_id IS NOT NULL} 로 겹치지 않는다. DYNAMIC REAL·DYN_PAPER 는 범위 밖이다(판단 대기).</p>
     */
    @Query(value = "SELECT COALESCE(SUM(pnl), 0) FROM ("
            + " SELECT o.applied_executed_funds - o.applied_paid_fee - (o.filled_quantity * b.cost) / b.qty AS pnl"
            + " FROM \"order\" o JOIN " + BUY_COST_BY_POSITION + " b ON b.position_id = o.position_id"
            + " WHERE o.side = 'SELL' AND o.session_id IS NOT NULL AND o.session_kind = 'LIVE'"
            + " AND o.sell_applied_at IS NOT NULL AND o.sell_applied_at >= :since AND " + SELL_FIELDS_KNOWN
            + ") t WHERE pnl < 0", nativeQuery = true)
    java.math.BigDecimal sumLiveSessionRealizedLossSince(@Param("since") Instant since);

    /**
     * 비용 기준 원가 (총괄 v1.191 §2) — 포지션별 확정 매수 원가: 같은 포지션에 실제 반영된 BUY 의 대금 + 매수 수수료 합과 체결 수량 합.
     *
     * <p>🔴 포지션당 한 행으로 먼저 모은 뒤 매도 행에 붙인다 — 여러 BUY/SELL 을 바로 조인해 매도 행을 늘리지 않는다. 매도 한 건은 자기 체결
     * 수량만큼만 원가를 배분받는다(부분 매도 때 매수 원가 전액을 매번 빼지 않는다). 체결 수량이 있는 BUY 중 반영 대금·반영 수수료가 하나라도
     * NULL(모름)이면 그 포지션은 이 표에 없다(HAVING) — 0 으로 채우지 않고 {@link #countRealSessionCostUndeterminedSince} 가 센다.
     * 늦은 정정은 반영값이 바뀌어 다음 조회부터 새 단가가 되고, 같은 응답 반복은 반영값이 그대로라 변화가 없으며, 롤백된 반영은 읽히지 않는다.</p>
     */
    /** 확정 매도의 필수값이 모두 보고됐다 (v1.192 §2) — 대금·수수료(확정 0 은 값, NULL 은 미보고)·체결 수량. 별칭 {@code o}. */
    String SELL_FIELDS_KNOWN = "o.applied_executed_funds IS NOT NULL AND o.applied_paid_fee IS NOT NULL"
            + " AND o.filled_quantity IS NOT NULL AND o.filled_quantity > 0";

    /**
     * 무거래 확정 청산 (v1.192 §2) — 포지션 {@code p} 의 BUY 가 하나 이상이고 모두 체결 0 이 확정된 매수
     * ({@code OrderExecutionEngine.isConfirmedUnfilledBuy}: FAILED, 또는 CANCELLED 이고 정산 추적 밖이거나 취소 확정)이며 확정 매도가 없다.
     * 주문이 아예 없는 청산은 여기에 들지 않는다 — 주문이 없다는 사실만으로 손실 0 으로 보지 않는다. 예외는 진입 예약 거절로 같은
     * 트랜잭션에서 닫은 빈 슬롯({@code exit_reason = 'ENTRY_REJECTED'}, 수량 0, 주문 행 없음)뿐이다.
     * 🔴 v1.193 §2 — BUY 체결 수량은 <b>확정 0 값</b>이어야 한다. NULL(미보고)을 0 으로 채우지 않는다: 정상 경로는 저장 직전 0 을 넣으므로
     * (엔티티 prePersist·열 기본값) NULL 은 미보고/수동 행뿐이고, 그 포지션은 무거래 확정이 아니라 판정 불가(④)로 남는다. 상태 판정만으로 대신하지 않는다.
     */
    String CONFIRMED_NO_TRADE = "((COALESCE(p.exit_reason, '') = 'ENTRY_REJECTED' AND COALESCE(p.size, -1) = 0"
            + "   AND NOT EXISTS (SELECT 1 FROM \"order\" nx WHERE nx.position_id = p.id)) OR"
            + " (EXISTS (SELECT 1 FROM \"order\" nb WHERE nb.position_id = p.id AND nb.side = 'BUY')"
            + " AND NOT EXISTS (SELECT 1 FROM \"order\" nb WHERE nb.position_id = p.id AND nb.side = 'BUY'"
            + "   AND NOT (nb.filled_quantity IS NOT NULL AND nb.filled_quantity = 0 AND (nb.state = 'FAILED'"
            + "     OR (nb.state = 'CANCELLED' AND (nb.fee_source IS NULL OR nb.cancel_confirmed_at IS NOT NULL)))))"
            + " AND NOT EXISTS (SELECT 1 FROM \"order\" ns WHERE ns.position_id = p.id AND ns.side = 'SELL'"
            + "   AND ns.sell_applied_at IS NOT NULL)))";

    String BUY_COST_BY_POSITION = "(SELECT bo.position_id, SUM(bo.applied_executed_funds + bo.applied_paid_fee) AS cost,"
            + " SUM(bo.filled_quantity) AS qty FROM \"order\" bo"
            + " WHERE bo.side = 'BUY' AND bo.position_id IS NOT NULL AND bo.filled_quantity > 0"
            + " GROUP BY bo.position_id"
            + " HAVING COUNT(*) = COUNT(bo.applied_executed_funds) AND COUNT(*) = COUNT(bo.applied_paid_fee))";

    /**
     * 비용 기준 손실 합의 <b>판정 불가</b> 대상 수 (총괄 v1.191 §2) — 세션 종류 {@code kind}(LIVE·DYNAMIC 실자금), {@code since} 이후.
     *
     * <pre>
     * ① 확정 매도(sell_applied_at)인데 그 포지션의 확정 매수 원가가 없다 — 체결 BUY 가 없거나 반영 대금/수수료가 NULL
     * ② 청산(CLOSED)됐는데 확정 매도 수량 합이 체결 매수 수량 합보다 작다 — 팬텀(추정 청산) 등 주문 행 없는 청산분
     * ③ (v1.192 §2) 확정 매도의 대금·수수료·수량 중 하나라도 NULL(미보고) — 0 으로 채우지 않는다(확정 0 과 구분)
     * ④ (v1.192 §2) 청산됐는데 체결 매수·확정 매도가 하나도 없고 무거래 확정({@link #CONFIRMED_NO_TRADE})도 아니다 — 주문 원천 없는 청산.
     *    저장 손익(매수 수수료를 뺀 종전 값)으로 대신하지 않는다
     * </pre>
     * 확정 원천의 정산/정정으로 값이 갖춰지면 다음 조회에서 빠진다(자동 해제). 수동 면제·추정·0 대입은 없다.
     * 0 이 아니면 손실 합을 확정할 수 없으므로 관문이 신규 진입을 거절한다. 이 계수만으로 보유를 청산하거나 세션을 정지하지 않는다.
     */
    @Query(value = "SELECT (SELECT COUNT(*) FROM \"order\" o"
            + "   WHERE o.side = 'SELL' AND o.session_id IS NOT NULL AND o.session_kind = :kind"
            + "   AND o.sell_applied_at IS NOT NULL AND o.sell_applied_at >= :since"
            + "   AND (NOT (" + SELL_FIELDS_KNOWN + ")"
            + "        OR NOT EXISTS (SELECT 1 FROM " + BUY_COST_BY_POSITION + " b WHERE b.position_id = o.position_id)))"
            + " + (SELECT COUNT(*) FROM position p"
            + "   WHERE p.session_kind = :kind AND p.session_id IS NOT NULL AND p.status = 'CLOSED'"
            + "   AND p.closed_at IS NOT NULL AND p.closed_at >= :since"
            + "   AND ((SELECT COALESCE(SUM(bq.filled_quantity), 0) FROM \"order\" bq"
            + "        WHERE bq.position_id = p.id AND bq.side = 'BUY' AND bq.filled_quantity > 0)"
            + "     > (SELECT COALESCE(SUM(sq.filled_quantity), 0) FROM \"order\" sq"
            + "        WHERE sq.position_id = p.id AND sq.side = 'SELL' AND sq.sell_applied_at IS NOT NULL"
            + "        AND sq.applied_executed_funds IS NOT NULL)"
            + "     OR (NOT EXISTS (SELECT 1 FROM \"order\" x WHERE x.position_id = p.id"
            + "           AND ((x.side = 'BUY' AND x.filled_quantity > 0) OR (x.side = 'SELL' AND x.sell_applied_at IS NOT NULL)))"
            + "         AND NOT (" + CONFIRMED_NO_TRADE + "))))",
            nativeQuery = true)
    long countRealSessionCostUndeterminedSince(@Param("kind") String kind, @Param("since") Instant since);

    /**
     * 포지션별 비용 기준 손익 재료 (총괄 v1.191 §2, 세션 연속 손실) — [id, 체결 BUY 수, 원가 미상 BUY 수, 매수 원가 합, 매수 수량 합,
     * 확정 SELL 수, 매도 순대금 합, 매도 수량 합]. 확정 SELL 은 {@code sell_applied_at} 이 있는 매도(주문 원천), 순대금은 반영 대금 − 반영 수수료
     * [8] 필수값(대금·수수료·수량) 미상 확정 SELL 수, [9] 무거래 확정(1/0). v1.192 §2 — 매도 수수료 NULL 을 0 으로 채우지 않는다.
     */
    @Query(value = "SELECT p.id,"
            + " (SELECT COUNT(*) FROM \"order\" b WHERE b.position_id = p.id AND b.side = 'BUY' AND b.filled_quantity > 0),"
            + " (SELECT COUNT(*) FROM \"order\" b WHERE b.position_id = p.id AND b.side = 'BUY' AND b.filled_quantity > 0"
            + "    AND (b.applied_executed_funds IS NULL OR b.applied_paid_fee IS NULL)),"
            + " (SELECT SUM(b.applied_executed_funds + b.applied_paid_fee) FROM \"order\" b"
            + "    WHERE b.position_id = p.id AND b.side = 'BUY' AND b.filled_quantity > 0),"
            + " (SELECT SUM(b.filled_quantity) FROM \"order\" b WHERE b.position_id = p.id AND b.side = 'BUY' AND b.filled_quantity > 0),"
            + " (SELECT COUNT(*) FROM \"order\" s WHERE s.position_id = p.id AND s.side = 'SELL' AND s.sell_applied_at IS NOT NULL"
            + "    AND s.applied_executed_funds IS NOT NULL),"
            + " (SELECT SUM(s.applied_executed_funds - s.applied_paid_fee) FROM \"order\" s"
            + "    WHERE s.position_id = p.id AND s.side = 'SELL' AND s.sell_applied_at IS NOT NULL AND s.applied_executed_funds IS NOT NULL),"
            + " (SELECT SUM(s.filled_quantity) FROM \"order\" s"
            + "    WHERE s.position_id = p.id AND s.side = 'SELL' AND s.sell_applied_at IS NOT NULL AND s.applied_executed_funds IS NOT NULL),"
            + " (SELECT COUNT(*) FROM \"order\" o WHERE o.position_id = p.id AND o.side = 'SELL' AND o.sell_applied_at IS NOT NULL"
            + "    AND NOT (" + SELL_FIELDS_KNOWN + ")),"
            + " CASE WHEN " + CONFIRMED_NO_TRADE + " THEN 1 ELSE 0 END"
            + " FROM position p WHERE p.id IN (:ids)", nativeQuery = true)
    List<Object[]> costBasisPartsByPosition(@Param("ids") java.util.Collection<Long> ids);

    /**
     * 확정된 DYNAMIC REAL 세션 매도의 실현 손실 합(음수, 없으면 0) — 총괄 v1.158 결정 2 의 DYNAMIC REAL·전체 REAL 보호식 분자.
     *
     * <p>{@link #sumLiveSessionRealizedLossSince} 와 같은 식·같은 조건이고 세션 종류만 {@code DYNAMIC}(실자금)이다. DYN_PAPER 는 주문 행이
     * 없고 세션 종류도 달라 빠진다. 매도 한 건 = 한 행(재확정에도 한 번), 늦은 정정은 반영값 차분, 롤백은 표시가 함께 되돌아가 빠진다.</p>
     */
    @Query(value = "SELECT COALESCE(SUM(pnl), 0) FROM ("
            + " SELECT o.applied_executed_funds - o.applied_paid_fee - (o.filled_quantity * b.cost) / b.qty AS pnl"
            + " FROM \"order\" o JOIN " + BUY_COST_BY_POSITION + " b ON b.position_id = o.position_id"
            + " WHERE o.side = 'SELL' AND o.session_id IS NOT NULL AND o.session_kind = 'DYNAMIC'"
            + " AND o.sell_applied_at IS NOT NULL AND o.sell_applied_at >= :since AND " + SELL_FIELDS_KNOWN
            + ") t WHERE pnl < 0", nativeQuery = true)
    java.math.BigDecimal sumDynamicRealSessionRealizedLossSince(@Param("since") Instant since);

    /**
     * 매도 확정이 포지션·잔액에 반영한 대금·수수료를 기록한다 (2026-10-14) — 뒤늦은 정정은 이 값과의 차이만 반영한다.
     * 영속성 컨텍스트를 비우지 않는다(확정 반복문의 포지션 엔티티를 떼어내지 않는다).
     */
    @org.springframework.data.jpa.repository.Modifying(flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.appliedExecutedFunds = :funds, o.appliedPaidFee = :fee, o.feeSource = :source, "
            + "o.settlementVersion = o.settlementVersion + 1, o.settlementNextCheckAt = :nextCheckAt "
            + "WHERE o.id = :id AND o.feeSource IS NOT NULL")
    int recordSellApplied(@Param("id") Long id, @Param("funds") java.math.BigDecimal funds,
                          @Param("fee") java.math.BigDecimal fee, @Param("source") String source,
                          @Param("nextCheckAt") Instant nextCheckAt);

    /** 아직 반영하지 않은 매도의 거래소 보고값만 갱신한다 — 반영값·버전은 건드리지 않는다 (2026-10-14). */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.reportedExecutedFunds = COALESCE(:funds, o.reportedExecutedFunds), "
            + "o.reportedPaidFee = COALESCE(:fee, o.reportedPaidFee) WHERE o.id = :id")
    int recordSellReported(@Param("id") Long id, @Param("funds") java.math.BigDecimal funds,
                           @Param("fee") java.math.BigDecimal fee);

    /** 이미 {@code CANCELLED} 인 주문의 체결 없음을 재조회로 확인했다. */
    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.cancelConfirmedAt = :now, o.cancelCheckedAt = :now "
            + "WHERE o.id = :id AND o.state = 'CANCELLED' AND o.cancelConfirmedAt IS NULL "
            + "AND o.fillAccountingPending = false")
    int confirmCancelledHadNoFill(@Param("id") Long id, @Param("now") Instant now);

    @org.springframework.data.jpa.repository.Modifying(clearAutomatically = true, flushAutomatically = true)
    @Query("UPDATE OrderEntity o SET o.cancelCheckedAt = :now WHERE o.id = :id")
    int touchCancelCheck(@Param("id") Long id, @Param("now") Instant now);

    /**
     * 체결 여부가 확인되지 않은 {@code CANCELLED} 매수 — 포지션이 아직 열려 있는 것만.
     *
     * <p>🔴 V87 이전에는 취소 요청이 성공하면 체결량을 보지 않고 {@code CANCELLED} 로 기록했다. 그
     * 주문은 체결됐을 수 있다. 포지션이 열려 있으면 아직 정리 전이므로 재조회로 확인한다. 이미 닫힌
     * 포지션은 과거 기록이다 — 자동으로 재해석하지 않는다.</p>
     *
     * <p>정산 경로에 참여하지 않은 V82 이전 주문({@code feeSource IS NULL})은 대상이 아니다.</p>
     */
    @Query("SELECT o FROM OrderEntity o, PositionEntity p WHERE p.id = o.positionId AND p.status = 'OPEN' "
            + "AND o.side = 'BUY' AND o.state = 'CANCELLED' AND o.feeSource IS NOT NULL "
            + "AND o.cancelConfirmedAt IS NULL AND o.exchangeOrderId IS NOT NULL "
            + "AND (o.cancelCheckedAt IS NULL OR o.cancelCheckedAt <= :before) ORDER BY o.id")
    List<OrderEntity> findUnconfirmedCancelledBuys(@Param("before") Instant before);

    /**
     * §15-역 미추적 잔고 의심 주문 조회 — 지정 기간 내 실자금(LIVE/DYNAMIC REAL) FAILED/CANCELLED 매수 주문 최신순.
     *
     * <p>{@code DYN_PAPER} 및 {@code PAPER} 세션의 실패·취소 매수 주문을 DB 단계에서 배제해
     * 모의 주문 실패가 실거래 비상 알림({@code LIVE_EMERGENCY}) 오경보를 유발하는 결함을 방지한다.</p>
     */
    @Query("SELECT o FROM OrderEntity o "
            + "WHERE o.createdAt >= :from AND o.createdAt <= :to "
            + "AND UPPER(o.side) = 'BUY' "
            + "AND o.state IN ('FAILED', 'CANCELLED') "
            + "AND ("
            + "  (o.sessionKind = 'LIVE' AND NOT EXISTS ("
            + "    SELECT 1 FROM LiveTradingSessionEntity l "
            + "    WHERE l.id = o.sessionId AND (l.sessionType IS NULL OR l.sessionType <> 'REAL')"
            + "  )) "
            + "  OR "
            + "  (o.sessionKind = 'DYNAMIC' AND NOT EXISTS ("
            + "    SELECT 1 FROM DynamicSessionEntity d "
            + "    WHERE d.id = o.sessionId AND (d.tradingMode IS NULL OR d.tradingMode <> 'REAL')"
            + "  ))"
            + ") "
            + "ORDER BY o.createdAt DESC, o.id DESC")
    List<OrderEntity> findRecentFailedRealBuys(@Param("from") Instant from, @Param("to") Instant to);
}
