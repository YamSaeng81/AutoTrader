package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.selector.Ema200RegimeGate;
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
import java.util.function.IntFunction;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * Next Alpha #6 {@code H4_TREND_EXPANSION} PAPER 전체 실행 흐름(E2E) 격리·정합성 테스트.
 *
 * <p>실제 {@code PaperTradingService.runSessionStrategy} 경로를 저장소 목(mock)만 두고 그대로 태운다.
 * 시나리오 1·2 는 등록된 실제 전략 인스턴스로 신호를 내고, 대조군만 기존 전략명으로 신호를 고정한다.</p>
 */
class H4TrendExpansionEndToEndFlowTest {

    private static final String NAME = H4TrendExpansionStrategy.NAME;

    private VirtualBalanceRepository balanceRepo;
    private PaperPositionRepository positionRepo;
    private MarketDataCacheRepository cacheRepo;
    private PaperTradingService service;
    private final AtomicReference<PaperPositionEntity> saved = new AtomicReference<>();

    @BeforeEach
    void setUp() {
        balanceRepo = mock(VirtualBalanceRepository.class);
        positionRepo = mock(PaperPositionRepository.class);
        PaperOrderRepository orderRepo = mock(PaperOrderRepository.class);
        cacheRepo = mock(MarketDataCacheRepository.class);
        RiskManagementService risk = mock(RiskManagementService.class);
        when(risk.getExitRuleChecker()).thenReturn(new ExitRuleChecker(ExitRuleConfig.defaults()));
        when(positionRepo.save(any())).thenAnswer(inv -> {
            PaperPositionEntity p = inv.getArgument(0);
            saved.set(p);
            return p;
        });
        when(positionRepo.findBySessionIdAndCoinPairAndStatus(anyLong(), any(), any())).thenReturn(Optional.empty());
        when(orderRepo.save(any())).thenAnswer(inv -> inv.getArgument(0));
        when(balanceRepo.save(any())).thenAnswer(inv -> inv.getArgument(0));
        when(balanceRepo.findById(anyLong())).thenReturn(Optional.empty());
        service = new PaperTradingService(balanceRepo, positionRepo, orderRepo, cacheRepo,
                mock(TelegramNotificationService.class), mock(OptimisticRetry.class), mock(RulesetRegistry.class),
                mock(StrategyLogRepository.class), risk, mock(StrategyEnablementGate.class));
    }

    // ── 픽스처 ─────────────────────────────────────────────────────────────

    private static VirtualBalanceEntity session(String strategy, String coin, String tf) {
        return VirtualBalanceEntity.builder()
                .id(1L).strategyName(strategy).coinPair(coin).timeframe(tf)
                .totalKrw(new BigDecimal("1000000")).availableKrw(new BigDecimal("1000000"))
                .initialCapital(new BigDecimal("1000000")).realizedPnl(BigDecimal.ZERO).totalFee(BigDecimal.ZERO)
                .investRatio(new BigDecimal("0.8")).maxHoldHours(0).status("RUNNING").startedAt(Instant.now())
                .build();
    }

    /** 가장 최근 닫힌 H4 봉의 시작 시각. */
    private static Instant lastClosedBar() {
        return PaperTradingService.floorToH4BarStart(Instant.now()).minus(4, ChronoUnit.HOURS);
    }

    /** close(i) 와 반범위 range(i) 로 닫힌 H4 봉 n 개를 만든다. */
    private static List<Candle> bars(int n, IntFunction<Double> close, IntFunction<Double> halfRange) {
        List<Candle> out = new ArrayList<>();
        Instant last = lastClosedBar();
        for (int i = 0; i < n; i++) {
            BigDecimal c = BigDecimal.valueOf(close.apply(i)).setScale(4, RoundingMode.HALF_UP);
            BigDecimal r = BigDecimal.valueOf(halfRange.apply(i));
            out.add(Candle.builder().time(last.minus(4L * (n - 1 - i), ChronoUnit.HOURS))
                    .open(c).high(c.add(r)).low(c.subtract(r)).close(c).volume(BigDecimal.ONE).build());
        }
        return out;
    }

    private void cache(String coin, List<Candle> candles) {
        List<MarketDataCacheEntity> rows = candles.stream().map(c -> MarketDataCacheEntity.builder()
                .coinPair(coin).timeframe("H4").time(c.getTime()).open(c.getOpen()).high(c.getHigh())
                .low(c.getLow()).close(c.getClose()).volume(c.getVolume()).build()).toList();
        when(cacheRepo.findCandles(eq(coin), eq("H4"), any(), any())).thenReturn(rows);
    }

