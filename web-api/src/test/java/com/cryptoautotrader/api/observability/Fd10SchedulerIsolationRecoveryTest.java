package com.cryptoautotrader.api.observability;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;

import java.time.Clock;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * FD10 3차 — 격리 환경 실제 스케줄러 지연·회복 정량 실측.
 *
 * <p>SchedulerConfig 와 같은 구성(일반 taskScheduler 8 + criticalTaskScheduler 4, 둘 다
 * ObservingThreadPoolTaskScheduler, 공용 SchedulerObservabilityRegistry)을 축소 주기(50ms)로 띄운다.
 * DB·네트워크·SSH 없음.</p>
 */
class Fd10SchedulerIsolationRecoveryTest {

    private static final long PERIOD_MS = 50L;
    private static final long JITTER_LIMIT_MS = 150L;

    private SimpleMeterRegistry meterRegistry;
    private SchedulerObservabilityRegistry registry;
    private ThreadPoolTaskScheduler taskScheduler;
    private ThreadPoolTaskScheduler criticalTaskScheduler;
    private RuntimeMetricsBinder binder;
    private final CountDownLatch release = new CountDownLatch(1);

    @BeforeEach
    void setUp() {
        meterRegistry = new SimpleMeterRegistry();
        registry = new SchedulerObservabilityRegistry(meterRegistry, Clock.systemUTC());
        taskScheduler = build("fd10-scheduler-", 8, 30);
        criticalTaskScheduler = build("fd10-critical-scheduler-", 4, 20);
        Map<String, ThreadPoolTaskScheduler> pools = new LinkedHashMap<>();
        pools.put("taskScheduler", taskScheduler);
        pools.put("criticalTaskScheduler", criticalTaskScheduler);
        binder = new RuntimeMetricsBinder(() -> null, () -> null, () -> pools, Map::of, () -> null, true);
        binder.bindTo(meterRegistry);
    }

    private ThreadPoolTaskScheduler build(String prefix, int size, int awaitSec) {
        ObservingThreadPoolTaskScheduler s = new ObservingThreadPoolTaskScheduler(registry);
        s.setPoolSize(size);
        s.setThreadNamePrefix(prefix);
        // 시험 정리 시간 단축: 운영(true/30s·20s)과 달리 즉시 인터럽트로 끊는다.
        s.setWaitForTasksToCompleteOnShutdown(false);
        s.setAwaitTerminationSeconds(2);
        s.setErrorHandler(t -> { });
        s.initialize();
        return s;
    }

    @AfterEach
    void tearDown() {
        release.countDown();
        taskScheduler.shutdown();
        criticalTaskScheduler.shutdown();
        meterRegistry.close();
    }

    /** 레지스트리가 toString 에서 "Class.method" 태스크명을 추출하도록 이름을 준다. */
    private static Runnable named(String name, Runnable r) {
        return new Runnable() {
            @Override public void run() { r.run(); }
            @Override public String toString() { return "Fd10Probe." + name; }
        };
    }

    /** 일반 풀 8 스레드를 모두 장기 블로킹 작업으로 점유한다. */
    private CountDownLatch saturateGeneralPool(AtomicInteger interrupted) throws InterruptedException {
        int size = taskScheduler.getScheduledThreadPoolExecutor().getCorePoolSize();
        CountDownLatch started = new CountDownLatch(size);
        for (int i = 0; i < size; i++) {
            taskScheduler.schedule(named("longWatchlistTick", () -> {
                started.countDown();
                try {
                    release.await();
                } catch (InterruptedException e) {
                    interrupted.incrementAndGet();
                    Thread.currentThread().interrupt();
                }
            }), java.time.Instant.now());
        }
        assertThat(started.await(3, TimeUnit.SECONDS)).isTrue();
        // 포화 상태에서 추가 일반 작업은 대기열에 쌓인다
        taskScheduler.schedule(named("queuedGeneral", () -> { }), java.time.Instant.now());
        return started;
    }

    private static long[] jitterStats(List<Long> starts) {
        long sum = 0, max = 0;
        int n = 0;
        for (int i = 1; i < starts.size(); i++) {
            long j = Math.abs((starts.get(i) - starts.get(i - 1)) - PERIOD_MS);
            sum += j; max = Math.max(max, j); n++;
        }
        return new long[]{n == 0 ? 0 : sum / n, max, n};
    }

    private static long ms(long nanos) { return TimeUnit.NANOSECONDS.toMillis(nanos); }

