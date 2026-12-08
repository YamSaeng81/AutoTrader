package com.cryptoautotrader.core.backtest.exitstudy;

import com.cryptoautotrader.core.backtest.BacktestEngine;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.ArmSpec;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.CostAxis;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.SimultaneousTouchMode;
import com.cryptoautotrader.core.backtest.exitstudy.ExitStudyArm.Track;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.regime.MarketRegimeDetector;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.core.selector.CompositePresets;
import com.cryptoautotrader.core.selector.Ema200RegimeGate;
import com.cryptoautotrader.core.selector.RangeRegimeGate;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.IndicatorUtils;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * 청산 구조 비교 실험 전용 격리 오프라인 백테스트 시뮬레이터.
 *
 * <p>운영 엔진({@code BacktestEngine}, {@code DynamicTradingService}, {@code LiveTradingService})을
 * 수정하지 않고, {@code strategy-lib} 및 {@code core-engine}의 실제 전략·게이트·공식 클래스를
 * 직접 호출하면서 {@code docs/EXIT_EXPERIMENT_PREREG_20261208.md} §2·§4 규칙을 강제한다:</p>
 * <ul>
 *   <li>봉 {@code i} 종가에서 전략 신호를 판정하고 봉 {@code i+1} 시가에서 체결한다.</li>
 *   <li>{@code updateTrailingStops(nextCandle.high)} 선행 Look-Ahead를 제거하고,
 *       {@code A1} 샹들리에 스탑은 진입 후 닫힌 봉 {@code i} 기준 고점과 H1 ATR14로 갱신해 {@code i+1}에만 적용한다.</li>
 *   <li>갭 체결 규칙: 스탑 {@code min(open, stop)}, 고정 TP {@code max(open, tp)}.</li>
 *   <li>동시 터치 봉은 {@code SL_FIRST} / {@code TP_FIRST} 결정론적 모드로 실행하고 {@code ambiguousCount}를 집계한다.</li>
 *   <li>{@code BlackSwanGuard}는 {@code BacktestEngine}과 동일하게 미포함하며 결과 메타에 명시한다.</li>
 * </ul>
 */
public final class ExitStudyEngine {

    private static final int SCALE = 8;
    private static final int ATR_PERIOD = 14;
    private static final int WARMUP_MAX_BARS = BacktestEngine.MAX_LOOKBACK; // 500
    private static final BigDecimal INITIAL_CAPITAL = new BigDecimal("10000000");
    private static final BigDecimal INVEST_RATIO = ExitRuleConfig.defaults().getInvestRatio(); // 0.80
    private static final BigDecimal MIN_INVEST_AMOUNT = ExitRuleConfig.defaults().getMinInvestAmount(); // 5000
    private static final BigDecimal SL_FLOOR_PCT = ExitRuleConfig.defaults().getStopLossPct(); // 5.0%
    private static final BigDecimal DYNAMIC_EMA200_MARGIN_PCT = new BigDecimal("3.0");
    private static final double SCAN_WEAK_THRESHOLD = 0.20;
    private static final double SCAN_STRONG_THRESHOLD = 0.40;
    private static final double SCAN_EMA_DAMPEN_FACTOR = 0.7;
    private static final long GATE_MIN_HOLD_MINUTES = ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit(); // 180
    private static final BigDecimal GATE_MIN_PNL_PCT = ExitRuleConfig.defaults().getMinPnlPctForSignalExit(); // 0.30
    private static final BigDecimal GATE_LOSS_ESCAPE_PCT = ExitRuleConfig.defaults().getLossEscapeThresholdPct(); // -0.30
    private static final BigDecimal ACCOUNTING_TOLERANCE = new BigDecimal("1.0");

    /** 청산 사유 표준 분류. */
    public enum ExitReason {
        SL, TP, TIME_STOP, TRAILING, STRATEGY_SELL, PERIOD_END
    }

    /** 단일 왕복 거래 상세 기록. */
    public record RoundTripRecord(
            String coin,
            String track,
            String arm,
            String cost,
            Instant entryTime,
            Instant exitTime,
            BigDecimal entryPrice,
            BigDecimal exitPrice,
            BigDecimal quantity,
            BigDecimal entryAmount,
            BigDecimal entryFee,
            BigDecimal exitFee,
            BigDecimal netPnl,
            BigDecimal returnOnEntryPct,
            ExitReason exitReason,
            boolean ambiguous,
            double holdHours
    ) {}

