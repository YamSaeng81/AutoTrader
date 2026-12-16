package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.service.ExchangeHealthMonitor;
import com.cryptoautotrader.api.service.RealtimeProtectionDispatcher;
import com.zaxxer.hikari.HikariDataSource;
import com.zaxxer.hikari.HikariPoolMXBean;
import io.micrometer.core.instrument.FunctionCounter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.binder.MeterBinder;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;
import org.springframework.stereotype.Component;

import javax.sql.DataSource;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.function.Supplier;

/**
 * FD10 — 기존 인메모리 런타임 관측 원천(거래소 지연, 실시간 손절 보호 디스패처,
 * {@code @Async} 스레드 풀 5종, HikariCP 풀)을 읽기 전용으로 Micrometer에 바인딩하고
 * 관리자 API용 스냅숏을 제공한다.
 *
 * <p>{@link MeterBinder}를 구현해 {@link MeterRegistry} 조기 초기화 및 순환 의존을 방지하며,
 * 외부 API 호출·DB 쓰기·락 획득을 일체 수행하지 않는다. 테스트 환경에서 개별 빈이 없어도 예외 없이 동작한다.</p>
 */
@Component
public class RuntimeMetricsBinder implements MeterBinder {

    /** {@code @Async} 스레드 풀 상태 스냅숏 DTO. */
    public record AsyncPoolSnapshot(
            String name,
            int activeCount,
            int poolSize,
            int maxPoolSize,
            int queueSize,
            int queueRemainingCapacity
    ) {
    }

    /** 스케줄러 스레드 풀 상태 스냅숏 DTO. */
    public record SchedulerPoolSnapshot(
            int activeCount,
            int poolSize,
            int corePoolSize,
            int queuedTasks
    ) {
    }

    /** HikariCP 커넥션 풀 상태 스냅숏 DTO. */
    public record DbPoolSnapshot(
            int activeConnections,
            int idleConnections,
            int totalConnections,
            int threadsAwaitingConnection,
            int maxPoolSize
    ) {
    }

    private final Supplier<ExchangeHealthMonitor> exchangeHealthMonitorSupplier;
    private final Supplier<RealtimeProtectionDispatcher> realtimeProtectionDispatcherSupplier;
    private final Supplier<Map<String, ThreadPoolTaskScheduler>> taskSchedulersSupplier;
    private final Supplier<Map<String, ThreadPoolTaskExecutor>> asyncExecutorsSupplier;
    private final Supplier<DataSource> dataSourceSupplier;

    /** Spring DI용 생성자 — 모든 협력 빈을 지연 조회해 순환 참조와 다중 스케줄러 모호성을 원천 차단한다. */
    @org.springframework.beans.factory.annotation.Autowired
    public RuntimeMetricsBinder(
            ObjectProvider<ExchangeHealthMonitor> exchangeHealthMonitorProvider,
            ObjectProvider<RealtimeProtectionDispatcher> realtimeProtectionDispatcherProvider,
            org.springframework.beans.factory.ListableBeanFactory beanFactory,
            ObjectProvider<DataSource> dataSourceProvider
    ) {
        this(
                exchangeHealthMonitorProvider::getIfAvailable,
                realtimeProtectionDispatcherProvider::getIfAvailable,
                () -> findTaskSchedulers(beanFactory),
                () -> findAsyncTaskExecutors(beanFactory),
                dataSourceProvider::getIfAvailable,
                true
        );
    }

    /** 단일 스케줄러 단위 테스트용 하위 호환 생성자. */
    RuntimeMetricsBinder(
            Supplier<ExchangeHealthMonitor> exchangeHealthMonitorSupplier,
            Supplier<RealtimeProtectionDispatcher> realtimeProtectionDispatcherSupplier,
            Supplier<ThreadPoolTaskScheduler> taskSchedulerSupplier,
            Supplier<Map<String, ThreadPoolTaskExecutor>> asyncExecutorsSupplier,
            Supplier<DataSource> dataSourceSupplier
    ) {
        this(
                exchangeHealthMonitorSupplier,
                realtimeProtectionDispatcherSupplier,
                () -> {
                    ThreadPoolTaskScheduler single = taskSchedulerSupplier != null ? taskSchedulerSupplier.get() : null;
                    if (single == null) {
                        return Map.of();
                    }
                    Map<String, ThreadPoolTaskScheduler> map = new LinkedHashMap<>();
                    map.put("taskScheduler", single);
                    return map;
                },
                asyncExecutorsSupplier,
                dataSourceSupplier,
                true
        );
    }

