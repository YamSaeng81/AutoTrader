package com.cryptoautotrader.api.observability;

import com.cryptoautotrader.api.support.IntegrationTestBase;
import io.micrometer.core.instrument.MeterRegistry;
import jakarta.servlet.Filter;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.scheduling.concurrent.ThreadPoolTaskScheduler;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD10 — 실제 Spring Boot 컨텍스트에서 {@link ObservingThreadPoolTaskScheduler},
 * {@link RuntimeMetricsBinder}(MeterBinder), {@code GET /api/v1/admin/health-check/runtime-metrics}의
 * 빈 초기화·순환 참조 부재·Micrometer 등록·인증 보호를 검증한다.
 */
class RuntimeObservabilityIntegrationTest extends IntegrationTestBase {

    @Autowired
    private ThreadPoolTaskScheduler taskScheduler;

    @Autowired
    private MeterRegistry meterRegistry;

    @Autowired
    private WebApplicationContext webApplicationContext;

    @Autowired
    @Qualifier("springSecurityFilterChain")
    private Filter springSecurityFilterChain;

    @Test
    void 컨텍스트기동시_관측스케줄러와_FD10메트릭이_자동등록된다() {
        assertThat(taskScheduler).isInstanceOf(ObservingThreadPoolTaskScheduler.class);

        // ExchangeHealthMonitor Gauge 등록 확인
        assertThat(meterRegistry.find("exchange.health.latency.ms").gauge()).isNotNull();
        assertThat(meterRegistry.find("exchange.health.consecutive.failures").gauge()).isNotNull();
        assertThat(meterRegistry.find("exchange.health.status.code").gauge()).isNotNull();
        assertThat(meterRegistry.find("exchange.ws.connected").gauge()).isNotNull();

        // RealtimeProtectionDispatcher LIVE/DYNAMIC 등록 확인
        assertThat(meterRegistry.find("realtime.protection.pending.events").tag("engine", "LIVE").gauge()).isNotNull();
        assertThat(meterRegistry.find("realtime.protection.pending.events").tag("engine", "DYNAMIC").gauge()).isNotNull();
        assertThat(meterRegistry.find("realtime.protection.rejected").tag("engine", "LIVE").functionCounter()).isNotNull();
        assertThat(meterRegistry.find("realtime.protection.overflow").tag("engine", "DYNAMIC").functionCounter()).isNotNull();

        // AsyncConfig 5개 스레드 풀 등록 확인
        for (String pool : new String[]{"marketDataExecutor", "orderExecutor", "telegramExecutor", "taskExecutor", "backtestExecutor"}) {
            assertThat(meterRegistry.find("async.executor.queue.size").tag("name", pool).gauge())
                    .as("async.executor.queue.size for %s", pool)
                    .isNotNull();
            assertThat(meterRegistry.find("async.executor.active.threads").tag("name", pool).gauge())
                    .as("async.executor.active.threads for %s", pool)
                    .isNotNull();
        }
    }

    @Test
    void 런타임관측API는_비인증401을반환하고_인증시_스냅숏을반환한다() throws Exception {
        MockMvc securedMvc = MockMvcBuilders
                .webAppContextSetup(webApplicationContext)
                .addFilters(springSecurityFilterChain)
                .build();

        securedMvc.perform(get("/api/v1/admin/health-check/runtime-metrics"))
                .andExpect(status().isUnauthorized());

        securedMvc.perform(get("/api/v1/admin/health-check/runtime-metrics")
                        .header("Authorization", "Bearer " + TEST_TOKEN))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.collectedAt").isNotEmpty())
                .andExpect(jsonPath("$.data.schedulerPool.corePoolSize").value(8))
                .andExpect(jsonPath("$.data.asyncPools.length()").value(org.hamcrest.Matchers.greaterThanOrEqualTo(5)))
                .andExpect(jsonPath("$.data.exchangeHealth.status").isNotEmpty())
                .andExpect(jsonPath("$.data.realtimeProtection.LIVE.engine").value("LIVE"))
                .andExpect(jsonPath("$.data.realtimeProtection.DYNAMIC.engine").value("DYNAMIC"));
    }
}
