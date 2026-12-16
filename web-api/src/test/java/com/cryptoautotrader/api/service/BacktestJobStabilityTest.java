package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.config.AsyncConfig;
import com.cryptoautotrader.api.dto.BacktestRequest;
import com.cryptoautotrader.api.dto.BatchBacktestRequest;
import com.cryptoautotrader.api.dto.MultiStrategyBacktestRequest;
import com.cryptoautotrader.api.dto.MultiTimeframeBatchRequest;
import com.cryptoautotrader.api.dto.WalkForwardBatchRequest;
import com.cryptoautotrader.api.entity.BacktestJobEntity;
import com.cryptoautotrader.api.repository.BacktestJobRepository;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.core.task.TaskRejectedException;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyDouble;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyMap;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * Wave 22 백테스트 비동기 잡 엔진 안정성 회귀 테스트.
 *
 * <p>검증 항목:
 * <ol>
 *   <li>{@link AsyncConfig#backtestExecutor()}가 큐 포화 시 묵시적 드롭 대신 {@link ThreadPoolExecutor.AbortPolicy}를 사용한다.</li>
 *   <li>제출 시 {@link TaskRejectedException}이 발생하면 Job이 PENDING으로 고착되지 않고 즉시 FAILED로 저장된다.</li>
 *   <li>비동기 배치 실행 중 {@link Error}(예: {@link OutOfMemoryError})가 발생해도 RUNNING으로 고착되지 않고 FAILED로 전이된다.</li>
 *   <li>멀티타임프레임/Walk-Forward 배치 실행 중 취소되면 COMPLETED로 덮어쓰이지 않고 CANCELLED가 보존된다.</li>
 * </ol>
 */
@ExtendWith(MockitoExtension.class)
class BacktestJobStabilityTest {

    @Mock
    private BacktestJobRepository jobRepository;

    @Mock
    private BacktestService backtestService;

    @Mock
    private TelegramNotificationService telegramService;

    @Mock
    private CandleDataRepository candleDataRepository;

    private BacktestJobService service;

    @BeforeEach
    void setUp() {
        service = new BacktestJobService(
                jobRepository,
                backtestService,
                telegramService,
                candleDataRepository,
                new ObjectMapper()
        );
    }

    @Test
    @DisplayName("AsyncConfig.backtestExecutor는 큐 포화 시 AbortPolicy로 즉시 거부 예외를 던진다")
    void backtestExecutorUsesAbortPolicy() {
        AsyncConfig config = new AsyncConfig();
        ThreadPoolTaskExecutor executor = (ThreadPoolTaskExecutor) config.backtestExecutor();
        try {
            assertThat(executor.getThreadPoolExecutor().getRejectedExecutionHandler())
                    .isInstanceOf(ThreadPoolExecutor.AbortPolicy.class);
        } finally {
            executor.shutdown();
        }
    }

    @Test
    @DisplayName("스레드풀 큐 포화로 TaskRejectedException 발생 시 Job을 즉시 FAILED 처리하고 예외를 전파한다")
    void submitMarksJobFailedWhenQueueFull() {
        BacktestJobEntity saved = BacktestJobEntity.builder()
                .id(101L)
                .jobType("SINGLE")
                .status("PENDING")
                .coinPair("KRW-BTC")
                .strategyName("DAILY_SMA20")
                .timeframe("H1")
                .build();
        when(jobRepository.save(any(BacktestJobEntity.class))).thenReturn(saved);

        BacktestJobService selfProxy = mock(BacktestJobService.class);
        doThrow(new TaskRejectedException("queue full"))
                .when(selfProxy).executeSingleAsync(any(), any());
        ReflectionTestUtils.setField(service, "self", selfProxy);

        BacktestRequest req = new BacktestRequest();
        req.setCoinPair("KRW-BTC");
        req.setStrategyType("DAILY_SMA20");
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 2, 1));
        req.setInitialCapital(BigDecimal.valueOf(1_000_000));

        assertThatThrownBy(() -> service.submitSingleJob(req))
                .isInstanceOf(TaskRejectedException.class);

        assertThat(saved.getStatus()).isEqualTo("FAILED");
        assertThat(saved.getErrorMessage()).contains("대기열 포화");
    }

    @Test
    @DisplayName("배치 백테스트 중 Error(OutOfMemoryError)가 발생해도 RUNNING 고착 없이 FAILED로 전이한다")
    void batchAsyncCatchesThrowableAndMarksFailed() {
        BacktestJobEntity job = BacktestJobEntity.builder()
                .id(202L)
                .jobType("BATCH")
                .status("PENDING")
                .coinPair("1개 코인")
                .strategyName("1개 전략")
                .timeframe("H1")
                .totalChunks(1)
                .build();
        when(jobRepository.findById(202L)).thenReturn(Optional.of(job));
        when(backtestService.runBatchBacktest(
                anyList(), anyList(), anyString(),
                any(), any(), any(), any(), any(),
                any(), any(), any(), any(), any()
        )).thenThrow(new OutOfMemoryError("simulated heap exhaustion"));
        when(jobRepository.updateStatusIfNotCancelled(any(), anyString(), any(), any(), any())).thenReturn(1);

        BatchBacktestRequest req = new BatchBacktestRequest();
        req.setCoinPairs(List.of("KRW-BTC"));
        req.setStrategyTypes(List.of("DAILY_SMA20"));
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 2, 1));
        req.setInitialCapital(BigDecimal.valueOf(1_000_000));

        service.executeBatchAsync(202L, req);

        assertThat(job.getStatus()).isEqualTo("FAILED");
        assertThat(job.getErrorMessage()).contains("simulated heap exhaustion");
        verify(telegramService).notifyBacktestFailed(any(), anyString(), anyString(), anyString(), anyString(), anyString(), any(Exception.class));
    }

    @Test
    @DisplayName("멀티타임프레임 배치 실행 중 cancelJob 호출 시 COMPLETED로 덮어쓰지 않고 CANCELLED를 보존한다")
    void multiTimeframeBatchPreservesCancelledStatus() {
        BacktestJobEntity job = BacktestJobEntity.builder()
                .id(303L)
                .jobType("MULTI_TIMEFRAME_BATCH")
                .status("PENDING")
                .coinPair("1개 코인")
                .strategyName("2개 전략")
                .timeframe("H1")
                .totalChunks(2)
                .build();
        AtomicReference<BacktestJobEntity> dbState = new AtomicReference<>(job);
        when(jobRepository.findById(303L)).thenAnswer(inv -> Optional.of(dbState.get()));

        AtomicInteger callCount = new AtomicInteger(0);
        when(backtestService.runBacktest(
                anyString(), anyString(), anyString(),
                any(), any(), any(), any(), any(),
                anyMap(), anyBoolean(), any(), any()
        )).thenAnswer(invocation -> {
            int c = callCount.incrementAndGet();
            if (c == 1) {
                // 첫 조합 수행 중 사용자 취소 요청 시뮬레이션 (별도 트랜잭션이 DB를 CANCELLED로 갱신하고 cancelRequested 세팅)
                BacktestJobEntity dbCopy = BacktestJobEntity.builder()
                        .id(303L)
                        .status("RUNNING")
                        .build();
                dbState.set(dbCopy);
                service.cancelJob(303L);
            }
            return new HashMap<>(Map.of("totalReturn", BigDecimal.ONE));
        });

        MultiTimeframeBatchRequest req = new MultiTimeframeBatchRequest();
        req.setTimeframes(List.of("H1"));
        req.setCoinPairs(List.of("KRW-BTC"));
        req.setStrategyTypes(List.of("DAILY_SMA20", "EMA_CROSS"));
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 2, 1));
        req.setInitialCapital(BigDecimal.valueOf(1_000_000));

        service.executeMultiTimeframeBatchAsync(303L, req);

        assertThat(callCount.get()).isEqualTo(1);
        assertThat(job.getStatus()).isEqualTo("CANCELLED");
        assertThat(job.getCompletedChunks()).isEqualTo(1);
        verify(telegramService, never()).notifyBacktestCompleted(any(), anyString(), anyString(), anyString(), anyString(), anyString(), anyMap());
    }

    @Test
    @DisplayName("Walk-Forward 배치 실행 중 마지막 조합에서 취소되어도 DB 취소 상태를 확인해 CANCELLED를 보존한다")
    void walkForwardBatchPreservesCancelledStatusEvenOnLastIteration() {
        BacktestJobEntity job = BacktestJobEntity.builder()
                .id(404L)
                .jobType("WALK_FORWARD_BATCH")
                .status("PENDING")
                .coinPair("1개 코인")
                .strategyName("1개 전략")
                .timeframe("H1")
                .totalChunks(1)
                .build();
        AtomicReference<BacktestJobEntity> dbState = new AtomicReference<>(job);
        when(jobRepository.findById(404L)).thenAnswer(inv -> Optional.of(dbState.get()));

        when(backtestService.runWalkForward(
                anyString(), anyString(), anyString(),
                any(), any(), anyDouble(), anyInt(), any(), any(), any(),
                any(), any(), any(), any(), any(), any(), any()
        )).thenAnswer(invocation -> {
            BacktestJobEntity dbCopy = BacktestJobEntity.builder()
                    .id(404L)
                    .status("RUNNING")
                    .build();
            dbState.set(dbCopy);
            service.cancelJob(404L);
            return new HashMap<>(Map.of("verdict", "ACCEPTABLE"));
        });

        WalkForwardBatchRequest req = new WalkForwardBatchRequest();
        req.setCoinPairs(List.of("KRW-BTC"));
        req.setStrategyTypes(List.of("DAILY_SMA20"));
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 2, 1));
        req.setInSampleRatio(0.7);
        req.setWindowCount(3);
        req.setInitialCapital(BigDecimal.valueOf(1_000_000));

        service.executeWalkForwardBatchAsync(404L, req);

        assertThat(job.getStatus()).isEqualTo("CANCELLED");
        verify(telegramService, never()).notifyWalkForwardBatchCompleted(any(), anyList(), anyString());
    }

    @Test
    @DisplayName("최종 완료 갱신 시 DB가 이미 CANCELLED여서 updateStatusIfNotCancelled가 0을 반환하면 텔레그램 완료 알림을 보내지 않고 CANCELLED를 보존한다")
    void finalUpdateRaceWithCancelPreservesCancelled() {
        BacktestJobEntity job = BacktestJobEntity.builder()
                .id(606L)
                .jobType("MULTI_STRATEGY")
                .status("PENDING")
                .coinPair("KRW-BTC")
                .strategyName("DAILY_SMA20")
                .timeframe("H1")
                .build();
        // 사전 점검(isCancelledInDb) 통과 후 최종 UPDATE 직전에 다른 트랜잭션이 CANCELLED 로 바꾼 경합
        when(jobRepository.findById(606L)).thenReturn(Optional.of(job));
        when(backtestService.runMultiStrategyBacktest(anyList(), anyString(), anyString(),
                any(), any(), any(), any(), any()))
                .thenReturn(List.of(new HashMap<>(Map.of("totalReturn", BigDecimal.ONE))));
        when(jobRepository.updateStatusIfNotCancelled(any(), anyString(), any(), any(), any())).thenReturn(0);

        MultiStrategyBacktestRequest req = new MultiStrategyBacktestRequest();
        req.setStrategyTypes(List.of("DAILY_SMA20"));
        req.setCoinPair("KRW-BTC");
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 2, 1));
        req.setInitialCapital(BigDecimal.valueOf(1_000_000));

        service.executeMultiStrategyAsync(606L, req);

        verify(jobRepository).updateStatusIfNotCancelled(606L, "COMPLETED", 1, null, null);
        assertThat(job.getStatus()).isEqualTo("CANCELLED");
        verify(telegramService, never()).notifyBacktestCompleted(any(), anyString(), anyString(), anyString(), anyString(), anyString(), anyMap());
    }

    @Test
    @DisplayName("비동기 실행 중 예외가 나도 DB가 이미 CANCELLED(updateStatusIfNotCancelled 0 반환)면 FAILED로 덮어쓰지 않고 실패 알림도 보내지 않는다")
    void failureAfterCancelPreservesCancelled() {
        BacktestJobEntity job = BacktestJobEntity.builder()
                .id(707L)
                .jobType("BATCH")
                .status("PENDING")
                .coinPair("1개 코인")
                .strategyName("1개 전략")
                .timeframe("H1")
                .totalChunks(1)
                .build();
        when(jobRepository.findById(707L)).thenReturn(Optional.of(job));
        when(backtestService.runBatchBacktest(
                anyList(), anyList(), anyString(),
                any(), any(), any(), any(), any(),
                any(), any(), any(), any(), any()
        )).thenThrow(new IllegalStateException("cancel race failure"));
        when(jobRepository.updateStatusIfNotCancelled(any(), anyString(), any(), any(), any())).thenReturn(0);

        BatchBacktestRequest req = new BatchBacktestRequest();
        req.setCoinPairs(List.of("KRW-BTC"));
        req.setStrategyTypes(List.of("DAILY_SMA20"));
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 2, 1));
        req.setInitialCapital(BigDecimal.valueOf(1_000_000));

        service.executeBatchAsync(707L, req);

        verify(jobRepository).updateStatusIfNotCancelled(any(), org.mockito.ArgumentMatchers.eq("FAILED"), any(), any(),
                org.mockito.ArgumentMatchers.eq("cancel race failure"));
        assertThat(job.getStatus()).isEqualTo("CANCELLED");
        assertThat(job.getErrorMessage()).isNull();
        verify(telegramService, never()).notifyBacktestFailed(any(), anyString(), anyString(), anyString(), anyString(), anyString(), any(Exception.class));
    }

    private static List<String> names(String prefix, int n) {
        return java.util.stream.IntStream.range(0, n).mapToObj(i -> prefix + i).toList();
    }

    @Test
    @DisplayName("배치 201개 조합(201코인 × 1전략)은 IllegalArgumentException 으로 거부되고 Job 을 저장하지 않는다")
    void batchOverLimitRejectedBeforeCreateJob() {
        BatchBacktestRequest req = new BatchBacktestRequest();
        req.setCoinPairs(names("KRW-C", 201));
        req.setStrategyTypes(List.of("DAILY_SMA20"));
        req.setTimeframe("H1");

        assertThatThrownBy(() -> service.submitBatchJob(req))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("201개")
                .hasMessageContaining("200개");
        verify(jobRepository, never()).save(any());
    }

    @Test
    @DisplayName("멀티타임프레임 220개 조합(10전략 × 11코인 × 2타임프레임)은 거부되고 Job 을 저장하지 않는다")
    void multiTimeframeOverLimitRejectedBeforeCreateJob() {
        MultiTimeframeBatchRequest req = new MultiTimeframeBatchRequest();
        req.setStrategyTypes(names("S", 10));
        req.setCoinPairs(names("KRW-C", 11));
        req.setTimeframes(List.of("H1", "H4"));

        assertThatThrownBy(() -> service.submitMultiTimeframeBatchJob(req))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("220개");
        verify(jobRepository, never()).save(any());
    }

    @Test
    @DisplayName("경계값 200개 조합(10코인 × 20전략)은 정상 통과해 Job 생성과 비동기 실행이 호출된다")
    void batchAtLimitAccepted() {
        BacktestJobEntity saved = BacktestJobEntity.builder().id(505L).jobType("BATCH").status("PENDING").build();
        when(jobRepository.save(any(BacktestJobEntity.class))).thenReturn(saved);
        BacktestJobService selfProxy = mock(BacktestJobService.class);
        ReflectionTestUtils.setField(service, "self", selfProxy);

        BatchBacktestRequest req = new BatchBacktestRequest();
        req.setCoinPairs(names("KRW-C", 10));
        req.setStrategyTypes(names("S", 20));
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 2, 1));
        req.setInitialCapital(BigDecimal.valueOf(1_000_000));

        assertThat(service.submitBatchJob(req)).isEqualTo(505L);
        verify(jobRepository).save(any(BacktestJobEntity.class));
        verify(selfProxy).executeBatchAsync(505L, req);
    }

    @Test
    @DisplayName("조합 수 검증 헬퍼는 0개와 정수 오버플로우 곱셈을 모두 거부한다")
    void validatorRejectsZeroAndOverflow() {
        assertThatThrownBy(() -> BacktestJobService.validateBatchCombinationLimit(0, "배치"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessage("실행할 백테스트 조합이 1개 이상이어야 합니다.");
        assertThatThrownBy(() -> BacktestJobService.validateBatchCombinationLimit(70_000L * 70_000L, "배치"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(BacktestJobService.validateBatchCombinationLimit(200, "배치")).isEqualTo(200);
    }
}
