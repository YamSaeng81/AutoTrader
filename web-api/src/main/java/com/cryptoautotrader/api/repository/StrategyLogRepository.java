package com.cryptoautotrader.api.repository;

import com.cryptoautotrader.api.entity.StrategyLogEntity;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.Instant;
import java.util.Collection;
import java.util.List;

public interface StrategyLogRepository extends JpaRepository<StrategyLogEntity, Long> {
    Page<StrategyLogEntity> findAllByOrderByCreatedAtDesc(Pageable pageable);
    Page<StrategyLogEntity> findAllBySessionTypeOrderByCreatedAtDesc(String sessionType, Pageable pageable);
    Page<StrategyLogEntity> findAllBySessionIdOrderByCreatedAtDesc(Long sessionId, Pageable pageable);
    Page<StrategyLogEntity> findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc(String sessionType, Long sessionId, Pageable pageable);

    // ── CSV export 용 (페이징 없이) ──────────────────────────────
    List<StrategyLogEntity> findAllBySessionIdOrderByCreatedAtDesc(Long sessionId);
    List<StrategyLogEntity> findAllBySessionTypeOrderByCreatedAtDesc(String sessionType);
    List<StrategyLogEntity> findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc(String sessionType, Long sessionId);

    /** FD13 3차 판단 근거 요약 — 세션·기간 내 로그(읽기 전용). */
    List<StrategyLogEntity> findAllBySessionTypeAndSessionIdAndCreatedAtGreaterThanEqual(String sessionType, Long sessionId, Instant from);

    /** 세션 인덱스용 — 로그에 존재하는 세션(번호·구분·전략·코인) distinct 조회 (삭제/모의 세션 포함) */
    @Query("SELECT DISTINCT l.sessionId, l.sessionType, l.strategyName, l.coinPair " +
           "FROM StrategyLogEntity l WHERE l.sessionId IS NOT NULL")
    List<Object[]> findDistinctSessionRefs();

    /**
     * 재기동 후 BLACK_SWAN 쿨다운 복원용 — 쿨다운 구간 내에 <b>가드가 실제로 차단한</b> 코인과
     * 마지막 차단 시각을 조회한다.
     *
     * <p>쿨다운 맵({@code blackSwanBlockedAt})은 인메모리라 재기동 시 사라진다. 2026-08-04
     * 배포 재기동 때 KRW-META2의 잔여 쿨다운(약 40분)이 실제로 소실됐다. 차단 사실 자체는
     * 이 테이블에 남으므로 별도 저장소(마이그레이션) 없이 복원할 수 있다.</p>
     *
     * <p>대상을 {@code BLACK_SWAN_GUARD 발동}으로 한정하는 것이 중요하다 — 쿨다운이 만든
     * 차단 로그({@code BLACK_SWAN 쿨다운 …})까지 포함하면 쿨다운이 스스로를 연장해
     * 영구 차단으로 굳는다.</p>
     *
     * <p>차단 <b>시각</b>뿐 아니라 차단 시점의 {@code signalPrice}도 함께 돌려준다 — 진입가
     * 가드(차단가보다 비싸면 재진입 금지)가 재기동 후에도 유지되어야 하기 때문이다.
     * 그룹 집계 대신 오래된 순으로 정렬해 돌려주므로, 호출부에서 맵에 순서대로 넣으면
     * 코인별 <b>가장 최근</b> 차단이 자연스럽게 남는다.</p>
     *
     * @return {@code [coinPair, 차단 시각, 차단 시점가]} 배열 목록 (오래된 순)
     */
    @Query("SELECT l.coinPair, l.createdAt, l.signalPrice FROM StrategyLogEntity l " +
           "WHERE l.sessionType = :sessionType AND l.createdAt >= :from " +
           "AND l.blockedReason LIKE CONCAT(:reasonPrefix, '%') " +
           "ORDER BY l.createdAt ASC")
    List<Object[]> findRecentBlockedCoins(@Param("sessionType") String sessionType,
                                          @Param("from") Instant from,
                                          @Param("reasonPrefix") String reasonPrefix);

    /** 분석 구간 로그 조회 (LogAnalyzerService용 — DB에서 기간 필터) */
    @Query("SELECT l FROM StrategyLogEntity l WHERE l.createdAt >= :from AND l.createdAt <= :to ORDER BY l.createdAt DESC")
    List<StrategyLogEntity> findByPeriod(@Param("from") Instant from, @Param("to") Instant to);

    /** 분석 구간 로그 조회 — 세션 타입(REAL/PAPER) 필터 */
    @Query("SELECT l FROM StrategyLogEntity l WHERE l.sessionType = :sessionType AND l.createdAt >= :from AND l.createdAt <= :to ORDER BY l.createdAt DESC")
    List<StrategyLogEntity> findByPeriodAndSessionType(@Param("sessionType") String sessionType, @Param("from") Instant from, @Param("to") Instant to);

