package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.discord.DiscordWebhookClient;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.util.List;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * {@link PaperSessionPromotionService} 종료 세션 메모리 정리 회귀 검증.
 */
@DisplayName("PaperSessionPromotionService 인메모리 notifiedSessions 정리 검증")
class PaperSessionPromotionServiceTest {

    @Test
    @DisplayName("checkPromotionCandidates는 RUNNING 세션의 알림 이력은 유지하고 종료·삭제된 세션 ID만 메모리에서 제거한다")
    @SuppressWarnings("unchecked")
    void retainsOnlyRunningSessionIdsInNotifiedSessions() {
        LiveTradingSessionRepository sessionRepo = mock(LiveTradingSessionRepository.class);
        StrategyLogRepository logRepo = mock(StrategyLogRepository.class);
        DiscordWebhookClient discord = mock(DiscordWebhookClient.class);

        LiveTradingSessionEntity running = LiveTradingSessionEntity.builder()
                .id(101L)
                .sessionType("PAPER")
                .status("RUNNING")
                .build();
        when(sessionRepo.findBySessionTypeAndStatus("PAPER", "RUNNING"))
                .thenReturn(List.of(running));

        PaperSessionPromotionService service = new PaperSessionPromotionService(sessionRepo, logRepo, discord);
        Set<Long> notified = (Set<Long>) ReflectionTestUtils.getField(service, "notifiedSessions");
        assertThat(notified).isNotNull();
        notified.add(101L); // 여전히 RUNNING → 보존
        notified.add(202L); // STOPPED/삭제 → 제거 대상
        notified.add(303L); // STOPPED/삭제 → 제거 대상

        service.checkPromotionCandidates();

        assertThat(notified).containsExactly(101L);
    }
}