    @Test
    void g2_generalPoolSaturated_criticalSafetyNetKeepsPeriod() throws Exception {
        saturateGeneralPool(new AtomicInteger());
        List<Long> starts = new CopyOnWriteArrayList<>();
        CountDownLatch ten = new CountDownLatch(12);
        criticalTaskScheduler.scheduleAtFixedRate(named("criticalReconcile", () -> {
            starts.add(System.nanoTime());
            ten.countDown();
        }), Duration.ofMillis(PERIOD_MS));
        assertThat(ten.await(3, TimeUnit.SECONDS)).isTrue();

        List<Long> startsMs = new ArrayList<>();
        for (Long s : starts) startsMs.add(ms(s));
        long[] st = jitterStats(startsMs);
        int genActive = taskScheduler.getScheduledThreadPoolExecutor().getActiveCount();
        int genQueue = taskScheduler.getScheduledThreadPoolExecutor().getQueue().size();
        System.out.printf("[FD10-G2] generalActive=%d/%d generalQueue=%d criticalTicks=%d avgJitterMs=%d maxJitterMs=%d%n",
                genActive, taskScheduler.getScheduledThreadPoolExecutor().getCorePoolSize(), genQueue, starts.size(), st[0], st[1]);

        assertThat(genActive).isEqualTo(8);
        assertThat(genQueue).isGreaterThanOrEqualTo(1);
        assertThat(st[2]).isGreaterThanOrEqualTo(10);
        assertThat(st[1]).isLessThanOrEqualTo(JITTER_LIMIT_MS);

        var snaps = registry.snapshotTasks();
        var critical = snaps.stream().filter(s -> s.taskName().equals("Fd10Probe.criticalReconcile")).findFirst().orElseThrow();
        var general = snaps.stream().filter(s -> s.taskName().equals("Fd10Probe.longWatchlistTick")).findFirst().orElseThrow();
        assertThat(critical.runCount()).isGreaterThanOrEqualTo(10);
        assertThat(critical.errorCount()).isZero();
        assertThat(general.runCount()).isZero();       // 아직 블로킹 중 — 완료 0
        assertThat(general.runningCount()).isEqualTo(8);
        assertThat(meterRegistry.get("scheduler.task.duration").tag("task", "Fd10Probe.criticalReconcile").timer().count())
                .isGreaterThanOrEqualTo(10);
        assertThat(meterRegistry.get("scheduler.task.running").tag("task", "Fd10Probe.longWatchlistTick").gauge().value())
                .isEqualTo(8.0);
        System.out.printf("[FD10-G2] registry critical.maxIntervalLagMs=%d general.running=%d%n",
                critical.maxIntervalLagMs(), general.runningCount());
    }

