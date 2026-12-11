package com.cryptoautotrader.core.backtest;

import com.cryptoautotrader.core.model.OrderSide;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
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
 * Phase 0 Wave 1 — 4엔진 정합성 교정 회귀 테스트.
 *
 * <p>검증 항목:
 * <ol>
 *   <li>B2 청산 순서: 봉 i 마감 전략 SELL 이 봉 i+1 장중 SL/TP 보다 먼저 시가 체결된다.</li>
 *   <li>트레일링 TP 미래 참조(look-ahead) 제거: 다음 봉 고가 급등 시 99.5% 뻥튀기 없이 확정 TP 로 체결된다.</li>
 *   <li>진입 봉 장중 SL/TP 판정: 시가 진입 직후 같은 봉 안에서 SL 터치 시 즉시 손절된다.</li>
 *   <li>{@code strategySignalExitEnabled} 스위치 및 {@code strategyParams} 오버라이드 동작.</li>
 *   <li>{@code BlackSwanGuard} 진입 차단 적용.</li>
 *   <li>동적 프로파일({@code dynamicEntryProfile}) 손실 청산 쿨다운 동작.</li>
 *   <li>{@code maxHoldHours=0} 비활성화 및 {@code stopLossPct} 개별 지정 반영.</li>
 * </ol>
 */
class BacktestEngineParityTest {

    private final BacktestEngine engine = new BacktestEngine();

    @Test
    @DisplayName("B2 교정: 봉 i 전략 SELL은 봉 i+1 장중 SL/TP보다 먼저 시가로 체결된다")
    void strategySellOnBarI_fillsAtBarIPlus1Open_beforeIntraBarSlTp() {
        List<Candle> candles = flatCandles(25, new BigDecimal("1000"), ChronoUnit.HOURS);
        // bar 10: BUY 신호 → bar 11 open(1000) 진입
        // bar 15: 보유 4시간(>= 180분), 종가 1020 (+2%, 본전가드 통과) → SELL 신호
        candles.set(15, candleAt(candles.get(15).getTime(), "1015", "1025", "1010", "1020"));
        // bar 16: 시가 1020에서 전략 SELL 체결되어야 하며, 장중 SL(900)/TP(1200) 모두 터치하더라도 무시되어야 한다
        candles.set(16, candleAt(candles.get(16).getTime(), "1020", "1250", "850", "1020"));

        Strategy scripted = scriptedStrategy(Map.of(
                10, StrategySignal.buy(BigDecimal.valueOf(80), "TEST_BUY"),
                15, StrategySignal.sell(BigDecimal.valueOf(80), "TEST_SELL")
        ));

        BacktestConfig config = baseConfig(candles)
                .slippagePct(BigDecimal.ZERO)
                .feePct(BigDecimal.ZERO)
                .strategySignalExitEnabled(true)
                .build();

        BacktestResult result = engine.run(config, candles, scripted);

        assertThat(result.getTrades()).hasSize(2);
        TradeRecord sell = result.getTrades().get(1);
        assertThat(sell.getSide()).isEqualTo(OrderSide.SELL);
        assertThat(sell.getExecutedAt()).isEqualTo(candles.get(16).getTime());
        assertThat(sell.getPrice()).isEqualByComparingTo("1020");
        assertThat(sell.getSignalReason()).isEqualTo("TEST_SELL");
    }

    @Test
    @DisplayName("트레일링 TP 미래 참조 제거: 다음 봉 고가 급등 시 99.5% 뻥튀기 없이 확정 TP(1080)로 체결된다")
    void trailingTp_doesNotLookAheadToNextCandleHigh() {
        List<Candle> candles = flatCandles(25, new BigDecimal("1000"), ChronoUnit.HOURS);
        // bar 10 BUY → bar 11 open 1000 진입 (SL 5%=950, TP=min(SL*2, 8%)=1080)
        // bar 12: 시가 1005, 고가 1300(+30% 급등), 저가 1000, 종가 1050
        // 기존 look-ahead 버그라면 TP가 1300*0.995=1293.5로 뻥튀기돼 체결됐으나, 이제 확정 TP=1080이어야 한다.
        candles.set(12, candleAt(candles.get(12).getTime(), "1005", "1300", "1000", "1050"));

        Strategy scripted = scriptedStrategy(Map.of(
                10, StrategySignal.buy(BigDecimal.valueOf(80), "TEST_BUY")
        ));

        BacktestConfig config = baseConfig(candles)
                .slippagePct(BigDecimal.ZERO)
                .feePct(BigDecimal.ZERO)
                .stopLossPct(new BigDecimal("5.0"))
                .build();

        BacktestResult result = engine.run(config, candles, scripted);

        assertThat(result.getTrades()).hasSize(2);
        TradeRecord tpExit = result.getTrades().get(1);
        assertThat(tpExit.getSide()).isEqualTo(OrderSide.SELL);
        assertThat(tpExit.getExecutedAt()).isEqualTo(candles.get(12).getTime());
        // 확정 TP = 1000 * 1.08 = 1080 (기존 look-ahead 버그값 1293.5보다 현저히 낮음)
        assertThat(tpExit.getPrice()).isEqualByComparingTo("1080");
    }

