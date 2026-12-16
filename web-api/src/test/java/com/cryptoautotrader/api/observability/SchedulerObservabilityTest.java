package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.config.SchedulerConfig;
import com.cryptoautotrader.api.controller.RuntimeObservabilityController;
import com.cryptoautotrader.api.observability.SchedulerObservabilityRegistry.ScheduleKind;
import com.cryptoautotrader.api.observability.SchedulerObservabilityRegistry.TaskSnapshot;
import com.cryptoautotrader.api.service.DynamicTradingService;
import com.cryptoautotrader.api.service.ExchangeHealthMonitor;
import com.cryptoautotrader.api.service.LiveTradingService;
import com.cryptoautotrader.api.service.OrderExecutionEngine;
import com.cryptoautotrader.api.service.RealtimeProtectionDispatcher;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.Timer;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.Async;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;
import org.springframework.scheduling.support.ScheduledMethodRunnable;

import java.lang.reflect.Method;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * FD10 — 스케줄러 비침투 계측({@link SchedulerObservabilityRegistry},
 * {@link ObservingThreadPoolTaskScheduler}) 및 {@link RuntimeMetricsBinder},
 * {@link RuntimeObservabilityController} 단위 검증.
 */
class SchedulerObservabilityTest {

    /** 결정론적 시계 제어용 가변 Clock. */
    private static final class MutableClock extends Clock {
        private final AtomicReference<Instant> current;

        MutableClock(Instant initial) {
            this.current = new AtomicReference<>(initial);
        }

        void advance(Duration delta) {
            current.updateAndGet(t -> t.plus(delta));
        }

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }

