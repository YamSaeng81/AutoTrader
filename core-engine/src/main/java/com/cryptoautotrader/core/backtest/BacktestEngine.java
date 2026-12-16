package com.cryptoautotrader.core.backtest;

import com.cryptoautotrader.core.metrics.MetricsCalculator;
import com.cryptoautotrader.core.metrics.PerformanceReport;
import com.cryptoautotrader.core.model.OrderSide;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.regime.MarketRegimeDetector;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.Ema200RegimeGate;
import com.cryptoautotrader.core.selector.RangeRegimeGate;
import com.cryptoautotrader.core.risk.EntryFilterGate;
import com.cryptoautotrader.core.risk.EntryFilterProfile;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import com.cryptoautotrader.core.risk.ExitRuleChecker.ExitCheck;
import com.cryptoautotrader.core.risk.ExitRuleChecker.StopLevels;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import com.cryptoautotrader.core.risk.ExitRuleOverrideParams;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.core.risk.VolTargetProfile;
import com.cryptoautotrader.core.risk.VolTargetSizing;
import com.cryptoautotrader.core.selector.CompositePresets;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 백테스팅 엔진
 * - Look-Ahead Bias 방지: 현재 캔들 close에서 신호, 다음 캔들 open에서 체결
 * - Fill Simulation 지원 (Market Impact + Partial Fill)
 * - 통합 리스크 관리: SL/TP 체크, 트레일링 스탑, 포지션 사이징
 *   (ExitRuleChecker — 실전매매와 동일 규칙)
 */
public class BacktestEngine {

    private static final int SCALE = 8;

    /** 동적 프로파일 진입 파라미터 기본값 — DynamicTradingService 와 동일. */
    private static final double DYNAMIC_SCAN_WEAK_THRESHOLD = 0.20;
    private static final double DYNAMIC_SCAN_STRONG_THRESHOLD = 0.40;
    private static final double DYNAMIC_SCAN_EMA_DAMPEN_FACTOR = 0.7;
    private static final long DYNAMIC_BLACK_SWAN_COOLDOWN_MINUTES = 240;

    /**
     * 전략에 넘기는 최근 봉 수 상한. 전체 이력을 전달하면 O(n²) 가 되므로 최근 N개로 고정한다.
     * Wilder ATR/ADX/RSI의 EMA는 200개 이후 수렴 오차 < 0.001% — 500은 충분한 여유.
     * 구간 예열({@link #runSegment})도 이 길이 − 1 개를 넘는 이력은 쓰이지 않는다.
     */
    public static final int MAX_LOOKBACK = 500;

    /**
     * 외부에서 생성한 Strategy를 직접 전달하는 오버로드.
     * CompositeStrategy, MultiTimeframeFilter 등 동적으로 조합한 전략에 사용한다.
     */
    public BacktestResult run(BacktestConfig config, List<Candle> candles, Strategy strategy) {
        return runWithStrategy(config, candles, strategy, 0);
    }

    /**
     * 이름으로 전략을 지정하는 표준 경로.
     *
     * <p>팩토리가 등록된 전략은 <b>실행마다 전체 트리를 새로 생성</b>한다. 이전에는
     * {@code StrategyRegistry.get()}으로 공유 인스턴스를 가져왔고 초기화도 하지 않아,
     * GRID의 activeLevels·MACD_STOCH_BB의 쿨다운·복합 전략 내부 레짐 감지기 상태가
     * 실행 사이에 남았다. 실행 순서에 따라 결과가 달라지고 병렬 백테스트가 서로 간섭했으며,
     * Walk-Forward에서는 IS에서 만들어진 상태가 OOS 시작점으로 넘어가 독립성을 훼손했다.
     *
     * <p>공유 객체에 resetState()만 부르는 방식으로는 병렬 실행 격리가 되지 않으므로
     * 새 인스턴스를 뽑는다.
     */
    public BacktestResult run(BacktestConfig config, List<Candle> candles) {
        return runSegment(config, candles, 0);
    }

    /**
     * 구간 예열 경로 — 2026-10-28 리뷰 12차 (G3).
     *
     * <p>{@code candles} 는 [구간 직전 이력 … | 구간 …] 이고, {@code tradeStart} 는 구간 첫 봉의 위치다.
     * 이전에는 Walk-Forward 가 구간만 잘라 넘겨, 구간마다 창이 0 봉부터 다시 자랐다 — 구간 첫 499봉은
     * 운영보다 짧은 이력으로 신호를 냈다(docs/D3_CALL_PATH_CHECK.md, BOLLINGER 최대 10% 불일치).
     *
     * <p>직전 이력은 <b>지표 이력으로만</b> 쓴다. 전략 호출·주문·수수료·포지션은 {@code tradeStart}
     * 부터이며, 체결은 다음 봉 시가이므로 모든 거래는 구간 안({@code tradeStart+1} 이후)에서만 생긴다.
     * 전략·자본·무보유 상태는 호출마다 새로 시작한다 — 앞 구간의 거래 상태는 넘어오지 않는다.
     * 이력이 부족하면(데이터 첫머리) 기존처럼 {@code minCandles} 까지 기다린다.
     *
     * <p>운영과 같아지는 것은 아니다. 운영은 시간 범위로 조회해 미완성 봉을 빼므로 닫힌 봉이 늘
     * 500개는 아니다. 이 경로는 <b>초기 이력 부족을 줄일</b> 뿐이다.
     */
    public BacktestResult runSegment(BacktestConfig config, List<Candle> candles, int tradeStart) {
        // 이름으로 찾기 전에 복합 프리셋 등록을 보장한다 — 클래스 로딩 순서에 의존하지 않는다.
        CompositePresets.ensureRegistered();
        String name = config.getStrategyName();
        Strategy strategy = StrategyRegistry.hasFactory(name)
                ? StrategyRegistry.createNew(name)
                : StrategyRegistry.get(name);
        return runWithStrategy(config, candles, strategy, tradeStart);
    }

