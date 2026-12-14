package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.core.backtest.BacktestConfig;
import com.cryptoautotrader.core.backtest.BacktestEngine;
import com.cryptoautotrader.core.backtest.BacktestResult;
import com.cryptoautotrader.core.model.OrderSide;
import com.cryptoautotrader.core.model.TradeRecord;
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
import java.util.Random;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 옵트인 이익 구간 전용 트레일링 손절(SL) 불변식(I1~I7) 및 2026-09-08 재발 방지 테스트.
 */
class ProfitTrailingProfileTest {

    private final ExitRuleChecker checker = new ExitRuleChecker(ExitRuleConfig.defaults());

    @Test
    @DisplayName("I4: 파라미터 범위 및 act >= dist + buf 교차 불변식 검증")
    void parameterValidationInvariantI4() {
        // 정상 프리셋
        ProfitTrailingProfile conservative = ProfitTrailingProfile.tryCreate(
                new BigDecimal("2.5"), new BigDecimal("1.5"), new BigDecimal("0.5"));
        assertThat(conservative).isNotNull();
        assertThat(ProfitTrailingProfile.fromMap(conservative.toMap())).isEqualTo(conservative);

        // dist < 1.0% (0.3% 등 휩쏘 폭 차단)
        assertThat(ProfitTrailingProfile.tryCreate(
                new BigDecimal("2.5"), new BigDecimal("0.3"), new BigDecimal("0.5"))).isNull();
        // buf < 0.3% (왕복 비용 미만 차단)
        assertThat(ProfitTrailingProfile.tryCreate(
                new BigDecimal("2.5"), new BigDecimal("1.5"), new BigDecimal("0.1"))).isNull();
        // act < dist + buf 교차 위반
        assertThat(ProfitTrailingProfile.tryCreate(
                new BigDecimal("1.8"), new BigDecimal("1.5"), new BigDecimal("0.5"))).isNull();
        // 직접 생성자도 동일하게 차단
        assertThatThrownBy(() -> new ProfitTrailingProfile(
                new BigDecimal("1.5"), new BigDecimal("1.5"), new BigDecimal("0.5")))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    @DisplayName("2026-09-08 재현: 진입가보다 1틱 낮은 가격 반복 입력에도 SL은 1원도 움직이지 않는다")
    void regression20260908LossTickNeverTightensSl() {
        ProfitTrailingProfile profile = new ProfitTrailingProfile(
                new BigDecimal("2.5"), new BigDecimal("1.5"), new BigDecimal("0.5"));
        BigDecimal base = new BigDecimal("100000000");
        BigDecimal initialSl = new BigDecimal("95000000");

        BigDecimal sl = initialSl;
        for (int i = 0; i < 100; i++) {
            BigDecimal oneTickBelow = base.subtract(BigDecimal.valueOf(1000L * (i + 1)));
            sl = checker.applyProfitTrailingSl(profile, oneTickBelow, base, sl);
            assertThat(sl).isSameAs(initialSl);
        }
        assertThat(ExitRuleChecker.isProfitTrailingExit(profile, sl, base)).isFalse();
    }

    @Test
    @DisplayName("I1~I3 무작위 가격 경로 5,000스텝: 활성화 전 불변 · 단방향 상향 · 본전+버퍼 이상")
    void fuzzInvariantsI1ToI3Over5000Steps() {
        ProfitTrailingProfile profile = new ProfitTrailingProfile(
                new BigDecimal("3.0"), new BigDecimal("2.0"), new BigDecimal("0.5"));
        BigDecimal base = new BigDecimal("100000");
        BigDecimal initialSl = new BigDecimal("95000");
        BigDecimal activationPrice = new BigDecimal("103000");
        BigDecimal breakevenFloor = new BigDecimal("100500");

        Random rng = new Random(20261214L);
        for (int trial = 0; trial < 50; trial++) {
            BigDecimal sl = initialSl;
            boolean everActivated = false;
            double price = 100000.0;
            for (int step = 0; step < 100; step++) {
                // -3% ~ +3.2% 랜덤 워크
                price = Math.max(50000.0, price * (1.0 + (rng.nextDouble() * 0.062 - 0.03)));
                BigDecimal high = BigDecimal.valueOf(price);
                BigDecimal prevSl = sl;
                sl = checker.applyProfitTrailingSl(profile, high, base, sl);

                // I2: 단방향 상향 (절대 내려가지 않음)
                assertThat(sl).isGreaterThanOrEqualTo(prevSl);

                if (high.compareTo(activationPrice) >= 0) {
                    everActivated = true;
                }
                if (!everActivated) {
                    // I1: 활성화 전에는 초기 SL 불변
                    assertThat(sl).isEqualByComparingTo(initialSl);
                } else {
                    // I3: 활성화 후에는 항상 본전+버퍼 이상
                    assertThat(sl).isGreaterThanOrEqualTo(breakevenFloor);
                    assertThat(ExitRuleChecker.isProfitTrailingExit(profile, sl, base)).isTrue();
                }
            }
        }
    }

    @Test
    @DisplayName("I7: profile==null이면 계산·반올림 없이 동일 인스턴스 반환 및 RulesetFingerprint 지문 불변")
    void nullProfileZeroImpactAndFingerprintUnchanged() {
        BigDecimal base = new BigDecimal("100000");
        BigDecimal sl = new BigDecimal("95000");
        BigDecimal result = checker.applyProfitTrailingSl(null, new BigDecimal("120000"), base, sl);
        assertThat(result).isSameAs(sl);

        RulesetFingerprint withoutCall = RulesetFingerprint.builder("BACKTEST")
                .putExitRules(ExitRuleConfig.defaults())
                .build();
        RulesetFingerprint withNull = RulesetFingerprint.builder("BACKTEST")
                .putExitRules(ExitRuleConfig.defaults())
                .putProfitTrailing(null)
                .build();
        RulesetFingerprint withProfile = RulesetFingerprint.builder("BACKTEST")
                .putExitRules(ExitRuleConfig.defaults())
                .putProfitTrailing(new ProfitTrailingProfile(
                        new BigDecimal("2.5"), new BigDecimal("1.5"), new BigDecimal("0.5")))
                .build();

        assertThat(withNull.toCanonicalString()).isEqualTo(withoutCall.toCanonicalString());
        assertThat(withNull.hash()).isEqualTo(withoutCall.hash());
        assertThat(withProfile.hash()).isNotEqualTo(withoutCall.hash());
        assertThat(withProfile.toCanonicalString()).contains("exit.profitTrailing.activationPct=2.5");
    }

    @Test
    @DisplayName("BacktestEngine: 고점 +4% 도달 후 되돌림 시 옵트인 트레일링 SL은 TRAILING_STOP으로 익절 확정")
    void backtestEngineProfitTrailingLocksGainOnPullback() {
        String stratName = "TEST_PROFIT_TRAIL_ONCE";
        StrategyRegistry.register(new Strategy() {
            @Override public String getName() { return stratName; }
            @Override public int getMinimumCandleCount() { return 10; }
            @Override
            public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
                if (candles.size() == 11) {
                    return StrategySignal.buy(BigDecimal.ONE, "테스트 진입");
                }
                return StrategySignal.hold("대기");
            }
        });
        try {
            Instant t0 = Instant.parse("2026-01-01T00:00:00Z");
            List<Candle> candles = new ArrayList<>();
            // 0..10: 횡보 100,000
            for (int i = 0; i <= 10; i++) {
                candles.add(candle(t0.plus(i, ChronoUnit.HOURS), 100000, 100200, 99800, 100000));
            }
            // 11: 진입 봉 (시가 100,000 체결, 고가 104,000 = +4%)
            candles.add(candle(t0.plus(11, ChronoUnit.HOURS), 100000, 104000, 99900, 103500));
            // 12: 되돌림 봉 (시가 103,500, 저가 101,000 → 트레일링 SL 104,000*0.985 = 102,440 터치!)
            candles.add(candle(t0.plus(12, ChronoUnit.HOURS), 103500, 103600, 101000, 101200));
            // 13..20: 하락 유지 (99,000)
            for (int i = 13; i <= 20; i++) {
                candles.add(candle(t0.plus(i, ChronoUnit.HOURS), 99500, 99800, 99000, 99200));
            }

            BacktestEngine engine = new BacktestEngine();
            BacktestConfig baseCfg = BacktestConfig.builder()
                    .strategyName(stratName)
                    .coinPair("KRW-BTC")
                    .timeframe("H1")
                    .startDate(t0)
                    .endDate(t0.plus(20, ChronoUnit.HOURS))
                    .maxHoldHours(24)
                    .blackSwanGateEnabled(false)
                    .strategySignalExitEnabled(false)
                    .build();
            BacktestConfig trailedCfg = BacktestConfig.builder()
                    .strategyName(stratName)
                    .coinPair("KRW-BTC")
                    .timeframe("H1")
                    .startDate(t0)
                    .endDate(t0.plus(20, ChronoUnit.HOURS))
                    .maxHoldHours(24)
                    .blackSwanGateEnabled(false)
                    .strategySignalExitEnabled(false)
                    .profitTrailingProfile(new ProfitTrailingProfile(
                            new BigDecimal("2.5"), new BigDecimal("1.5"), new BigDecimal("0.5")))
                    .build();

            BacktestResult baseResult = engine.run(baseCfg, candles);
            BacktestResult trailedResult = engine.run(trailedCfg, candles);

            TradeRecord trailedSell = trailedResult.getTrades().stream()
                    .filter(t -> t.getSide() == OrderSide.SELL)
                    .findFirst().orElseThrow();
            assertThat(trailedSell.getSignalReason()).startsWith("트레일링 익절(TRAILING_STOP)");
            assertThat(trailedSell.getPnl()).isGreaterThan(BigDecimal.ZERO);

            // 대조군(null)은 트레일링 미작동으로 강제 청산(손실)
            TradeRecord baseSell = baseResult.getTrades().stream()
                    .filter(t -> t.getSide() == OrderSide.SELL)
                    .findFirst().orElseThrow();
            assertThat(baseSell.getSignalReason()).doesNotContain("TRAILING_STOP");
            assertThat(trailedSell.getPnl()).isGreaterThan(baseSell.getPnl());
        } finally {
            StrategyRegistry.unregister(stratName);
        }
    }

    private static Candle candle(Instant time, double o, double h, double l, double c) {
        return Candle.builder()
                .time(time)
                .open(BigDecimal.valueOf(o))
                .high(BigDecimal.valueOf(h))
                .low(BigDecimal.valueOf(l))
                .close(BigDecimal.valueOf(c))
                .volume(BigDecimal.valueOf(100))
                .build();
    }
}