    /** 4시간 경과 후 가격 평가가 아직 안 된 BUY/SELL 신호 조회 */
    @Query("SELECT l FROM StrategyLogEntity l WHERE l.signal IN ('BUY', 'SELL') " +
           "AND l.createdAt < :cutoff AND l.priceAfter4h IS NULL AND l.signalPrice IS NOT NULL " +
           "ORDER BY l.createdAt ASC")
    List<StrategyLogEntity> findPendingFor4hEval(@Param("cutoff") Instant cutoff, Pageable pageable);

    /** 24시간 경과 후 가격 평가가 아직 안 된 BUY/SELL 신호 조회 */
    @Query("SELECT l FROM StrategyLogEntity l WHERE l.signal IN ('BUY', 'SELL') " +
           "AND l.createdAt < :cutoff AND l.priceAfter24h IS NULL AND l.signalPrice IS NOT NULL " +
           "ORDER BY l.createdAt ASC")
    List<StrategyLogEntity> findPendingFor24hEval(@Param("cutoff") Instant cutoff, Pageable pageable);

    /** 신호 품질 집계용 — 4h 또는 24h 평가가 완료된 BUY/SELL 신호 조회 */
    @Query("SELECT l FROM StrategyLogEntity l WHERE l.signal IN ('BUY', 'SELL') " +
           "AND l.createdAt >= :from " +
           "AND (l.return4hPct IS NOT NULL OR l.return24hPct IS NOT NULL)")
    List<StrategyLogEntity> findEvaluatedSignals(@Param("from") Instant from);

    @Query("SELECT l FROM StrategyLogEntity l WHERE l.signal IN ('BUY', 'SELL') " +
           "AND l.sessionType = :sessionType AND l.createdAt >= :from " +
           "AND (l.return4hPct IS NOT NULL OR l.return24hPct IS NOT NULL)")
    List<StrategyLogEntity> findEvaluatedSignalsBySessionType(
            @Param("sessionType") String sessionType, @Param("from") Instant from);

    /**
     * 최근 실제로 <b>평가된</b> 코인 목록 — 캔들 자동 갱신 대상 산출용 (2026-09-18).
     *
     * <p>워치리스트는 매 사이클 메모리에서 계산되고 테이블에 남지 않는다. 그래서 "지금 무엇을
     * 감시하는가"의 유일한 영속 기록이 이 로그다. {@code CandleDataFreshnessScheduler} 가
     * 갱신 대상을 하드코딩 8종으로 들고 있다가 <b>동적 워치리스트 코인을 통째로 빠뜨린</b>
     * 것을 고치기 위해 추가했다 — NEAR 는 60일간 3,885회 평가됐는데 캔들이 0건이었다.</p>
     *
     * @param from 이 시각 이후의 평가만 본다
     * @param minEvals 잡음 제외용 하한 — 한두 번 스쳐 간 코인까지 매일 수집하지 않는다
     * @return coinPair 목록 (평가 횟수 내림차순)
     */
    @Query("SELECT l.coinPair FROM StrategyLogEntity l WHERE l.createdAt >= :from " +
           "GROUP BY l.coinPair HAVING COUNT(l) >= :minEvals ORDER BY COUNT(l) DESC")
    List<String> findRecentlyWatchedCoins(@Param("from") Instant from,
                                          @Param("minEvals") long minEvals);