    @Test
    void g3_transientDelayAndException_recoverOnNextTick() throws Exception {
        List<Long> starts = new CopyOnWriteArrayList<>();
        List<Long> ends = new CopyOnWriteArrayList<>();
        AtomicInteger tick = new AtomicInteger();
        CountDownLatch done = new CountDownLatch(10);
        final int delayTick = 3, failTick = 6;
        // FIXED_DELAY: 예외 후에도 Spring ErrorHandler 가 삼켜 다음 틱이 계속 예약된다
        criticalTaskScheduler.scheduleWithFixedDelay(named("criticalOrderPoll", () -> {
            int n = tick.incrementAndGet();
            starts.add(System.nanoTime());
            try {
                if (n == delayTick) {
                    try { Thread.sleep(180); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
                }
                if (n == failTick) {
                    throw new IllegalStateException("fd10 injected");
                }
            } finally {
                ends.add(System.nanoTime());
                done.countDown();
            }
        }), Duration.ofMillis(PERIOD_MS));
        assertThat(done.await(5, TimeUnit.SECONDS)).isTrue();
        Thread.sleep(20);

        long delayDur = ms(ends.get(delayTick - 1) - starts.get(delayTick - 1));
        long recoverAfterDelay = ms(starts.get(delayTick) - ends.get(delayTick - 1));
        long recoverAfterFail = ms(starts.get(failTick) - ends.get(failTick - 1));
        long normalGap = ms(starts.get(1) - ends.get(0));
        System.out.printf("[FD10-G3] normalGapMs=%d injectedDelayDurMs=%d recoverAfterDelayMs=%d recoverAfterExceptionMs=%d%n",
                normalGap, delayDur, recoverAfterDelay, recoverAfterFail);

        assertThat(delayDur).isGreaterThanOrEqualTo(180);
        assertThat(recoverAfterDelay).isLessThanOrEqualTo(PERIOD_MS + JITTER_LIMIT_MS);
        assertThat(recoverAfterFail).isLessThanOrEqualTo(PERIOD_MS + JITTER_LIMIT_MS);
        assertThat(tick.get()).isGreaterThan(failTick);

        var snap = registry.snapshotTasks().stream()
                .filter(s -> s.taskName().equals("Fd10Probe.criticalOrderPoll")).findFirst().orElseThrow();
        assertThat(snap.errorCount()).isEqualTo(1);
        assertThat(snap.lastErrorType()).isEqualTo("IllegalStateException");
        assertThat(snap.lastErrorAt()).isNotNull();
        assertThat(snap.runCount()).isGreaterThanOrEqualTo(10);
        assertThat(snap.maxDurationMs()).isGreaterThanOrEqualTo(180);
        assertThat(snap.lastDurationMs()).isLessThan(180);
        assertThat(meterRegistry.get("scheduler.task.error").tag("task", "Fd10Probe.criticalOrderPoll").counter().count())
                .isEqualTo(1.0);
        assertThat(meterRegistry.get("scheduler.task.duration").tag("task", "Fd10Probe.criticalOrderPoll").timer().count())
                .isGreaterThanOrEqualTo(10);
        System.out.printf("[FD10-G3] registry runCount=%d errorCount=%d maxDurationMs=%d lastDurationMs=%d lastError=%s%n",
                snap.runCount(), snap.errorCount(), snap.maxDurationMs(), snap.lastDurationMs(), snap.lastErrorType());
    }

    @Test
    void capacityMetrics_reportBothPoolsSeparately() throws Exception {
        saturateGeneralPool(new AtomicInteger());
        CountDownLatch inCritical = new CountDownLatch(1);
        CountDownLatch leave = new CountDownLatch(1);
        criticalTaskScheduler.schedule(named("criticalOne", () -> {
            inCritical.countDown();
            try { leave.await(2, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        }), java.time.Instant.now());
        assertThat(inCritical.await(2, TimeUnit.SECONDS)).isTrue();

        Map<String, RuntimeMetricsBinder.SchedulerPoolSnapshot> pools = binder.snapshotSchedulerPools();
        leave.countDown();
        var gen = pools.get("taskScheduler");
        var crit = pools.get("criticalTaskScheduler");
        System.out.printf("[FD10-CAP] taskScheduler active=%d pool=%d core=%d queued=%d | criticalTaskScheduler active=%d pool=%d core=%d queued=%d%n",
                gen.activeCount(), gen.poolSize(), gen.corePoolSize(), gen.queuedTasks(),
                crit.activeCount(), crit.poolSize(), crit.corePoolSize(), crit.queuedTasks());

        assertThat(pools).containsOnlyKeys("criticalTaskScheduler", "taskScheduler");
        assertThat(gen.activeCount()).isEqualTo(gen.poolSize()).isEqualTo(8);
        assertThat(gen.queuedTasks()).isGreaterThanOrEqualTo(1);
        assertThat(crit.corePoolSize()).isEqualTo(4);
        assertThat(crit.activeCount()).isLessThan(crit.corePoolSize());
    }

    @Test
    void shutdown_interruptsBlockedTasksWithoutLeakingThreads() throws Exception {
        AtomicInteger interrupted = new AtomicInteger();
        saturateGeneralPool(interrupted);
        criticalTaskScheduler.scheduleAtFixedRate(named("criticalTick", () -> { }), Duration.ofMillis(PERIOD_MS));
        Thread.sleep(120);

        long t0 = System.nanoTime();
        taskScheduler.shutdown();
        criticalTaskScheduler.shutdown();
        boolean genTerm = taskScheduler.getScheduledThreadPoolExecutor().awaitTermination(3, TimeUnit.SECONDS);
        boolean critTerm = criticalTaskScheduler.getScheduledThreadPoolExecutor().awaitTermination(3, TimeUnit.SECONDS);
        long shutdownMs = ms(System.nanoTime() - t0);

        List<String> leaked = Collections.synchronizedList(new ArrayList<>());
        long deadline = System.currentTimeMillis() + 2000;
        do {
            leaked.clear();
            Thread.getAllStackTraces().keySet().stream()
                    .filter(Thread::isAlive)
                    .map(Thread::getName)
                    .filter(n -> n.startsWith("fd10-scheduler-") || n.startsWith("fd10-critical-scheduler-"))
                    .forEach(leaked::add);
            if (leaked.isEmpty()) break;
            Thread.sleep(20);
        } while (System.currentTimeMillis() < deadline);

        System.out.printf("[FD10-SHUTDOWN] shutdownMs=%d interruptedBlocked=%d generalTerminated=%s criticalTerminated=%s leakedThreads=%d%n",
                shutdownMs, interrupted.get(), genTerm, critTerm, leaked.size());
        assertThat(genTerm).isTrue();
        assertThat(critTerm).isTrue();
        assertThat(interrupted.get()).isEqualTo(8);
        assertThat(leaked).isEmpty();
    }
}
