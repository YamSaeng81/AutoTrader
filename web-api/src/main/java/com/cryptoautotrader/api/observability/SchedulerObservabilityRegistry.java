package com.cryptoautotrader.api.observability;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import io.micrometer.core.instrument.binder.MeterBinder;
import org.springframework.scheduling.support.ScheduledMethodRunnable;

import java.lang.reflect.Field;
import java.time.Clock;
import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * FD10 — {@code @Scheduled} 작업의 실제 실행 시간·주기 드리프트(interval lag)·오류 건수를
 * 비즈니스 로직 변경 없이 수집하고 Micrometer(Prometheus)에 노출하는 레지스트리.
 *
 * <p>{@link MeterBinder}를 구현해 {@link MeterRegistry} 조기 초기화나 순환 참조 없이
 * Spring Boot Metrics 자동 설정 단계에서 안전하게 메트릭을 바인딩한다.</p>
 *
 * <p>설계 원칙:
 * <ul>
 *   <li>비침투성: 스케줄 작업 내부 예외를 삼키지 않고 그대로 재전파한다.</li>
 *   <li>무잠금 경량 수집: {@link ConcurrentHashMap}과 원자 변수만 사용해 스케줄러 지연을 유발하지 않는다.</li>
 *   <li>정확한 주기 드리프트 정의: {@code FIXED_DELAY}는 직전 종료→이번 시작 간격에서 설정 지연을 뺀 값,
 *       {@code FIXED_RATE}는 직전 시작→이번 시작 간격에서 설정 주기를 뺀 값(최소 0ms)으로 계산하며,
 *       {@code CRON}/{@code ONE_SHOT}은 주기 편차 오탐을 막기 위해 0ms로 고정한다.</li>
 * </ul>
 */
public class SchedulerObservabilityRegistry implements MeterBinder {

    private static final Pattern METHOD_FQN_PATTERN =
            Pattern.compile("([A-Za-z0-9_$]+)\\.([A-Za-z0-9_$]+)\\s*$");

    /** 스케줄 유형 구분. */
    public enum ScheduleKind {
        FIXED_DELAY,
        FIXED_RATE,
        CRON,
        ONE_SHOT
    }

    /** 읽기 전용 런타임 스냅숏 DTO. */
    public record TaskSnapshot(
            String taskName,
            String scheduleKind,
            long configuredPeriodMs,
            long runCount,
            long errorCount,
            int runningCount,
            Instant lastStartedAt,
            Instant lastFinishedAt,
            long lastDurationMs,
            long maxDurationMs,
            long lastIntervalLagMs,
            long maxIntervalLagMs,
            Instant lastErrorAt,
            String lastErrorType
    ) {
    }

    /** 이중 계측 방지를 위한 마커 래퍼. */
    static final class ObservedRunnable implements Runnable {
        private final Runnable delegate;

        ObservedRunnable(Runnable delegate) {
            this.delegate = delegate;
        }

        @Override
        public void run() {
            delegate.run();
        }
    }

    private volatile MeterRegistry meterRegistry;
    private final Clock clock;
    private final ConcurrentHashMap<String, TaskRuntimeState> states = new ConcurrentHashMap<>();

    public SchedulerObservabilityRegistry() {
        this(null, Clock.systemUTC());
    }

    public SchedulerObservabilityRegistry(MeterRegistry meterRegistry, Clock clock) {
        this.clock = Objects.requireNonNull(clock, "clock");
        if (meterRegistry != null) {
            bindTo(meterRegistry);
        }
    }

    @Override
    public void bindTo(MeterRegistry registry) {
        if (registry == null) {
            return;
        }
        this.meterRegistry = registry;
        for (TaskRuntimeState state : states.values()) {
            registerMetersIfNeeded(state, registry);
        }
    }

    /**
     * 원본 {@link Runnable}을 계측 래퍼로 감싼다. 이미 감싼 작업이면 그대로 반환해 이중 계측을 막는다.
     *
     * @param original           실행할 스케줄 작업
     * @param kind               스케줄 유형
     * @param configuredPeriodMs 설정된 주기/지연(ms). {@code CRON}/{@code ONE_SHOT}은 0
     * @return 계측 기능이 결합된 {@link Runnable}
     */
    public Runnable wrap(Runnable original, ScheduleKind kind, long configuredPeriodMs) {
        Objects.requireNonNull(original, "original");
        if (original instanceof ObservedRunnable) {
            return original;
        }
        String taskName = resolveTaskName(original);
        long safePeriodMs = Math.max(0L, configuredPeriodMs);
        TaskRuntimeState state = getOrRegisterState(taskName, kind, safePeriodMs);

        return new ObservedRunnable(() -> executeMeasured(original, state));
    }