    /** ETH: 2000 횡보 → 1000 급락 → 1350 회복, 마지막 12봉 변동성 확장 — EMA180 < close < EMA200, HH48 돌파. */
    private static List<Candle> ethBreakoutBelowEma200() {
        return bars(900, i -> i < 700 ? 2000.0 : i < 800 ? 2000.0 - 10.0 * (i - 700) : 1000.0 + 350.0 * (i - 800) / 99.0,
                i -> i >= 888 ? 60.0 : 5.0);
    }

    /** BTC: 꾸준한 상승 — 종가 > EMA180 (상승 레짐). */
    private static List<Candle> btcBull() {
        return bars(900, i -> 1000.0 + i, i -> 5.0);
    }

    /** 300봉 1000 횡보 후 마지막 봉이 980 으로 LL24 를 하향 이탈. */
    private static List<Candle> ll24Break() {
        return bars(300, i -> i == 299 ? 980.0 : 1000.0 + (i % 2 == 0 ? 1.0 : -1.0), i -> 5.0);
    }

    private PaperPositionEntity openPosition(BigDecimal avg, Instant openedAt) {
        PaperPositionEntity pos = PaperPositionEntity.builder().id(9L).sessionId(1L).coinPair("KRW-ETH").side("BUY")
                .entryPrice(avg).avgPrice(avg).size(BigDecimal.ONE).investedKrw(avg)
                .positionFee(BigDecimal.ZERO).status("OPEN").openedAt(openedAt).build();
        when(positionRepo.findBySessionIdAndCoinPairAndStatus(1L, "KRW-ETH", "OPEN")).thenReturn(Optional.of(pos));
        return pos;
    }

    private void run(VirtualBalanceEntity s) {
        ReflectionTestUtils.invokeMethod(service, "runSessionStrategy", s);
    }

    /** 기존 전략명을 잠시 고정 신호 스텁으로 바꿔 실행하고 원래 인스턴스를 복원한다. */
    private void runWithStub(String name, StrategySignal signal, VirtualBalanceEntity s) {
        Strategy real = StrategyRegistry.get(name);
        StrategyRegistry.register(new Strategy() {
            public String getName() { return name; }
            public int getMinimumCandleCount() { return 10; }
            public StrategySignal evaluate(List<Candle> c, Map<String, Object> p) { return signal; }
        });
        try {
            run(s);
        } finally {
            StrategyRegistry.register(real);
        }
    }

    // ── 시나리오 ───────────────────────────────────────────────────────────

    @Test
    @DisplayName("1) EMA180 < 종가 < EMA200 에서도 전략 자체 규칙 충족 시 실제 진입 경로로 매수되고 손절가·익절가는 null 이다")
    void entryBypassesEma200AndUsesTargetWeight() {
        List<Candle> eth = ethBreakoutBelowEma200();
        cache("KRW-ETH", eth);
        cache("KRW-BTC", btcBull());
        // 전제: 기존 EMA200 게이트라면 차단되는 조건이며, 전략 자체 진입 규칙은 충족한다.
        var ind = H4TrendExpansionStrategy.calculateLatestIndicators(eth).orElseThrow();
        double close = eth.get(eth.size() - 1).getClose().doubleValue();
        assertThat(Ema200RegimeGate.allowsBuy(eth, "KRW-ETH")).as("종가가 EMA200 이하").isFalse();
        assertThat(close).isGreaterThan(ind.ema180()).isGreaterThan(ind.hh48Prev());
        assertThat(ind.atr12()).isGreaterThan(1.15 * ind.atr72());

        run(session(NAME, "KRW-ETH", "H4"));

        PaperPositionEntity pos = saved.get();
        assertThat(pos).as("전략 BUY 가 EMA200 게이트를 우회해 체결").isNotNull();
        assertThat(pos.getStatus()).isEqualTo("OPEN");
        assertThat(pos.getStopLossPrice()).isNull();
        assertThat(pos.getTakeProfitPrice()).isNull();
        double weight = H4TrendExpansionStrategy.computeTargetWeight(close, ind.atr24());
        assertThat(pos.getInvestedKrw()).isEqualByComparingTo(
                new BigDecimal("1000000").multiply(BigDecimal.valueOf(weight)).setScale(2, RoundingMode.DOWN));
    }

