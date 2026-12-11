package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.AopTestUtils;

import java.lang.reflect.Field;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.when;

/**
 * 월요일 후속 1(Claude, bf2514f5a) — A3 메모리 재평가가 <b>매수 의도·외부 제출 대역 호출</b>까지 이어지는가.
 *
 * <p>세 숫자를 따로 센다: 신호(strategy_log BUY 행) · 예약 의도(order BUY 행) · 외부 제출 대역 호출
 * ({@code UpbitOrderClient.createOrder} 대역 호출 수). 실제 주문은 없다(거래소 주문 경계는 대역).</p>
 *
 * <ul>
 *   <li>G — 임시 관문 거절: 1회차 BTC 캔들 없음 → BTC_MARKET_GUARD 판정 불가로 BUY 거절. 2회차 전에 BTC 를 최신으로 바꾼다.</li>
 *   <li>P — 이익 청산: 1회차 BUY 의도·제출. 그 뒤 같은 봉 안에서 체결·이익 청산된 상태를 DB 에 직접 만든다(청산 경로 자체는 재현하지 않음).</li>
 *   <li>L — 손실 청산(대조): P 와 같고 손익만 음수. DB 에 남는 손실 쿨다운이 막는지 본다.</li>
 * </ul>
 * 각 시나리오는 같은 프로세스 대조군과 메모리 비움(재기동이 메모리에 하는 일만 흉내) 반례로 나뉜다.
 * 실제 새 JVM 대조군은 {@code RestartBuyIntentFreshJvmTest}. 제품 코드는 바꾸지 않는다.
 */
class EvaluationAttemptRestartRegressionTest extends IntegrationTestBase {
    @org.springframework.test.context.DynamicPropertySource
    static void ledgerProperties(org.springframework.test.context.DynamicPropertyRegistry r) {
        r.add("trading.evaluation-attempt.enabled",()->"true");
        r.add("trading.evaluation-attempt.activate-after",()->"2000-01-01T00:00:00Z");
    }


    static final String STRATEGY = "A3B_ALWAYS_BUY";
    private static final String COIN = "KRW-IOTA";
    private static final Pattern CLOSED = Pattern.compile("\"closedCandleTime\":\"([^\"]+)\"");

    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private PositionRepository positionRepository;
    @Autowired private OrderRepository orderRepository;
    @Autowired private StrategyLogRepository strategyLogRepository;
    @Autowired private EntryPriorityRounds rounds;
    @Autowired private CapitalPoolLimits limits;
    @Autowired private PoolLossGuard poolLossGuard;
    @Autowired private JdbcTemplate jdbc;

    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private MarketDataSyncService marketDataSyncService;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitOrderClient upbitOrderClient;
    @MockBean private TelegramNotificationService telegramService;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @SpyBean private RiskManagementService riskManagementService;

    private String savedStage;
    private BigDecimal savedTotal;
    private BigDecimal savedPer;
    private Integer savedSlots;
    private final List<Long> dynIds = new ArrayList<>();