    /** 다중 스케줄러 단위 테스트용 생성자. */
    RuntimeMetricsBinder(
            Supplier<ExchangeHealthMonitor> exchangeHealthMonitorSupplier,
            Supplier<RealtimeProtectionDispatcher> realtimeProtectionDispatcherSupplier,
            Supplier<Map<String, ThreadPoolTaskScheduler>> taskSchedulersSupplier,
            Supplier<Map<String, ThreadPoolTaskExecutor>> asyncExecutorsSupplier,
            Supplier<DataSource> dataSourceSupplier,
            boolean multiScheduler
    ) {
        this.exchangeHealthMonitorSupplier = exchangeHealthMonitorSupplier;
        this.realtimeProtectionDispatcherSupplier = realtimeProtectionDispatcherSupplier;
        this.taskSchedulersSupplier = taskSchedulersSupplier;
        this.asyncExecutorsSupplier = asyncExecutorsSupplier;
        this.dataSourceSupplier = dataSourceSupplier;
    }

    private static Map<String, ThreadPoolTaskScheduler> findTaskSchedulers(
            org.springframework.beans.factory.ListableBeanFactory beanFactory) {
        Map<String, ThreadPoolTaskScheduler> result = new LinkedHashMap<>();
        if (beanFactory == null) {
            return result;
        }
        beanFactory.getBeansOfType(ThreadPoolTaskScheduler.class, false, true).entrySet().stream()
                .sorted(Map.Entry.comparingByKey())
                .forEach(e -> result.put(e.getKey(), e.getValue()));
        return result;
    }

    private static Map<String, ThreadPoolTaskExecutor> findAsyncTaskExecutors(
            org.springframework.beans.factory.ListableBeanFactory beanFactory) {
        Map<String, ThreadPoolTaskExecutor> result = new LinkedHashMap<>();
        if (beanFactory == null) {
            return result;
        }
        // AsyncConfig 의 @Bean 선언 반환 타입이 Executor 이므로 Executor.class 로 조회 후 ThreadPoolTaskExecutor 만 선별
        beanFactory.getBeansOfType(java.util.concurrent.Executor.class, false, true).entrySet().stream()
                .filter(e -> e.getValue() instanceof ThreadPoolTaskExecutor)
                .sorted(Map.Entry.comparingByKey())
                .forEach(e -> result.put(e.getKey(), (ThreadPoolTaskExecutor) e.getValue()));
        return result;
    }

    /**
     * Spring Boot Metrics 자동 설정 시 Micrometer Gauge/FunctionCounter를 1회 바인딩한다.
     */
    @Override
    public void bindTo(MeterRegistry meterRegistry) {
        if (meterRegistry == null) {
            return;
        }
        bindExchangeHealthMeters(meterRegistry);
        bindRealtimeProtectionMeters(meterRegistry);
        bindAsyncExecutorMeters(meterRegistry);
    }

    private void bindExchangeHealthMeters(MeterRegistry meterRegistry) {
        ExchangeHealthMonitor monitor = exchangeHealthMonitorSupplier.get();
        if (monitor == null) {
            return;
        }
        Gauge.builder("exchange.health.latency.ms", monitor, ExchangeHealthMonitor::getLatestLatencyMs)
                .description("FD10 거래소 헬스체크 최근 응답 지연(ms)")
                .register(meterRegistry);
        Gauge.builder("exchange.health.consecutive.failures", monitor,
                        ExchangeHealthMonitor::getConsecutiveFailCount)
                .description("FD10 거래소 헬스체크 연속 실패 횟수")
                .register(meterRegistry);
        Gauge.builder("exchange.health.status.code", monitor,
                        m -> statusToCode(m.getStatus()))
                .description("FD10 거래소 헬스 상태 코드 (UP=1, DEGRADED=0.5, DOWN=0)")
                .register(meterRegistry);
        Gauge.builder("exchange.ws.connected", monitor,
                        m -> m.isWebSocketConnected() ? 1.0 : 0.0)
                .description("FD10 업비트 WebSocket 연결 상태 (1=연결, 0=해제)")
                .register(meterRegistry);
    }

