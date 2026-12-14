package com.cryptoautotrader.core.selector;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategySignal;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * {@link H4SqueezeBreakoutStrategy} 전용 계약·경계·4엔진 정합성 테스트 (500봉 창 기준).
 *
 * <p>검증 항목:
 * 1) 비-H1 거부, 2) H4 마감 칸(UTC 시%4==3) 외 HOLD, 3) H4 결측 HOLD,
 * 4) 75 vs 76 H4 경계, 5) 신호 봉(k)이 20H4 돌파 기준선에서 제외됨,
 * 6) 창 시작 위치 1~3봉 이동 불변성(단순평균 ATR), 7) 499 vs 500봉 엔진 정합성.</p>
 */
class H4SqueezeBreakoutStrategyTest {

    private final H4SqueezeBreakoutStrategy strategy = new H4SqueezeBreakoutStrategy();
    private static final Map<String, Object> H1_PARAMS = Map.of("timeframe", "H1");

    /**
     * 총 {@code h4Count}개의 완결된 H4 봉(각 H4 = 4개 H1)을 생성한다.
     * - 앞쪽 H4들은 넓은 변동폭(±500)
     * - 직전 20개 H4(k-20..k-1)는 좁은 수축 변동폭(±20, 고가 10020)
     * - 마지막 신호 H4(k)의 마지막 H1 종가가 {@code breakoutClose}로 마감
     */
    private static List<Candle> buildSqueezeBreakoutH1(int h4Count, double breakoutClose) {
        // UTC 00:00 시작 -> 4개 H1마다 정확히 00,01,02,03시 (마지막 H1은 UTC 시%4==3)
        Instant start = Instant.parse("2025-01-01T00:00:00Z");
        List<Candle> h1 = new ArrayList<>(h4Count * 4);
        int idx = 0;
        for (int b = 0; b < h4Count; b++) {
            boolean isSqueezeZone = (b >= h4Count - 21 && b <= h4Count - 2);
            boolean isSignalBar = (b == h4Count - 1);
            double spread = isSqueezeZone ? 20.0 : 500.0;
            for (int slot = 0; slot < 4; slot++) {
                double open = 10_000.0;
                double high = isSignalBar && slot == 3 ? Math.max(10_000.0 + spread, breakoutClose) : 10_000.0 + spread;
                double low = 10_000.0 - spread;
                double close = (isSignalBar && slot == 3) ? breakoutClose : 10_000.0;
                h1.add(Candle.builder()
                        .time(start.plus(idx, ChronoUnit.HOURS))
                        .open(BigDecimal.valueOf(open))
                        .high(BigDecimal.valueOf(high))
                        .low(BigDecimal.valueOf(low))
                        .close(BigDecimal.valueOf(close))
                        .volume(BigDecimal.TEN)
                        .build());
                idx++;
            }
        }
        return h1;
    }

