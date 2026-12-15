package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.service.SessionEquitySnapshotService.CollectionSummary;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.Granularity;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.SessionKind;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.SnapshotPoint;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.SnapshotSeriesResponse;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD03 1차 — 세션별 읽기 전용 순자산 스냅숏 수집·조회·보호 경계 통합 테스트.
 *
 * <p>실제 H2(PostgreSQL 모드) + {@link PoolLossGuard} + {@link MarkPriceBook} +
 * {@link SessionEquitySnapshotService} + {@code SessionEquitySnapshotController}(MockMvc)로
 * 실자금/모의 계산식, 이중계산·대체시세 미판정 분리, 멱등성, 보호 66세션 차단(403), 35일 보존 정리를 검증한다.</p>
 */
@DisplayName("FD03 1차 — 세션별 순자산 스냅숏 수집·조회·보호 경계")
class SessionEquitySnapshotServiceTest extends IntegrationTestBase {

    private static final long LIVE_ID_1 = 91001L;
    private static final long LIVE_ID_2 = 91002L;
    private static final long LIVE_ID_3 = 91003L;
    private static final long LIVE_ID_4 = 91004L;
    private static final long LIVE_ID_5 = 91005L;
    private static final long DYN_REAL_ID = 91010L;
    private static final long PAPER_NORMAL_ID = 91020L;
    private static final long PAPER_NO_TICK_ID = 91021L;
    private static final long PROTECTED_MIN_ID = SessionDeletionGuard.PROTECTED_PAPER_MIN; // 522
    private static final long PROTECTED_MID_ID = 550L;
    private static final long PROTECTED_MAX_ID = SessionDeletionGuard.PROTECTED_PAPER_MAX; // 587

    @Autowired
    private SessionEquitySnapshotService snapshotService;

    @Autowired
    private PoolLossGuard poolLossGuard;

    @Autowired
    private MarkPriceBook markPriceBook;

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @BeforeEach
    void cleanBefore() {
        cleanupFixtures();
    }

    @AfterEach
    void cleanAfter() {
        cleanupFixtures();
    }

    private void cleanupFixtures() {
        markPriceBook.clear();
        jdbcTemplate.update("DELETE FROM session_equity_snapshot");
        jdbcTemplate.update("DELETE FROM \"order\" WHERE session_id BETWEEN 91000 AND 91099 OR session_id IN (522, 550, 587)");
        jdbcTemplate.update("DELETE FROM position WHERE session_id BETWEEN 91000 AND 91099 OR session_id IN (522, 550, 587)");
        jdbcTemplate.update("DELETE FROM live_trading_session WHERE id BETWEEN 91000 AND 91099");
        jdbcTemplate.update("DELETE FROM dynamic_session WHERE id BETWEEN 91000 AND 91099 OR id = ?", PROTECTED_MID_ID);
        jdbcTemplate.update("DELETE FROM paper_trading.position WHERE session_id BETWEEN 91000 AND 91099 OR session_id IN (522, 550, 587)");
        jdbcTemplate.update("DELETE FROM paper_trading.virtual_balance WHERE id BETWEEN 91000 AND 91099 OR id IN (522, 550, 587)");
    }

