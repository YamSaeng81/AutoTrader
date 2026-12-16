package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.service.StrategyLiveStatusRegistry.LiveReadiness;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * Next Alpha #6 {@code H4_TREND_EXPANSION} 2단계 PAPER 전용 격리 이식 회귀 테스트.
 * 실자금 차단·H4 전용·단일 술어 격리·사이징·전략 청산 전담을 고정한다.
 */
class H4TrendExpansionPaperIsolationTest {

    private static final String NAME = H4TrendExpansionStrategy.NAME;

    private VirtualBalanceRepository balanceRepo;
    private PaperPositionRepository positionRepo;
    private PaperOrderRepository orderRepo;
    private MarketDataCacheRepository marketDataCacheRepo;
    private PaperTradingService service;
    private final AtomicReference<PaperPositionEntity> savedPosition = new AtomicReference<>();

    @BeforeEach
    void setUp() {
        balanceRepo = mock(VirtualBalanceRepository.class);
        positionRepo = mock(PaperPositionRepository.class);
        orderRepo = mock(PaperOrderRepository.class);
        marketDataCacheRepo = mock(MarketDataCacheRepository.class);
        RiskManagementService risk = mock(RiskManagementService.class);
        when(risk.getExitRuleChecker()).thenReturn(new ExitRuleChecker(ExitRuleConfig.defaults()));
        when(positionRepo.save(any())).thenAnswer(inv -> {
            PaperPositionEntity p = inv.getArgument(0);
            savedPosition.set(p);
            return p;
        });
        when(orderRepo.save(any())).thenAnswer(inv -> inv.getArgument(0));
        when(balanceRepo.save(any())).thenAnswer(inv -> inv.getArgument(0));
        when(balanceRepo.findById(anyLong())).thenReturn(Optional.empty());
        service = new PaperTradingService(balanceRepo, positionRepo, orderRepo, marketDataCacheRepo,
                mock(TelegramNotificationService.class), mock(OptimisticRetry.class), mock(RulesetRegistry.class),
                mock(StrategyLogRepository.class), risk, mock(StrategyEnablementGate.class));
    }

    private static VirtualBalanceEntity session(String strategy, String timeframe) {
        return VirtualBalanceEntity.builder()
                .id(1L).strategyName(strategy).coinPair("KRW-ETH").timeframe(timeframe)
                .totalKrw(new BigDecimal("1000000")).availableKrw(new BigDecimal("1000000"))
                .initialCapital(new BigDecimal("1000000")).realizedPnl(BigDecimal.ZERO).totalFee(BigDecimal.ZERO)
                .investRatio(new BigDecimal("0.8")).maxHoldHours(1).status("RUNNING").startedAt(Instant.now())
                .build();
    }

    /** 닫힌 H4 봉 count 개 — 변동이 있어 ATR24 > 0 이다. */
    private static List<Candle> h4Candles(int count) {
        List<Candle> out = new ArrayList<>();
        Instant end = PaperTradingService.floorToH4BarStart(Instant.now()).minus(4, ChronoUnit.HOURS);
        for (int i = count - 1; i >= 0; i--) {
            double close = 1000 + 50 * Math.sin(i * 0.3) + (count - i);
            BigDecimal c = BigDecimal.valueOf(close).setScale(2, RoundingMode.HALF_UP);
            out.add(Candle.builder().time(end.minus(4L * i, ChronoUnit.HOURS))
                    .open(c).high(c.add(BigDecimal.TEN)).low(c.subtract(BigDecimal.TEN)).close(c)
                    .volume(BigDecimal.ONE).build());
        }
        return out;
    }

    @Test
    @DisplayName("(1) 카탈로그·실전 등급 매트릭스가 H4_TREND_EXPANSION 을 BLOCKED·H4 전용으로 분류해 LIVE/DYNAMIC 실자금 생성을 막는다")
    void catalogBlocksRealMoney() {
        StrategyCatalog.Entry entry = StrategyCatalog.find(NAME).orElseThrow();
        assertThat(entry.visibility()).isEqualTo(StrategyCatalog.Visibility.TRADABLE);
        assertThat(entry.readiness()).isEqualTo(LiveReadiness.BLOCKED);
        assertThat(entry.allowedTimeframes()).containsExactly("H4");
        assertThat(entry.recommendedCoins()).containsExactly("BTC", "ETH", "SOL", "XRP");
        StrategyLiveStatusRegistry registry = new StrategyLiveStatusRegistry();
        // isBlocked 는 LIVE(:441)·DYNAMIC(:564) 생성 경로에서 allowExperimentalLive 검사보다 먼저 무조건 예외를 던진다.
        assertThat(registry.isBlocked(NAME)).isTrue();
        assertThat(registry.isExperimental(NAME))
                .as("EXPERIMENTAL 이 아니므로 allowExperimentalLive=true 우회 대상이 아니다").isFalse();
        assertThat(StrategyRegistry.get(NAME)).isInstanceOf(H4TrendExpansionStrategy.class);
    }