        @Override
        public Instant instant() {
            return current.get();
        }
    }

    /** {@link ScheduledMethodRunnable} 태스크명 추출 테스트용 더미 타깃. */
    static final class SampleScheduledTarget {
        final AtomicInteger calls = new AtomicInteger();

        public void reconcileClosingPositions() {
            calls.incrementAndGet();
        }

        public void failingTick() {
            throw new IllegalStateException("의도된 테스트 예외");
        }
    }

    @Test
    void scheduledMethodRunnable_이름추출_및_이중래핑방지() throws Exception {
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        MutableClock clock = new MutableClock(Instant.parse("2026-12-16T00:00:00Z"));
        SchedulerObservabilityRegistry registry = new SchedulerObservabilityRegistry(meters, clock);

        SampleScheduledTarget target = new SampleScheduledTarget();
        Method method = SampleScheduledTarget.class.getMethod("reconcileClosingPositions");
        ScheduledMethodRunnable smr = new ScheduledMethodRunnable(target, method);

        Runnable wrappedOnce = registry.wrap(smr, ScheduleKind.FIXED_DELAY, 5_000L);
        Runnable wrappedTwice = registry.wrap(wrappedOnce, ScheduleKind.FIXED_DELAY, 5_000L);

        assertThat(wrappedTwice).isSameAs(wrappedOnce);

        wrappedTwice.run();

        assertThat(target.calls.get()).isEqualTo(1);
        List<TaskSnapshot> snapshots = registry.snapshotTasks();
        assertThat(snapshots).hasSize(1);
        assertThat(snapshots.get(0).taskName()).isEqualTo("SampleScheduledTarget.reconcileClosingPositions");
        assertThat(snapshots.get(0).runCount()).isEqualTo(1);
        assertThat(snapshots.get(0).runningCount()).isZero();
        assertThat(snapshots.get(0).lastIntervalLagMs()).isZero();

        Timer timer = meters.find("scheduler.task.duration")
                .tag("task", "SampleScheduledTarget.reconcileClosingPositions")
                .timer();
        assertThat(timer).isNotNull();
        assertThat(timer.count()).isEqualTo(1);
    }

    @Test
    void fixedDelay_실제주기드리프트_계산및최대치보존() throws Exception {
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        MutableClock clock = new MutableClock(Instant.parse("2026-12-16T00:00:00Z"));
        SchedulerObservabilityRegistry registry = new SchedulerObservabilityRegistry(meters, clock);

        SampleScheduledTarget target = new SampleScheduledTarget();
        Method method = SampleScheduledTarget.class.getMethod("reconcileClosingPositions");
        Runnable wrapped = registry.wrap(new ScheduledMethodRunnable(target, method), ScheduleKind.FIXED_DELAY, 5_000L);

        // 1회차 실행: 기준시각 없음 -> lag = 0ms
        wrapped.run();
        assertThat(registry.snapshotTasks().get(0).lastIntervalLagMs()).isZero();

        // 직전 종료 후 7,200ms 경과(설정 5,000ms 대비 +2,200ms 지연)
        clock.advance(Duration.ofMillis(7_200L));
        wrapped.run();

        TaskSnapshot snap2 = registry.snapshotTasks().get(0);
        assertThat(snap2.runCount()).isEqualTo(2);
        assertThat(snap2.lastIntervalLagMs()).isEqualTo(2_200L);
        assertThat(snap2.maxIntervalLagMs()).isEqualTo(2_200L);

        Gauge lagGauge = meters.find("scheduler.task.interval.lag.ms")
                .tag("task", "SampleScheduledTarget.reconcileClosingPositions")
                .gauge();
        assertThat(lagGauge).isNotNull();
        assertThat(lagGauge.value()).isEqualTo(2_200.0);

        // 3회차는 정상 5,000ms 뒤 실행 -> lastLag=0, maxLag=2,200 유지
        clock.advance(Duration.ofMillis(5_000L));
        wrapped.run();

        TaskSnapshot snap3 = registry.snapshotTasks().get(0);
        assertThat(snap3.lastIntervalLagMs()).isZero();
        assertThat(snap3.maxIntervalLagMs()).isEqualTo(2_200L);
    }

    @Test
    void fixedRate_직전시작시각기준_드리프트계산() {
        MutableClock clock = new MutableClock(Instant.parse("2026-12-16T00:00:00Z"));
        SchedulerObservabilityRegistry registry = new SchedulerObservabilityRegistry(null, clock);

        Runnable task = new Runnable() {
            @Override
            public void run() {
                // 실행 자체가 3초 걸렸다고 가정
                clock.advance(Duration.ofSeconds(3));
            }

            @Override
            public String toString() {
                return "com.cryptoautotrader.api.service.FakeService.rateJob";
            }
        };

        Runnable wrapped = registry.wrap(task, ScheduleKind.FIXED_RATE, 10_000L);
        wrapped.run(); // start=0s, end=3s

        // 다음 시작이 11.5s에 발생 -> 직전 시작(0s) 대비 11.5s 경과 -> lag = 1,500ms
        clock.advance(Duration.ofMillis(8_500L));
        wrapped.run();

        TaskSnapshot snap = registry.snapshotTasks().get(0);
        assertThat(snap.taskName()).isEqualTo("FakeService.rateJob");
        assertThat(snap.lastIntervalLagMs()).isEqualTo(1_500L);
        assertThat(snap.maxIntervalLagMs()).isEqualTo(1_500L);
    }

    @Test
    void cron작업은_주기드리프트0고정_지연바인딩정상동작() {
        MutableClock clock = new MutableClock(Instant.parse("2026-12-16T00:00:00Z"));
        SchedulerObservabilityRegistry registry = new SchedulerObservabilityRegistry();

        Runnable cronTask = new Runnable() {
            @Override
            public void run() {
                // no-op
            }

            @Override
            public String toString() {
                return "com.cryptoautotrader.api.service.DailyJob.runCron";
            }
        };

        Runnable wrapped = registry.wrap(cronTask, ScheduleKind.CRON, 0L);

        // 나중에 MeterBinder.bindTo가 호출돼도 기존 등록 태스크에 정상 바인딩되어야 함
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        registry.bindTo(meters);

        wrapped.run();
        clock.advance(Duration.ofHours(24));
        wrapped.run();

        TaskSnapshot snap = registry.snapshotTasks().get(0);
        assertThat(snap.taskName()).isEqualTo("DailyJob.runCron");
        assertThat(snap.scheduleKind()).isEqualTo("CRON");
        assertThat(snap.runCount()).isEqualTo(2);
        assertThat(snap.lastIntervalLagMs()).isZero();
        assertThat(meters.find("scheduler.task.duration").tag("task", "DailyJob.runCron").timer().count())
                .isEqualTo(2);
    }

    @Test
    void 예외발생시_카운터및유형만기록하고_원래예외재전파() throws Exception {
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        MutableClock clock = new MutableClock(Instant.parse("2026-12-16T00:00:00Z"));
        SchedulerObservabilityRegistry registry = new SchedulerObservabilityRegistry(meters, clock);

        SampleScheduledTarget target = new SampleScheduledTarget();
        Method method = SampleScheduledTarget.class.getMethod("failingTick");
        Runnable wrapped = registry.wrap(new ScheduledMethodRunnable(target, method), ScheduleKind.FIXED_DELAY, 1_000L);

        assertThatThrownBy(wrapped::run)
                .isInstanceOf(IllegalStateException.class)
                .hasMessage("의도된 테스트 예외");

        TaskSnapshot snap = registry.snapshotTasks().get(0);
        assertThat(snap.runCount()).isEqualTo(1);
        assertThat(snap.errorCount()).isEqualTo(1);
        assertThat(snap.runningCount()).isZero();
        assertThat(snap.lastErrorType()).isEqualTo("IllegalStateException");
        assertThat(snap.lastErrorAt()).isNotNull();

        Counter errCounter = meters.find("scheduler.task.error")
                .tag("task", "SampleScheduledTarget.failingTick")
                .counter();
        assertThat(errCounter).isNotNull();
        assertThat(errCounter.count()).isEqualTo(1.0);
    }

    @Test
    void observingScheduler_실제스케줄등록및실행계측() throws Exception {
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        SchedulerObservabilityRegistry registry = new SchedulerObservabilityRegistry(meters, Clock.systemUTC());
        ObservingThreadPoolTaskScheduler scheduler = new ObservingThreadPoolTaskScheduler(registry);
        scheduler.setPoolSize(2);
        scheduler.setThreadNamePrefix("test-obs-");
        scheduler.initialize();

        try {
            SampleScheduledTarget target = new SampleScheduledTarget();
            Method method = SampleScheduledTarget.class.getMethod("reconcileClosingPositions");
            var future = scheduler.schedule(
                    new ScheduledMethodRunnable(target, method),
                    Instant.now()
            );
            future.get();

            assertThat(target.calls.get()).isEqualTo(1);
            assertThat(registry.snapshotTasks())
                    .extracting(TaskSnapshot::taskName)
                    .contains("SampleScheduledTarget.reconcileClosingPositions");
            assertThat(registry.snapshotTasks().get(0).runCount()).isEqualTo(1);
        } finally {
            scheduler.shutdown();
        }
    }

    @Test
    void runtimeMetricsBinder_거래소_보호디스패처_비동기풀_바인딩및컨트롤러스냅숏() {
        SimpleMeterRegistry meters = new SimpleMeterRegistry();
        ExchangeHealthMonitor monitor = new ExchangeHealthMonitor(mock(ApplicationEventPublisher.class));
        monitor.setWebSocketConnected(true);

        RealtimeProtectionDispatcher dispatcher = mock(RealtimeProtectionDispatcher.class);
        when(dispatcher.snapshot(RealtimeProtectionDispatcher.LIVE))
                .thenReturn(new RealtimeProtectionDispatcher.Snapshot("LIVE", 2L, 1L, 1, 3, 10L, 0L, "sat", "ovf"));
        when(dispatcher.snapshot(RealtimeProtectionDispatcher.DYNAMIC))
                .thenReturn(new RealtimeProtectionDispatcher.Snapshot("DYNAMIC", 0L, 0L, 0, 0, 5L, 1L, null, null));

        ThreadPoolTaskExecutor exec = new ThreadPoolTaskExecutor();
        exec.setCorePoolSize(1);
        exec.setMaxPoolSize(2);
        exec.setQueueCapacity(25);
        exec.setThreadNamePrefix("test-async-");
        exec.initialize();

        try {
            RuntimeMetricsBinder binder = new RuntimeMetricsBinder(
                    () -> monitor,
                    () -> dispatcher,
                    () -> null,
                    () -> Map.of("orderExecutor", exec),
                    () -> null
            );
            // null 레지스트리 호출 시 무오류
            binder.bindTo(null);
            // 실제 레지스트리 바인딩
            binder.bindTo(meters);

            assertThat(meters.find("exchange.ws.connected").gauge().value()).isEqualTo(1.0);
            assertThat(meters.find("exchange.health.status.code").gauge().value()).isEqualTo(1.0);
            assertThat(meters.find("realtime.protection.pending.events").tag("engine", "LIVE").gauge().value())
                    .isEqualTo(3.0);
            assertThat(meters.find("realtime.protection.rejected").tag("engine", "LIVE").functionCounter().count())
                    .isEqualTo(2.0);
            assertThat(meters.find("realtime.protection.failures").tag("engine", "DYNAMIC").functionCounter().count())
                    .isEqualTo(1.0);
            assertThat(meters.find("async.executor.max.pool.size").tag("name", "orderExecutor").gauge().value())
                    .isEqualTo(2.0);
            assertThat(meters.find("async.executor.queue.remaining").tag("name", "orderExecutor").gauge().value())
                    .isEqualTo(25.0);

            SchedulerObservabilityRegistry reg = new SchedulerObservabilityRegistry(meters, Clock.systemUTC());
            RuntimeObservabilityController controller = new RuntimeObservabilityController(reg, binder);
            var response = controller.runtimeMetrics();

            assertThat(response.isSuccess()).isTrue();
            assertThat(response.getData()).containsKeys(
                    "collectedAt", "schedulerPool", "schedulerPools", "schedulers", "asyncPools",
                    "exchangeHealth", "realtimeProtection", "dbPool"
            );
            assertThat(binder.snapshotAsyncPools()).hasSize(1);
            assertThat(binder.snapshotAsyncPools().get(0).name()).isEqualTo("orderExecutor");
            assertThat(binder.snapshotExchangeHealth()).containsEntry("status", "UP");
            assertThat(binder.snapshotDbPool()).isNull();
        } finally {
            exec.shutdown();
        }
    }

    /** FD10 2차 소형 컨텍스트 검증용 설정 — 두 스케줄러 풀과 기본 {@code taskExecutor} 공존 검증. */
    @Configuration
    @EnableAsync
    static class DualSchedulerProbeConfig {

        @Bean(name = "taskExecutor")
        Executor taskExecutor() {
            ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
            executor.setCorePoolSize(1);
            executor.setMaxPoolSize(2);
            executor.setQueueCapacity(10);
            executor.setThreadNamePrefix("probe-async-");
            executor.initialize();
            return executor;
        }

        @Bean
        DualSchedulerProbe probe() {
            return new DualSchedulerProbe();
        }
    }

    /** 기본 스케줄러, 핵심 5초 스케줄러, 미지정 {@code @Async}의 실제 실행 스레드를 기록하는 프로브. */
    static class DualSchedulerProbe {
        private final CountDownLatch defaultLatch = new CountDownLatch(1);
        private final CountDownLatch criticalLatch = new CountDownLatch(1);
        private final AtomicReference<String> defaultThread = new AtomicReference<>();
        private final AtomicReference<String> criticalThread = new AtomicReference<>();

        public CountDownLatch getDefaultLatch() {
            return defaultLatch;
        }

        public CountDownLatch getCriticalLatch() {
            return criticalLatch;
        }

        public String getDefaultThread() {
            return defaultThread.get();
        }

        public String getCriticalThread() {
            return criticalThread.get();
        }

        @Scheduled(fixedDelay = 60_000, initialDelay = 10)
        public void defaultTask() {
            defaultThread.compareAndSet(null, Thread.currentThread().getName());
            defaultLatch.countDown();
        }

        @Scheduled(fixedDelay = 60_000, initialDelay = 10, scheduler = "criticalTaskScheduler")
        public void criticalTask() {
            criticalThread.compareAndSet(null, Thread.currentThread().getName());
            criticalLatch.countDown();
        }

        @Async
        public CompletableFuture<String> asyncWithoutQualifier() {
            return CompletableFuture.completedFuture(Thread.currentThread().getName());
        }
    }

    @Test
    void fd10_2차_두스케줄러풀_분리라우팅_이중래핑방지_Async격리_및_RuntimeMetricsBinder다중빈지원() throws Exception {
        try (AnnotationConfigApplicationContext ctx = new AnnotationConfigApplicationContext()) {
            ctx.register(SchedulerConfig.class, DualSchedulerProbeConfig.class, RuntimeMetricsBinder.class);
            ctx.refresh();

            DualSchedulerProbe probe = ctx.getBean(DualSchedulerProbe.class);
            assertThat(probe.getDefaultLatch().await(5, TimeUnit.SECONDS)).isTrue();
            assertThat(probe.getCriticalLatch().await(5, TimeUnit.SECONDS)).isTrue();

            assertThat(probe.getDefaultThread()).startsWith("scheduler-");
            assertThat(probe.getCriticalThread()).startsWith("critical-scheduler-");

            // @Primary 미부여 검증: 실행기 미지정 @Async는 taskExecutor(probe-async-)로 가야 한다
            String asyncThread = probe.asyncWithoutQualifier().get(5, TimeUnit.SECONDS);
            assertThat(asyncThread).startsWith("probe-async-");

            // 두 풀 모두 동일 레지스트리로 이중 래핑 없이 1회씩 관측
            SchedulerObservabilityRegistry registry = ctx.getBean(SchedulerObservabilityRegistry.class);
            List<TaskSnapshot> snapshots = registry.snapshotTasks();
            assertThat(snapshots).extracting(TaskSnapshot::taskName)
                    .contains("DualSchedulerProbe.defaultTask", "DualSchedulerProbe.criticalTask");
            assertThat(snapshots).filteredOn(s -> s.taskName().equals("DualSchedulerProbe.defaultTask"))
                    .singleElement().satisfies(s -> assertThat(s.runCount()).isEqualTo(1));
            assertThat(snapshots).filteredOn(s -> s.taskName().equals("DualSchedulerProbe.criticalTask"))
                    .singleElement().satisfies(s -> assertThat(s.runCount()).isEqualTo(1));

            // 다중 ThreadPoolTaskScheduler 빈이 공존해도 RuntimeMetricsBinder가 예외 없이 두 풀을 모두 노출해야 한다
            RuntimeMetricsBinder binder = ctx.getBean(RuntimeMetricsBinder.class);
            RuntimeMetricsBinder.SchedulerPoolSnapshot defaultSnap = binder.snapshotSchedulerPool();
            assertThat(defaultSnap).isNotNull();
            assertThat(defaultSnap.corePoolSize()).isEqualTo(8);

            Map<String, RuntimeMetricsBinder.SchedulerPoolSnapshot> allPools = binder.snapshotSchedulerPools();
            assertThat(allPools).containsOnlyKeys("criticalTaskScheduler", "taskScheduler");
            assertThat(allPools.get("taskScheduler").corePoolSize()).isEqualTo(8);
            assertThat(allPools.get("criticalTaskScheduler").corePoolSize()).isEqualTo(4);

            // 두 빈 모두 ObservingThreadPoolTaskScheduler 인스턴스여야 함
            assertThat(ctx.getBean("taskScheduler", ThreadPoolTaskScheduler.class))
                    .isInstanceOf(ObservingThreadPoolTaskScheduler.class);
            assertThat(ctx.getBean("criticalTaskScheduler", ThreadPoolTaskScheduler.class))
                    .isInstanceOf(ObservingThreadPoolTaskScheduler.class);
        }
    }

    @Test
    void fd10_2차_핵심5초스케줄러4종_criticalTaskScheduler_어노테이션고정검증() throws Exception {
        Map<Class<?>, List<String>> expectedCriticalMethods = Map.of(
                LiveTradingService.class, List.of("reconcileClosingPositions", "pollRestTickerFallback"),
                DynamicTradingService.class, List.of("reconcileDynamicClosingPositions"),
                OrderExecutionEngine.class, List.of("pollActiveOrders")
        );

        for (Map.Entry<Class<?>, List<String>> entry : expectedCriticalMethods.entrySet()) {
            for (String methodName : entry.getValue()) {
                Method method = entry.getKey().getDeclaredMethod(methodName);
                Scheduled scheduled = method.getAnnotation(Scheduled.class);
                assertThat(scheduled)
                        .as(entry.getKey().getSimpleName() + "." + methodName + " @Scheduled 존재")
                        .isNotNull();
                assertThat(scheduled.scheduler())
                        .as(entry.getKey().getSimpleName() + "." + methodName + " 전용 풀 지정")
                        .isEqualTo("criticalTaskScheduler");
                assertThat(scheduled.fixedDelay())
                        .as(entry.getKey().getSimpleName() + "." + methodName + " 5초 주기 유지")
                        .isEqualTo(5_000L);
            }
        }
    }
}