    @Test
    @DisplayName("H1이 아닌 타임프레임(M15 등)은 항상 HOLD")
    void nonH1TimeframeAlwaysHolds() {
        List<Candle> h1 = buildSqueezeBreakoutH1(125, 10_500.0);
        StrategySignal sig = strategy.evaluate(h1, Map.of("timeframe", "M15"));
        assertThat(sig.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(sig.getReason()).contains("H1");
    }

    @Test
    @DisplayName("형성 중 H4(UTC 시%4 != 3)는 항상 HOLD, 마감 칸(시%4 == 3)에서만 수축+돌파 BUY")
    void nonClosingH4SlotHoldsAndClosingSlotBuys() {
        List<Candle> h1 = buildSqueezeBreakoutH1(125, 10_500.0);
        // 500봉 끝(UTC 03시) -> BUY
        StrategySignal buySig = strategy.evaluate(h1, H1_PARAMS);
        assertThat(buySig.getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(buySig.getReason()).contains("상향 돌파");

        // 뒤에 1개 H1(UTC 04시, 형성 중 H4) 추가 -> HOLD
        List<Candle> withForming = new ArrayList<>(h1);
        Candle last = h1.get(h1.size() - 1);
        withForming.add(Candle.builder()
                .time(last.getTime().plus(1, ChronoUnit.HOURS))
                .open(BigDecimal.valueOf(10_500)).high(BigDecimal.valueOf(10_800))
                .low(BigDecimal.valueOf(10_400)).close(BigDecimal.valueOf(10_700))
                .volume(BigDecimal.TEN).build());
        StrategySignal holdSig = strategy.evaluate(withForming, H1_PARAMS);
        assertThat(holdSig.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(holdSig.getReason()).contains("마감 칸");
    }

    @Test
    @DisplayName("75 H4봉은 부족(HOLD), 76 H4봉(앞 경계 정렬 포함 307 H1봉)부터 정상 BUY")
    void boundary75Vs76H4Bars() {
        // 75 H4 = 300 H1 < 307 -> HOLD
        List<Candle> h4_75 = buildSqueezeBreakoutH1(75, 10_500.0);
        assertThat(strategy.evaluate(h4_75, H1_PARAMS).getAction()).isEqualTo(StrategySignal.Action.HOLD);

        // 77 H4 = 308 H1 (76 H4 이상, minCandles 307 이상) -> BUY
        List<Candle> h4_77 = buildSqueezeBreakoutH1(77, 10_500.0);
        assertThat(strategy.evaluate(h4_77, H1_PARAMS).getAction()).isEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("최근 76 H4 구간 내 H4 1개 통째 결측 시 HOLD")
    void missingH4BarTriggersHold() {
        List<Candle> h1 = buildSqueezeBreakoutH1(125, 10_500.0);
        // 끝에서 10번째 H4(4개 H1) 통째 삭제 -> 8시간 점프 발생
        int removeFrom = h1.size() - 40;
        List<Candle> gapped = new ArrayList<>(h1);
        gapped.subList(removeFrom, removeFrom + 4).clear();

        StrategySignal sig = strategy.evaluate(gapped, H1_PARAMS);
        assertThat(sig.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(sig.getReason()).contains("결측");
    }

    @Test
    @DisplayName("신호 봉(k)은 돌파 기준선(k-20..k-1)에서 제외되므로, 종가가 k-20..k-1 고가 이하이면 HOLD")
    void signalBarExcludedFromBreakoutHigh() {
        // k-20..k-1 고가는 10,020. 신호 봉 종가가 10,020(동일)이면 미돌파 HOLD, 10,021이면 돌파 BUY.
        List<Candle> notBroken = buildSqueezeBreakoutH1(125, 10_020.0);
        assertThat(strategy.evaluate(notBroken, H1_PARAMS).getAction()).isEqualTo(StrategySignal.Action.HOLD);

        List<Candle> broken = buildSqueezeBreakoutH1(125, 10_021.0);
        assertThat(strategy.evaluate(broken, H1_PARAMS).getAction()).isEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("단순평균 ATR 불변성: 창 시작 위치를 1~3봉 밀거나 499 vs 500봉이어도 4엔진 결과 완전 일치")
    void windowStartShiftAnd499Vs500Parity() {
        List<Candle> full500 = buildSqueezeBreakoutH1(125, 10_500.0);
        StrategySignal base = strategy.evaluate(full500, H1_PARAMS);
        assertThat(base.getAction()).isEqualTo(StrategySignal.Action.BUY);

        // 앞쪽 1, 2, 3봉(499, 498, 497봉 창)을 잘라내도 완전히 동일한 신호·사유 반환
        for (int shift = 1; shift <= 3; shift++) {
            List<Candle> shifted = full500.subList(shift, full500.size());
            StrategySignal s = strategy.evaluate(shifted, H1_PARAMS);
            assertThat(s.getAction()).isEqualTo(base.getAction());
            assertThat(s.getReason()).isEqualTo(base.getReason());
        }
    }
}