    @Test
    @DisplayName("(2) StrategyEnablementGate 는 H4_TREND_EXPANSION 의 H1/M15 생성을 막고 H4 만 허용한다")
    void timeframeGateH4Only() {
        assertThatThrownBy(() -> StrategyEnablementGate.assertAllowedTimeframe(NAME, "H1"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> StrategyEnablementGate.assertAllowedTimeframe(NAME, "M15"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatCode(() -> StrategyEnablementGate.assertAllowedTimeframe(NAME, "H4")).doesNotThrowAnyException();
    }

    @Test
    @DisplayName("(3) isH4Trend 단일 술어는 기존 전략 세션에는 모두 false 다")
    void predicateIsolatesExistingSessions() {
        for (String other : List.of("DAILY_SMA20", "COMPOSITE_BREAKOUT", "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
                "COMPOSITE_MTF_MOMENTUM_CLOSED", "H4_SQUEEZE_BREAKOUT")) {
            assertThat(PaperTradingService.isH4Trend(session(other, "H1"))).as(other).isFalse();
        }
        assertThat(PaperTradingService.isH4Trend(null)).isFalse();
        assertThat(PaperTradingService.isH4Trend(session(NAME, "H4"))).isTrue();
    }

    @Test
    @DisplayName("(4) floorToH4BarStart 는 UTC 4시간 경계로 정확히 내림한다")
    void floorToH4() {
        assertThat(PaperTradingService.floorToH4BarStart(Instant.parse("2026-12-16T07:59:59Z")))
                .isEqualTo(Instant.parse("2026-12-16T04:00:00Z"));
        assertThat(PaperTradingService.floorToH4BarStart(Instant.parse("2026-12-16T08:00:00Z")))
                .isEqualTo(Instant.parse("2026-12-16T08:00:00Z"));
        assertThat(PaperTradingService.floorToH4BarStart(Instant.parse("2026-12-16T00:00:00.001Z")))
                .isEqualTo(Instant.parse("2026-12-16T00:00:00Z"));
        assertThat(PaperTradingService.floorToH4BarStart(Instant.parse("2026-12-15T23:30:00Z")))
                .isEqualTo(Instant.parse("2026-12-15T20:00:00Z"));
    }

    @Test
    @DisplayName("(5) H4_TREND_EXPANSION PAPER 매수는 computeTargetWeight 비중을 쓰고 손절가·익절가를 null 로 둔다")
    void buyUsesTargetWeightWithoutFixedStops() {
        VirtualBalanceEntity s = session(NAME, "H4");
        List<Candle> candles = h4Candles(300);
        BigDecimal price = candles.get(candles.size() - 1).getClose();
        double atr24 = H4TrendExpansionStrategy.calculateLatestIndicators(candles).orElseThrow().atr24();
        double weight = H4TrendExpansionStrategy.computeTargetWeight(price.doubleValue(), atr24);

        Boolean bought = ReflectionTestUtils.invokeMethod(service, "executeBuy",
                1L, "KRW-ETH", price, s, StrategySignal.buy(BigDecimal.TEN, "테스트"), candles, "TREND");

        assertThat(bought).isTrue();
        PaperPositionEntity pos = savedPosition.get();
        assertThat(pos.getStopLossPrice()).isNull();
        assertThat(pos.getTakeProfitPrice()).isNull();
        BigDecimal expected = new BigDecimal("1000000").multiply(BigDecimal.valueOf(weight)).setScale(2, RoundingMode.DOWN);
        assertThat(pos.getInvestedKrw()).isEqualByComparingTo(expected);
        assertThat(weight).isLessThan(0.8);
    }

    @Test
    @DisplayName("(6) H4_TREND_EXPANSION 보유 포지션의 전략 SELL(LL24/Chandelier)은 SignalExitGate 본전 차단 없이 청산된다")
    void strategySellBypassesSignalExitGate() {
        VirtualBalanceEntity s = session(NAME, "H4");
        List<Candle> candles = h4Candles(300);
        BigDecimal last = candles.get(candles.size() - 1).getClose();
        List<MarketDataCacheEntity> rows = candles.stream().map(c -> MarketDataCacheEntity.builder()
                .coinPair("KRW-ETH").timeframe("H4").time(c.getTime()).open(c.getOpen()).high(c.getHigh())
                .low(c.getLow()).close(c.getClose()).volume(c.getVolume()).build()).toList();
        when(marketDataCacheRepo.findCandles(anyString(), eq("H4"), any(), any())).thenReturn(rows);
        // 10분 전 진입·손익 0% — 일반 세션이면 SignalExitGate(최소 보유·본전 ±0.30%)가 SELL 을 막는다.
        PaperPositionEntity pos = PaperPositionEntity.builder().id(9L).sessionId(1L).coinPair("KRW-ETH").side("BUY")
                .entryPrice(last).avgPrice(last).size(BigDecimal.ONE).investedKrw(last)
                .positionFee(BigDecimal.ZERO).status("OPEN").openedAt(Instant.now().minusSeconds(600)).build();
        when(positionRepo.findBySessionIdAndCoinPairAndStatus(1L, "KRW-ETH", "OPEN")).thenReturn(Optional.of(pos));

        Strategy real = StrategyRegistry.get(NAME);
        StrategyRegistry.register(new Strategy() {
            public String getName() { return NAME; }
            public int getMinimumCandleCount() { return 10; }
            public StrategySignal evaluate(List<Candle> c, Map<String, Object> p) {
                assertThat(p).containsEntry("timeframe", "H4").containsEntry(H4TrendExpansionStrategy.PARAM_IN_POSITION, true);
                return StrategySignal.sell(BigDecimal.valueOf(100), "H4 추세 청산(LL24)");
            }
        });
        try {
            ReflectionTestUtils.invokeMethod(service, "runSessionStrategy", s);
        } finally {
            StrategyRegistry.register(real);
        }
        assertThat(pos.getStatus()).isEqualTo("CLOSED");
        assertThat(pos.getExitReason()).isEqualTo(ExitReason.STRATEGY_SIGNAL);
    }

    @Test
    @DisplayName("(7) H4 동기화만 900봉, 다른 타임프레임은 기존 520봉 그대로다")
    void syncCountH4Only() {
        assertThat(MarketDataSyncService.syncCandleCount("H4")).isEqualTo(900);
        assertThat(MarketDataSyncService.syncCandleCount("H1")).isEqualTo(520);
        assertThat(MarketDataSyncService.syncCandleCount("M15")).isEqualTo(520);
    }
}