    @Test
    @DisplayName("LIVE 신선 마크 관측: PoolLossGuard.valueHoldings 와 일치하는 judged=true 스냅숏과 단건 API 200")
    void liveSessionFreshMarkProducesJudgedSnapshotMatchingPoolLossGuard() throws Exception {
        Instant now = Instant.parse("2026-12-15T05:10:25Z");
        insertLiveSession(LIVE_ID_1, "REAL", "RUNNING", "50000.00");
        insertPosition("LIVE", LIVE_ID_1, "KRW-BTC", "0.00100000", "100000000.00000000", "OPEN");
        insertPosition("LIVE", LIVE_ID_1, "KRW-ETH", "0.02000000", "4000000.00000000", "CLOSING");
        // 체결 전 순수 대기 매수 주문(예약금 15,000원)
        insertOrder("LIVE", LIVE_ID_1, "KRW-BTC", "BUY", "SUBMITTED", "0", null, "15000.00");

        markPriceBook.record("KRW-BTC", new BigDecimal("110000000"), now.minusSeconds(10));
        markPriceBook.record("KRW-ETH", new BigDecimal("4200000"), now.minusSeconds(5));

        CollectionSummary summary = snapshotService.collectRealSessions(now);
        assertThat(summary.inserted()).isGreaterThanOrEqualTo(1);
        assertThat(summary.failed()).isZero();

        SnapshotSeriesResponse res = snapshotService.querySnapshots(SessionKind.LIVE, LIVE_ID_1, Granularity.M1, null, null, null);
        assertThat(res.count()).isEqualTo(1);
        SnapshotPoint p = res.items().get(0);

        // PoolLossGuard.valueHoldings 동일 공식 대조
        PoolLossGuard.HoldingsValuation expectedHv = poolLossGuard.valueHoldings(List.of(
                new PoolLossGuard.OpenLot("KRW-BTC", new BigDecimal("0.00100000"), new BigDecimal("100000000"), BigDecimal.ZERO),
                new PoolLossGuard.OpenLot("KRW-ETH", new BigDecimal("0.02000000"), new BigDecimal("4000000"), BigDecimal.ZERO)
        ), now);
        BigDecimal expectedEquity = new BigDecimal("50000")
                .add(new BigDecimal("15000"))
                .add(expectedHv.holdings())
                .setScale(8, RoundingMode.HALF_UP);

        assertThat(p.judged()).isTrue();
        assertThat(p.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_MARK_PRICE_BOOK);
        assertThat(p.bucketAt()).isEqualTo(Instant.parse("2026-12-15T05:10:00Z"));
        assertThat(p.availableKrw()).isEqualByComparingTo("50000");
        assertThat(p.openBuyCommitKrw()).isEqualByComparingTo("15000");
        assertThat(p.holdingsCostKrw()).isEqualByComparingTo("180000"); // 100,000 + 80,000
        assertThat(p.holdingsMarkKrw()).isEqualByComparingTo(expectedHv.holdings());
        assertThat(p.equityKrw()).isEqualByComparingTo(expectedEquity);
        assertThat(p.openPositions()).isEqualTo(2);
        assertThat(p.closingPositions()).isEqualTo(1);
        assertThat(p.sourceUpdatedAt()).isEqualTo(now.minusSeconds(10));

        // 단건 조회 REST API 검증
        mockMvc.perform(get("/api/v1/trading/equity-snapshots/LIVE/{id}", LIVE_ID_1))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.sessionKind").value("LIVE"))
                .andExpect(jsonPath("$.data.sessionId").value(LIVE_ID_1))
                .andExpect(jsonPath("$.data.granularity").value("M1"))
                .andExpect(jsonPath("$.data.count").value(1))
                .andExpect(jsonPath("$.data.items[0].judged").value(true))
                .andExpect(jsonPath("$.data.items[0].priceSource").value("MARK_PRICE_BOOK"))
                .andExpect(jsonPath("$.data.items[0].closingPositions").value(1));
    }

    @Test
    @DisplayName("LIVE 현금+대기 매수 주문만 존재(포지션 0건): CASH_ONLY judged=true")
    void liveSessionCashOnlyWithSubmittedOrder() {
        Instant now = Instant.parse("2026-12-15T05:15:12Z");
        insertLiveSession(LIVE_ID_2, "REAL", "RUNNING", "70000.00");
        insertOrder("LIVE", LIVE_ID_2, "KRW-BTC", "BUY", "PENDING", "0", null, "30000.00");

        snapshotService.collectRealSessions(now);

        SnapshotSeriesResponse res = snapshotService.querySnapshots(SessionKind.LIVE, LIVE_ID_2, null, null, null, null);
        assertThat(res.count()).isEqualTo(1);
        SnapshotPoint p = res.items().get(0);
        assertThat(p.judged()).isTrue();
        assertThat(p.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_CASH_ONLY);
        assertThat(p.openBuyCommitKrw()).isEqualByComparingTo("30000");
        assertThat(p.holdingsMarkKrw()).isEqualByComparingTo("0");
        assertThat(p.equityKrw()).isEqualByComparingTo("100000");
        assertThat(p.openPositions()).isZero();
    }