    @Test
    @DisplayName("진입 봉 장중 SL 판정: 매수 체결된 봉 안에서 저가가 SL을 하회하면 진입 봉에서 즉시 손절된다")
    void entryBar_checksIntraBarStopLoss() {
        List<Candle> candles = flatCandles(25, new BigDecimal("1000"), ChronoUnit.HOURS);
        // bar 10 BUY → bar 11 open 1000 진입, 같은 봉(bar 11) 장중 저가 900 (-10% <= SL 950)
        candles.set(11, candleAt(candles.get(11).getTime(), "1000", "1005", "900", "960"));

        Strategy scripted = scriptedStrategy(Map.of(
                10, StrategySignal.buy(BigDecimal.valueOf(80), "TEST_BUY")
        ));

        BacktestConfig config = baseConfig(candles)
                .slippagePct(BigDecimal.ZERO)
                .feePct(BigDecimal.ZERO)
                .stopLossPct(new BigDecimal("5.0"))
                .build();

        BacktestResult result = engine.run(config, candles, scripted);

        assertThat(result.getTrades()).hasSize(2);
        TradeRecord buy = result.getTrades().get(0);
        TradeRecord sl = result.getTrades().get(1);
        assertThat(buy.getExecutedAt()).isEqualTo(candles.get(11).getTime());
        assertThat(sl.getExecutedAt()).isEqualTo(candles.get(11).getTime());
        assertThat(sl.getPrice()).isEqualByComparingTo("950");
        assertThat(sl.getSignalReason()).contains("손절");
    }

    @Test
    @DisplayName("전략 SELL 스위치: false면 전략 SELL이 무시되고, strategyParams 오버라이드 true면 실행된다")
    void strategySignalExitToggle_andParamOverride() {
        List<Candle> candles = flatCandles(25, new BigDecimal("1000"), ChronoUnit.HOURS);
        candles.set(15, candleAt(candles.get(15).getTime(), "1015", "1025", "1010", "1020"));
        candles.set(16, candleAt(candles.get(16).getTime(), "1020", "1025", "1015", "1020"));

        Strategy scripted = scriptedStrategy(Map.of(
                10, StrategySignal.buy(BigDecimal.valueOf(80), "TEST_BUY"),
                15, StrategySignal.sell(BigDecimal.valueOf(80), "TEST_SELL")
        ));

        // 전역 false → 전략 SELL 무시, 기간 종료 강제청산으로 끝남
        BacktestResult disabledResult = engine.run(baseConfig(candles)
                .slippagePct(BigDecimal.ZERO)
                .feePct(BigDecimal.ZERO)
                .strategySignalExitEnabled(false)
                .maxHoldHours(0)
                .build(), candles, scripted);

        assertThat(disabledResult.getTrades()).hasSize(2);
        assertThat(disabledResult.getTrades().get(1).getSignalReason()).contains("기간 종료 강제청산");

        // 전역 false여도 strategyParams에 strategySignalExitEnabled=true 지정 시 전략 SELL 실행
        BacktestResult overrideResult = engine.run(baseConfig(candles)
                .slippagePct(BigDecimal.ZERO)
                .feePct(BigDecimal.ZERO)
                .strategySignalExitEnabled(false)
                .strategyParams(Map.of("strategySignalExitEnabled", true))
                .maxHoldHours(0)
                .build(), candles, scripted);

        assertThat(overrideResult.getTrades()).hasSize(2);
        assertThat(overrideResult.getTrades().get(1).getSignalReason()).isEqualTo("TEST_SELL");
        assertThat(overrideResult.getTrades().get(1).getExecutedAt()).isEqualTo(candles.get(16).getTime());
    }

    @Test
    @DisplayName("BlackSwanGuard 백테스트 적용: 1시간 내 -6% 급락 봉의 BUY는 기본 차단된다")
    void blackSwanGuard_blocksCrashEntryInBacktest() {
        List<Candle> candles = flatCandles(25, new BigDecimal("1000"), ChronoUnit.HOURS);
        // bar 10: 직전 고점 1000 대비 종가 940 (-6.0% <= -5.0% 임계)
        candles.set(10, candleAt(candles.get(10).getTime(), "1000", "1000", "935", "940"));

        Strategy scripted = scriptedStrategy(Map.of(
                10, StrategySignal.buy(BigDecimal.valueOf(90), "CRASH_BUY")
        ));

        BacktestResult blocked = engine.run(baseConfig(candles)
                .blackSwanGateEnabled(true)
                .build(), candles, scripted);
        assertThat(blocked.getTrades()).isEmpty();

        BacktestResult unblocked = engine.run(baseConfig(candles)
                .blackSwanGateEnabled(false)
                .build(), candles, scripted);
        assertThat(unblocked.getTrades()).hasSize(2);
    }