    static final class AlwaysBuy implements Strategy {
        @Override public String getName() { return STRATEGY; }
        @Override public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
            return StrategySignal.buy(new BigDecimal("100"), "A3B 시험 신호");
        }
        @Override public int getMinimumCandleCount() { return 50; }
    }

    record Counts(int signals, int intents, int submits, List<String> closed, List<String> blocked) {
        @Override public String toString() {
            return "signals=" + signals + " intents=" + intents + " submits=" + submits + " closed=" + closed + " blocked=" + blocked;
        }
    }

    @BeforeEach
    void setUp() {
        try(var in=getClass().getResourceAsStream("/db/migration/V97__evaluation_attempt.sql")) {
            String ddl=new String(in.readAllBytes(),java.nio.charset.StandardCharsets.UTF_8);
            jdbc.execute(ddl.replace("CREATE TABLE ","CREATE TABLE IF NOT EXISTS "));
        } catch(java.io.IOException ex) {throw new java.io.UncheckedIOException(ex);}

        com.cryptoautotrader.api.support.OpenBuyLedger.quiesce(jdbc);
        StrategyRegistry.register(new AlwaysBuy());
        savedStage = limits.getStage();
        savedTotal = limits.getTotalCapKrw();
        savedPer = limits.getPerPositionCapKrw();
        savedSlots = limits.getMaxConcurrentPositions();
        limits.setStage("A3B_" + UUID.randomUUID().toString().substring(0, 8));
        limits.setMaxConcurrentPositions((int) positionRepository.countPoolSlots(-1L) + 10);
        limits.setPerPositionCapKrw(new BigDecimal("20000"));
        limits.setTotalCapKrw(positionRepository.sumPoolExposureKrw(-1L).add(new BigDecimal("1000000")));
        poolLossGuard.setEnabledSetting(true);
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRisk();
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRealLossGuard();
        rounds.setForcedForTest(false);   // 즉시 진입 경로(회차 접수 없음)
        Mockito.clearInvocations(upbitOrderClient);
    }

    @AfterEach
    void tearDown() {
        for (Long id : dynIds) {
            orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id).forEach(orderRepository::delete);
            positionRepository.findBySessionKindAndSessionId("DYNAMIC", id).forEach(positionRepository::delete);
            strategyLogRepository.findAll().stream().filter(l -> "DYNAMIC".equals(l.getSessionType())
                    && id.equals(l.getSessionId()) && COIN.equals(l.getCoinPair())).forEach(strategyLogRepository::delete);
            dynamicRepo.findById(id).ifPresent(dynamicRepo::delete);
        }
        jdbc.update("DELETE FROM capital_stage_baseline WHERE stage = ?", limits.getStage());
        limits.setStage(savedStage);
        limits.setTotalCapKrw(savedTotal);
        limits.setPerPositionCapKrw(savedPer);
        limits.setMaxConcurrentPositions(savedSlots);
    }

    // ── 고정 입력 ──────────────────────────────────────────────

    static List<Candle> candles(Instant lastOpen) {
        List<Candle> out = new ArrayList<>();
        for (int i = 299; i >= 0; i--) {
            BigDecimal p = new BigDecimal(1000 + (299 - i));
            out.add(Candle.builder().time(lastOpen.minus(i, ChronoUnit.HOURS))
                    .open(p).high(p.add(BigDecimal.ONE)).low(p.subtract(BigDecimal.ONE)).close(p)
                    .volume(new BigDecimal("1000")).build());
        }
        return out;
    }

    static Instant freshLastOpen() {
        return Instant.now().truncatedTo(ChronoUnit.HOURS).minus(1,ChronoUnit.HOURS);
    }

    private DynamicSessionEntity dynamic() {
        DynamicSessionEntity s = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType(STRATEGY).timeframe("H1")
                .initialCapital(new BigDecimal("10000")).availableKrw(new BigDecimal("10000")).totalAssetKrw(new BigDecimal("10000"))
                .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING").scanState("SCANNING").tradingMode("REAL")
                .maxCandidateSize(30).targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000")).watchlistRefreshMin(60)
                .watchlistJson("[\"" + COIN + "\"]").watchlistRefreshedAt(Instant.now())
                .startedAt(Instant.now())
                .build());
        dynIds.add(s.getId());
        return s;
    }

    private void feed(List<Candle> coin, List<Candle> btc) {
        when(marketDataSyncService.fetchWithCache(anyString(), anyString(), anyInt())).thenReturn(coin);
        when(marketDataSyncService.fetchWithCache(eq("KRW-BTC"), anyString(), anyInt())).thenReturn(btc);
    }

    private void tick(Long id) {
        dynamicTradingService.processTick(dynamicRepo.findById(id).orElseThrow());
    }

    /** 재기동이 프로세스 메모리에 하는 일만 흉내 낸다 — A3 와 같은 두 Map. */
    @SuppressWarnings("unchecked")
    private void clearEvaluationMemory() throws Exception {
        Object target = AopTestUtils.getUltimateTargetObject(dynamicTradingService);
        for (String name : new String[]{"lastEvaluatedClosedCandle", "strategyInstances"}) {
            Field f = DynamicTradingService.class.getDeclaredField(name);
            f.setAccessible(true);
            ((Map<String, ?>) f.get(target)).clear();
        }
    }

    /** 외부 제출은 커밋 뒤 비동기(@Async) — 의도 행이 INTENT 단계를 벗어나거나 5초가 지날 때까지 기다린 뒤 센다. */
    private int submits(Long id) throws InterruptedException {
        long until = System.currentTimeMillis() + 5000;
        int last = -1;
        int stable = 0;
        while (System.currentTimeMillis() < until) {
            int n = (int) Mockito.mockingDetails(upbitOrderClient).getInvocations().stream()
                    .filter(i -> i.getMethod().getName().equals("createOrder")).count();
            stable = (n == last) ? stable + 1 : 0;
            last = n;
            if (stable >= 10) break;   // 1초 동안 변화 없음
            Thread.sleep(100);
        }
        return last;
    }

    static String closedTime(StrategyLogEntity l) {
        Matcher m = CLOSED.matcher(String.valueOf(l.getIndicatorsJson()));
        return m.find() ? m.group(1) : null;
    }

    private Counts counts(Long id) throws InterruptedException {
        int sub = submits(id);
        List<StrategyLogEntity> logs = strategyLogRepository.findAll().stream()
                .filter(l -> "DYNAMIC".equals(l.getSessionType()) && id.equals(l.getSessionId())
                        && COIN.equals(l.getCoinPair()) && "BUY".equals(l.getSignal())).toList();
        List<OrderEntity> buys = orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id).stream()
                .filter(o -> "BUY".equals(o.getSide())).toList();
        return new Counts(logs.size(), buys.size(), sub,
                logs.stream().map(EvaluationAttemptRestartRegressionTest::closedTime).toList(),
                logs.stream().map(l -> String.valueOf(l.getBlockedReason())).toList());
    }

    /** 같은 봉 안에서 체결·청산이 끝난 상태를 직접 만든다(청산 경로는 재현 대상이 아님). */
    private void closeWith(Long id, BigDecimal pnl) {
        // 1차 실행(a3b-run1-failed)에서 체결·매도 원천 없이 닫자 v1.191 §2 '연속 손실 판정 불가' 관문이 막았다.
        // 실제 청산과 같게 비용 기준 손익 재료를 둔다: 매수 8개 체결(8000+수수료4), 확정 매도 8개 순대금 = 8004 + pnl.
        for (OrderEntity o : orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id)) {
            jdbc.update("UPDATE \"order\" SET state='FILLED', filled_quantity=8, applied_executed_funds=8000, applied_paid_fee=4 WHERE id=?", o.getId());
            jdbc.update("INSERT INTO \"order\" (session_kind, session_id, position_id, coin_pair, side, order_type, quantity, state,"
                    + " filled_quantity, applied_executed_funds, applied_paid_fee, sell_applied_at, created_at)"
                    + " VALUES ('DYNAMIC', ?, ?, ?, 'SELL', 'MARKET', 8, 'FILLED', 8, ?, 4, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                    id, o.getPositionId(), COIN, new BigDecimal("8008").add(pnl));
        }
        for (PositionEntity p : positionRepository.findBySessionKindAndSessionId("DYNAMIC", id)) {
            p.setStatus("CLOSED");
            p.setRealizedPnl(pnl);
            p.setClosedAt(Instant.now());
            positionRepository.save(p);
        }
        DynamicSessionEntity s = dynamicRepo.findById(id).orElseThrow();
        s.setScanState("SCANNING");
        s.setCurrentCoinPair(null);
        s.setCurrentPositionId(null);
        s.setAvailableKrw(new BigDecimal("10000"));
        dynamicRepo.saveAndFlush(s);
    }

    // ── G: 임시 관문 거절 ───────────────────────────────────────

    private Counts guardScenario(boolean clearMemory) throws Exception {
        List<Candle> coin = candles(freshLastOpen());
        DynamicSessionEntity s = dynamic();
        feed(coin, List.of());                       // BTC 없음 → 판정 불가
        tick(s.getId());
        Counts first = counts(s.getId());
        System.out.println("A3B_G" + (clearMemory ? "_CLEARED" : "_SAME") + " after1 " + first);
        assertThat(first.signals()).isEqualTo(1);
        assertThat(first.intents()).isEqualTo(0);
        assertThat(first.submits()).isEqualTo(0);
        assertThat(first.blocked().get(0)).contains("BTC_MARKET_GUARD");

        feed(coin, candles(freshLastOpen()));        // 관문 해제(같은 코인 봉)
        if (clearMemory) clearEvaluationMemory();
        tick(s.getId());
        Counts second = counts(s.getId());
        System.out.println("A3B_G" + (clearMemory ? "_CLEARED" : "_SAME") + " after2 " + second);
        return second;
    }

    @Test
    @DisplayName("G 대조군 — 같은 프로세스: 관문 거절 뒤 같은 봉은 다시 평가하지 않는다(신호1·의도0·제출0)")
    void guard_sameProcess() throws Exception {
        Counts c = guardScenario(false);
        assertThat(c.signals()).isEqualTo(1);
        assertThat(c.intents()).isEqualTo(0);
        assertThat(c.submits()).isEqualTo(0);
    }

    @Test
    @DisplayName("G 반례 — 메모리 비움: 관문 거절된 같은 봉이 다시 평가돼 의도·제출까지 간다(신호2·의도1·제출1)")
    void guard_memoryCleared() throws Exception {
        Counts c = guardScenario(true);
        assertThat(c.signals()).isEqualTo(1);
        assertThat(c.closed()).hasSize(1);
        assertThat(c.intents()).isEqualTo(0);
        assertThat(c.submits()).isEqualTo(0);
    }

    // ── P/L: 청산 뒤 같은 봉 ───────────────────────────────────

    private Counts exitScenario(boolean clearMemory, BigDecimal pnl, String tag) throws Exception {
        List<Candle> coin = candles(freshLastOpen());
        DynamicSessionEntity s = dynamic();
        feed(coin, candles(freshLastOpen()));
        tick(s.getId());
        Counts first = counts(s.getId());
        System.out.println("A3B_" + tag + (clearMemory ? "_CLEARED" : "_SAME") + " after1 " + first);
        assertThat(first.signals()).isEqualTo(1);
        assertThat(first.intents()).isEqualTo(1);
        assertThat(first.submits()).isEqualTo(1);

        closeWith(s.getId(), pnl);
        if (clearMemory) clearEvaluationMemory();
        tick(s.getId());
        Counts second = counts(s.getId());
        System.out.println("A3B_" + tag + (clearMemory ? "_CLEARED" : "_SAME") + " after2 " + second);
        return second;
    }

    @Test
    @DisplayName("P 대조군 — 같은 프로세스: 이익 청산 뒤 같은 봉은 다시 평가하지 않는다(신호1·의도1·제출1)")
    void profit_sameProcess() throws Exception {
        Counts c = exitScenario(false, new BigDecimal("100"), "P");
        assertThat(c.signals()).isEqualTo(1);
        assertThat(c.intents()).isEqualTo(1);
        assertThat(c.submits()).isEqualTo(1);
    }

    @Test
    @DisplayName("P 반례 — 메모리 비움: 이익 청산 뒤 같은 봉에서 두 번째 의도·제출이 생긴다(신호2·의도2·제출2)")
    void profit_memoryCleared() throws Exception {
        Counts c = exitScenario(true, new BigDecimal("100"), "P");
        assertThat(c.signals()).isEqualTo(1);
        assertThat(c.closed()).hasSize(1);
        assertThat(c.intents()).isEqualTo(1);
        assertThat(c.submits()).isEqualTo(1);
    }

    @Test
    @DisplayName("L 대조 — 메모리 비움 + 손실 청산: 같은 봉 재평가는 되지만 DB 손실 쿨다운이 의도를 막는다(신호2·의도1·제출1)")
    void loss_memoryCleared() throws Exception {
        Counts c = exitScenario(true, new BigDecimal("-100"), "L");
        assertThat(c.signals()).isEqualTo(1);
        assertThat(c.intents()).isEqualTo(1);
        assertThat(c.submits()).isEqualTo(1);
    }
}