    @Test
    @DisplayName("LIVE PARTIAL_FILLED 또는 UNKNOWN 매수 주문 존재 시 이중계산 방지로 judged=false, equity=null")
    void liveSessionPartialFilledOrUnknownBuyMarkedUnjudged() {
        Instant now = Instant.parse("2026-12-15T05:20:05Z");
        insertLiveSession(LIVE_ID_3, "REAL", "RUNNING", "40000.00");
        insertOrder("LIVE", LIVE_ID_3, "KRW-BTC", "BUY", "PARTIAL_FILLED", "0.0005", "50000", "60000.00");

        insertLiveSession(LIVE_ID_4, "REAL", "RUNNING", "45000.00");
        insertOrder("LIVE", LIVE_ID_4, "KRW-BTC", "BUY", "UNKNOWN", "0", null, "20000.00");

        snapshotService.collectRealSessions(now);

        SnapshotPoint pPartial = snapshotService.querySnapshots(SessionKind.LIVE, LIVE_ID_3, Granularity.M1, null, null, null)
                .items().get(0);
        assertThat(pPartial.judged()).isFalse();
        assertThat(pPartial.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_UNJUDGED_PARTIAL_OR_UNKNOWN);
        assertThat(pPartial.holdingsMarkKrw()).isNull();
        assertThat(pPartial.equityKrw()).isNull();
        assertThat(pPartial.availableKrw()).isEqualByComparingTo("40000");

        SnapshotPoint pUnknown = snapshotService.querySnapshots(SessionKind.LIVE, LIVE_ID_4, Granularity.M1, null, null, null)
                .items().get(0);
        assertThat(pUnknown.judged()).isFalse();
        assertThat(pUnknown.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_UNJUDGED_PARTIAL_OR_UNKNOWN);
        assertThat(pUnknown.equityKrw()).isNull();
    }