    /** 단일 `(코인 × 팔 × 비용 × 구간)` 실행 결과. */
    public record RunResult(
            String coin,
            String track,
            String arm,
            String cost,
            BigDecimal initialCapital,
            BigDecimal finalEquity,
            BigDecimal totalReturnPct,
            int evaluatedBars,
            int warmupBars,
            int inPositionBars,
            int entries,
            int roundTrips,
            int ambiguousCount,
            int signalExitBlockedCount,
            int signalExitBlockedMinHoldCount,
            int signalExitBlockedBreakevenCount,
            Map<ExitReason, Integer> exitCounts,
            List<RoundTripRecord> trades,
            Map<LocalDate, BigDecimal> dailyEquity
    ) {}

    /**
     * 단일 종목·팔·비용·구간에 대해 격리된 오프라인 백테스트를 실행한다.
     *
     * @param coin       대상 마켓 (예: {@code KRW-BTC})
     * @param arm        비교 팔 사양
     * @param cost       적용 비용 축 ({@code MAIN} 0.30% / {@code STRESS} 0.50%)
     * @param allCandles 워밍업을 포함한 시간 오름차순 전체 H1 캔들
     * @param btcCandles {@code BtcMarketGuard} 판정용 전체 BTC H1 캔들 (null 허용)
     * @param evalStart  평가 구간 포함 시작 시각(UTC)
     * @param evalEnd    평가 구간 배타 종료 시각(UTC)
     * @return 회계 불변식 검증을 통과한 시뮬레이션 결과
     */
    public RunResult run(
            String coin,
            ArmSpec arm,
            CostAxis cost,
            List<Candle> allCandles,
            List<Candle> btcCandles,
            Instant evalStart,
            Instant evalEnd
    ) {
        CompositePresets.ensureRegistered();
        Strategy strategy = StrategyRegistry.hasFactory(arm.strategyName())
                ? StrategyRegistry.createNew(arm.strategyName())
                : StrategyRegistry.get(arm.strategyName());
        return runWithStrategy(coin, arm, cost, allCandles, btcCandles, evalStart, evalEnd, strategy);
    }