    private BacktestResult runWithStrategy(BacktestConfig config, List<Candle> candles, Strategy strategy,
                                           int tradeStart) {
        if (tradeStart < 0 || (tradeStart > 0 && tradeStart >= candles.size())) {
            throw new IllegalArgumentException("tradeStart(" + tradeStart + ") 가 캔들 범위(" + candles.size() + ") 밖입니다");
        }
        MarketRegimeDetector regimeDetector = new MarketRegimeDetector();
        ExitRuleChecker exitChecker = new ExitRuleChecker(config.getExitRuleConfig());
        FillSimulator fillSimulator = config.isFillSimulationEnabled()
                ? new FillSimulator(config.getImpactFactor(), config.getFillRatio())
                : null;

        List<TradeRecord> trades = new ArrayList<>();
        BigDecimal capital = config.getInitialCapital();
        BigDecimal position = BigDecimal.ZERO; // 보유 수량
        BigDecimal entryPrice = BigDecimal.ZERO;
        Instant entryTime = null; // 최소보유시간 게이트(L-2)용 — 최초 진입 시각
        BigDecimal entryFee = BigDecimal.ZERO; // 매수 시 지불한 수수료 (SELL PnL 계산에 반영)
        BigDecimal cumulativePnl = BigDecimal.ZERO;
        BigDecimal pendingQuantity = BigDecimal.ZERO; // Partial Fill 이월 수량
        OrderSide pendingSide = null;

        // 리스크 관리 상태
        BigDecimal stopLossPrice = BigDecimal.ZERO;
        BigDecimal takeProfitPrice = BigDecimal.ZERO;
        int entryBarIndex = -1; // 진입 체결 봉(i+1) 인덱스 — 진입 이전 봉 고가로 트레일링하지 않도록 구분

        // 세션/요청별 청산 규칙 오버라이드(strategyParams) — LIVE/DYNAMIC/PAPER와 동일 파서 공유
        // 우선순위: strategyParams 명시 > BacktestConfig 명시 > 전략별 기본(DAILY_SMA20=true) > 단위테스트 하위호환(true)
        ExitRuleOverrideParams exitOverrides = ExitRuleOverrideParams.from(config.getStrategyParams());
        Boolean explicitSignalExit = exitOverrides.strategySignalExitEnabled() != null
                ? exitOverrides.strategySignalExitEnabled()
                : config.getStrategySignalExitEnabled();
        boolean signalExitEnabled = SignalExitGate.resolveEnabled(config.getStrategyName(), explicitSignalExit, true);
        BigDecimal minPnlForSell = exitOverrides.minPnlPctForSignalExitOr(
                config.getExitRuleConfig().getMinPnlPctForSignalExit());
        BigDecimal lossEscape = exitOverrides.lossEscapeThresholdPctOr(
                config.getExitRuleConfig().getLossEscapeThresholdPct());

        // 동적 프로파일 상태(손실 쿨다운 · 블랙스완 쿨다운)
        Instant lastLossExitAt = null;
        Instant lastBlackSwanBlockedAt = null;

        int minCandles = strategy.getMinimumCandleCount();
        // 평가 대상 봉 수 — 루프가 도는 봉 전부다. SL/TP·시간 청산·게이트로 전략 호출을 건너뛴 봉,
        // HOLD 인 봉도 센다. Walk-Forward 가 구간 길이를 보정하는 분모로 쓴다(시간 차로 추정하지 않는다
        // — 결측 봉이 있으면 달라진다).
        int evaluatedBars = 0;

        // BTC_MARKET_GUARD — 두 캔들 시리즈(대상 코인, BTC) 모두 시간 오름차순이므로
        // 투 포인터로 O(n+m)에 정렬 위치를 추적한다. btcCandles가 null이면 게이트 비활성.
        List<Candle> btcCandles = config.getBtcCandles();
        int btcPtr = -1;

        // 옵트인 진입 품질 필터(F1·F2·F3) — null이면 비활성(기존 v6 0% 영향).
        EntryFilterProfile entryFilter = config.getEntryFilterProfile() != null
                ? EntryFilterProfile.normalize(config.getEntryFilterProfile())
                : EntryFilterProfile.fromMap(config.getStrategyParams());
        List<Candle> btcMacroCandles = (entryFilter != null && entryFilter.blockBtcBearMacro())
                ? config.getEntryFilterBtcH1Candles()
                : null;
        int btcMacroPtr = -1;

        // 옵트인 역변동성 포지션 사이징(VT, H1 전용) — null이면 비활성(기존 v6 0% 영향).
        VolTargetProfile volTarget = config.getVolTargetProfile() != null
                ? VolTargetProfile.normalize(config.getVolTargetProfile())
                : VolTargetProfile.fromMap(config.getStrategyParams());

        for (int i = Math.max(minCandles, tradeStart); i < candles.size() - 1; i++) {
            evaluatedBars++;
            int windowStart = Math.max(0, i + 1 - MAX_LOOKBACK);
            List<Candle> window = candles.subList(windowStart, i + 1);
            Candle currentCandle = candles.get(i);
            Candle nextCandle = candles.get(i + 1);

            // Partial Fill 이월 처리
            if (pendingQuantity.compareTo(BigDecimal.ZERO) > 0 && fillSimulator != null) {
                BigDecimal maxFill = fillSimulator.calculateMaxFillQuantity(nextCandle.getVolume());
                BigDecimal fillQty = pendingQuantity.min(maxFill);
                BigDecimal impact = fillSimulator.calculateMarketImpact(fillQty, nextCandle.getVolume());
                BigDecimal executionPrice = applySlippage(nextCandle.getOpen(), pendingSide, config.getSlippagePct().add(impact));

                // 부분 청산이면 진입 수수료도 청산 비율만큼만 인식한다. 전액을 빼면 남은
                // 포지션이 나중에 청산될 때 같은 수수료를 다시 빼게 된다.
                BigDecimal consumedEntryFee = BigDecimal.ZERO;
                if (pendingSide == OrderSide.SELL && position.compareTo(BigDecimal.ZERO) > 0) {
                    consumedEntryFee = entryFee.multiply(fillQty)
                            .divide(position, SCALE, RoundingMode.HALF_UP);
                }

                TradeRecord trade = executeTrade(pendingSide, executionPrice, fillQty,
                        config.getFeePct(), config.getSlippagePct().add(impact),
                        "Partial Fill 이월", null, nextCandle, cumulativePnl, entryPrice, consumedEntryFee);

                trades.add(trade);
                pendingQuantity = pendingQuantity.subtract(fillQty);

                if (pendingSide == OrderSide.BUY) {
                    // 가중평균 진입가 재계산 — 단순 add 는 평균 매수단가 왜곡
                    BigDecimal newPosition = position.add(fillQty);
                    if (newPosition.compareTo(BigDecimal.ZERO) > 0) {
                        entryPrice = position.multiply(entryPrice)
                                .add(fillQty.multiply(executionPrice))
                                .divide(newPosition, SCALE, RoundingMode.HALF_UP);
                    }
                    position = newPosition;
                    entryFee = entryFee.add(trade.getFee());
                    capital = capital.subtract(executionPrice.multiply(fillQty)).subtract(trade.getFee());
                } else {
                    position = position.subtract(fillQty);
                    entryFee = entryFee.subtract(consumedEntryFee);
                    capital = capital.add(executionPrice.multiply(fillQty)).subtract(trade.getFee());
                }
                cumulativePnl = trade.getCumulativePnl();
            }

            // ── 봉 i 마감 시점 레짐 1회 감지 (운영 3엔진과 동일: MIN_CANDLE_COUNT 미만이면 null, 히스테리시스 없음) ──
            MarketRegime regime = window.size() >= MarketRegimeDetector.MIN_CANDLE_COUNT
                    ? regimeDetector.detectRaw(window) : null;
            String regimeName = regime != null ? regime.name() : null;

            // ── 봉 i 마감 시점 전략 신호 생성 (보유·미보유 모두 봉 i 마감 기준 평가) ──
            Map<String, Object> evalParams = new HashMap<>();
            if (config.isDynamicEntryProfile() && position.compareTo(BigDecimal.ZERO) == 0) {
                // DynamicTradingService SCANNING 경로와 동일한 기본 완화 파라미터 주입 후 세션값 덮어쓰기
                evalParams.put("weakThreshold", DYNAMIC_SCAN_WEAK_THRESHOLD);
                evalParams.put("strongThreshold", DYNAMIC_SCAN_STRONG_THRESHOLD);
                evalParams.put("emaFilterDampenFactor", DYNAMIC_SCAN_EMA_DAMPEN_FACTOR);
            }
            if (config.getStrategyParams() != null) {
                evalParams.putAll(config.getStrategyParams());
            }
            if (config.getCoinPair() != null) {
                evalParams.put("coinPair", config.getCoinPair());
            }
            // timeframe도 LIVE/DYNAMIC/PAPER와 동일하게 주입한다 (Wave0-F).
            if (config.getTimeframe() != null) {
                evalParams.put("timeframe", config.getTimeframe());
            }
            StrategySignal signal = strategy.evaluate(window, evalParams);
            if (config.isInvertSignals()) {
                signal = invert(signal);
            }

            // ── 포지션 보유 중: 시간 순서 엄격 준수 (Phase 0 Wave 1 B2 교정) ──────
            //   1) 직전 닫힌 봉(i) 고가로 트레일링 TP 갱신 (nextCandle 미래 참조 제거)
            //   2) 봉 i+1 시가 시점 TIME_STOP 체크 → 시가 체결
            //   3) 봉 i 마감 전략 SELL 체크 → 시가 체결 (장중 SL/TP·재진입 건너뜀)
            //   4) 봉 i+1 장중 OHLC 경로 SL/TP 체크
            if (position.compareTo(BigDecimal.ZERO) > 0) {
                // 1) 직전 마감 봉 고가 기준 트레일링 갱신 (진입 봉이 마감된 뒤부터 적용 — look-ahead 제거)
                if (i >= entryBarIndex) {
                    StopLevels updatedLevels = exitChecker.updateTrailingStops(
                            currentCandle.getHigh(), entryPrice, stopLossPrice, takeProfitPrice);
                    stopLossPrice = updatedLevels.getStopLossPrice();
                    takeProfitPrice = updatedLevels.getTakeProfitPrice();
                    if (config.getProfitTrailingProfile() != null) {
                        stopLossPrice = exitChecker.applyProfitTrailingSl(
                                config.getProfitTrailingProfile(), currentCandle.getHigh(),
                                entryPrice, stopLossPrice);
                    }
                }

                // 2) 시간 초과 청산 (TIME_STOP) — 봉 i+1 시작 시점 판정, 시가 체결
                if (ExitRuleFormula.shouldTimeStop(config.getMaxHoldHours(), entryTime, nextCandle.getTime())) {
                    long heldHours = Duration.between(entryTime, nextCandle.getTime()).toHours();

                    BigDecimal additionalSlippage = fillSimulator != null
                            ? fillSimulator.calculateMarketImpact(position, nextCandle.getVolume())
                            : BigDecimal.ZERO;
                    BigDecimal totalSlippage = config.getSlippagePct().add(additionalSlippage);
                    BigDecimal executionPrice = applySlippage(nextCandle.getOpen(), OrderSide.SELL, totalSlippage);

                    BigDecimal fee = executionPrice.multiply(position)
                            .multiply(config.getFeePct())
                            .divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);
                    BigDecimal pnl = executionPrice.subtract(entryPrice)
                            .multiply(position).subtract(fee).subtract(entryFee);
                    cumulativePnl = cumulativePnl.add(pnl);
                    capital = capital.add(executionPrice.multiply(position)).subtract(fee);

                    trades.add(TradeRecord.builder()
                            .side(OrderSide.SELL)
                            .price(executionPrice)
                            .quantity(position)
                            .fee(fee)
                            .slippage(totalSlippage)
                            .pnl(pnl)
                            .cumulativePnl(cumulativePnl)
                            .signalReason(String.format("시간 초과 청산 — 보유 %d시간 ≥ %d시간",
                                    heldHours, config.getMaxHoldHours()))
                            .marketRegime(regimeName)
                            .executedAt(nextCandle.getTime())
                            .build());

                    if (pnl.compareTo(BigDecimal.ZERO) < 0) {
                        lastLossExitAt = nextCandle.getTime();
                    }
                    position = BigDecimal.ZERO;
                    entryPrice = BigDecimal.ZERO;
                    entryTime = null;
                    entryFee = BigDecimal.ZERO;
                    stopLossPrice = BigDecimal.ZERO;
                    takeProfitPrice = BigDecimal.ZERO;
                    entryBarIndex = -1;
                    pendingQuantity = BigDecimal.ZERO;
                    pendingSide = null;
                    continue;
                }

                // 3) 봉 i 마감 전략 SELL 신호 → 게이트 통과 시 봉 i+1 시가 체결 (장중 SL/TP보다 우선)
                if (signalExitEnabled && signal.getAction() == StrategySignal.Action.SELL) {
                    long heldMinutes = entryTime != null
                            ? Duration.between(entryTime, nextCandle.getTime()).toMinutes() : Long.MAX_VALUE;
                    BigDecimal pnlPct = entryPrice.compareTo(BigDecimal.ZERO) > 0
                            ? currentCandle.getClose().subtract(entryPrice)
                                    .divide(entryPrice, 6, RoundingMode.HALF_UP)
                                    .multiply(BigDecimal.valueOf(100))
                            : BigDecimal.ZERO;
                    long effectiveMinHold = SignalExitGate.resolveMinHoldMinutes(
                            config.getTimeframe(),
                            config.getExitRuleConfig().getMinHoldMinutesForSignalExit());
                    SignalExitGate.Decision sellGate = SignalExitGate.decide(
                            heldMinutes, pnlPct,
                            effectiveMinHold,
                            minPnlForSell, lossEscape);
                    if (sellGate.allowed()) {
                        BigDecimal additionalSlippage = fillSimulator != null
                                ? fillSimulator.calculateMarketImpact(position, nextCandle.getVolume())
                                : BigDecimal.ZERO;
                        BigDecimal totalSlippage = config.getSlippagePct().add(additionalSlippage);
                        BigDecimal executionPrice = applySlippage(nextCandle.getOpen(), OrderSide.SELL, totalSlippage);
                        BigDecimal fee = executionPrice.multiply(position)
                                .multiply(config.getFeePct())
                                .divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);
                        BigDecimal pnl = executionPrice.subtract(entryPrice)
                                .multiply(position).subtract(fee).subtract(entryFee);
                        cumulativePnl = cumulativePnl.add(pnl);
                        capital = capital.add(executionPrice.multiply(position)).subtract(fee);

                        trades.add(TradeRecord.builder()
                                .side(OrderSide.SELL)
                                .price(executionPrice)
                                .quantity(position)
                                .fee(fee)
                                .slippage(totalSlippage)
                                .pnl(pnl)
                                .cumulativePnl(cumulativePnl)
                                .signalReason(signal.getReason())
                                .marketRegime(regimeName)
                                .executedAt(nextCandle.getTime())
                                .build());

                        if (pnl.compareTo(BigDecimal.ZERO) < 0) {
                            lastLossExitAt = nextCandle.getTime();
                        }
                        position = BigDecimal.ZERO;
                        entryPrice = BigDecimal.ZERO;
                        entryTime = null;
                        entryFee = BigDecimal.ZERO;
                        stopLossPrice = BigDecimal.ZERO;
                        takeProfitPrice = BigDecimal.ZERO;
                        entryBarIndex = -1;
                        pendingQuantity = BigDecimal.ZERO;
                        pendingSide = null;
                        continue; // 시가 청산 완료 — 봉 i+1 장중 SL/TP 및 재진입 건너뜀
                    }
                }

                // 4) 봉 i+1 장중 OHLC 경로 SL/TP 판정 (확정된 SL/TP 레벨 사용 — look-ahead 없음)
                ExitCheck exitCheck = exitChecker.checkCandleExitWithPath(
                        nextCandle.getOpen(), nextCandle.getHigh(), nextCandle.getLow(),
                        nextCandle.getClose(), stopLossPrice, takeProfitPrice);

                if (exitCheck.isShouldExit()) {
                    BigDecimal rawPrice = exitCheck.getExitPrice();
                    if (exitCheck.getType() == ExitRuleChecker.ExitType.STOP_LOSS
                            && nextCandle.getOpen().compareTo(stopLossPrice) < 0) {
                        rawPrice = nextCandle.getOpen();
                    } else if (exitCheck.getType() == ExitRuleChecker.ExitType.TAKE_PROFIT
                            && nextCandle.getOpen().compareTo(takeProfitPrice) > 0) {
                        rawPrice = nextCandle.getOpen();
                    }

                    BigDecimal additionalSlippage = fillSimulator != null
                            ? fillSimulator.calculateMarketImpact(position, nextCandle.getVolume())
                            : BigDecimal.ZERO;
                    BigDecimal totalSlippage = config.getSlippagePct().add(additionalSlippage);
                    BigDecimal executionPrice = applySlippage(rawPrice, OrderSide.SELL, totalSlippage);

                    BigDecimal fee = executionPrice.multiply(position)
                            .multiply(config.getFeePct())
                            .divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);
                    BigDecimal pnl = executionPrice.subtract(entryPrice)
                            .multiply(position).subtract(fee).subtract(entryFee);
                    cumulativePnl = cumulativePnl.add(pnl);
                    capital = capital.add(executionPrice.multiply(position)).subtract(fee);

                    String exitReason = exitCheck.getReason();
                    if (exitCheck.getType() == ExitRuleChecker.ExitType.STOP_LOSS
                            && ExitRuleChecker.isProfitTrailingExit(
                                    config.getProfitTrailingProfile(), stopLossPrice, entryPrice)) {
                        exitReason = "트레일링 익절(TRAILING_STOP) — " + exitReason;
                    }
                    if (exitCheck.isAmbiguous()) {
                        exitReason = "[AMBIGUOUS:SL+TP] " + exitReason;
                    }

                    trades.add(TradeRecord.builder()
                            .side(OrderSide.SELL)
                            .price(executionPrice)
                            .quantity(position)
                            .fee(fee)
                            .slippage(totalSlippage)
                            .pnl(pnl)
                            .cumulativePnl(cumulativePnl)
                            .signalReason(exitReason)
                            .marketRegime(regimeName)
                            .executedAt(nextCandle.getTime())
                            .build());

                    if (pnl.compareTo(BigDecimal.ZERO) < 0) {
                        lastLossExitAt = nextCandle.getTime();
                    }
                    position = BigDecimal.ZERO;
                    entryPrice = BigDecimal.ZERO;
                    entryTime = null;
                    entryFee = BigDecimal.ZERO;
                    stopLossPrice = BigDecimal.ZERO;
                    takeProfitPrice = BigDecimal.ZERO;
                    entryBarIndex = -1;
                    pendingQuantity = BigDecimal.ZERO;
                    pendingSide = null;
                }
                continue; // 보유 중에는 신규 진입 불가
            }

            // ── 미보유 중: 진입 관문 평가 및 BUY 체결 (다음 캔들 open) ──────
            // BTC_MARKET_GUARD — 체결 시점(nextCandle.open)에 이미 종료된 BTC 캔들만 본다.
            boolean btcGatePass = true;
            if (btcCandles != null && !btcCandles.isEmpty()) {
                Duration candleInterval = Duration.between(currentCandle.getTime(), nextCandle.getTime());
                Instant lastClosedStart = nextCandle.getTime().minus(candleInterval);
                while (btcPtr + 1 < btcCandles.size()
                        && !btcCandles.get(btcPtr + 1).getTime().isAfter(lastClosedStart)) {
                    btcPtr++;
                }
                if (btcPtr >= 0) {
                    int btcWindowStart = Math.max(0, btcPtr + 1 - 200);
                    List<Candle> btcWindow = btcCandles.subList(btcWindowStart, btcPtr + 1);
                    btcGatePass = !com.cryptoautotrader.core.selector.BtcMarketGuard.check(btcWindow).triggered();
                }
            }

            if (signal.getAction() != StrategySignal.Action.BUY
                    || pendingQuantity.compareTo(BigDecimal.ZERO) != 0) {
                continue;
            }

            boolean rangeGatePass = !(regime == MarketRegime.RANGE && RangeRegimeGate.isBlocked(config.getStrategyName()));

            // EMA200 게이트: 기본 모드는 이분법 차단, 동적 프로파일은 3단계 감액(1.0 / 0.5 / 0.0)
            BigDecimal ema200SizeMult;
            if (Ema200RegimeGate.isExempt(config.getStrategyName())) {
                ema200SizeMult = BigDecimal.ONE;
            } else if (config.isDynamicEntryProfile()) {
                ema200SizeMult = Ema200RegimeGate.buySizeMultiplier(window, config.getEma200BuyMarginPct());
            } else {
                ema200SizeMult = Ema200RegimeGate.allowsBuy(window, config.getCoinPair())
                        ? BigDecimal.ONE : BigDecimal.ZERO;
            }

            // 손실 청산 후 쿨다운 (동적 프로파일 전용)
            boolean lossCooldownPass = !config.isDynamicEntryProfile()
                    || config.getLossCooldownMinutes() <= 0
                    || lastLossExitAt == null
                    || Duration.between(lastLossExitAt, nextCandle.getTime()).toMinutes() >= config.getLossCooldownMinutes();

            if (!rangeGatePass || !btcGatePass
                    || ema200SizeMult.signum() == 0
                    || !lossCooldownPass) {
                continue;
            }

            // BLACK_SWAN_GUARD: DynamicTradingService 와 동일 순서 — 앞선 관문(RANGE/BTC/EMA200/쿨다운)을
            // 통과한 진입 후보에 대해서만 판정하고 블랙스완 쿨다운을 기록한다.
            BigDecimal blackSwanSizeMult = BigDecimal.ONE;
            if (config.isBlackSwanGateEnabled()) {
                if (config.isDynamicEntryProfile()) {
                    boolean inBsCooldown = lastBlackSwanBlockedAt != null
                            && Duration.between(lastBlackSwanBlockedAt, currentCandle.getTime()).toMinutes()
                            < DYNAMIC_BLACK_SWAN_COOLDOWN_MINUTES;
                    if (inBsCooldown) {
                        blackSwanSizeMult = BigDecimal.ZERO;
                    } else {
                        BlackSwanGuard.EntryGate bsGate = BlackSwanGuard.entryGate(window);
                        if (bsGate.blocked()) {
                            lastBlackSwanBlockedAt = currentCandle.getTime();
                            blackSwanSizeMult = BigDecimal.ZERO;
                        } else {
                            blackSwanSizeMult = bsGate.sizeMultiplier();
                        }
                    }
                } else if (BlackSwanGuard.check(window).triggered()) {
                    blackSwanSizeMult = BigDecimal.ZERO;
                }
            }

            if (blackSwanSizeMult.signum() == 0) {
                continue;
            }

            // 옵트인 진입 품질 게이트(F1·F2·F3) — 기존 관문 전부 통과 뒤, 사이징 직전, BUY만 평가.
            // F1 BTC H1 포인터는 "BTC 봉 시작 + 1h <= 체결 시각(nextCandle.time)" 조건으로만 전진해
            // 타임프레임이 달라도(예: M15 + H1) 미래 봉을 절대 참조하지 않는다(Look-ahead Zero).
            if (entryFilter != null) {
                List<Candle> btcMacroSlice = null;
                if (btcMacroCandles != null && !btcMacroCandles.isEmpty()) {
                    Instant execTime = nextCandle.getTime();
                    while (btcMacroPtr + 1 < btcMacroCandles.size()
                            && !btcMacroCandles.get(btcMacroPtr + 1).getTime().plus(Duration.ofHours(1)).isAfter(execTime)) {
                        btcMacroPtr++;
                    }
                    if (btcMacroPtr >= 0) {
                        int startIdx = Math.max(0, btcMacroPtr + 1 - EntryFilterGate.BTC_LONG_SMA_BARS);
                        btcMacroSlice = btcMacroCandles.subList(startIdx, btcMacroPtr + 1);
                    }
                }
                if (!EntryFilterGate.check(entryFilter, window, btcMacroSlice, nextCandle.getTime()).allowed()) {
                    continue;
                }
            }

            // 손절폭(%) — 실전 세 엔진과 동일한 공식 + 세션 오버라이드 반영
            BigDecimal estimatedEntry = nextCandle.getOpen();
            BigDecimal slDistancePct = ExitRuleFormula.resolveStopLossPct(
                    config.resolveStopLossFloorPct(), window, estimatedEntry,
                    exitOverrides.slAtrMultiplierOr(ExitRuleFormula.defaultSlAtrMultiplier()));

            // 포지션 사이징 (+ 동적 프로파일 감액 배수 + 옵트인 역변동성 사이징 반영)
            BigDecimal investAmount = exitChecker.calculateInvestAmount(capital, capital, slDistancePct);
            BigDecimal sizeMult = ema200SizeMult.multiply(blackSwanSizeMult);
            if (volTarget != null) {
                sizeMult = sizeMult.multiply(VolTargetSizing.scale(volTarget, window));
            }
            if (sizeMult.compareTo(BigDecimal.ONE) < 0 && investAmount.compareTo(BigDecimal.ZERO) > 0) {
                investAmount = investAmount.multiply(sizeMult).setScale(0, RoundingMode.DOWN);
                BigDecimal minOrder = config.getExitRuleConfig().getMinInvestAmount();
                if (investAmount.compareTo(minOrder) < 0) {
                    // DynamicTradingService 와 정렬: 가용 자본이 최소 주문 이상이면 최소 주문으로 끌어올림
                    investAmount = (config.isDynamicEntryProfile() && capital.compareTo(minOrder) >= 0)
                            ? minOrder : BigDecimal.ZERO;
                }
            }
            if (investAmount.compareTo(BigDecimal.ZERO) == 0) {
                continue; // 최소 투자 금액 미달
            }

            if (nextCandle.getOpen() == null || nextCandle.getOpen().compareTo(BigDecimal.ZERO) <= 0) {
                continue; // 다음 봉 시가가 없거나 0 이하 — 0 나눗셈 대신 진입을 건너뛴다
            }
            BigDecimal orderQuantity = investAmount.divide(nextCandle.getOpen(), SCALE, RoundingMode.HALF_UP);

            BigDecimal additionalSlippage = BigDecimal.ZERO;
            if (fillSimulator != null) {
                additionalSlippage = fillSimulator.calculateMarketImpact(orderQuantity, nextCandle.getVolume());
                if (fillSimulator.isPartialFill(orderQuantity, nextCandle.getVolume())) {
                    BigDecimal maxFill = fillSimulator.calculateMaxFillQuantity(nextCandle.getVolume());
                    pendingQuantity = orderQuantity.subtract(maxFill);
                    pendingSide = OrderSide.BUY;
                    orderQuantity = maxFill;
                }
            }

            BigDecimal totalSlippage = config.getSlippagePct().add(additionalSlippage);
            BigDecimal executionPrice = applySlippage(nextCandle.getOpen(), OrderSide.BUY, totalSlippage);
            BigDecimal fee = executionPrice.multiply(orderQuantity)
                    .multiply(config.getFeePct())
                    .divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);

            position = orderQuantity;
            entryPrice = executionPrice;
            entryTime = nextCandle.getTime();
            entryFee = fee;
            entryBarIndex = i + 1;
            capital = capital.subtract(executionPrice.multiply(orderQuantity)).subtract(fee);

            // SL/TP 초기값 — 실전 세 엔진과 동일한 규칙 + 세션 오버라이드 반영
            BigDecimal atrStopLossPrice = executionPrice.multiply(BigDecimal.ONE.subtract(
                            slDistancePct.divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP)))
                    .setScale(SCALE, RoundingMode.HALF_DOWN);
            stopLossPrice = (!exitOverrides.hasSlTpOverride() && signal.getSuggestedStopLoss() != null)
                    ? signal.getSuggestedStopLoss().min(atrStopLossPrice)
                    : atrStopLossPrice;
            takeProfitPrice = ExitRuleFormula.resolveTakeProfitPrice(executionPrice, stopLossPrice,
                    signal.getSuggestedTakeProfit(),
                    exitOverrides.tpRrMultiplierOr(ExitRuleFormula.defaultTpRrMultiplier()));

            trades.add(TradeRecord.builder()
                    .side(OrderSide.BUY)
                    .price(executionPrice)
                    .quantity(orderQuantity)
                    .fee(fee)
                    .slippage(totalSlippage)
                    .pnl(BigDecimal.ZERO)
                    .cumulativePnl(cumulativePnl)
                    .signalReason(signal.getReason())
                    .marketRegime(regimeName)
                    .executedAt(nextCandle.getTime())
                    .build());

            // 진입 봉(nextCandle) 장중 SL/TP 판정 — 시가 진입 직후 같은 봉 안에서 SL/TP에 도달한 경우 반영
            if (pendingQuantity.compareTo(BigDecimal.ZERO) == 0) {
                BigDecimal effectiveHigh = nextCandle.getHigh().max(executionPrice);
                BigDecimal effectiveLow = nextCandle.getLow().min(executionPrice);
                ExitCheck entryBarExit = exitChecker.checkCandleExitWithPath(
                        executionPrice, effectiveHigh, effectiveLow,
                        nextCandle.getClose(), stopLossPrice, takeProfitPrice);
                if (entryBarExit.isShouldExit()) {
                    BigDecimal rawExitPrice = entryBarExit.getExitPrice();
                    BigDecimal exitImpact = fillSimulator != null
                            ? fillSimulator.calculateMarketImpact(position, nextCandle.getVolume())
                            : BigDecimal.ZERO;
                    BigDecimal exitSlippage = config.getSlippagePct().add(exitImpact);
                    BigDecimal exitExecPrice = applySlippage(rawExitPrice, OrderSide.SELL, exitSlippage);
                    BigDecimal exitFee = exitExecPrice.multiply(position)
                            .multiply(config.getFeePct())
                            .divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);
                    BigDecimal exitPnl = exitExecPrice.subtract(entryPrice)
                            .multiply(position).subtract(exitFee).subtract(entryFee);
                    cumulativePnl = cumulativePnl.add(exitPnl);
                    capital = capital.add(exitExecPrice.multiply(position)).subtract(exitFee);

                    String exitReason = entryBarExit.getReason();
                    if (entryBarExit.isAmbiguous()) {
                        exitReason = "[AMBIGUOUS:SL+TP] " + exitReason;
                    }

                    trades.add(TradeRecord.builder()
                            .side(OrderSide.SELL)
                            .price(exitExecPrice)
                            .quantity(position)
                            .fee(exitFee)
                            .slippage(exitSlippage)
                            .pnl(exitPnl)
                            .cumulativePnl(cumulativePnl)
                            .signalReason(exitReason)
                            .marketRegime(regimeName)
                            .executedAt(nextCandle.getTime())
                            .build());

                    if (exitPnl.compareTo(BigDecimal.ZERO) < 0) {
                        lastLossExitAt = nextCandle.getTime();
                    }
                    position = BigDecimal.ZERO;
                    entryPrice = BigDecimal.ZERO;
                    entryTime = null;
                    entryFee = BigDecimal.ZERO;
                    stopLossPrice = BigDecimal.ZERO;
                    takeProfitPrice = BigDecimal.ZERO;
                    entryBarIndex = -1;
                }
            }
        }

        // ── 기간 종료 시 미청산 포지션 강제청산 ──────────────────────────────
        //
        // 이전에는 청산된 SELL 거래만으로 metrics 를 계산하고, 열린 포지션은 unrealizedPnl /
        // finalEquity 에만 반영했다. 그 결과 **표시되는 finalEquity 와 전략 순위·Walk-Forward
        // 판정에 쓰는 totalReturn 이 서로 다른 손익 범위를 재고 있었다** — totalReturn 이 0 이나
        // 양수인데 finalEquity 는 초기자본보다 낮은 상태가 가능했다. 창마다 자본을 초기화하는
        // Walk-Forward 는 종료 시점의 미청산 손실을 매 창 버려, 오래 들고 버티는 전략에 유리하게
        // 편향된다.
        //
        // 마지막 종가로 청산하되 수수료·슬리피지를 실제 청산과 동일하게 적용한다. 청산을
        // '없던 일'로 하면 비용 없이 탈출하는 셈이 되어 또 다른 편향이 생긴다.
        BigDecimal unrealizedPnl = BigDecimal.ZERO;
        if (position.compareTo(BigDecimal.ZERO) > 0 && !candles.isEmpty()) {
            Candle lastCandle = candles.get(candles.size() - 1);
            BigDecimal exitPrice = applySlippage(lastCandle.getClose(), OrderSide.SELL, config.getSlippagePct());

            TradeRecord forcedExit = executeTrade(OrderSide.SELL, exitPrice, position,
                    config.getFeePct(), config.getSlippagePct(),
                    "기간 종료 강제청산 (mark-to-market)", null, lastCandle, cumulativePnl, entryPrice, entryFee);

            trades.add(forcedExit);
            cumulativePnl = forcedExit.getCumulativePnl();
            capital = capital.add(exitPrice.multiply(position)).subtract(forcedExit.getFee());
            // 진입 수수료는 이미 forcedExit.pnl 에 반영돼 있다. 여기서 또 빼면 이중 차감이다.
            unrealizedPnl = forcedExit.getPnl().setScale(SCALE, RoundingMode.HALF_UP);
            entryFee = BigDecimal.ZERO;
            position = BigDecimal.ZERO;
        }

        // 강제청산 이후이므로 열린 포지션은 없다. 두 값이 같은 손익 범위를 재도록 맞춘다.
        PerformanceReport metrics = MetricsCalculator.calculate(trades, config.getInitialCapital());
        BigDecimal openPositionValue = BigDecimal.ZERO;
        BigDecimal finalEquity = capital.setScale(SCALE, RoundingMode.HALF_UP);

        return BacktestResult.builder()
                .config(config)
                .trades(trades)
                .metrics(metrics)
                .unrealizedPnl(unrealizedPnl)
                .openPositionValue(openPositionValue)
                .finalEquity(finalEquity)
                .evaluatedBars(evaluatedBars)
                .warmupBars(tradeStart)
                .build();
    }

    /**
     * 전략 신호의 방향만 뒤집는다 (BUY↔SELL, HOLD는 유지) — {@link BacktestConfig#isInvertSignals()} 전용.
     *
     * <p>reason에 접두어를 붙여 거래 로그에서 반전 실험임을 식별할 수 있게 한다.
     * confidence 등 나머지 필드는 그대로 보존한다.
     */
    private StrategySignal invert(StrategySignal signal) {
        StrategySignal.Action inverted = switch (signal.getAction()) {
            case BUY -> StrategySignal.Action.SELL;
            case SELL -> StrategySignal.Action.BUY;
            default -> signal.getAction();
        };
        if (inverted == signal.getAction()) {
            return signal;
        }
        return signal.toBuilder()
                .action(inverted)
                .reason("[반전] " + signal.getReason())
                .build();
    }

    private BigDecimal applySlippage(BigDecimal price, OrderSide side, BigDecimal slippagePct) {
        BigDecimal slippageMult = slippagePct.divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);
        if (side == OrderSide.BUY) {
            return price.multiply(BigDecimal.ONE.add(slippageMult)).setScale(SCALE, RoundingMode.HALF_UP);
        } else {
            return price.multiply(BigDecimal.ONE.subtract(slippageMult)).setScale(SCALE, RoundingMode.HALF_UP);
        }
    }

    private TradeRecord executeTrade(OrderSide side, BigDecimal price, BigDecimal quantity,
                                     BigDecimal feePct, BigDecimal slippage, String reason,
                                     String regime, Candle candle, BigDecimal cumulativePnl,
                                     BigDecimal entryPrice, BigDecimal entryFee) {
        BigDecimal fee = price.multiply(quantity).multiply(feePct).divide(BigDecimal.valueOf(100), SCALE, RoundingMode.HALF_UP);
        // SELL 의 순손익은 **진입·청산 수수료를 모두 뺀** 값이다 — 운영(DYNAMIC/PAPER)의
        // realizedPnl 이 그 정의이므로 백테스트도 같아야 한다. 진입 수수료를 빼지 않으면
        // 거래가 잦은 전략일수록 실전보다 유리하게 평가된다.
        BigDecimal pnl = side == OrderSide.SELL
                ? price.subtract(entryPrice).multiply(quantity).subtract(fee).subtract(entryFee)
                : BigDecimal.ZERO;
        return TradeRecord.builder()
                .side(side)
                .price(price)
                .quantity(quantity)
                .fee(fee)
                .slippage(slippage)
                .pnl(pnl)
                .cumulativePnl(cumulativePnl.add(pnl))
                .signalReason(reason)
                .marketRegime(regime)
                .executedAt(candle.getTime())
                .build();
    }
}
