package com.cryptoautotrader.api.news;

import com.cryptoautotrader.api.entity.NewsItemCacheEntity;
import com.cryptoautotrader.api.entity.NewsSourceConfigEntity;
import com.cryptoautotrader.api.repository.NewsItemCacheRepository;
import com.cryptoautotrader.api.repository.NewsSourceConfigRepository;
import lombok.RequiredArgsConstructor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 뉴스 수집 서비스.
 *
 * <p>활성화된 소스를 순회하며 fetch_interval_min 기준으로 수집 여부를 판단,
 * 신규 뉴스를 {@code news_item_cache} 테이블에 저장한다.
 *
 * <p>스케줄러: 15분마다 실행 — 각 소스의 fetch_interval_min과 last_fetched_at 비교.
 */
@Service
@RequiredArgsConstructor
public class NewsAggregatorService {

    private static final Logger log = LoggerFactory.getLogger(NewsAggregatorService.class);

    private final NewsSourceConfigRepository sourceConfigRepo;
    private final NewsItemCacheRepository newsCacheRepo;
    private final NewsSourceRegistry sourceRegistry;

    /** FD11 — 보조 뉴스 출처별 최근 수집·회복 상태(프로세스 인메모리, 매매 입력과 분리 관측용). */
    public record SourceFetchStatus(
            String sourceId,
            String lastStatus,
            String lastFailureKind,
            Instant lastAttemptAt,
            Instant lastSuccessAt,
            int consecutiveFailures,
            int lastFetchedCount,
            int lastSavedCount
    ) {
    }

    private final Map<String, SourceFetchStatus> latestFetchStatuses = new ConcurrentHashMap<>();

    /** FD11 — 소스별 최근 수집 상태 스냅숏을 읽기 전용으로 반환한다. */
    public Map<String, SourceFetchStatus> snapshotFetchStatuses() {
        Map<String, SourceFetchStatus> out = new LinkedHashMap<>();
        latestFetchStatuses.entrySet().stream()
                .sorted(Map.Entry.comparingByKey())
                .forEach(e -> out.put(e.getKey(), e.getValue()));
        return Collections.unmodifiableMap(out);
    }

    /**
     * 15분마다 실행 — 각 소스의 주기를 개별 체크.
     * initialDelay 3분: 앱 기동 직후 준비 시간.
     */
    @Scheduled(initialDelay = 3 * 60 * 1000, fixedDelay = 15 * 60 * 1000)
    @Transactional
    public void collectAll() {
        List<NewsSourceConfigEntity> sources = sourceConfigRepo.findAllByEnabledTrue();
        if (sources.isEmpty()) {
            log.debug("[NewsAggregator] 활성화된 뉴스 소스 없음");
            return;
        }

        for (NewsSourceConfigEntity sourceConfig : sources) {
            if (!isDue(sourceConfig)) continue;
            collectFromSource(sourceConfig);
        }
    }

    /**
     * 특정 소스 수동 수집 (관리 API 테스트용).
     */
    @Transactional
    public NewsFetchResult collectFromSourceManual(String sourceId) {
        NewsSourceConfigEntity config = sourceConfigRepo.findBySourceId(sourceId)
                .orElseThrow(() -> new IllegalArgumentException("소스 없음: " + sourceId));
        return collectFromSource(config);
    }

