package com.cryptoautotrader.api.service;

import com.cryptoautotrader.strategy.Candle;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/** 2026-12-03 독립 후보 — 캔들부족 원인 분류의 순수 경계. 분류는 배타이고 합은 기존 캔들부족과 같다. */
class InsufficientCandleTallyTest {

    private static final Candle C = Candle.builder().time(Instant.EPOCH).open(BigDecimal.ONE).high(BigDecimal.ONE)
            .low(BigDecimal.ONE).close(BigDecimal.ONE).volume(BigDecimal.ONE).build();

    @Test
    @DisplayName("조회 결과가 비면 원인 미확인 — 최신성 차단으로 단정하지 않는다")
    void emptyFetch_isUnknown() {
        assertThat(InsufficientCandleTally.classify(List.of(), List.of())).isEqualTo(InsufficientCandleTally.Cause.UNKNOWN);
        assertThat(InsufficientCandleTally.classify(null, List.of())).isEqualTo(InsufficientCandleTally.Cause.UNKNOWN);
    }

    @Test
    @DisplayName("조회는 있었는데 검사 뒤 빈 목록이면 입력 차단, 검사 통과 뒤 부족이면 이력 부족")
    void blockedVsShort() {
        assertThat(InsufficientCandleTally.classify(List.of(C, C), List.of())).isEqualTo(InsufficientCandleTally.Cause.INPUT_BLOCKED);
        assertThat(InsufficientCandleTally.classify(List.of(C, C), List.of(C, C))).isEqualTo(InsufficientCandleTally.Cause.HISTORY_SHORT);
    }

    @Test
    @DisplayName("합 = 코인 수(배타), 입력 차단만 시작 기록을 붙이고 없으면 '기록 없음'")
    void sumAndDetail() {
        InsufficientCandleTally t = new InsufficientCandleTally();
        t.add("KRW-A", InsufficientCandleTally.Cause.HISTORY_SHORT, 99, 99, 200, "무시");
        t.add("KRW-B", InsufficientCandleTally.Cause.INPUT_BLOCKED, 499, 0, 200, "2026-12-02T07:33:26Z 결측 3칸(허용 2)");
        t.add("KRW-C", InsufficientCandleTally.Cause.INPUT_BLOCKED, 10, 0, 200, null);
        t.add("KRW-D", InsufficientCandleTally.Cause.UNKNOWN, 0, 0, 200, null);
        assertThat(t.total()).isEqualTo(4);
        assertThat(t.describe())
                .startsWith("이력부족=1 입력차단=2 원인미확인=1 (합 4 = 캔들부족) | ")
                .contains("KRW-A=이력부족(조회99/사용99/요구200)")
                .doesNotContain("무시")
                .contains("KRW-B=입력차단(조회499/사용0/요구200, 판정불가 시작기록: 2026-12-02T07:33:26Z 결측 3칸(허용 2))")
                .contains("KRW-C=입력차단(조회10/사용0/요구200, 판정불가 시작기록: 기록 없음)")
                .contains("KRW-D=원인미확인(조회0/사용0/요구200)");
    }
}
