package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.util.TickCandleCache;
import com.cryptoautotrader.api.util.TimeframeUtils;
import com.cryptoautotrader.api.util.TradingConstants;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.exchange.upbit.UpbitCandleCollector;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;

/**
 * PAPER 시세·캔들 공급 (PaperTradingService 분해 Phase 2).
 *
 * <p>캐시 키·조회 창·마감봉 절단·판단 시계는 분리 전 {@code PaperTradingService} 와 바이트 단위로 같다.
 * 선택 의존성(시계·최신성 판정·업비트 클라이언트)은 인자로 덮어쓸 수 있어, 호출 서비스의 필드
 * ({@code ReflectionTestUtils} 주입 포함)를 그대로 존중한다.</p>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class PaperMarketDataProvider {

    private static final int CANDLE_LOOKBACK = TradingConstants.CANDLE_LOOKBACK;

    private final MarketDataCacheRepository marketDataCacheRepo;

    @Autowired(required = false)
    private CandleFreshnessGuard candleFreshnessGuard;

    @Autowired(required = false)
    private UpbitRestClient upbitRestClient;

    @Autowired(required = false)
    private EntryClock entryClock;

    // ── 판단 시계 ──

    public Instant judgeNow() {
        return judgeNow(entryClock);
    }

    public Instant judgeNow(EntryClock clock) {
        return clock != null ? clock.now() : Instant.now();
    }

    // ── 캔들 조회 ──

    public List<Candle> candlesFor(String coinPair, String timeframe) {
        return TickCandleCache.get(coinPair, timeframe, () -> fetchRecentCandles(coinPair, timeframe));
    }

    public List<Candle> h4TrendCandlesFor(String coinPair, String timeframe, boolean aligned) {
        return h4TrendCandlesFor(coinPair, timeframe, aligned, entryClock);
    }

    /** H4 추세 전용 900봉 조회 — 전용 캐시 키로 기존 500봉 캐시와 분리한다. */
    public List<Candle> h4TrendCandlesFor(String coinPair, String timeframe, boolean aligned, EntryClock clock) {
        String key = timeframe + (aligned ? "@h4trend900@판단시계" : "@h4trend900");
        Instant to = aligned ? judgeNow(clock) : Instant.now();
        return TickCandleCache.get(coinPair, key, () -> fetchRecentCandles(coinPair, timeframe, to,
                com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.RECOMMENDED_EMA_WARMUP_BARS));
    }

    public List<Candle> alignedCandlesFor(String coinPair, String timeframe) {
        return alignedCandlesFor(coinPair, timeframe, entryClock);
    }

    /** 선택 모드(LIVE_ALIGNED) 캔들 — 조회 상한을 판단 시계로 둔다(v1.155 §3). */
    public List<Candle> alignedCandlesFor(String coinPair, String timeframe, EntryClock clock) {
        return TickCandleCache.get(coinPair, timeframe + "@판단시계", () -> fetchRecentCandles(coinPair, timeframe, judgeNow(clock)));
    }

    /** F1(BTC 매크로 480H/168H SMA) 전용 600봉 조회 — 전용 캐시 키로 기존 500봉 캐시와 분리한다. */
    public List<Candle> fetchBtcH1MacroCandles(boolean aligned, Instant to) {
        String cacheKey = aligned ? "H1@entryFilter600@판단시계" : "H1@entryFilter600";
        return TickCandleCache.get("KRW-BTC", cacheKey, () -> {
            Instant from = to.minus(600, ChronoUnit.HOURS);
            return marketDataCacheRepo.findCandles("KRW-BTC", "H1", from, to).stream()
                    .map(PaperMarketDataProvider::toCandle)
                    .toList();
        });
    }

    public List<Candle> fetchRecentCandles(String coinPair, String timeframe) {
        return fetchRecentCandles(coinPair, timeframe, Instant.now());
    }

    public List<Candle> fetchRecentCandles(String coinPair, String timeframe, Instant to) {
        return fetchRecentCandles(coinPair, timeframe, to, CANDLE_LOOKBACK);
    }

    public List<Candle> fetchRecentCandles(String coinPair, String timeframe, Instant to, int lookback) {
        Instant from = to.minus((long) lookback * TimeframeUtils.toMinutes(timeframe), ChronoUnit.MINUTES);
        // MarketDataSyncService 가 미리 DB에 저장한 캔들만 사용
        return marketDataCacheRepo.findCandles(coinPair, timeframe, from, to).stream()
                .map(PaperMarketDataProvider::toCandle)
                .toList();
    }

    private static Candle toCandle(MarketDataCacheEntity c) {
        return Candle.builder()
                .time(c.getTime()).open(c.getOpen()).high(c.getHigh())
                .low(c.getLow()).close(c.getClose()).volume(c.getVolume())
                .build();
    }

    // ── 최신성·BTC 게이트 ──

    public List<Candle> freshCandles(String coinPair, String timeframe, List<Candle> candles) {
        return freshCandles(coinPair, timeframe, candles, candleFreshnessGuard);
    }

    public List<Candle> freshCandles(String coinPair, String timeframe, List<Candle> candles, CandleFreshnessGuard guard) {
        return guard == null ? candles : guard.filter("PAPER", coinPair, timeframe, candles);
    }

    public BtcMarketGuard.Result btcMarketGate(String coinPair, String timeframe, List<Candle> ownCandles) {
        return btcMarketGate(coinPair, timeframe, ownCandles, candleFreshnessGuard);
    }

    public BtcMarketGuard.Result btcMarketGate(String coinPair, String timeframe, List<Candle> ownCandles,
                                               CandleFreshnessGuard guard) {
        List<Candle> btc = "KRW-BTC".equals(coinPair) ? ownCandles : candlesFor("KRW-BTC", timeframe);
        List<Candle> closedBtc = closedCandleSlice(btc, timeframe);
        return guard == null
                ? CandleFreshnessGuard.btcGate(timeframe, btc, closedBtc, Instant.now())
                : guard.btcGate("PAPER", timeframe, btc, closedBtc);
    }

    // ── 마감봉 절단 ──

    public List<Candle> closedCandleSlice(List<Candle> candles, String timeframe) {
        return closedCandleSliceAt(candles, timeframe, Instant.now());
    }

    public List<Candle> closedCandleSliceAt(List<Candle> candles, String timeframe, Instant now) {
        if (candles == null || candles.size() < 2) return candles == null ? List.of() : candles;
        long periodMin = TimeframeUtils.toMinutes(timeframe);
        Instant lastTime = candles.get(candles.size() - 1).getTime();
        boolean closed = !lastTime.plus(periodMin, ChronoUnit.MINUTES).isAfter(now);
        return closed ? candles : candles.subList(0, candles.size() - 1);
    }

    // ── 현재가 ──

    public BigDecimal fetchCurrentPrice(String coinPair) {
        return fetchCurrentPrice(coinPair, upbitRestClient);
    }

    public BigDecimal fetchCurrentPrice(String coinPair, UpbitRestClient client) {
        // DB에서 가장 최근 M1 캔들 조회
        Instant now = Instant.now();
        Instant from = now.minus(5, ChronoUnit.MINUTES);
        List<MarketDataCacheEntity> recent = marketDataCacheRepo.findCandles(coinPair, "M1", from, now);
        if (!recent.isEmpty()) {
            return recent.get(recent.size() - 1).getClose();
        }
        // M1 캔들이 없으면 주입된 UpbitRestClient 통해 폴백 조회
        if (client != null) {
            try {
                UpbitCandleCollector collector = new UpbitCandleCollector(client);
                List<Candle> candles = collector.fetchCandles(coinPair, "M1", from, now);
                if (!candles.isEmpty()) {
                    return candles.get(candles.size() - 1).getClose();
                }
            } catch (Exception e) {
                log.warn("현재가 조회 실패: {}", e.getMessage());
            }
        }
        return BigDecimal.ZERO;
    }
}
