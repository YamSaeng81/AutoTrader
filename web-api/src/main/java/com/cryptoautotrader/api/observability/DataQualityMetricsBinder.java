package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.news.NewsAggregatorService;
import com.cryptoautotrader.api.service.CandleFreshnessGuard;
import com.cryptoautotrader.api.service.SignalQualityService;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.binder.MeterBinder;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.util.Map;
import java.util.Set;
import java.util.function.Supplier;

/**
 * FD11 3차 — 시세·404 격리·보조 뉴스 품질의 초경량 인메모리 Prometheus Micrometer Gauge 바인더.
 *
 * <p>Prometheus 15초 주기 스크래핑이 DB 부하나 외부 API 호출을 유발하지 않도록
 * 오직 기존 인메모리 상태({@link CandleFreshnessGuard}, {@link SignalQualityService},
 * {@link NewsAggregatorService})만 읽기 전용으로 노출한다.
 * 보호 66세션({@code PAPER #522..587}) 접근 및 DB 쓰기는 0건이다.</p>
 */
@Component
public class DataQualityMetricsBinder implements MeterBinder {

    static final String METRIC_CANDLE_ISSUES = "crypto.data.quality.candle.issues";
    static final String METRIC_BTC_GATE_UNKNOWN = "crypto.data.quality.candle.btc_gate_unknown";
    static final String METRIC_DELISTED_MARKETS = "crypto.data.quality.delisted.markets";
    static final String METRIC_NEWS_UNHEALTHY = "crypto.data.quality.news.unhealthy_sources";

    private final Supplier<CandleFreshnessGuard> freshnessGuardSupplier;
    private final Supplier<SignalQualityService> signalQualitySupplier;
    private final Supplier<NewsAggregatorService> newsAggregatorSupplier;

    @Autowired
    public DataQualityMetricsBinder(
            ObjectProvider<CandleFreshnessGuard> freshnessGuardProvider,
            ObjectProvider<SignalQualityService> signalQualityProvider,
            ObjectProvider<NewsAggregatorService> newsAggregatorProvider
    ) {
        this(
                freshnessGuardProvider::getIfAvailable,
                signalQualityProvider::getIfAvailable,
                newsAggregatorProvider::getIfAvailable
        );
    }

    DataQualityMetricsBinder(
            Supplier<CandleFreshnessGuard> freshnessGuardSupplier,
            Supplier<SignalQualityService> signalQualitySupplier,
            Supplier<NewsAggregatorService> newsAggregatorSupplier
    ) {
        this.freshnessGuardSupplier = freshnessGuardSupplier;
        this.signalQualitySupplier = signalQualitySupplier;
        this.newsAggregatorSupplier = newsAggregatorSupplier;
    }

    @Override
    public void bindTo(MeterRegistry registry) {
        Gauge.builder(METRIC_CANDLE_ISSUES, this, DataQualityMetricsBinder::candleIssueCount)
                .description("FD11 현재 캔들 최신성·결측·BTC 관문 차단 이슈 수 (거래 직접 입력)")
                .register(registry);

        Gauge.builder(METRIC_BTC_GATE_UNKNOWN, this, DataQualityMetricsBinder::btcGateUnknownCount)
                .description("FD11 현재 BTC 급락 관문 판정 불가 건수 (거래 직접 입력)")
                .register(registry);

        Gauge.builder(METRIC_DELISTED_MARKETS, this, DataQualityMetricsBinder::delistedMarketCount)
                .description("FD11 Upbit 404 상폐·미지원으로 격리된 마켓 수")
                .register(registry);

        Gauge.builder(METRIC_NEWS_UNHEALTHY, this, DataQualityMetricsBinder::unhealthyNewsSourceCount)
                .description("FD11 프로세스 기동 이후 수집 기록된 보조 뉴스 소스 중 FAILED/PARTIAL 건수 (DB 조회 0건, 참고용)")
                .register(registry);
    }

    double candleIssueCount() {
        CandleFreshnessGuard guard = freshnessGuardSupplier.get();
        if (guard == null) {
            return 0.0;
        }
        Map<String, String> stale = guard.staleKeys();
        return stale == null ? 0.0 : stale.size();
    }

    double btcGateUnknownCount() {
        CandleFreshnessGuard guard = freshnessGuardSupplier.get();
        if (guard == null) {
            return 0.0;
        }
        Map<String, String> stale = guard.staleKeys();
        if (stale == null || stale.isEmpty()) {
            return 0.0;
        }
        return stale.keySet().stream()
                .filter(key -> key != null && key.startsWith("BTC관문:"))
                .count();
    }

    double delistedMarketCount() {
        SignalQualityService svc = signalQualitySupplier.get();
        if (svc == null) {
            return 0.0;
        }
        Set<String> markets = svc.getDelistedMarkets();
        return markets == null ? 0.0 : markets.size();
    }

    double unhealthyNewsSourceCount() {
        NewsAggregatorService agg = newsAggregatorSupplier.get();
        if (agg == null) {
            return 0.0;
        }
        Map<String, NewsAggregatorService.SourceFetchStatus> statuses = agg.snapshotFetchStatuses();
        if (statuses == null || statuses.isEmpty()) {
            return 0.0;
        }
        return statuses.values().stream()
                .filter(s -> s != null && ("FAILED".equals(s.lastStatus()) || "PARTIAL".equals(s.lastStatus())))
                .count();
    }
}
