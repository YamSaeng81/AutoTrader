package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.util.AopTestUtils;

import java.lang.reflect.Field;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;

/**
 * A3 반례(Claude 주말 검토, bf2514f5a) — 같은 닫힌 봉 중복 평가 표가 프로세스 메모리에만 있다.
 *
 * <p>대조군: 같은 프로세스에서 같은 닫힌 봉으로 두 번 돌면 두 번째는 건너뛴다(strategy_log 1행).
 * 반례: 재기동이 하는 일(메모리 Map 비움)만 재현하면 같은 닫힌 봉을 다시 평가한다(2행, 같은 closedCandleTime).
 * 재기동 자체·전략 상태·주문은 재현하지 않는다. 제품 코드는 바꾸지 않는다.</p>
 */
class RestartSameClosedCandleReevalTest extends IntegrationTestBase {

    private static final String COIN = "KRW-XRP";
    private static final String STRATEGY = "COMPOSITE_MOMENTUM_ICHIMOKU_V2";
    private static final Pattern CLOSED = Pattern.compile("\"closedCandleTime\":\"([^\"]+)\"");

    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private DynamicSessionRepository dynamicSessionRepository;
    @Autowired private PositionRepository positionRepository;
    @Autowired private StrategyLogRepository strategyLogRepository;

    @MockBean private MarketDataSyncService marketDataSyncService;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private TelegramNotificationService telegramService;

    @BeforeEach
    @AfterEach
    void cleanup() {
        strategyLogRepository.deleteAll();
        positionRepository.deleteAll();
        dynamicSessionRepository.deleteAll();
    }

    private static List<Candle> candles(int n) {
        Instant end = Instant.now().truncatedTo(ChronoUnit.HOURS).minus(1, ChronoUnit.HOURS);
        List<Candle> list = new ArrayList<>(n);
        for (int i = n - 1; i >= 0; i--) {
            BigDecimal price = BigDecimal.valueOf(1000 + (i % 7));
            list.add(Candle.builder().time(end.minus(i, ChronoUnit.HOURS))
                    .open(price).high(price.add(BigDecimal.TEN)).low(price.subtract(BigDecimal.TEN)).close(price)
                    .volume(BigDecimal.valueOf(1000)).build());
        }
        return list;
    }

    private DynamicSessionEntity scanningSession() {
        return dynamicSessionRepository.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType(STRATEGY).timeframe("H1")
                .initialCapital(new BigDecimal("10000.00")).availableKrw(new BigDecimal("10000.00"))
                .totalAssetKrw(new BigDecimal("10000.00"))
                .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING").scanState("SCANNING").tradingMode("PAPER")
                .maxCandidateSize(30).targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60).watchlistJson("[\"" + COIN + "\"]").watchlistRefreshedAt(Instant.now())
                .build());
    }

    private List<StrategyLogEntity> rows() {
        return strategyLogRepository.findAll().stream().filter(l -> COIN.equals(l.getCoinPair())).toList();
    }

    private static String closedTime(StrategyLogEntity l) {
        Matcher m = CLOSED.matcher(String.valueOf(l.getIndicatorsJson()));
        return m.find() ? m.group(1) : null;
    }

    /** 재기동이 프로세스 메모리에 하는 일만 흉내 낸다 — 두 메모리 Map 을 비운다. */
    @SuppressWarnings("unchecked")
    private void simulateRestartMemoryLoss() throws Exception {
        Object target = AopTestUtils.getUltimateTargetObject(dynamicTradingService);
        for (String name : new String[]{"lastEvaluatedClosedCandle", "strategyInstances"}) {
            Field f = DynamicTradingService.class.getDeclaredField(name);
            f.setAccessible(true);
            ((Map<String, ?>) f.get(target)).clear();
        }
    }

    @Test
    @DisplayName("대조군 — 같은 프로세스, 같은 닫힌 봉 두 번째 회차는 평가하지 않는다")
    void sameProcess_secondTickSkipped() {
        DynamicSessionEntity s = scanningSession();
        when(marketDataSyncService.fetchWithCache(anyString(), anyString(), anyInt())).thenReturn(candles(250));
        dynamicTradingService.processScanningTick(s);
        dynamicTradingService.processScanningTick(s);
        List<StrategyLogEntity> r = rows();
        System.out.println("A3_CONTROL rows=" + r.size() + " signals=" + r.stream().map(StrategyLogEntity::getSignal).toList()
                + " closed=" + r.stream().map(RestartSameClosedCandleReevalTest::closedTime).toList());
        assertThat(r).hasSize(1);
    }

    @Test
    @DisplayName("반례 — 메모리 표가 비면(재기동) 같은 닫힌 봉을 다시 평가한다")
    void afterRestartMemoryLoss_sameClosedCandleReevaluated() throws Exception {
        DynamicSessionEntity s = scanningSession();
        when(marketDataSyncService.fetchWithCache(anyString(), anyString(), anyInt())).thenReturn(candles(250));
        dynamicTradingService.processScanningTick(s);
        simulateRestartMemoryLoss();
        dynamicTradingService.processScanningTick(s);
        List<StrategyLogEntity> r = rows();
        System.out.println("A3_RESTART rows=" + r.size() + " signals=" + r.stream().map(StrategyLogEntity::getSignal).toList()
                + " closed=" + r.stream().map(RestartSameClosedCandleReevalTest::closedTime).toList());
        assertThat(r).hasSize(2);
        assertThat(closedTime(r.get(0))).isNotNull().isEqualTo(closedTime(r.get(1)));
    }
}