    /**
     * 테스트용 전략 인스턴스를 직접 주입할 수 있는 실행 진입점.
     *
     * @param coin       대상 마켓
     * @param arm        비교 팔 사양
     * @param cost       비용 축
     * @param allCandles 전체 캔들
     * @param btcCandles BTC 캔들 (null 가능)
     * @param evalStart  평가 시작(포함)
     * @param evalEnd    평가 종료(배타)
     * @param strategy   호출할 전략 인스턴스
     * @return 시뮬레이션 결과
     */
    public RunResult runWithStrategy(
            String coin,
            ArmSpec arm,
            CostAxis cost,
            List<Candle> allCandles,
            List<Candle> btcCandles,
            Instant evalStart,
            Instant evalEnd,
            Strategy strategy
    ) {
        List<Candle> periodSlice = sliceWithWarmup(allCandles, evalStart, evalEnd);
        int localTradeStart = findFirstNotBefore(periodSlice, evalStart);
        int warmupBars = localTradeStart;

        LocalDate startDate = LocalDate.ofInstant(evalStart, ZoneOffset.UTC);
        LocalDate endDateInclusive = LocalDate.ofInstant(evalEnd.minusSeconds(1), ZoneOffset.UTC);

        Map<ExitReason, Integer> exitCounts = initExitCountMap();
        List<RoundTripRecord> trades = new ArrayList<>();
        TreeMap<LocalDate, BigDecimal> observedDailyEquity = new TreeMap<>();

        if (periodSlice.size() - localTradeStart < 2) {
            Map<LocalDate, BigDecimal> daily = fillCalendarDays(startDate, endDateInclusive, observedDailyEquity);
            return new RunResult(
                    coin, arm.track().name(), arm.armId(), cost.label(),
                    INITIAL_CAPITAL, INITIAL_CAPITAL, BigDecimal.ZERO,
                    0, warmupBars, 0, 0, 0, 0, 0, 0, 0,
                    exitCounts, trades, daily
            );
        }

        // 매 실행마다 독립적인 파라미터 맵 구성
        Map<String, Object> evalParams = new HashMap<>();
        evalParams.put("coinPair", coin);
        evalParams.put("timeframe", "H1");
        if (arm.track() == Track.TRACK_A) {
            evalParams.put("weakThreshold", SCAN_WEAK_THRESHOLD);
            evalParams.put("strongThreshold", SCAN_STRONG_THRESHOLD);
            evalParams.put("emaFilterDampenFactor", SCAN_EMA_DAMPEN_FACTOR);
        }

        BigDecimal cash = INITIAL_CAPITAL;
        BigDecimal position = BigDecimal.ZERO;
        BigDecimal entryPrice = BigDecimal.ZERO;
        BigDecimal entryAmount = BigDecimal.ZERO;
        BigDecimal entryFee = BigDecimal.ZERO;
        Instant entryTime = null;

        BigDecimal initialStopLoss = BigDecimal.ZERO;
        BigDecimal currentStopLoss = BigDecimal.ZERO;
        BigDecimal takeProfitPrice = null;
        BigDecimal highestClosedHigh = null;

        int evaluatedBars = 0;
        int inPositionBars = 0;
        int entries = 0;
        int ambiguousCount = 0;
        int signalExitBlockedCount = 0;
        int signalExitBlockedMinHoldCount = 0;
        int signalExitBlockedBreakevenCount = 0;

        int btcPtr = -1;
        int minCandles = strategy.getMinimumCandleCount();
        int loopStart = Math.max(minCandles, localTradeStart);

        // loopStart 이전 평가 구간 봉들도 일별 자산곡선에 초기자본으로 기록
        for (int k = localTradeStart; k < Math.min(loopStart, periodSlice.size()); k++) {
            LocalDate d = LocalDate.ofInstant(periodSlice.get(k).getTime(), ZoneOffset.UTC);
            observedDailyEquity.put(d, INITIAL_CAPITAL);
        }

        for (int i = loopStart; i < periodSlice.size() - 1; i++) {
            evaluatedBars++;
            int windowStart = Math.max(0, i + 1 - WARMUP_MAX_BARS);
            List<Candle> window = periodSlice.subList(windowStart, i + 1);
            Candle currentCandle = periodSlice.get(i);
            Candle nextCandle = periodSlice.get(i + 1);

            if (position.compareTo(BigDecimal.ZERO) > 0) {
                inPositionBars++;
            }

            // currentCandle 마감 시점 equity 기록 (evalStart 이후 봉에 한함)
            if (!currentCandle.getTime().isBefore(evalStart)) {
                observedDailyEquity.put(
                        LocalDate.ofInstant(currentCandle.getTime(), ZoneOffset.UTC),
                        cash.add(position.multiply(currentCandle.getClose()))
                );
            }

            // 1. 보유 중: 닫힌 봉 i 기준 샹들리에 스탑 갱신 -> 전략 SELL 시가 체결 -> 장중 SL/TP -> TIME_STOP
            if (position.compareTo(BigDecimal.ZERO) > 0) {
                if (arm.chandelierEnabled()) {
                    highestClosedHigh = (highestClosedHigh == null)
                            ? currentCandle.getHigh()
                            : highestClosedHigh.max(currentCandle.getHigh());
                    BigDecimal atr14 = safeAtr(window, ATR_PERIOD);
                    if (atr14 != null && atr14.compareTo(BigDecimal.ZERO) > 0) {
                        BigDecimal chandelierCandidate = highestClosedHigh
                                .subtract(arm.chandelierMultiplier().multiply(atr14))
                                .setScale(SCALE, RoundingMode.HALF_UP);
                        // 단방향 상향 래칫, 초기 SL 미만 불가
                        if (chandelierCandidate.compareTo(currentStopLoss) > 0) {
                            currentStopLoss = chandelierCandidate.max(initialStopLoss);
                        }
                    }
                }

                // 1-b. 전략 SELL (봉 i 종가 판정 -> 봉 i+1 시가 체결, 장중 SL/TP보다 시간상 먼저 발생)
                if (arm.strategySellEnabled()) {
                    StrategySignal holdSignal = strategy.evaluate(window, evalParams);
                    if (holdSignal.getAction() == StrategySignal.Action.SELL) {
                        boolean allowed = true;
                        if (arm.signalExitGateEnabled()) {
                            long heldMinutes = Duration.between(entryTime, nextCandle.getTime()).toMinutes();
                            BigDecimal pnlPct = entryPrice.compareTo(BigDecimal.ZERO) > 0
                                    ? currentCandle.getClose().subtract(entryPrice)
                                            .divide(entryPrice, 6, RoundingMode.HALF_UP)
                                            .multiply(BigDecimal.valueOf(100))
                                    : BigDecimal.ZERO;
                            SignalExitGate.Decision decision = SignalExitGate.decide(
                                    heldMinutes, pnlPct,
                                    GATE_MIN_HOLD_MINUTES, GATE_MIN_PNL_PCT, GATE_LOSS_ESCAPE_PCT);
                            if (!decision.allowed()) {
                                allowed = false;
                                signalExitBlockedCount++;
                                if (decision.block() == SignalExitGate.Block.MIN_HOLD) {
                                    signalExitBlockedMinHoldCount++;
                                } else if (decision.block() == SignalExitGate.Block.BREAKEVEN) {
                                    signalExitBlockedBreakevenCount++;
                                }
                            }
                        }
                        if (allowed) {
                            BigDecimal exitExecPrice = applySlippage(nextCandle.getOpen(), false, cost.slippagePct());
                            BigDecimal exitFee = calcFee(exitExecPrice, position, cost.feePct());
                            BigDecimal proceeds = exitExecPrice.multiply(position);
                            BigDecimal netPnl = proceeds.subtract(entryAmount).subtract(exitFee).subtract(entryFee);
                            cash = cash.add(proceeds).subtract(exitFee);

                            trades.add(buildRoundTrip(
                                    coin, arm, cost, entryTime, nextCandle.getTime(),
                                    entryPrice, exitExecPrice, position, entryAmount,
                                    entryFee, exitFee, netPnl, ExitReason.STRATEGY_SELL, false));
                            exitCounts.merge(ExitReason.STRATEGY_SELL, 1, Integer::sum);

                            position = BigDecimal.ZERO;
                            entryPrice = BigDecimal.ZERO;
                            entryAmount = BigDecimal.ZERO;
                            entryFee = BigDecimal.ZERO;
                            entryTime = null;
                            initialStopLoss = BigDecimal.ZERO;
                            currentStopLoss = BigDecimal.ZERO;
                            takeProfitPrice = null;
                            highestClosedHigh = null;
                            continue; // 시가 전략 매도 체결 후 동일 봉 장중 SL/TP 검사 및 재진입 금지
                        }
                    }
                }

                // 2. nextCandle에서 SL / 샹들리에 / TP 도달 체크
                PriceExitOutcome outcome = evaluatePriceExit(
                        nextCandle, currentStopLoss, initialStopLoss, takeProfitPrice, arm.simultaneousTouchMode());
                if (outcome.ambiguous()) {
                    ambiguousCount++;
                }
                if (outcome.shouldExit()) {
                    BigDecimal exitExecPrice = applySlippage(outcome.rawPrice(), false, cost.slippagePct());
                    BigDecimal exitFee = calcFee(exitExecPrice, position, cost.feePct());
                    BigDecimal proceeds = exitExecPrice.multiply(position);
                    BigDecimal netPnl = proceeds.subtract(entryAmount).subtract(exitFee).subtract(entryFee);
                    cash = cash.add(proceeds).subtract(exitFee);

                    trades.add(buildRoundTrip(
                            coin, arm, cost, entryTime, nextCandle.getTime(),
                            entryPrice, exitExecPrice, position, entryAmount,
                            entryFee, exitFee, netPnl, outcome.reason(), outcome.ambiguous()));
                    exitCounts.merge(outcome.reason(), 1, Integer::sum);

                    position = BigDecimal.ZERO;
                    entryPrice = BigDecimal.ZERO;
                    entryAmount = BigDecimal.ZERO;
                    entryFee = BigDecimal.ZERO;
                    entryTime = null;
                    initialStopLoss = BigDecimal.ZERO;
                    currentStopLoss = BigDecimal.ZERO;
                    takeProfitPrice = null;
                    highestClosedHigh = null;
                    continue; // SL/TP 청산 봉에서 동일 봉 재진입 금지
                }

                // 3. TIME_STOP 체크 (SL/TP 미도달 시, 실제 경과 시간 기준)
                if (ExitRuleFormula.shouldTimeStop(arm.maxHoldHours(), entryTime, nextCandle.getTime())) {
                    BigDecimal exitExecPrice = applySlippage(nextCandle.getOpen(), false, cost.slippagePct());
                    BigDecimal exitFee = calcFee(exitExecPrice, position, cost.feePct());
                    BigDecimal proceeds = exitExecPrice.multiply(position);
                    BigDecimal netPnl = proceeds.subtract(entryAmount).subtract(exitFee).subtract(entryFee);
                    cash = cash.add(proceeds).subtract(exitFee);

                    trades.add(buildRoundTrip(
                            coin, arm, cost, entryTime, nextCandle.getTime(),
                            entryPrice, exitExecPrice, position, entryAmount,
                            entryFee, exitFee, netPnl, ExitReason.TIME_STOP, false));
                    exitCounts.merge(ExitReason.TIME_STOP, 1, Integer::sum);

                    position = BigDecimal.ZERO;
                    entryPrice = BigDecimal.ZERO;
                    entryAmount = BigDecimal.ZERO;
                    entryFee = BigDecimal.ZERO;
                    entryTime = null;
                    initialStopLoss = BigDecimal.ZERO;
                    currentStopLoss = BigDecimal.ZERO;
                    takeProfitPrice = null;
                    highestClosedHigh = null;
                    continue;
                }
                continue;
            }

            // 4. 미보유 상태: 현재 닫힌 봉 i 종가에서 진입 전략 신호 평가
            StrategySignal signal = strategy.evaluate(window, evalParams);

            // BTC_MARKET_GUARD: 평가 시점(currentCandle.time)까지 이미 닫힌 BTC 봉만 사용
            boolean btcGatePass = true;
            if (btcCandles != null && !btcCandles.isEmpty()) {
                while (btcPtr + 1 < btcCandles.size()
                        && !btcCandles.get(btcPtr + 1).getTime().isAfter(currentCandle.getTime())) {
                    btcPtr++;
                }
                if (btcPtr >= 0) {
                    int btcWindowStart = Math.max(0, btcPtr + 1 - 200);
                    List<Candle> btcWindow = btcCandles.subList(btcWindowStart, btcPtr + 1);
                    btcGatePass = !BtcMarketGuard.check(btcWindow).triggered();
                }
            }

            if (signal.getAction() == StrategySignal.Action.BUY
                    && position.compareTo(BigDecimal.ZERO) == 0) {
                boolean ema200Pass = checkEma200Gate(arm, window, coin);
                boolean rangeGatePass = checkRangeGate(arm, window);
                if (ema200Pass && rangeGatePass && btcGatePass) {
                    BigDecimal investTarget = cash.multiply(INVEST_RATIO).setScale(0, RoundingMode.HALF_UP);
                    if (investTarget.compareTo(MIN_INVEST_AMOUNT) < 0) {
                        continue;
                    }
                    BigDecimal orderQty = investTarget.divide(nextCandle.getOpen(), SCALE, RoundingMode.HALF_UP);
                    if (orderQty.compareTo(BigDecimal.ZERO) <= 0) {
                        continue;
                    }
                    BigDecimal buyExecPrice = applySlippage(nextCandle.getOpen(), true, cost.slippagePct());
                    BigDecimal buyGross = buyExecPrice.multiply(orderQty);
                    BigDecimal buyFee = calcFee(buyExecPrice, orderQty, cost.feePct());
                    if (buyGross.add(buyFee).compareTo(cash) > 0) {
                        // 슬리피지·수수료 합산 시 가용 현금을 미세 초과하지 않도록 가드
                        BigDecimal denom = buyExecPrice.multiply(
                                BigDecimal.ONE.add(cost.feePct().divide(BigDecimal.valueOf(100), 10, RoundingMode.HALF_UP)));
                        orderQty = cash.multiply(INVEST_RATIO).divide(denom, SCALE, RoundingMode.HALF_DOWN);
                        buyGross = buyExecPrice.multiply(orderQty);
                        buyFee = calcFee(buyExecPrice, orderQty, cost.feePct());
                    }

                    cash = cash.subtract(buyGross).subtract(buyFee);
                    position = orderQty;
                    entryPrice = buyExecPrice;
                    entryAmount = buyGross;
                    entryFee = buyFee;
                    entryTime = nextCandle.getTime();
                    entries++;

                    // 진입 직전 닫힌 봉(window)의 H1 ATR14 + 실제 executionPrice로 초기 SL/TP 산정
                    BigDecimal slDistancePct = resolveInitialSlPct(arm, window, buyExecPrice);
                    BigDecimal atrSlPrice = buyExecPrice.multiply(
                                    BigDecimal.ONE.subtract(slDistancePct.divide(BigDecimal.valueOf(100), 8, RoundingMode.HALF_UP)))
                            .setScale(SCALE, RoundingMode.HALF_DOWN);
                    initialStopLoss = (signal.getSuggestedStopLoss() != null && arm.fixedStopLossPct() == null)
                            ? signal.getSuggestedStopLoss().min(atrSlPrice)
                            : atrSlPrice;
                    currentStopLoss = initialStopLoss;
                    takeProfitPrice = arm.fixedTpEnabled()
                            ? ExitRuleFormula.resolveTakeProfitPrice(
                                    buyExecPrice, initialStopLoss, signal.getSuggestedTakeProfit(), null)
                            : null;
                    highestClosedHigh = null;

                    // 진입 봉(nextCandle) 자체에서도 초기 SL/TP 터치 여부 검사
                    PriceExitOutcome entryBarExit = evaluatePriceExit(
                            nextCandle, currentStopLoss, initialStopLoss, takeProfitPrice, arm.simultaneousTouchMode());
                    if (entryBarExit.ambiguous()) {
                        ambiguousCount++;
                    }
                    if (entryBarExit.shouldExit()) {
                        BigDecimal exitExecPrice = applySlippage(entryBarExit.rawPrice(), false, cost.slippagePct());
                        BigDecimal exitFee = calcFee(exitExecPrice, position, cost.feePct());
                        BigDecimal proceeds = exitExecPrice.multiply(position);
                        BigDecimal netPnl = proceeds.subtract(entryAmount).subtract(exitFee).subtract(entryFee);
                        cash = cash.add(proceeds).subtract(exitFee);

                        trades.add(buildRoundTrip(
                                coin, arm, cost, entryTime, nextCandle.getTime(),
                                entryPrice, exitExecPrice, position, entryAmount,
                                entryFee, exitFee, netPnl, entryBarExit.reason(), entryBarExit.ambiguous()));
                        exitCounts.merge(entryBarExit.reason(), 1, Integer::sum);

                        position = BigDecimal.ZERO;
                        entryPrice = BigDecimal.ZERO;
                        entryAmount = BigDecimal.ZERO;
                        entryFee = BigDecimal.ZERO;
                        entryTime = null;
                        initialStopLoss = BigDecimal.ZERO;
                        currentStopLoss = BigDecimal.ZERO;
                        takeProfitPrice = null;
                        highestClosedHigh = null;
                    }
                }
            }
        }

        // 마지막 평가 봉 처리 및 구간 종료(PERIOD_END) 미청산 포지션 강제 청산
        Candle lastCandle = periodSlice.get(periodSlice.size() - 1);
        if (position.compareTo(BigDecimal.ZERO) > 0) {
            inPositionBars++;
            BigDecimal exitExecPrice = applySlippage(lastCandle.getClose(), false, cost.slippagePct());
            BigDecimal exitFee = calcFee(exitExecPrice, position, cost.feePct());
            BigDecimal proceeds = exitExecPrice.multiply(position);
            BigDecimal netPnl = proceeds.subtract(entryAmount).subtract(exitFee).subtract(entryFee);
            cash = cash.add(proceeds).subtract(exitFee);

            trades.add(buildRoundTrip(
                    coin, arm, cost, entryTime, lastCandle.getTime(),
                    entryPrice, exitExecPrice, position, entryAmount,
                    entryFee, exitFee, netPnl, ExitReason.PERIOD_END, false));
            exitCounts.merge(ExitReason.PERIOD_END, 1, Integer::sum);

            position = BigDecimal.ZERO;
        }
        if (!lastCandle.getTime().isBefore(evalStart)) {
            observedDailyEquity.put(
                    LocalDate.ofInstant(lastCandle.getTime(), ZoneOffset.UTC),
                    cash
            );
        }

        BigDecimal finalEquity = cash.setScale(SCALE, RoundingMode.HALF_UP);
        Map<LocalDate, BigDecimal> dailyEquity = fillCalendarDays(startDate, endDateInclusive, observedDailyEquity);
        verifyAccountingInvariants(coin, arm.armId(), cost.label(), INITIAL_CAPITAL, finalEquity, position, trades, dailyEquity);

        BigDecimal totalReturnPct = finalEquity.subtract(INITIAL_CAPITAL)
                .divide(INITIAL_CAPITAL, 6, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100));

