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
@DisplayName("Claude protection-final counterexamples")
@org.junit.jupiter.api.extension.ExtendWith(org.springframework.boot.test.system.OutputCaptureExtension.class)
class UnknownSellProtectionAlarmTest extends IntegrationTestBase {

    private static final BigDecimal SIZE = new BigDecimal("9.80000000");
    private static final AtomicInteger COIN_SEQ = new AtomicInteger();

    @MockBean private TelegramNotificationService telegramProbe;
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

    // ── Claude 반례 1: 닫힌 포지션에 남은 활성(UNKNOWN) SELL 이 같은 LIVE 세션의 새 OPEN 포지션 실시간 손절을 막는가 ──
    @Test
    void unknownSellBlocksResubmissionButRaisesOneExplicitAlarm(org.springframework.boot.test.system.CapturedOutput output) {
        String coin = newCoin();
        Fx fresh = holding("LIVE", null, new BigDecimal("285"), coin);
        PositionEntity closed = positionRepository.saveAndFlush(PositionEntity.builder()
                .coinPair(coin).side("BUY").entryPrice(new BigDecimal("300")).avgPrice(new BigDecimal("300"))
                .size(BigDecimal.ZERO).investedKrw(BigDecimal.ZERO).entryAllocationKrw(new BigDecimal("3000"))
                .status("CLOSED").sessionKind("LIVE").sessionId(fresh.sessionId())
                .openedAt(Instant.now().minus(2, ChronoUnit.DAYS)).closedAt(Instant.now().minus(1, ChronoUnit.DAYS)).build());
        orderRepository.saveAndFlush(OrderEntity.builder().coinPair(coin).side("SELL").orderType("MARKET")
                .quantity(SIZE).state("UNKNOWN").sessionKind("LIVE").sessionId(fresh.sessionId())
                .positionId(closed.getId()).clientOrderId("claude-stale-unknown-" + closed.getId())
                .createdAt(Instant.now().minus(1, ChronoUnit.DAYS)).build());
        int before = sells(fresh);
        boolean checked = tick(fresh, "280");
        System.out.println("[CLAUDE-PF1] checked=" + checked + " status=" + status(fresh) + " sellsDelta=" + (sells(fresh) - before)
                + " orders=" + orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", fresh.sessionId())
                .stream().map(o -> o.getId() + ":" + o.getSide() + ":" + o.getState() + ":" + o.getPositionId()).toList());
        assertThat(checked).isTrue();
        assertThat(status(fresh)).isEqualTo("OPEN");
        assertThat(sells(fresh)).isEqualTo(before);
        assertThat(output.getOut()).contains("보호 매도 보류", "ACTIVE_SELL_UNRESOLVED");
        Mockito.verify(telegramProbe, Mockito.times(1)).notifyLiveEmergency(Mockito.contains("보호 매도 보류"));
        Mockito.verify(telegramProbe, Mockito.never()).sendCustomNotification(Mockito.contains("보호 매도 보류"));
        elapsed(fresh, LIVE_NORMAL, 6_000);
        tick(fresh, "279");
        assertThat(status(fresh)).isEqualTo("OPEN");
        assertThat(sells(fresh)).isEqualTo(before);
        Mockito.verify(telegramProbe, Mockito.times(1)).notifyLiveEmergency(Mockito.contains("보호 매도 보류"));
        Mockito.verify(telegramProbe, Mockito.never()).sendCustomNotification(Mockito.contains("보호 매도 보류"));
    }
    // ── Claude 반례 2: 커밋 후 콜백(afterCommit) 안에서 발행한 이벤트가 AFTER_COMMIT 수신기에 실제로 닿는가 (DYNAMIC PAPER 매수 발행 형식) ──
    @Test
    void eventPublishedInsideAfterCommitReachesDynamicListener() {
        String coin = newCoin();
        Fx old = holding("DYNAMIC", null, new BigDecimal("285"), coin);
        assertThat(tick(old, "300")).isTrue();
        elapsed(old, DYN, 1_000);
        Fx added = holding("DYNAMIC", null, new BigDecimal("299.5"), coin);
        assertThat(tick(added, "299.4")).as("baseline throttle").isFalse();
        RealtimeProtectLines p = (RealtimeProtectLines) ReflectionTestUtils.getField(target(added), "rtProtect");
        long g0 = p.generation(coin);
        new org.springframework.transaction.support.TransactionTemplate(probeTxManager).execute(st -> {
            org.springframework.transaction.support.TransactionSynchronizationManager.registerSynchronization(
                    new org.springframework.transaction.support.TransactionSynchronization() {
                        @Override public void afterCommit() {
                            eventPublisher.publishEvent(new PositionExposureChangedEvent("DYNAMIC", coin));
                        }
                    });
            return null;
        });
        long g1 = p.generation(coin);
        boolean checked = tick(added, "299.4");
        System.out.println("[CLAUDE-PF2] g0=" + g0 + " g1=" + g1 + " checked=" + checked);
        assertThat(g1).as("listener ran after commit").isEqualTo(g0 + 1);
        assertThat(checked).isTrue();
    }

    // ── Claude 반례 3: 롤백된 트랜잭션 안의 발행은 캐시·점검 간격을 바꾸지 않는가 (LIVE·DYNAMIC) ──
    @Test
    void rolledBackExposureEventDoesNotInvalidate() {
        for (String kind : List.of("LIVE", "DYNAMIC")) {
            String coin = newCoin();
            Fx old = holding(kind, null, new BigDecimal("285"), coin);
            assertThat(tick(old, "300")).isTrue();
            elapsed(old, "LIVE".equals(kind) ? LIVE_NORMAL : DYN, 1_000);
            Fx added = holding(kind, null, new BigDecimal("299.5"), coin);
            assertThat(tick(added, "299.4")).as("baseline " + kind).isFalse();
            RealtimeProtectLines p = (RealtimeProtectLines) ReflectionTestUtils.getField(target(added), "rtProtect");
            long g0 = p.generation(coin);
            new org.springframework.transaction.support.TransactionTemplate(probeTxManager).execute(st -> {
                eventPublisher.publishEvent(new PositionExposureChangedEvent(kind, coin));
                st.setRollbackOnly();
                return null;
            });
            long g1 = p.generation(coin);
            boolean checked = tick(added, "299.4");
            System.out.println("[CLAUDE-PF3] " + kind + " g0=" + g0 + " g1=" + g1 + " checked=" + checked);
            assertThat(g1).as("rollback must not bump generation " + kind).isEqualTo(g0);
            assertThat(checked).as("rollback keeps throttle " + kind).isFalse();
        }
    }
}
