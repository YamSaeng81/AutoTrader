package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.entity.NewsSourceConfigEntity;
import com.cryptoautotrader.api.news.NewsAggregatorService;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.cryptoautotrader.api.repository.NewsItemCacheRepository;
import com.cryptoautotrader.api.repository.NewsSourceConfigRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.service.CandleFreshnessGuard;
import com.cryptoautotrader.api.service.SignalQualityService;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;

/**
 * FD11 1차 — 시세·시장 상태·외부 보조 수집 품질의 읽기 전용 진단 서비스.
 *
 * <p>거래 입력(실매매·동적 세션의 캔들 최신성·결측·BTC 급락 관문·거래지원 종료 404 마켓)과
 * 보조 출처(뉴스 수집기 장애·회복 상태)를 명확히 분리해 진단 스냅숏을 생성한다.</p>
 *
 * <p>운영 안전 원칙:</p>
 * <ul>
 *   <li>외부 거래소·뉴스 API 호출 0건, DB 쓰기 0건</li>
 *   <li>보호 66세션({@code PAPER #522..587}) 성과 조회 0건</li>
 *   <li>뉴스 소스의 민감 필드({@code apiKey}, {@code url}, {@code configJson}) 절대 미노출</li>
 * </ul>
 */
@Service
public class DataQualityObservabilityService {

    /** 백테스트용 candle_data H1 지연 경고 기준(일). */
    static final long BACKTEST_STALE_THRESHOLD_DAYS = 2L;
    private static final int MAX_BACKTEST_GAP_ITEMS = 20;
    /** candle_data 전체 집계 쿼리(findDataSummary)의 읽기 전용 캐시 TTL(초) — 반복 조회 시 DB 부하 완화. */
    private static final long BACKTEST_GAP_CACHE_TTL_SECONDS = 60L;

    private volatile Instant backtestGapCachedAt;
    private volatile List<BacktestCandleGapSnapshot> backtestGapCached = List.of();

    /** 캔들 최신성/결측 차단 항목 DTO. */
    public record CandleIssueSnapshot(
            String key,
            String category,
            String detail
    ) {
    }

    /** 백테스트용 candle_data H1 지연 항목 DTO. */
    public record BacktestCandleGapSnapshot(
            String coinPair,
            String timeframe,
            Instant latestCandleAt,
            long gapDays,
            long barCount
    ) {
    }

    /** 보조 뉴스 출처별 수집·회복 상태 DTO (민감정보 제외). */
    public record AuxiliarySourceSnapshot(
            String sourceId,
            String displayName,
            String sourceType,
            String category,
            boolean enabled,
            int fetchIntervalMin,
            String status,
            String failureKind,
            int consecutiveFailures,
            Instant lastAttemptAt,
            Instant lastSuccessAt,
            int lastFetchedCount,
            int lastSavedCount,
            Long last24hCount
    ) {
    }

    private final Supplier<CandleFreshnessGuard> freshnessGuardSupplier;
    private final Supplier<SignalQualityService> signalQualitySupplier;
    private final Supplier<NewsAggregatorService> newsAggregatorSupplier;
    private final Supplier<NewsSourceConfigRepository> newsSourceRepoSupplier;
    private final Supplier<CandleDataRepository> candleDataRepoSupplier;
    private final Supplier<NewsItemCacheRepository> newsItemCacheRepoSupplier;
    private final Supplier<StrategyLogRepository> strategyLogRepoSupplier;
    private final Clock clock;

    private volatile Instant news24hCachedAt;
    private volatile Map<String, Long> news24hCached;
    private volatile Instant delistedBacklogCachedAt;
    private volatile List<String> delistedBacklogCachedMarkets = List.of();
    private volatile Long delistedBacklogCachedCount;

    @Autowired
    public DataQualityObservabilityService(
            ObjectProvider<CandleFreshnessGuard> freshnessGuardProvider,
            ObjectProvider<SignalQualityService> signalQualityProvider,
            ObjectProvider<NewsAggregatorService> newsAggregatorProvider,
            ObjectProvider<NewsSourceConfigRepository> newsSourceRepoProvider,
            ObjectProvider<CandleDataRepository> candleDataRepoProvider,
            ObjectProvider<NewsItemCacheRepository> newsItemCacheRepoProvider,
            ObjectProvider<StrategyLogRepository> strategyLogRepoProvider
    ) {
        this(
                freshnessGuardProvider::getIfAvailable,
                signalQualityProvider::getIfAvailable,
                newsAggregatorProvider::getIfAvailable,
                newsSourceRepoProvider::getIfAvailable,
                candleDataRepoProvider::getIfAvailable,
                newsItemCacheRepoProvider::getIfAvailable,
                strategyLogRepoProvider::getIfAvailable,
                Clock.systemUTC()
        );
    }