    // ── HOLD 기준선(대조군) 백필용 ────────────────────────────────────────────
    //
    // 2026-09-07: 사후수익 백필이 BUY/SELL 에만 돌아 HOLD 74,462건(DYN_PAPER)이 전부 미평가였다.
    // 대조군이 없으면 "BUY 신호 사후 -1.25%" 가 신호가 나쁜 건지 그 시기 그 코인이 빠진 건지
    // 구분할 수 없다 — 코인·시각을 통제하니 실제로 -1.25% → -0.16% 로 바뀌었고 전략 순위가
    // 통째로 뒤집혔다(MTF_BTC -0.48% → +1.21%). 그 통제군을 상시 확보하기 위한 경로다.
    //
    // <b>(코인, 정시) 당 1건만 평가한다</b>: 같은 코인·같은 1시간의 HOLD 는 signal_price 가
    // 사실상 같아 사후수익이 동일하다. 전량(74,462건)을 부르면 Upbit 호출만 10배 낭비된다
    // (distinct coin-hour = 7,658건). NOT EXISTS 로 <b>이미 평가된 시간대를 통째로 제외</b>하는
    // 것이 핵심이다 — 이게 없으면 대표 1건이 평가되는 순간 같은 시간대의 다음 행이 새 대표가
    // 되어 결국 74,462건을 전부 부른다.
    //
    // 2026-11-04 N13: "같은 시간대에 평가된 HOLD 가 있으면 제외" 를 범위 두 조건(e.created_at >= 정시,
    // < 정시+1시간)에서 "평가된 (coin_pair, 정시) 집합" 과의 등식 대조로 바꿨다. 범위 조건은 결합 키가 될 수
    // 없어 계획이 coin_pair 만으로 Merge Anti Join 을 하고 시간 조건을 Join Filter 로 걸렀다 — 같은 코인 행 수의
    // 곱에 비례해 느려진다(운영 장기 대여 경고 141~545초 구간의 후보). 집합을 DISTINCT 로 먼저 만들면
    // (coin_pair, 정시) 두 키가 모두 결합 조건이 된다. 등식만 쓰는 판(상관 NOT EXISTS)은 로컬 측정에서 limit·자료에
    // 따라 Nested Loop 로 바뀌어 30초를 넘는 경우가 있어 쓰지 않았다(docs/evidence N13 후보 측정).
    // 의미: 세션 TimeZone 의 정시 구간이 정확히 1시간인 동안(UTC·Asia/Seoul) 원문과 같은 행을 고른다.
    // 선택 조건·정렬·LIMIT·e 의 조건(HOLD·같은 코인·평가됨만 — 가격/전략/세션/cutoff 무조건)은 그대로다.
    // 실제 PostgreSQL 대조는 n13/HoldBaselineSqlEquivalencePgTest(N13_PG_URL 이 있을 때만 실행).
    @Query(value = """
            SELECT DISTINCT ON (l.coin_pair, date_trunc('hour', l.created_at)) l.*
            FROM strategy_log l
            WHERE l.signal = 'HOLD'
              AND l.created_at < :cutoff
              AND l.signal_price IS NOT NULL
              AND l.price_after_4h IS NULL
              AND NOT EXISTS (
                    SELECT 1
                    FROM (SELECT DISTINCT e.coin_pair, date_trunc('hour', e.created_at) AS hour_start
                          FROM strategy_log e
                          WHERE e.signal = 'HOLD'
                            AND e.price_after_4h IS NOT NULL) d
                    WHERE d.coin_pair = l.coin_pair
                      AND d.hour_start = date_trunc('hour', l.created_at))
            ORDER BY l.coin_pair, date_trunc('hour', l.created_at), l.created_at
            LIMIT :limit
            """, nativeQuery = true)
    List<StrategyLogEntity> findPendingHoldFor4hEval(@Param("cutoff") Instant cutoff,
                                                     @Param("limit") int limit);

    /** 24h 판. 4h 판과 동일 규칙 — price_after_24h 기준. */
    @Query(value = """
            SELECT DISTINCT ON (l.coin_pair, date_trunc('hour', l.created_at)) l.*
            FROM strategy_log l
            WHERE l.signal = 'HOLD'
              AND l.created_at < :cutoff
              AND l.signal_price IS NOT NULL
              AND l.price_after_24h IS NULL
              AND NOT EXISTS (
                    SELECT 1
                    FROM (SELECT DISTINCT e.coin_pair, date_trunc('hour', e.created_at) AS hour_start
                          FROM strategy_log e
                          WHERE e.signal = 'HOLD'
                            AND e.price_after_24h IS NOT NULL) d
                    WHERE d.coin_pair = l.coin_pair
                      AND d.hour_start = date_trunc('hour', l.created_at))
            ORDER BY l.coin_pair, date_trunc('hour', l.created_at), l.created_at
            LIMIT :limit
            """, nativeQuery = true)
    List<StrategyLogEntity> findPendingHoldFor24hEval(@Param("cutoff") Instant cutoff,
                                                      @Param("limit") int limit);

    // ── 필터 차단(HOLD) 집계용 — 건수만 사용 ────────────────────────────────────
    @Query("SELECT l FROM StrategyLogEntity l WHERE l.signal = 'HOLD' AND l.createdAt >= :from")
    List<StrategyLogEntity> findHoldLogsSince(@Param("from") Instant from);

    @Query("SELECT l FROM StrategyLogEntity l WHERE l.signal = 'HOLD' " +
           "AND l.sessionType = :sessionType AND l.createdAt >= :from")
    List<StrategyLogEntity> findHoldLogsSinceBySessionType(
            @Param("sessionType") String sessionType, @Param("from") Instant from);

    /** 모의→실전 승격 검사용 — 특정 세션의 평가 완료 BUY/SELL 신호 조회 */
    @Query("SELECT l FROM StrategyLogEntity l WHERE l.signal IN ('BUY', 'SELL') " +
           "AND l.sessionId = :sessionId " +
           "AND l.return4hPct IS NOT NULL")
    List<StrategyLogEntity> findEvaluatedSignalsBySessionId(@Param("sessionId") Long sessionId);

    /** FD11 2차 — 404 거래지원 종료 격리 마켓의 미평가(4h/24h) BUY/SELL 백로그 건수 조회 (읽기 전용) */
    @Query("SELECT COUNT(l) FROM StrategyLogEntity l " +
           "WHERE l.coinPair IN :coinPairs " +
           "AND l.signal IN ('BUY', 'SELL') " +
           "AND l.signalPrice IS NOT NULL " +
           "AND (l.priceAfter4h IS NULL OR l.priceAfter24h IS NULL)")
    long countUnassessedSignalsByCoinPairs(@Param("coinPairs") Collection<String> coinPairs);
}
