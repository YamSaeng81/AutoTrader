package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.util.TickCandleCache;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.test.util.ReflectionTestUtils;

import java.lang.reflect.Method;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.*;

class PaperMarketDataProviderPhase2Test {

    private static final Instant T = Instant.parse("2026-12-28T00:00:00Z");

    private MarketDataCacheRepository repo;
    private PaperMarketDataProvider provider;

    @BeforeEach
    void setUp() {
        TickCandleCache.end();
        repo = mock(MarketDataCacheRepository.class);
        when(repo.findCandles(anyString(), anyString(), any(), any())).thenReturn(List.of());
        provider = new PaperMarketDataProvider(repo);
    }

    @AfterEach
    void tearDown() {
        TickCandleCache.end();
    }

    private static Candle candle(Instant t) {
        return Candle.builder().time(t).open(BigDecimal.ONE).high(BigDecimal.ONE)
                .low(BigDecimal.ONE).close(BigDecimal.ONE).volume(BigDecimal.ONE).build();
    }

    private static MarketDataCacheEntity entity(Instant t, String close) {
        return MarketDataCacheEntity.builder().time(t).open(BigDecimal.ONE).high(BigDecimal.TEN)
                .low(BigDecimal.ONE).close(new BigDecimal(close)).volume(BigDecimal.valueOf(3)).build();
    }

    private static EntryClock fixed(Instant t) {
        EntryClock c = mock(EntryClock.class);
        when(c.now()).thenReturn(t);
        return c;
    }

    @Test
    void closedCandleSliceAt_keepsClosedAndCutsInProgressBar() {
        List<Candle> closed = List.of(candle(T.minus(2, ChronoUnit.HOURS)), candle(T.minus(1, ChronoUnit.HOURS)));
        assertThat(provider.closedCandleSliceAt(closed, "H1", T)).hasSize(2);
        List<Candle> open = List.of(candle(T.minus(1, ChronoUnit.HOURS)), candle(T.minus(30, ChronoUnit.MINUTES)));
        assertThat(provider.closedCandleSliceAt(open, "H1", T)).hasSize(1);
    }

    @Test
    void closedCandleSliceAt_boundaries() {
        assertThat(provider.closedCandleSliceAt(null, "H1", T)).isEmpty();
        List<Candle> one = List.of(candle(T));
        assertThat(provider.closedCandleSliceAt(one, "H1", T)).isSameAs(one);
    }

    @Test
    void judgeNow_fixedClockOrSystemUtc() {
        assertThat(provider.judgeNow(fixed(T))).isEqualTo(T);
        ReflectionTestUtils.setField(provider, "entryClock", fixed(T));
        assertThat(provider.judgeNow()).isEqualTo(T);
        Instant before = Instant.now();
        Instant got = provider.judgeNow(null);
        assertThat(got).isBetween(before, Instant.now());
    }

    @Test
    void fetchRecentCandles_windowAndMapping() {
        when(repo.findCandles(eq("KRW-ETH"), eq("M5"), any(), any())).thenReturn(List.of(entity(T, "123")));
        List<Candle> got = provider.fetchRecentCandles("KRW-ETH", "M5", T, 10);
        verify(repo).findCandles("KRW-ETH", "M5", T.minus(50, ChronoUnit.MINUTES), T);
        assertThat(got).hasSize(1);
        Candle c = got.get(0);
        assertThat(c.getTime()).isEqualTo(T);
        assertThat(c.getClose()).isEqualByComparingTo("123");
        assertThat(c.getHigh()).isEqualByComparingTo("10");
        assertThat(c.getVolume()).isEqualByComparingTo("3");
    }

    @Test
    void h4TrendCandlesFor_900BarWindowAndAlignedKeySeparation() {
        TickCandleCache.begin();
        provider.h4TrendCandlesFor("KRW-BTC", "H4", true, fixed(T));
        long bars = H4TrendExpansionStrategy.RECOMMENDED_EMA_WARMUP_BARS;
        verify(repo).findCandles("KRW-BTC", "H4", T.minus(bars * 240, ChronoUnit.MINUTES), T);
        provider.h4TrendCandlesFor("KRW-BTC", "H4", true, fixed(T));
        verify(repo, times(1)).findCandles(anyString(), anyString(), any(), any());   // 같은 키는 캐시
        provider.h4TrendCandlesFor("KRW-BTC", "H4", false, null);
        verify(repo, times(2)).findCandles(anyString(), anyString(), any(), any());   // 비선택 키는 분리
    }

    @Test
    void fetchBtcH1MacroCandles_600HourWindowAndKeySeparation() {
        TickCandleCache.begin();
        provider.fetchBtcH1MacroCandles(true, T);
        verify(repo).findCandles("KRW-BTC", "H1", T.minus(600, ChronoUnit.HOURS), T);
        provider.fetchBtcH1MacroCandles(true, T);
        provider.fetchBtcH1MacroCandles(false, T);
        verify(repo, times(2)).findCandles(anyString(), anyString(), any(), any());
    }

    @Test
    void freshCandlesAndBtcGate_guardBranches() {
        List<Candle> own = List.of(candle(T));
        assertThat(provider.freshCandles("KRW-ETH", "H1", own, null)).isSameAs(own);
        CandleFreshnessGuard guard = mock(CandleFreshnessGuard.class);
        when(guard.filter("PAPER", "KRW-ETH", "H1", own)).thenReturn(List.of());
        assertThat(provider.freshCandles("KRW-ETH", "H1", own, guard)).isEmpty();

        provider.btcMarketGate("KRW-BTC", "H1", own, guard);
        verify(guard).btcGate(eq("PAPER"), eq("H1"), eq(own), any());
        assertThat(provider.btcMarketGate("KRW-BTC", "H1", own, null)).isNotNull();
    }

    @Test
    void fetchCurrentPrice_dbCloseOrZero() {
        assertThat(provider.fetchCurrentPrice("KRW-ETH", null)).isEqualByComparingTo(BigDecimal.ZERO);
        when(repo.findCandles(eq("KRW-ETH"), eq("M1"), any(), any()))
                .thenReturn(List.of(entity(T, "1"), entity(T.plusSeconds(60), "777")));
        assertThat(provider.fetchCurrentPrice("KRW-ETH", null)).isEqualByComparingTo("777");
    }

    @Test
    void paperTradingService_tenArgFallbackRespectsReflectedEntryClock() throws Exception {
        PaperTradingService service = new PaperTradingService(null, null, null, repo, null, null, null, null, null, null);
        ReflectionTestUtils.setField(service, "entryClock", fixed(T));
        Method judge = PaperTradingService.class.getDeclaredMethod("judgeNow");
        judge.setAccessible(true);
        assertThat(judge.invoke(service)).isEqualTo(T);

        Method aligned = PaperTradingService.class.getDeclaredMethod("alignedCandlesFor", String.class, String.class);
        aligned.setAccessible(true);
        TickCandleCache.begin();
        aligned.invoke(service, "KRW-ETH", "H1");
        ArgumentCaptor<Instant> to = ArgumentCaptor.forClass(Instant.class);
        verify(repo).findCandles(eq("KRW-ETH"), eq("H1"), any(), to.capture());
        assertThat(to.getValue()).isEqualTo(T);
    }
}
