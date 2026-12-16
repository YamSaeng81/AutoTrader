package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.observability.SchedulerObservabilityRegistry.ScheduleKind;
import org.springframework.scheduling.Trigger;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;

import java.time.Duration;
import java.time.Instant;
import java.util.Objects;
import java.util.concurrent.ScheduledFuture;

/**
 * FD10 — Spring {@link ThreadPoolTaskScheduler}에 비침투 계측 래퍼를 자동 적용하는 스케줄러.
 *
 * <p>기존 {@code @Scheduled} 메서드 본문을 전혀 변경하지 않고 모든 스케줄 등록 진입점에서
 * {@link SchedulerObservabilityRegistry#wrap(Runnable, ScheduleKind, long)}를 적용한다.
 * 빈 반환 타입은 {@link ThreadPoolTaskScheduler} 그대로 유지하므로 Actuator의
 * {@code executor_active_threads{name="taskScheduler"}} 등 기존 메트릭과 100% 호환된다.</p>
 */
public class ObservingThreadPoolTaskScheduler extends ThreadPoolTaskScheduler {

    private final SchedulerObservabilityRegistry registry;

    public ObservingThreadPoolTaskScheduler(SchedulerObservabilityRegistry registry) {
        this.registry = Objects.requireNonNull(registry, "registry");
    }

    @Override
    public ScheduledFuture<?> schedule(Runnable task, Trigger trigger) {
        return super.schedule(registry.wrap(task, ScheduleKind.CRON, 0L), trigger);
    }

    @Override
    public ScheduledFuture<?> schedule(Runnable task, Instant startTime) {
        return super.schedule(registry.wrap(task, ScheduleKind.ONE_SHOT, 0L), startTime);
    }

    @Override
    public ScheduledFuture<?> scheduleAtFixedRate(Runnable task, Instant startTime, Duration period) {
        return super.scheduleAtFixedRate(
                registry.wrap(task, ScheduleKind.FIXED_RATE, period.toMillis()),
                startTime,
                period
        );
    }

    @Override
    public ScheduledFuture<?> scheduleAtFixedRate(Runnable task, Duration period) {
        return super.scheduleAtFixedRate(
                registry.wrap(task, ScheduleKind.FIXED_RATE, period.toMillis()),
                period
        );
    }

    @Override
    public ScheduledFuture<?> scheduleWithFixedDelay(Runnable task, Instant startTime, Duration delay) {
        return super.scheduleWithFixedDelay(
                registry.wrap(task, ScheduleKind.FIXED_DELAY, delay.toMillis()),
                startTime,
                delay
        );
    }

    @Override
    public ScheduledFuture<?> scheduleWithFixedDelay(Runnable task, Duration delay) {
        return super.scheduleWithFixedDelay(
                registry.wrap(task, ScheduleKind.FIXED_DELAY, delay.toMillis()),
                delay
        );
    }
}
