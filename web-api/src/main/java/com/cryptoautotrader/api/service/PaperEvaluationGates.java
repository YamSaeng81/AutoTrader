package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.core.selector.Ema200RegimeGate;
import com.cryptoautotrader.core.selector.RangeRegimeGate;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategySignal;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.function.Function;

/**
 * PaperTradingService Phase 3 (설계서 §2 Phase 3) — runSessionStrategy 판단 게이트 체인.
 *
 * <p>원문(6085b83b 줄 792~1039)의 판단 순서·차단 사유 문자열을 한 글자도 바꾸지 않고 단계 함수로 나눴다.
 * 차단 사유는 FE {@code formatBlockedReasonLabel}·{@code BlockedReasonNormalizer} 계약이다. 청산·저장 실행은
 * 호출자(서비스·{@link PaperExecutionEngine})가 맡고, 이 컴포넌트는 판정과 전략 로그 저장만 한다.</p>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class PaperEvaluationGates {

    // PaperTradingService 의 LIVE 정렬 상수와 같은 출처(ExitRuleConfig.defaults()).
    private static final long MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit();
    private static final BigDecimal MIN_PNL_PCT_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinPnlPctForSignalExit();
    private static final BigDecimal LOSS_ESCAPE_THRESHOLD =
            ExitRuleConfig.defaults().getLossEscapeThresholdPct();

    private final RulesetRegistry rulesetRegistry;
    private final StrategyLogRepository strategyLogRepo;
    private final RiskManagementService riskManagementService;

    private com.cryptoautotrader.core.risk.ExitRuleChecker exitChecker() {
        return riskManagementService.getExitRuleChecker();
    }

    // ── 1. 진입 게이트 ────────────────────────────────────────────────

    public record EntryGateOutcome(StrategySignal signal, boolean ema200Pass) {
    }

    /**
     * 진입 게이트 5단계 — EMA200 → RANGE → BLACK_SWAN → BTC_MARKET_GUARD → ENTRY_FILTER_GATE.
     *
     * @param nowRef              ENTRY_FILTER 판단 시각 (호출자: aligned ? judgeNow() : Instant.now())
     * @param btcH1MacroSupplier  F1 용 BTC H1 닫힌 봉 (호출자: closedCandleSliceAt(fetchBtcH1MacroCandles(aligned, t), "H1", t))
     */
    public EntryGateOutcome applyEntryGates(VirtualBalanceEntity session, String coinPair, boolean aligned, boolean h4Trend,
                                            List<Candle> evalCandles, MarketRegime preEvalRegime,
                                            BlackSwanGuard.Result blackSwanGuard, BtcMarketGuard.Result btcMarketGuard,
                                            StrategySignal rawSignal, Instant nowRef,
                                            Function<Instant, List<Candle>> btcH1MacroSupplier) {
        Long sessionId = session.getId();
        String strategyName = session.getStrategyName();
        StrategySignal signal = rawSignal;

        // ── 진입 게이트 4종 (LIVE와 동일 순서; H4_TREND_EXPANSION은 자체 BTC·개별 EMA180 레짐 사용으로 우회) ──
        boolean ema200Pass = h4Trend
                || Ema200RegimeGate.isExempt(strategyName)
                || Ema200RegimeGate.allowsBuy(evalCandles, coinPair);
        if (signal.getAction() == StrategySignal.Action.BUY && !ema200Pass) {
            signal = StrategySignal.hold("EMA200 레짐 필터 — 현재가 EMA200 이하");
        }

        if (!h4Trend && preEvalRegime == MarketRegime.RANGE
                && signal.getAction() == StrategySignal.Action.BUY
                && RangeRegimeGate.isBlocked(strategyName)) {
            signal = StrategySignal.hold("RANGE 레짐 — 추세 추종 전략 횡보장 신규 진입 차단");
        }

        if (!h4Trend && signal.getAction() == StrategySignal.Action.BUY && blackSwanGuard.triggered()) {
            signal = StrategySignal.hold("BLACK_SWAN_GUARD 발동 — " + blackSwanGuard.reason());
        }

        if (!h4Trend) {
            if (aligned) {
                // LIVE 와 같다 — 판정 불가도 진입을 막는다(blocksEntry).
                if (signal.getAction() == StrategySignal.Action.BUY && btcMarketGuard.blocksEntry()) {
                    String what = btcMarketGuard.unknown() ? "판정 불가" : "발동";
                    signal = StrategySignal.hold("BTC_MARKET_GUARD " + what + " — " + btcMarketGuard.reason());
                }
            } else if (signal.getAction() == StrategySignal.Action.BUY && btcMarketGuard.triggered()) {
                signal = StrategySignal.hold("BTC_MARKET_GUARD 발동 — " + btcMarketGuard.reason());
            }
        }

        // 옵트인 진입 품질 게이트(F1·F2·F3) — 기존 관문 전부 통과 뒤, 닫힌 봉(evalCandles)으로 BUY만 평가.
        var entryFilter = com.cryptoautotrader.core.risk.EntryFilterProfile.fromMap(session.getStrategyParams());
        if (!h4Trend && entryFilter != null && signal.getAction() == StrategySignal.Action.BUY) {
            List<Candle> btcH1Macro = entryFilter.blockBtcBearMacro()
                    ? btcH1MacroSupplier.apply(nowRef)
                    : null;
            var efRes = com.cryptoautotrader.core.risk.EntryFilterGate.check(entryFilter, evalCandles, btcH1Macro, nowRef);
            if (!efRes.allowed()) {
                log.info("모의투자 ENTRY_FILTER_GATE 차단 (sessionId={}, {}): {}",
                        sessionId, coinPair, efRes.reason());
                signal = StrategySignal.hold(efRes.reason());
            }
        }
        return new EntryGateOutcome(signal, ema200Pass);
    }

    // ── 2. 전략 로그 저장 ─────────────────────────────────────────────

    /** 평가된 신호의 전략 로그 저장 — 실패하면 warn 후 null (원문과 같다). */
    public StrategyLogEntity saveEvaluatedSignalLog(VirtualBalanceEntity session, String coinPair, StrategySignal signal,
                                                    MarketRegime preEvalRegime, List<Candle> evalCandles,
                                                    boolean lastCandleClosed, Instant closedCandleTime,
                                                    boolean ema200Pass, BigDecimal currentPrice) {
        try {
            BigDecimal conf = (signal.getAction() != StrategySignal.Action.HOLD)
                    ? signal.getStrength().divide(BigDecimal.valueOf(100), 4, RoundingMode.HALF_UP)
                    : null;
            StrategyLogEntity logEntity = StrategyLogEntity.builder()
                    .rulesetHash(rulesetRegistry.hashFor(session))
                    .strategyName(session.getStrategyName())
                    .coinPair(coinPair)
                    .timeframe(session.getTimeframe())
                    .signal(signal.getAction().name())
                    .reason(signal.getReason())
                    .marketRegime(preEvalRegime != null ? preEvalRegime.name() : null)
                    // FD13 (2026-12-16): 이미 계산한 ema200Pass 를 누락 없이 기록한다.
                    .indicatorsJson(com.cryptoautotrader.api.util.IndicatorSnapshot.of(
                            evalCandles, lastCandleClosed, closedCandleTime, ema200Pass))
                    .sessionType("PAPER")
                    .sessionId(session.getId())
                    // signalPrice 누락 시 SignalQualityService 사후 평가(4h/24h)에서 영구 제외된다.
                    .signalPrice(currentPrice)
                    .confidenceScore(conf)
                    .build();
            return strategyLogRepo.save(logEntity);
        } catch (Exception e) {
            log.warn("전략 로그 저장 실패: {}", e.getMessage());
            return null;
        }
    }

    // ── 3. 키 없는 기존 PAPER 가격 청산 ───────────────────────────────

    public record LegacyExitDecision(boolean shouldExit, String reason, ExitReason exitReason) {
        static final LegacyExitDecision NONE = new LegacyExitDecision(false, null, null);
    }

    /**
     * 키 없는 기존 PAPER(522~587 전향 검증 66세션) — 581994e6 원래 순서:
     * 트레일링 갱신 → checkPriceExit → 이익 구간 트레일링 SL 갱신 → TIME_STOP. 청산 실행은 호출자 몫이다.
     */
    public LegacyExitDecision evaluateLegacyPriceExit(VirtualBalanceEntity session, PaperPositionEntity pos,
                                                      BigDecimal currentPrice, PaperPositionRepository posRepo) {
        Long sessionId = session.getId();
        String coinPair = session.getCoinPair();
        if (pos.getStopLossPrice() != null && pos.getTakeProfitPrice() != null && pos.getEntryPrice() != null) {
            var updatedLevels = exitChecker().updateTrailingStops(
                    currentPrice, pos.getEntryPrice(),
                    pos.getStopLossPrice(), pos.getTakeProfitPrice());
            if (updatedLevels.getStopLossPrice().compareTo(pos.getStopLossPrice()) != 0
                    || updatedLevels.getTakeProfitPrice().compareTo(pos.getTakeProfitPrice()) != 0) {
                pos.setStopLossPrice(updatedLevels.getStopLossPrice());
                pos.setTakeProfitPrice(updatedLevels.getTakeProfitPrice());
                posRepo.save(pos);
            }
        }

        var profitTrailing = ExitRuleOverrides.from(session.getStrategyParams()).profitTrailingProfile();
        var exitCheck = exitChecker().checkPriceExit(
                currentPrice, pos.getStopLossPrice(), pos.getTakeProfitPrice());
        if (exitCheck.isShouldExit()) {
            boolean isTrailingExit = exitCheck.getType() == com.cryptoautotrader.core.risk.ExitRuleChecker.ExitType.STOP_LOSS
                    && com.cryptoautotrader.core.risk.ExitRuleChecker.isProfitTrailingExit(
                            profitTrailing, pos.getStopLossPrice(), pos.getAvgPrice());
            ExitReason reason = isTrailingExit ? ExitReason.TRAILING_STOP : ExitReason.from(exitCheck.getType());
            String desc = isTrailingExit ? "트레일링 익절 — " + exitCheck.getReason() : exitCheck.getReason();
            log.warn("모의투자 {} (sessionId={}): {} 현재가={}",
                    desc, sessionId, coinPair, currentPrice);
            return new LegacyExitDecision(true, desc, reason);
        }
        // 옵트인 이익 구간 전용 트레일링 SL (I6: 이번 틱 판정 이후 갱신 → 다음 틱부터 적용)
        if (profitTrailing != null && pos.getAvgPrice() != null) {
            BigDecimal trailedSl = exitChecker().applyProfitTrailingSl(
                    profitTrailing, currentPrice, pos.getAvgPrice(), pos.getStopLossPrice());
            if (trailedSl != null && (pos.getStopLossPrice() == null
                    || trailedSl.compareTo(pos.getStopLossPrice()) > 0)) {
                pos.setStopLossPrice(trailedSl);
                posRepo.save(pos);
            }
        }

        // time stop — LIVE와 동일하게 ExitRuleCalculator로 판정. 기본 비활성(0)이라
        // 명시적으로 켠 세션에만 영향을 준다.
        if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
            long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
            log.warn("모의투자 시간 초과 청산 (sessionId={}): {} 보유 {}h ≥ {}h",
                    sessionId, coinPair, heldHours, session.getMaxHoldHours());
            return new LegacyExitDecision(true, String.format(
                    "시간 초과 청산 — 보유 %d시간 ≥ %d시간", heldHours, session.getMaxHoldHours()),
                    ExitReason.TIME_STOP);
        }
        return LegacyExitDecision.NONE;
    }

    // ── 4. 전략 SELL 판정 ─────────────────────────────────────────────

    public record SellGateDecision(boolean shouldClose, String closeReason, String blockedReason) {
    }

    /**
     * 전략 SELL 신호 청산 판정 — 청산이면 closeReason(주문 사유), 차단이면 blockedReason(신호 품질 사유).
     *
     * @param nowRef 보유시간 기준 시각 (호출자: aligned ? judgeNow() : Instant.now())
     */
    public SellGateDecision evaluateSellSignal(VirtualBalanceEntity session, PaperPositionEntity pos, BigDecimal currentPrice,
                                               StrategySignal finalSignal, boolean aligned, boolean h4Trend,
                                               boolean strategySignalExitEnabled, Instant nowRef) {
        String strategyName = session.getStrategyName();
        long heldMinutes = pos.getOpenedAt() != null
                ? Duration.between(pos.getOpenedAt(), nowRef).toMinutes()
                : Long.MAX_VALUE;
        BigDecimal heldPnlPct = (pos.getAvgPrice() != null
                && pos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                ? currentPrice.subtract(pos.getAvgPrice())
                        .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                        .multiply(BigDecimal.valueOf(100))
                        .setScale(3, RoundingMode.HALF_UP)
                : BigDecimal.ZERO;

        if (h4Trend) {
            // Next Alpha #6: SignalExitGate 본전 차단·최소 보유 우회 — 전략 LL24/Chandelier SELL 을 그대로 실행한다.
            return new SellGateDecision(true, String.format("전략 신호: %s -- %s (pnl=%s%%)",
                    strategyName, finalSignal.getReason(), heldPnlPct.toPlainString()), null);
        }
        long effectiveMinHold;
        BigDecimal minPnlForSell;
        BigDecimal lossEscape;
        if (aligned) {
            ExitRuleOverrides sellOverrides = ExitRuleOverrides.from(session.getStrategyParams());
            if (!sellOverrides.resolveStrategySignalExitEnabled(strategyName, strategySignalExitEnabled)) {
                return new SellGateDecision(false, null,
                        String.format("전략 SELL 청산 비활성화 (pnl=%s%%) — TP/SL/TIME_STOP 만 사용",
                                heldPnlPct.toPlainString()));
            }
            minPnlForSell = sellOverrides.minPnlPctForSignalExitOr(MIN_PNL_PCT_FOR_SIGNAL_EXIT);
            lossEscape = sellOverrides.lossEscapeThresholdPctOr(LOSS_ESCAPE_THRESHOLD);
            effectiveMinHold = SignalExitGate.resolveMinHoldMinutes(
                    session.getTimeframe(), MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT);
        } else {
            minPnlForSell = MIN_PNL_PCT_FOR_SIGNAL_EXIT;
            lossEscape = LOSS_ESCAPE_THRESHOLD;
            effectiveMinHold = MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT;
        }
        // 판정은 SignalExitGate 공용 (2026-09-08) — LIVE·DYNAMIC 과 같은 함수다.
        SignalExitGate.Decision sellGate = SignalExitGate.decide(
                heldMinutes, heldPnlPct,
                effectiveMinHold, minPnlForSell,
                lossEscape);
        if (!sellGate.allowed()) {
            log.info("모의투자 SELL 차단 (sessionId={}): {} {}", session.getId(), session.getCoinPair(), sellGate.reason());
            return new SellGateDecision(false, null, sellGate.reason());
        }
        return new SellGateDecision(true, String.format("전략 신호: %s -- %s (pnl=%s%%)",
                strategyName, finalSignal.getReason(), heldPnlPct.toPlainString()), null);
    }
}
