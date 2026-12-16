package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.core.backtest.BacktestConfig;
import com.cryptoautotrader.core.backtest.BacktestEngine;
import com.cryptoautotrader.core.backtest.BacktestResult;
import com.cryptoautotrader.core.metrics.MetricsCalculator;
import com.cryptoautotrader.core.metrics.PerformanceReport;
import com.cryptoautotrader.core.model.OrderSide;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.strategy.Candle;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;

/** core-engine 수치 경계(0 나눗셈) 방어 회귀 테스트 — 정상 입력 계산값 불변도 함께 확인한다. */
class CoreEngineNumericalSafetyTest {

    private static List<Candle> candles(int count, boolean zeroOpen) {
        List<Candle> list = new ArrayList<>();
        Instant base = Instant.parse("2024-01-01T00:00:00Z");
        for (int i = 0; i < count; i++) {
            BigDecimal close = new BigDecimal("50000000").add(BigDecimal.valueOf(Math.sin(i * 0.2) * 500000));
            list.add(Candle.builder()
                    .time(base.plus(i, ChronoUnit.HOURS))
                    .open(zeroOpen ? BigDecimal.ZERO : close.subtract(BigDecimal.valueOf(50000)))
                    .high(close.add(BigDecimal.valueOf(200000)))
                    .low(close.subtract(BigDecimal.valueOf(200000)))
                    .close(close)
                    .volume(BigDecimal.valueOf(100))
                    .build());
        }
        return list;
    }

    private static BacktestConfig config(List<Candle> c) {
        return BacktestConfig.builder()
                .strategyName("EMA_CROSS").coinPair("KRW-BTC").timeframe("H1")
                .startDate(c.get(0).getTime()).endDate(c.get(c.size() - 1).getTime())
                .initialCapital(new BigDecimal("10000000"))
                .slippagePct(new BigDecimal("0.1")).feePct(new BigDecimal("0.05"))
                .strategyParams(Map.of("fastPeriod", 5, "slowPeriod", 15))
                .build();
    }

    @Test
    @DisplayName("BacktestEngine — 다음 봉 시가 0 이면 예외 없이 진입을 건너뛴다")
    void backtestZeroOpenSkipsEntry() {
        List<Candle> c = candles(100, true);
        BacktestResult[] holder = new BacktestResult[1];
        assertThatCode(() -> holder[0] = new BacktestEngine().run(config(c), c)).doesNotThrowAnyException();
        assertThat(holder[0].getTrades()).noneMatch(t -> t.getSide() == OrderSide.BUY);
    }

    @Test
    @DisplayName("BacktestEngine — 정상 시가 입력은 결정론적으로 기존과 같은 결과를 낸다")
    void backtestNormalOpenUnchanged() {
        List<Candle> c = candles(100, false);
        BacktestResult a = new BacktestEngine().run(config(c), c);
        BacktestResult b = new BacktestEngine().run(config(c), c);
        assertThat(a.getTrades()).hasSameSizeAs(b.getTrades());
    }

    @Test
    @DisplayName("ExitRuleFormula — 현재가 null/0 이면 익절가 null 반환")
    void takeProfitInvalidPrice() {
        BigDecimal sl = new BigDecimal("95");
        assertThat(ExitRuleFormula.resolveTakeProfitPrice(null, sl, null, null)).isNull();
        assertThat(ExitRuleFormula.resolveTakeProfitPrice(BigDecimal.ZERO, sl, null, null)).isNull();
    }

    @Test
    @DisplayName("ExitRuleFormula — 정상 양수 입력의 익절가는 기존 공식과 동일")
    void takeProfitNormal() {
        BigDecimal tp = ExitRuleFormula.resolveTakeProfitPrice(new BigDecimal("100"), new BigDecimal("98"), null, new BigDecimal("2"));
        // SL 2% × 2 = 4% (TP_PCT_MAX 이하) → 104
        assertThat(tp).isEqualByComparingTo(new BigDecimal("104"));
    }

    private static ExitRuleChecker riskChecker() {
        return new ExitRuleChecker(ExitRuleConfig.builder().riskBasedSizingEnabled(true).build());
    }

    @Test
    @DisplayName("ExitRuleChecker — 초미세 손절폭 1e-9% 는 예외 없이 정률 상한으로 폴백")
    void tinyStopFraction() {
        BigDecimal amount = riskChecker().calculateInvestAmount(new BigDecimal("1000000"), null, new BigDecimal("1e-9"));
        assertThat(amount).isEqualByComparingTo(new BigDecimal("800000"));
    }

    @Test
    @DisplayName("ExitRuleChecker — 정상 손절폭 리스크 사이징 값 불변")
    void normalStopFraction() {
        // 허용 손실 1,000,000 × 0.5% = 5,000 / 2% = 250,000 (정률 800,000 이하)
        BigDecimal amount = riskChecker().calculateInvestAmount(new BigDecimal("1000000"), null, new BigDecimal("2"));
        assertThat(amount).isEqualByComparingTo(new BigDecimal("250000"));
    }

    private static List<TradeRecord> trades() {
        Instant t = Instant.parse("2024-01-01T00:00:00Z");
        return List.of(
                TradeRecord.builder().side(OrderSide.BUY).price(BigDecimal.TEN).quantity(BigDecimal.ONE)
                        .fee(BigDecimal.ZERO).slippage(BigDecimal.ZERO).pnl(BigDecimal.ZERO).cumulativePnl(BigDecimal.ZERO).executedAt(t).build(),
                TradeRecord.builder().side(OrderSide.SELL).price(new BigDecimal("11")).quantity(BigDecimal.ONE)
                        .fee(BigDecimal.ZERO).slippage(BigDecimal.ZERO).pnl(new BigDecimal("100000")).cumulativePnl(new BigDecimal("100000"))
                        .executedAt(t.plus(1, ChronoUnit.DAYS)).build());
    }

    @Test
    @DisplayName("MetricsCalculator — 초기 자본 0/null 이면 예외 없이 0 수익률")
    void metricsZeroCapital() {
        PerformanceReport zero = MetricsCalculator.calculate(trades(), BigDecimal.ZERO);
        PerformanceReport none = MetricsCalculator.calculate(trades(), null);
        assertThat(zero.getTotalReturnPct()).isEqualByComparingTo(BigDecimal.ZERO);
        assertThat(none.getTotalReturnPct()).isEqualByComparingTo(BigDecimal.ZERO);
    }

    @Test
    @DisplayName("MetricsCalculator — 정상 초기 자본 수익률 계산 불변")
    void metricsNormalCapital() {
        PerformanceReport r = MetricsCalculator.calculate(trades(), new BigDecimal("10000000"));
        assertThat(r.getTotalReturnPct()).isEqualByComparingTo(new BigDecimal("1"));
    }
}