    /**
     * 등록된 모든 스케줄 작업의 현재 관측 스냅숏을 반환한다.
     * 최대 주기 드리프트 내림차순 → 최근 소요시간 내림차순 → 작업명 오름차순으로 정렬한다.
     */
    public List<TaskSnapshot> snapshotTasks() {
        return states.values().stream()
                .map(TaskRuntimeState::toSnapshot)
                .sorted(Comparator.comparingLong(TaskSnapshot::maxIntervalLagMs).reversed()
                        .thenComparing(Comparator.comparingLong(TaskSnapshot::lastDurationMs).reversed())
                        .thenComparing(TaskSnapshot::taskName))
                .toList();
    }

    /**
     * 전달된 {@link Runnable}에서 {@code SimpleClassName.methodName} 형태의 안정적인 태스크명을 추출한다.
     */
    static String resolveTaskName(Runnable task) {
        ScheduledMethodRunnable smr = unwrapScheduledMethodRunnable(task, 0);
        if (smr != null) {
            return smr.getMethod().getDeclaringClass().getSimpleName() + "." + smr.getMethod().getName();
        }
        String raw = task.toString();
        if (raw != null && !raw.isBlank()) {
            Matcher matcher = METHOD_FQN_PATTERN.matcher(raw.trim());
            if (matcher.find()) {
                return matcher.group(1) + "." + matcher.group(2);
            }
        }
        String simple = task.getClass().getSimpleName();
        return (simple == null || simple.isBlank()) ? "anonymousTask" : simple;
    }

    private static ScheduledMethodRunnable unwrapScheduledMethodRunnable(Runnable task, int depth) {
        if (task == null || depth > 3) {
            return null;
        }
        if (task instanceof ScheduledMethodRunnable smr) {
            return smr;
        }
        // Spring 6.1+ OutcomeTrackingRunnable 등 내부 래퍼의 delegate 필드 탐색(접근 불가 시 안전 폴백)
        Class<?> clazz = task.getClass();
        for (Field field : clazz.getDeclaredFields()) {
            if (!Runnable.class.isAssignableFrom(field.getType())) {
                continue;
            }
            try {
                field.setAccessible(true);
                Object inner = field.get(task);
                if (inner instanceof Runnable innerRunnable && innerRunnable != task) {
                    ScheduledMethodRunnable found = unwrapScheduledMethodRunnable(innerRunnable, depth + 1);
                    if (found != null) {
                        return found;
                    }
                }
            } catch (Exception ignored) {
                // 모듈 캡슐화(InaccessibleObjectException 등) 시 toString 폴백으로 진행
            }
        }
        return null;
    }

    private TaskRuntimeState getOrRegisterState(String taskName, ScheduleKind kind, long periodMs) {
        TaskRuntimeState state = states.computeIfAbsent(taskName,
                name -> new TaskRuntimeState(name, kind, periodMs));
        MeterRegistry registry = this.meterRegistry;
        if (registry != null) {
            registerMetersIfNeeded(state, registry);
        }
        return state;
    }

    private void registerMetersIfNeeded(TaskRuntimeState state, MeterRegistry registry) {
        if (registry == null || !state.metersRegistered.compareAndSet(false, true)) {
            return;
        }
        String name = state.taskName;
        state.durationTimer = Timer.builder("scheduler.task.duration")
                .description("FD10 스케줄러 작업 실행 소요 시간")
                .tag("task", name)
                .register(registry);
        state.errorCounter = Counter.builder("scheduler.task.error")
                .description("FD10 스케줄러 작업 예외 발생 횟수")
                .tag("task", name)
                .register(registry);
        Gauge.builder("scheduler.task.last.duration.ms", state.lastDurationMs, AtomicLong::get)
                .description("FD10 스케줄러 작업 최근 1회 실행 소요 시간(ms)")
                .tag("task", name)
                .register(registry);
        Gauge.builder("scheduler.task.interval.lag.ms", state.lastIntervalLagMs, AtomicLong::get)
                .description("FD10 스케줄러 작업 최근 실제 주기 드리프트(ms)")
                .tag("task", name)
                .register(registry);
        Gauge.builder("scheduler.task.running", state.runningCount, AtomicInteger::get)
                .description("FD10 스케줄러 작업 현재 실행 중 수")
                .tag("task", name)
                .register(registry);
    }