    /** 기존 6-인자 단위 테스트 호환 생성자. */
    DataQualityObservabilityService(
            Supplier<CandleFreshnessGuard> freshnessGuardSupplier,
            Supplier<SignalQualityService> signalQualitySupplier,
            Supplier<NewsAggregatorService> newsAggregatorSupplier,
            Supplier<NewsSourceConfigRepository> newsSourceRepoSupplier,
            Supplier<CandleDataRepository> candleDataRepoSupplier,
            Clock clock
    ) {
        this(
                freshnessGuardSupplier,
                signalQualitySupplier,
                newsAggregatorSupplier,
                newsSourceRepoSupplier,
                candleDataRepoSupplier,
                () -> null,
                () -> null,
                clock
        );
    }

    /** FD11 2차 단위 테스트용 전체 주입 생성자. */
    DataQualityObservabilityService(
            Supplier<CandleFreshnessGuard> freshnessGuardSupplier,
            Supplier<SignalQualityService> signalQualitySupplier,
            Supplier<NewsAggregatorService> newsAggregatorSupplier,
            Supplier<NewsSourceConfigRepository> newsSourceRepoSupplier,
            Supplier<CandleDataRepository> candleDataRepoSupplier,
            Supplier<NewsItemCacheRepository> newsItemCacheRepoSupplier,
            Supplier<StrategyLogRepository> strategyLogRepoSupplier,
            Clock clock
    ) {
        this.freshnessGuardSupplier = freshnessGuardSupplier;
        this.signalQualitySupplier = signalQualitySupplier;
        this.newsAggregatorSupplier = newsAggregatorSupplier;
        this.newsSourceRepoSupplier = newsSourceRepoSupplier;
        this.candleDataRepoSupplier = candleDataRepoSupplier;
        this.newsItemCacheRepoSupplier = newsItemCacheRepoSupplier;
        this.strategyLogRepoSupplier = strategyLogRepoSupplier;
        this.clock = clock;
    }

    /**
     * 시세 입력 품질(거래 직접 영향)과 보조 뉴스 출처 품질(브리핑/참고용)을 분리해 반환한다.
     */
    public Map<String, Object> snapshot() {
        Instant now = Instant.now(clock);

        List<CandleIssueSnapshot> candleIssues = collectCandleIssues();
        List<String> delistedMarkets = collectDelistedMarkets();
        Long delistedBacklogCount = collectDelistedBacklogCount(delistedMarkets, now);
        List<BacktestCandleGapSnapshot> backtestGaps = collectBacktestH1Gaps(now);
        List<AuxiliarySourceSnapshot> newsSources = collectAuxiliaryNewsSources(now);

        long missingBarsCount = candleIssues.stream().filter(i -> "MISSING_BARS".equals(i.category())).count();
        long staleBarCount = candleIssues.stream().filter(i -> "STALE_BAR".equals(i.category())).count();
        long btcGateUnknownCount = candleIssues.stream().filter(i -> "BTC_GATE_UNKNOWN".equals(i.category())).count();

        long enabledNewsCount = newsSources.stream().filter(AuxiliarySourceSnapshot::enabled).count();
        long unhealthyNewsCount = newsSources.stream()
                .filter(AuxiliarySourceSnapshot::enabled)
                .filter(s -> "FAILED".equals(s.status()) || "PARTIAL".equals(s.status()))
                .count();

        Map<String, Object> summary = new LinkedHashMap<>();
        summary.put("tradingInputHealthy", candleIssues.isEmpty());
        summary.put("auxiliarySourcesHealthy", unhealthyNewsCount == 0);
        summary.put("candleIssueCount", candleIssues.size());
        summary.put("missingBarsCount", missingBarsCount);
        summary.put("staleBarCount", staleBarCount);
        summary.put("btcGateUnknownCount", btcGateUnknownCount);
        summary.put("delistedMarketCount", delistedMarkets.size());
        summary.put("delistedUnassessedBacklogCount", delistedBacklogCount);
        summary.put("backtestStaleH1Count", backtestGaps.size());
        summary.put("enabledNewsSourceCount", enabledNewsCount);
        summary.put("unhealthyNewsSourceCount", unhealthyNewsCount);

        Map<String, Object> tradingInput = new LinkedHashMap<>();
        tradingInput.put("impact", "DIRECT_TRADING_EVALUATION");
        tradingInput.put("candleIssues", candleIssues);
        tradingInput.put("delistedMarkets404", delistedMarkets);
        tradingInput.put("backtestStaleH1Gaps", backtestGaps);

        Map<String, Object> auxiliarySources = new LinkedHashMap<>();
        auxiliarySources.put("impact", "AUXILIARY_REPORTING_ONLY");
        auxiliarySources.put("newsSources", newsSources);

        Map<String, Object> result = new LinkedHashMap<>();
        result.put("collectedAt", now);
        result.put("summary", summary);
        result.put("tradingInput", tradingInput);
        result.put("auxiliarySources", auxiliarySources);
        return result;
    }