    @Test
    @DisplayName("동적 프로파일: 손절 청산 후 60분 쿨다운 이내 재진입은 차단되고 60분 경과 후 진입된다")
    void dynamicEntryProfile_enforcesLossCooldown() {
        // M15 캔들 30개 (1봉 = 15분 → 60분 = 4봉)
        List<Candle> candles = flatCandles(30, new BigDecimal("1000"), ChronoUnit.MINUTES, 15);
        // bar 10 BUY → bar 11 진입 후 같은 봉에서 SL(-5%=950) 손절 발생 (t = 11*15m)
        candles.set(11, candleAt(candles.get(11).getTime(), "1000", "1005", "900", "960"));

        // bar 12 BUY → bar 13 체결 시도 (t = 13*15m, 경과 30분 < 60분 → 차단되어야 함)
        // bar 15 BUY → bar 16 체결 시도 (t = 16*15m, 경과 75분 >= 60분 → 허용되어야 함)
        Strategy scripted = scriptedStrategy(Map.of(
                10, StrategySignal.buy(BigDecimal.valueOf(80), "FIRST_BUY"),
                12, StrategySignal.buy(BigDecimal.valueOf(80), "TOO_SOON_BUY"),
                15, StrategySignal.buy(BigDecimal.valueOf(80), "AFTER_COOLDOWN_BUY")
        ));

        BacktestConfig config = baseConfig(candles)
                .timeframe("M15")
                .slippagePct(BigDecimal.ZERO)
                .feePct(BigDecimal.ZERO)
                .stopLossPct(new BigDecimal("5.0"))
                .blackSwanGateEnabled(false)
                .dynamicEntryProfile(true)
                .lossCooldownMinutes(60)
                .build();

        BacktestResult result = engine.run(config, candles, scripted);

        List<TradeRecord> buys = result.getTrades().stream()
                .filter(t -> t.getSide() == OrderSide.BUY)
                .toList();
        assertThat(buys).hasSize(2);
        assertThat(buys.get(0).getSignalReason()).isEqualTo("FIRST_BUY");
        assertThat(buys.get(1).getSignalReason()).isEqualTo("AFTER_COOLDOWN_BUY");
        assertThat(buys.get(1).getExecutedAt()).isEqualTo(candles.get(16).getTime());
    }

    @Test
    @DisplayName("SignalExitGate.resolveEnabled: DAILY_SMA20은 전역 false여도 활성화, 일반 전략은 전역값을 따른다")
    void signalExitGate_resolveEnabled_protectsDailySma20() {
        assertThat(SignalExitGate.resolveEnabled("DAILY_SMA20", null, false)).isTrue();
        assertThat(SignalExitGate.resolveEnabled("DAILY_SMA20", false, true)).isFalse();
        assertThat(SignalExitGate.resolveEnabled("COMPOSITE_MOMENTUM_ICHIMOKU_V2", null, false)).isFalse();
        assertThat(SignalExitGate.resolveEnabled("COMPOSITE_MOMENTUM_ICHIMOKU_V2", true, false)).isTrue();
    }

    // ── 테스트 픽스처 헬퍼 ────────────────────────────────────────

    private BacktestConfig.BacktestConfigBuilder baseConfig(List<Candle> candles) {
        return BacktestConfig.builder()
                .strategyName("TEST_PARITY")
                .coinPair("KRW-TEST")
                .timeframe("H1")
                .startDate(candles.get(0).getTime())
                .endDate(candles.get(candles.size() - 1).getTime())
                .initialCapital(new BigDecimal("1000000"))
                .exitRuleConfig(ExitRuleConfig.defaults())
                .strategyParams(Map.of());
    }

    private Strategy scriptedStrategy(Map<Integer, StrategySignal> signalsByBarIndex) {
        return new Strategy() {
            @Override
            public String getName() {
                return "TEST_PARITY";
            }

            @Override
            public StrategySignal evaluate(List<Candle> window, Map<String, Object> params) {
                int barIndex = window.size() - 1;
                return signalsByBarIndex.getOrDefault(barIndex, StrategySignal.hold("HOLD"));
            }

            @Override
            public int getMinimumCandleCount() {
                return 5;
            }
        };
    }

    private List<Candle> flatCandles(int count, BigDecimal price, ChronoUnit unit) {
        return flatCandles(count, price, unit, 1);
    }

    private List<Candle> flatCandles(int count, BigDecimal price, ChronoUnit unit, long step) {
        List<Candle> list = new ArrayList<>();
        Instant base = Instant.parse("2026-01-01T00:00:00Z");
        for (int i = 0; i < count; i++) {
            list.add(Candle.builder()
                    .time(base.plus(i * step, unit))
                    .open(price)
                    .high(price.add(new BigDecimal("2")))
                    .low(price.subtract(new BigDecimal("2")))
                    .close(price)
                    .volume(new BigDecimal("100"))
                    .build());
        }
        return list;
    }

    private Candle candleAt(Instant time, String open, String high, String low, String close) {
        return Candle.builder()
                .time(time)
                .open(new BigDecimal(open))
                .high(new BigDecimal(high))
                .low(new BigDecimal(low))
                .close(new BigDecimal(close))
                .volume(new BigDecimal("100"))
                .build();
    }
}
