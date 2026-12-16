package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.controller.RuntimeObservabilityController;
import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.entity.NewsSourceConfigEntity;
import com.cryptoautotrader.api.news.NewsAggregatorService;
import com.cryptoautotrader.api.news.NewsFetchResult;
import com.cryptoautotrader.api.news.NewsItem;
import com.cryptoautotrader.api.news.NewsSource;
import com.cryptoautotrader.api.news.NewsSourceRegistry;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.cryptoautotrader.api.repository.NewsItemCacheRepository;
import com.cryptoautotrader.api.repository.NewsSourceConfigRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.service.CandleFreshnessGuard;
import com.cryptoautotrader.api.service.SignalQualityService;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * FD11 1차 — 시세 입력 품질(결측·낡음·BTC 관문·404 거래지원 종료·백테스트 H1 지연)과
 * 보조 뉴스 수집기 장애·회복 상태의 분리 관측 검증.
 */
@DisplayName("FD11 1차 — 시세·외부 보조 수집 품질 분리 관측")
class Fd11DataQualityObservabilityTest {

    @Test
    @DisplayName("캔들 결측·낡음·BTC 관문·404 마켓·백테스트 H1 지연을 구조화 분류하고 민감정보(apiKey)를 노출하지 않는다")
    @SuppressWarnings("unchecked")
    void classifiesTradingInputAndBacktestGapsWithoutExposingSecrets() throws Exception {
        Instant fixedNow = Instant.parse("2026-12-16T05:00:00Z");
        Clock fixedClock = Clock.fixed(fixedNow, ZoneOffset.UTC);

        CandleFreshnessGuard guard = mock(CandleFreshnessGuard.class);
        when(guard.staleKeys()).thenReturn(Map.of(
                "KRW-WLFI:H1", "2026-12-16T04:01:00Z 결측 4칸(허용 2) — 완료 봉 96개 / 기대 100개",
                "KRW-BSV:H1", "2026-12-16T04:01:00Z 최신 완료 봉 없음 — 120분 늦음",
                "BTC관문:H1", "2026-12-16T04:01:00Z BTC 캔들 판정 불가"
        ));

        SignalQualityService signalQuality = mock(SignalQualityService.class);
        when(signalQuality.getDelistedMarkets()).thenReturn(Set.of("KRW-STORJ", "KRW-BLAST"));

        CandleDataRepository candleRepo = mock(CandleDataRepository.class);
        when(candleRepo.findDataSummary()).thenReturn(List.of(
                new Object[]{"KRW-BTC", "H1", fixedNow.minus(100, ChronoUnit.DAYS), fixedNow.minus(1, ChronoUnit.HOURS), 2400L},
                new Object[]{"KRW-NEAR", "H1", fixedNow.minus(30, ChronoUnit.DAYS), fixedNow.minus(5, ChronoUnit.DAYS), 600L},
                new Object[]{"KRW-DOGE", "M15", fixedNow.minus(30, ChronoUnit.DAYS), fixedNow.minus(10, ChronoUnit.DAYS), 500L}
        ));

        NewsSourceConfigEntity cp = NewsSourceConfigEntity.builder()
                .sourceId("cryptopanic")
                .displayName("CryptoPanic")
                .sourceType("API")
                .category("CRYPTO")
                .url("https://cryptopanic.com/api/v1/posts/?auth_token=SECRET_TOKEN")
                .apiKey("SUPER_SECRET_API_KEY_999")
                .configJson("{\"secret\":\"DO_NOT_LEAK\"}")
                .enabled(true)
                .fetchIntervalMin(30)
                .build();
        NewsSourceConfigEntity disabledRss = NewsSourceConfigEntity.builder()
                .sourceId("old_rss")
                .displayName("Old RSS")
                .sourceType("RSS")
                .category("CRYPTO")
                .url("https://example.invalid/rss")
                .enabled(false)
                .fetchIntervalMin(60)
                .build();

        NewsSourceConfigRepository newsRepo = mock(NewsSourceConfigRepository.class);
        when(newsRepo.findAll()).thenReturn(List.of(cp, disabledRss));

        NewsAggregatorService agg = mock(NewsAggregatorService.class);
        when(agg.snapshotFetchStatuses()).thenReturn(Map.of(
                "cryptopanic", new NewsAggregatorService.SourceFetchStatus(
                        "cryptopanic", "FAILED", "HTTP_403", fixedNow.minus(5, ChronoUnit.MINUTES),
                        null, 3, 0, 0
                )
        ));

        DataQualityObservabilityService service = new DataQualityObservabilityService(
                () -> guard, () -> signalQuality, () -> agg, () -> newsRepo, () -> candleRepo, fixedClock
        );

        Map<String, Object> snap = service.snapshot();
        Map<String, Object> summary = (Map<String, Object>) snap.get("summary");
        assertThat(summary.get("tradingInputHealthy")).isEqualTo(false);
        assertThat(summary.get("auxiliarySourcesHealthy")).isEqualTo(false);
        assertThat(summary.get("candleIssueCount")).isEqualTo(3);
        assertThat(summary.get("missingBarsCount")).isEqualTo(1L);
        assertThat(summary.get("staleBarCount")).isEqualTo(1L);
        assertThat(summary.get("btcGateUnknownCount")).isEqualTo(1L);
        assertThat(summary.get("delistedMarketCount")).isEqualTo(2);
        assertThat(summary.get("backtestStaleH1Count")).isEqualTo(1);
        assertThat(summary.get("enabledNewsSourceCount")).isEqualTo(1L);
        assertThat(summary.get("unhealthyNewsSourceCount")).isEqualTo(1L);

        Map<String, Object> tradingInput = (Map<String, Object>) snap.get("tradingInput");
        assertThat((List<String>) tradingInput.get("delistedMarkets404"))
                .containsExactly("KRW-BLAST", "KRW-STORJ");
        List<DataQualityObservabilityService.BacktestCandleGapSnapshot> gaps =
                (List<DataQualityObservabilityService.BacktestCandleGapSnapshot>) tradingInput.get("backtestStaleH1Gaps");
        assertThat(gaps).hasSize(1);
        assertThat(gaps.get(0).coinPair()).isEqualTo("KRW-NEAR");
        assertThat(gaps.get(0).gapDays()).isEqualTo(5L);

        // 민감정보 직렬화 누출 0건 검증
        ObjectMapper om = new ObjectMapper().registerModule(new JavaTimeModule());
        String serialized = om.writeValueAsString(snap);
        assertThat(serialized).doesNotContain("SUPER_SECRET_API_KEY_999", "SECRET_TOKEN", "DO_NOT_LEAK");
    }