    /**
     * 한 출처 수집 (N11, 2026-11-04).
     * <ul>
     *   <li>SUCCESS(0건 포함)만 "수집 완료"를 INFO 로 남긴다. FAILED·PARTIAL 은 "수집 미완료" WARN 으로 남긴다
     *       (출처 자신의 ERROR 원문은 그대로 — 점검 분류 무변경, 여기서 ERROR 를 더하지 않는다).</li>
     *   <li>PARTIAL 로 받은 항목도 기존과 같이 중복 확인 뒤 저장한다. 기존 캐시는 지우지 않는다.</li>
     *   <li>last_fetched_at 은 성공·실패와 관계없이 시도 시각으로 갱신한다(기존 재시도 주기 보존).
     *       지원하지 않는 타입은 기존처럼 갱신하지 않는다.</li>
     * </ul>
     */
    private NewsFetchResult collectFromSource(NewsSourceConfigEntity config) {
        NewsSource source = sourceRegistry.get(config.getSourceType());
        if (source == null) {
            log.warn("[NewsAggregator] 지원하지 않는 소스 타입: {} (sourceId={})",
                    config.getSourceType(), config.getSourceId());
            NewsFetchResult unsupported = NewsFetchResult.failed(NewsFetchResult.UNSUPPORTED_TYPE);
            recordFetchStatus(config.getSourceId(), unsupported, 0, 0, Instant.now());
            return unsupported;
        }

        log.debug("[NewsAggregator] 수집 시작 — sourceId={}", config.getSourceId());
        NewsFetchResult result;
        try {
            result = source.fetch(config);
        } catch (RuntimeException ex) {
            recordFetchStatus(config.getSourceId(),
                    NewsFetchResult.failed("EXCEPTION:" + ex.getClass().getSimpleName()),
                    0, 0, Instant.now());
            throw ex;
        }
        if (result == null) result = NewsFetchResult.failed(NewsFetchResult.NULL_RESULT); // 계약 위반도 성공으로 보지 않는다
        List<NewsItem> items = result.items();
        int saved = 0;

        for (NewsItem item : items) {
            if (item.getExternalId() == null) continue;
            if (newsCacheRepo.existsBySourceIdAndExternalId(item.getSourceId(), item.getExternalId())) {
                continue; // 중복 스킵
            }
            NewsItemCacheEntity entity = NewsItemCacheEntity.builder()
                    .sourceId(item.getSourceId())
                    .externalId(item.getExternalId())
                    .title(item.getTitle())
                    .url(item.getUrl())
                    .summary(item.getOriginalSummary())
                    .category(item.getCategory())
                    .publishedAt(item.getPublishedAt())
                    .build();
            newsCacheRepo.save(entity);
            saved++;
        }

        Instant attemptAt = Instant.now();
        config.setLastFetchedAt(attemptAt);
        sourceConfigRepo.save(config);
        recordFetchStatus(config.getSourceId(), result, items.size(), saved, attemptAt);

        if (result.isSuccess()) {
            log.info("[NewsAggregator] 수집 완료 — sourceId={} 전체={}건 신규={}건",
                    config.getSourceId(), items.size(), saved);
        } else {
            log.warn("[NewsAggregator] 수집 미완료 — sourceId={} 결과={} 종류={} 판정={} 받은={}건 신규={}건",
                    config.getSourceId(), result.status(), result.failureKind(), result.decidedAt(), items.size(), saved);
        }
        return result;
    }

    private void recordFetchStatus(String sourceId, NewsFetchResult result, int fetchedCount, int savedCount, Instant attemptAt) {
        if (sourceId == null) return;
        latestFetchStatuses.compute(sourceId, (id, prev) -> {
            if (result.isSuccess()) {
                return new SourceFetchStatus(
                        id,
                        result.status().name(),
                        null,
                        attemptAt,
                        attemptAt,
                        0,
                        fetchedCount,
                        savedCount
                );
            }
            int failures = prev == null ? 1 : prev.consecutiveFailures() + 1;
            Instant prevSuccess = prev != null ? prev.lastSuccessAt() : null;
            return new SourceFetchStatus(
                    id,
                    result.status().name(),
                    result.failureKind(),
                    attemptAt,
                    prevSuccess,
                    failures,
                    fetchedCount,
                    savedCount
            );
        });
    }

    /** fetch_interval_min 기준으로 수집 시점 도래 여부 확인 */
    private boolean isDue(NewsSourceConfigEntity config) {
        if (config.getLastFetchedAt() == null) return true;
        return ChronoUnit.MINUTES.between(config.getLastFetchedAt(), Instant.now()) >= config.getFetchIntervalMin();
    }

    /** 특정 시간 이후 수집된 뉴스 조회 (보고서·브리핑 생성용) */
    public List<NewsItemCacheEntity> getNewsSince(Instant since) {
        return newsCacheRepo.findSince(since);
    }

    /** 카테고리별 최근 뉴스 조회 (대소문자 정규화) */
    public List<NewsItemCacheEntity> getRecentByCategory(String category, int limit) {
        return newsCacheRepo.findRecentByCategory(category.toUpperCase(),
                org.springframework.data.domain.PageRequest.of(0, limit));
    }

    /**
     * 7일 이상 된 뉴스 캐시 자동 삭제.
     * 매일 새벽 3시(KST) 실행 — 테이블 무한 증가 방지.
     */
    @Scheduled(cron = "0 0 3 * * *", zone = "Asia/Seoul")
    @Transactional
    public void cleanupOldCache() {
        Instant cutoff = Instant.now().minus(7, ChronoUnit.DAYS);
        newsCacheRepo.deleteByFetchedAtBefore(cutoff);
        log.info("[NewsAggregator] 7일 이전 캐시 삭제 완료 (cutoff={})", cutoff);
    }
}