    private void bindRealtimeProtectionMeters(MeterRegistry meterRegistry) {
        RealtimeProtectionDispatcher dispatcher = realtimeProtectionDispatcherSupplier.get();
        if (dispatcher == null) {
            return;
        }
        for (String engine : List.of(RealtimeProtectionDispatcher.LIVE, RealtimeProtectionDispatcher.DYNAMIC)) {
            Gauge.builder("realtime.protection.pending.events", dispatcher,
                            d -> d.snapshot(engine).pendingEvents())
                    .description("FD10 실시간 손절 보호 대기 시세 건수")
                    .tag("engine", engine)
                    .register(meterRegistry);
            Gauge.builder("realtime.protection.pending.coins", dispatcher,
                            d -> d.snapshot(engine).pendingCoins())
                    .description("FD10 실시간 손절 보호 대기 코인 수")
                    .tag("engine", engine)
                    .register(meterRegistry);
            FunctionCounter.builder("realtime.protection.rejected", dispatcher,
                            d -> (double) d.snapshot(engine).rejected())
                    .description("FD10 실시간 손절 보호 실행기 포화 거절 누적 건수")
                    .tag("engine", engine)
                    .register(meterRegistry);
            FunctionCounter.builder("realtime.protection.overflow", dispatcher,
                            d -> (double) d.snapshot(engine).overflow())
                    .description("FD10 실시간 손절 보호 코인별 대기열 초과 드롭 누적 건수")
                    .tag("engine", engine)
                    .register(meterRegistry);
            FunctionCounter.builder("realtime.protection.failures", dispatcher,
                            d -> (double) d.snapshot(engine).failures())
                    .description("FD10 실시간 손절 보호 처리기 미포착 예외 누적 건수")
                    .tag("engine", engine)
                    .register(meterRegistry);
            FunctionCounter.builder("realtime.protection.processed", dispatcher,
                            d -> (double) d.snapshot(engine).processed())
                    .description("FD10 실시간 손절 보호 처리 시도 누적 건수")
                    .tag("engine", engine)
                    .register(meterRegistry);
        }
    }

    private void bindAsyncExecutorMeters(MeterRegistry meterRegistry) {
        Map<String, ThreadPoolTaskExecutor> executors = asyncExecutorsSupplier.get();
        if (executors == null || executors.isEmpty()) {
            return;
        }
        for (Map.Entry<String, ThreadPoolTaskExecutor> entry : executors.entrySet()) {
            String poolName = entry.getKey();
            ThreadPoolTaskExecutor tpe = entry.getValue();
            Gauge.builder("async.executor.active.threads", tpe, RuntimeMetricsBinder::safeActiveCount)
                    .description("FD10 비동기 스레드 풀 활성 스레드 수")
                    .tag("name", poolName)
                    .register(meterRegistry);
            Gauge.builder("async.executor.pool.size", tpe, RuntimeMetricsBinder::safePoolSize)
                    .description("FD10 비동기 스레드 풀 현재 스레드 수")
                    .tag("name", poolName)
                    .register(meterRegistry);
            Gauge.builder("async.executor.max.pool.size", tpe, ThreadPoolTaskExecutor::getMaxPoolSize)
                    .description("FD10 비동기 스레드 풀 최대 스레드 수")
                    .tag("name", poolName)
                    .register(meterRegistry);
            Gauge.builder("async.executor.queue.size", tpe, RuntimeMetricsBinder::safeQueueSize)
                    .description("FD10 비동기 스레드 풀 대기 큐 크기")
                    .tag("name", poolName)
                    .register(meterRegistry);
            Gauge.builder("async.executor.queue.remaining", tpe, RuntimeMetricsBinder::safeQueueRemaining)
                    .description("FD10 비동기 스레드 풀 남은 큐 용량")
                    .tag("name", poolName)
                    .register(meterRegistry);
        }
    }

    /** {@code @Async} 스레드 풀 목록의 현재 상태를 반환한다. */
    public List<AsyncPoolSnapshot> snapshotAsyncPools() {
        Map<String, ThreadPoolTaskExecutor> executors = asyncExecutorsSupplier.get();
        if (executors == null || executors.isEmpty()) {
            return List.of();
        }
        return executors.entrySet().stream()
                .map(e -> {
                    ThreadPoolTaskExecutor tpe = e.getValue();
                    return new AsyncPoolSnapshot(
                            e.getKey(),
                            safeActiveCount(tpe),
                            safePoolSize(tpe),
                            tpe.getMaxPoolSize(),
                            safeQueueSize(tpe),
                            safeQueueRemaining(tpe)
                    );
                })
                .sorted(Comparator.comparing(AsyncPoolSnapshot::name))
                .toList();
    }

    /** 기본 {@code taskScheduler} 스레드 풀의 현재 상태를 반환한다(기존 API 하위 호환용). */
    public SchedulerPoolSnapshot snapshotSchedulerPool() {
        Map<String, ThreadPoolTaskScheduler> schedulers = taskSchedulersSupplier.get();
        if (schedulers == null || schedulers.isEmpty()) {
            return null;
        }
        ThreadPoolTaskScheduler primary = schedulers.get("taskScheduler");
        if (primary == null) {
            primary = schedulers.values().iterator().next();
        }
        return toSchedulerPoolSnapshot(primary);
    }