    @Test
    @DisplayName("보조 뉴스 장애만 있을 때는 tradingInputHealthy=true, auxiliarySourcesHealthy=false로 영향을 분리하고 회복 시 카운터를 초기화한다")
    @SuppressWarnings("unchecked")
    void separatesAuxiliaryNewsFailureFromTradingInputAndTracksRecovery() {
        NewsSourceConfigEntity cp = NewsSourceConfigEntity.builder()
                .sourceId("cryptopanic")
                .displayName("CryptoPanic")
                .sourceType("API")
                .category("CRYPTO")
                .url("https://example.invalid")
                .enabled(true)
                .fetchIntervalMin(15)
                .build();

        NewsSourceConfigRepository sourceConfigRepo = mock(NewsSourceConfigRepository.class);
        when(sourceConfigRepo.findBySourceId("cryptopanic")).thenReturn(Optional.of(cp));
        when(sourceConfigRepo.findAll()).thenReturn(List.of(cp));
        when(sourceConfigRepo.save(any())).thenAnswer(inv -> inv.getArgument(0));

        NewsItemCacheRepository cacheRepo = mock(NewsItemCacheRepository.class);
        when(cacheRepo.existsBySourceIdAndExternalId(anyString(), anyString())).thenReturn(false);

        NewsSource mockSource = mock(NewsSource.class);
        NewsItem item = NewsItem.builder()
                .sourceId("cryptopanic").externalId("ext-1").title("BTC 상승")
                .url("https://example.invalid/1").category("CRYPTO").publishedAt(Instant.now()).build();
        when(mockSource.fetch(cp))
                .thenReturn(NewsFetchResult.failed("HTTP_403"))
                .thenReturn(NewsFetchResult.failed("TIMEOUT"))
                .thenReturn(NewsFetchResult.success(List.of(item)));

        NewsSourceRegistry registry = mock(NewsSourceRegistry.class);
        when(registry.get("API")).thenReturn(mockSource);

        NewsAggregatorService aggregator = new NewsAggregatorService(sourceConfigRepo, cacheRepo, registry);
        CandleFreshnessGuard cleanGuard = new CandleFreshnessGuard();
        DataQualityObservabilityService qualityService = new DataQualityObservabilityService(
                () -> cleanGuard, () -> null, () -> aggregator, () -> sourceConfigRepo, () -> null, Clock.systemUTC()
        );

        // 1차·2차 연속 실패 → 거래 입력은 정상(true), 보조 뉴스는 비정상(false), consecutiveFailures=2
        aggregator.collectFromSourceManual("cryptopanic");
        aggregator.collectFromSourceManual("cryptopanic");

        Map<String, Object> duringFailure = qualityService.snapshot();
        Map<String, Object> failSummary = (Map<String, Object>) duringFailure.get("summary");
        assertThat(failSummary.get("tradingInputHealthy")).isEqualTo(true);
        assertThat(failSummary.get("auxiliarySourcesHealthy")).isEqualTo(false);
        assertThat(aggregator.snapshotFetchStatuses().get("cryptopanic").consecutiveFailures()).isEqualTo(2);
        assertThat(aggregator.snapshotFetchStatuses().get("cryptopanic").lastSuccessAt()).isNull();

        // 3차 성공 → 회복(consecutiveFailures=0, lastSuccessAt 기록, auxiliarySourcesHealthy=true)
        aggregator.collectFromSourceManual("cryptopanic");
        Map<String, Object> afterRecovery = qualityService.snapshot();
        Map<String, Object> okSummary = (Map<String, Object>) afterRecovery.get("summary");
        assertThat(okSummary.get("tradingInputHealthy")).isEqualTo(true);
        assertThat(okSummary.get("auxiliarySourcesHealthy")).isEqualTo(true);
        NewsAggregatorService.SourceFetchStatus recovered = aggregator.snapshotFetchStatuses().get("cryptopanic");
        assertThat(recovered.consecutiveFailures()).isZero();
        assertThat(recovered.lastFailureKind()).isNull();
        assertThat(recovered.lastSuccessAt()).isNotNull();
        assertThat(recovered.lastSavedCount()).isEqualTo(1);

        // 컨트롤러 응답 계약 확인
        RuntimeObservabilityController controller = new RuntimeObservabilityController(
                new SchedulerObservabilityRegistry(),
                new RuntimeMetricsBinder(() -> null, () -> null, () -> Map.of(), () -> Map.of(), () -> null, true),
                qualityService
        );
        ApiResponse<Map<String, Object>> resp = controller.dataQuality();
        assertThat(resp.isSuccess()).isTrue();
        assertThat(resp.getData()).containsKeys("collectedAt", "summary", "tradingInput", "auxiliarySources");
    }

