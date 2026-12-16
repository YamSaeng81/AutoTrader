package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.news.NewsAggregatorService;
import com.cryptoautotrader.api.service.CandleFreshnessGuard;
import com.cryptoautotrader.api.service.SignalQualityService;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.time.Instant;
import java.util.Map;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * FD11 3차 — {@link DataQualityMetricsBinder} 초경량 인메모리 Micrometer Gauge 검증.
 */
@DisplayName("FD11 3차 — 데이터 품질 Prometheus Micrometer Gauge 바인딩 검증")
class DataQualityMetricsBinderTest {

    @Test
    @DisplayName("인메모리 캔들 이슈·BTC 관문·404 마켓·뉴스 이상 소스 건수를 4개 Gauge로 정확히 노출한다")
    void exposesInMemoryDataQualityGauges() {
        CandleFreshnessGuard guard = mock(CandleFreshnessGuard.class);
        when(guard.staleKeys()).thenReturn(Map.of(
                "KRW-BTC:H1", "최신 완료 봉 없음",
                "KRW-ETH:H1", "결측 2개",
                "BTC관문:H1", "BTC 캔들 지연"
        ));

        SignalQualityService signalQuality = mock(SignalQualityService.class);
        when(signalQuality.getDelistedMarkets()).thenReturn(Set.of("KRW-BLAST", "KRW-STORJ"));

        NewsAggregatorService newsAgg = mock(NewsAggregatorService.class);
        Instant now = Instant.parse("2026-12-16T05:00:00Z");
        when(newsAgg.snapshotFetchStatuses()).thenReturn(Map.of(
                "cryptopanic", new NewsAggregatorService.SourceFetchStatus(
                        "cryptopanic", "FAILED", "HTTP_403", now, null, 3, 0, 0),
                "coindesk_rss", new NewsAggregatorService.SourceFetchStatus(
                        "coindesk_rss", "OK", null, now, now, 0, 10, 4),
                "partial_feed", new NewsAggregatorService.SourceFetchStatus(
                        "partial_feed", "PARTIAL", "PARSE_WARN", now, now, 1, 5, 2)
        ));

        SimpleMeterRegistry registry = new SimpleMeterRegistry();
        DataQualityMetricsBinder binder = new DataQualityMetricsBinder(() -> guard, () -> signalQuality, () -> newsAgg);
        binder.bindTo(registry);

        assertThat(registry.get(DataQualityMetricsBinder.METRIC_CANDLE_ISSUES).gauge().value()).isEqualTo(3.0);
        assertThat(registry.get(DataQualityMetricsBinder.METRIC_BTC_GATE_UNKNOWN).gauge().value()).isEqualTo(1.0);
        assertThat(registry.get(DataQualityMetricsBinder.METRIC_DELISTED_MARKETS).gauge().value()).isEqualTo(2.0);
        assertThat(registry.get(DataQualityMetricsBinder.METRIC_NEWS_UNHEALTHY).gauge().value()).isEqualTo(2.0);
    }

    @Test
    @DisplayName("협력 빈이 null인 테스트 환경에서도 예외 없이 모든 Gauge가 0.0을 반환한다")
    void returnsZeroSafelyWhenSuppliersReturnNull() {
        SimpleMeterRegistry registry = new SimpleMeterRegistry();
        DataQualityMetricsBinder binder = new DataQualityMetricsBinder(() -> null, () -> null, () -> null);
        binder.bindTo(registry);

        assertThat(registry.get(DataQualityMetricsBinder.METRIC_CANDLE_ISSUES).gauge().value()).isEqualTo(0.0);
        assertThat(registry.get(DataQualityMetricsBinder.METRIC_BTC_GATE_UNKNOWN).gauge().value()).isEqualTo(0.0);
        assertThat(registry.get(DataQualityMetricsBinder.METRIC_DELISTED_MARKETS).gauge().value()).isEqualTo(0.0);
        assertThat(registry.get(DataQualityMetricsBinder.METRIC_NEWS_UNHEALTHY).gauge().value()).isEqualTo(0.0);
    }
}
