package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.TelegramNotificationLogRepository;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Executor;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * {@link TelegramNotificationService#notifyWalkForwardBatchCompleted}의
 * 이중 이스케이프 해소 및 승격 적격/OOS 손실 구분 카운트 테스트.
 */
class TelegramWalkForwardNotificationTest {

    @Test
    @DisplayName("WF 배치 알림: 이중 이스케이프(\\\\- / \\\\|) 없이 승격 적격·OOS손실·홀드아웃 실패를 구분한다")
    void notifyWalkForwardBatchFormatsCleanlyWithoutDoubleEscape() {
        TelegramNotificationLogRepository logRepo = Mockito.mock(TelegramNotificationLogRepository.class);
        List<String> captured = new ArrayList<>();
        TelegramNotificationService svc = new TelegramNotificationService(logRepo) {
            @Override
            Attempt sendAttempt(String text) {
                captured.add(text);
                return Attempt.sent();
            }
        };
        ReflectionTestUtils.setField(svc, "telegramExecutor", (Executor) Runnable::run);

        List<Map<String, Object>> results = List.of(
                Map.of(
                        "coin", "KRW-BTC",
                        "strategy", "HEIKIN_ASHI_STOCH",
                        "verdict", "ACCEPTABLE",
                        "promotionEligible", true,
                        "overfittingScore", new BigDecimal("0.0000"),
                        "aggregatedOutSample", Map.of("totalReturn", new BigDecimal("1.05"))
                ),
                Map.of(
                        "coin", "KRW-ETH",
                        "strategy", "COMPOSITE_MTF_BTC",
                        "verdict", "ACCEPTABLE",
                        "promotionEligible", false,
                        "overfittingScore", new BigDecimal("0.0000"),
                        "aggregatedOutSample", Map.of("totalReturn", new BigDecimal("-4.20"))
                ),
                Map.of(
                        "coin", "KRW-SOL",
                        "strategy", "COMPOSITE_BREAKOUT",
                        "verdict", "HOLD_OUT_FAILED",
                        "promotionEligible", false,
                        "overfittingScore", new BigDecimal("0.8500"),
                        "aggregatedOutSample", Map.of("totalReturn", new BigDecimal("-2.10"))
                )
        );

        svc.notifyWalkForwardBatchCompleted(73L, results, "2024-12-11 ~ 2026-12-11 / H1");

        assertThat(captured).hasSize(1);
        String msg = captured.get(0);
        // 이중 이스케이프 원인이었던 미리 이스케이프된 문자열이 없어야 함
        assertThat(msg).contains("Walk-Forward 배치 완료");
        assertThat(msg).doesNotContain("Walk\\-Forward");
        assertThat(msg).doesNotContain("\\|");
        // 괄호 안전 포맷 및 적격/OOS손실 구분
        assertThat(msg).contains("🏆 승격 적격(OOS 양수): `1`개");
        assertThat(msg).contains("ACCEPTABLE(과적합 낮음): `2`개");
        assertThat(msg).contains("홀드아웃 실패: `1`개");
        assertThat(msg).contains("(적격) OOS:+1.05%");
        assertThat(msg).contains("(OOS손실) OOS:-4.20%");
    }
}