    @Test
    @DisplayName("FD11 2차: 404 격리 마켓 미평가 백로그·뉴스 24h 수집 건수를 집계하고 60초 TTL 캐시로 반복 조회를 절감한다")
    @SuppressWarnings("unchecked")
    void aggregatesDelistedBacklogAndNews24hCountsWithTtlCache() {
        Instant fixedNow = Instant.parse("2026-12-16T06:00:00Z");
        Clock fixedClock = Clock.fixed(fixedNow, ZoneOffset.UTC);

        SignalQualityService signalQuality = mock(SignalQualityService.class);
        when(signalQuality.getDelistedMarkets()).thenReturn(Set.of("KRW-BLAST", "KRW-STORJ"));

        StrategyLogRepository logRepo = mock(StrategyLogRepository.class);
        when(logRepo.countUnassessedSignalsByCoinPairs(List.of("KRW-BLAST", "KRW-STORJ"))).thenReturn(674L);

        NewsSourceConfigEntity cp = NewsSourceConfigEntity.builder()
                .sourceId("cryptopanic").displayName("CryptoPanic").sourceType("API")
                .category("CRYPTO").url("https://example.invalid").enabled(true).fetchIntervalMin(15).build();
        NewsSourceConfigEntity rss = NewsSourceConfigEntity.builder()
                .sourceId("coindesk_rss").displayName("CoinDesk").sourceType("RSS")
                .category("CRYPTO").url("https://example.invalid/rss").enabled(true).fetchIntervalMin(30).build();
        NewsSourceConfigRepository newsRepo = mock(NewsSourceConfigRepository.class);
        when(newsRepo.findAll()).thenReturn(List.of(cp, rss));

        NewsItemCacheRepository cacheRepo = mock(NewsItemCacheRepository.class);
        List<Object[]> countRows = new java.util.ArrayList<>();
        countRows.add(new Object[]{"coindesk_rss", 42L});
        when(cacheRepo.countBySourceIdSince(any())).thenReturn(countRows);

        CandleDataRepository candleRepo = mock(CandleDataRepository.class);
        List<Object[]> summaryRows = new java.util.ArrayList<>();
        summaryRows.add(new Object[]{"KRW-NEAR", "H1", fixedNow.minus(10, ChronoUnit.DAYS), fixedNow.minus(4, ChronoUnit.DAYS), 200L});
        when(candleRepo.findDataSummary()).thenReturn(summaryRows);

        DataQualityObservabilityService service = new DataQualityObservabilityService(
                CandleFreshnessGuard::new,
                () -> signalQuality,
                () -> null,
                () -> newsRepo,
                () -> candleRepo,
                () -> cacheRepo,
                () -> logRepo,
                fixedClock
        );

        // 2회 연속 조회 — 60초 TTL 이내이므로 findDataSummary 및 countBySourceIdSince 각 1회만 호출되어야 함
        Map<String, Object> first = service.snapshot();
        Map<String, Object> second = service.snapshot();

        Map<String, Object> summary = (Map<String, Object>) first.get("summary");
        assertThat(summary.get("delistedUnassessedBacklogCount")).isEqualTo(674L);

        Map<String, Object> aux = (Map<String, Object>) second.get("auxiliarySources");
        List<DataQualityObservabilityService.AuxiliarySourceSnapshot> sources =
                (List<DataQualityObservabilityService.AuxiliarySourceSnapshot>) aux.get("newsSources");
        assertThat(sources).hasSize(2);
        assertThat(sources).filteredOn(s -> s.sourceId().equals("coindesk_rss"))
                .singleElement().satisfies(s -> assertThat(s.last24hCount()).isEqualTo(42L));
        assertThat(sources).filteredOn(s -> s.sourceId().equals("cryptopanic"))
                .singleElement().satisfies(s -> assertThat(s.last24hCount()).isEqualTo(0L));

        verify(candleRepo, times(1)).findDataSummary();
        verify(cacheRepo, times(1)).countBySourceIdSince(any());
        verify(logRepo, times(1)).countUnassessedSignalsByCoinPairs(any());
    }
}