    private List<CandleIssueSnapshot> collectCandleIssues() {
        CandleFreshnessGuard guard = freshnessGuardSupplier.get();
        if (guard == null) {
            return List.of();
        }
        Map<String, String> staleMap = guard.staleKeys();
        if (staleMap == null || staleMap.isEmpty()) {
            return List.of();
        }
        return staleMap.entrySet().stream()
                .sorted(Map.Entry.comparingByKey())
                .map(e -> new CandleIssueSnapshot(
                        e.getKey(),
                        classifyCandleIssue(e.getKey(), e.getValue()),
                        e.getValue()
                ))
                .toList();
    }

    /** 캔들 판정 불가 사유를 BTC 관문·결측·낡음·기타로 구조화 분류한다. */
    static String classifyCandleIssue(String key, String detail) {
        if (key != null && key.startsWith("BTC관문:")) {
            return "BTC_GATE_UNKNOWN";
        }
        String text = detail == null ? "" : detail;
        if (text.contains("결측")) {
            return "MISSING_BARS";
        }
        if (text.contains("최신 완료 봉 없음") || text.contains("완료 봉 없음") || text.contains("캔들 없음")) {
            return "STALE_BAR";
        }
        return "OTHER";
    }

    private List<String> collectDelistedMarkets() {
        SignalQualityService svc = signalQualitySupplier.get();
        if (svc == null) {
            return List.of();
        }
        Set<String> markets = svc.getDelistedMarkets();
        if (markets == null || markets.isEmpty()) {
            return List.of();
        }
        return markets.stream().sorted().toList();
    }

    private List<BacktestCandleGapSnapshot> collectBacktestH1Gaps(Instant now) {
        CandleDataRepository repo = candleDataRepoSupplier.get();
        if (repo == null) {
            return List.of();
        }
        Instant cachedAt = this.backtestGapCachedAt;
        if (cachedAt != null
                && !now.isBefore(cachedAt)
                && Duration.between(cachedAt, now).getSeconds() < BACKTEST_GAP_CACHE_TTL_SECONDS) {
            return this.backtestGapCached;
        }
        List<Object[]> rows;
        try {
            rows = repo.findDataSummary();
        } catch (Exception ex) {
            return List.of();
        }
        if (rows == null || rows.isEmpty()) {
            this.backtestGapCached = List.of();
            this.backtestGapCachedAt = now;
            return List.of();
        }
        List<BacktestCandleGapSnapshot> gaps = new ArrayList<>();
        for (Object[] row : rows) {
            if (row == null || row.length < 5) continue;
            String coin = String.valueOf(row[0]);
            String tf = String.valueOf(row[1]);
            if (!"H1".equals(tf)) continue;
            if (!(row[3] instanceof Instant latest)) continue;
            long count = row[4] instanceof Number n ? n.longValue() : 0L;
            long gapDays = Duration.between(latest, now).toDays();
            if (gapDays >= BACKTEST_STALE_THRESHOLD_DAYS) {
                gaps.add(new BacktestCandleGapSnapshot(coin, tf, latest, gapDays, count));
            }
        }
        List<BacktestCandleGapSnapshot> sorted = gaps.stream()
                .sorted(Comparator.comparingLong(BacktestCandleGapSnapshot::gapDays).reversed()
                        .thenComparing(BacktestCandleGapSnapshot::coinPair))
                .limit(MAX_BACKTEST_GAP_ITEMS)
                .toList();
        this.backtestGapCached = sorted;
        this.backtestGapCachedAt = now;
        return sorted;
    }

