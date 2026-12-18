package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.OrderRequest;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.dto.OrderResponse;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.AopTestUtils;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD01 실자금 신규 진입 일시중지 및 달력월(KST) 손실 한도 가드 통합 검증 (2026-12-15).
 *
 * <p>검증 항목:
 * <ol>
 *   <li>수동 일시중지 ON 시 LIVE·DYNAMIC {@code reserveForBuy} 모두 {@code ENTRY_PAUSED}로 거절(잔액 불변),
 *       기존 보유 포지션의 매도(청산)는 정상 제출되며 재개 후 즉시 승인 복귀</li>
 *   <li>달력월(KST) 손실 한도 도달(실제 월초 스냅숏 기준) 시 LIVE 롤백에도 {@code REQUIRES_NEW}로
 *       {@code entry_pause_state(paused=TRUE, source=CALENDAR_MONTH_LOSS)} 영속 보존 및 월 경계 유지</li>
 *   <li>같은 달 내 수동 재개 시 {@code suppressed_month_kst}로 재잠금 억제, 다음 달 자동 감시 복구</li>
 *   <li>월초 스냅숏 공백 대체({@code substitute=true}) 시 이번 매수만 일시 거절(영구 일시중지 미기록)</li>
 *   <li>{@code recordSnapshotAt} 1분 보조 경로에서도 매수 시도 없이 달력월 한도 도달 시 영구 일시중지 선제 기록</li>
 *   <li>{@code GET/POST /api/v1/trading/entry-pause}, {@code POST /api/v1/trading/entry-pause/resume} REST 계약(200/400)</li>
 * </ol>
 */
@DisplayName("FD01 — 실자금 신규 진입 일시중지 · 달력월(KST) 손실 한도 · REST API")
class EntryPauseGuardTest extends IntegrationTestBase {

    @Autowired private EntryPauseService entryPauseService;
    @Autowired private CapitalReservationService reservationService;
    @Autowired private PoolLossGuard poolLossGuard;
    @Autowired private OrderExecutionEngine orderExecutionEngine;
    @Autowired private MarkPriceBook markPriceBook;
    @Autowired private CapitalPoolLimits limits;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private PositionRepository positionRepo;
    @Autowired private OrderRepository orderRepo;
    @Autowired private PlatformTransactionManager txManager;
    @Autowired private JdbcTemplate jdbc;

    @MockBean private UpbitOrderClient upbitOrderClient;

    private BigDecimal savedCalendarCap;
    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();

    @BeforeEach
    void setUp() {
        savedCalendarCap = poolLossGuard.getCalendarMonthLossCapKrw();
        poolLossGuard.setCalendarMonthLossCapKrw(BigDecimal.ZERO);
        entryPauseService.resetForTest();
        cleanStageData();
    }

