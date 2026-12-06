package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategyRegistry;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import java.io.Reader;
import java.io.Writer;
import java.lang.management.ManagementFactory;
import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.Properties;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.when;

/**
 * 월요일 후속 1 — <b>실제 새 실행(별도 JVM) 대조군</b>. 메모리 Map 을 반사로 비우지 않는다.
 *
 * <p>같은 시험을 gradle 로 두 번 실행한다. 파일 H2({@code A3B_DIR/db})를 두 실행이 공유하고, 1회차가
 * {@code A3B_DIR/handoff.properties} 를 남긴다. 1회차: BTC 없음 → BUY 관문 거절. 2회차(새 JVM·새 Spring 문맥·
 * 새 서비스 빈): 같은 코인 봉 + 최신 BTC → 같은 봉 재평가가 의도·제출까지 가는지 센다.
 * {@code A3B_DIR} 가 없으면 이 시험은 아무 일도 하지 않는다(일반 회귀에 섞이지 않게).</p>
 */
class RestartBuyIntentFreshJvmTest extends IntegrationTestBase {

    private static final String DIR = System.getenv("A3B_DIR");
    private static final String COIN = "KRW-IOTA";

    @DynamicPropertySource
    static void fileDb(DynamicPropertyRegistry r) {
        if (DIR == null) return;
        r.add("spring.datasource.url", () -> "jdbc:h2:file:" + DIR.replace('\\', '/') + "/db;MODE=PostgreSQL;DB_CLOSE_ON_EXIT=FALSE;OPTIMIZE_REUSE_RESULTS=FALSE");
        if (Files.exists(Path.of(DIR, "handoff.properties"))) r.add("spring.sql.init.mode", () -> "never");
    }

    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private PositionRepository positionRepository;
    @Autowired private OrderRepository orderRepository;
    @Autowired private StrategyLogRepository strategyLogRepository;
    @Autowired private EntryPriorityRounds rounds;
    @Autowired private CapitalPoolLimits limits;
    @Autowired private PoolLossGuard poolLossGuard;

    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private MarketDataSyncService marketDataSyncService;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitOrderClient upbitOrderClient;
    @MockBean private TelegramNotificationService telegramService;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @SpyBean private RiskManagementService riskManagementService;

    private void common() {
        StrategyRegistry.register(new RestartBuyIntentReevalTest.AlwaysBuy());
        limits.setStage("A3BJ_" + UUID.randomUUID().toString().substring(0, 8));
        limits.setMaxConcurrentPositions((int) positionRepository.countPoolSlots(-1L) + 10);
        limits.setPerPositionCapKrw(new BigDecimal("20000"));
        limits.setTotalCapKrw(positionRepository.sumPoolExposureKrw(-1L).add(new BigDecimal("1000000")));
        poolLossGuard.setEnabledSetting(true);
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRisk();
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRealLossGuard();
        rounds.setForcedForTest(false);
    }

    private void feed(List<Candle> coin, List<Candle> btc) {
        when(marketDataSyncService.fetchWithCache(anyString(), anyString(), anyInt())).thenReturn(coin);
        when(marketDataSyncService.fetchWithCache(eq("KRW-BTC"), anyString(), anyInt())).thenReturn(btc);
    }

    private int submits() throws InterruptedException {
        long until = System.currentTimeMillis() + 5000;
        int last = -1, stable = 0;
        while (System.currentTimeMillis() < until) {
            int n = (int) Mockito.mockingDetails(upbitOrderClient).getInvocations().stream()
                    .filter(i -> i.getMethod().getName().equals("createOrder")).count();
            stable = (n == last) ? stable + 1 : 0;
            last = n;
            if (stable >= 10) break;
            Thread.sleep(100);
        }
        return last;
    }

    private String report(Long id, int submitsThisJvm) {
        List<StrategyLogEntity> logs = strategyLogRepository.findAll().stream()
                .filter(l -> COIN.equals(l.getCoinPair()) && "BUY".equals(l.getSignal())).toList();
        List<OrderEntity> buys = orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id).stream()
                .filter(o -> "BUY".equals(o.getSide())).toList();
        String line = "pid=" + ManagementFactory.getRuntimeMXBean().getPid()
                + " signals=" + logs.size() + " intents=" + buys.size() + " submitsThisJvm=" + submitsThisJvm
                + " closed=" + logs.stream().map(RestartBuyIntentReevalTest::closedTime).toList()
                + " blocked=" + logs.stream().map(l -> String.valueOf(l.getBlockedReason())).toList();
        assertThat(logs).isNotEmpty();
        return line;
    }

    @Test
    void freshJvmReevaluation() throws Exception {
        if (DIR == null) return;
        Path handoff = Path.of(DIR, "handoff.properties");
        common();
        Properties p = new Properties();
        if (!Files.exists(handoff)) {
            Instant lastOpen = RestartBuyIntentReevalTest.freshLastOpen();
            DynamicSessionEntity s = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                    .strategyType(RestartBuyIntentReevalTest.STRATEGY).timeframe("H1")
                    .initialCapital(new BigDecimal("10000")).availableKrw(new BigDecimal("10000")).totalAssetKrw(new BigDecimal("10000"))
                    .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                    .status("RUNNING").scanState("SCANNING").tradingMode("REAL")
                    .maxCandidateSize(30).targetWatchSize(10)
                    .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000")).watchlistRefreshMin(60)
                    .watchlistJson("[\"" + COIN + "\"]").watchlistRefreshedAt(Instant.now())
                    .startedAt(Instant.now()).build());
            feed(RestartBuyIntentReevalTest.candles(lastOpen), List.of());
            dynamicTradingService.processTick(dynamicRepo.findById(s.getId()).orElseThrow());
            String line = report(s.getId(), submits());
            System.out.println("A3B_FRESH phase1 " + line);
            p.setProperty("sessionId", String.valueOf(s.getId()));
            p.setProperty("lastOpen", lastOpen.toString());
            p.setProperty("phase1", line);
            try (Writer w = Files.newBufferedWriter(handoff)) { p.store(w, "A3B fresh JVM handoff"); }
        } else {
            try (Reader r = Files.newBufferedReader(handoff)) { p.load(r); }
            Long id = Long.valueOf(p.getProperty("sessionId"));
            Instant lastOpen = Instant.parse(p.getProperty("lastOpen"));
            List<Candle> coin = RestartBuyIntentReevalTest.candles(lastOpen);
            feed(coin, RestartBuyIntentReevalTest.candles(RestartBuyIntentReevalTest.freshLastOpen()));
            dynamicTradingService.processTick(dynamicRepo.findById(id).orElseThrow());
            String line = report(id, submits());
            System.out.println("A3B_FRESH phase1-recorded " + p.getProperty("phase1"));
            System.out.println("A3B_FRESH phase2 " + line);
            Files.writeString(Path.of(DIR, "phase2.txt"), line);
        }
    }
}
