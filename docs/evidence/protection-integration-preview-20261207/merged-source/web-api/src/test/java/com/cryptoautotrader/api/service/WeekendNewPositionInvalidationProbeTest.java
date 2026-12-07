package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionCleanupRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.support.ExecutorBarrier;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.dto.OrderResponse;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.test.util.AopTestUtils;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 총괄 v1.155 §4-2 — 실시간 처리기의 점검 간격(평상시 5초·급등락 1초)이 보호 가격을 처음 넘은 유효 시세를 버리는가 (2026-11-12).
 *
 * <p>직접 처리기 경로다 — 실제 {@code LiveTradingService}/{@code DynamicTradingService} 의 {@code onRealtimePriceEvent}(실제
 * {@code marketDataExecutor} 위 @Async·@Transactional)를 한 시세씩 부르고 실행기 장벽으로 끝을 기다린다. F 전달 경계는 지나지 않는다.
 * 실제 세션·포지션(진입 300·손절가 285)과 실제 주문 실행기를 쓰고 거래소 주문 클라이언트만 대역이다.</p>
 *
 * <p>시간은 기다리지 않는다(sleep 없음) — 처리기가 마지막 점검 시각을 담는 지도({@code rtStopLossLastCheckMs}·{@code spikeCheckLastMs}·
 * {@code rtCheckLastMs})에 "지금 − 경과"를 넣어 경과를 만든다. "간격 안"은 5초 경로 4초·1초 경로 0.5초 경과(처리 지연 여유를 둔다),
 * "경계"는 정확히 간격만큼 경과다. 처리기가 벽시계를 직접 읽으므로 1ms 직전은 결정적으로 만들 수 없다 — 이 후보는 시계 접점을 더하지 않는다.</p>
 *
 * <p>점검 여부는 세션의 SL 점검 시각({@code lastSlCheckAt})에 표지(EPOCH)를 넣고 바뀌었는지로 본다. 기점 b5cd1d0 에서는 "간격 안 첫 통과"
 * 사례가 실패해야 하고(버려짐), 경계·반복·비가격·낡은 시세 사례는 수정 전후 같아야 한다.</p>
 */
@DisplayName("v1.155 §4-2 실시간 점검 간격 — 보호 가격 첫 통과 시세 (LIVE/DYNAMIC 직접 처리기)")
class WeekendNewPositionInvalidationProbeTest extends IntegrationTestBase {

    private static final BigDecimal SIZE = new BigDecimal("9.80000000");
    private static final AtomicInteger COIN_SEQ = new AtomicInteger();

    @Autowired private org.springframework.context.ApplicationEventPublisher eventPublisher;
    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private OrderSettlementService settlementService;
    @Autowired private OrderExecutionEngine orderExecutionEngine;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private PositionRepository positionRepository;
    @Autowired private OrderRepository orderRepository;
    @Autowired private PositionCleanupRepository cleanupRepository;
    @Autowired @Qualifier("orderExecutor") private ThreadPoolTaskExecutor orderExecutor;
    @Autowired @Qualifier("marketDataExecutor") private ThreadPoolTaskExecutor marketDataExecutor;

    /** 외부 연결 격리 (총괄 v1.166 §3-2 후속, 2026-11-15, 시험만) — 전체 회귀(b2976905)에서 이 클래스의 시험 스레드가 실제 Upbit WebSocket 첫 연결을 열었다(근거 v166 int-full-b2976905·ws-origin). WS 재연결·구독 자체는 시험 대상이 아니다. 기존 단언은 그대로다. */
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private UpbitOrderClient upbitOrderClient;
    @MockBean private UpbitRestClient upbitRestClient;

    @Autowired private org.springframework.transaction.PlatformTransactionManager probeTxManager;

    private final List<Long> liveSessions = new ArrayList<>();
    private final List<Long> dynamicSessions = new ArrayList<>();
    private final AtomicInteger sellSeq = new AtomicInteger();

    private record Fx(String kind, Long sessionId, Long positionId, String coin) { }