    private Long collectDelistedBacklogCount(List<String> delistedMarkets, Instant now) {
        if (delistedMarkets == null || delistedMarkets.isEmpty()) {
            return 0L;
        }
        StrategyLogRepository repo = strategyLogRepoSupplier.get();
        if (repo == null) {
            return null;
        }
        Instant cachedAt = this.delistedBacklogCachedAt;
        if (cachedAt != null
                && !now.isBefore(cachedAt)
                && Duration.between(cachedAt, now).getSeconds() < BACKTEST_GAP_CACHE_TTL_SECONDS
                && delistedMarkets.equals(this.delistedBacklogCachedMarkets)) {
            return this.delistedBacklogCachedCount;
        }
        try {
            Long count = repo.countUnassessedSignalsByCoinPairs(delistedMarkets);
            this.delistedBacklogCachedMarkets = List.copyOf(delistedMarkets);
            this.delistedBacklogCachedCount = count;
            this.delistedBacklogCachedAt = now;
            return count;
        } catch (Exception ex) {
            return null;
        }
    }

    private Map<String, Long> collectNews24hCounts(Instant now) {
        NewsItemCacheRepository repo = newsItemCacheRepoSupplier.get();
        if (repo == null) {
            return null;
        }
        Instant cachedAt = this.news24hCachedAt;
        if (cachedAt != null
                && !now.isBefore(cachedAt)
                && Duration.between(cachedAt, now).getSeconds() < BACKTEST_GAP_CACHE_TTL_SECONDS) {
            return this.news24hCached;
        }
        try {
            List<Object[]> rows = repo.countBySourceIdSince(now.minus(24, ChronoUnit.HOURS));
            Map<String, Long> map = new HashMap<>();
            if (rows != null) {
                for (Object[] row : rows) {
                    if (row == null || row.length < 2 || row[0] == null) continue;
                    long cnt = row[1] instanceof Number n ? n.longValue() : 0L;
                    map.put(String.valueOf(row[0]), cnt);
                }
            }
            this.news24hCached = map;
            this.news24hCachedAt = now;
            return map;
        } catch (Exception ex) {
            return null;
        }
    }

    private List<AuxiliarySourceSnapshot> collectAuxiliaryNewsSources(Instant now) {
        NewsSourceConfigRepository repo = newsSourceRepoSupplier.get();
        if (repo == null) {
            return List.of();
        }
        List<NewsSourceConfigEntity> configs;
        try {
            configs = repo.findAll();
        } catch (Exception ex) {
            return List.of();
        }
        NewsAggregatorService agg = newsAggregatorSupplier.get();
        Map<String, NewsAggregatorService.SourceFetchStatus> runtimeMap =
                agg != null ? agg.snapshotFetchStatuses() : Map.of();
        Map<String, Long> counts24h = collectNews24hCounts(now);

        return configs.stream()
                .sorted(Comparator.comparing(NewsSourceConfigEntity::getSourceId, Comparator.nullsLast(String::compareTo)))
                .map(cfg -> {
                    NewsAggregatorService.SourceFetchStatus st = runtimeMap.get(cfg.getSourceId());
                    String status;
                    String failureKind = null;
                    int consecutiveFailures = 0;
                    Instant lastAttemptAt = cfg.getLastFetchedAt();
                    Instant lastSuccessAt = null;
                    int fetched = 0;
                    int saved = 0;
                    if (st != null) {
                        status = st.lastStatus();
                        failureKind = st.lastFailureKind();
                        consecutiveFailures = st.consecutiveFailures();
                        lastAttemptAt = st.lastAttemptAt();
                        lastSuccessAt = st.lastSuccessAt();
                        fetched = st.lastFetchedCount();
                        saved = st.lastSavedCount();
                    } else {
                        status = cfg.isEnabled() ? "NOT_ATTEMPTED_SINCE_BOOT" : "DISABLED";
                    }
                    Long last24hCount = counts24h != null
                            ? counts24h.getOrDefault(cfg.getSourceId(), 0L)
                            : null;
                    return new AuxiliarySourceSnapshot(
                            cfg.getSourceId(),
                            cfg.getDisplayName(),
                            cfg.getSourceType(),
                            cfg.getCategory(),
                            cfg.isEnabled(),
                            cfg.getFetchIntervalMin(),
                            status,
                            failureKind,
                            consecutiveFailures,
                            lastAttemptAt,
                            lastSuccessAt,
                            fetched,
                            saved,
                            last24hCount
                    );
                })
                .toList();
    }
}
