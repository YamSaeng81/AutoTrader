package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSellSettlementEntity;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.repository.DynamicSellSettlementRepository;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD02 1차 — 실자금 세션(LIVE·DYNAMIC REAL) Append-only 자금 변동 원장 통합 검증.
 *
 * <p>검증 항목:
 * <ol>
 *   <li>{@link SessionBalanceUpdater#apply}·{@link DynamicSessionBalanceUpdater#apply} 실자금 변동 자동 기록,
 *       0 변동(비금전 갱신) 생략, PAPER/DYN_PAPER 제외, {@code ThreadLocal} 컨텍스트 누수 0</li>
 *   <li>{@code applyWithin} 바깥 트랜잭션 롤백 시 잔고와 원장이 함께 롤백(유령 원장 0건), 커밋 시 동시 보존</li>
 *   <li>{@link DynamicSessionBalanceUpdater#applySettlementOnce} 멱등 정산 1회 기록 및 중복 차단 시 원장 0증가</li>
 *   <li>{@code RECONCILE} 절대값 대입 시 전후 실차분 기록 및 조건 미충족 no-op 생략</li>
 *   <li>{@link CapitalReservationService#reserveForBuy}·{@code releaseWithinTransaction} 예약/해제 및 롤백 원자성</li>
 *   <li>{@code PHANTOM_SELL_CREDIT} 과 {@code SELL_CREDIT} 분리 및 비대상 종류({@code PAPER}/{@code DYN_PAPER}) 차단</li>
 * </ol>
 */
@DisplayName("FD02 1차 — 실자금 Append-only 자금 변동 원장")
class CapitalLedgerServiceTest extends IntegrationTestBase {

    @Autowired private CapitalLedgerService capitalLedgerService;
    @Autowired private SessionBalanceUpdater liveBalanceUpdater;
    @Autowired private DynamicSessionBalanceUpdater dynamicBalanceUpdater;
    @Autowired private CapitalReservationService reservationService;
    @Autowired private PoolLossGuard poolLossGuard;
    @Autowired private CapitalPoolLimits limits;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private DynamicSellSettlementRepository settlementRepo;
    @Autowired private PlatformTransactionManager txManager;
    @Autowired private JdbcTemplate jdbc;

    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();
    private final List<String> settlementRefs = new ArrayList<>();
    private BigDecimal savedCalendarCap;

    @BeforeEach
    void setUp() {
        savedCalendarCap = poolLossGuard.getCalendarMonthLossCapKrw();
        poolLossGuard.setCalendarMonthLossCapKrw(BigDecimal.ZERO);
        cleanStageAndLedger();
    }

    @AfterEach
    void tearDown() {
        poolLossGuard.setCalendarMonthLossCapKrw(savedCalendarCap);
        cleanStageAndLedger();
        for (String ref : settlementRefs) {
            settlementRepo.findById(ref).ifPresent(settlementRepo::delete);
        }
        for (Long id : liveIds) {
            jdbc.update("DELETE FROM capital_ledger_event WHERE session_kind = 'LIVE' AND session_id = ?", id);
            liveRepo.findById(id).ifPresent(liveRepo::delete);
        }
        for (Long id : dynIds) {
            jdbc.update("DELETE FROM capital_ledger_event WHERE session_kind = 'DYNAMIC' AND session_id = ?", id);
            dynamicRepo.findById(id).ifPresent(dynamicRepo::delete);
        }
        settlementRefs.clear();
        liveIds.clear();
        dynIds.clear();
    }

    private void cleanStageAndLedger() {
        jdbc.update("DELETE FROM pool_equity_snapshot WHERE stage = ?", limits.getStage());
        jdbc.update("DELETE FROM capital_stage_baseline WHERE stage = ?", limits.getStage());
    }

    private Long createLiveSession(String sessionType, String availableKrw) {
        LiveTradingSessionEntity s = liveRepo.save(LiveTradingSessionEntity.builder()
                .strategyType("DAILY_SMA20")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .initialCapital(new BigDecimal("100000.00"))
                .availableKrw(new BigDecimal(availableKrw))
                .totalAssetKrw(new BigDecimal("100000.00"))
                .stopLossPct(new BigDecimal("5.0"))
                .investRatio(new BigDecimal("0.8"))
                .sessionType(sessionType)
                .status("RUNNING")
                .build());
        liveIds.add(s.getId());
        return s.getId();
    }

    private Long createDynamicSession(String tradingMode, String availableKrw, String totalAssetKrw) {
        DynamicSessionEntity s = dynamicRepo.save(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2")
                .timeframe("H1")
                .initialCapital(new BigDecimal("100000.00"))
                .availableKrw(new BigDecimal(availableKrw))
                .totalAssetKrw(new BigDecimal(totalAssetKrw))
                .stopLossPct(new BigDecimal("5.0"))
                .investRatio(new BigDecimal("0.8"))
                .maxCandidateSize(30)
                .targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.30"))
                .maxSpreadPct(new BigDecimal("0.50"))
                .watchlistRefreshMin(60)
                .tradingMode(tradingMode)
                .status("RUNNING")
                .build());
        dynIds.add(s.getId());
        return s.getId();
    }

    private record LedgerRow(
            String sessionKind,
            long sessionId,
            String eventType,
            BigDecimal deltaAvailableKrw,
            BigDecimal deltaTotalAssetKrw,
            BigDecimal availableBeforeKrw,
            BigDecimal availableAfterKrw,
            Long orderId,
            Long positionId,
            String settlementOrderRef,
            String source,
            String txMode
    ) {}

    private List<LedgerRow> ledgerRows(String kind, Long sessionId) {
        return jdbc.query(
                "SELECT session_kind, session_id, event_type, delta_available_krw, delta_total_asset_krw, "
                        + "available_before_krw, available_after_krw, order_id, position_id, settlement_order_ref, source, tx_mode "
                        + "FROM capital_ledger_event "
                        + "WHERE session_kind = ? AND session_id = ? ORDER BY id ASC",
                (rs, rowNum) -> new LedgerRow(
                        rs.getString(1),
                        rs.getLong(2),
                        rs.getString(3),
                        rs.getBigDecimal(4),
                        rs.getBigDecimal(5),
                        rs.getBigDecimal(6),
                        rs.getBigDecimal(7),
                        rs.getObject(8) == null ? null : ((Number) rs.getObject(8)).longValue(),
                        rs.getObject(9) == null ? null : ((Number) rs.getObject(9)).longValue(),
                        rs.getString(10),
                        rs.getString(11),
                        rs.getString(12)
                ),
                kind, sessionId);
    }

    @Test
    @DisplayName("LIVE REAL apply 변동은 기록하고 0 변동·LIVE PAPER는 생략하며 ThreadLocal 컨텍스트를 누수 없이 복원한다")
    void liveApplyRecordsDeltaAndSkipsZeroDeltaAndPaperSession() {
        Long realId = createLiveSession("REAL", "10000.00");
        Long paperId = createLiveSession("PAPER", "10000.00");

        CapitalLedgerService.runWithContext(
                CapitalLedgerService.LedgerContext.withOrderAndPosition(
                        CapitalLedgerService.EVENT_RESERVE_RELEASE, 701L, 801L, "Test.liveRelease"),
                () -> liveBalanceUpdater.apply(realId,
                        s -> s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("5000.00"))))
        );
        assertThat(CapitalLedgerService.currentContext()).isNull();

        // 가용 KRW 변화 없는 메타 갱신(상태/MDD 고점) -> 원장 기록 0건 추가
        liveBalanceUpdater.apply(realId, s -> s.setMddPeakCapital(new BigDecimal("120000.00")));

        // PAPER 호환 세션 잔고 변경 -> 원장 기록 0건
        liveBalanceUpdater.apply(paperId,
                s -> s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("3000.00"))));

        List<LedgerRow> realRows = ledgerRows("LIVE", realId);
        assertThat(realRows).hasSize(1);
        LedgerRow row = realRows.get(0);
        assertThat(row.eventType()).isEqualTo(CapitalLedgerService.EVENT_RESERVE_RELEASE);
        assertThat(row.deltaAvailableKrw()).isEqualByComparingTo("5000.00");
        assertThat(row.deltaTotalAssetKrw()).isNull();
        assertThat(row.availableBeforeKrw()).isEqualByComparingTo("10000.00");
        assertThat(row.availableAfterKrw()).isEqualByComparingTo("15000.00");
        assertThat(row.orderId()).isEqualTo(701L);
        assertThat(row.positionId()).isEqualTo(801L);
        assertThat(row.source()).isEqualTo("Test.liveRelease");
        assertThat(row.txMode()).isEqualTo(CapitalLedgerService.TX_MODE_REQUIRES_NEW);

        assertThat(ledgerRows("LIVE", paperId)).isEmpty();
    }

    @Test
    @DisplayName("LIVE applyWithin 은 바깥 트랜잭션 롤백 시 원장도 함께 롤백(유령 0건), 커밋 시 동시 보존한다")
    void liveApplyWithinRollsBackLedgerWithOuterTransactionAndCommitsTogether() {
        Long realId = createLiveSession("REAL", "20000.00");
        TransactionTemplate tx = new TransactionTemplate(txManager);

        // 1) 롤백 경로 -> 잔고·원장 모두 롤백
        assertThatThrownBy(() -> tx.executeWithoutResult(status -> {
            CapitalLedgerService.runWithContext(
                    CapitalLedgerService.LedgerContext.withOrderAndPosition(
                            CapitalLedgerService.EVENT_SELL_CREDIT, 901L, 902L, "Test.rollbackSell"),
                    () -> liveBalanceUpdater.applyWithin(realId, s -> {
                        s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("12345.67")));
                        s.setTotalAssetKrw(s.getTotalAssetKrw().add(new BigDecimal("12345.67")));
                    })
            );
            throw new IllegalStateException("의도적 바깥 롤백");
        })).isInstanceOf(IllegalStateException.class);

        assertThat(CapitalLedgerService.currentContext()).isNull();
        assertThat(liveRepo.findById(realId).orElseThrow().getAvailableKrw()).isEqualByComparingTo("20000.00");
        assertThat(ledgerRows("LIVE", realId)).isEmpty();

        // 2) 정상 커밋 경로 -> 잔고·총자산 차분 모두 WITHIN 모드로 기록
        tx.executeWithoutResult(status -> CapitalLedgerService.runWithContext(
                CapitalLedgerService.LedgerContext.withOrderAndPosition(
                        CapitalLedgerService.EVENT_SELL_CREDIT, 901L, 902L, "Test.commitSell"),
                () -> liveBalanceUpdater.applyWithin(realId, s -> {
                    s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("12345.67")));
                    s.setTotalAssetKrw(s.getTotalAssetKrw().add(new BigDecimal("2345.67")));
                })
        ));

        List<LedgerRow> rows = ledgerRows("LIVE", realId);
        assertThat(rows).hasSize(1);
        LedgerRow row = rows.get(0);
        assertThat(row.eventType()).isEqualTo(CapitalLedgerService.EVENT_SELL_CREDIT);
        assertThat(row.deltaAvailableKrw()).isEqualByComparingTo("12345.67");
        assertThat(row.deltaTotalAssetKrw()).isEqualByComparingTo("2345.67");
        assertThat(row.availableAfterKrw()).isEqualByComparingTo("32345.67");
        assertThat(row.txMode()).isEqualTo(CapitalLedgerService.TX_MODE_WITHIN);
    }

    @Test
    @DisplayName("DYNAMIC applySettlementOnce 는 멱등 정산 1회만 원장을 기록하고 중복·DYN_PAPER는 차단한다")
    void dynamicSettlementOnceRecordsExactlyOnceAndBlocksDuplicateAndSkipsPaper() {
        Long realId = createDynamicSession("REAL", "10000.00", "20000.00");
        Long paperId = createDynamicSession("PAPER", "10000.00", "20000.00");

        String refReal = "fd02-ref-real-" + UUID.randomUUID();
        settlementRefs.add(refReal);
        DynamicSellSettlementEntity settlement = DynamicSellSettlementEntity.builder()
                .orderRef(refReal)
                .positionId(5501L)
                .sessionId(realId)
                .sessionKind("DYNAMIC")
                .soldQty(new BigDecimal("1.00000000"))
                .netProceeds(new BigDecimal("10500.00"))
                .realizedPnl(new BigDecimal("500.00"))
                .settledAt(Instant.now())
                .build();

        boolean first = CapitalLedgerService.callWithContext(
                CapitalLedgerService.LedgerContext.withOrder(
                        CapitalLedgerService.EVENT_SELL_CREDIT, 6601L, "DynamicTradingService.finalizeDynamicSell"),
                () -> dynamicBalanceUpdater.applySettlementOnce(settlement, s -> {
                    BigDecimal next = s.getAvailableKrw().add(new BigDecimal("10500.00"));
                    s.setAvailableKrw(next);
                    s.setTotalAssetKrw(next);
                })
        );
        boolean duplicate = CapitalLedgerService.callWithContext(
                CapitalLedgerService.LedgerContext.withOrder(
                        CapitalLedgerService.EVENT_SELL_CREDIT, 6601L, "DynamicTradingService.finalizeDynamicSell"),
                () -> dynamicBalanceUpdater.applySettlementOnce(settlement, s -> {
                    BigDecimal next = s.getAvailableKrw().add(new BigDecimal("10500.00"));
                    s.setAvailableKrw(next);
                    s.setTotalAssetKrw(next);
                })
        );

        assertThat(first).isTrue();
        assertThat(duplicate).isFalse();

        List<LedgerRow> realRows = ledgerRows("DYNAMIC", realId);
        assertThat(realRows).hasSize(1);
        LedgerRow r = realRows.get(0);
        assertThat(r.eventType()).isEqualTo(CapitalLedgerService.EVENT_SELL_CREDIT);
        assertThat(r.deltaAvailableKrw()).isEqualByComparingTo("10500.00");
        assertThat(r.deltaTotalAssetKrw()).isEqualByComparingTo("500.00");
        assertThat(r.orderId()).isEqualTo(6601L);
        assertThat(r.positionId()).isEqualTo(5501L);
        assertThat(r.settlementOrderRef()).isEqualTo(refReal);
        assertThat(r.txMode()).isEqualTo(CapitalLedgerService.TX_MODE_REQUIRES_NEW);

        // DYN_PAPER 는 apply·applySettlementOnce 모두 원장 기록 0건
        dynamicBalanceUpdater.apply(paperId, s -> s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("1000.00"))));
        String refPaper = "fd02-ref-paper-" + UUID.randomUUID();
        settlementRefs.add(refPaper);
        DynamicSellSettlementEntity paperSettlement = DynamicSellSettlementEntity.builder()
                .orderRef(refPaper)
                .positionId(5502L)
                .sessionId(paperId)
                .sessionKind("DYN_PAPER")
                .soldQty(new BigDecimal("1.00000000"))
                .netProceeds(new BigDecimal("5000.00"))
                .realizedPnl(BigDecimal.ZERO)
                .settledAt(Instant.now())
                .build();
        dynamicBalanceUpdater.applySettlementOnce(paperSettlement,
                s -> s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("5000.00"))));
        assertThat(ledgerRows("DYNAMIC", paperId)).isEmpty();
    }

    @Test
    @DisplayName("DYNAMIC RECONCILE 절대값 대입은 실제 전후 차분만 기록하고 조건 미충족 재호출은 생략한다")
    void dynamicReconcileAbsoluteAssignmentRecordsExactDeltaAndSkipsNoOp() {
        Long realId = createDynamicSession("REAL", "7000.00", "10000.00");

        Runnable reconcileCall = () -> CapitalLedgerService.runWithContext(
                CapitalLedgerService.LedgerContext.of(
                        CapitalLedgerService.EVENT_RECONCILE,
                        "DynamicTradingService.reconcileDynamicSessionBalance"),
                () -> dynamicBalanceUpdater.apply(realId, s -> {
                    if (s.getAvailableKrw().compareTo(s.getTotalAssetKrw()) >= 0) return;
                    s.setAvailableKrw(s.getTotalAssetKrw());
                })
        );

        reconcileCall.run();
        reconcileCall.run(); // 이미 available == total 이므로 no-op

        List<LedgerRow> rows = ledgerRows("DYNAMIC", realId);
        assertThat(rows).hasSize(1);
        assertThat(rows.get(0).eventType()).isEqualTo(CapitalLedgerService.EVENT_RECONCILE);
        assertThat(rows.get(0).deltaAvailableKrw()).isEqualByComparingTo("3000.00");
        assertThat(rows.get(0).availableAfterKrw()).isEqualByComparingTo("10000.00");
    }

    @Test
    @DisplayName("CapitalReservationService 예약·해제는 원장에 기록되고 롤백 시 함께 되돌려진다")
    void capitalReservationReserveReleaseAndRollbackAtomicity() {
        Long liveId = createLiveSession("REAL", "50000.00");
        Long dynId = createDynamicSession("REAL", "50000.00", "50000.00");
        TransactionTemplate tx = new TransactionTemplate(txManager);

        // 1) LIVE 예약 커밋 -> RESERVE (-10,000)
        CapitalReservationService.Decision liveApproved = tx.execute(st ->
                reservationService.reserveForBuy("LIVE", liveId, new BigDecimal("10000.00"), 8801L));
        assertThat(liveApproved).isNotNull();
        assertThat(liveApproved.approved()).as(liveApproved.message()).isTrue();

        // 2) LIVE 같은 트랜잭션 예약 해제 커밋 -> RESERVE_RELEASE (+10,000)
        tx.executeWithoutResult(st ->
                reservationService.releaseWithinTransaction("LIVE", liveId, new BigDecimal("10000.00"), 8801L));

        // 3) DYNAMIC 예약 후 바깥 롤백 -> 잔액·원장 모두 변화 없음
        assertThatThrownBy(() -> tx.executeWithoutResult(st -> {
            CapitalReservationService.Decision dynApproved =
                    reservationService.reserveForBuy("DYNAMIC", dynId, new BigDecimal("10000.00"), 8802L);
            assertThat(dynApproved.approved()).as(dynApproved.message()).isTrue();
            throw new IllegalStateException("예약 후 의도적 롤백");
        })).isInstanceOf(IllegalStateException.class);

        List<LedgerRow> liveRows = ledgerRows("LIVE", liveId);
        assertThat(liveRows).hasSize(2);
        assertThat(liveRows.get(0).eventType()).isEqualTo(CapitalLedgerService.EVENT_RESERVE);
        assertThat(liveRows.get(0).deltaAvailableKrw()).isEqualByComparingTo("-10000.00");
        assertThat(liveRows.get(0).positionId()).isEqualTo(8801L);
        assertThat(liveRows.get(0).txMode()).isEqualTo(CapitalLedgerService.TX_MODE_WITHIN);

        assertThat(liveRows.get(1).eventType()).isEqualTo(CapitalLedgerService.EVENT_RESERVE_RELEASE);
        assertThat(liveRows.get(1).deltaAvailableKrw()).isEqualByComparingTo("10000.00");
        assertThat(liveRows.get(1).positionId()).isEqualTo(8801L);

        assertThat(dynamicRepo.findById(dynId).orElseThrow().getAvailableKrw()).isEqualByComparingTo("50000.00");
        assertThat(ledgerRows("DYNAMIC", dynId)).isEmpty();
    }

    @Test
    @DisplayName("PHANTOM_SELL_CREDIT 분리 기록 및 PAPER/DYN_PAPER 비대상 종류 원천 차단")
    void phantomSellCreditSeparatedAndNonRealKindsIgnored() {
        Long liveId = createLiveSession("REAL", "10000.00");
        CapitalLedgerService.runWithContext(
                CapitalLedgerService.LedgerContext.withPosition(
                        CapitalLedgerService.EVENT_PHANTOM_SELL_CREDIT, 9901L, "LiveTradingService.reconcilePhantomPosition"),
                () -> liveBalanceUpdater.apply(liveId, s -> s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("4321.00"))))
        );

        boolean paperWritten = capitalLedgerService.recordIfChanged(
                "PAPER", 550L, BigDecimal.ZERO, new BigDecimal("1000"), null, null,
                CapitalLedgerService.TX_MODE_WITHIN,
                CapitalLedgerService.LedgerContext.of(CapitalLedgerService.EVENT_OTHER, "Test.paper"));
        boolean dynPaperWritten = capitalLedgerService.recordIfChanged(
                "DYN_PAPER", 550L, BigDecimal.ZERO, new BigDecimal("1000"), null, null,
                CapitalLedgerService.TX_MODE_WITHIN,
                CapitalLedgerService.LedgerContext.of(CapitalLedgerService.EVENT_OTHER, "Test.dynPaper"));

        assertThat(paperWritten).isFalse();
        assertThat(dynPaperWritten).isFalse();

        List<LedgerRow> rows = ledgerRows("LIVE", liveId);
        assertThat(rows).hasSize(1);
        assertThat(rows.get(0).eventType()).isEqualTo(CapitalLedgerService.EVENT_PHANTOM_SELL_CREDIT);
        assertThat(rows.get(0).deltaAvailableKrw()).isEqualByComparingTo("4321.00");
    }

    @Test
    @DisplayName("단건 원장 조회 API: 요약(체인 정합성·preLedgerDeltaKrw=null), id DESC 커서, eventType 필터 및 NO_EVENTS 확인")
    void querySessionLedgerReturnsSummaryChainConsistencyAndCursorPagination() throws Exception {
        Long emptyId = createLiveSession("REAL", "30000.00");
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/{id}", emptyId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.summary.coverage").value(CapitalLedgerService.COVERAGE_NO_EVENTS))
                .andExpect(jsonPath("$.data.summary.totalEventCount").value(0))
                .andExpect(jsonPath("$.data.summary.currentAvailableKrw").value(30000.0))
                .andExpect(jsonPath("$.data.summary.openingAvailableKrw").value(nullValue()))
                .andExpect(jsonPath("$.data.summary.preLedgerDeltaKrw").value(nullValue()))
                .andExpect(jsonPath("$.data.count").value(0))
                .andExpect(jsonPath("$.data.hasMore").value(false));

        Long liveId = createLiveSession("REAL", "50000.00");
        CapitalLedgerService.runWithContext(
                CapitalLedgerService.LedgerContext.withPosition(
                        CapitalLedgerService.EVENT_RESERVE, 1001L, "Test.step1"),
                () -> liveBalanceUpdater.apply(liveId, s -> s.setAvailableKrw(s.getAvailableKrw().subtract(new BigDecimal("10000.00"))))
        );
        CapitalLedgerService.runWithContext(
                CapitalLedgerService.LedgerContext.withOrderAndPosition(
                        CapitalLedgerService.EVENT_BUY_REFUND, 2001L, 1001L, "Test.step2"),
                () -> liveBalanceUpdater.apply(liveId, s -> s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("500.00"))))
        );
        CapitalLedgerService.runWithContext(
                CapitalLedgerService.LedgerContext.withOrderAndPosition(
                        CapitalLedgerService.EVENT_SELL_CREDIT, 2002L, 1001L, "Test.step3"),
                () -> liveBalanceUpdater.apply(liveId, s -> s.setAvailableKrw(s.getAvailableKrw().add(new BigDecimal("11200.00"))))
        );

        // 1페이지 (limit=2) -> 최신 2건(SELL_CREDIT, BUY_REFUND), 요약은 전체 3건 기준
        CapitalLedgerService.SessionLedgerResponse page1 = capitalLedgerService.querySessionLedger(
                SessionEquitySnapshotService.SessionKind.LIVE, liveId, null, null, 2);
        assertThat(page1.summary().coverage()).isEqualTo(CapitalLedgerService.COVERAGE_SINCE_LEDGER_START);
        assertThat(page1.summary().totalEventCount()).isEqualTo(3L);
        assertThat(page1.summary().openingAvailableKrw()).isEqualByComparingTo("50000.00");
        assertThat(page1.summary().recordedDeltaSumKrw()).isEqualByComparingTo("1700.00");
        assertThat(page1.summary().latestAvailableAfterKrw()).isEqualByComparingTo("51700.00");
        assertThat(page1.summary().currentAvailableKrw()).isEqualByComparingTo("51700.00");
        assertThat(page1.summary().chainConsistent()).isTrue();
        assertThat(page1.summary().currentMatchesLatest()).isTrue();
        assertThat(page1.summary().preLedgerDeltaKrw()).isNull();
        assertThat(page1.count()).isEqualTo(2);
        assertThat(page1.hasMore()).isTrue();
        assertThat(page1.nextBeforeId()).isNotNull();
        assertThat(page1.items().get(0).eventType()).isEqualTo(CapitalLedgerService.EVENT_SELL_CREDIT);
        assertThat(page1.items().get(1).eventType()).isEqualTo(CapitalLedgerService.EVENT_BUY_REFUND);

        // 2페이지 (beforeId 커서) -> 나머지 1건(RESERVE)
        CapitalLedgerService.SessionLedgerResponse page2 = capitalLedgerService.querySessionLedger(
                SessionEquitySnapshotService.SessionKind.LIVE, liveId, null, page1.nextBeforeId(), 2);
        assertThat(page2.count()).isEqualTo(1);
        assertThat(page2.hasMore()).isFalse();
        assertThat(page2.nextBeforeId()).isNull();
        assertThat(page2.items().get(0).eventType()).isEqualTo(CapitalLedgerService.EVENT_RESERVE);

        // REST API + eventType 필터 (요약은 여전히 전체 3건 기준, items만 필터됨)
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/{id}", liveId)
                        .param("eventType", "BUY_REFUND"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.summary.totalEventCount").value(3))
                .andExpect(jsonPath("$.data.summary.chainConsistent").value(true))
                .andExpect(jsonPath("$.data.summary.currentMatchesLatest").value(true))
                .andExpect(jsonPath("$.data.summary.preLedgerDeltaKrw").value(nullValue()))
                .andExpect(jsonPath("$.data.count").value(1))
                .andExpect(jsonPath("$.data.items[0].eventType").value("BUY_REFUND"));
    }

    @Test
    @DisplayName("단건 원장 조회 API 보호·거절 규칙: 보호 PAPER #522..587=403, 일반 PAPER/DYN_PAPER/비REAL/잘못된인자=400, 미존재=404")
    void querySessionLedgerEnforcesAuthGuards403Protected400PaperAnd404Missing() throws Exception {
        Long livePaperId = createLiveSession("PAPER", "10000.00");
        Long dynPaperId = createDynamicSession("PAPER", "10000.00", "10000.00");
        Long liveRealId = createLiveSession("REAL", "10000.00");

        // 보호 66세션 -> 403 FORBIDDEN (FD03 스냅숏 API와 동일 계약)
        for (long id : List.of(522L, 550L, 587L)) {
            mockMvc.perform(get("/api/v1/trading/capital-ledger/PAPER/{id}", id))
                    .andExpect(status().isForbidden())
                    .andExpect(jsonPath("$.success").value(false))
                    .andExpect(jsonPath("$.error.code").value("FORBIDDEN"));
        }

        // 비보호 PAPER / DYN_PAPER / 비REAL 세션 / 잘못된 인자 -> 400
        mockMvc.perform(get("/api/v1/trading/capital-ledger/PAPER/100"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/capital-ledger/DYN_PAPER/550"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/{id}", livePaperId))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/capital-ledger/DYNAMIC/{id}", dynPaperId))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/{id}", liveRealId).param("limit", "0"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/{id}", liveRealId).param("limit", "501"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/{id}", liveRealId).param("beforeId", "0"))
                .andExpect(status().isBadRequest());
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/{id}", liveRealId).param("eventType", "INVALID_TYPE"))
                .andExpect(status().isBadRequest());

        // 미존재 실자금 세션 -> 404 NOT_FOUND
        mockMvc.perform(get("/api/v1/trading/capital-ledger/LIVE/999999999"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
        mockMvc.perform(get("/api/v1/trading/capital-ledger/DYNAMIC/999999999"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"));
    }
}