    @BeforeEach
    void exchange() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                        Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
                .thenAnswer(inv -> new UpbitOrderClient.ExchangeResult(
                        report("uuid-thr-" + sellSeq.incrementAndGet() + "-" + System.nanoTime(), inv.getArgument(0)), "{}"));
        Mockito.when(upbitOrderClient.getOrder(Mockito.anyString())).thenAnswer(inv -> report(inv.getArgument(0), null));
    }

    @AfterEach
    void cleanUp() {
        barrier();
        for (Long id : liveSessions) wipe("LIVE", id, () -> liveRepo.deleteById(id));
        for (Long id : dynamicSessions) wipe("DYNAMIC", id, () -> dynamicRepo.deleteById(id));
        liveSessions.clear();
        dynamicSessions.clear();
    }

    private void wipe(String kind, Long sid, Runnable deleteSession) {
        positionRepository.findBySessionKindAndSessionId(kind, sid).forEach(p -> cleanupRepository.deleteById(p.getId()));
        orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc(kind, sid).forEach(orderRepository::delete);
        positionRepository.findBySessionKindAndSessionId(kind, sid).forEach(positionRepository::delete);
        deleteSession.run();
    }

    private static OrderResponse report(String uuid, String market) {
        OrderResponse r = new OrderResponse();
        r.setUuid(uuid);
        r.setSide("ask");
        r.setOrdType("market");
        r.setState("wait");
        r.setMarket(market);
        r.setVolume(SIZE);
        r.setExecutedVolume(BigDecimal.ZERO);
        return r;
    }

    /** 실행 중 실자금 세션 + 수량 9.8·진입 300·손절가 285(익절가 tp, null 이면 없음) OPEN 포지션. */
    private Fx holding(String kind, BigDecimal tp) {
        return holding(kind, tp, new BigDecimal("285"), newCoin());
    }

    private static String newCoin() {
        return "KRW-T" + COIN_SEQ.incrementAndGet() + "X" + (System.nanoTime() % 100000);
    }

    /**
     * 실행 중 실자금 세션(손절 5%) + 수량 9.8·진입/평균 300 OPEN 포지션. 절대 손절가 absStop 이 null 이면 세션 백분율 손절(5%)만 판정한다
     * (총괄 v1.157 §125 반례). coin 을 같게 주면 같은 코인의 여러 세션·보호선을 만든다.
     */
    private Fx holding(String kind, BigDecimal tp, BigDecimal absStop, String coin) {
        Long sid;
        if ("DYNAMIC".equals(kind)) {
            sid = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                    .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2").timeframe("H1")
                    .initialCapital(new BigDecimal("10000")).availableKrw(new BigDecimal("7000"))
                    .totalAssetKrw(new BigDecimal("10000"))
                    .investRatio(new BigDecimal("0.3000")).stopLossPct(new BigDecimal("5.00"))
                    .status("RUNNING").scanState("POSITION_MONITORING").tradingMode("REAL")
                    .currentCoinPair(coin)
                    .maxCandidateSize(30).targetWatchSize(10)
                    .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000"))
                    .watchlistRefreshMin(60)
                    .build()).getId();
            dynamicSessions.add(sid);
        } else {
            sid = liveRepo.saveAndFlush(LiveTradingSessionEntity.builder()
                    .sessionType("REAL").strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2")
                    .coinPair(coin).timeframe("M5")
                    .initialCapital(new BigDecimal("10000")).availableKrw(new BigDecimal("7000"))
                    .totalAssetKrw(new BigDecimal("10000")).stopLossPct(new BigDecimal("5.0"))
                    .status("RUNNING").startedAt(Instant.now()).build()).getId();
            liveSessions.add(sid);
        }
        PositionEntity pos = positionRepository.saveAndFlush(PositionEntity.builder()
                .coinPair(coin).side("BUY")
                .entryPrice(new BigDecimal("300")).avgPrice(new BigDecimal("300"))
                .size(SIZE).investedKrw(new BigDecimal("2940")).entryAllocationKrw(new BigDecimal("3000"))
                .stopLossPrice(absStop).takeProfitPrice(tp)
                .status("OPEN").sessionKind(kind).sessionId(sid)
                .openedAt(Instant.now()).build());
        if ("DYNAMIC".equals(kind)) {
            DynamicSessionEntity s = dynamicRepo.findById(sid).orElseThrow();
            s.setCurrentPositionId(pos.getId());
            dynamicRepo.saveAndFlush(s);
        }
        return new Fx(kind, sid, pos.getId(), coin);
    }

    private Object target(Fx f) {
        return AopTestUtils.getTargetObject("LIVE".equals(f.kind()) ? liveTradingService : dynamicTradingService);
    }

    @SuppressWarnings("unchecked")
    private <V> Map<Object, V> field(Fx f, String name) {
        return (Map<Object, V>) ReflectionTestUtils.getField(target(f), name);
    }

    private void barrier() {
        ExecutorBarrier.awaitPriorTasks(marketDataExecutor.getThreadPoolExecutor(), 15_000);
        ExecutorBarrier.awaitPriorTasks(orderExecutor.getThreadPoolExecutor(), 15_000);
    }

    /** 한 시세를 그 엔진 처리기에 직접(실제 프록시 — @Async·@Transactional) 넣고 끝을 기다린다. 반환: 이 시세가 점검을 일으켰는가. */
    private boolean tick(Fx f, String price, Instant observedAt) {
        Map<Object, Instant> slCheck = field(f, "lastSlCheckAt");
        slCheck.put(f.sessionId(), Instant.EPOCH);
        RealtimePriceEvent e = new RealtimePriceEvent(f.coin(), price == null ? null : new BigDecimal(price), observedAt,
                RealtimePriceEvent.WS_TRADE);
        if ("LIVE".equals(f.kind())) liveTradingService.onRealtimePriceEvent(e);
        else dynamicTradingService.onRealtimePriceEvent(e);
        barrier();
        return !Instant.EPOCH.equals(slCheck.get(f.sessionId()));
    }

    private boolean tick(Fx f, String price) {
        return tick(f, price, Instant.now());
    }

    /** 마지막 점검을 "지금 − elapsedMs" 로 둔다(시간 대기 대신). */
    private void elapsed(Fx f, String map, long elapsedMs) {
        Map<Object, Long> m = field(f, map);
        m.put(f.coin(), System.currentTimeMillis() - elapsedMs);
    }

    private int sells(Fx f) {
        return (int) Mockito.mockingDetails(upbitOrderClient).getInvocations().stream()
                .filter(i -> "createOrder".equals(i.getMethod().getName()) && f.coin().equals(i.getArgument(0)))
                .count();
    }

    private String status(Fx f) {
        return positionRepository.findById(f.positionId()).orElseThrow().getStatus();
    }

    private void trace(String name, Fx f, Object... cols) {
        StringBuilder b = new StringBuilder("[THR155] ").append(name).append(" | ").append(f.kind());
        for (Object c : cols) b.append(" | ").append(c);
        b.append(" | 상태=").append(status(f)).append(" 매도=").append(sells(f));
        System.out.println(b);
    }

    private static final String LIVE_NORMAL = "rtStopLossLastCheckMs";
    private static final String LIVE_SPIKE = "spikeCheckLastMs";
    private static final String DYN = "rtCheckLastMs";

    // ── LIVE ───────────────────────────────────────────────────────────────















    // ── DYNAMIC ────────────────────────────────────────────────────────────









    // ── 총괄 v1.157 §125 — 판정에 이르지 못한 조기 점검이 실제 첫 통과를 소비하는가 ─────────────────────────────
    //
    // 평균 300·손절 5%·절대 손절가 없음이면 실제 판정은 손익률(6자리 HALF_UP 반올림 뒤 ×100) ≤ −5 다.
    //   285.00025 → −0.049999(…167 반올림) → −4.9999 : 미발동
    //   285.0001  → −0.050000(…667 반올림) → −5.0000 : 발동
    //   284       → −5.3333                          : 발동
    // 모든 시세는 직전 점검 뒤 0.5초 경과(간격 안)로 둔다. LIVE 는 평상시·급등락 두 간격 지도를 모두 0.5초로 둔다 — 급락 경로가
    // 우연히 점검을 불러 결과를 가리지 않게 한다(이 시험은 첫 통과 규칙만 본다).

    private static final long WITHIN_MS = 500;

    private void within(Fx f) {
        if ("LIVE".equals(f.kind())) {
            elapsed(f, LIVE_NORMAL, WITHIN_MS);
            elapsed(f, LIVE_SPIKE, WITHIN_MS);
        } else {
            elapsed(f, DYN, WITHIN_MS);
        }
    }

    /** 같은 코인 여러 세션 — 모두에 점검 표지를 넣고 한 시세를 첫 세션 엔진에 넣는다. 반환: 세션별 점검 여부. */
    private List<Boolean> tickAll(String price, Fx... fs) {
        Map<Object, Instant> slCheck = field(fs[0], "lastSlCheckAt");
        for (Fx f : fs) slCheck.put(f.sessionId(), Instant.EPOCH);
        RealtimePriceEvent e = new RealtimePriceEvent(fs[0].coin(), new BigDecimal(price), Instant.now(), RealtimePriceEvent.WS_TRADE);
        if ("LIVE".equals(fs[0].kind())) liveTradingService.onRealtimePriceEvent(e);
        else dynamicTradingService.onRealtimePriceEvent(e);
        barrier();
        List<Boolean> out = new ArrayList<>();
        for (Fx f : fs) out.add(!Instant.EPOCH.equals(slCheck.get(f.sessionId())));
        return out;
    }

    private void percentStopCrossingAfterNearMiss(String kind, String name) {
        Fx f = holding(kind, null, null, newCoin());
        boolean initial = tick(f, "286");
        within(f);
        boolean near = tick(f, "285.00025");
        int sellsNear = sells(f);
        within(f);
        boolean crossed = tick(f, "284");
        int sellsCrossed = sells(f);
        within(f);
        boolean again = tick(f, "283");
        trace(name, f, "286 점검=" + initial, "285.00025 점검=" + near, "그때 매도=" + sellsNear,
                "284 점검=" + crossed, "그때 매도=" + sellsCrossed, "283 점검=" + again);
        assertThat(initial).isTrue();
        assertThat(near).as("285.00025 는 실제 판정(−4.9999%)상 미발동 — 판정 규칙과 같은 기준이면 조기 점검하지 않는다").isFalse();
        assertThat(sellsNear).isZero();
        assertThat(crossed).as("284 는 실제 판정상 처음 발동하는 유효 시세 — 간격 안이어도 점검").isTrue();
        assertThat(sellsCrossed).isEqualTo(1);
        assertThat(again).as("청산 뒤 계속 아래 — 보호선 없음, 간격 안이면 점검 없음").isFalse();
        assertThat(sells(f)).as("한 번 청산 뒤 중복 매도 없음").isEqualTo(1);
        assertThat(status(f)).isEqualTo("CLOSING");
    }





    private void absoluteStopControl(String kind, String name) {
        Fx f = holding(kind, null, new BigDecimal("285"), newCoin());
        tick(f, "286");
        within(f);
        boolean near = tick(f, "285.00025");
        within(f);
        boolean crossed = tick(f, "284");
        trace(name, f, "285.00025 점검=" + near, "284 점검=" + crossed);
        assertThat(near).isFalse();
        assertThat(crossed).isTrue();
        assertThat(sells(f)).isEqualTo(1);
        assertThat(status(f)).isEqualTo("CLOSING");
    }





    private void twoLinesSameCoin(String kind, String name) {
        String coin = newCoin();
        Fx pct = holding(kind, null, null, coin);                    // 백분율 5% (실제 발동 285.0001 이하)
        Fx abs = holding(kind, null, new BigDecimal("280"), coin);   // 절대 280
        List<Boolean> c0 = tickAll("286", pct, abs);
        within(pct);
        List<Boolean> c1 = tickAll("285.00025", pct, abs);
        within(pct);
        List<Boolean> c2 = tickAll("284", pct, abs);
        int sellsAfter284 = sells(pct);
        within(pct);
        List<Boolean> c3 = tickAll("279", pct, abs);
        String pctStatus = status(pct);
        trace(name, abs, "286=" + c0, "285.00025=" + c1, "284=" + c2, "284뒤 매도=" + sellsAfter284, "279=" + c3,
                "백분율 포지션=" + pctStatus);
        assertThat(c1).as("어느 보호선도 실제 발동하지 않는 시세 — 점검 없음").containsExactly(false, false);
        assertThat(c2.get(0)).as("백분율 보호선 첫 발동 — 점검").isTrue();
        assertThat(sellsAfter284).isEqualTo(1);
        assertThat(c3.get(1)).as("남은 절대 280 보호선 첫 발동 — 간격 안이어도 점검").isTrue();
        assertThat(sells(pct)).as("코인 매도 = 두 포지션 각 1").isEqualTo(2);
        assertThat(pctStatus).isEqualTo("CLOSING");
        assertThat(status(abs)).isEqualTo("CLOSING");
    }





    private void percentInvalidAndStale(String kind, String name) {
        Fx f = holding(kind, null, null, newCoin());
        tick(f, "286");
        within(f);
        boolean zero = tick(f, "0");
        boolean stale = tick(f, "280", Instant.now().minus(10, ChronoUnit.MINUTES));
        within(f);
        boolean near = tick(f, "285.00025");
        int sellsBefore = sells(f);
        within(f);
        boolean crossed = tick(f, "284");
        trace(name, f, "0=" + zero, "낡은280=" + stale, "285.00025=" + near, "앞 매도=" + sellsBefore, "284=" + crossed);
        assertThat(zero).isFalse();
        assertThat(stale).isFalse();
        assertThat(near).isFalse();
        assertThat(sellsBefore).isZero();
        assertThat(crossed).isTrue();
        assertThat(sells(f)).isEqualTo(1);
    }





    private void roundingBoundaryTriggers(String kind, String name) {
        Fx f = holding(kind, null, null, newCoin());
        tick(f, "286");
        within(f);
        boolean edge = tick(f, "285.0001");
        trace(name, f, "285.0001 점검=" + edge);
        assertThat(edge).as("285.0001 은 반올림 뒤 −5.0000% — 실제 판정 발동, 간격 안이어도 점검").isTrue();
        assertThat(sells(f)).isEqualTo(1);
    }





    @Test
    void recoveredFailedSellMustRetainRecrossProtection() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
            .thenThrow(new com.cryptoautotrader.exchange.upbit.UpbitApiException("synthetic reject",400,
                "{\"error\":{\"name\":\"insufficient_funds_ask\"}}"));
        Mockito.when(upbitOrderClient.getOrderByIdentifier(Mockito.anyString())).thenReturn(null);
        Fx f=holding("DYNAMIC", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId()))
            .extracting(o -> o.getState()).containsExactly("FAILED");
        field(f,"rtCheckLastMs").put(f.coin(),System.currentTimeMillis()-1000);
        dynamicTradingService.reconcileDynamicClosingPositions();
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("OPEN");
        assertThat(dynamicRepo.findById(f.sessionId()).orElseThrow().getCurrentCoinPair()).isEqualTo(f.coin());
        assertThat(tick(f,"300")).as("first fresh price after committed recovery must recheck").isTrue();
        assertThat(tick(f,"280")).as("new protection crossing after failed submission recovery").isTrue();
    }

    @Test
    void liveFailedSellRollbackRetainsProtectionForFreshRecross() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
            .thenThrow(new com.cryptoautotrader.exchange.upbit.UpbitApiException("synthetic reject",400,
                "{\"error\":{\"name\":\"insufficient_funds_ask\"}}"));
        Mockito.when(upbitOrderClient.getOrderByIdentifier(Mockito.anyString())).thenReturn(null);
        Fx f=holding("LIVE", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE",f.sessionId()))
            .extracting(o -> o.getState()).containsExactly("FAILED");
        liveTradingService.reconcileClosingPositions();
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("OPEN");
        assertThat(tick(f,"300")).as("first fresh check after confirmed failure rollback").isTrue();
        assertThat(tick(f,"280")).as("new protection crossing after the recovery check").isTrue();
        assertThat(sells(f)).isEqualTo(2);
    }

    @Test
    void liveRollbackDoesNotClearThrottleBeforeDatabaseCommit() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
            .thenThrow(new com.cryptoautotrader.exchange.upbit.UpbitApiException("synthetic reject",400,
                "{\"error\":{\"name\":\"insufficient_funds_ask\"}}"));
        Mockito.when(upbitOrderClient.getOrderByIdentifier(Mockito.anyString())).thenReturn(null);
        Fx f=holding("LIVE", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE",f.sessionId()))
            .extracting(o -> o.getState()).containsExactly("FAILED");
        Long marker=System.currentTimeMillis()-1000;
        field(f,"rtStopLossLastCheckMs").put(f.coin(),marker);
        new org.springframework.transaction.support.TransactionTemplate(probeTxManager).execute(status -> {
            liveTradingService.reconcileClosingPositions();
            status.setRollbackOnly();
            return null;
        });
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("CLOSING");
        assertThat(field(f,"rtStopLossLastCheckMs").get(f.coin())).isEqualTo(marker);
    }

    @Test
    void rolledBackRecoveryMustNotResetThrottle() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
            .thenThrow(new com.cryptoautotrader.exchange.upbit.UpbitApiException("synthetic reject",400,
                "{\"error\":{\"name\":\"insufficient_funds_ask\"}}"));
        Mockito.when(upbitOrderClient.getOrderByIdentifier(Mockito.anyString())).thenReturn(null);
        Fx f=holding("DYNAMIC", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId()))
            .extracting(o -> o.getState()).containsExactly("FAILED");
        Long marker=System.currentTimeMillis()-1000;
        field(f,"rtCheckLastMs").put(f.coin(),marker);
        new org.springframework.transaction.support.TransactionTemplate(probeTxManager).execute(status -> {
            dynamicTradingService.reconcileDynamicClosingPositions();
            status.setRollbackOnly();
            return null;
        });
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("CLOSING");
        assertThat(field(f,"rtCheckLastMs").get(f.coin())).isEqualTo(marker);
    }

    @Test
    void timeoutRollbackRetainsThrottleMarker() {
        Fx f=holding("DYNAMIC", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        OrderEntity pending=orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId())
            .get(0);
        assertThat(List.of("PENDING","SUBMITTING","SUBMITTED","PARTIAL_FILLED","UNKNOWN"))
            .contains(pending.getState());
        PositionEntity pos=positionRepository.findById(f.positionId()).orElseThrow();
        pos.setClosingAt(Instant.now().minus(1, ChronoUnit.HOURS));
        positionRepository.saveAndFlush(pos);
        Long marker=System.currentTimeMillis()-1000;
        field(f,"rtCheckLastMs").put(f.coin(),marker);
        dynamicTradingService.reconcileDynamicClosingPositions();
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("OPEN");
        assertThat(field(f,"rtCheckLastMs").get(f.coin())).isEqualTo(marker);
    }

    @Test
    void partialFillRecoveryRebuildsStopCheckImmediately() {
        Fx f=holding("DYNAMIC", null);
        PositionEntity pos=positionRepository.findById(f.positionId()).orElseThrow();
        pos.setRealizedPnl(BigDecimal.ZERO);
        pos.setPositionFee(BigDecimal.ZERO);
        positionRepository.saveAndFlush(pos);
        OrderEntity partial=OrderEntity.builder()
            .positionId(f.positionId()).coinPair(f.coin()).side("SELL").orderType("MARKET")
            .price(new BigDecimal("280")).quantity(SIZE).filledQuantity(new BigDecimal("4.9"))
            .state("FILLED").exchangeOrderId("offline-partial-"+f.positionId())
            .filledAt(Instant.now()).sessionId(f.sessionId()).sessionKind("DYNAMIC")
            .signalPrice(new BigDecimal("280")).build();
        orderRepository.saveAndFlush(partial);
        Long marker=System.currentTimeMillis()-1000;
        field(f,"rtCheckLastMs").put(f.coin(),marker);
        new org.springframework.transaction.support.TransactionTemplate(probeTxManager).execute(status -> {
            ReflectionTestUtils.invokeMethod(target(f),"finalizeDynamicSell",pos,partial);
            return null;
        });
        PositionEntity residual=positionRepository.findById(f.positionId()).orElseThrow();
        assertThat(residual.getStatus()).isEqualTo("OPEN");
        assertThat(residual.getSize()).isEqualByComparingTo("4.9");
        assertThat(field(f,"rtCheckLastMs")).doesNotContainKey(f.coin());
        assertThat(tick(f,"280")).as("remaining OPEN quantity receives a fresh stop check").isTrue();
    }

    @Test
    void unknownSubmissionMustNotBecomeRetryableOpenPosition() {
        Mockito.when(upbitOrderClient.createOrder(Mockito.anyString(), Mockito.eq("ask"),
                Mockito.any(), Mockito.any(), Mockito.any(), Mockito.any()))
            .thenThrow(new RuntimeException("synthetic timeout, outcome unknown"));
        Fx f=holding("DYNAMIC", null);
        assertThat(tick(f,"300")).isTrue();
        assertThat(tick(f,"280")).isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId()))
            .extracting(o -> o.getState()).containsExactly("UNKNOWN");
        dynamicTradingService.reconcileDynamicClosingPositions();
        assertThat(positionRepository.findById(f.positionId()).orElseThrow().getStatus()).isEqualTo("CLOSING");
        tick(f,"300");tick(f,"280");
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC",f.sessionId())).hasSize(1);
    }

    @Test
    void newPositionLineAfterRecentPassWaitsForThrottleWindow() {
        String coin="KRW-NEWPOS-"+(System.nanoTime()%100000);
        Fx existing=holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(existing,"300")).as("existing position establishes cache").isTrue();

        Fx openedAfterPass=holding("LIVE", null, new BigDecimal("299.5"), coin);
        PositionEntity newPosition=positionRepository.findById(openedAfterPass.positionId()).orElseThrow();
        assertThat(RealtimeProtectLines.stopHit(new BigDecimal("299.4"), newPosition.getAvgPrice(),
                newPosition.getStopLossPrice(), null))
            .as("the newly opened position protection line is crossed").isTrue();

        assertThat(tick(existing,"299.4"))
            .as("cached old line and per-coin throttle defer the new line to next full check").isFalse();
        assertThat(field(openedAfterPass,"lastSlCheckAt").get(openedAfterPass.sessionId()))
            .as("new position received no actual SL check in this throttle window").isNull();
    }

    @Test
    void committedSettlementFillInvalidatesNewPositionProtectionCache() {
        String coin = "KRW-SETTLE-" + (System.nanoTime() % 100000);
        Fx existing = holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(existing, "300")).isTrue();

        Fx newlyFilled = holding("LIVE", null, new BigDecimal("299.5"), coin);
        PositionEntity added = positionRepository.findById(newlyFilled.positionId()).orElseThrow();

        assertThat(tick(newlyFilled, "299.4"))
                .as("pre-fill same-coin throttle has not evaluated the new line").isFalse();
        assertThat(field(newlyFilled, "lastSlCheckAt").get(newlyFilled.sessionId()))
                .as("pre-fill throttle leaves the explicit check timestamp untouched").isEqualTo(Instant.EPOCH);

        OrderEntity buy = orderRepository.saveAndFlush(OrderEntity.builder()
                .coinPair(coin).side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("300")).reservedKrw(new BigDecimal("300"))
                .state("SUBMITTED").sessionKind("LIVE").sessionId(newlyFilled.sessionId())
                .positionId(added.getId()).exchangeOrderId("offline-fill-" + added.getId())
                .clientOrderId("offline-client-" + added.getId())
                .feeSource(OrderExecutionEngine.FEE_SOURCE_PENDING)
                .createdAt(Instant.now()).submittedAt(Instant.now()).build());
        OrderResponse fill = new OrderResponse();
        fill.setUuid(buy.getExchangeOrderId());
        fill.setSide("bid");
        fill.setOrdType("price");
        fill.setState("done");
        fill.setMarket(coin);
        fill.setPrice(new BigDecimal("300"));
        fill.setExecutedVolume(BigDecimal.ONE);
        fill.setExecutedFunds(new BigDecimal("300"));
        fill.setPaidFee(new BigDecimal("0.15"));

        assertThat(settlementService.observeAndApplyBuyFill(buy.getId(), fill)).isTrue();
        assertThat(positionRepository.findById(added.getId()).orElseThrow().getSize())
                .isEqualByComparingTo(SIZE.add(BigDecimal.ONE));
        assertThat(tick(newlyFilled, "299.4"))
                .as("committed fill invalidates the shared cache and checks the new stop immediately").isTrue();
        assertThat(positionRepository.findById(added.getId()).orElseThrow().getStatus()).isEqualTo("CLOSING");
    }

    @Test
    void nonAtomicLimitBuyFillInvalidatesNewPositionProtectionCacheAfterCommit() {
        String coin = "KRW-LIMIT-" + (System.nanoTime() % 100000);
        Fx existing = holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(existing, "300")).isTrue();
        Fx added = holding("LIVE", null, new BigDecimal("299.5"), coin);
        assertThat(tick(added, "299.4"))
                .as("second session is delayed by the existing per-coin throttle").isFalse();

        OrderEntity limitFill = orderRepository.saveAndFlush(OrderEntity.builder()
                .coinPair(coin).side("BUY").orderType("LIMIT")
                .price(new BigDecimal("300")).quantity(new BigDecimal("300"))
                .filledQuantity(BigDecimal.ONE).executedFunds(new BigDecimal("300"))
                .state("FILLED").sessionKind("LIVE").sessionId(added.sessionId())
                .positionId(added.positionId()).exchangeOrderId("offline-limit-" + added.positionId())
                .clientOrderId("offline-limit-client-" + added.positionId())
                .createdAt(Instant.now()).submittedAt(Instant.now()).build());
        orderExecutionEngine.processFilledOrder(limitFill);

        assertThat(positionRepository.findById(added.positionId()).orElseThrow().getSize())
                .isEqualByComparingTo(SIZE.add(BigDecimal.ONE));
        assertThat(tick(added, "299.4"))
                .as("non-atomic filled limit buy invalidates throttle after its transaction commits").isTrue();
    }

    @Test
    void committedExposureChangeInvalidatesSameCoinThrottleForLiveAndDynamic() {
        for (String kind : List.of("LIVE", "DYNAMIC")) {
            String coin = newCoin();
            Fx old = holding(kind, null, new BigDecimal("285"), coin);
            assertThat(tick(old, "300")).isTrue();
            elapsed(old, "LIVE".equals(kind) ? "rtStopLossLastCheckMs" : "rtCheckLastMs", 1_000);

            Fx added = holding(kind, null, new BigDecimal("299.5"), coin);
            assertThat(tick(added, "299.4")).as("baseline throttle for new line " + kind).isFalse();
            eventPublisher.publishEvent(new PositionExposureChangedEvent(kind, coin));
            assertThat(tick(added, "299.4")).as("committed exposure invalidates cache " + kind).isTrue();
        }
    }

    @Test
    void staleScanCannotOverwriteCommittedExposureInvalidation() {
        String coin = newCoin();
        Fx old = holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(old, "300")).isTrue();
        RealtimeProtectLines protections = (RealtimeProtectLines)
                ReflectionTestUtils.getField(target(old), "rtProtect");
        RealtimeProtectLines.Collector staleScan = protections.collector(protections.generation(coin));
        staleScan.add(new BigDecimal("300"), new BigDecimal("285"), null, null);

        Fx added = holding("LIVE", null, new BigDecimal("299.5"), coin);
        eventPublisher.publishEvent(new PositionExposureChangedEvent("LIVE", coin));
        assertThat(staleScan.store(coin)).as("an older scan cannot republish stale protection lines").isFalse();
        assertThat(tick(added, "299.4")).as("the throttle marker was invalidated with the stale scan").isTrue();
    }

    @Test
    void committedFillInvalidatesAndKeepsDuplicateSiblingOpenWhileSellIntentPending() {
        String coin = "KRW-DUP-" + (System.nanoTime() % 100000);
        Fx existing = holding("LIVE", null, new BigDecimal("285"), coin);
        assertThat(tick(existing, "300")).isTrue();

        PositionEntity added = positionRepository.saveAndFlush(PositionEntity.builder()
                .coinPair(coin).side("BUY").entryPrice(new BigDecimal("300"))
                .avgPrice(new BigDecimal("300")).size(BigDecimal.ZERO)
                .investedKrw(BigDecimal.ZERO).entryAllocationKrw(new BigDecimal("300"))
                .stopLossPrice(new BigDecimal("299.5")).status("OPEN")
                .sessionKind("LIVE").sessionId(existing.sessionId()).openedAt(Instant.now()).build());
        Fx newlyFilled = new Fx("LIVE", existing.sessionId(), added.getId(), coin);

        assertThat(tick(newlyFilled, "299.4"))
                .as("the existing protection cache throttles before the new fill").isFalse();
        OrderEntity buy = orderRepository.saveAndFlush(OrderEntity.builder()
                .coinPair(coin).side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("300")).reservedKrw(new BigDecimal("300"))
                .state("SUBMITTED").sessionKind("LIVE").sessionId(existing.sessionId())
                .positionId(added.getId()).exchangeOrderId("offline-duplicate-fill-" + added.getId())
                .clientOrderId("offline-duplicate-client-" + added.getId())
                .feeSource(OrderExecutionEngine.FEE_SOURCE_PENDING)
                .createdAt(Instant.now()).submittedAt(Instant.now()).build());
        OrderResponse fill = new OrderResponse();
        fill.setUuid(buy.getExchangeOrderId());
        fill.setSide("bid"); fill.setOrdType("price"); fill.setState("done"); fill.setMarket(coin);
        fill.setPrice(new BigDecimal("300")); fill.setExecutedVolume(BigDecimal.ONE);
        fill.setExecutedFunds(new BigDecimal("300")); fill.setPaidFee(new BigDecimal("0.15"));

        assertThat(settlementService.observeAndApplyBuyFill(buy.getId(), fill)).isTrue();
        assertThat(tick(newlyFilled, "299.4"))
                .as("committed fill invalidates throttle and checks the new duplicate-row stop").isTrue();
        System.out.println("[G34-FIX] positions=" + positionRepository.findBySessionKindAndSessionId("LIVE", existing.sessionId())
                .stream().map(p -> p.getId() + ":" + p.getStatus()).toList());
        System.out.println("[G34-FIX] orders=" + orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", existing.sessionId())
                .stream().map(o -> o.getId() + ":" + o.getSide() + ":" + o.getState() + ":" + o.getPositionId()).toList());
        List<OrderEntity> submitted = orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc(
                "LIVE", existing.sessionId());
        List<OrderEntity> sellOrders = submitted.stream().filter(o -> "SELL".equalsIgnoreCase(o.getSide())).toList();
        assertThat(submitted).hasSize(2);
        assertThat(sellOrders).hasSize(1);
        Long soldPositionId = sellOrders.get(0).getPositionId();
        Long siblingPositionId = soldPositionId.equals(existing.positionId()) ? added.getId() : existing.positionId();
        assertThat(positionRepository.findById(soldPositionId).orElseThrow().getStatus()).isEqualTo("CLOSING");
        assertThat(positionRepository.findById(siblingPositionId).orElseThrow().getStatus())
                .as("the sibling has no order intent and remains protected OPEN").isEqualTo("OPEN");
        eventPublisher.publishEvent(new PositionExposureChangedEvent("LIVE", coin));
        assertThat(tick(newlyFilled, "299.4")).as("pending LIVE SELL blocks another duplicate-row intent").isTrue();
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", existing.sessionId()))
                .hasSize(2);
        assertThat(positionRepository.findById(siblingPositionId).orElseThrow().getStatus()).isEqualTo("OPEN");
    }

    @Test
    void intentReadyLiveSellKeepsDuplicateSiblingOpen() {
        String coin = "KRW-G34R-" + (System.nanoTime() % 10000);
        Fx first = holding("LIVE", null, new BigDecimal("299.5"), coin);
        PositionEntity closing = positionRepository.findById(first.positionId()).orElseThrow();
        closing.setStatus("CLOSING");
        positionRepository.saveAndFlush(closing);
        PositionEntity sibling = positionRepository.saveAndFlush(PositionEntity.builder()
                .coinPair(coin).side("BUY").entryPrice(new BigDecimal("300"))
                .avgPrice(new BigDecimal("300")).size(BigDecimal.ONE)
                .investedKrw(new BigDecimal("300")).entryAllocationKrw(new BigDecimal("300"))
                .stopLossPrice(new BigDecimal("299.5")).status("OPEN")
                .sessionKind("LIVE").sessionId(first.sessionId()).openedAt(Instant.now()).build());
        orderRepository.saveAndFlush(OrderEntity.builder().coinPair(coin).side("SELL")
                .orderType("MARKET").quantity(BigDecimal.ONE).state("INTENT_READY")
                .sessionKind("LIVE").sessionId(first.sessionId()).positionId(first.positionId())
                .clientOrderId("offline-g34-ready-" + sibling.getId()).createdAt(Instant.now()).build());
        eventPublisher.publishEvent(new PositionExposureChangedEvent("LIVE", coin));
        int before = sells(first);
        assertThat(tick(first, "299.4")).isTrue();
        assertThat(sells(first)).as("INTENT_READY is an active SELL state").isEqualTo(before);
        assertThat(positionRepository.findById(sibling.getId()).orElseThrow().getStatus())
                .as("sibling stays OPEN and protected while intent is ready").isEqualTo("OPEN");
    }
}
