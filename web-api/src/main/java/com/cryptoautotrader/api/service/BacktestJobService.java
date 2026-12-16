package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.BacktestRequest;
import com.cryptoautotrader.api.dto.BatchBacktestRequest;
import com.cryptoautotrader.api.dto.BulkBacktestRequest;
import com.cryptoautotrader.api.dto.MultiStrategyBacktestRequest;
import com.cryptoautotrader.api.dto.MultiTimeframeBatchRequest;
import com.cryptoautotrader.api.dto.ProfitTrailingRequest;
import com.cryptoautotrader.api.dto.WalkForwardBatchRequest;
import com.cryptoautotrader.api.entity.BacktestJobEntity;
import com.cryptoautotrader.api.repository.BacktestJobRepository;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Lazy;
import org.springframework.context.event.ContextRefreshedEvent;
import org.springframework.context.event.EventListener;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.RejectedExecutionException;
import com.cryptoautotrader.core.backtest.WalkForwardTestRunner;

/**
 * 백테스트 비동기 작업 제출 및 실행 서비스.
 *
 * <p>사용 흐름:
 * <ol>
 *   <li>컨트롤러 → {@code submitSingleJob()} 호출 → Job 레코드(PENDING) 생성 후 jobId 즉시 반환</li>
 *   <li>백그라운드 {@code backtestExecutor} 스레드풀에서 {@code executeAsync()} 실행</li>
 *   <li>캔들 데이터를 {@value CHUNK_SIZE}건씩 청크 로딩 → BacktestService에 전달</li>
 *   <li>완료/실패 시 텔레그램 알림 전송 + Job 상태 업데이트</li>
 * </ol>
 *
 * <p><b>@Async self-invocation 해결:</b> {@code @Lazy} 자기 참조를 통해 Spring 프록시를 경유한다.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class BacktestJobService {

    /** 청크당 캔들 수 — DB 쿼리 페이지 크기 및 JPA Entity GC 단위 */
    static final int CHUNK_SIZE = 100_000;

    /** 배치 백테스트 1회 요청의 최대 조합 수 — 결과 누적 메모리(OOM) 방어. */
    public static final int MAX_BATCH_COMBINATIONS = 200;

    private static final DateTimeFormatter DATE_FMT = DateTimeFormatter.ofPattern("yyyy.MM.dd");

    /** 취소 요청된 jobId 집합. RUNNING 중인 배치/WF 루프가 매 iteration마다 확인한다. */
    private final ConcurrentHashMap<Long, Boolean> cancelRequested = new ConcurrentHashMap<>();

    private final BacktestJobRepository jobRepository;
    private final BacktestService backtestService;
    private final TelegramNotificationService telegramService;
    private final CandleDataRepository candleDataRepository;
    private final ObjectMapper objectMapper;

    /**
     * @Async self-invocation 문제 해결: @Lazy로 자신의 Spring 프록시를 주입받아
     * executeAsync()가 @Async 어노테이션을 통해 실제로 비동기 실행되도록 한다.
     */
    @Lazy
    @Autowired
    private BacktestJobService self;

    // ── 서버 재기동 정리 ──────────────────────────────────────────────────────────

    /**
     * 서버 재기동 시 이전 실행에서 미완료된 Job(RUNNING/PENDING)을 CANCELLED로 처리한다.
     * 인메모리 스레드풀이 사라지면 해당 Job은 영구히 진행 불가 상태가 되므로 즉시 종료 처리한다.
     */
    @EventListener(ContextRefreshedEvent.class)
    @Transactional
    public void cancelStaleJobsOnStartup() {
        List<BacktestJobEntity> staleJobs = jobRepository.findByStatusIn(List.of("RUNNING", "PENDING"));
        if (staleJobs.isEmpty()) return;
        log.warn("서버 재기동 감지: 미완료 Job {}개를 CANCELLED 처리", staleJobs.size());
        for (BacktestJobEntity job : staleJobs) {
            job.setStatus("CANCELLED");
            job.setErrorMessage("서버 재기동으로 인한 강제 중단");
            jobRepository.save(job);
            log.info("Job 강제 취소: jobId={}, 이전상태={}", job.getId(), job.getStatus());
        }
    }

    // ── 단일 백테스트 ─────────────────────────────────────────────────────────────

    /**
     * 단일 백테스트 작업을 제출한다. Job 레코드를 저장 후 즉시 jobId를 반환하고
     * 백그라운드에서 실행한다.
     */
    public Long submitSingleJob(BacktestRequest req) {
        BacktestJobEntity job = createJob("SINGLE", req.getCoinPair(), req.getStrategyType(),
                req.getTimeframe(), req, null);
        Long jobId = job.getId();
        log.info("백테스트 Job 제출: jobId={}, strategy={}, coin={}", jobId, req.getStrategyType(), req.getCoinPair());
        dispatchOrMarkFailed(job, () -> self.executeSingleAsync(jobId, req));
        return jobId;
    }

    @Async("backtestExecutor")
    public void executeSingleAsync(Long jobId, BacktestRequest req) {
        BacktestJobEntity job = jobRepository.findById(jobId).orElseThrow();
        if (cancelRequested.remove(jobId) != null || "CANCELLED".equals(job.getStatus())) {
            job.setStatus("CANCELLED");
            jobRepository.save(job);
            return;
        }
        try {
            // 캔들 수 집계 (청크 단위 로딩 정보 기록)
            Instant start = req.getStartDate().atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
            Instant end   = req.getEndDate().atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
            int totalCandles = countCandles(req.getCoinPair(), req.getTimeframe(), start, end);
            int totalChunks  = Math.max(1, (int) Math.ceil((double) totalCandles / CHUNK_SIZE));

            job.setStatus("RUNNING");
            job.setTotalCandles(totalCandles);
            job.setTotalChunks(totalChunks);
            jobRepository.save(job);
            log.info("백테스트 시작: jobId={}, 캔들 {}건, {}청크 단위", jobId, totalCandles, totalChunks);

            boolean fillSimEnabled = req.getFillSimulation() != null && req.getFillSimulation().isEnabled();
            var volTargetProfile = com.cryptoautotrader.api.dto.VolTargetRequest.toProfileOrNull(req.getVolTarget());
            Map<String, Object> result = backtestService.runBacktest(
                    req.getStrategyType(), req.getCoinPair(), req.getTimeframe(),
                    req.getStartDate(), req.getEndDate(),
                    req.getInitialCapital(), req.getSlippagePct(), req.getFeePct(),
                    req.getConfig(),
                    fillSimEnabled,
                    fillSimEnabled ? req.getFillSimulation().getImpactFactor() : null,
                    fillSimEnabled ? req.getFillSimulation().getFillRatio() : null,
                    req.getMaxHoldHours(), req.getStopLossPct(),
                    req.getStrategySignalExitEnabled(), req.getDynamicEntryProfile(),
                    ProfitTrailingRequest.toProfileOrNull(req.getProfitTrailing()),
                    com.cryptoautotrader.api.dto.EntryFilterRequest.toProfileOrNull(req.getEntryFilter()),
                    volTargetProfile
            );

            if (cancelRequested.remove(jobId) != null || isCancelledInDb(jobId)) {
                job.setStatus("CANCELLED");
                jobRepository.save(job);
                return;
            }
            job.setStatus("COMPLETED");
            job.setCompletedChunks(totalChunks);
            job.setBacktestRunId((Long) result.get("id"));
            if (!persistFinalUnlessCancelled(job)) return;
            log.info("백테스트 완료: jobId={}, runId={}", jobId, result.get("id"));

            String s = fmt(req.getStartDate()), e2 = fmt(req.getEndDate());
            telegramService.notifyBacktestCompleted(jobId, req.getCoinPair(), req.getStrategyType(),
                    s, e2, req.getTimeframe(), result);

        } catch (Throwable e) {
            log.error("백테스트 실패: jobId={}, error={}", jobId, e.getMessage(), e);
            if (!persistFailedUnlessCancelled(job, e)) return;
            telegramService.notifyBacktestFailed(jobId, req.getCoinPair(), req.getStrategyType(),
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(),
                    asException(e));
        } finally {
            cancelRequested.remove(jobId);
        }
    }

    // ── 다중 전략 백테스트 ────────────────────────────────────────────────────────

    /**
     * 다중 전략 × 단일 코인 백테스트 작업을 제출한다.
     */
    public Long submitMultiStrategyJob(MultiStrategyBacktestRequest req) {
        String strategies = String.join(", ", req.getStrategyTypes());
        String stratLabel = truncate(strategies, 200);
        BacktestJobEntity job = createJob("MULTI_STRATEGY", req.getCoinPair(), stratLabel,
                req.getTimeframe(), req, null);
        Long jobId = job.getId();
        log.info("다중전략 백테스트 Job 제출: jobId={}, 전략 {}개, coin={}", jobId, req.getStrategyTypes().size(), req.getCoinPair());
        dispatchOrMarkFailed(job, () -> self.executeMultiStrategyAsync(jobId, req));
        return jobId;
    }

    @Async("backtestExecutor")
    public void executeMultiStrategyAsync(Long jobId, MultiStrategyBacktestRequest req) {
        BacktestJobEntity job = jobRepository.findById(jobId).orElseThrow();
        if (cancelRequested.remove(jobId) != null || "CANCELLED".equals(job.getStatus())) {
            job.setStatus("CANCELLED");
            jobRepository.save(job);
            return;
        }
        try {
            job.setStatus("RUNNING");
            job.setTotalChunks(req.getStrategyTypes().size());
            jobRepository.save(job);

            List<Map<String, Object>> results = backtestService.runMultiStrategyBacktest(
                    req.getStrategyTypes(), req.getCoinPair(), req.getTimeframe(),
                    req.getStartDate(), req.getEndDate(),
                    req.getInitialCapital(), req.getSlippagePct(), req.getFeePct()
            );

            if (cancelRequested.remove(jobId) != null || isCancelledInDb(jobId)) {
                job.setStatus("CANCELLED");
                jobRepository.save(job);
                return;
            }
            long failCount = results.stream().filter(r -> r.containsKey("error")).count();
            job.setStatus(failCount == results.size() ? "FAILED" : "COMPLETED");
            job.setCompletedChunks(req.getStrategyTypes().size());
            if (failCount > 0 && failCount < results.size()) {
                job.setErrorMessage(failCount + "개 전략 실패 (나머지 완료)");
            }
            if (!persistFinalUnlessCancelled(job)) return;
            log.info("다중전략 백테스트 완료: jobId={}, 총 {}개 중 실패 {}개", jobId, results.size(), failCount);

            // 대표 요약 결과로 텔레그램 알림
            Map<String, Object> summary = buildMultiStrategySummary(results, req.getCoinPair());
            telegramService.notifyBacktestCompleted(jobId, req.getCoinPair(),
                    req.getStrategyTypes().size() + "개 전략 비교",
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(), summary);

        } catch (Throwable e) {
            log.error("다중전략 백테스트 실패: jobId={}, error={}", jobId, e.getMessage(), e);
            if (!persistFailedUnlessCancelled(job, e)) return;
            telegramService.notifyBacktestFailed(jobId, req.getCoinPair(),
                    req.getStrategyTypes().size() + "개 전략 비교",
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(), asException(e));
        } finally {
            cancelRequested.remove(jobId);
        }
    }

    // ── 벌크 백테스트 ─────────────────────────────────────────────────────────────

    /**
     * 전략 10종 × N개 코인 벌크 백테스트 작업을 제출한다.
     */
    public Long submitBulkJob(BulkBacktestRequest req) {
        int coinCount = req.getCoins() == null ? 0 : req.getCoins().size();
        validateBatchCombinationLimit((long) coinCount * 10L, "벌크 백테스트");
        BacktestJobEntity job = createJob("BULK", coinCount + "개 코인", "전략 10종",
                req.getTimeframe(), req, null);
        Long jobId = job.getId();
        log.info("벌크 백테스트 Job 제출: jobId={}, 코인 {}개", jobId, coinCount);
        dispatchOrMarkFailed(job, () -> self.executeBulkAsync(jobId, req));
        return jobId;
    }

    @Async("backtestExecutor")
    public void executeBulkAsync(Long jobId, BulkBacktestRequest req) {
        BacktestJobEntity job = jobRepository.findById(jobId).orElseThrow();
        if (cancelRequested.remove(jobId) != null || "CANCELLED".equals(job.getStatus())) {
            job.setStatus("CANCELLED");
            jobRepository.save(job);
            return;
        }
        try {
            job.setStatus("RUNNING");
            jobRepository.save(job);

            List<Map<String, Object>> results = backtestService.runBulkBacktest(
                    req.getCoins(), req.getTimeframe(),
                    req.getStartDate(), req.getEndDate(),
                    req.getInitialCapital(), req.getSlippagePct(), req.getFeePct()
            );

            if (cancelRequested.remove(jobId) != null || isCancelledInDb(jobId)) {
                job.setStatus("CANCELLED");
                jobRepository.save(job);
                return;
            }
            long failCount = results.stream().filter(r -> r.containsKey("error")).count();
            job.setStatus(failCount == results.size() ? "FAILED" : "COMPLETED");
            if (failCount > 0 && failCount < results.size()) {
                job.setErrorMessage(failCount + "개 조합 실패 (나머지 완료)");
            }
            if (!persistFinalUnlessCancelled(job)) return;
            log.info("벌크 백테스트 완료: jobId={}, 총 {}개 중 실패 {}개", jobId, results.size(), failCount);

            String coinLabel = req.getCoins().size() + "개 코인";
            Map<String, Object> summary = buildMultiStrategySummary(results, coinLabel);
            telegramService.notifyBacktestCompleted(jobId, coinLabel,
                    "전략 10종 × " + coinLabel,
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(), summary);

        } catch (Throwable e) {
            log.error("벌크 백테스트 실패: jobId={}, error={}", jobId, e.getMessage(), e);
            if (!persistFailedUnlessCancelled(job, e)) return;
            telegramService.notifyBacktestFailed(jobId, req.getCoins().size() + "개 코인",
                    "전략 10종 벌크",
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(), asException(e));
        } finally {
            cancelRequested.remove(jobId);
        }
    }

    // ── 배치 백테스트 (코인 N × 전략 M) ─────────────────────────────────────────────

    /**
     * 선택 코인 × 선택 전략 배치 백테스트 작업을 제출한다.
     */
    public Long submitBatchJob(BatchBacktestRequest req) {
        int coinCount = req.getCoinPairs() == null ? 0 : req.getCoinPairs().size();
        int strategyCount = req.getStrategyTypes() == null ? 0 : req.getStrategyTypes().size();
        int total = validateBatchCombinationLimit(
                (long) coinCount * strategyCount, "배치 백테스트");
        BacktestJobEntity job = createJob("BATCH",
                req.getCoinPairs().size() + "개 코인",
                req.getStrategyTypes().size() + "개 전략",
                req.getTimeframe(), req, total);
        Long jobId = job.getId();
        log.info("배치 백테스트 Job 제출: jobId={}, 코인 {}개 × 전략 {}개 = {}개 조합",
                jobId, req.getCoinPairs().size(), req.getStrategyTypes().size(), total);
        dispatchOrMarkFailed(job, () -> self.executeBatchAsync(jobId, req));
        return jobId;
    }

    @Async("backtestExecutor")
    public void executeBatchAsync(Long jobId, BatchBacktestRequest req) {
        BacktestJobEntity job = jobRepository.findById(jobId).orElseThrow();
        // 시작 전 취소 확인
        if (cancelRequested.remove(jobId) != null || "CANCELLED".equals(job.getStatus())) {
            job.setStatus("CANCELLED");
            jobRepository.save(job);
            return;
        }
        try {
            job.setStatus("RUNNING");
            jobRepository.save(job);

            var volTargetProfile = com.cryptoautotrader.api.dto.VolTargetRequest.toProfileOrNull(req.getVolTarget());
            List<Map<String, Object>> results = volTargetProfile == null
                    ? backtestService.runBatchBacktest(
                            req.getCoinPairs(), req.getStrategyTypes(), req.getTimeframe(),
                            req.getStartDate(), req.getEndDate(),
                            req.getInitialCapital(), req.getSlippagePct(), req.getFeePct(),
                            req.getMaxHoldHours(), req.getStopLossPct(), req.getSignalExitEnabled(),
                            ProfitTrailingRequest.toProfileOrNull(req.getProfitTrailing()),
                            com.cryptoautotrader.api.dto.EntryFilterRequest.toProfileOrNull(req.getEntryFilter()))
                    : backtestService.runBatchBacktest(
                            req.getCoinPairs(), req.getStrategyTypes(), req.getTimeframe(),
                            req.getStartDate(), req.getEndDate(),
                            req.getInitialCapital(), req.getSlippagePct(), req.getFeePct(),
                            req.getMaxHoldHours(), req.getStopLossPct(), req.getSignalExitEnabled(),
                            ProfitTrailingRequest.toProfileOrNull(req.getProfitTrailing()),
                            com.cryptoautotrader.api.dto.EntryFilterRequest.toProfileOrNull(req.getEntryFilter()),
                            volTargetProfile);

            if (cancelRequested.remove(jobId) != null || isCancelledInDb(jobId)) {
                job.setStatus("CANCELLED");
                jobRepository.save(job);
                return;
            }
            long failCount = results.stream().filter(r -> r.containsKey("error")).count();
            job.setStatus(failCount == results.size() ? "FAILED" : "COMPLETED");
            job.setCompletedChunks(results.size());
            if (failCount > 0 && failCount < results.size()) {
                job.setErrorMessage(failCount + "개 조합 실패 (나머지 완료)");
            }
            if (!persistFinalUnlessCancelled(job)) return;
            log.info("배치 백테스트 완료: jobId={}, 총 {}개 중 실패 {}개", jobId, results.size(), failCount);

            String coinLabel = req.getCoinPairs().size() + "개 코인";
            Map<String, Object> summary = buildMultiStrategySummary(results, coinLabel);
            telegramService.notifyBacktestCompleted(jobId, coinLabel,
                    req.getStrategyTypes().size() + "개 전략 × " + coinLabel,
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(), summary);

        } catch (Throwable e) {
            log.error("배치 백테스트 실패: jobId={}, error={}", jobId, e.getMessage(), e);
            if (!persistFailedUnlessCancelled(job, e)) return;
            telegramService.notifyBacktestFailed(jobId,
                    req.getCoinPairs().size() + "개 코인",
                    req.getStrategyTypes().size() + "개 전략 배치",
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(), asException(e));
        } finally {
            cancelRequested.remove(jobId);
        }
    }

    // ── 멀티타임프레임 배치 (전략 N × 코인 M × 타임프레임 K) ─────────────────────────

    /**
     * 전략 N × 코인 M × 타임프레임 K 조합 배치 백테스트 작업을 제출한다.
     * 총 조합 수: strategyTypes.size() × coinPairs.size() × timeframes.size()
     */
    public Long submitMultiTimeframeBatchJob(MultiTimeframeBatchRequest req) {
        int strategyCount = req.getStrategyTypes() == null ? 0 : req.getStrategyTypes().size();
        int coinCount = req.getCoinPairs() == null ? 0 : req.getCoinPairs().size();
        int tfCount = req.getTimeframes() == null ? 0 : req.getTimeframes().size();
        int total = validateBatchCombinationLimit(
                (long) strategyCount * coinCount * tfCount,
                "멀티타임프레임 배치");
        String timeframeLabel = String.join("+", req.getTimeframes());
        BacktestJobEntity job = createJob("MULTI_TIMEFRAME_BATCH",
                req.getCoinPairs().size() + "개 코인",
                req.getStrategyTypes().size() + "개 전략",
                timeframeLabel, req, total);
        Long jobId = job.getId();
        log.info("멀티타임프레임 배치 Job 제출: jobId={}, 전략 {}개 × 코인 {}개 × 타임프레임 {}개 = {}개 조합",
                jobId, req.getStrategyTypes().size(), req.getCoinPairs().size(),
                req.getTimeframes().size(), total);
        dispatchOrMarkFailed(job, () -> self.executeMultiTimeframeBatchAsync(jobId, req));
        return jobId;
    }

    @Async("backtestExecutor")
    public void executeMultiTimeframeBatchAsync(Long jobId, MultiTimeframeBatchRequest req) {
        BacktestJobEntity job = jobRepository.findById(jobId).orElseThrow();
        if (cancelRequested.remove(jobId) != null || "CANCELLED".equals(job.getStatus())) {
            job.setStatus("CANCELLED");
            jobRepository.save(job);
            return;
        }
        try {
            job.setStatus("RUNNING");
            jobRepository.save(job);

            List<Map<String, Object>> results = new ArrayList<>();
            int completed = 0;
            boolean cancelled = false;

            outer:
            for (String timeframe : req.getTimeframes()) {
                for (String coinPair : req.getCoinPairs()) {
                    for (String strategyType : req.getStrategyTypes()) {
                        if (cancelRequested.containsKey(jobId)) {
                            log.info("멀티타임프레임 배치 취소 감지: jobId={}, 완료 {}개", jobId, completed);
                            cancelRequested.remove(jobId);
                            cancelled = true;
                            break outer;
                        }
                        try {
                            Map<String, Object> result = backtestService.runBacktest(
                                    strategyType, coinPair, timeframe,
                                    req.getStartDate(), req.getEndDate(),
                                    req.getInitialCapital(), req.getSlippagePct(), req.getFeePct(),
                                    Map.of(), false, null, null);
                            result.put("timeframe", timeframe);
                            result.put("coinPair",  coinPair);
                            result.put("strategy",  strategyType);
                            results.add(result);
                            log.info("멀티타임프레임 배치 진행: jobId={} [{}/{}] {} {} {}",
                                    jobId, completed + 1, job.getTotalChunks(),
                                    timeframe, coinPair, strategyType);
                        } catch (Exception e) {
                            log.error("멀티타임프레임 배치 조합 실패: jobId={} {} {} {} error={}",
                                    jobId, timeframe, coinPair, strategyType, e.getMessage());
                            results.add(Map.of(
                                    "timeframe", timeframe,
                                    "coinPair",  coinPair,
                                    "strategy",  strategyType,
                                    "error",     e.getMessage() != null ? e.getMessage() : "unknown"));
                        }
                        ++completed;
                        if (completed % 10 == 0) {
                            job.setCompletedChunks(completed);
                            jobRepository.save(job);
                        }
                    }
                }
            }

            if (cancelled || cancelRequested.remove(jobId) != null || isCancelledInDb(jobId)) {
                job.setStatus("CANCELLED");
                job.setCompletedChunks(completed);
                jobRepository.save(job);
                return;
            }

            long failCount = results.stream().filter(r -> r.containsKey("error")).count();
            job.setStatus(failCount == results.size() ? "FAILED" : "COMPLETED");
            job.setCompletedChunks(completed);
            if (failCount > 0 && failCount < results.size()) {
                job.setErrorMessage(failCount + "개 조합 실패 (나머지 완료)");
            }
            if (!persistFinalUnlessCancelled(job)) return;
            log.info("멀티타임프레임 배치 완료: jobId={}, 총 {}개 중 실패 {}개", jobId, results.size(), failCount);

            String coinLabel  = req.getCoinPairs().size() + "개 코인";
            String tfLabel    = String.join("+", req.getTimeframes());
            Map<String, Object> summary = buildMultiStrategySummary(results, coinLabel);
            summary.put("timeframes", tfLabel);
            telegramService.notifyBacktestCompleted(jobId, coinLabel,
                    req.getStrategyTypes().size() + "개 전략 × " + coinLabel + " × " + tfLabel,
                    fmt(req.getStartDate()), fmt(req.getEndDate()), tfLabel, summary);

        } catch (Throwable e) {
            log.error("멀티타임프레임 배치 실패: jobId={}, error={}", jobId, e.getMessage(), e);
            if (!persistFailedUnlessCancelled(job, e)) return;
            telegramService.notifyBacktestFailed(jobId,
                    req.getCoinPairs().size() + "개 코인",
                    req.getStrategyTypes().size() + "개 전략 멀티타임프레임 배치",
                    fmt(req.getStartDate()), fmt(req.getEndDate()),
                    String.join("+", req.getTimeframes()), asException(e));
        } finally {
            cancelRequested.remove(jobId);
        }
    }

    // ── Walk-Forward 배치 (코인 N × 전략 M) ──────────────────────────────────────

    /**
     * Walk-Forward 배치 작업을 비동기로 제출한다.
     * 모든 (coinPair × strategyType) 조합을 순차 실행하고 결과를 텔레그램으로 알린다.
     */
    public Long submitWalkForwardBatchJob(WalkForwardBatchRequest req) {
        int coinCount = req.getCoinPairs() == null ? 0 : req.getCoinPairs().size();
        int strategyCount = req.getStrategyTypes() == null ? 0 : req.getStrategyTypes().size();
        int total = validateBatchCombinationLimit(
                (long) coinCount * strategyCount, "Walk-Forward 배치");
        BacktestJobEntity job = createJob("WALK_FORWARD_BATCH",
                req.getCoinPairs().size() + "개 코인",
                req.getStrategyTypes().size() + "개 전략",
                req.getTimeframe(), req, total);
        Long jobId = job.getId();
        log.info("Walk-Forward 배치 Job 제출: jobId={}, 코인 {}개 × 전략 {}개 = {}개 조합",
                jobId, req.getCoinPairs().size(), req.getStrategyTypes().size(), total);
        dispatchOrMarkFailed(job, () -> self.executeWalkForwardBatchAsync(jobId, req));
        return jobId;
    }

    @Async("backtestExecutor")
    public void executeWalkForwardBatchAsync(Long jobId, WalkForwardBatchRequest req) {
        BacktestJobEntity job = jobRepository.findById(jobId).orElseThrow();
        // 시작 전 취소 확인
        if (cancelRequested.remove(jobId) != null || "CANCELLED".equals(job.getStatus())) {
            job.setStatus("CANCELLED");
            jobRepository.save(job);
            return;
        }
        try {
            job.setStatus("RUNNING");
            jobRepository.save(job);

            List<Map<String, Object>> results = new ArrayList<>();
            int completed = 0;
            boolean cancelled = false;
            outer:
            for (String coin : req.getCoinPairs()) {
                for (String strategy : req.getStrategyTypes()) {
                    // 매 조합마다 취소 확인
                    if (cancelRequested.containsKey(jobId)) {
                        log.info("Walk-Forward 배치 취소 감지: jobId={}, 완료 {}개", jobId, completed);
                        cancelRequested.remove(jobId);
                        cancelled = true;
                        break outer;
                    }
                    try {
                        var volTargetProfile = com.cryptoautotrader.api.dto.VolTargetRequest.toProfileOrNull(req.getVolTarget());
                        Map<String, Object> result = volTargetProfile == null
                                ? backtestService.runWalkForward(
                                        strategy, coin, req.getTimeframe(),
                                        req.getStartDate(), req.getEndDate(),
                                        req.getInSampleRatio(), req.getWindowCount(),
                                        req.getInitialCapital(), req.getSlippagePct(), req.getFeePct(),
                                        null,
                                        req.getMaxHoldHours(), req.getStopLossPct(), req.getSignalExitEnabled(),
                                        null,
                                        ProfitTrailingRequest.toProfileOrNull(req.getProfitTrailing()),
                                        com.cryptoautotrader.api.dto.EntryFilterRequest.toProfileOrNull(req.getEntryFilter()))
                                : backtestService.runWalkForward(
                                        strategy, coin, req.getTimeframe(),
                                        req.getStartDate(), req.getEndDate(),
                                        req.getInSampleRatio(), req.getWindowCount(),
                                        req.getInitialCapital(), req.getSlippagePct(), req.getFeePct(),
                                        null,
                                        req.getMaxHoldHours(), req.getStopLossPct(), req.getSignalExitEnabled(),
                                        null,
                                        ProfitTrailingRequest.toProfileOrNull(req.getProfitTrailing()),
                                        com.cryptoautotrader.api.dto.EntryFilterRequest.toProfileOrNull(req.getEntryFilter()),
                                        volTargetProfile);
                        result.put("coin", coin);
                        result.put("strategy", strategy);
                        results.add(result);
                        log.info("Walk-Forward 완료: jobId={} {} {} verdict={}",
                                jobId, coin, strategy, result.get("verdict"));
                    } catch (Exception e) {
                        log.error("Walk-Forward 실패: jobId={} {} {} error={}",
                                jobId, coin, strategy, e.getMessage());
                        results.add(Map.of("coin", coin, "strategy", strategy, "error", e.getMessage()));
                    }
                    ++completed;
                    // 10개마다 진행률 저장 (매 조합마다 저장 대비 DB 부하 감소)
                    if (completed % 10 == 0) {
                        job.setCompletedChunks(completed);
                        jobRepository.save(job);
                    }
                }
            }

            // CANCELLED 상태면 부분 완료로 종료
            if (cancelled || cancelRequested.remove(jobId) != null || isCancelledInDb(jobId)) {
                job.setStatus("CANCELLED");
                job.setCompletedChunks(completed);
                jobRepository.save(job);
                return;
            }
            long failCount = results.stream().filter(r -> r.containsKey("error")).count();
            job.setStatus(failCount == results.size() ? "FAILED" : "COMPLETED");
            job.setCompletedChunks(completed);
            if (!persistFinalUnlessCancelled(job)) return;
            log.info("Walk-Forward 배치 완료: jobId={}, 총 {}개 중 실패 {}개", jobId, results.size(), failCount);

            // Walk-Forward 전용 텔레그램 알림
            String period = fmt(req.getStartDate()) + " ~ " + fmt(req.getEndDate()) + " / " + req.getTimeframe();
            telegramService.notifyWalkForwardBatchCompleted(jobId, results, period);

        } catch (Throwable e) {
            log.error("Walk-Forward 배치 실패: jobId={}, error={}", jobId, e.getMessage(), e);
            if (!persistFailedUnlessCancelled(job, e)) return;
            telegramService.notifyBacktestFailed(jobId,
                    req.getCoinPairs().size() + "개 코인",
                    "Walk-Forward 배치",
                    fmt(req.getStartDate()), fmt(req.getEndDate()), req.getTimeframe(), asException(e));
        } finally {
            cancelRequested.remove(jobId);
        }
    }

    private static long countVerdict(List<Map<String, Object>> results, String verdict) {
        return results.stream()
                .filter(r -> !r.containsKey("error") && verdict.equals(r.get("verdict")))
                .count();
    }

    private Map<String, Object> buildWalkForwardSummary(List<Map<String, Object>> results) {
        Map<String, Object> summary = new HashMap<>();
        summary.put("totalCount", results.size());
        summary.put("failCount", results.stream().filter(r -> r.containsKey("error")).count());
        // ⚠️ 2026-09-09 수정: 여기서 세던 "ROBUST" 는 **어떤 코드도 만들지 않는 값**이었다.
        // WalkForwardTestRunner 가 내는 값은 ACCEPTABLE / CAUTION / OVERFITTING (+ INSUFFICIENT_DATA) 라
        // robustCount 는 항상 0 이었고, overfittingCount 를 뺄셈으로 구하는 탓에
        // **양호 판정이 전부 과적합으로 집계**됐다. 09-09 재검증에서 실제로 확인됐다.
        long acceptableCount = countVerdict(results, "ACCEPTABLE");
        long cautionCount    = countVerdict(results, "CAUTION");
        long insufficient    = countVerdict(results, WalkForwardTestRunner.VERDICT_INSUFFICIENT_DATA);
        long holdOutFailed   = countVerdict(results, WalkForwardTestRunner.VERDICT_HOLD_OUT_FAILED);
        long overfitting     = countVerdict(results, "OVERFITTING");
        long eligibleCount   = results.stream()
                .filter(r -> !r.containsKey("error") && Boolean.TRUE.equals(r.get("promotionEligible")))
                .count();

        summary.put("acceptableCount", acceptableCount);
        // 기존 소비자 호환 — robustCount 키를 읽는 화면이 있어 같은 값을 함께 싣는다.
        summary.put("robustCount", acceptableCount);
        summary.put("cautionCount", cautionCount);
        summary.put("insufficientCount", insufficient);
        summary.put("holdOutFailedCount", holdOutFailed);
        summary.put("overfittingCount", overfitting);
        summary.put("eligibleCount", eligibleCount);
        return summary;
    }

    // ── Job 조회 ──────────────────────────────────────────────────────────────────

    @Transactional(readOnly = true)
    public Map<String, Object> getJob(Long jobId) {
        BacktestJobEntity job = jobRepository.findById(jobId)
                .orElseThrow(() -> new IllegalArgumentException("백테스트 Job 없음: id=" + jobId));
        return jobToMap(job);
    }

    @Transactional(readOnly = true)
    public List<Map<String, Object>> listJobs() {
        return jobRepository.findAllByOrderByCreatedAtDesc().stream()
                .map(this::jobToMap)
                .toList();
    }

    /**
     * Job 취소.
     * <ul>
     *   <li>PENDING: DB 상태를 즉시 CANCELLED로 변경한다.</li>
     *   <li>RUNNING: cancelRequested 플래그를 세팅한다. 배치·WF 루프가 다음 iteration에서 감지하여
     *       현재 진행 중인 조합까지 완료 후 중단한다. SINGLE 작업은 백테스트 엔진 호출이 완료되기
     *       전에는 중단되지 않는다 (다음 chunk 시작 전에 감지).</li>
     * </ul>
     * @return 취소된 Job의 상태 맵
     */
    @Transactional
    public Map<String, Object> cancelJob(Long jobId) {
        BacktestJobEntity job = jobRepository.findById(jobId)
                .orElseThrow(() -> new IllegalArgumentException("백테스트 Job 없음: id=" + jobId));

        String status = job.getStatus();
        if ("COMPLETED".equals(status) || "FAILED".equals(status) || "CANCELLED".equals(status)) {
            throw new IllegalStateException("이미 종료된 Job은 취소할 수 없습니다: status=" + status);
        }

        if ("PENDING".equals(status)) {
            job.setStatus("CANCELLED");
            job.setErrorMessage("사용자 취소");
            jobRepository.save(job);
            log.info("Job 취소 (PENDING): jobId={}", jobId);
        } else {
            // RUNNING: 플래그 세팅 + DB 상태 선반영
            cancelRequested.put(jobId, Boolean.TRUE);
            job.setStatus("CANCELLED");
            job.setErrorMessage("사용자 취소 (진행 중 작업은 현재 조합 완료 후 중단)");
            jobRepository.save(job);
            log.info("Job 취소 요청 (RUNNING): jobId={}", jobId);
        }
        return jobToMap(job);
    }

    // ── 내부 헬퍼 ────────────────────────────────────────────────────────────────

    /**
     * 비동기 백테스트 작업을 스레드풀에 제출하고, 큐 포화 등으로 거부되면
     * Job 레코드가 PENDING 상태로 영구 고착되지 않도록 즉시 FAILED 처리 후 예외를 전파한다.
     */
    private void dispatchOrMarkFailed(BacktestJobEntity job, Runnable dispatchAction) {
        try {
            dispatchAction.run();
        } catch (RejectedExecutionException e) {
            log.error("백테스트 큐 포화로 작업 거부: jobId={}, error={}", job.getId(), e.getMessage());
            job.setStatus("FAILED");
            job.setErrorMessage("백테스트 대기열 포화로 실행이 거부되었습니다. 잠시 후 다시 시도해 주세요.");
            jobRepository.save(job);
            throw e;
        }
    }

    /**
     * 최종(COMPLETED/FAILED) 상태를 조건부 UPDATE 로 저장한다. DB 가 그 사이 CANCELLED 로
     * 바뀌었으면 영향 행 0 → 메모리 엔티티를 CANCELLED 로 맞추고 false 를 반환한다(완료 알림 생략).
     */
    private boolean persistFinalUnlessCancelled(BacktestJobEntity job) {
        int updated = jobRepository.updateStatusIfNotCancelled(job.getId(), job.getStatus(),
                job.getCompletedChunks(), job.getBacktestRunId(), job.getErrorMessage());
        if (updated == 0) {
            log.info("최종 상태 갱신 생략(이미 CANCELLED): jobId={}", job.getId());
            job.setStatus("CANCELLED");
            return false;
        }
        return true;
    }

    /**
     * 비동기 실행 실패를 FAILED 로 조건부 저장한다. DB 가 이미 CANCELLED 면 영향 행 0 →
     * FAILED 로 덮어쓰지 않고 메모리 엔티티를 CANCELLED 로 맞춘 뒤 false 를 반환한다(실패 알림 생략).
     */
    private boolean persistFailedUnlessCancelled(BacktestJobEntity job, Throwable e) {
        String message = truncate(e.getMessage(), 1000);
        int updated = jobRepository.updateStatusIfNotCancelled(job.getId(), "FAILED",
                job.getCompletedChunks(), job.getBacktestRunId(), message);
        if (updated == 0) {
            log.info("실패 상태 갱신 생략(이미 CANCELLED): jobId={}", job.getId());
            job.setStatus("CANCELLED");
            return false;
        }
        job.setStatus("FAILED");
        job.setErrorMessage(message);
        return true;
    }

    /** DB 최신 기준으로 해당 Job이 CANCELLED 상태인지 확인한다 (메모리 사본 덮어쓰기 방지). */
    private boolean isCancelledInDb(Long jobId) {
        return jobRepository.findById(jobId)
                .map(latest -> "CANCELLED".equals(latest.getStatus()))
                .orElse(false);
    }

    private static Exception asException(Throwable e) {
        return e instanceof Exception ex ? ex : new RuntimeException(e.getMessage(), e);
    }

    /** Job 엔티티를 PENDING 상태로 생성·저장한다. totalChunks가 null이면 미설정. */
    /**
     * 배치 조합 수 상한 검증 — createJob 전에 호출해 초과 시 PENDING 레코드 없이 400 으로 거부한다.
     *
     * @throws IllegalArgumentException 조합이 0개 이하이거나 {@link #MAX_BATCH_COMBINATIONS} 초과
     */
    static int validateBatchCombinationLimit(int total, String jobLabel) {
        return validateBatchCombinationLimit((long) total, jobLabel);
    }

    /** long 곱셈 결과로 검사하는 오버로드 — 정수 오버플로우로 상한을 우회하지 못하게 한다. */
    static int validateBatchCombinationLimit(long total, String jobLabel) {
        if (total <= 0) {
            throw new IllegalArgumentException("실행할 백테스트 조합이 1개 이상이어야 합니다.");
        }
        if (total > MAX_BATCH_COMBINATIONS) {
            throw new IllegalArgumentException(jobLabel + " 조합 수(" + total + "개)가 최대 허용치("
                    + MAX_BATCH_COMBINATIONS + "개)를 초과했습니다. 범위를 나누어 요청해 주세요.");
        }
        return (int) total;
    }

    private BacktestJobEntity createJob(String jobType, String coinPair, String strategyName,
                                        String timeframe, Object request, Integer totalChunks) {
        BacktestJobEntity job = BacktestJobEntity.builder()
                .jobType(jobType)
                .status("PENDING")
                .coinPair(coinPair)
                .strategyName(strategyName)
                .timeframe(timeframe)
                .requestJson(toJson(request))
                .totalChunks(totalChunks)
                .build();
        return jobRepository.save(job);
    }

    /**
     * 캔들 총 건수를 청크 한 페이지로 조회하여 추정한다.
     * count 쿼리보다 빠르게 대략적인 건수를 파악할 수 있다.
     */
    private int countCandles(String coinPair, String timeframe, Instant start, Instant end) {
        Page<?> firstPage = candleDataRepository.findCandlesPage(
                coinPair, timeframe, start, end, PageRequest.of(0, 1));
        return (int) firstPage.getTotalElements();
    }

    private Map<String, Object> buildMultiStrategySummary(List<Map<String, Object>> results, String coinPair) {
        Map<String, Object> summary = new HashMap<>();
        summary.put("totalCount", results.size());
        summary.put("failCount", results.stream().filter(r -> r.containsKey("error")).count());

        // 최고 수익률 전략 찾기
        results.stream()
                .filter(r -> !r.containsKey("error") && r.get("totalReturn") != null)
                .max((a, b) -> {
                    java.math.BigDecimal ra = (java.math.BigDecimal) a.get("totalReturn");
                    java.math.BigDecimal rb = (java.math.BigDecimal) b.get("totalReturn");
                    return ra.compareTo(rb);
                })
                .ifPresent(best -> {
                    Map<String, Object> metrics = new HashMap<>();
                    metrics.put("totalReturn", best.get("totalReturn"));
                    metrics.put("winRate",     best.get("winRate"));
                    metrics.put("maxDrawdown", best.get("maxDrawdown"));
                    metrics.put("sharpeRatio", best.get("sharpe"));
                    metrics.put("totalTrades", best.get("totalTrades"));
                    summary.put("bestStrategy", best.get("strategy"));
                    summary.put("metrics", metrics);
                });

        return summary;
    }

    private Map<String, Object> jobToMap(BacktestJobEntity job) {
        Map<String, Object> map = new HashMap<>();
        map.put("id",              job.getId());
        map.put("jobType",         job.getJobType());
        map.put("status",          job.getStatus());
        map.put("coinPair",        job.getCoinPair());
        map.put("strategyName",    job.getStrategyName());
        map.put("timeframe",       job.getTimeframe());
        map.put("totalCandles",    job.getTotalCandles());
        map.put("totalChunks",     job.getTotalChunks());
        map.put("completedChunks", job.getCompletedChunks());
        map.put("backtestRunId",   job.getBacktestRunId());
        map.put("errorMessage",    job.getErrorMessage());
        map.put("createdAt",       job.getCreatedAt());
        map.put("updatedAt",       job.getUpdatedAt());
        // 진행률 (%)
        if (job.getTotalChunks() != null && job.getTotalChunks() > 0) {
            int pct = (int) (100.0 * job.getCompletedChunks() / job.getTotalChunks());
            map.put("progressPct", pct);
        }
        return map;
    }

    private String toJson(Object obj) {
        try {
            return objectMapper.writeValueAsString(obj);
        } catch (Exception e) {
            return "{}";
        }
    }

    private String truncate(String s, int maxLen) {
        if (s == null) return null;
        return s.length() > maxLen ? s.substring(0, maxLen) + "..." : s;
    }

    private String fmt(LocalDate date) {
        return date != null ? date.format(DATE_FMT) : "N/A";
    }
}