    @Test
    @DisplayName("LIVE 체결 수량 있으나 applied_executed_funds NULL 인 미종결/고아/열린포지션 주문 및 정산대기 주문은 judged=false, 이미 CLOSED된 V81 이전 레거시 주문은 허용")
    void liveSessionUnappliedFillMarkedUnjudged() {
        Instant now = Instant.parse("2026-12-15T05:25:00Z");
        // (1) position_id NULL 고아 미반영 체결 -> UNJUDGED_UNAPPLIED_FILL
        insertLiveSession(LIVE_ID_5, "REAL", "RUNNING", "20000.00");
        insertOrder("LIVE", LIVE_ID_5, "KRW-BTC", "BUY", "FILLED", "0.0002", null, null);

        // (2) 이미 CLOSED된 V81 이전 레거시 포지션의 applied_executed_funds NULL 종결 주문 -> CASH_ONLY judged=true
        long legacyClosedSessionId = 91006L;
        insertLiveSession(legacyClosedSessionId, "REAL", "RUNNING", "50000.00");
        long closedPosId = insertPositionReturningId("LIVE", legacyClosedSessionId, "KRW-BTC", "0.00000000", "100000000.00000000", "CLOSED");
        insertOrderWithPosition("LIVE", legacyClosedSessionId, closedPosId, "KRW-BTC", "BUY", "FILLED", "0.0002", null, null, false);

        // (3) fill_accounting_pending = TRUE 인 정산 대기 주문 -> UNJUDGED_UNAPPLIED_FILL
        long pendingAccSessionId = 91007L;
        insertLiveSession(pendingAccSessionId, "REAL", "RUNNING", "30000.00");
        long closedPosId2 = insertPositionReturningId("LIVE", pendingAccSessionId, "KRW-BTC", "0.00000000", "100000000.00000000", "CLOSED");
        insertOrderWithPosition("LIVE", pendingAccSessionId, closedPosId2, "KRW-BTC", "BUY", "FILLED", "0.0002", "20000", null, true);

        // (4) OPEN 포지션에 연결된 applied_executed_funds NULL 주문 -> 신선 마크가 있어도 UNJUDGED_UNAPPLIED_FILL
        long openUnappliedSessionId = 91008L;
        insertLiveSession(openUnappliedSessionId, "REAL", "RUNNING", "10000.00");
        long openPosId = insertPositionReturningId("LIVE", openUnappliedSessionId, "KRW-BTC", "0.00020000", "100000000.00000000", "OPEN");
        insertOrderWithPosition("LIVE", openUnappliedSessionId, openPosId, "KRW-BTC", "BUY", "FILLED", "0.0002", null, null, false);
        markPriceBook.record("KRW-BTC", new BigDecimal("105000000"), now.minusSeconds(5));

        snapshotService.collectRealSessions(now);

        SnapshotPoint pOrphan = snapshotService.querySnapshots(SessionKind.LIVE, LIVE_ID_5, Granularity.M1, null, null, null)
                .items().get(0);
        assertThat(pOrphan.judged()).isFalse();
        assertThat(pOrphan.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_UNJUDGED_UNAPPLIED_FILL);
        assertThat(pOrphan.holdingsMarkKrw()).isNull();
        assertThat(pOrphan.equityKrw()).isNull();

        SnapshotPoint pLegacyClosed = snapshotService.querySnapshots(SessionKind.LIVE, legacyClosedSessionId, Granularity.M1, null, null, null)
                .items().get(0);
        assertThat(pLegacyClosed.judged()).isTrue();
        assertThat(pLegacyClosed.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_CASH_ONLY);
        assertThat(pLegacyClosed.equityKrw()).isEqualByComparingTo("50000");

        SnapshotPoint pPendingAcc = snapshotService.querySnapshots(SessionKind.LIVE, pendingAccSessionId, Granularity.M1, null, null, null)
                .items().get(0);
        assertThat(pPendingAcc.judged()).isFalse();
        assertThat(pPendingAcc.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_UNJUDGED_UNAPPLIED_FILL);
        assertThat(pPendingAcc.equityKrw()).isNull();

        SnapshotPoint pOpenUnapplied = snapshotService.querySnapshots(SessionKind.LIVE, openUnappliedSessionId, Granularity.M1, null, null, null)
                .items().get(0);
        assertThat(pOpenUnapplied.judged()).isFalse();
        assertThat(pOpenUnapplied.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_UNJUDGED_UNAPPLIED_FILL);
        assertThat(pOpenUnapplied.equityKrw()).isNull();
    }

    @Test
    @DisplayName("LIVE 열린 포지션 시세가 stale(대체 시세)이면 judged=false, holdingsMark/equity=null")
    void liveSessionStaleOrMissingMarkMarkedUnjudged() {
        Instant now = Instant.parse("2026-12-15T05:30:00Z");
        insertLiveSession(LIVE_ID_1, "REAL", "RUNNING", "10000.00");
        insertPosition("LIVE", LIVE_ID_1, "KRW-BTC", "0.00100000", "100000000.00000000", "OPEN");
        // maxAgeSeconds(120초) 초과한 5분 전 시세
        markPriceBook.record("KRW-BTC", new BigDecimal("105000000"), now.minusSeconds(300));

        snapshotService.collectRealSessions(now);

        SnapshotPoint p = snapshotService.querySnapshots(SessionKind.LIVE, LIVE_ID_1, Granularity.M1, null, null, null)
                .items().get(0);
        assertThat(p.judged()).isFalse();
        assertThat(p.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_UNJUDGED_STALE_OR_FALLBACK);
        assertThat(p.holdingsMarkKrw()).isNull();
        assertThat(p.equityKrw()).isNull();
        assertThat(p.holdingsCostKrw()).isEqualByComparingTo("100000");
    }

