package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.util.TimeframeUtils;
import com.cryptoautotrader.exchange.upbit.UpbitCandleCollector;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * 모의투자/실거래 공통 시장 데이터 동기화 서비스.
 * RUNNING 세션에서 고유 (coinPair, timeframe) 조합만 추출해
 * Upbit API를 1회 호출하고 candle_data 테이블에 upsert한다.
 * PaperTradingService 는 이 데이터를 DB에서 읽기만 한다.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class MarketDataSyncService {

    /**
     * pair당 동기화할 캔들 개수.
     *
     * <p><b>반드시 소비 측 lookback 이상이어야 한다</b> — {@code PaperTradingService.CANDLE_LOOKBACK}과
     * {@code LiveTradingService.CANDLE_LOOKBACK}이 500이고, EMA200 계열 전략은 닫힌 캔들 201개
     * 이상을 요구한다. 2026-08-06 이전 값 120은 이 둘 모두에 미달이라, <b>이력이 없는 신규 코인으로
     * 세션을 만들면 캔들이 120개만 쌓여 EMA200 전략이 구조적으로 신호를 낼 수 없었다</b>
     * (운영 실측: market_data_cache H1에 BTC·ETH만 2,305건이고 나머지는 수백 건에 stale).</p>
     *
     * <p>소비 측은 항상 "최근 500개 구간"만 조회하므로, 이 값이 500 이상이면 과거 데이터에 갭이
     * 있어도 평가 구간은 연속으로 채워진다. UpbitCandleCollector가 200개 단위로 페이지네이션하므로
     * pair당 3회 호출이 된다(10코인 = 30회/분, 업비트 공개 API 한도에 여유).</p>
     */
    private static final int SYNC_CANDLE_COUNT = 520;

    /**
     * H4 한정 동기화 캔들 수 — Next Alpha #6 {@code H4_TREND_EXPANSION} EMA180 워밍업 창
     * ({@link com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy#RECOMMENDED_EMA_WARMUP_BARS}).
     * H1/M15 등 다른 타임프레임은 {@link #SYNC_CANDLE_COUNT} 그대로다.
     */
    static final int H4_SYNC_CANDLE_COUNT =
            com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.RECOMMENDED_EMA_WARMUP_BARS;

    /** 타임프레임별 전체 동기화 캔들 수 — H4 만 900봉, 나머지는 기존 520봉. */
    static int syncCandleCount(String timeframe) {
        return "H4".equals(timeframe) ? Math.max(SYNC_CANDLE_COUNT, H4_SYNC_CANDLE_COUNT) : SYNC_CANDLE_COUNT;
    }

    private final VirtualBalanceRepository balanceRepo;
    private final MarketDataUpsertService upsertService;
    private final MarketDataCacheRepository marketDataCacheRepo;
    private final LiveTradingSessionRepository liveTradingSessionRepository;

    /** EngineConfig Bean — API 키 없이도 공개 캔들 API 사용 가능 */
    @Autowired(required = false)
    private UpbitRestClient upbitRestClient;

    /** 활성 위험 관문이 요구하는 캔들(BTC 급락 관문의 KRW-BTC) — 세션 구성과 무관하게 수집한다 (2026-10-15 리뷰 8회차 후속). */
    @Autowired(required = false)
    private RiskGateDataRequirements riskGateData;

    /**
     * 60초마다 실행. PaperTradingService.runStrategy() 보다
     * initialDelay 만큼 먼저 실행되어 데이터를 준비한다.
     */
    /**
     * 🔴 2026-09-28: {@code @Transactional} 을 **떼어냈다.**
     *
     * <p>종전에는 이 메서드 하나가 트랜잭션이라 (1) REST 호출과 rate-limit sleep 이 트랜잭션
     * 안에서 일어나 그 구간 내내 행 잠금·커넥션을 붙잡았고, (2) UPDATE 가 커밋 시점 flush 에
     * 몰려 한 행의 잠금 대기가 아래 per-pair try/catch 를 지나쳐 **그 회차의 모든 코인 쓰기를
     * 함께 롤백**시켰다(2026-09-28 잠금 시험에서 관측 — 실패가 syncPair 의 catch 가 아니라
     * SchedulerConfig errorHandler 에 잡혔다).
     *
     * <p>이제 저장만 {@link MarketDataUpsertService#upsert} 가 **코인별 짧은 트랜잭션**으로
     * 처리하므로, 커밋 실패도 코인 단위로 잡히고 다음 코인으로 진행한다.
     * 세션 목록 조회는 읽기뿐이라 트랜잭션이 필요하지 않다.
     */
    @Scheduled(fixedDelay = 60_000)
    public void syncMarketData() {
        List<String[]> pairs = collectionTargets();
        if (pairs.isEmpty()) return;

        log.debug("시장 데이터 동기화 시작: {} 종목", pairs.size());
        for (String[] pair : pairs) {
            try {
                syncPair(pair[0], pair[1]);
            } catch (Exception e) {
                log.error("시장 데이터 동기화 실패: {} {} - {}", pair[0], pair[1], e.getMessage());
            }
        }
    }

    /** 이번 회차의 수집 대상 (coinPair, timeframe) — 중복 없음, 위험 관문 요구가 먼저. */
    List<String[]> collectionTargets() {
        // RUNNING 세션에서 고유 (coinPair:timeframe) 추출 — 모의투자 + 실전매매 모두 포함
        List<String[]> rawPairs = new ArrayList<>();
        // 🔴 위험 관문이 요구하는 캔들을 먼저 — 세션이 그 코인을 거래하지 않아도 관문이 판정할 수 있어야 한다.
        if (riskGateData != null) rawPairs.addAll(riskGateData.requiredCandles());
        List<com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity> runningPaper =
                balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING");
        if (runningPaper.stream().anyMatch(MarketDataSyncService::needsBtcH1ForEntryFilter)) {
            rawPairs.add(new String[]{RiskGateDataRequirements.BTC, "H1"});
        }
        // Next Alpha #6: H4_TREND_EXPANSION PAPER 세션은 BTC H4 레짐 판정에 KRW-BTC H4 캔들이 필요하다.
        if (runningPaper.stream().anyMatch(MarketDataSyncService::isH4TrendSession)) {
            rawPairs.add(new String[]{RiskGateDataRequirements.BTC, "H4"});
        }
        runningPaper.forEach(s -> rawPairs.add(new String[]{s.getCoinPair(), s.getTimeframe()}));
        liveTradingSessionRepository.findByStatus("RUNNING")
                .forEach(s -> rawPairs.add(new String[]{s.getCoinPair(), s.getTimeframe()}));
        // 🔴 N08 (2026-11-02): 제한시험(SID 203)은 12-01 최초 시작까지 CREATED 다. 다른 H1 매매 세션이 모두 멈추자 KRW-BTC H1 수집이
        //    끊겨 완료 봉이 멈췄다(11-02 11:20 KST 운영 재현). 최초 시작 전 제한시험의 캔들만 수집한다 — 평가·회차·예약·주문은 RUNNING 에서만.
        //    일반 CREATED 세션은 넣지 않는다.
        liveTradingSessionRepository.findByStatus("CREATED").stream()
                .filter(MarketDataSyncService::isPreStartLimitedTest)
                .forEach(s -> rawPairs.add(new String[]{s.getCoinPair(), s.getTimeframe()}));

        Set<String> seen = new HashSet<>();
        return rawPairs.stream()
                .filter(p -> seen.add(p[0] + ":" + p[1]))
                .collect(Collectors.toList());
    }

    /** 최초 시작 전 제한시험 — REAL·{@code DAILY_SMA20}·KRW-BTC·H1·{@code started_at} 없음 (N08). */
    static boolean isPreStartLimitedTest(LiveTradingSessionEntity s) {
        return "REAL".equals(s.getSessionType())
                && LiveTradingService.LIMITED_TEST_STRATEGIES.contains(s.getStrategyType())
                && RiskGateDataRequirements.BTC.equals(s.getCoinPair())
                && "H1".equals(s.getTimeframe())
                && s.getStartedAt() == null;
    }

    /** {@code H4_TREND_EXPANSION} PAPER 세션인지 판정한다 (BTC H4 자동 수집 대상). */
    static boolean isH4TrendSession(com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity s) {
        return com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.NAME.equals(s.getStrategyName());
    }

    /** PAPER 세션이 옵트인 진입 품질 필터 F1(BTC 매크로 480H/168H SMA)을 켰는지 판정한다. */
    static boolean needsBtcH1ForEntryFilter(com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity s) {
        var ef = com.cryptoautotrader.core.risk.EntryFilterProfile.fromMap(s.getStrategyParams());
        return ef != null && ef.blockBtcBearMacro();
    }

    /**
     * 갱신 갭 조회 시 안전하게 겹쳐서 다시 받는 캔들 수 — 거래소 쪽 늦은 정정(체결 재계산 등)을
     * 놓치지 않기 위한 여유분. upsert(PK: time+coinPair+timeframe)라 겹쳐도 중복이 안 생긴다.
     */
    private static final int GAP_SYNC_OVERLAP_CANDLES = 5;

    private void syncPair(String coinPair, String timeframe) {
        if (upbitRestClient == null) {
            log.warn("UpbitRestClient Bean 미등록 — 시장 데이터 동기화 건너뜀: {} {}", coinPair, timeframe);
            return;
        }

        Instant to = Instant.now();
        Instant fullFrom = to.minus(syncCandleCount(timeframe) * TimeframeUtils.toMinutes(timeframe), ChronoUnit.MINUTES);

        // ── 2026-08-25: 매 실행마다 520개 전량 재수집하던 것을 "마지막 저장 이후 갭만" 으로 축소.
        // 이 서비스가 60초마다 도는데, H1은 1시간에 1개, M15는 15분에 1개만 늘어난다 — 그런데도
        // 매번 코인당 최대 3페이지(520/200)를 REST로 재요청했다. 앱 전체가 Upbit 호출을
        // 하나의 공유 스로틀(초당 ~9회)로 직렬화하는 구조라(UpbitRestClient.throttle), 이 낭비가
        // DynamicTradingService.tick() 등 다른 소비자의 API 호출을 대기열 뒤로 밀어내
        // 사이클이 수 분씩 지연되는 원인이었다. 이미 데이터가 있으면 마지막 저장 시각에서
        // 살짝(GAP_SYNC_OVERLAP_CANDLES) 겹쳐서만 받는다 — 데이터가 없거나(첫 동기화) 공백이
        // SYNC_CANDLE_COUNT 범위를 넘겨 벌어졌으면(장기 다운타임 등) 기존처럼 전체를 받는다.
        Instant lastStored = marketDataCacheRepo.findMaxTime(coinPair, timeframe);
        Instant from = fullFrom;
        if (lastStored != null) {
            Instant gapFrom = lastStored.minus(
                    GAP_SYNC_OVERLAP_CANDLES * TimeframeUtils.toMinutes(timeframe), ChronoUnit.MINUTES);
            if (gapFrom.isAfter(fullFrom)) {
                from = gapFrom;
            }
        }

        // ── 수집: 트랜잭션 밖 ────────────────────────────────────────────────
        //    REST 호출과 rate-limit sleep 이 트랜잭션 안에 있으면 그 구간 내내 잠금·커넥션을
        //    붙잡는다. 이 메서드는 이제 트랜잭션이 아니다.
        UpbitCandleCollector collector = new UpbitCandleCollector(upbitRestClient);
        List<Candle> candles = collector.fetchCandles(coinPair, timeframe, from, to);

        if (candles.isEmpty()) {
            log.warn("캔들 수신 없음: {} {}", coinPair, timeframe);
            return;
        }

        // ── 저장: 이 코인만의 짧은 트랜잭션 ─────────────────────────────────
        //    별도 빈(프록시)을 거치므로 커밋이 이 호출에서 끝난다 → 커밋 실패도 호출자의
        //    per-pair catch 가 포착하고 다음 코인으로 진행한다.
        //    JPA merge: 동일 PK(time+coinPair+timeframe) 존재 시 UPDATE, 없으면 INSERT.
        upsertService.upsert(coinPair, timeframe, toEntities(candles, coinPair, timeframe));
        log.debug("시장 데이터 동기화 완료: {} {} {}건", coinPair, timeframe, candles.size());
    }

    /**
     * DYNAMIC 스캔 루프 전용 — {@code lookbackCandles}개 구간을 캐시 우선으로 채워 반환한다.
     *
     * <p>2026-08-26: {@code DynamicTradingService.fetchCandles}가 워치리스트 코인마다 매 틱
     * {@link UpbitCandleCollector#fetchCandles}를 직접 호출해 항상 500개 전량을 Upbit REST로
     * 받아오고 있었다 — {@link #syncPair}가 갭만 받도록 최적화된 것과 별개로, DYNAMIC은 애초에
     * market_data_cache를 전혀 참조하지 않는 경로였다. 스로틀 경합의 실제 대부분은 여기였다.
     * {@link #syncPair}와 같은 갭 조회 로직으로 캐시를 채우고, 캐시에 이미 있는 구간은 REST를
     * 다시 부르지 않는다.</p>
     */
    @Transactional
    public List<Candle> fetchWithCache(String coinPair, String timeframe, int lookbackCandles) {
        if (upbitRestClient == null) return List.of();

        long tfMinutes = TimeframeUtils.toMinutes(timeframe);
        Instant to = Instant.now();
        Instant fullFrom = to.minus((long) lookbackCandles * tfMinutes, ChronoUnit.MINUTES);

        Instant lastStored = marketDataCacheRepo.findMaxTime(coinPair, timeframe);
        Instant earliestStored = marketDataCacheRepo.findMinTime(coinPair, timeframe);

        String key = coinPair + ":" + timeframe;
        boolean fetchFullRange = shouldFetchFullRange(
                earliestStored, fullFrom, tfMinutes, lastFullBackfillAt.get(key), to);
        if (fetchFullRange) {
            lastFullBackfillAt.put(key, to);
        }

        Instant from = fullFrom;
        if (!fetchFullRange && lastStored != null) {
            Instant gapFrom = lastStored.minus(GAP_SYNC_OVERLAP_CANDLES * tfMinutes, ChronoUnit.MINUTES);
            if (gapFrom.isAfter(fullFrom)) {
                from = gapFrom;
            }
        }

        // 🔴 2026-10-15 (선행 조건 5-h 진입 전 시험 S16 에서 발견): REST 수집 실패를 여기서 잡는다. 종전에는 예외가 이 메서드의
        //    트랜잭션 프록시를 지나 호출자(DYNAMIC processTick)의 트랜잭션을 롤백 전용으로 만들었다 — 호출자가 예외를 잡아도 틱
        //    커밋이 "silently rolled back" 으로 실패했고, 캐시에 캔들이 충분해도 그 틱의 손절·익절·시간 초과 판정이 빠졌다.
        //    이제 실패하면 캐시만 읽는다 — LIVE 가 늘 하는 것과 같다(LIVE 는 캐시만 읽고 수집은 syncMarketData 가 한다).
        //    🔴 캐시의 마지막 캔들은 수집이 멎은 시각에 멈춰 있을 수 있다 — 두 엔진 모두 그 값으로 판정한다(로그에 시각을 남긴다).
        List<Candle> fetched;
        boolean fetchFailed = false;
        try {
            fetched = new UpbitCandleCollector(upbitRestClient).fetchCandles(coinPair, timeframe, from, to);
        } catch (RuntimeException e) {
            fetched = List.of();
            fetchFailed = true;
        }
        if (!fetched.isEmpty()) {
            // 5-g: 원자적 upsert — 동기화와 같은 캔들을 동시에 써도 PK 중복으로 틱 트랜잭션이 깨지지 않는다.
            upsertService.upsert(coinPair, timeframe, toEntities(fetched, coinPair, timeframe));
        }

        // 전체 구간을 방금 받아왔으면 그것이 곧 답이다 — 캐시를 다시 읽을 필요 없다.
        if (from.equals(fullFrom) && !fetchFailed) {
            return fetched;
        }

        List<Candle> cached = marketDataCacheRepo.findCandles(coinPair, timeframe, fullFrom, to).stream()
                .map(e -> Candle.builder()
                        .time(e.getTime()).open(e.getOpen()).high(e.getHigh())
                        .low(e.getLow()).close(e.getClose()).volume(e.getVolume())
                        .build())
                .toList();
        if (fetchFailed) {
            log.warn("캔들 REST 수집 실패 — 캐시로 대신한다: {} {} 캐시 {}건, 마지막 캔들 {}", coinPair, timeframe, cached.size(),
                    cached.isEmpty() ? "없음" : cached.get(cached.size() - 1).getTime());
        }
        return cached;
    }

    /** 캐시가 lookback 창을 못 덮을 때 전량 재수집을 재시도하는 최소 간격(분). */
    static final long FULL_BACKFILL_RETRY_MINUTES = 30;

    /**
     * 갭만 받아도 되는지, 전체 lookback 구간을 다시 받아야 하는지 판정한다.
     *
     * <p><b>왜 필요한가 (2026-08-26 운영 실측)</b>: `fetchWithCache` 도입 직후 DYNAMIC이
     * 캐시를 읽게 되면서, 캐시가 lookback 창을 못 덮는 코인은 전략에 500개가 아니라 캐시에
     * 있는 만큼만 들어갔다 — KRW-LIT M15 <b>180개</b>, KRW-PROM H1 <b>334개</b>. EMA200 계열은
     * 닫힌 캔들 201개 미만이면 <b>구조적으로 신호를 못 낸다</b>. 전환 전에는 매 틱 REST로 500개를
     * 새로 받았기 때문에 드러나지 않던 문제다.</p>
     *
     * <p>단순히 "안 덮으면 전량 재수집"으로 두면 상장 직후 코인처럼 거래소에 애초에 이력이
     * 없는 경우 조건이 영원히 거짓이라 매 틱 전량 재수집으로 되돌아간다(= 최적화 무효화).
     * 그래서 전량 수집을 <b>시도</b>한 pair는 {@link #FULL_BACKFILL_RETRY_MINUTES} 동안 다시
     * 시도하지 않는다 — 최악의 경우에도 시간당 2회이고, 전환 전(코인당 매 틱)보다 훨씬 적다.</p>
     *
     * @param earliestStored 캐시에 있는 가장 오래된 캔들 시각 ({@code null}이면 캐시 없음)
     * @param fullFrom       lookback 창의 시작 시각
     * @param tfMinutes      캔들 1개의 분 단위 길이
     * @param lastAttempt    이 pair의 마지막 전량 재수집 시도 시각 ({@code null}이면 없음)
     * @param now            현재 시각
     */
    static boolean shouldFetchFullRange(Instant earliestStored, Instant fullFrom,
                                        long tfMinutes, Instant lastAttempt, Instant now) {
        // CandleFreshnessGuard 와 단일 진실 원천으로 결측 여유 공유 (H1=2칸, M30=3칸, M15이하=4칸)
        // — 거래소 쪽 정상적인 짧은 결측이 전량 재수집을 유발하지 않도록.
        long allowanceSlots = CandleFreshnessGuard.maxMissingSlotsForMinutes(tfMinutes);
        boolean cacheCoversWindow = earliestStored != null
                && !earliestStored.isAfter(fullFrom.plus(allowanceSlots * tfMinutes, ChronoUnit.MINUTES));
        if (cacheCoversWindow) return false;

        boolean coolingDown = lastAttempt != null
                && lastAttempt.isAfter(now.minus(FULL_BACKFILL_RETRY_MINUTES, ChronoUnit.MINUTES));
        return !coolingDown;
    }

    /** (coinPair:timeframe) → 마지막 전량 재수집 시도 시각. */
    private final java.util.concurrent.ConcurrentHashMap<String, Instant> lastFullBackfillAt =
            new java.util.concurrent.ConcurrentHashMap<>();

    private List<MarketDataCacheEntity> toEntities(List<Candle> candles, String coinPair, String timeframe) {
        return candles.stream()
                .map(c -> MarketDataCacheEntity.builder()
                        .time(c.getTime())
                        .coinPair(coinPair)
                        .timeframe(timeframe)
                        .open(c.getOpen())
                        .high(c.getHigh())
                        .low(c.getLow())
                        .close(c.getClose())
                        .volume(c.getVolume())
                        .build())
                .toList();
    }

}
