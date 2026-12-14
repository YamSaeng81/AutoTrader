package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.core.backtest.BacktestConfig;
import com.cryptoautotrader.core.backtest.BacktestEngine;
import com.cryptoautotrader.core.backtest.BacktestResult;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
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
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * {@link EntryFilterProfile} · {@link EntryFilterGate} · {@link BacktestEngine} 옵트인 진입 필터 계약 테스트.
 *
 * <p>경계값(BTC 479 vs 480봉, F2 24h 시각 결측·정확한 임계값, F3 신호 봉 제외 20봉 평균),
 * M15+H1 Look-ahead Zero 정렬, 그리고 {@code profile == null} 시 기존 v6 100% 바이트 동일성을 검증한다.</p>
 */
class EntryFilterGateTest {

    private static List<Candle> constantCandles(int count, Instant start, long stepMinutes,
                                                double price, double volume) {
        List<Candle> list = new ArrayList<>(count);
        BigDecimal p = BigDecimal.valueOf(price);
        BigDecimal v = BigDecimal.valueOf(volume);
        for (int i = 0; i < count; i++) {
            list.add(Candle.builder()
                    .time(start.plus(i * stepMinutes, ChronoUnit.MINUTES))
                    .open(p).high(p).low(p).close(p).volume(v)
                    .build());
        }
        return list;
    }

    @Test
    @DisplayName("F1 경계값: BTC H1 닫힌 봉 479개는 판정 불가 차단, 480개에서 480H/168H 둘 다 아래일 때만 차단")
    void f1_btcMacroBoundariesAndBearOnlyBlock() {
        EntryFilterProfile f1 = new EntryFilterProfile(true, null, null);
        Instant t0 = Instant.parse("2025-01-01T00:00:00Z");

        // 479봉 -> 판정 불가(fail-closed 차단)
        List<Candle> shortBtc = constantCandles(479, t0, 60, 100_000, 10);
        Instant decisionAt480 = t0.plus(480, ChronoUnit.HOURS).plus(5, ChronoUnit.MINUTES);
        EntryFilterGate.Result r479 = EntryFilterGate.check(f1, List.of(), shortBtc, decisionAt480);
        assertThat(r479.allowed()).isFalse();
        assertThat(r479.reason()).contains("판정 불가");

        // 480봉, 마지막 봉이 480H SMA & 168H SMA 둘 다 아래 -> 차단
        List<Candle> bearBtc = constantCandles(480, t0, 60, 100_000, 10);
        bearBtc.set(479, Candle.builder()
                .time(t0.plus(479, ChronoUnit.HOURS))
                .open(BigDecimal.valueOf(95_000)).high(BigDecimal.valueOf(95_000))
                .low(BigDecimal.valueOf(95_000)).close(BigDecimal.valueOf(95_000))
                .volume(BigDecimal.TEN).build());
        assertThat(EntryFilterGate.check(f1, List.of(), bearBtc, decisionAt480).allowed()).isFalse();

        // 480봉, 마지막 봉이 480H SMA 아래지만 168H SMA 위(BOUNCE) -> 통과
        List<Candle> bounceBtc = new ArrayList<>(480);
        for (int i = 0; i < 480; i++) {
            double p = i < 312 ? 120_000 : (i < 479 ? 90_000 : 95_000);
            BigDecimal bd = BigDecimal.valueOf(p);
            bounceBtc.add(Candle.builder()
                    .time(t0.plus(i, ChronoUnit.HOURS))
                    .open(bd).high(bd).low(bd).close(bd).volume(BigDecimal.TEN).build());
        }
        assertThat(EntryFilterGate.check(f1, List.of(), bounceBtc, decisionAt480).allowed()).isTrue();

        // 최신성(staleness) 경계: 마지막 BTC 봉은 t0+479h (마감 t0+480h)
        // - decisionTime = t0+481h+01m (GRACE 2분 이내 -> latestClosedStart = t0+479h) -> 통과
        assertThat(EntryFilterGate.check(f1, List.of(), bounceBtc,
                t0.plus(481, ChronoUnit.HOURS).plus(1, ChronoUnit.MINUTES)).allowed()).isTrue();
        // - decisionTime = t0+481h+03m (GRACE 초과 -> latestClosedStart = t0+480h > t0+479h) -> 지연 차단
        EntryFilterGate.Result staleRes = EntryFilterGate.check(f1, List.of(), bounceBtc,
                t0.plus(481, ChronoUnit.HOURS).plus(3, ChronoUnit.MINUTES));
        assertThat(staleRes.allowed()).isFalse();
        assertThat(staleRes.reason()).contains("최신 완료 봉 지연");
    }