    @Test
    @DisplayName("DYNAMIC REAL 동일 분 버킷 중복 수집 멱등성(ON CONFLICT DO NOTHING) 및 다음 분 오름차순 반환")
    void dynamicRealSessionIdempotentWithinSameMinuteBucket() {
        Instant t1 = Instant.parse("2026-12-15T05:40:10Z");
        Instant t1Dup = Instant.parse("2026-12-15T05:40:55Z");
        Instant t2 = Instant.parse("2026-12-15T05:41:05Z");

        insertDynamicSession(DYN_REAL_ID, "REAL", "RUNNING", "10000.00", "10000.00", t1);

        CollectionSummary first = snapshotService.collectRealSessions(t1);
        assertThat(first.failed()).isZero();
        assertThat(snapshotService.querySnapshots(SessionKind.DYNAMIC, DYN_REAL_ID, Granularity.M1, null, null, null).count())
                .isEqualTo(1);

        CollectionSummary dup = snapshotService.collectRealSessions(t1Dup);
        assertThat(dup.failed()).isZero();
        assertThat(snapshotService.querySnapshots(SessionKind.DYNAMIC, DYN_REAL_ID, Granularity.M1, null, null, null).count())
                .isEqualTo(1);

        CollectionSummary next = snapshotService.collectRealSessions(t2);
        assertThat(next.failed()).isZero();

        SnapshotSeriesResponse res = snapshotService.querySnapshots(SessionKind.DYNAMIC, DYN_REAL_ID, Granularity.M1, null, null, null);
        assertThat(res.count()).isEqualTo(2);
        assertThat(res.items().get(0).bucketAt()).isEqualTo(Instant.parse("2026-12-15T05:40:00Z"));
        assertThat(res.items().get(1).bucketAt()).isEqualTo(Instant.parse("2026-12-15T05:41:00Z"));

        // limit=1 이면 최신 1건만 반환, from/to 구간 필터 동작 확인
        SnapshotSeriesResponse latestOne = snapshotService.querySnapshots(SessionKind.DYNAMIC, DYN_REAL_ID, Granularity.M1, null, null, 1);
        assertThat(latestOne.count()).isEqualTo(1);
        assertThat(latestOne.items().get(0).bucketAt()).isEqualTo(Instant.parse("2026-12-15T05:41:00Z"));

        SnapshotSeriesResponse ranged = snapshotService.querySnapshots(
                SessionKind.DYNAMIC, DYN_REAL_ID, Granularity.M1,
                Instant.parse("2026-12-15T05:40:00Z"), Instant.parse("2026-12-15T05:40:00Z"), null);
        assertThat(ranged.count()).isEqualTo(1);
        assertThat(ranged.items().get(0).bucketAt()).isEqualTo(Instant.parse("2026-12-15T05:40:00Z"));
    }

