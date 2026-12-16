package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.observability.RuntimeMetricsBinder;
import com.cryptoautotrader.api.observability.SchedulerObservabilityRegistry;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * FD10 — 런타임 스케줄러·비동기 풀·DB 풀·거래소 지연·실시간 손절 보호 큐의
 * 읽기 전용 관측 스냅숏 API.
 *
 * <p>{@code /api/v1/admin/health-check/runtime-metrics}는 인증이 필요하며({@code SecurityConfig}),
 * 외부 거래소 호출·DB 쓰기·보호 세션({@code PAPER #522..587}) 성과 열람을 수행하지 않는다.</p>
 */
@RestController
@RequestMapping("/api/v1/admin/health-check")
public class RuntimeObservabilityController {

    private final SchedulerObservabilityRegistry schedulerObservabilityRegistry;
    private final RuntimeMetricsBinder runtimeMetricsBinder;

    public RuntimeObservabilityController(
            SchedulerObservabilityRegistry schedulerObservabilityRegistry,
            RuntimeMetricsBinder runtimeMetricsBinder
    ) {
        this.schedulerObservabilityRegistry = schedulerObservabilityRegistry;
        this.runtimeMetricsBinder = runtimeMetricsBinder;
    }

    /**
     * 현재 프로세스의 스케줄러 실행/드리프트, 비동기 풀, DB 풀, 거래소 헬스,
     * 실시간 손절 보호 대기열 상태를 읽기 전용으로 반환한다.
     */
    @GetMapping("/runtime-metrics")
    public ApiResponse<Map<String, Object>> runtimeMetrics() {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("collectedAt", Instant.now());
        body.put("schedulerPool", runtimeMetricsBinder.snapshotSchedulerPool());
        body.put("schedulerPools", runtimeMetricsBinder.snapshotSchedulerPools());
        body.put("schedulers", schedulerObservabilityRegistry.snapshotTasks());
        body.put("asyncPools", runtimeMetricsBinder.snapshotAsyncPools());
        body.put("exchangeHealth", runtimeMetricsBinder.snapshotExchangeHealth());
        body.put("realtimeProtection", runtimeMetricsBinder.snapshotRealtimeProtection());
        body.put("dbPool", runtimeMetricsBinder.snapshotDbPool());
        return ApiResponse.ok(body);
    }
}