    private void executeMeasured(Runnable original, TaskRuntimeState state) {
        Instant startedAt = clock.instant();
        long startMillis = startedAt.toEpochMilli();
        long startNano = System.nanoTime();

        long lagMs = state.computeIntervalLagMs(startMillis);
        state.recordStart(startedAt, startMillis, lagMs);

        try {
            original.run();
        } catch (Throwable ex) {
            Instant errAt = clock.instant();
            state.recordError(errAt, ex.getClass().getSimpleName());
            throw ex;
        } finally {
            Instant finishedAt = clock.instant();
            long elapsedNanos = Math.max(0L, System.nanoTime() - startNano);
            long elapsedMs = TimeUnit.NANOSECONDS.toMillis(elapsedNanos);
            state.recordFinish(finishedAt, finishedAt.toEpochMilli(), elapsedNanos, elapsedMs);
        }
    }

    private static final class TaskRuntimeState {
        final String taskName;
        final ScheduleKind scheduleKind;
        final long configuredPeriodMs;

        final AtomicBoolean metersRegistered = new AtomicBoolean(false);
        final AtomicLong runCount = new AtomicLong();
        final AtomicLong errorCount = new AtomicLong();
        final AtomicInteger runningCount = new AtomicInteger();
        final AtomicLong lastDurationMs = new AtomicLong();
        final AtomicLong maxDurationMs = new AtomicLong();
        final AtomicLong lastIntervalLagMs = new AtomicLong();
        final AtomicLong maxIntervalLagMs = new AtomicLong();

        volatile Instant lastStartedAt;
        volatile Instant lastFinishedAt;
        volatile Instant lastErrorAt;
        volatile String lastErrorType;

        private final AtomicLong prevStartEpochMs = new AtomicLong(-1L);
        private final AtomicLong prevFinishEpochMs = new AtomicLong(-1L);

        volatile Timer durationTimer;
        volatile Counter errorCounter;

        TaskRuntimeState(String taskName, ScheduleKind scheduleKind, long configuredPeriodMs) {
            this.taskName = taskName;
            this.scheduleKind = scheduleKind;
            this.configuredPeriodMs = configuredPeriodMs;
        }

        long computeIntervalLagMs(long currentStartEpochMs) {
            if (configuredPeriodMs <= 0L) {
                return 0L;
            }
            if (scheduleKind == ScheduleKind.FIXED_DELAY) {
                long prevEnd = prevFinishEpochMs.get();
                if (prevEnd < 0L) {
                    return 0L;
                }
                return Math.max(0L, (currentStartEpochMs - prevEnd) - configuredPeriodMs);
            }
            if (scheduleKind == ScheduleKind.FIXED_RATE) {
                long prevStart = prevStartEpochMs.get();
                if (prevStart < 0L) {
                    return 0L;
                }
                return Math.max(0L, (currentStartEpochMs - prevStart) - configuredPeriodMs);
            }
            return 0L;
        }

        void recordStart(Instant startedAt, long startEpochMs, long lagMs) {
            runningCount.incrementAndGet();
            lastStartedAt = startedAt;
            prevStartEpochMs.set(startEpochMs);
            lastIntervalLagMs.set(lagMs);
            maxIntervalLagMs.accumulateAndGet(lagMs, Math::max);
        }

        void recordError(Instant errorAt, String errorClassName) {
            errorCount.incrementAndGet();
            lastErrorAt = errorAt;
            lastErrorType = errorClassName;
            Counter counter = this.errorCounter;
            if (counter != null) {
                counter.increment();
            }
        }

        void recordFinish(Instant finishedAt, long finishEpochMs, long elapsedNanos, long elapsedMs) {
            runningCount.decrementAndGet();
            runCount.incrementAndGet();
            lastFinishedAt = finishedAt;
            prevFinishEpochMs.set(finishEpochMs);
            lastDurationMs.set(elapsedMs);
            maxDurationMs.accumulateAndGet(elapsedMs, Math::max);
            Timer timer = this.durationTimer;
            if (timer != null) {
                timer.record(elapsedNanos, TimeUnit.NANOSECONDS);
            }
        }

        TaskSnapshot toSnapshot() {
            return new TaskSnapshot(
                    taskName,
                    scheduleKind.name(),
                    configuredPeriodMs,
                    runCount.get(),
                    errorCount.get(),
                    runningCount.get(),
                    lastStartedAt,
                    lastFinishedAt,
                    lastDurationMs.get(),
                    maxDurationMs.get(),
                    lastIntervalLagMs.get(),
                    maxIntervalLagMs.get(),
                    lastErrorAt,
                    lastErrorType
            );
        }
    }
}