    /** 등록된 모든 {@link ThreadPoolTaskScheduler} 빈({@code taskScheduler}, {@code criticalTaskScheduler} 등)의 상태를 반환한다. */
    public Map<String, SchedulerPoolSnapshot> snapshotSchedulerPools() {
        Map<String, ThreadPoolTaskScheduler> schedulers = taskSchedulersSupplier.get();
        if (schedulers == null || schedulers.isEmpty()) {
            return Map.of();
        }
        Map<String, SchedulerPoolSnapshot> result = new LinkedHashMap<>();
        schedulers.entrySet().stream()
                .sorted(Map.Entry.comparingByKey())
                .forEach(e -> {
                    if (e.getValue() != null) {
                        result.put(e.getKey(), toSchedulerPoolSnapshot(e.getValue()));
                    }
                });
        return result;
    }

    private static SchedulerPoolSnapshot toSchedulerPoolSnapshot(ThreadPoolTaskScheduler scheduler) {
        try {
            ScheduledThreadPoolExecutor stpe = scheduler.getScheduledThreadPoolExecutor();
            return new SchedulerPoolSnapshot(
                    stpe.getActiveCount(),
                    stpe.getPoolSize(),
                    stpe.getCorePoolSize(),
                    stpe.getQueue().size()
            );
        } catch (IllegalStateException ex) {
            return new SchedulerPoolSnapshot(0, 0, scheduler.getPoolSize(), 0);
        }
    }

    /** 실시간 손절 보호 디스패처의 LIVE·DYNAMIC 스냅숏을 반환한다. */
    public Map<String, RealtimeProtectionDispatcher.Snapshot> snapshotRealtimeProtection() {
        Map<String, RealtimeProtectionDispatcher.Snapshot> result = new LinkedHashMap<>();
        RealtimeProtectionDispatcher dispatcher = realtimeProtectionDispatcherSupplier.get();
        if (dispatcher == null) {
            return result;
        }
        result.put(RealtimeProtectionDispatcher.LIVE,
                dispatcher.snapshot(RealtimeProtectionDispatcher.LIVE));
        result.put(RealtimeProtectionDispatcher.DYNAMIC,
                dispatcher.snapshot(RealtimeProtectionDispatcher.DYNAMIC));
        return result;
    }

    /** 거래소 헬스 요약(읽기 전용, 외부 호출 없음)을 반환한다. */
    public Map<String, Object> snapshotExchangeHealth() {
        ExchangeHealthMonitor monitor = exchangeHealthMonitorSupplier.get();
        if (monitor == null) {
            return null;
        }
        var res = monitor.getHealthStatus();
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("status", res.getStatus());
        map.put("latencyMs", res.getLatencyMs());
        map.put("webSocketConnected", res.isWebSocketConnected());
        map.put("consecutiveFailCount", monitor.getConsecutiveFailCount());
        map.put("lastCheckedAt", res.getLastCheckedAt());
        return map;
    }

    /** HikariCP 커넥션 풀 상태를 반환한다(HikariDataSource가 아니거나 미초기화 시 null). */
    public DbPoolSnapshot snapshotDbPool() {
        DataSource dataSource = dataSourceSupplier.get();
        if (!(dataSource instanceof HikariDataSource hikari)) {
            return null;
        }
        HikariPoolMXBean mxBean = hikari.getHikariPoolMXBean();
        if (mxBean == null) {
            return null;
        }
        return new DbPoolSnapshot(
                mxBean.getActiveConnections(),
                mxBean.getIdleConnections(),
                mxBean.getTotalConnections(),
                mxBean.getThreadsAwaitingConnection(),
                hikari.getMaximumPoolSize()
        );
    }

    static double statusToCode(String status) {
        if ("UP".equals(status)) {
            return 1.0;
        }
        if ("DEGRADED".equals(status)) {
            return 0.5;
        }
        return 0.0;
    }

    private static int safeActiveCount(ThreadPoolTaskExecutor tpe) {
        ThreadPoolExecutor underlying = safeExecutor(tpe);
        return underlying != null ? underlying.getActiveCount() : 0;
    }

    private static int safePoolSize(ThreadPoolTaskExecutor tpe) {
        ThreadPoolExecutor underlying = safeExecutor(tpe);
        return underlying != null ? underlying.getPoolSize() : 0;
    }

    private static int safeQueueSize(ThreadPoolTaskExecutor tpe) {
        ThreadPoolExecutor underlying = safeExecutor(tpe);
        return underlying != null ? underlying.getQueue().size() : 0;
    }

    private static int safeQueueRemaining(ThreadPoolTaskExecutor tpe) {
        ThreadPoolExecutor underlying = safeExecutor(tpe);
        return underlying != null ? underlying.getQueue().remainingCapacity() : 0;
    }

    private static ThreadPoolExecutor safeExecutor(ThreadPoolTaskExecutor tpe) {
        try {
            return tpe.getThreadPoolExecutor();
        } catch (IllegalStateException ex) {
            return null;
        }
    }
}
