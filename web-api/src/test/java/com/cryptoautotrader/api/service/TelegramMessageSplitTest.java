package com.cryptoautotrader.api.service;

import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class TelegramMessageSplitTest {

    @Test
    void shortMessageStaysSingleAndUnchanged() {
        String text = "짧은 메시지\n두 줄";
        assertThat(TelegramNotificationService.splitMessage(text, 3900)).containsExactly(text);
        String exact = "a".repeat(3900);
        assertThat(TelegramNotificationService.splitMessage(exact, 3900)).containsExactly(exact);
    }

    @Test
    void longMessageSplitsOnNewlines() {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; sb.length() < 4500; i++) sb.append("line-").append(i).append(" ").append("x".repeat(40)).append('\n');
        String text = sb.toString();
        List<String> chunks = TelegramNotificationService.splitMessage(text, 3900);
        assertThat(chunks).hasSize(2);
        assertThat(chunks.get(0)).startsWith("(1/2)\n");
        assertThat(chunks.get(1)).startsWith("(2/2)\n");
        // 줄 중간에서 자르지 않았다: 첫 청크 본문 마지막 줄은 온전한 줄
        String body0 = chunks.get(0).substring("(1/2)\n".length());
        String lastLine = body0.substring(body0.lastIndexOf('\n') + 1);
        assertThat(lastLine).matches("line-\\d+ x{40}");
        // 이어 붙이면 원문 복원
        String body1 = chunks.get(1).substring("(2/2)\n".length());
        assertThat(body0 + "\n" + body1).isEqualTo(text.substring(0, text.length() - 1));
        chunks.forEach(c -> assertThat(c.length()).isLessThanOrEqualTo(3900));
    }

    @Test
    void longLineWithoutNewlineIsForceSplit() {
        String text = "z".repeat(10_000);
        List<String> chunks = TelegramNotificationService.splitMessage(text, 3900);
        assertThat(chunks).hasSize(3);
        chunks.forEach(c -> assertThat(c.length()).isLessThanOrEqualTo(TelegramNotificationService.TELEGRAM_MAX_LENGTH));
        int total = chunks.stream().mapToInt(c -> c.substring(c.indexOf('\n') + 1).length()).sum();
        assertThat(total).isEqualTo(10_000);
    }

    @Test
    void allChunksWithinTelegramLimitForDefaultSize() {
        String text = ("WF_BATCH_COMPLETE 결과 행 ".repeat(5) + "\n").repeat(200);
        List<String> chunks = TelegramNotificationService.splitMessage(text, TelegramNotificationService.SPLIT_CHUNK_MAX);
        assertThat(chunks.size()).isGreaterThan(1);
        chunks.forEach(c -> assertThat(c.length()).isLessThanOrEqualTo(4096));
    }

    @Test
    void nullAndEmptyAreDefended() {
        assertThat(TelegramNotificationService.splitMessage(null, 3900)).isEmpty();
        assertThat(TelegramNotificationService.splitMessage("", 3900)).isEmpty();
    }

    @Test
    void maxLengthAboveTelegramLimitIsClampedTo4096() {
        String text = ("행 " + "y".repeat(60) + "\n").repeat(300);   // 약 19,000자
        List<String> chunks = TelegramNotificationService.splitMessage(text, 5000);
        assertThat(chunks.size()).isGreaterThan(1);
        chunks.forEach(c -> assertThat(c.length()).isLessThanOrEqualTo(4096));
        assertThat(chunks.get(0)).startsWith("(1/" + chunks.size() + ")\n");
    }

    @Test
    void largeChunkCountKeepsEveryChunkWithinMax() {
        String text = "q".repeat(50_000);
        int max = 20;   // 머리말 "(1000/1000)\n" 도 담아야 하는 큰 청크 수
        List<String> chunks = TelegramNotificationService.splitMessage(text, max);
        assertThat(chunks.size()).isGreaterThan(999);
        chunks.forEach(c -> assertThat(c.length()).isLessThanOrEqualTo(max));
        int n = chunks.size();
        assertThat(chunks.get(n - 1)).startsWith("(" + n + "/" + n + ")\n");
        int total = chunks.stream().mapToInt(c -> c.substring(c.indexOf('\n') + 1).length()).sum();
        assertThat(total).isEqualTo(50_000);
    }

    @Test
    void nonPositiveMaxLengthFallsBackToDefault() {
        String text = "w".repeat(8000);
        for (int bad : new int[]{0, -5}) {
            List<String> chunks = TelegramNotificationService.splitMessage(text, bad);
            assertThat(chunks).hasSize(3);
            chunks.forEach(c -> assertThat(c.length()).isLessThanOrEqualTo(TelegramNotificationService.SPLIT_CHUNK_MAX));
        }
    }
}
