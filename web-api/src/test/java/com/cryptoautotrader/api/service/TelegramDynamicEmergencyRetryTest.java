package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.config.AsyncConfig;
import com.cryptoautotrader.api.entity.TelegramNotificationLogEntity;
import com.cryptoautotrader.api.repository.TelegramNotificationLogRepository;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

/**
 * FD04: DYNAMIC 비상 정지 알림({@code DYN_EMERGENCY})의 재시도 대상 편입, 큐 포화 시 이력 보존,
 * 및 {@code telegramExecutor}의 graceful shutdown 설정을 검증한다.
 */
class TelegramDynamicEmergencyRetryTest {

    @Test
    @DisplayName("DYN_EMERGENCY는 RETRY_TYPES에 포함되며 큐 포화 시 success=false 이력을 남긴다")
    void dynamicEmergencyIsRetryTypeAndLogsOnQueueSaturation() {
        assertThat(TelegramNotificationService.RETRY_TYPES)
                .contains(TelegramNotificationService.DYN_EMERGENCY);
        assertThat(TelegramNotificationService.DYN_EMERGENCY.length()).isLessThanOrEqualTo(30);

        TelegramNotificationLogRepository logRepo = mock(TelegramNotificationLogRepository.class);
        TelegramNotificationService service = new TelegramNotificationService(logRepo);
        Executor rejectingExecutor = cmd -> {
            throw new RejectedExecutionException("queue full");
        };
        ReflectionTestUtils.setField(service, "telegramExecutor", rejectingExecutor);

        service.notifyDynamicEmergency("🚨 [동적#95] 서킷 브레이커 발동 — 비상 정지");

        ArgumentCaptor<TelegramNotificationLogEntity> captor = ArgumentCaptor.forClass(TelegramNotificationLogEntity.class);
        verify(logRepo).save(captor.capture());
        TelegramNotificationLogEntity saved = captor.getValue();
        assertThat(saved.getType()).isEqualTo(TelegramNotificationService.DYN_EMERGENCY);
        assertThat(saved.getSessionLabel()).isEqualTo("동적비상");
        assertThat(saved.isSuccess()).isFalse();
        assertThat(saved.getMessageText()).startsWith(TelegramNotificationService.QUEUE_REJECTED_MARK);
        assertThat(saved.getMessageText()).contains("동적#95");
    }

    @Test
    @DisplayName("LIVE_EMERGENCY는 RETRY_TYPES에 포함되며 큐 포화 시 success=false 이력을 남긴다")
    void liveEmergencyIsRetryTypeAndLogsOnQueueSaturation() {
        assertThat(TelegramNotificationService.RETRY_TYPES)
                .contains(TelegramNotificationService.LIVE_EMERGENCY);
        assertThat(TelegramNotificationService.LIVE_EMERGENCY.length()).isLessThanOrEqualTo(30);

        TelegramNotificationLogRepository logRepo = mock(TelegramNotificationLogRepository.class);
        TelegramNotificationService service = new TelegramNotificationService(logRepo);
        Executor rejectingExecutor = cmd -> {
            throw new RejectedExecutionException("queue full");
        };
        ReflectionTestUtils.setField(service, "telegramExecutor", rejectingExecutor);

        service.notifyLiveEmergency("⚠️ SL 미점검 3분 초과: 세션 216 (KRW-BTC). 자동 복구도 실패");

        ArgumentCaptor<TelegramNotificationLogEntity> captor = ArgumentCaptor.forClass(TelegramNotificationLogEntity.class);
        verify(logRepo).save(captor.capture());
        TelegramNotificationLogEntity saved = captor.getValue();
        assertThat(saved.getType()).isEqualTo(TelegramNotificationService.LIVE_EMERGENCY);
        assertThat(saved.getSessionLabel()).isEqualTo("실거래비상");
        assertThat(saved.isSuccess()).isFalse();
        assertThat(saved.getMessageText()).startsWith(TelegramNotificationService.QUEUE_REJECTED_MARK);
        assertThat(saved.getMessageText()).contains("세션 216");
    }

    @Test
    @DisplayName("AsyncConfig.telegramExecutor는 재기동 시 큐 잔여 알림 유실 방지를 위해 graceful shutdown을 활성화한다")
    void telegramExecutorEnablesGracefulShutdown() {
        AsyncConfig config = new AsyncConfig();
        Executor executor = config.telegramExecutor();
        assertThat(executor).isInstanceOf(ThreadPoolTaskExecutor.class);
        ThreadPoolTaskExecutor pool = (ThreadPoolTaskExecutor) executor;
        try {
            Object waitFlag = ReflectionTestUtils.getField(pool, "waitForTasksToCompleteOnShutdown");
            Object awaitSec = ReflectionTestUtils.getField(pool, "awaitTerminationMillis");
            assertThat(waitFlag).isEqualTo(true);
            assertThat(((Number) awaitSec).longValue()).isGreaterThanOrEqualTo(30_000L);
        } finally {
            pool.shutdown();
        }
    }
}