        return new RunResult(
                coin,
                arm.track().name(),
                arm.armId(),
                cost.label(),
                INITIAL_CAPITAL,
                finalEquity,
                totalReturnPct,
                evaluatedBars,
                warmupBars,
                inPositionBars,
                entries,
                trades.size(),
                ambiguousCount,
                signalExitBlockedCount,
                signalExitBlockedMinHoldCount,
                signalExitBlockedBreakevenCount,
                Map.copyOf(exitCounts),
                List.copyOf(trades),
                dailyEquity
        );
    }

    private record PriceExitOutcome(boolean shouldExit, BigDecimal rawPrice, ExitReason reason, boolean ambiguous) {
        static PriceExitOutcome none() {
            return new PriceExitOutcome(false, BigDecimal.ZERO, null, false);
        }
    }

    /**
     * 캔들의 고가·저가·시가를 기준으로 SL/샹들리에/TP 도달 및 갭 체결가를 결정론적으로 판정한다.
     *
     * @param bar      체결 대상 봉 ({@code nextCandle})
     * @param stop     현재 유효 스탑 가격
     * @param initStop 최초 진입 시 설정된 SL 가격 ({@code TRAILING} vs {@code SL} 구분용)
     * @param tp       고정 익절 가격 (없으면 null)
     * @param mode     SL·TP 동시 터치 시 우선순위
     * @return 청산 판정 및 원시 체결가
     */
    private static PriceExitOutcome evaluatePriceExit(
            Candle bar,
            BigDecimal stop,
            BigDecimal initStop,
            BigDecimal tp,
            SimultaneousTouchMode mode
    ) {
        boolean slHit = stop != null && bar.getLow().compareTo(stop) <= 0;
        boolean tpHit = tp != null && bar.getHigh().compareTo(tp) >= 0;
        boolean ambiguous = slHit && tpHit;

        if (!slHit && !tpHit) {
            return PriceExitOutcome.none();
        }
        ExitReason stopReason = stop.compareTo(initStop) > 0 ? ExitReason.TRAILING : ExitReason.SL;

        if (slHit && (!tpHit || mode == SimultaneousTouchMode.SL_FIRST)) {
            BigDecimal raw = bar.getOpen().min(stop);
            return new PriceExitOutcome(true, raw, stopReason, ambiguous);
        }
        BigDecimal raw = bar.getOpen().max(tp);
        return new PriceExitOutcome(true, raw, ExitReason.TP, ambiguous);
    }

    private static boolean checkEma200Gate(ArmSpec arm, List<Candle> window, String coin) {
        if (Ema200RegimeGate.isExempt(arm.strategyName())) {
            return true;
        }
        if (arm.track() == Track.TRACK_A) {
            return Ema200RegimeGate.allowsBuy(window, coin, DYNAMIC_EMA200_MARGIN_PCT);
        }
        return Ema200RegimeGate.allowsBuy(window, coin);
    }

    private static boolean checkRangeGate(ArmSpec arm, List<Candle> window) {
        if (!RangeRegimeGate.isBlocked(arm.strategyName())) {
            return true;
        }
        if (window.size() < MarketRegimeDetector.MIN_CANDLE_COUNT) {
            return true;
        }
        MarketRegime regime = new MarketRegimeDetector().detectRaw(window);
        return regime != MarketRegime.RANGE;
    }

    private static BigDecimal resolveInitialSlPct(ArmSpec arm, List<Candle> window, BigDecimal executionPrice) {
        if (arm.fixedStopLossPct() != null) {
            return arm.fixedStopLossPct();
        }
        return ExitRuleFormula.resolveStopLossPct(SL_FLOOR_PCT, window, executionPrice, null);
    }

    private static BigDecimal safeAtr(List<Candle> window, int period) {
        if (window.size() < period + 1) {
            return null;
        }
        try {
            return IndicatorUtils.atr(window, period);
        } catch (Exception e) {
            return null;
        }
    }

    private static BigDecimal applySlippage(BigDecimal rawPrice, boolean isBuy, BigDecimal slippagePct) {
        BigDecimal mult = slippagePct.divide(BigDecimal.valueOf(100), 10, RoundingMode.HALF_UP);
        BigDecimal factor = isBuy ? BigDecimal.ONE.add(mult) : BigDecimal.ONE.subtract(mult);
        return rawPrice.multiply(factor).setScale(SCALE, RoundingMode.HALF_UP);
    }

    private static BigDecimal calcFee(BigDecimal execPrice, BigDecimal qty, BigDecimal feePct) {
        return execPrice.multiply(qty)
                .multiply(feePct)
                .divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);
    }

    private static RoundTripRecord buildRoundTrip(
            String coin, ArmSpec arm, CostAxis cost,
            Instant entryTime, Instant exitTime,
            BigDecimal entryPrice, BigDecimal exitPrice, BigDecimal qty,
            BigDecimal entryAmount, BigDecimal entryFee, BigDecimal exitFee,
            BigDecimal netPnl, ExitReason reason, boolean ambiguous
    ) {
        BigDecimal retOnEntryPct = entryAmount.compareTo(BigDecimal.ZERO) > 0
                ? netPnl.divide(entryAmount, 6, RoundingMode.HALF_UP).multiply(BigDecimal.valueOf(100))
                : BigDecimal.ZERO;
        double holdHours = Duration.between(entryTime, exitTime).toMinutes() / 60.0;
        return new RoundTripRecord(
                coin, arm.track().name(), arm.armId(), cost.label(),
                entryTime, exitTime, entryPrice, exitPrice, qty,
                entryAmount, entryFee, exitFee, netPnl, retOnEntryPct,
                reason, ambiguous, holdHours
        );
    }

    /**
     * 평가 구간 직전 최대 500봉 워밍업과 평가 구간 내 봉만 슬라이싱한다.
     */
    static List<Candle> sliceWithWarmup(List<Candle> allCandles, Instant evalStart, Instant evalEnd) {
        int firstInEval = findFirstNotBefore(allCandles, evalStart);
        int endExclusive = findFirstNotBefore(allCandles, evalEnd);
        if (firstInEval >= endExclusive) {
            return List.of();
        }
        int warmupStart = Math.max(0, firstInEval - WARMUP_MAX_BARS);
        return allCandles.subList(warmupStart, endExclusive);
    }

    private static int findFirstNotBefore(List<Candle> candles, Instant target) {
        int lo = 0;
        int hi = candles.size();
        while (lo < hi) {
            int mid = (lo + hi) >>> 1;
            if (candles.get(mid).getTime().isBefore(target)) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        return lo;
    }

    private static Map<LocalDate, BigDecimal> fillCalendarDays(
            LocalDate startDate,
            LocalDate endDateInclusive,
            TreeMap<LocalDate, BigDecimal> observed
    ) {
        Map<LocalDate, BigDecimal> filled = new LinkedHashMap<>();
        BigDecimal current = INITIAL_CAPITAL;
        LocalDate d = startDate;
        while (!d.isAfter(endDateInclusive)) {
            if (observed.containsKey(d)) {
                current = observed.get(d);
            }
            filled.put(d, current.setScale(SCALE, RoundingMode.HALF_UP));
            d = d.plusDays(1);
        }
        return Collections.unmodifiableMap(filled);
    }

    private static Map<ExitReason, Integer> initExitCountMap() {
        Map<ExitReason, Integer> m = new LinkedHashMap<>();
        for (ExitReason r : ExitReason.values()) {
            m.put(r, 0);
        }
        return m;
    }

    /**
     * 모든 백테스트 종료 직후 일별 자산곡선·누적 손익·최종 포지션의 회계 정합성을 검증한다.
     */
    private static void verifyAccountingInvariants(
            String coin, String armId, String costLabel,
            BigDecimal initialCapital, BigDecimal finalEquity, BigDecimal finalPosition,
            List<RoundTripRecord> trades, Map<LocalDate, BigDecimal> dailyEquity
    ) {
        if (finalPosition.abs().compareTo(new BigDecimal("0.00000001")) > 0) {
            throw new IllegalStateException(String.format(
                    "[%s %s %s] PERIOD_END 이후 잔여 포지션 존재: %s", coin, armId, costLabel, finalPosition));
        }
        BigDecimal lastDaily = dailyEquity.values().stream().reduce((a, b) -> b).orElse(initialCapital);
        if (lastDaily.subtract(finalEquity).abs().compareTo(ACCOUNTING_TOLERANCE) > 0) {
            throw new IllegalStateException(String.format(
                    "[%s %s %s] 일별 자산 말일값(%s) != finalEquity(%s)",
                    coin, armId, costLabel, lastDaily, finalEquity));
        }
        BigDecimal sumNetPnl = trades.stream()
                .map(RoundTripRecord::netPnl)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        BigDecimal expectedPnl = finalEquity.subtract(initialCapital);
        if (sumNetPnl.subtract(expectedPnl).abs().compareTo(ACCOUNTING_TOLERANCE) > 0) {
            throw new IllegalStateException(String.format(
                    "[%s %s %s] 왕복 netPnl 합계(%s) != (finalEquity - initial)(%s)",
                    coin, armId, costLabel, sumNetPnl, expectedPnl));
        }
    }
}
