package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.controller.LogController;
import com.cryptoautotrader.api.controller.PaperTradingController;
import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.ExecutionDriftLogEntity;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.ExecutionDriftLogRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.api.util.IndicatorSnapshot;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.dto.OrderResponse;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.dailysma.DailySmaTrendStrategy;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.AopTestUtils;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * FD13 1차 — 체결 드리프트 복구(V102 정밀도·order_id 멱등·REQUIRES_NEW 격리·DYN_PAPER 경보 배제) 및
 * 판단 사유·조회 API 기존 DB 컬럼 노출 통합 검증.
 */
@DisplayName("FD13 1차 — 체결 드리프트 복구 및 조회 API 원천 컬럼 노출")
class Fd13ExecutionDriftAndApiTest extends IntegrationTestBase {

    @Autowired private OrderSettlementService orderSettlementService;
    @Autowired private ExecutionDriftTracker driftTracker;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private LogController logController;
    @Autowired private PaperTradingController paperTradingController;

    @Autowired private ExecutionDriftLogRepository driftRepo;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private PositionRepository positionRepo;
    @Autowired private OrderRepository orderRepo;
    @Autowired private StrategyLogRepository strategyLogRepo;
    @Autowired private VirtualBalanceRepository virtualBalanceRepo;
    @Autowired private PaperPositionRepository paperPositionRepo;
    @Autowired private MarketDataCacheRepository marketDataCacheRepo;
    @Autowired private SharedUniverseService sharedUniverseService;
    @Autowired private PlatformTransactionManager txManager;
    @Autowired private JdbcTemplate jdbc;

    @MockBean private UpbitRestClient upbitRestClient;

    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();
    private final List<Long> paperSessionIds = new ArrayList<>();
    private final List<Long> strategyLogIds = new ArrayList<>();

    @BeforeEach
    void setUp() {
        driftRepo.deleteAll();
    }