    @Test
    @DisplayName("PAPER 저장값(STORED_TICK) 수집: session_kind NULL 포지션·CLOSING 건수·updated_at 누락 미판정 검증")
    void paperSessionStoredTickCountsClosingAndIgnoresNullSessionKind() {
        Instant now = Instant.parse("2026-12-15T06:05:00Z");
        Instant tickAt = Instant.parse("2026-12-15T06:00:30Z");

        insertPaperBalance(PAPER_NORMAL_ID, "RUNNING", "80000.00", "105000.00", tickAt);
        // paper_trading.position.session_kind 를 NULL 로 두고 OPEN + CLOSING 각 1건 생성
        insertPaperPosition(PAPER_NORMAL_ID, "KRW-BTC", "0.00010000", "100000000.00000000", "OPEN");
        insertPaperPosition(PAPER_NORMAL_ID, "KRW-ETH", "0.00300000", "4000000.00000000", "CLOSING");

        // updated_at 이 NULL 인 모의 세션 -> UNJUDGED_MISSING_TICK
        insertPaperBalance(PAPER_NO_TICK_ID, "RUNNING", "100000.00", "100000.00", null);

        snapshotService.collectPaperSessions(now);

        SnapshotSeriesResponse normalRes = snapshotService.querySnapshots(SessionKind.PAPER, PAPER_NORMAL_ID, null, null, null, null);
        assertThat(normalRes.granularity()).isEqualTo(Granularity.H1);
        assertThat(normalRes.count()).isEqualTo(1);
        SnapshotPoint p = normalRes.items().get(0);
        assertThat(p.judged()).isTrue();
        assertThat(p.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_STORED_TICK);
        assertThat(p.bucketAt()).isEqualTo(Instant.parse("2026-12-15T06:00:00Z"));
        assertThat(p.availableKrw()).isEqualByComparingTo("80000");
        assertThat(p.holdingsCostKrw()).isEqualByComparingTo("22000"); // 10,000 + 12,000
        assertThat(p.holdingsMarkKrw()).isEqualByComparingTo("25000"); // 105,000 - 80,000
        assertThat(p.equityKrw()).isEqualByComparingTo("105000");
        assertThat(p.openPositions()).isEqualTo(2);
        assertThat(p.closingPositions()).isEqualTo(1);
        assertThat(p.sourceUpdatedAt()).isEqualTo(tickAt);

        SnapshotPoint pMissing = snapshotService.querySnapshots(SessionKind.PAPER, PAPER_NO_TICK_ID, Granularity.H1, null, null, null)
                .items().get(0);
        assertThat(pMissing.judged()).isFalse();
        assertThat(pMissing.priceSource()).isEqualTo(SessionEquitySnapshotService.SRC_UNJUDGED_MISSING_TICK);
        assertThat(pMissing.equityKrw()).isNull();
    }

    @Test
    @DisplayName("DYN_PAPER 는 ID가 522~587 범위(550)여도 보호 PAPER가 아니므로 정상 수집·API 200 반환")
    void dynPaperWithProtectedNumberIsNotBlocked() throws Exception {
        Instant now = Instant.parse("2026-12-15T07:10:00Z");
        Instant tickAt = Instant.parse("2026-12-15T07:05:00Z");

        insertDynamicSession(PROTECTED_MID_ID, "PAPER", "RUNNING", "40000.00", "52000.00", tickAt);
        insertPosition("DYN_PAPER", PROTECTED_MID_ID, "KRW-SOL", "0.05000000", "200000.00000000", "OPEN");

        snapshotService.collectPaperSessions(now);

        assertThat(snapshotService.isExcluded(SessionKind.DYN_PAPER, PROTECTED_MID_ID)).isFalse();
        mockMvc.perform(get("/api/v1/trading/equity-snapshots/DYN_PAPER/{id}", PROTECTED_MID_ID))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.count").value(1))
                .andExpect(jsonPath("$.data.items[0].priceSource").value("STORED_TICK"))
                .andExpect(jsonPath("$.data.items[0].openPositions").value(1));
    }

    @Test
    @DisplayName("보호 66세션(PAPER #522..587)은 수집 원천 제외 + 단건 API HTTP 403, 잘못된 인자는 HTTP 400")
    void protectedPaperSessionsExcludedFromCollectionAndForbiddenOnApi() throws Exception {
        Instant now = Instant.parse("2026-12-15T08:00:00Z");
        insertPaperBalance(PROTECTED_MIN_ID, "RUNNING", "100000.00", "100000.00", now);
        insertPaperBalance(PROTECTED_MID_ID, "RUNNING", "100000.00", "100000.00", now);
        insertPaperBalance(PROTECTED_MAX_ID, "RUNNING", "100000.00", "100000.00", now);

        snapshotService.collectPaperSessions(now);

        Integer saved = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM session_equity_snapshot WHERE session_kind = 'PAPER' AND session_id BETWEEN 522 AND 587",
                Integer.class);
        assertThat(saved).isZero();

