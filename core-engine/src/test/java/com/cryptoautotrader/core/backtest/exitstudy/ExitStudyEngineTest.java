package com.cryptoautotrader.core.backtest.exitstudy;

import com.cryptoautotrader.core.backtest.exitstudy.CandleJsonGzLoader.FrozenRoster;
import com.cryptoautotrader.core.backtest.exitstudy.CandleJsonGzLoader.MarketDataset;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.ArmSpec;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.CostAxis;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.SimultaneousTouchMode;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.Track;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyEngine.ExitReason;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyEngine.RoundTripRecord;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyEngine.RunResult;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.IndicatorUtils;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.strategy.dailysma.DailySmaTrendStrategy;
import com.cryptoautotrader.core.selector.CompositePresets;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.BufferedWriter;
import java.io.OutputStreamWriter;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.zip.GZIPOutputStream;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

/**
 * {@link ExitStudyEngine} 및 {@link CandleJsonGzLoader} 결정론적 단위 테스트.
 */
class ExitStudyEngineTest {

    private static final Instant T0 = Instant.parse("2026-01-01T00:00:00Z");

    /** 지정한 봉 인덱스에만 BUY 또는 SELL 신호를 내는 테스트용 스텁 전략. */
    private static final class ScriptedStrategy implements Strategy {
        private final int minCandles;
        private final Map<Instant, StrategySignal.Action> script;

        ScriptedStrategy(int minCandles, Map<Instant, StrategySignal.Action> script) {
            this.minCandles = minCandles;
            this.script = script;
        }

        @Override
        public String getName() {
            return "SCRIPTED_TEST";
        }

        @Override
        public int getMinimumCandleCount() {
            return minCandles;
        }

