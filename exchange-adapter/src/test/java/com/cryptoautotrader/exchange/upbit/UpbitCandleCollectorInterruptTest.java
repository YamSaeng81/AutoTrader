package com.cryptoautotrader.exchange.upbit;

import com.cryptoautotrader.exchange.upbit.dto.UpbitCandleResponse;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * {@link UpbitCandleCollector} 인터럽트 시 부분 캔들 정상 반환 차단 회귀 검증.
 */
@DisplayName("UpbitCandleCollector 인터럽트 안전성 검증")
class UpbitCandleCollectorInterruptTest {

    @Test
    @DisplayName("캔들 수집 중 스레드 인터럽트가 발생하면 부분 결과를 정상 반환하지 않고 예외를 전파하며 인터럽트 플래그를 유지한다")
    void throwsOnInterruptInsteadOfReturningPartialCandles() {
        UpbitCandleResponse row = new UpbitCandleResponse();
        row.setCandleDateTimeUtc("2026-12-16T04:00:00");
        row.setOpeningPrice(new BigDecimal("100000000"));
        row.setHighPrice(new BigDecimal("101000000"));
        row.setLowPrice(new BigDecimal("99000000"));
        row.setTradePrice(new BigDecimal("100500000"));
        row.setCandleAccTradeVolume(new BigDecimal("10"));

        UpbitRestClient stubClient = new UpbitRestClient("http://127.0.0.1:0", UpbitRequestLimiter.QUOTATION) {
            @Override
            public List<UpbitCandleResponse> getCandles(String market, String unit, int unitValue, Instant to, int count) {
                return List.of(row);
            }
        };

        UpbitCandleCollector collector = new UpbitCandleCollector(stubClient);
        Instant from = Instant.parse("2026-12-15T00:00:00Z");
        Instant to = Instant.parse("2026-12-16T08:00:00Z");

        Thread.currentThread().interrupt();
        try {
            assertThatThrownBy(() -> collector.fetchCandles("KRW-BTC", "H1", from, to))
                    .isInstanceOf(IllegalStateException.class)
                    .hasMessageContaining("중단됨");
            assertThat(Thread.currentThread().isInterrupted()).isTrue();
        } finally {
            // 다음 테스트 오염 방지를 위해 인터럽트 플래그 해제
            Thread.interrupted();
        }
    }
}