        for (long id : List.of(PROTECTED_MIN_ID, PROTECTED_MID_ID, PROTECTED_MAX_ID)) {
            mockMvc.perform(get("/api/v1/trading/equity-snapshots/PAPER/{id}", id))
                    .andExpect(status().isForbidden())
                    .andExpect(jsonPath("$.success").value(false))
                    .andExpect(jsonPath("$.error.code").value("FORBIDDEN"));
        }

        // 잘못된 limit / kind / granularity / from>to -> 400
        mockMvc.perform(get("/api/v1/trading/equity-snapshots/LIVE/{id}", LIVE_ID_1).param("limit", "0"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/equity-snapshots/LIVE/{id}", LIVE_ID_1).param("limit", "2001"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/equity-snapshots/UNKNOWN_KIND/1"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/equity-snapshots/LIVE/{id}", LIVE_ID_1)
                        .param("from", "2026-12-15T10:00:00Z")
                        .param("to", "2026-12-15T09:00:00Z"))
                .andExpect(status().isBadRequest());
    }

    @Test
    @DisplayName("35일 보존 정리: 36일 전 스냅숏만 삭제하고 34일 전 스냅숏은 보존한다")
    void purgeExpiredSnapshotsDeletesOnlyOlderThan35Days() {
        Instant now = Instant.parse("2026-12-15T09:00:00Z");
        Instant old36d = now.minus(Duration.ofDays(36));
        Instant keep34d = now.minus(Duration.ofDays(34));

        insertLiveSession(LIVE_ID_1, "REAL", "RUNNING", "50000.00");
        snapshotService.collectRealSessions(old36d);
        snapshotService.collectRealSessions(keep34d);

        int deleted = snapshotService.purgeExpiredSnapshots(now);
        assertThat(deleted).isGreaterThanOrEqualTo(1);

        SnapshotSeriesResponse remaining = snapshotService.querySnapshots(SessionKind.LIVE, LIVE_ID_1, Granularity.M1, null, null, null);
        assertThat(remaining.count()).isEqualTo(1);
        assertThat(remaining.items().get(0).takenAt()).isEqualTo(keep34d);
    }

    // ── 테스트 픽스처 헬퍼 ──────────────────────────────────────────────────

    private void insertLiveSession(long id, String sessionType, String status, String availableKrw) {
        jdbcTemplate.update(
                "INSERT INTO live_trading_session "
                        + "(id, strategy_type, coin_pair, timeframe, initial_capital, available_krw, total_asset_krw, "
                        + "status, invest_ratio, circuit_breaker_trip_count, session_type, version, max_hold_hours) "
                        + "VALUES (?, 'DAILY_SMA20', 'KRW-BTC', 'H1', 100000.00, ?, ?, ?, 0.8000, 0, ?, 0, 24)",
                id, new BigDecimal(availableKrw), new BigDecimal(availableKrw), status, sessionType);
    }

    private void insertDynamicSession(
            long id, String tradingMode, String status, String availableKrw, String totalAssetKrw, Instant updatedAt) {
        jdbcTemplate.update(
                "INSERT INTO dynamic_session "
                        + "(id, strategy_type, timeframe, initial_capital, available_krw, total_asset_krw, "
                        + "invest_ratio, stop_loss_pct, trading_mode, status, scan_state, "
                        + "max_candidate_size, target_watch_size, min_atr_pct, max_spread_pct, "
                        + "watchlist_refresh_min, max_hold_hours, version, circuit_breaker_trip_count, updated_at) "
                        + "VALUES (?, 'COMPOSITE_MOMENTUM_ICHIMOKU_V2', 'H1', 100000.00, ?, ?, "
                        + "0.8000, 5.00, ?, ?, 'SCANNING', 30, 10, 0.5000, 0.1000, 60, 24, 0, 0, ?)",
                id, new BigDecimal(availableKrw), new BigDecimal(totalAssetKrw),
                tradingMode, status, updatedAt == null ? null : Timestamp.from(updatedAt));
    }