        @Override
        public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
            Instant lastTime = candles.get(candles.size() - 1).getTime();
            StrategySignal.Action action = script.getOrDefault(lastTime, StrategySignal.Action.HOLD);
            return switch (action) {
                case BUY -> StrategySignal.buy(new BigDecimal("90"), "테스트 매수");
                case SELL -> StrategySignal.sell(new BigDecimal("90"), "테스트 매도");
                case HOLD -> StrategySignal.hold("테스트 관망");
            };
        }
    }

    private static Candle bar(Instant time, double o, double h, double l, double c) {
        return Candle.builder()
                .time(time)
                .open(BigDecimal.valueOf(o))
                .high(BigDecimal.valueOf(h))
                .low(BigDecimal.valueOf(l))
                .close(BigDecimal.valueOf(c))
                .volume(BigDecimal.valueOf(1000))
                .build();
    }

    private static List<Candle> steadyBars(int count, double price) {
        List<Candle> list = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            double wiggle = (i % 2 == 0) ? 0.5 : -0.5;
            list.add(bar(T0.plus(Duration.ofHours(i)), price, price + 1.0, price - 1.0, price + wiggle));
        }
        return list;
    }

    @Test
    @DisplayName("1. 봉 i 종가 판정 -> 봉 i+1 시가 체결 확인")
    void nextBarOpenExecutionAndPeriodEndClose() {
        List<Candle> candles = new ArrayList<>(steadyBars(30, 1000.0));
        // index 22(22:00Z) 종가에서 BUY -> index 23(23:00Z) 시가 1020에 체결되어야 함
        Instant signalTime = T0.plus(Duration.ofHours(22));
        Instant fillTime = T0.plus(Duration.ofHours(23));
        candles.set(22, bar(signalTime, 1000, 1005, 995, 1002));
        candles.set(23, bar(fillTime, 1020, 1025, 1015, 1022));

        ArmSpec arm = new ArmSpec("A2_TEST", Track.TRACK_A, "SCRIPTED_TEST",
                false, 0, false, BigDecimal.ZERO, true, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);
        Strategy strat = new ScriptedStrategy(20, Map.of(signalTime, StrategySignal.Action.BUY));

        RunResult res = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", arm, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(30)), strat);

        assertThat(res.roundTrips()).isEqualTo(1);
        RoundTripRecord rt = res.trades().get(0);
        assertThat(rt.entryTime()).isEqualTo(fillTime);
        // 진입 시가 1020 + 0.10% 슬리피지 = 1021.02
        assertThat(rt.entryPrice().doubleValue()).isCloseTo(1020.0 * 1.001, within(1e-6));
        assertThat(rt.exitReason()).isEqualTo(ExitReason.PERIOD_END);
    }

    @Test
    @DisplayName("2. A1 샹들리에 스탑: Look-Ahead 차단, 첫 닫힌 봉부터 래칫, TRAILING vs SL 분류")
    void chandelierStopNoLookAheadAndRatchet() {
        List<Candle> candles = new ArrayList<>();
        // index 0..24: 1000 부근에서 ATR14 ≈ 10 형성 (고저폭 10)
        for (int i = 0; i < 25; i++) {
            candles.add(bar(T0.plus(Duration.ofHours(i)), 1000, 1005, 995, 1000));
        }
        // index 24 종가 BUY -> index 25 시가 1000 진입
        // index 25: 급등 고가 1200 후 종가 1180 (진입 봉 안에서는 초기 SL만 유효 -> Look-Ahead로 끌어올려 청산 안됨!)
        // index 26: 1180 -> 1190, low=1170 (index 25 닫힌 뒤 계산된 샹들리에로 유지)
        // index 27: 저가 급락하여 샹들리에 스탑 터치 -> TRAILING 청산
        Instant buySigTime = T0.plus(Duration.ofHours(24));
        candles.set(24, bar(buySigTime, 1000, 1005, 995, 1000));
        candles.add(bar(T0.plus(Duration.ofHours(25)), 1000, 1200, 995, 1180)); // index 25 (진입 봉)
        candles.add(bar(T0.plus(Duration.ofHours(26)), 1180, 1210, 1170, 1190)); // index 26
        candles.add(bar(T0.plus(Duration.ofHours(27)), 1190, 1195, 1020, 1030)); // index 27 (저가 1020 -> 샹들리에 터치)
        candles.add(bar(T0.plus(Duration.ofHours(28)), 1030, 1035, 1025, 1030)); // index 28

        ArmSpec a1 = new ArmSpec("A1", Track.TRACK_A, "SCRIPTED_TEST",
                false, 0, true, new BigDecimal("3.0"), false, false, null,
                SimultaneousTouchMode.SL_FIRST);
        Strategy strat = new ScriptedStrategy(20, Map.of(buySigTime, StrategySignal.Action.BUY));

        RunResult res = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", a1, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(29)), strat);

        assertThat(res.roundTrips()).isEqualTo(1);
        RoundTripRecord rt = res.trades().get(0);
        assertThat(rt.exitReason()).isEqualTo(ExitReason.TRAILING);
        // 진입은 index 25, 첫 닫힌 봉(25) 이후 래칫 -> 청산은 27(만약 Look-Ahead였다면 25 또는 26에 엉뚱한 가격)
        assertThat(rt.exitTime()).isEqualTo(T0.plus(Duration.ofHours(27)));

        // 예상 스탑 검증: index 25 마감 고가=1200, index 26 마감 고가=1210
        BigDecimal atr25 = IndicatorUtils.atr(candles.subList(0, 26), 14);
        BigDecimal stop25 = BigDecimal.valueOf(1200).subtract(atr25.multiply(new BigDecimal("3.0")));
        BigDecimal atr26 = IndicatorUtils.atr(candles.subList(0, 27), 14);
        BigDecimal stop26 = BigDecimal.valueOf(1210).subtract(atr26.multiply(new BigDecimal("3.0")));
        BigDecimal expectedStop = stop25.max(stop26);
        assertThat(rt.exitPrice().doubleValue())
                .isCloseTo(expectedStop.doubleValue() * 0.999, within(0.5));
    }

    @Test
    @DisplayName("3. 갭 하락 SL min(open, stop) & 갭 상승 TP max(open, tp) 체결 검증")
    void gapFillRulesForSlAndTp() {
        // 3-a) 갭 하락 SL: 진입가 ~1001, 초기 SL 5% = ~950.95. 다음 봉 open=900 -> raw=900
        List<Candle> cSl = new ArrayList<>(steadyBars(25, 1000.0));
        Instant sigSl = T0.plus(Duration.ofHours(21));
        cSl.add(bar(T0.plus(Duration.ofHours(25)), 1000, 1001, 999, 1000)); // 22: 진입 봉
        // steadyBars(25) 마지막은 24이므로 21에서 신호 -> 22 진입, 23 갭 하락
        cSl.set(21, bar(sigSl, 1000, 1001, 999, 1000));
        cSl.set(22, bar(T0.plus(Duration.ofHours(22)), 1000, 1001, 999, 1000));
        cSl.set(23, bar(T0.plus(Duration.ofHours(23)), 900, 910, 890, 905));

        ArmSpec b0Sl = new ArmSpec("B0_SL_FIRST", Track.TRACK_A, "SCRIPTED_TEST",
                true, 24, false, BigDecimal.ZERO, false, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);
        RunResult resSl = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", b0Sl, CostAxis.MAIN, cSl, null, T0, T0.plus(Duration.ofHours(26)),
                new ScriptedStrategy(20, Map.of(sigSl, StrategySignal.Action.BUY)));

        assertThat(resSl.trades().get(0).exitReason()).isEqualTo(ExitReason.SL);
        assertThat(resSl.trades().get(0).exitPrice().doubleValue())
                .isCloseTo(900.0 * 0.999, within(1e-4));

        // 3-b) 갭 상승 TP: 진입가 ~1001, 고정 TP 8% = ~1081.08. 다음 봉 open=1150 -> raw=1150
        List<Candle> cTp = new ArrayList<>(steadyBars(26, 1000.0));
        Instant sigTp = T0.plus(Duration.ofHours(21));
        cTp.set(21, bar(sigTp, 1000, 1001, 999, 1000));
        cTp.set(22, bar(T0.plus(Duration.ofHours(22)), 1000, 1001, 999, 1000));
        cTp.set(23, bar(T0.plus(Duration.ofHours(23)), 1150, 1160, 1140, 1155));

        RunResult resTp = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", b0Sl, CostAxis.MAIN, cTp, null, T0, T0.plus(Duration.ofHours(26)),
                new ScriptedStrategy(20, Map.of(sigTp, StrategySignal.Action.BUY)));

        assertThat(resTp.trades().get(0).exitReason()).isEqualTo(ExitReason.TP);
        assertThat(resTp.trades().get(0).exitPrice().doubleValue())
                .isCloseTo(1150.0 * 0.999, within(1e-4));
    }

    @Test
    @DisplayName("4. 동시 터치 봉: B0_SL_FIRST vs B0_TP_FIRST 분기 및 ambiguousCount 집계")
    void simultaneousTouchModesAndAmbiguousCount() {
        List<Candle> candles = new ArrayList<>(steadyBars(26, 1000.0));
        Instant sig = T0.plus(Duration.ofHours(21));
        candles.set(21, bar(sig, 1000, 1001, 999, 1000));
        candles.set(22, bar(T0.plus(Duration.ofHours(22)), 1000, 1001, 999, 1000));
        // 23:00Z 봉에서 저가 900(SL 5% 터치) & 고가 1120(TP 8% 터치) 동시 발생
        candles.set(23, bar(T0.plus(Duration.ofHours(23)), 1000, 1120, 900, 1000));

        ArmSpec slFirst = new ArmSpec("B0_SL_FIRST", Track.TRACK_A, "SCRIPTED_TEST",
                true, 24, false, BigDecimal.ZERO, false, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);
        ArmSpec tpFirst = new ArmSpec("B0_TP_FIRST", Track.TRACK_A, "SCRIPTED_TEST",
                true, 24, false, BigDecimal.ZERO, false, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.TP_FIRST);

        RunResult rSl = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", slFirst, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(26)),
                new ScriptedStrategy(20, Map.of(sig, StrategySignal.Action.BUY)));
        RunResult rTp = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", tpFirst, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(26)),
                new ScriptedStrategy(20, Map.of(sig, StrategySignal.Action.BUY)));

        assertThat(rSl.ambiguousCount()).isEqualTo(1);
        assertThat(rTp.ambiguousCount()).isEqualTo(1);
        assertThat(rSl.trades().get(0).exitReason()).isEqualTo(ExitReason.SL);
        assertThat(rTp.trades().get(0).exitReason()).isEqualTo(ExitReason.TP);
        assertThat(rTp.finalEquity()).isGreaterThan(rSl.finalEquity());
    }

    @Test
    @DisplayName("5. TIME_STOP: 결측 봉이 있어도 실제 경과 시각 24h 기준으로 판정")
    void timeStopUsesElapsedDurationNotBarCount() {
        List<Candle> candles = new ArrayList<>();
        for (int i = 0; i <= 21; i++) {
            candles.add(bar(T0.plus(Duration.ofHours(i)), 1000, 1001, 999, 1000));
        }
        // index 21(21:00) BUY -> index 22(22:00) 진입
        // 이후 23시간 뒤(+23h) 봉 1개 -> 미청산, +24h 봉 1개 -> TIME_STOP 청산
        Instant sig = T0.plus(Duration.ofHours(21));
        Instant entryTime = T0.plus(Duration.ofHours(22));
        candles.add(bar(entryTime, 1000, 1001, 999, 1000));
        candles.add(bar(entryTime.plus(Duration.ofHours(23)), 1000, 1001, 999, 1000));
        candles.add(bar(entryTime.plus(Duration.ofHours(24)), 1000, 1001, 999, 1000));
        candles.add(bar(entryTime.plus(Duration.ofHours(25)), 1000, 1001, 999, 1000));

        ArmSpec b0 = new ArmSpec("B0_SL_FIRST", Track.TRACK_A, "SCRIPTED_TEST",
                true, 24, false, BigDecimal.ZERO, false, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);
        RunResult res = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", b0, CostAxis.MAIN, candles, null, T0, entryTime.plus(Duration.ofHours(26)),
                new ScriptedStrategy(20, Map.of(sig, StrategySignal.Action.BUY)));

        assertThat(res.roundTrips()).isEqualTo(1);
        assertThat(res.trades().get(0).exitReason()).isEqualTo(ExitReason.TIME_STOP);
        assertThat(res.trades().get(0).exitTime()).isEqualTo(entryTime.plus(Duration.ofHours(24)));
    }

    @Test
    @DisplayName("6. SignalExitGate: 180분 미만·데드밴드(-0.30~+0.30%) 차단 및 이월 미저장 + Track B 게이트 OFF 비교")
    void signalExitGateBlockingAndTrackBComparison() {
        List<Candle> candles = new ArrayList<>(steadyBars(35, 1000.0));
        Instant buySig = T0.plus(Duration.ofHours(20));       // 21:00 진입 (~1001)
        Instant sellTooSoon = T0.plus(Duration.ofHours(22));  // 23:00 (held=120m < 180m) -> 차단
        Instant sellDeadband = T0.plus(Duration.ofHours(25)); // 02:00 (held=300m, close=1001 -> pnl≈0% 데드밴드) -> 차단
        Instant sellAllowed = T0.plus(Duration.ofHours(27));  // 04:00 (close=1020 -> +1.9% 허용)

        candles.set(20, bar(buySig, 1000, 1001, 999, 1000));
        candles.set(21, bar(T0.plus(Duration.ofHours(21)), 1000, 1001, 999, 1000));
        candles.set(22, bar(sellTooSoon, 1000, 1005, 995, 1005));
        candles.set(25, bar(sellDeadband, 1000, 1002, 998, 1001));
        candles.set(27, bar(sellAllowed, 1015, 1022, 1014, 1020));
        candles.set(28, bar(T0.plus(Duration.ofHours(28)), 1021, 1025, 1018, 1020));

        Strategy strat = new ScriptedStrategy(20, Map.of(
                buySig, StrategySignal.Action.BUY,
                sellTooSoon, StrategySignal.Action.SELL,
                sellDeadband, StrategySignal.Action.SELL,
                sellAllowed, StrategySignal.Action.SELL
        ));

        ArmSpec gateOn = new ArmSpec("A2", Track.TRACK_A, "SCRIPTED_TEST",
                false, 0, false, BigDecimal.ZERO, true, true, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);
        ArmSpec gateOff = new ArmSpec("A1_L", Track.TRACK_B, "SCRIPTED_TEST",
                false, 0, false, BigDecimal.ZERO, true, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);

        RunResult rOn = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", gateOn, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(35)), strat);
        RunResult rOff = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", gateOff, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(35)), strat);

        // 게이트 ON은 최소보유(1건) + 본전데드밴드(1건) 총 2회 차단 후 28:00에 체결
        assertThat(rOn.signalExitBlockedCount()).isEqualTo(2);
        assertThat(rOn.signalExitBlockedMinHoldCount()).isEqualTo(1);
        assertThat(rOn.signalExitBlockedBreakevenCount()).isEqualTo(1);
        assertThat(rOn.trades().get(0).exitTime()).isEqualTo(T0.plus(Duration.ofHours(28)));
        assertThat(rOn.trades().get(0).exitReason()).isEqualTo(ExitReason.STRATEGY_SELL);

        // 게이트 OFF는 첫 SELL 다음 봉(23:00)에 즉시 청산
        assertThat(rOff.signalExitBlockedCount()).isZero();
        assertThat(rOff.trades().get(0).exitTime()).isEqualTo(T0.plus(Duration.ofHours(23)));
    }

    @Test
    @DisplayName("7. 비용 2축(0.30% vs 0.50%) 독립 재실행 차이 및 CandleJsonGzLoader 라운드트립")
    void costAxesAndGzLoaderRoundTrip(@TempDir Path tmpDir) throws Exception {
        Path gz = tmpDir.resolve("KRW-TEST.json.gz");
        try (BufferedWriter bw = new BufferedWriter(
                new OutputStreamWriter(new GZIPOutputStream(Files.newOutputStream(gz)), StandardCharsets.UTF_8))) {
            bw.write("{\n");
            bw.write("  \"market\": \"KRW-TEST\",\n");
            bw.write("  \"panel\": \"G\",\n");
            bw.write("  \"status\": \"OK\",\n");
            bw.write("  \"candles\": [\n");
            bw.write("    {\"t\":\"2026-01-01T00:00:00Z\",\"o\":\"100\",\"h\":\"105\",\"l\":\"95\",\"c\":\"102\",\"v\":\"10\"},\n");
            bw.write("    {\"t\":\"2026-01-01T01:00:00Z\",\"o\":\"102\",\"h\":\"106\",\"l\":\"100\",\"c\":\"104\",\"v\":\"12\"}\n");
            bw.write("  ]\n");
            bw.write("}\n");
        }
        MarketDataset ds = CandleJsonGzLoader.loadMarketGz(gz);
        assertThat(ds.market()).isEqualTo("KRW-TEST");
        assertThat(ds.panel()).isEqualTo("G");
        assertThat(ds.status()).isEqualTo("OK");
        assertThat(ds.candles()).hasSize(2);
        assertThat(ds.candles().get(1).getClose()).isEqualByComparingTo("104");

        // 비용 2축 차이 검증
        List<Candle> candles = steadyBars(30, 1000.0);
        Instant sig = T0.plus(Duration.ofHours(21));
        Strategy strat = new ScriptedStrategy(20, Map.of(sig, StrategySignal.Action.BUY));
        ArmSpec arm = ExitStudyArm.TRACK_A_ARMS.get(2); // A1

        RunResult mainRes = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", arm, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(30)), strat);
        RunResult stressRes = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", arm, CostAxis.STRESS, candles, null, T0, T0.plus(Duration.ofHours(30)), strat);

        assertThat(mainRes.finalEquity()).isGreaterThan(stressRes.finalEquity());

        // 실제 frozen roster 파싱 가능 여부 (존재 시)
        Path frozenRoster = Path.of("..", "scripts", "exit_study", "frozen", "roster_freeze.json");
        if (Files.exists(frozenRoster)) {
            FrozenRoster roster = CandleJsonGzLoader.loadRoster(frozenRoster);
            assertThat(roster.panelGDev()).isNotEmpty();
            assertThat(roster.panelGHoldout()).hasSizeGreaterThanOrEqualTo(roster.panelGDev().size());
        }
    }

    @Test
    @DisplayName("8. 실제 CMI_V2 및 DAILY_SMA20 전략·게이트 통합 스모크 테스트")
    void realStrategiesIntegrationSmokeTest() {
        List<Candle> trendCandles = new ArrayList<>();
        double price = 10000.0;
        for (int i = 0; i < 650; i++) {
            double open = price;
            // 300봉까지 완만 상승, 이후 하락으로 추세 전환 유도
            double delta = (i < 480) ? 15.0 : -35.0;
            price = Math.max(1000.0, price + delta);
            trendCandles.add(bar(T0.plus(Duration.ofHours(i)), open, Math.max(open, price) + 12.0,
                    Math.min(open, price) - 12.0, price));
        }

        ExitStudyEngine engine = new ExitStudyEngine();
        Instant start = T0.plus(Duration.ofHours(500));
        Instant end = T0.plus(Duration.ofHours(650));

        RunResult cmiRes = engine.run(
                "KRW-BTC", ExitStudyArm.TRACK_A_ARMS.get(2), CostAxis.MAIN,
                trendCandles, trendCandles, start, end);
        assertThat(cmiRes.evaluatedBars()).isEqualTo(149);
        assertThat(cmiRes.warmupBars()).isEqualTo(500);

        RunResult smaRes = engine.run(
                "KRW-BTC", ExitStudyArm.TRACK_B_ARMS.get(0), CostAxis.MAIN,
                trendCandles, trendCandles, start, end);
        assertThat(smaRes.evaluatedBars()).isEqualTo(149);
        assertThat(DailySmaTrendStrategy.NAME).isEqualTo("DAILY_SMA20");
    }

    @Test
    @DisplayName("9. BtcMarketGuard Look-Ahead 차단 및 dailyEquity 날짜 오름차순 검증")
    void btcMarketGuardNoLookAheadAndDailyEquityOrder() {
        List<Candle> altCandles = new ArrayList<>(steadyBars(30, 1000.0));
        List<Candle> btcCandles = new ArrayList<>(steadyBars(30, 50000.0));

        // 21:00Z 종가에서 ALT BUY 신호 발생, 22:00Z 시가 진입 예정.
        // BTC는 21:00Z까지는 정상(50000), 22:00Z 봉(아직 미종료)에서 -3% 급락 -> 21:00Z 종가 시점엔 매수 허용되어야 함!
        // 반대로 24:00Z 종가에서 ALT 두번째 BUY 신호 발생 전, 24:00Z BTC가 이미 -3% 급락 마감 -> 두번째 매수는 차단되어야 함!
        Instant sig1 = T0.plus(Duration.ofHours(21));
        Instant bar22 = T0.plus(Duration.ofHours(22));
        Instant sig2 = T0.plus(Duration.ofHours(25));

        btcCandles.set(22, bar(bar22, 50000, 50050, 48000, 48200)); // 22:00Z(진입 봉)에서 BTC 급락
        btcCandles.set(25, bar(sig2, 50000, 50050, 48000, 48200));  // 25:00Z(두번째 신호 마감 봉) BTC 급락

        Strategy strat = new ScriptedStrategy(20, Map.of(
                sig1, StrategySignal.Action.BUY,
                T0.plus(Duration.ofHours(23)), StrategySignal.Action.SELL,
                sig2, StrategySignal.Action.BUY
        ));
        ArmSpec arm = new ArmSpec("A1_L", Track.TRACK_B, "SCRIPTED_TEST",
                false, 0, false, BigDecimal.ZERO, true, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);

        RunResult res = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", arm, CostAxis.MAIN, altCandles, btcCandles,
                T0, T0.plus(Duration.ofHours(30)), strat);

        // 첫 매수(22:00Z)는 허용(그 순간 BTC 22:00Z 봉은 미종료), 두번째 매수(26:00Z)는 25:00Z BTC 급락으로 차단 -> 총 1회 진입
        assertThat(res.entries()).isEqualTo(1);
        assertThat(res.trades().get(0).entryTime()).isEqualTo(bar22);
        // dailyEquity 날짜 오름차순 검증
        List<java.time.LocalDate> dates = new ArrayList<>(res.dailyEquity().keySet());
        assertThat(dates).isSorted();
        assertThat(dates).containsExactly(
                java.time.LocalDate.of(2026, 1, 1),
                java.time.LocalDate.of(2026, 1, 2));
    }

    @Test
    @DisplayName("10. 순차 실행과 ExecutorService 병렬 실행 결과의 비트 단위 동등성 검증")
    void parallelExecutionMatchesSequentialBitForBit() throws Exception {
        List<Candle> candles = new ArrayList<>();
        double price = 10000.0;
        for (int i = 0; i < 660; i++) {
            double open = price;
            double delta = (i % 90 < 55) ? 28.0 : -34.0;
            price = Math.max(1500.0, price + delta);
            candles.add(bar(T0.plus(Duration.ofHours(i)), open, Math.max(open, price) + 18.0,
                    Math.min(open, price) - 18.0, price));
        }

        Instant start = T0.plus(Duration.ofHours(500));
        Instant end = T0.plus(Duration.ofHours(660));
        CompositePresets.ensureRegistered();

        List<RunResult> sequential = new ArrayList<>();
        for (ArmSpec arm : ExitStudyArm.TRACK_A_ARMS) {
            sequential.add(new ExitStudyEngine().run(
                    "KRW-ETH", arm, CostAxis.MAIN, candles, candles, start, end));
        }

        ExecutorService pool = Executors.newFixedThreadPool(4);
        List<RunResult> parallel = new ArrayList<>();
        try {
            List<Future<RunResult>> futures = new ArrayList<>();
            for (ArmSpec arm : ExitStudyArm.TRACK_A_ARMS) {
                futures.add(pool.submit(() -> new ExitStudyEngine().run(
                        "KRW-ETH", arm, CostAxis.MAIN, candles, candles, start, end)));
            }
            for (Future<RunResult> f : futures) {
                parallel.add(f.get());
            }
        } finally {
            pool.shutdownNow();
        }

        assertThat(parallel).hasSize(sequential.size());
        for (int i = 0; i < sequential.size(); i++) {
            RunResult s = sequential.get(i);
            RunResult p = parallel.get(i);
            assertThat(p.finalEquity()).isEqualByComparingTo(s.finalEquity());
            assertThat(p.roundTrips()).isEqualTo(s.roundTrips());
            assertThat(p.ambiguousCount()).isEqualTo(s.ambiguousCount());
            assertThat(p.trades()).isEqualTo(s.trades());
            assertThat(p.dailyEquity()).isEqualTo(s.dailyEquity());
        }
    }

    @Test
    @DisplayName("11. 전략 SELL 시가 우선 체결(B2/M11): 봉 i SELL은 봉 i+1 장중 SL/TP보다 먼저 시가에 체결된다")
    void strategySellAtNextOpenPrecedesIntraBarSlTp() {
        List<Candle> candles = new ArrayList<>(steadyBars(30, 1000.0));
        Instant buySig = T0.plus(Duration.ofHours(20));   // 21:00 시가 1000 진입
        Instant sellSig = T0.plus(Duration.ofHours(24));  // 25:00 시가 1020에 SELL 체결 기대
        Instant sellBar = T0.plus(Duration.ofHours(25));  // 시가 1020이지만 장중 1120(TP) & 900(SL) 모두 터치

        candles.set(20, bar(buySig, 1000, 1001, 999, 1000));
        candles.set(21, bar(T0.plus(Duration.ofHours(21)), 1000, 1002, 998, 1000));
        candles.set(24, bar(sellSig, 1018, 1022, 1015, 1020));
        candles.set(25, bar(sellBar, 1020, 1120, 900, 1010));

        Strategy strat = new ScriptedStrategy(20, Map.of(
                buySig, StrategySignal.Action.BUY,
                sellSig, StrategySignal.Action.SELL
        ));

        ArmSpec sellWithTpSl = new ArmSpec("B0_L_TP_FIRST", Track.TRACK_B, "SCRIPTED_TEST",
                true, 0, false, BigDecimal.ZERO, true, false, new BigDecimal("5.0"),
                SimultaneousTouchMode.TP_FIRST);

        RunResult res = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", sellWithTpSl, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(30)), strat);

        assertThat(res.roundTrips()).isEqualTo(1);
        assertThat(res.trades().get(0).exitReason()).isEqualTo(ExitReason.STRATEGY_SELL);
        assertThat(res.trades().get(0).exitTime()).isEqualTo(sellBar);
        // 1020 * (1 - 0.001) = 1018.98
        assertThat(res.trades().get(0).exitPrice()).isEqualByComparingTo("1018.98000000");
        assertThat(res.ambiguousCount()).isZero();
    }

    @Test
    @DisplayName("12. DAILY_EXPANSION_ARMS 5팔(B0_L SL/TP, A1_D, A3_D, A2_D) 2×2 분해 사양 검증")
    void dailyExpansionArmSpecsMatchPrereg() {
        List<ArmSpec> arms = ExitStudyArm.DAILY_EXPANSION_ARMS;
        assertThat(arms).extracting(ArmSpec::armId)
                .containsExactly("B0_L_SL_FIRST", "B0_L_TP_FIRST", "A1_D", "A3_D", "A2_D");
        assertThat(arms).allMatch(a -> "DAILY_SMA20".equals(a.strategyName()) && a.strategySellEnabled() && a.maxHoldHours() == 0);

        ArmSpec a1 = arms.get(2); // TP 해제만
        assertThat(a1.fixedTpEnabled()).isFalse();
        assertThat(a1.fixedStopLossPct()).isNull();
        assertThat(a1.signalExitGateEnabled()).isTrue();

        ArmSpec a3 = arms.get(3); // TP 해제 + SL 5% 고정 + 게이트 ON
        assertThat(a3.fixedTpEnabled()).isFalse();
        assertThat(a3.fixedStopLossPct()).isEqualByComparingTo("5.0");
        assertThat(a3.signalExitGateEnabled()).isTrue();

        ArmSpec a2 = arms.get(4); // TP 해제 + SL 5% 고정 + 게이트 OFF
        assertThat(a2.fixedTpEnabled()).isFalse();
        assertThat(a2.fixedStopLossPct()).isEqualByComparingTo("5.0");
        assertThat(a2.signalExitGateEnabled()).isFalse();
    }

    @Test
    @DisplayName("13. SignalExitGate 차단 후 장중 SL/TP 폴백: SELL이 게이트에 막히면 봉 i+1 장중 SL이 정상 체결된다")
    void blockedStrategySellFallsThroughToIntraBarStopLoss() {
        List<Candle> candles = new ArrayList<>(steadyBars(30, 1000.0));
        Instant buySig = T0.plus(Duration.ofHours(20));   // 21:00 시가 1000 진입 (~1001)
        Instant sellSig = T0.plus(Duration.ofHours(22));  // 23:00 -> held=120m < 180m (MIN_HOLD 차단)
        Instant nextBar = T0.plus(Duration.ofHours(23));  // 시가 1000, 장중 920까지 하락(5% SL 터치)

        candles.set(20, bar(buySig, 1000, 1001, 999, 1000));
        candles.set(21, bar(T0.plus(Duration.ofHours(21)), 1000, 1002, 998, 1000));
        candles.set(22, bar(sellSig, 1000, 1002, 998, 1000));
        candles.set(23, bar(nextBar, 1000, 1002, 920, 940));

        Strategy strat = new ScriptedStrategy(20, Map.of(
                buySig, StrategySignal.Action.BUY,
                sellSig, StrategySignal.Action.SELL
        ));

        ArmSpec gateOnArm = new ArmSpec("A3_D", Track.TRACK_B, "SCRIPTED_TEST",
                false, 0, false, BigDecimal.ZERO, true, true, new BigDecimal("5.0"),
                SimultaneousTouchMode.SL_FIRST);

        RunResult res = new ExitStudyEngine().runWithStrategy(
                "KRW-TEST", gateOnArm, CostAxis.MAIN, candles, null, T0, T0.plus(Duration.ofHours(30)), strat);

        assertThat(res.signalExitBlockedCount()).isEqualTo(1);
        assertThat(res.signalExitBlockedMinHoldCount()).isEqualTo(1);
        assertThat(res.roundTrips()).isEqualTo(1);
        assertThat(res.trades().get(0).exitReason()).isEqualTo(ExitReason.SL);
        assertThat(res.trades().get(0).exitTime()).isEqualTo(nextBar);
    }
}