    @Test
    @DisplayName("F2 경계값: 시각 기준 24h 전 봉 정확 매칭, +3.0% 통과 / +2.99% 차단 / 결측 시 판정 불가 차단")
    void f2_coinRet24hExactTimeAndThreshold() {
        EntryFilterProfile f2 = new EntryFilterProfile(false, new BigDecimal("3.0"), null);
        Instant t0 = Instant.parse("2025-02-01T00:00:00Z");

        // 정확히 +3.0% (100 -> 103) -> 통과
        List<Candle> exact3 = constantCandles(25, t0, 60, 100, 10);
        exact3.set(24, Candle.builder().time(t0.plus(24, ChronoUnit.HOURS))
                .open(BigDecimal.valueOf(103)).high(BigDecimal.valueOf(103))
                .low(BigDecimal.valueOf(103)).close(BigDecimal.valueOf(103))
                .volume(BigDecimal.TEN).build());
        assertThat(EntryFilterGate.check(f2, exact3, null, null).allowed()).isTrue();

        // +2.99% -> 차단
        List<Candle> below3 = new ArrayList<>(exact3);
        below3.set(24, Candle.builder().time(t0.plus(24, ChronoUnit.HOURS))
                .open(BigDecimal.valueOf(102.99)).high(BigDecimal.valueOf(102.99))
                .low(BigDecimal.valueOf(102.99)).close(BigDecimal.valueOf(102.99))
                .volume(BigDecimal.TEN).build());
        assertThat(EntryFilterGate.check(f2, below3, null, null).allowed()).isFalse();

        // 24시간 전 봉 결측 -> 판정 불가 차단
        List<Candle> missing24h = new ArrayList<>(exact3);
        missing24h.remove(0);
        EntryFilterGate.Result rMissing = EntryFilterGate.check(f2, missing24h, null, null);
        assertThat(rMissing.allowed()).isFalse();
        assertThat(rMissing.reason()).contains("결측");
    }

    @Test
    @DisplayName("F3 경계값: 신호 봉을 제외한 직전 20봉 평균 거래량 대비 3.0x 통과 / 2.99x 차단")
    void f3_volumeRatioExcludesSignalBar() {
        EntryFilterProfile f3 = new EntryFilterProfile(false, null, new BigDecimal("3.0"));
        Instant t0 = Instant.parse("2025-03-01T00:00:00Z");

        // 직전 20봉 거래량=10, 신호 봉(21번째) 거래량=30 -> 정확히 3.0x 통과
        // (신호 봉을 평균에 포함했다면 평균=(200+30)/21=10.95 -> 30/10.95=2.74x로 잘못 차단됐을 것)
        List<Candle> candles = constantCandles(21, t0, 60, 100, 10);
        candles.set(20, Candle.builder().time(t0.plus(20, ChronoUnit.HOURS))
                .open(BigDecimal.valueOf(100)).high(BigDecimal.valueOf(100))
                .low(BigDecimal.valueOf(100)).close(BigDecimal.valueOf(100))
                .volume(BigDecimal.valueOf(30)).build());
        assertThat(EntryFilterGate.check(f3, candles, null, null).allowed()).isTrue();

        // 29.9 -> 2.99x 차단
        candles.set(20, Candle.builder().time(t0.plus(20, ChronoUnit.HOURS))
                .open(BigDecimal.valueOf(100)).high(BigDecimal.valueOf(100))
                .low(BigDecimal.valueOf(100)).close(BigDecimal.valueOf(100))
                .volume(BigDecimal.valueOf(29.9)).build());
        assertThat(EntryFilterGate.check(f3, candles, null, null).allowed()).isFalse();
    }