    @AfterEach
    void tearDown() {
        poolLossGuard.setCalendarMonthLossCapKrw(savedCalendarCap);
        entryPauseService.resetForTest();
        markPriceBook.remove("KRW-FD01A");
        cleanStageData();
        for (Long id : liveIds) {
            orderRepo.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", id).forEach(orderRepo::delete);
            positionRepo.findBySessionKindAndSessionId("LIVE", id).forEach(positionRepo::delete);
            liveRepo.findById(id).ifPresent(liveRepo::delete);
        }
        for (Long id : dynIds) {
            orderRepo.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id).forEach(orderRepo::delete);
            positionRepo.findBySessionKindAndSessionId("DYNAMIC", id).forEach(positionRepo::delete);
            dynamicRepo.findById(id).ifPresent(dynamicRepo::delete);
        }
        liveIds.clear();
        dynIds.clear();
    }

    private void cleanStageData() {
        jdbc.update("DELETE FROM pool_equity_snapshot WHERE stage = ?", limits.getStage());
        jdbc.update("DELETE FROM capital_stage_baseline WHERE stage = ?", limits.getStage());
    }

    private Long createLiveSession(String coin) {
        LiveTradingSessionEntity s = liveRepo.save(LiveTradingSessionEntity.builder()
                .strategyType("DAILY_SMA20")
                .coinPair(coin)
                .timeframe("H1")
                .initialCapital(new BigDecimal("100000"))
                .availableKrw(new BigDecimal("100000"))
                .totalAssetKrw(new BigDecimal("100000"))
                .stopLossPct(new BigDecimal("5.0"))
                .investRatio(new BigDecimal("0.8"))
                .status("RUNNING")
                .build());
        liveIds.add(s.getId());
        return s.getId();
    }

    private Long createDynamicRealSession() {
        DynamicSessionEntity s = dynamicRepo.save(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2")
                .timeframe("H1")
                .initialCapital(new BigDecimal("100000"))
                .availableKrw(new BigDecimal("100000"))
                .totalAssetKrw(new BigDecimal("100000"))
                .stopLossPct(new BigDecimal("5.0"))
                .investRatio(new BigDecimal("0.8"))
                .maxCandidateSize(30)
                .targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.30"))
                .maxSpreadPct(new BigDecimal("0.50"))
                .watchlistRefreshMin(60)
                .tradingMode("REAL")
                .status("RUNNING")
                .build());
        dynIds.add(s.getId());
        return s.getId();
    }

    private <T> T inTx(java.util.function.Supplier<T> supplier) {
        return new TransactionTemplate(txManager).execute(st -> supplier.get());
    }

    private void recordRealizedLossPosition(Long liveId, String coin, Instant openedAt, BigDecimal buyCostKrw, BigDecimal sellProceedsKrw) {
        PositionEntity pos = positionRepo.save(PositionEntity.builder()
                .coinPair(coin).side("BUY")
                .entryPrice(new BigDecimal("1000")).avgPrice(new BigDecimal("1000"))
                .size(BigDecimal.ZERO).investedKrw(buyCostKrw).entryAllocationKrw(buyCostKrw)
                .status("CLOSED").sessionKind("LIVE").sessionId(liveId)
                .openedAt(openedAt).closedAt(openedAt.plusSeconds(60)).build());
        orderRepo.save(OrderEntity.builder()
                .coinPair(coin).side("BUY").orderType("MARKET")
                .quantity(buyCostKrw).filledQuantity(new BigDecimal("10"))
                .appliedExecutedFunds(buyCostKrw).appliedPaidFee(BigDecimal.ZERO)
                .state("FILLED").sessionKind("LIVE").sessionId(liveId).positionId(pos.getId())
                .clientOrderId("fd01-b-" + UUID.randomUUID()).createdAt(openedAt).build());
        orderRepo.save(OrderEntity.builder()
                .coinPair(coin).side("SELL").orderType("MARKET")
                .quantity(new BigDecimal("10")).filledQuantity(new BigDecimal("10"))
                .appliedExecutedFunds(sellProceedsKrw).appliedPaidFee(BigDecimal.ZERO)
                .state("FILLED").sessionKind("LIVE").sessionId(liveId).positionId(pos.getId())
                .clientOrderId("fd01-s-" + UUID.randomUUID()).createdAt(openedAt.plusSeconds(60)).build());
    }

    private void insertBaseline(Instant startedAt) {
        jdbc.update("INSERT INTO capital_stage_baseline (stage, started_at, total_cap_krw) VALUES (?, ?, ?)",
                limits.getStage(), Timestamp.from(startedAt), limits.getTotalCapKrw());
    }

    private void insertSnapshot(Instant takenAt, BigDecimal netChangeKrw) {
        jdbc.update("INSERT INTO pool_equity_snapshot (stage, taken_at, cash_flow_krw, holdings_krw, net_change_krw) "
                        + "VALUES (?, ?, ?, 0, ?)",
                limits.getStage(), Timestamp.from(takenAt), netChangeKrw, netChangeKrw);
    }

    @Test
    @DisplayName("수동 일시중지 ON 시 LIVE·DYNAMIC 신규 매수는 거절되고 기존 보유 청산 매도는 정상 통과하며 재개 후 복귀한다")
    void manualPauseBlocksLiveAndDynamicBuyButPreservesExitAndResumes() {
        Long liveId = createLiveSession("KRW-FD01A");
        Long dynId = createDynamicRealSession();

        // 일시중지 ON
        EntryPauseService.Status paused = entryPauseService.pauseManual("변동성 급등으로 신규 매수 중단", "admin");
        assertThat(paused.paused()).isTrue();
        assertThat(paused.source()).isEqualTo(EntryPauseService.SOURCE_MANUAL);
        assertThat(paused.updatedBy()).isEqualTo("admin");
        assertThat(entryPauseService.preCheckBlockReason()).contains("운영자 신규 진입 일시중지");

        // LIVE 신규 매수 거절 + 잔액 불변
        BigDecimal liveBefore = liveRepo.findById(liveId).orElseThrow().getAvailableKrw();
        CapitalReservationService.Decision liveDecision = inTx(() ->
                reservationService.reserveForBuy("LIVE", liveId, new BigDecimal("10000"), null));
        assertThat(liveDecision.approved()).isFalse();
        assertThat(liveDecision.code()).isEqualTo(EntryPauseService.CODE_ENTRY_PAUSED);
        assertThat(liveRepo.findById(liveId).orElseThrow().getAvailableKrw()).isEqualByComparingTo(liveBefore);

        // DYNAMIC REAL 신규 매수 거절 + 잔액 불변
        BigDecimal dynBefore = dynamicRepo.findById(dynId).orElseThrow().getAvailableKrw();
        CapitalReservationService.Decision dynDecision = inTx(() ->
                reservationService.reserveForBuy("DYNAMIC", dynId, new BigDecimal("10000"), null));
        assertThat(dynDecision.approved()).isFalse();
        assertThat(dynDecision.code()).isEqualTo(EntryPauseService.CODE_ENTRY_PAUSED);
        assertThat(dynamicRepo.findById(dynId).orElseThrow().getAvailableKrw()).isEqualByComparingTo(dynBefore);

        // 기존 보유 포지션 청산 SELL은 일시중지 중에도 막히지 않는다
        PositionEntity openPos = positionRepo.save(PositionEntity.builder()
                .coinPair("KRW-FD01A").side("BUY")
                .entryPrice(new BigDecimal("1000")).avgPrice(new BigDecimal("1000"))
                .size(new BigDecimal("10")).investedKrw(new BigDecimal("10000")).entryAllocationKrw(new BigDecimal("10000"))
                .status("OPEN").sessionKind("LIVE").sessionId(liveId)
                .openedAt(Instant.now()).build());
        // PositionLimitGuard가 정상 평가할 수 있도록 반영값이 기록된 체결 매수 주문을 연결한다
        orderRepo.save(OrderEntity.builder()
                .coinPair("KRW-FD01A").side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("10000")).filledQuantity(new BigDecimal("10"))
                .appliedExecutedFunds(new BigDecimal("10000")).appliedPaidFee(BigDecimal.ZERO)
                .state("FILLED").sessionKind("LIVE").sessionId(liveId).positionId(openPos.getId())
                .clientOrderId("fd01-open-b-" + UUID.randomUUID()).createdAt(Instant.now()).build());
        OrderResponse sellResp = new OrderResponse();
        sellResp.setUuid("fd01-sell-" + UUID.randomUUID());
        sellResp.setSide("ask");
        sellResp.setOrdType("market");
        sellResp.setState("wait");
        sellResp.setMarket("KRW-FD01A");
        sellResp.setVolume(new BigDecimal("10"));
        sellResp.setExecutedVolume(BigDecimal.ZERO);
        Mockito.when(upbitOrderClient.createOrder(Mockito.eq("KRW-FD01A"), Mockito.anyString(), Mockito.any(),
                        Mockito.any(), Mockito.anyString(), Mockito.anyString()))
                .thenReturn(new UpbitOrderClient.ExchangeResult(sellResp, "{}"));

        OrderRequest sellReq = new OrderRequest();
        sellReq.setCoinPair("KRW-FD01A");
        sellReq.setSide("SELL");
        sellReq.setOrderType("MARKET");
        sellReq.setQuantity(new BigDecimal("10"));
        sellReq.setReason("일시중지 중 보호 청산");
        sellReq.setSessionId(liveId);
        sellReq.setSessionKind("LIVE");
        sellReq.setPositionId(openPos.getId());
        ((OrderExecutionEngine) AopTestUtils.getUltimateTargetObject(orderExecutionEngine)).submitOrder(sellReq);
        Mockito.verify(upbitOrderClient, Mockito.times(1)).createOrder(Mockito.eq("KRW-FD01A"), Mockito.anyString(),
                Mockito.any(), Mockito.any(), Mockito.anyString(), Mockito.anyString());

        // 수동 재개(OFF) 후 LIVE·DYNAMIC 신규 매수 즉시 승인
        markPriceBook.record("KRW-FD01A", new BigDecimal("1000"), Instant.now());
        EntryPauseService.Status resumed = entryPauseService.resume("점검 완료", "admin", Instant.now());
        assertThat(resumed.paused()).isFalse();
        assertThat(resumed.source()).isNull();
        assertThat(entryPauseService.preCheckBlockReason()).isNull();

        CapitalReservationService.Decision afterResumeLive = inTx(() ->
                reservationService.reserveForBuy("LIVE", liveId, new BigDecimal("10000"), null));
        assertThat(afterResumeLive.approved()).as(afterResumeLive.message()).isTrue();

        CapitalReservationService.Decision afterResumeDyn = inTx(() ->
                reservationService.reserveForBuy("DYNAMIC", dynId, new BigDecimal("10000"), null));
        assertThat(afterResumeDyn.approved()).as(afterResumeDyn.message()).isTrue();
    }

    @Test
    @DisplayName("달력월(KST) 손실 한도 도달 시 롤백에도 REQUIRES_NEW 영구 일시중지가 보존되고, 같은 달 재개 시 재잠금을 억제한다")
    void calendarMonthLossPersistsAcrossRollbackAndMonthBoundaryAndRespectsManualResume() {
        Long liveId = createLiveSession("KRW-FD01B");
        poolLossGuard.setCalendarMonthLossCapKrw(new BigDecimal("40000"));

        // 단계 시작: 2026-11-15 KST, 12월 1일 00:00 KST(= 2026-11-30T15:00:00Z) 직전 스냅숏 0원
        Instant stageStart = Instant.parse("2026-11-15T00:00:00Z");
        Instant decMonthStart = Instant.parse("2026-11-30T15:00:00Z");
        Instant decCheckTime = Instant.parse("2026-12-15T06:00:00Z");
        Instant janNextMonth = Instant.parse("2027-01-02T01:00:00Z");
        insertBaseline(stageStart);
        insertSnapshot(decMonthStart.minusSeconds(60), BigDecimal.ZERO);
        insertSnapshot(decCheckTime.minusSeconds(24 * 3600L + 30), new BigDecimal("-42000")); // 24h 변화 = 0 (24h 한도 회피)

        // 12월 중 -42,000원 손실 (한도 -40,000원 도달)
        recordRealizedLossPosition(liveId, "KRW-FD01B", Instant.parse("2026-12-10T00:00:00Z"),
                new BigDecimal("100000"), new BigDecimal("58000"));

        // 바깥 트랜잭션을 강제 롤백해도 REQUIRES_NEW 자동 일시중지가 DB에 남아야 한다
        CapitalReservationService.Decision breached = new TransactionTemplate(txManager).execute(st -> {
            CapitalReservationService.Decision d = poolLossGuard.checkForEntry(decCheckTime, null);
            st.setRollbackOnly();
            return d;
        });
        assertThat(breached.approved()).isFalse();
        assertThat(breached.code()).isEqualTo(PoolLossGuard.CALENDAR_MONTH_LOSS);

        EntryPauseService.Status statusAfterRollback = entryPauseService.currentStatus();
        assertThat(statusAfterRollback.paused()).isTrue();
        assertThat(statusAfterRollback.source()).isEqualTo(EntryPauseService.SOURCE_CALENDAR_MONTH_LOSS);

        // 월이 바뀌어도(2027-01 KST) 운영자 수동 해제 전까지는 계속 ENTRY_PAUSED 차단 유지
        CapitalReservationService.Decision nextMonthEntry = entryPauseService.checkForEntry("월경계 확인");
        assertThat(nextMonthEntry).isNotNull();
        assertThat(nextMonthEntry.code()).isEqualTo(EntryPauseService.CODE_ENTRY_PAUSED);

        // 12월 안에서 운영자가 수동 재개 → 같은 달(2026-12) 안에서는 자동 재잠금 억제
        entryPauseService.resume("운영자 검토 후 12월 재개", "admin", decCheckTime.plusSeconds(60));
        assertThat(entryPauseService.currentStatus().paused()).isFalse();
        assertThat(entryPauseService.isCalendarMonthSuppressed(decCheckTime.plusSeconds(120))).isTrue();
        assertThat(entryPauseService.isCalendarMonthSuppressed(janNextMonth)).isFalse();

        CapitalReservationService.Decision sameMonthCheck = inTx(() -> poolLossGuard.checkForEntry(decCheckTime.plusSeconds(120), null));
        assertThat(sameMonthCheck.approved()).as(sameMonthCheck.message()).isTrue();
        assertThat(entryPauseService.currentStatus().paused()).isFalse();

        // 보완 D 검증: 같은 달 안에 운영자가 수동 중단 후 다시 수동 재개해도 해당 달 억제 기록이 유지된다
        entryPauseService.pauseManual("점검용 임시 수동 중단", "admin");
        assertThat(entryPauseService.currentStatus().paused()).isTrue();
        entryPauseService.resume("임시 점검 종료", "admin", decCheckTime.plusSeconds(180));
        assertThat(entryPauseService.isCalendarMonthSuppressed(decCheckTime.plusSeconds(240))).isTrue();
        CapitalReservationService.Decision stillSuppressed = inTx(() -> poolLossGuard.checkForEntry(decCheckTime.plusSeconds(240), null));
        assertThat(stillSuppressed.approved()).as(stillSuppressed.message()).isTrue();

        // 실제 다음 달(2027-01 KST)로 넘어가면 억제가 자동 해제되어 새 달의 한도 위반 시 다시 자동 잠금된다
        Instant janMonthStart = Instant.parse("2026-12-31T15:00:00Z"); // 2027-01-01 00:00 KST
        insertSnapshot(janMonthStart.minusSeconds(60), new BigDecimal("-42000"));
        insertSnapshot(janNextMonth.minusSeconds(24 * 3600L + 30), new BigDecimal("-84000"));
        recordRealizedLossPosition(liveId, "KRW-FD01B", Instant.parse("2027-01-01T06:00:00Z"),
                new BigDecimal("100000"), new BigDecimal("58000")); // 1월 중 추가 -42,000원 손실
        CapitalReservationService.Decision janBreach = inTx(() -> poolLossGuard.checkForEntry(janNextMonth, null));
        assertThat(janBreach.approved()).isFalse();
        assertThat(janBreach.code()).isEqualTo(PoolLossGuard.CALENDAR_MONTH_LOSS);
        assertThat(entryPauseService.currentStatus().paused()).isTrue();
        assertThat(entryPauseService.currentStatus().source()).isEqualTo(EntryPauseService.SOURCE_CALENDAR_MONTH_LOSS);
    }

    @Test
    @DisplayName("월초 스냅숏 공백 대체(substitute=true)는 이번 매수만 일시 거절하고 영구 일시중지를 기록하지 않는다")
    void calendarMonthGapSubstituteOnlyRejectsTemporarilyWithoutPermanentPause() {
        Long liveId = createLiveSession("KRW-FD01C");
        poolLossGuard.setCalendarMonthLossCapKrw(new BigDecimal("40000"));

        Instant stageStart = Instant.parse("2026-11-15T00:00:00Z");
        Instant decCheckTime = Instant.parse("2026-12-15T06:00:00Z");
        insertBaseline(stageStart);
        // 월초(2026-11-30T15:00Z ±10분) 기록 없음, 월중 고점 +10,000원 스냅숏만 존재 → substitute=true
        insertSnapshot(Instant.parse("2026-12-05T00:00:00Z"), new BigDecimal("10000"));
        insertSnapshot(decCheckTime.minusSeconds(24 * 3600L + 30), new BigDecimal("-35000"));
        recordRealizedLossPosition(liveId, "KRW-FD01C", Instant.parse("2026-12-10T00:00:00Z"),
                new BigDecimal("100000"), new BigDecimal("65000")); // 현재 -35,000 − 대체 +10,000 = -45,000 <= -40,000

        CapitalReservationService.Decision d = inTx(() -> poolLossGuard.checkForEntry(decCheckTime, null));
        assertThat(d.approved()).isFalse();
        assertThat(d.code()).isEqualTo(PoolLossGuard.CALENDAR_MONTH_LOSS);
        assertThat(d.message()).contains("공백 대체");
        // 영구 일시중지는 기록되지 않아야 한다
        assertThat(entryPauseService.currentStatus().paused()).isFalse();
    }

    @Test
    @DisplayName("1분 스냅숏 보조 경로(recordSnapshotAt)도 매수 시도 없이 달력월 한도 도달 시 영구 일시중지를 선제 기록한다")
    void recordSnapshotAtActivatesCalendarMonthPauseProactively() {
        Long liveId = createLiveSession("KRW-FD01D");
        poolLossGuard.setCalendarMonthLossCapKrw(new BigDecimal("40000"));

        Instant stageStart = Instant.parse("2026-12-02T00:00:00Z"); // 월중 시작 → 월초 기준 0(비대체)
        Instant checkTime = Instant.parse("2026-12-31T14:55:00Z");  // KST 23:55 (자정 직전)
        insertBaseline(stageStart);
        recordRealizedLossPosition(liveId, "KRW-FD01D", Instant.parse("2026-12-20T00:00:00Z"),
                new BigDecimal("100000"), new BigDecimal("55000")); // -45,000원

        poolLossGuard.recordSnapshotAt(stageStart, checkTime);

        EntryPauseService.Status st = entryPauseService.currentStatus();
        assertThat(st.paused()).isTrue();
        assertThat(st.source()).isEqualTo(EntryPauseService.SOURCE_CALENDAR_MONTH_LOSS);
    }

    @Test
    @DisplayName("REST API GET/POST /entry-pause 및 /resume 계약과 400 사유 검증이 정상 동작한다")
    void restApiPauseAndResumeContract() throws Exception {
        mockMvc.perform(get("/api/v1/trading/entry-pause"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.paused").value(false))
                .andExpect(jsonPath("$.data.source").value(org.hamcrest.Matchers.nullValue()));

        // 공백 사유는 400 거절
        mockMvc.perform(post("/api/v1/trading/entry-pause")
                        .header("Authorization", "Bearer " + TEST_TOKEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"reason\":\"   \"}"))
                .andExpect(status().isBadRequest());

        // 정상 일시중지
        mockMvc.perform(post("/api/v1/trading/entry-pause")
                        .header("Authorization", "Bearer " + TEST_TOKEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"reason\":\"운영 점검 중 신규 진입 보류\",\"updatedBy\":\"tester\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.paused").value(true))
                .andExpect(jsonPath("$.data.source").value("MANUAL"))
                .andExpect(jsonPath("$.data.reason").value("운영 점검 중 신규 진입 보류"))
                .andExpect(jsonPath("$.data.updatedBy").value("tester"));

        // 정상 재개
        mockMvc.perform(post("/api/v1/trading/entry-pause/resume")
                        .header("Authorization", "Bearer " + TEST_TOKEN)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"reason\":\"점검 완료\",\"updatedBy\":\"tester\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.paused").value(false))
                .andExpect(jsonPath("$.data.reason").value("점검 완료"));
    }
    @Autowired private ExchangeOutageEntryHold outageHold;

    @Test
    void outageHoldBlocksLiveAndDynamicReservationsThenReleases() {
        Long live = createLiveSession("KRW-W4A");
        Long dynamic = createDynamicRealSession();
        TransactionTemplate tx = new TransactionTemplate(txManager);
        try {
            outageHold.update("DEGRADED", 1);
            assertThat(outageHold.preCheckBlockReason()).contains("시세 API");
            for (String kind : List.of("LIVE", "DYNAMIC")) {
                Long id = kind.equals("LIVE") ? live : dynamic;
                var decision = tx.execute(status -> reservationService.reserveForBuy(kind, id, new BigDecimal("10000"), null));
                assertThat(decision.code()).isEqualTo("EXCHANGE_OUTAGE_HOLD");
            }
            outageHold.update("UP", 0);
            assertThat(outageHold.preCheckBlockReason()).isNull();
            assertThat(tx.execute(status -> reservationService.reserveForBuy("LIVE", live, new BigDecimal("10000"), null)).approved()).isTrue();
        } finally { outageHold.update("UP", 0); }
    }

}