    private void insertPosition(
            String sessionKind, long sessionId, String coinPair, String size, String avgPrice, String status) {
        jdbcTemplate.update(
                "INSERT INTO position (coin_pair, side, entry_price, avg_price, size, unrealized_pnl, realized_pnl, "
                        + "session_id, session_kind, status, position_fee) "
                        + "VALUES (?, 'BUY', ?, ?, ?, 0, 0, ?, ?, ?, 0)",
                coinPair, new BigDecimal(avgPrice), new BigDecimal(avgPrice), new BigDecimal(size),
                sessionId, sessionKind, status);
    }

    private long insertPositionReturningId(
            String sessionKind, long sessionId, String coinPair, String size, String avgPrice, String status) {
        insertPosition(sessionKind, sessionId, coinPair, size, avgPrice, status);
        Long id = jdbcTemplate.queryForObject(
                "SELECT MAX(id) FROM position WHERE session_kind = ? AND session_id = ?",
                Long.class, sessionKind, sessionId);
        return id == null ? 0L : id;
    }

    private void insertOrder(
            String sessionKind, long sessionId, String coinPair, String side, String state,
            String filledQuantity, String appliedExecutedFunds, String reservedKrw) {
        insertOrderWithPosition(sessionKind, sessionId, null, coinPair, side, state,
                filledQuantity, appliedExecutedFunds, reservedKrw, false);
    }

    private void insertOrderWithPosition(
            String sessionKind, long sessionId, Long positionId, String coinPair, String side, String state,
            String filledQuantity, String appliedExecutedFunds, String reservedKrw, boolean fillAccountingPending) {
        jdbcTemplate.update(
                "INSERT INTO \"order\" (session_id, session_kind, position_id, coin_pair, side, order_type, quantity, state, "
                        + "filled_quantity, applied_executed_funds, reserved_krw, fill_accounting_pending) "
                        + "VALUES (?, ?, ?, ?, ?, 'MARKET', 10000, ?, ?, ?, ?, ?)",
                sessionId, sessionKind, positionId, coinPair, side, state,
                filledQuantity == null ? null : new BigDecimal(filledQuantity),
                appliedExecutedFunds == null ? null : new BigDecimal(appliedExecutedFunds),
                reservedKrw == null ? null : new BigDecimal(reservedKrw),
                fillAccountingPending);
    }

    private void insertPaperBalance(
            long id, String status, String availableKrw, String totalKrw, Instant updatedAt) {
        jdbcTemplate.update(
                "INSERT INTO paper_trading.virtual_balance "
                        + "(id, total_krw, available_krw, initial_capital, strategy_name, coin_pair, timeframe, "
                        + "status, telegram_enabled, realized_pnl, total_fee, version, updated_at) "
                        + "VALUES (?, ?, ?, 100000.00, 'COMPOSITE_MTF_BTC', 'KRW-BTC', 'H1', ?, FALSE, 0, 0, 0, ?)",
                id, new BigDecimal(totalKrw), new BigDecimal(availableKrw), status,
                updatedAt == null ? null : Timestamp.from(updatedAt));
    }

    private void insertPaperPosition(
            long sessionId, String coinPair, String size, String avgPrice, String status) {
        jdbcTemplate.update(
                "INSERT INTO paper_trading.position "
                        + "(coin_pair, side, entry_price, avg_price, size, session_id, status, position_fee, session_kind) "
                        + "VALUES (?, 'BUY', ?, ?, ?, ?, ?, 0, NULL)",
                coinPair, new BigDecimal(avgPrice), new BigDecimal(avgPrice), new BigDecimal(size),
                sessionId, status);
    }
}