    @Test
    @DisplayName("2-a) 진입 체결 봉(entryBarTime 과 같은 H4 봉)에서는 LL24 이탈이어도 청산하지 않는다")
    void noExitOnEntryBar() {
        List<Candle> eth = ll24Break();
        cache("KRW-ETH", eth);
        BigDecimal last = eth.get(eth.size() - 1).getClose();
        PaperPositionEntity pos = openPosition(last, lastClosedBar().plusSeconds(60));

        run(session(NAME, "KRW-ETH", "H4"));

        assertThat(pos.getStatus()).isEqualTo("OPEN");
    }

    @Test
    @DisplayName("2-b) 다음 H4 봉의 LL24 SELL 은 본전 구간(±0.30%)이어도 SignalExitGate 에 막히지 않고 청산된다")
    void ll24ExitBypassesSignalExitGate() {
        List<Candle> eth = ll24Break();
        cache("KRW-ETH", eth);
        BigDecimal last = eth.get(eth.size() - 1).getClose();
        // 직전 봉에 진입, 평균가 = 현재 종가 → 손익 0% (일반 세션이면 본전 차단 대상)
        PaperPositionEntity pos = openPosition(last, lastClosedBar().minus(4, ChronoUnit.HOURS).plusSeconds(60));

        run(session(NAME, "KRW-ETH", "H4"));

        assertThat(pos.getStatus()).isEqualTo("CLOSED");
        assertThat(pos.getExitReason()).isEqualTo(ExitReason.STRATEGY_SIGNAL);
    }

    @Test
    @DisplayName("3) 대조군 EMA_CROSS 는 같은 경로에서 EMA200 게이트로 BUY 가 막히고 본전 구간 SELL 은 SignalExitGate 에 막힌다")
    void controlStrategyKeepsGates() {
        VirtualBalanceEntity control = session("EMA_CROSS", "KRW-ETH", "H4");
        assertThat(PaperTradingService.isH4Trend(control)).isFalse();
        assertThat(Ema200RegimeGate.isExempt("EMA_CROSS")).isFalse();

        // (a) EMA200 아래 BUY → 차단, 포지션 저장 없음
        cache("KRW-ETH", ethBreakoutBelowEma200());
        cache("KRW-BTC", btcBull());
        runWithStub("EMA_CROSS", StrategySignal.buy(BigDecimal.TEN, "대조군 BUY"), control);
        verify(positionRepo, never()).save(any());

        // (b) 본전 구간 SELL → SignalExitGate 차단, 포지션 유지
        List<Candle> eth = ll24Break();
        cache("KRW-ETH", eth);
        BigDecimal last = eth.get(eth.size() - 1).getClose();
        PaperPositionEntity pos = openPosition(last, lastClosedBar().minus(4, ChronoUnit.HOURS).plusSeconds(60));
        pos.setStopLossPrice(last.multiply(new BigDecimal("0.5")));
        pos.setTakeProfitPrice(last.multiply(new BigDecimal("2")));
        runWithStub("EMA_CROSS", StrategySignal.sell(BigDecimal.valueOf(100), "대조군 SELL"), session("EMA_CROSS", "KRW-ETH", "H4"));
        assertThat(pos.getStatus()).isEqualTo("OPEN");
    }

    @Test
    @DisplayName("4) KRW-BTC:H4 는 H4_TREND_EXPANSION PAPER 세션이 RUNNING 일 때만 수집 대상에 추가되고 H4 동기화는 900봉이다")
    void syncTargetsIsolation() {
        VirtualBalanceRepository repo = mock(VirtualBalanceRepository.class);
        MarketDataSyncService sync = new MarketDataSyncService(repo, mock(MarketDataUpsertService.class),
                mock(MarketDataCacheRepository.class), mock(LiveTradingSessionRepository.class));

        when(repo.findByStatusOrderByStartedAtAsc("RUNNING"))
                .thenReturn(List.of(session("COMPOSITE_BREAKOUT", "KRW-ETH", "H4"), session("DAILY_SMA20", "KRW-SOL", "H1")));
        assertThat(sync.collectionTargets()).extracting(p -> p[0] + ":" + p[1])
                .containsExactly("KRW-ETH:H4", "KRW-SOL:H1")
                .doesNotContain("KRW-BTC:H4");

        when(repo.findByStatusOrderByStartedAtAsc("RUNNING"))
                .thenReturn(List.of(session(NAME, "KRW-ETH", "H4")));
        assertThat(sync.collectionTargets()).extracting(p -> p[0] + ":" + p[1])
                .containsExactly("KRW-BTC:H4", "KRW-ETH:H4");

        assertThat(MarketDataSyncService.syncCandleCount("H4")).isEqualTo(900);
        assertThat(MarketDataSyncService.syncCandleCount("H1")).isEqualTo(520);
    }
}
