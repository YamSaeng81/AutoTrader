package com.cryptoautotrader.core.backtest;

import com.cryptoautotrader.core.model.OrderSide;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.strategy.Candle;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 기간 종료 시점의 미청산 손익이 <b>성과 지표에도</b> 반영되는지 고정한다.
 *
 * <h3>이전 동작</h3>
 * <p>{@code MetricsCalculator} 는 청산된 SELL 거래만으로 totalReturn·Profit Factor·MDD·Sharpe 를
 * 산출했고, 열린 포지션은 {@code unrealizedPnl}/{@code finalEquity} 에만 따로 담겼다.
 * 그래서 <b>화면에 보이는 finalEquity 와, 전략 순위·Walk-Forward 판정에 쓰는 totalReturn 이
 * 서로 다른 손익 범위를 재고 있었다</b> — totalReturn 이 0 이상인데 finalEquity 는 초기자본보다
 * 낮은 상태가 가능했다.
 *
 * <p>창마다 자본을 초기화하는 Walk-Forward 에서는 이 누락이 창마다 반복되므로, 종료 시점에
 * 물려 있는 전략일수록 유리하게 편향된다.
 */
class UnrealizedPnlInMetricsTest {

    private final BacktestEngine engine = new BacktestEngine();

    /**
     * GRID 가 매수한 직후 데이터가 끝나는 길이 — 실측값.
     * 더 길면 정상 청산되어 미청산 포지션이 남지 않는다.
     */
    private static final int OPEN_AT_END_LENGTH = 116;

    @Test
    void 종료시점_미청산_손실이_수익률에_반영된다() {
        // 매수 직후 기간이 끝나 포지션이 열린 채 남는다.
        List<Candle> candles = oscillatingCandles(OPEN_AT_END_LENGTH);
        BacktestResult result = engine.run(config(candles), candles);

        assertThat(result.getTrades())
                .as("매수가 없으면 이 테스트는 아무것도 검증하지 못한다")
                .isNotEmpty();

        // 강제청산 거래가 남아야 손익의 출처를 추적할 수 있다.
        List<TradeRecord> forced = result.getTrades().stream()
                .filter(t -> t.getSignalReason() != null
                        && t.getSignalReason().contains("기간 종료 강제청산"))
                .toList();
        assertThat(forced).as("미청산 포지션은 기간 종료 시 청산 거래로 남아야 한다").hasSize(1);
        assertThat(forced.get(0).getSide()).isEqualTo(OrderSide.SELL);
        assertThat(forced.get(0).getFee())
                .as("강제청산에도 수수료를 적용해야 한다 — 비용 없이 탈출하면 또 다른 편향이다")
                .isGreaterThan(BigDecimal.ZERO);
    }

    @Test
    void totalReturn과_finalEquity가_같은_방향을_가리킨다() {
        List<Candle> candles = oscillatingCandles(OPEN_AT_END_LENGTH);
        BacktestConfig config = config(candles);
        BacktestResult result = engine.run(config, candles);

        BigDecimal initial = config.getInitialCapital();

        // 리뷰가 지적한 상태 — "totalReturn 은 0 이상인데 finalEquity 는 초기자본보다 낮다" —
        // 가 더 이상 나오지 않아야 한다. 미청산 손실이 지표에 반영되므로 둘의 부호가 일치한다.
        assertThat(result.getFinalEquity()).isLessThan(initial);
        assertThat(result.getMetrics().getTotalReturnPct().signum())
                .as("미청산 손실이 지표에 반영되지 않으면 순위·게이트가 화면과 반대 방향을 가리킨다")
                .isNegative();

        // 두 값은 반올림 오차 밖에서 달라지지 않아야 한다.
        //
        // 2026-09-18 이전에는 executeTrade 의 SELL pnl 이 **진입 수수료를 빼지 않아** metrics 가
        // 자산 기준보다 높게 나왔다(이 조합에서 −0.20% vs −0.24%). 운영(DYNAMIC/PAPER)의
        // realizedPnl 은 진입·청산 수수료를 모두 뺀 순손익이므로, 그 차이는 백테스트만 실전보다
        // 유리하게 계산하는 것이었고 **회전율이 높은 전략일수록 커지는 체계적 편향**이었다.
        BigDecimal equityReturnPct = result.getFinalEquity().subtract(initial)
                .divide(initial, 6, java.math.RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100));
        assertThat(result.getMetrics().getTotalReturnPct().doubleValue())
                .as("성과 지표와 자산이 같은 손익을 재야 한다 — 벌어지면 수수료 누락이 되돌아온 것이다")
                .isCloseTo(equityReturnPct.doubleValue(), org.assertj.core.data.Offset.offset(0.01));
    }

    @Test
    void 미청산_포지션이_없으면_강제청산_거래도_없다() {
        // 상승만 하는 구간 — GRID 는 상단에서 정상 청산하고 끝난다.
        List<Candle> candles = oscillatingCandles(400);
        BacktestResult result = engine.run(config(candles), candles);

        assertThat(result.getOpenPositionValue()).isEqualByComparingTo(BigDecimal.ZERO);
        // 정상 청산으로 끝났다면 강제청산이 붙지 않아야 한다(없거나, 있어도 마지막 하나뿐).
        long forced = result.getTrades().stream()
                .filter(t -> t.getSignalReason() != null
                        && t.getSignalReason().contains("기간 종료 강제청산"))
                .count();
        assertThat(forced).isLessThanOrEqualTo(1);
    }

    // ── 헬퍼 ────────────────────────────────────────────────────────────

    private BacktestConfig config(List<Candle> candles) {
        return BacktestConfig.builder()
                .strategyName("GRID")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .startDate(candles.get(0).getTime())
                .endDate(candles.get(candles.size() - 1).getTime())
                .initialCapital(new BigDecimal("10000000"))
                .slippagePct(new BigDecimal("0.1"))
                .feePct(new BigDecimal("0.05"))
                .strategyParams(Map.of())
                // 합성 파형(high=110, low=100, 봉 내 낙폭 -9.09%)은 블랙스완 -5% 관문에 걸리므로 미실현 손익 회계 단독 검증을 위해 해제
                .blackSwanGateEnabled(false)
                .build();
    }

    private List<Candle> oscillatingCandles(int count) {
        List<Candle> candles = new ArrayList<>();
        Instant base = Instant.parse("2024-01-01T00:00:00Z");
        BigDecimal capHigh = BigDecimal.valueOf(110);
        BigDecimal capLow = BigDecimal.valueOf(100);
        BigDecimal halfSpread = new BigDecimal("0.5");
        for (int i = 0; i < count; i++) {
            BigDecimal p = BigDecimal.valueOf(105 + 5 * Math.sin(i * 2 * Math.PI / 24));
            // 그리드 전체 범위(100~110)는 그대로 유지하되 각 봉의 장중 폭은 ±0.5로 제한해
            // 진입 봉 장중 익절로 조기 청산되지 않고 기간 종료 시 미청산 포지션이 남도록 한다.
            BigDecimal high = p.add(halfSpread).min(capHigh);
            BigDecimal low = p.subtract(halfSpread).max(capLow);
            candles.add(Candle.builder()
                    .time(base.plus(i, ChronoUnit.HOURS))
                    .open(p).high(high).low(low).close(p)
                    .volume(BigDecimal.valueOf(100))
                    .build());
        }
        return candles;
    }
}