    @AfterEach
    void tearDown() {
        driftRepo.deleteAll();
        for (Long id : strategyLogIds) {
            strategyLogRepo.deleteById(id);
        }
        for (Long id : paperSessionIds) {
            jdbc.update("DELETE FROM paper_trading.position WHERE session_id = ?", id);
            virtualBalanceRepo.findById(id).ifPresent(virtualBalanceRepo::delete);
        }
        for (Long id : dynIds) {
            jdbc.update("DELETE FROM dynamic_sell_settlement WHERE session_id = ?", id);
            jdbc.update("DELETE FROM capital_ledger_event WHERE session_kind = 'DYNAMIC' AND session_id = ?", id);
            jdbc.update("DELETE FROM strategy_log WHERE session_id = ? AND session_type IN ('DYNAMIC', 'DYN_PAPER')", id);
            orderRepo.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id).forEach(orderRepo::delete);
            orderRepo.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYN_PAPER", id).forEach(orderRepo::delete);
            positionRepo.findBySessionKindAndSessionId("DYNAMIC", id).forEach(positionRepo::delete);
            positionRepo.findBySessionKindAndSessionId("DYN_PAPER", id).forEach(positionRepo::delete);
            dynamicRepo.findById(id).ifPresent(dynamicRepo::delete);
        }
        for (Long id : liveIds) {
            jdbc.update("DELETE FROM capital_ledger_event WHERE session_kind = 'LIVE' AND session_id = ?", id);
            orderRepo.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", id).forEach(orderRepo::delete);
            positionRepo.findBySessionKindAndSessionId("LIVE", id).forEach(positionRepo::delete);
            liveRepo.findById(id).ifPresent(liveRepo::delete);
        }
        strategyLogIds.clear();
        paperSessionIds.clear();
        dynIds.clear();
        liveIds.clear();
    }

    private LiveTradingSessionEntity createLiveRealSession(String coinPair, String strategyType) {
        LiveTradingSessionEntity session = liveRepo.save(LiveTradingSessionEntity.builder()
                .sessionType("REAL")
                .strategyType(strategyType)
                .coinPair(coinPair)
                .timeframe("H1")
                .initialCapital(new BigDecimal("100000.00"))
                .availableKrw(new BigDecimal("90000.00"))
                .totalAssetKrw(new BigDecimal("100000.00"))
                .status("RUNNING")
                .startedAt(Instant.now())
                .build());
        liveIds.add(session.getId());
        return session;
    }

    private DynamicSessionEntity createDynamicRealSession(String strategyType) {
        DynamicSessionEntity session = dynamicRepo.save(DynamicSessionEntity.builder()
                .strategyType(strategyType)
                .timeframe("H1")
                .initialCapital(new BigDecimal("100000.00"))
                .availableKrw(new BigDecimal("90000.00"))
                .totalAssetKrw(new BigDecimal("100000.00"))
                .stopLossPct(new BigDecimal("5.0"))
                .investRatio(new BigDecimal("0.8"))
                .maxCandidateSize(30)
                .targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.30"))
                .maxSpreadPct(new BigDecimal("0.50"))
                .watchlistRefreshMin(60)
                .tradingMode("REAL")
                .status("RUNNING")
                .startedAt(Instant.now())
                .build());
        dynIds.add(session.getId());
        return session;
    }

    @Test
    @DisplayName("원자적 매수 정산: 저가 알트코인 8자리 정밀도 보존 + 재정산/부분체결에도 order_id 기준 1건만 기록")
    void atomicBuyFillRecordsDriftOnceWithCumulativeAvgPriceAndPrecision8() {
        LiveTradingSessionEntity session = createLiveRealSession("KRW-SHIB", "DAILY_SMA20");
        BigDecimal signalPrice = new BigDecimal("0.01234567");

        PositionEntity pos = positionRepo.save(PositionEntity.builder()
                .coinPair("KRW-SHIB").side("BUY")
                .entryPrice(signalPrice).avgPrice(signalPrice)
                .size(BigDecimal.ZERO).investedKrw(new BigDecimal("10000.00000000"))
                .status("OPEN").sessionKind("LIVE").sessionId(session.getId())
                .openedAt(Instant.now()).build());

        OrderEntity order = orderRepo.save(OrderEntity.builder()
                .coinPair("KRW-SHIB").side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("10000.00000000"))
                .signalPrice(signalPrice)
                .state("SUBMITTED")
                .sessionKind("LIVE").sessionId(session.getId()).positionId(pos.getId())
                .exchangeOrderId("fd13-live-buy-1")
                .feeSource(OrderExecutionEngine.FEE_SOURCE_PENDING)
                .createdAt(Instant.now()).submittedAt(Instant.now()).build());

        // 1차 부분 체결: 체결가 = 5000 / 400000 = 0.01250000
        OrderResponse firstFill = new OrderResponse();
        firstFill.setUuid("fd13-live-buy-1");
        firstFill.setSide("bid");
        firstFill.setOrdType("price");
        firstFill.setState("wait");
        firstFill.setMarket("KRW-SHIB");
        firstFill.setVolume(new BigDecimal("10000.00000000"));
        firstFill.setExecutedVolume(new BigDecimal("400000.00000000"));
        firstFill.setExecutedFunds(new BigDecimal("5000.00000000"));
        firstFill.setPaidFee(new BigDecimal("2.50000000"));

        assertThat(orderSettlementService.observeAndApplyBuyFill(order.getId(), firstFill)).isTrue();

        // 2차 잔여 체결(같은 주문): order_id UNIQUE 제약으로 중복 드리프트 행이 생기지 않아야 한다
        OrderResponse secondFill = new OrderResponse();
        secondFill.setUuid("fd13-live-buy-1");
        secondFill.setSide("bid");
        secondFill.setOrdType("price");
        secondFill.setState("done");
        secondFill.setMarket("KRW-SHIB");
        secondFill.setVolume(new BigDecimal("10000.00000000"));
        secondFill.setExecutedVolume(new BigDecimal("800000.00000000"));
        secondFill.setExecutedFunds(new BigDecimal("9980.00000000"));
        secondFill.setPaidFee(new BigDecimal("4.99000000"));

        assertThat(orderSettlementService.observeAndApplyBuyFill(order.getId(), secondFill)).isTrue();

        List<ExecutionDriftLogEntity> rows = driftRepo.findAll();
        assertThat(rows).hasSize(1);
        ExecutionDriftLogEntity saved = rows.get(0);
        assertThat(saved.getOrderId()).isEqualTo(order.getId());
        assertThat(saved.getSessionKind()).isEqualTo("LIVE");
        assertThat(saved.getSide()).isEqualTo("BUY");
        assertThat(saved.getStrategyType()).isEqualTo("DAILY_SMA20");
        assertThat(saved.getSignalPrice()).isEqualByComparingTo("0.01234567");
        assertThat(saved.getFillPrice()).isEqualByComparingTo("0.01250000");
        assertThat(saved.getSlippagePct()).isGreaterThan(BigDecimal.ZERO);
    }

    @Test
    @DisplayName("DYNAMIC REAL 매수 드리프트 기록 + DYN_PAPER 모의 슬리피지는 실거래 경보 평균에서 완전 제외")
    void dynamicRealBuyDriftAndDynPaperExcludedFromAlertAvg() {
        DynamicSessionEntity session = createDynamicRealSession("COMPOSITE_MOMENTUM_ICHIMOKU_V2");
        BigDecimal signalPrice = new BigDecimal("200.00000000");

        PositionEntity pos = positionRepo.save(PositionEntity.builder()
                .coinPair("KRW-DOGE").side("BUY")
                .entryPrice(signalPrice).avgPrice(signalPrice)
                .size(BigDecimal.ZERO).investedKrw(new BigDecimal("10000.00000000"))
                .status("OPEN").sessionKind("DYNAMIC").sessionId(session.getId())
                .openedAt(Instant.now()).build());

        OrderEntity order = orderRepo.save(OrderEntity.builder()
                .coinPair("KRW-DOGE").side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("10000.00000000"))
                .signalPrice(signalPrice)
                .state("SUBMITTED")
                .sessionKind("DYNAMIC").sessionId(session.getId()).positionId(pos.getId())
                .exchangeOrderId("fd13-dyn-buy-1")
                .feeSource(OrderExecutionEngine.FEE_SOURCE_PENDING)
                .createdAt(Instant.now()).submittedAt(Instant.now()).build());

        // 체결가 = 9990 / 49.90009990 ≈ 200.20000000 (+0.1% 슬리피지)
        OrderResponse fill = new OrderResponse();
        fill.setUuid("fd13-dyn-buy-1");
        fill.setSide("bid");
        fill.setOrdType("price");
        fill.setState("done");
        fill.setMarket("KRW-DOGE");
        fill.setVolume(new BigDecimal("10000.00000000"));
        fill.setExecutedVolume(new BigDecimal("49.90009990"));
        fill.setExecutedFunds(new BigDecimal("9990.00000000"));
        fill.setPaidFee(new BigDecimal("4.99500000"));

        assertThat(orderSettlementService.observeAndApplyBuyFill(order.getId(), fill)).isTrue();

        // 동일 전략에 DYN_PAPER 큰 슬리피지(+5.0%)와 PAPER 전용 전략을 함께 적재
        driftTracker.recordInNewTransaction(
                999L, "DYN_PAPER", "KRW-DOGE", "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
                "SELL", new BigDecimal("200.00"), new BigDecimal("210.00"), Instant.now(), 990001L);
        driftTracker.recordInNewTransaction(
                998L, "DYN_PAPER", "KRW-ETH", "PAPER_ONLY_STRAT",
                "SELL", new BigDecimal("1000.00"), new BigDecimal("1100.00"), Instant.now(), 990002L);

        Instant since = Instant.now().minus(1, ChronoUnit.DAYS);
        BigDecimal liveAvg = driftRepo.avgSlippagePctSince("COMPOSITE_MOMENTUM_ICHIMOKU_V2", since);
        // DYN_PAPER +5.0%가 섞였다면 평균이 2.5%를 넘어야 한다 — 실거래 +0.1%만 반영되어야 통과
        assertThat(liveAvg.doubleValue()).isBetween(0.05, 0.20);

        List<String> alertStrategies = driftRepo.findDistinctLiveStrategyTypesSince(since);
        assertThat(alertStrategies).contains("COMPOSITE_MOMENTUM_ICHIMOKU_V2");
        assertThat(alertStrategies).doesNotContain("PAPER_ONLY_STRAT");
    }

    @Test
    @DisplayName("recordInNewTransaction: 중복 order_id 무예외 생략 + strategyType null 폴백 + signalPrice 0 생략")
    void recordInNewTransactionDeduplicatesAndHandlesNullsSafely() {
        Long duplicateOrderId = 880001L;
        driftTracker.recordInNewTransaction(
                10L, "LIVE", "KRW-XRP", null,
                "BUY", new BigDecimal("1000.12345678"), new BigDecimal("1001.12345678"),
                Instant.now(), duplicateOrderId);
        // 같은 orderId 재호출 — 예외 없이 1건 유지
        driftTracker.recordInNewTransaction(
                10L, "LIVE", "KRW-XRP", "DAILY_SMA20",
                "BUY", new BigDecimal("1000.12345678"), new BigDecimal("1005.12345678"),
                Instant.now(), duplicateOrderId);
        // signalPrice 0 또는 null — 기록 생략
        driftTracker.recordInNewTransaction(
                10L, "LIVE", "KRW-XRP", "DAILY_SMA20",
                "BUY", BigDecimal.ZERO, new BigDecimal("1001"), Instant.now(), 880002L);
        driftTracker.recordInNewTransaction(
                10L, "LIVE", "KRW-XRP", "DAILY_SMA20",
                "BUY", null, new BigDecimal("1001"), Instant.now(), 880003L);

        List<ExecutionDriftLogEntity> rows = driftRepo.findAll();
        assertThat(rows).hasSize(1);
        assertThat(rows.get(0).getStrategyType()).isEqualTo("UNKNOWN");
        assertThat(rows.get(0).getOrderId()).isEqualTo(duplicateOrderId);
    }

    @Test
    @DisplayName("finalizeDynamicSell: 바깥 트랜잭션 롤백 시 드리프트 0건, 커밋 시 afterCommit REQUIRES_NEW로 1건 기록")
    void dynamicSellFinalizeRecordsDriftOnlyAfterCommit() {
        DynamicSessionEntity session = createDynamicRealSession("COMPOSITE_MTF_BTC");
        DynamicTradingService target = AopTestUtils.getUltimateTargetObject(dynamicTradingService);
        TransactionTemplate tx = new TransactionTemplate(txManager);

        // 1) 바깥 트랜잭션 강제 롤백 → afterCommit 미실행 → 드리프트 0건
        PositionEntity posRollback = positionRepo.save(PositionEntity.builder()
                .coinPair("KRW-BTC").side("BUY")
                .entryPrice(new BigDecimal("100000000")).avgPrice(new BigDecimal("100000000"))
                .size(new BigDecimal("0.00010000")).investedKrw(new BigDecimal("10000"))
                .status("CLOSING").sessionKind("DYNAMIC").sessionId(session.getId())
                .openedAt(Instant.now()).build());
        OrderEntity sellRollback = orderRepo.save(OrderEntity.builder()
                .coinPair("KRW-BTC").side("SELL").orderType("MARKET")
                .quantity(new BigDecimal("0.00010000")).filledQuantity(new BigDecimal("0.00010000"))
                .price(new BigDecimal("100200000")).signalPrice(new BigDecimal("100000000"))
                .state("FILLED").exchangeOrderId("fd13-dyn-sell-rb")
                .sessionKind("DYNAMIC").sessionId(session.getId()).positionId(posRollback.getId())
                .createdAt(Instant.now()).filledAt(Instant.now()).build());

        tx.executeWithoutResult(status -> {
            PositionEntity managedPos = positionRepo.findById(posRollback.getId()).orElseThrow();
            OrderEntity managedOrder = orderRepo.findById(sellRollback.getId()).orElseThrow();
            ReflectionTestUtils.invokeMethod(target, "finalizeDynamicSell", managedPos, managedOrder);
            status.setRollbackOnly();
        });
        assertThat(driftRepo.findAll()).isEmpty();

        // 2) 바깥 트랜잭션 정상 커밋 → afterCommit에서 REQUIRES_NEW로 1건 저장
        PositionEntity posCommit = positionRepo.save(PositionEntity.builder()
                .coinPair("KRW-ETH").side("BUY")
                .entryPrice(new BigDecimal("4000000")).avgPrice(new BigDecimal("4000000"))
                .size(new BigDecimal("0.00250000")).investedKrw(new BigDecimal("10000"))
                .status("CLOSING").sessionKind("DYNAMIC").sessionId(session.getId())
                .openedAt(Instant.now()).build());
        OrderEntity sellCommit = orderRepo.save(OrderEntity.builder()
                .coinPair("KRW-ETH").side("SELL").orderType("MARKET")
                .quantity(new BigDecimal("0.00250000")).filledQuantity(new BigDecimal("0.00250000"))
                .price(new BigDecimal("4008000")).signalPrice(new BigDecimal("4000000"))
                .state("FILLED").exchangeOrderId("fd13-dyn-sell-ok")
                .sessionKind("DYNAMIC").sessionId(session.getId()).positionId(posCommit.getId())
                .createdAt(Instant.now()).filledAt(Instant.now()).build());

        tx.executeWithoutResult(status -> {
            PositionEntity managedPos = positionRepo.findById(posCommit.getId()).orElseThrow();
            OrderEntity managedOrder = orderRepo.findById(sellCommit.getId()).orElseThrow();
            ReflectionTestUtils.invokeMethod(target, "finalizeDynamicSell", managedPos, managedOrder);
        });

        List<ExecutionDriftLogEntity> rows = driftRepo.findAll();
        assertThat(rows).hasSize(1);
        ExecutionDriftLogEntity saved = rows.get(0);
        assertThat(saved.getOrderId()).isEqualTo(sellCommit.getId());
        assertThat(saved.getSessionKind()).isEqualTo("DYNAMIC");
        assertThat(saved.getSide()).isEqualTo("SELL");
        assertThat(saved.getStrategyType()).isEqualTo("COMPOSITE_MTF_BTC");
        assertThat(saved.getSlippagePct()).isEqualByComparingTo("0.200000");
    }

    @Test
    @DisplayName("LogController /strategy: 기존 DB 컬럼 timeframe·confidenceScore·rulesetHash 노출 및 null 안전성")
    @SuppressWarnings("unchecked")
    void logControllerExposesTimeframeConfidenceScoreAndRulesetHash() {
        long testSessionId = 987654L;
        StrategyLogEntity filled = strategyLogRepo.save(StrategyLogEntity.builder()
                .strategyName("DAILY_SMA20")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .signal("BUY")
                .reason("FD13 노출 검증")
                .confidenceScore(new BigDecimal("0.8125"))
                .rulesetHash("abcd1234ef567890")
                .sessionType("LIVE")
                .sessionId(testSessionId)
                .signalPrice(new BigDecimal("100000000"))
                .wasExecuted(true)
                .createdAt(Instant.now())
                .build());
        strategyLogIds.add(filled.getId());

        StrategyLogEntity nullable = strategyLogRepo.save(StrategyLogEntity.builder()
                .strategyName("DAILY_SMA20")
                .coinPair("KRW-BTC")
                .timeframe(null)
                .signal("HOLD")
                .reason("FD13 null 검증")
                .confidenceScore(null)
                .rulesetHash(null)
                .sessionType("LIVE")
                .sessionId(testSessionId)
                .wasExecuted(false)
                .createdAt(Instant.now().minusSeconds(10))
                .build());
        strategyLogIds.add(nullable.getId());

        ApiResponse<Map<String, Object>> res = logController.getStrategyLogs(0, 10, "LIVE", testSessionId);
        assertThat(res.isSuccess()).isTrue();
        List<Map<String, Object>> content = (List<Map<String, Object>>) res.getData().get("content");
        assertThat(content).hasSize(2);

        Map<String, Object> first = content.get(0);
        assertThat(first.get("timeframe")).isEqualTo("H1");
        assertThat((BigDecimal) first.get("confidenceScore")).isEqualByComparingTo("0.8125");
        assertThat(first.get("rulesetHash")).isEqualTo("abcd1234ef567890");

        Map<String, Object> second = content.get(1);
        assertThat(second).containsKeys("timeframe", "confidenceScore", "rulesetHash");
        assertThat(second.get("timeframe")).isNull();
        assertThat(second.get("confidenceScore")).isNull();
        assertThat(second.get("rulesetHash")).isNull();
    }

    @Test
    @DisplayName("PaperTradingController /positions: 일반 포지션 4필드 노출 + CLOSING 대기 응답 계약 보존")
    void paperTradingControllerPositionsExposesAuditFieldsWhilePreservingClosingContract() {
        VirtualBalanceEntity vb = virtualBalanceRepo.save(VirtualBalanceEntity.builder()
                .totalKrw(new BigDecimal("10000000"))
                .availableKrw(new BigDecimal("10000000"))
                .initialCapital(new BigDecimal("10000000"))
                .strategyName("DAILY_SMA20")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .status("RUNNING")
                .startedAt(Instant.now())
                .build());
        paperSessionIds.add(vb.getId());

        PaperPositionEntity closed = paperPositionRepo.save(PaperPositionEntity.builder()
                .sessionId(vb.getId())
                .coinPair("KRW-BTC")
                .side("BUY")
                .entryPrice(new BigDecimal("100000000"))
                .avgPrice(new BigDecimal("100000000"))
                .size(new BigDecimal("0.01"))
                .unrealizedPnl(BigDecimal.ZERO)
                .realizedPnl(new BigDecimal("-50000"))
                .positionFee(new BigDecimal("995"))
                .status("CLOSED")
                .exitReason(ExitReason.STOP_LOSS)
                .marketRegime("TREND")
                .rulesetHash("1234567890abcdef")
                .openedAt(Instant.now().minusSeconds(3600))
                .closedAt(Instant.now())
                .build());

        PaperPositionEntity closing = paperPositionRepo.save(PaperPositionEntity.builder()
                .sessionId(vb.getId())
                .coinPair("KRW-BTC")
                .side("BUY")
                .entryPrice(new BigDecimal("100000000"))
                .avgPrice(new BigDecimal("100000000"))
                .size(new BigDecimal("0.01"))
                .unrealizedPnl(new BigDecimal("1000"))
                .realizedPnl(BigDecimal.ZERO)
                .positionFee(new BigDecimal("500"))
                .status("CLOSING")
                .exitReason(ExitReason.TIME_STOP)
                .exitDecidedAt(Instant.now())
                .openedAt(Instant.now().minusSeconds(1800))
                .build());

        ApiResponse<List<Map<String, Object>>> res = paperTradingController.getPositions(vb.getId(), "ALL");
        assertThat(res.isSuccess()).isTrue();
        List<Map<String, Object>> rows = res.getData();
        assertThat(rows).hasSize(2);

        Map<String, Object> closedRow = rows.stream()
                .filter(m -> closed.getId().equals(m.get("id")))
                .findFirst().orElseThrow();
        assertThat(closedRow.get("exitReason")).isEqualTo("STOP_LOSS");
        assertThat(closedRow.get("marketRegime")).isEqualTo("TREND");
        assertThat(closedRow.get("rulesetHash")).isEqualTo("1234567890abcdef");
        assertThat((BigDecimal) closedRow.get("positionFee")).isEqualByComparingTo("995");

        Map<String, Object> closingRow = rows.stream()
                .filter(m -> closing.getId().equals(m.get("id")))
                .findFirst().orElseThrow();
        assertThat(closingRow.get("pendingExitReason")).isEqualTo("TIME_STOP");
        assertThat(closingRow.get("unrealizedPnl")).isNull();
        assertThat(closingRow.get("realizedPnl")).isNull();
        assertThat(closingRow).doesNotContainKey("exitReason");
    }

    @Test
    @DisplayName("IndicatorSnapshot: PAPER ema200Pass 값이 true/false 그대로 직렬화된다")
    void indicatorSnapshotSerializesEma200Pass() {
        List<Candle> candles = new ArrayList<>();
        Instant base = Instant.now().minus(60, ChronoUnit.HOURS);
        for (int i = 0; i < 60; i++) {
            BigDecimal close = BigDecimal.valueOf(100_000 + i * 100L);
            candles.add(Candle.builder()
                    .time(base.plus(i, ChronoUnit.HOURS))
                    .open(close)
                    .high(close.add(BigDecimal.TEN))
                    .low(close.subtract(BigDecimal.TEN))
                    .close(close)
                    .volume(BigDecimal.ONE)
                    .build());
        }
        String jsonTrue = IndicatorSnapshot.of(candles, true, base.plus(59, ChronoUnit.HOURS), true);
        String jsonFalse = IndicatorSnapshot.of(candles, true, base.plus(59, ChronoUnit.HOURS), false);
        assertThat(jsonTrue).isNotNull().contains("\"ema200Pass\":true");
        assertThat(jsonFalse).isNotNull().contains("\"ema200Pass\":false");
    }

    @Test
    @DisplayName("FD13 2차: DYNAMIC SCANNING 최고 강도 1종만 wasExecuted=true·차순위 사유 기록 및 보유 중 BUY POSITION_MONITORING 사유 고정")
    void dynamicScanningAndMonitoringWasExecutedAndBlockedReasonContract() {
        Instant monitorOpen = Instant.now().minus(61, ChronoUnit.MINUTES).truncatedTo(ChronoUnit.SECONDS);
        Instant scanOpen = monitorOpen.minus(1, ChronoUnit.MINUTES);
        jdbc.update("DELETE FROM market_data_cache WHERE coin_pair IN ('KRW-BTC', 'KRW-ETH') AND timeframe = 'H1'");
        boolean originalSharedEnabled = sharedUniverseService.isEnabled();
        ReflectionTestUtils.setField(sharedUniverseService, "enabled", false);
        StrategyRegistry.register(new DailySmaTrendStrategy(scanOpen.atZone(java.time.ZoneOffset.UTC).getHour()));
        try {
            // 1) SCANNING (scanOpen 마감): KRW-BTC 강한 상승(+10,000/h), KRW-ETH 완만한 상승(+1,000/h)
            saveUptrendCandles("KRW-BTC", scanOpen, 10_000_000L, 10_000L);
            saveUptrendCandles("KRW-ETH", scanOpen, 10_000_000L, 1_000L);

            DynamicSessionEntity session = dynamicRepo.save(DynamicSessionEntity.builder()
                    .strategyType(DailySmaTrendStrategy.NAME)
                    .timeframe("H1")
                    .initialCapital(new BigDecimal("100000.00"))
                    .availableKrw(new BigDecimal("100000.00"))
                    .totalAssetKrw(new BigDecimal("100000.00"))
                    .stopLossPct(new BigDecimal("5.0"))
                    .investRatio(new BigDecimal("0.8"))
                    .maxHoldHours(0)
                    .maxCandidateSize(30)
                    .targetWatchSize(10)
                    .minAtrPct(new BigDecimal("0.30"))
                    .maxSpreadPct(new BigDecimal("0.50"))
                    .watchlistRefreshMin(60)
                    .watchlistJson("[\"KRW-BTC\",\"KRW-ETH\"]")
                    .watchlistRefreshedAt(Instant.now())
                    .tradingMode("PAPER")
                    .scanState("SCANNING")
                    .status("RUNNING")
                    .startedAt(Instant.now())
                    .build());
            dynIds.add(session.getId());

            dynamicTradingService.processScanningTick(session);

            List<StrategyLogEntity> scanLogs = strategyLogRepo
                    .findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc("DYN_PAPER", session.getId());
            assertThat(scanLogs).hasSize(2);
            assertThat(scanLogs).filteredOn(StrategyLogEntity::isWasExecuted)
                    .singleElement()
                    .satisfies(l -> {
                        assertThat(l.getSignal()).isEqualTo("BUY");
                        assertThat(l.getBlockedReason()).isNull();
                    });
            assertThat(scanLogs).filteredOn(l -> !l.isWasExecuted())
                    .singleElement()
                    .satisfies(l -> {
                        assertThat(l.getSignal()).isEqualTo("BUY");
                        assertThat(l.getBlockedReason()).contains("다른 코인 신호가 더 강함");
                    });

            // 2) POSITION_MONITORING (다음 닫힌 봉 monitorOpen으로 1시간 전진): 보유 중 BUY 재발생 시 POSITION_MONITORING 사유
            DynamicSessionEntity reloaded = dynamicRepo.findById(session.getId()).orElseThrow();
            assertThat(reloaded.getScanState()).isEqualTo("POSITION_MONITORING");
            String heldCoin = reloaded.getCurrentCoinPair();
            jdbc.update("DELETE FROM market_data_cache WHERE coin_pair = ? AND timeframe = 'H1'", heldCoin);
            StrategyRegistry.register(new DailySmaTrendStrategy(monitorOpen.atZone(java.time.ZoneOffset.UTC).getHour()));
            saveUptrendCandles(heldCoin, monitorOpen, 10_000_000L, 10_000L);

            dynamicTradingService.processMonitoringTick(reloaded);

            List<StrategyLogEntity> afterMonitor = strategyLogRepo
                    .findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc("DYN_PAPER", session.getId());
            assertThat(afterMonitor).hasSize(3);
            StrategyLogEntity monitorLog = afterMonitor.get(0);
            assertThat(monitorLog.getSignal()).isEqualTo("BUY");
            assertThat(monitorLog.isWasExecuted()).isFalse();
            assertThat(monitorLog.getBlockedReason()).isEqualTo("POSITION_MONITORING — 이미 보유 중(신규 진입 대상 아님)");
        } finally {
            ReflectionTestUtils.setField(sharedUniverseService, "enabled", originalSharedEnabled);
            StrategyRegistry.register(new DailySmaTrendStrategy());
            jdbc.update("DELETE FROM market_data_cache WHERE coin_pair IN ('KRW-BTC', 'KRW-ETH') AND timeframe = 'H1'");
        }
    }

    private void saveUptrendCandles(String coinPair, Instant lastOpen, long basePrice, long stepPerHour) {
        List<MarketDataCacheEntity> rows = new ArrayList<>(500);
        for (int i = 0; i < 500; i++) {
            BigDecimal close = BigDecimal.valueOf(basePrice + stepPerHour * i);
            BigDecimal open = BigDecimal.valueOf(basePrice + stepPerHour * Math.max(0, i - 1));
            rows.add(MarketDataCacheEntity.builder()
                    .time(lastOpen.minus(499 - i, ChronoUnit.HOURS))
                    .coinPair(coinPair)
                    .timeframe("H1")
                    .open(open)
                    .high(close.max(open).add(BigDecimal.valueOf(500)))
                    .low(close.min(open).subtract(BigDecimal.valueOf(500)))
                    .close(close)
                    .volume(new BigDecimal("100"))
                    .build());
        }
        marketDataCacheRepo.saveAll(rows);
    }
}