    @Test
    @DisplayName("EntryFilterProfile 검증: 범위 이탈 시 예외, fromMap은 단일 파서로 동작하며 꺼짐은 null 정규화")
    void profileValidationAndSingleParser() {
        assertThat(EntryFilterProfile.fromMap(null)).isNull();
        assertThat(EntryFilterProfile.fromMap(Map.of())).isNull();
        assertThat(EntryFilterProfile.normalize(new EntryFilterProfile(false, null, null))).isNull();

        EntryFilterProfile parsed = EntryFilterProfile.fromMap(Map.of(
                EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true,
                EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, "3.0",
                EntryFilterProfile.KEY_MIN_VOLUME_RATIO_20, "3.0"
        ));
        assertThat(parsed).isNotNull();
        assertThat(parsed.blockBtcBearMacro()).isTrue();
        assertThat(parsed.minCoinRet24hPct()).isEqualByComparingTo("3.0");
        assertThat(parsed.minVolumeRatio20()).isEqualByComparingTo("3.0");

        assertThatThrownBy(() -> new EntryFilterProfile(false, new BigDecimal("-1.0"), null))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new EntryFilterProfile(false, null, new BigDecimal("0.5")))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    @DisplayName("BacktestEngine: profile==null은 기존 v6 결과와 바이트 동일, M15+H1 정렬 시 미래 H1 봉 미참조")
    void backtestEngineNullParityAndM15H1LookAheadZero() {
        String stratName = "TEST_ENTRY_FILTER_ALWAYS_BUY";
        StrategyRegistry.register(new Strategy() {
            @Override public String getName() { return stratName; }
            @Override public int getMinimumCandleCount() { return 5; }
            @Override
            public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
                return candles.size() == 6 ? StrategySignal.buy(BigDecimal.ONE, "테스트 매수") : StrategySignal.hold("대기");
            }
        });
        try {
            Instant t0 = Instant.parse("2025-04-01T00:00:00Z");
            // M15 코인 10봉 (00:00 ~ 02:15), 6번째 봉(01:15) 신호 -> 체결 시각 01:30
            List<Candle> m15 = constantCandles(10, t0, 15, 100_000, 10);

            // BTC H1: 480봉 중 마지막 480번째 봉이 01:00 시작(02:00 마감 — 체결 시각 01:30 시점에는 아직 미마감!)
            // 01:00 이전까지는 479봉만 닫혀 있으므로 Look-ahead Zero라면 F1은 479봉 -> 판정 불가 차단이어야 한다.
            List<Candle> btcH1 = constantCandles(480, t0.minus(478, ChronoUnit.HOURS), 60, 100_000, 10);
            // 마지막 봉 시각 확인: t0 + 1h = 01:00 (02:00에 마감되므로 01:30 체결 시 미포함)
            assertThat(btcH1.get(479).getTime()).isEqualTo(t0.plus(1, ChronoUnit.HOURS));

            BacktestEngine engine = new BacktestEngine();
            BacktestConfig baseCfg = BacktestConfig.builder()
                    .strategyName(stratName)
                    .coinPair("KRW-ETH")
                    .timeframe("M15")
                    .initialCapital(new BigDecimal("10000000"))
                    .slippagePct(new BigDecimal("0.1"))
                    .feePct(new BigDecimal("0.05"))
                    .blackSwanGateEnabled(false)
                    .build();

            BacktestResult baseline = engine.run(baseCfg, m15);
            BacktestResult withNullFilter = engine.run(BacktestConfig.builder()
                    .strategyName(stratName)
                    .coinPair("KRW-ETH")
                    .timeframe("M15")
                    .initialCapital(new BigDecimal("10000000"))
                    .slippagePct(new BigDecimal("0.1"))
                    .feePct(new BigDecimal("0.05"))
                    .blackSwanGateEnabled(false)
                    .entryFilterProfile(null)
                    .build(), m15);

            assertThat(withNullFilter.getTrades()).hasSize(baseline.getTrades().size());
            assertThat(withNullFilter.getMetrics().getTotalReturnPct())
                    .isEqualByComparingTo(baseline.getMetrics().getTotalReturnPct());

            // F1 활성 + 01:00 시작(02:00 마감) H1 봉이 480번째인 경우: 01:30 체결에서는 479봉만 닫힘 -> 차단(거래 0건)
            BacktestResult withF1Blocked = engine.run(BacktestConfig.builder()
                    .strategyName(stratName)
                    .coinPair("KRW-ETH")
                    .timeframe("M15")
                    .initialCapital(new BigDecimal("10000000"))
                    .slippagePct(new BigDecimal("0.1"))
                    .feePct(new BigDecimal("0.05"))
                    .blackSwanGateEnabled(false)
                    .entryFilterProfile(new EntryFilterProfile(true, null, null))
                    .entryFilterBtcH1Candles(btcH1)
                    .build(), m15);
            assertThat(withF1Blocked.getTrades()).isEmpty();
        } finally {
            StrategyRegistry.unregister(stratName);
        }
    }
}
