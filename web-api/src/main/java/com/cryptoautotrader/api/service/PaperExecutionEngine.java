package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.entity.paper.PaperOrderEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.util.TradingConstants;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategySignal;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Function;

/**
 * PaperTradingService Phase 3 (설계서 §2 Phase 3) — 모의 체결·기록 컴포넌트.
 *
 * <p>{@code PaperTradingService} 의 {@code saveSignalQuality}·{@code executeBuy}·{@code closePosition}·
 * {@code updateUnrealizedPnl} 원문(6085b83b 줄 1730~2022)을 수식·순서·로그·문자열 그대로 옮겼다. 통합 단계에서
 * 서비스가 이 컴포넌트로 위임한다. 차이는 호출자가 넘기는 의존(포지션 저장소 대체, 커밋 뒤 실행기, 판단 시계, 시세 조회)뿐이다.</p>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class PaperExecutionEngine {

    private static final BigDecimal FEE_RATE = TradingConstants.FEE_RATE;
    /** 업비트 최소 주문금액(KRW) — PaperTradingService.MIN_ORDER_KRW 와 같은 값. */
    static final BigDecimal MIN_ORDER_KRW = new BigDecimal("5000");

    private final VirtualBalanceRepository balanceRepo;
    private final PaperPositionRepository positionRepo;
    private final PaperOrderRepository orderRepo;
    private final TelegramNotificationService telegramService;
    private final RulesetRegistry rulesetRegistry;
    private final StrategyLogRepository strategyLogRepo;
    private final RiskManagementService riskManagementService;

    private com.cryptoautotrader.core.risk.ExitRuleChecker exitChecker() {
        return riskManagementService.getExitRuleChecker();
    }

    private PaperPositionRepository posRepo(PaperPositionRepository override) {
        return override != null ? override : this.positionRepo;
    }

    private static boolean isAligned(VirtualBalanceEntity s) {
        try {
            return PaperExecutionMode.isLiveAligned(s.getStrategyParams());
        } catch (IllegalStateException e) {
            return false;   // 평가 경로가 같은 예외로 그 세션만 실패시킨다(루프는 오류 로그)
        }
    }

    /** 커밋 뒤 실행 — 실행기가 없으면 PaperTradingService.afterCommit 과 같은 동기화 등록/즉시 실행. */
    private static void runAfterCommit(Consumer<Runnable> afterCommitRunner, Runnable r) {
        if (afterCommitRunner != null) {
            afterCommitRunner.accept(r);
            return;
        }
        if (org.springframework.transaction.support.TransactionSynchronizationManager.isSynchronizationActive()) {
            org.springframework.transaction.support.TransactionSynchronizationManager.registerSynchronization(
                    new org.springframework.transaction.support.TransactionSynchronization() {
                        @Override
                        public void afterCommit() {
                            runReport(r);
                        }
                    });
        } else {
            runReport(r);
        }
    }

    private static void runReport(Runnable r) {
        try {
            r.run();
        } catch (RuntimeException e) {
            PaperTradingService.alignedReportFailures.incrementAndGet();
            log.warn("모의투자[LIVE_ALIGNED] 커밋 뒤 보고 실패 — 확정된 매매·상태는 그대로 ({})", e.getClass().getSimpleName());
        }
    }

    /** 신호 품질(실행 여부/차단 사유) 기록 — LIVE의 동명 메서드와 동일 목적. */
    public void saveSignalQuality(StrategyLogEntity logEntity, boolean wasExecuted, String blockedReason) {
        if (logEntity == null) return;
        try {
            logEntity.setWasExecuted(wasExecuted);
            logEntity.setBlockedReason(blockedReason);
            strategyLogRepo.save(logEntity);
        } catch (Exception e) {
            log.warn("신호 품질 로그 업데이트 실패: {}", e.getMessage());
        }
    }

    /**
     * 모의 매수 — PaperTradingService.executeBuy(8인자) 원문과 같다.
     *
     * @param expiresAt          회차 승인 실행 만료 E (선택 모드 승인만, 없으면 null)
     * @param entryClockOverride 쓰기 직전 만료 재검사 시계 (null 이면 Instant.now())
     * @param posRepoOverride    포지션 저장소 대체 (null 이면 주입 빈)
     * @param afterCommitRunner  선택 모드 보고 실행기 (null 이면 트랜잭션 동기화 등록)
     */
    public boolean executeBuy(Long sessionId, String coinPair, BigDecimal signalPrice,
                              VirtualBalanceEntity session, StrategySignal signal,
                              List<Candle> evalCandles, String marketRegime, Instant expiresAt,
                              EntryClock entryClockOverride, PaperPositionRepository posRepoOverride,
                              Consumer<Runnable> afterCommitRunner) {
        PaperPositionRepository positionRepo = posRepo(posRepoOverride);
        EntryClock entryClock = entryClockOverride;
        // 투자금: LIVE와 동일하게 availableKrw × investRatio (세션값 우선, 없으면 risk_config 기본값)
        BigDecimal ratio = session.getInvestRatio() != null
                ? session.getInvestRatio() : exitChecker().getConfig().getInvestRatio();
        com.cryptoautotrader.core.risk.VolTargetProfile vtProfile =
                com.cryptoautotrader.core.risk.VolTargetProfile.fromMap(session.getStrategyParams());
        BigDecimal vtScale = null;
        final boolean h4Trend = PaperTradingService.isH4Trend(session);
        if (h4Trend) {
            // Next Alpha #6 변동성 목표 비중 — 닫힌 봉 지표 ATR24 기반. 지표 불가면 매수하지 않는다(fail-closed).
            var h4Ind = com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.calculateLatestIndicators(evalCandles);
            if (h4Ind.isEmpty()) {
                log.warn("모의투자[H4_TREND] 지표 계산 불가 — 매수 안 함 sessionId={}", sessionId);
                return false;
            }
            ratio = BigDecimal.valueOf(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.computeTargetWeight(
                    signalPrice.doubleValue(), h4Ind.get().atr24()));
            vtProfile = null;
        }
        if (vtProfile != null) {
            vtScale = com.cryptoautotrader.core.risk.VolTargetSizing.scale(vtProfile, evalCandles);
            ratio = ratio.multiply(vtScale);
        }
        // 1회 매수 상한 (2026-11-10, PaperMaxInvestment) — LIVE executeSessionBuy 와 같은 min(가용 × 비율, 상한) 뒤 둘째 자리 버림.
        //   키가 없는 세션은 종전과 같은 식이다.
        BigDecimal baseAmount = session.getAvailableKrw().multiply(ratio);
        BigDecimal maxInvestment = PaperMaxInvestment.from(session.getStrategyParams());
        BigDecimal investAmount = (maxInvestment != null ? baseAmount.min(maxInvestment) : baseAmount)
                .setScale(2, RoundingMode.DOWN);

        // 업비트 최소 주문금액 — 실거래에서 못 넣는 주문은 페이퍼도 넣지 않는다.
        if (investAmount.compareTo(MIN_ORDER_KRW) < 0) {
            log.warn("모의투자 매수 불가: 최소주문 미달 (투자가능 {}원 < {}원) sessionId={}",
                    investAmount, MIN_ORDER_KRW, sessionId);
            return false;
        }

        // 체결 슬리피지 — 매수는 신호가보다 불리하게(높게) 체결된다. 세션값이 없으면 종전 상수(V95).
        BigDecimal price = PaperTradingService.buyFillPrice(signalPrice, session.slippageRateOrDefault());

        BigDecimal fee = investAmount.multiply(FEE_RATE);
        BigDecimal netAmount = investAmount.subtract(fee);
        BigDecimal quantity = netAmount.divide(price, 8, RoundingMode.DOWN);
        if (quantity.compareTo(BigDecimal.ZERO) <= 0) {
            return false;
        }

        // avgPrice = 수수료 포함 실제 취득단가 (investAmount / quantity)
        // 이렇게 해야 closePosition 에서 costBasis = investAmount 가 되어 정확한 실현손익 계산
        BigDecimal avgPriceWithFee = investAmount.divide(quantity, 8, RoundingMode.HALF_UP);
        // LIVE_ALIGNED (2026-11-11, §3-2): 판단 평균가는 **체결가**다 — LIVE 정산의 평균단가(체결금액 ÷ 수량, 수수료 제외)와 같은 관례.
        //   손절률·전략 SELL(+0.30%) 경계가 LIVE 와 같아진다. 비용 원가는 investedKrw(수수료 포함)로 따로 들고 가며 청산 손익은 그것으로
        //   계산한다 — 수수료는 매수 1회·매도 1회 그대로다. 종전 PAPER·66 세션은 수수료 포함 평균가 그대로.
        boolean alignedMode = isAligned(session);
        BigDecimal avgPriceForDecision = alignedMode ? price : avgPriceWithFee;

        // ── SL/TP: ATR 기반 (LIVE·DYNAMIC과 ExitRuleCalculator 공유) ──────────
        // LIVE_ALIGNED 는 session.stopLossPct 가 NULL(UI 생략)이면 LIVE와 동일하게 risk_config 기본값(5.0%)으로 폴백한다.
        // 키 없는 기존 PAPER(전향 검증 522~587)는 사전 등록 무결성을 위해 종전 동작을 유지한다.
        ExitRuleOverrides exitOverrides = ExitRuleOverrides.from(session.getStrategyParams());
        BigDecimal slFloor = session.getStopLossPct() != null
                ? session.getStopLossPct() : (alignedMode ? exitChecker().getConfig().getStopLossPct() : null);
        BigDecimal slPct = h4Trend ? BigDecimal.ZERO : ExitRuleCalculator.resolveStopLossPct(
                slFloor, evalCandles, price, exitOverrides);
        BigDecimal atrStopLossPrice = price.multiply(BigDecimal.ONE.subtract(
                        slPct.divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP)))
                .setScale(8, RoundingMode.HALF_DOWN);

        // 전략 제안 SL은 존중하되 더 넓은 쪽을 채택 (타이트한 제안은 휩쏘로 이어진다 — LIVE 동일)
        // exitOverrides 가 걸린 세션(손절폭 A/B)은 예외 — suggestedStopLoss 가 세션 오버라이드를
        // 모른 채 arm 과 무관하게 동일해서, min() 을 타면 오버라이드가 조용히 무효화된다(2026-08-24).
        BigDecimal stopLossPrice = (!exitOverrides.isPresent() && signal != null && signal.getSuggestedStopLoss() != null)
                ? signal.getSuggestedStopLoss().min(atrStopLossPrice)
                : atrStopLossPrice;

        BigDecimal takeProfitPrice = h4Trend ? null : ExitRuleCalculator.resolveTakeProfitPrice(
                price, stopLossPrice, signal != null ? signal.getSuggestedTakeProfit() : null,
                exitOverrides);
        if (h4Trend) stopLossPrice = null;   // Next Alpha #6: 고정 SL/TP 간섭 차단

        String rulesetHash = rulesetRegistry.hashFor(session);
        if (expiresAt != null) {
            PaperTradingService.alignedRaceHook.accept("BUY_BEFORE_WRITE");
            Instant at = entryClock != null ? entryClock.now() : Instant.now();
            if (EntryPriorityRounds.isExpired(expiresAt, at)) {
                throw new PaperTradingService.AlignedEntryExpired("승인 실행 만료(쓰기 직전 판정 " + at + ", 만료 " + expiresAt + ") — 모의 매수 없음");
            }
        }
        PaperPositionEntity pos = PaperPositionEntity.builder()
                .rulesetHash(rulesetHash)
                // V73: public.position 과 컬럼을 맞춘다 — 페이퍼와 동적 세션을 한 쿼리로 보기 위함.
                .sessionKind("PAPER")
                .marketRegime(marketRegime)
                .investedKrw(investAmount)
                .sessionId(sessionId)
                .coinPair(coinPair)
                .side("BUY")
                .entryPrice(price)
                .avgPrice(avgPriceForDecision)
                .size(quantity)
                .positionFee(fee)
                .status("OPEN")
                .stopLossPrice(stopLossPrice)
                .takeProfitPrice(takeProfitPrice)
                .build();
        pos = positionRepo.save(pos);
        if (alignedMode) PaperTradingService.alignedRaceHook.accept("WRITE_AFTER_POSITION");

        PaperOrderEntity order = PaperOrderEntity.builder()
                .sessionId(sessionId)
                .positionId(pos.getId())
                .coinPair(coinPair)
                .side("BUY")
                .orderType("MARKET")
                .price(price)
                .quantity(quantity)
                .filledQuantity(quantity)
                .state("FILLED")
                .exchangeOrderId("PAPER-" + pos.getId())
                .signalReason(signal.getReason())
                .filledAt(Instant.now())
                .build();
        orderRepo.save(order);

        session.setAvailableKrw(session.getAvailableKrw().subtract(investAmount));
        session.setTotalFee(session.getTotalFee().add(fee));
        balanceRepo.save(session);

        final BigDecimal fPrice = price, fQty = quantity, fFee = fee, fSl = stopLossPrice, fTp = takeProfitPrice;
        final BigDecimal fInvestAmount = investAmount;
        final BigDecimal fVtScale = vtScale;
        final BigDecimal fVtTarget = vtProfile != null ? vtProfile.targetDailyVolPct() : null;
        final BigDecimal fVtMinScale = vtProfile != null ? vtProfile.effectiveMinScale() : null;
        final Double fVtRealized = vtScale != null
                ? com.cryptoautotrader.core.risk.VolTargetSizing.realizedDailyVolPct(evalCandles) : null;
        final boolean fVtWarmupShort = vtScale != null
                && (evalCandles == null || evalCandles.size() < com.cryptoautotrader.core.risk.VolTargetSizing.REQUIRED_CLOSED_CANDLES);
        final String fStrategyName = session.getStrategyName();
        final boolean tg = Boolean.TRUE.equals(session.getTelegramEnabled());
        final String sigReason = signal.getReason();
        Runnable report = () -> {
            log.info("모의 매수 체결 (sessionId={}): {} {}개 @ {} SL={} TP={} (수수료: {})",
                    sessionId, coinPair, fQty, fPrice, fSl, fTp, fFee);
            if (fVtScale != null) {
                log.info("[VolTarget 적용] PAPER#{} {} ({}): target={}%, minScale={}, scale={}, realizedDailyVol={}%, warmupShort={}, investKrw={}",
                        sessionId, coinPair, fStrategyName, fVtTarget, fVtMinScale, fVtScale,
                        fVtRealized != null ? String.format("%.2f", fVtRealized) : "산출불가", fVtWarmupShort, fInvestAmount);
            }
            if (tg) {
                telegramService.bufferTradeEvent(
                        TelegramNotificationService.sessionLabel("PAPER", sessionId), coinPair, "BUY",
                        fPrice, fQty, fFee, null, sigReason);
            }
        };
        if (alignedMode) runAfterCommit(afterCommitRunner, report); else report.run();   // 선택 모드는 커밋 뒤 한 번(v1.147 3-2a)
        return true;
    }

    /** 모의 청산 — PaperTradingService.closePosition 원문과 같다. */
    public void closePosition(PaperPositionEntity pos, BigDecimal signalPrice,
                              VirtualBalanceEntity session, String reason,
                              ExitReason exitReason, PaperPositionRepository posRepoOverride,
                              Consumer<Runnable> afterCommitRunner) {
        PaperPositionRepository positionRepo = posRepo(posRepoOverride);
        // 체결 슬리피지 — 매도는 신호가보다 불리하게(낮게) 체결된다 (매수 반대 방향). 세션값이 없으면 종전 상수(V95).
        BigDecimal currentPrice = PaperTradingService.sellFillPrice(signalPrice, session.slippageRateOrDefault());

        BigDecimal proceeds = pos.getSize().multiply(currentPrice);
        BigDecimal fee = proceeds.multiply(FEE_RATE);
        BigDecimal netProceeds = proceeds.subtract(fee);

        // LIVE_ALIGNED 는 평균가가 체결가라 원가는 investedKrw(수수료 포함)다. 종전 PAPER 는 size × 수수료 포함 평균가 그대로.
        BigDecimal costBasis = (isAligned(session) && pos.getInvestedKrw() != null)
                ? pos.getInvestedKrw() : pos.getSize().multiply(pos.getAvgPrice());
        BigDecimal realizedPnl = netProceeds.subtract(costBasis);

        pos.setRealizedPnl(realizedPnl);
        pos.setUnrealizedPnl(BigDecimal.ZERO);
        pos.setPositionFee(pos.getPositionFee() != null
                ? pos.getPositionFee().add(fee) : fee);
        pos.setStatus("CLOSED");
        pos.setClosedAt(Instant.now());
        pos.setExitReason(exitReason != null ? exitReason : ExitReason.UNKNOWN);
        positionRepo.save(pos);
        final boolean alignedClose = isAligned(session);
        if (alignedClose) PaperTradingService.alignedRaceHook.accept("WRITE_AFTER_POSITION");

        PaperOrderEntity order = PaperOrderEntity.builder()
                .sessionId(pos.getSessionId())
                .positionId(pos.getId())
                .coinPair(pos.getCoinPair())
                .side("SELL")
                .orderType("MARKET")
                .price(currentPrice)
                .quantity(pos.getSize())
                .filledQuantity(pos.getSize())
                .state("FILLED")
                .exchangeOrderId("PAPER-SELL-" + pos.getId())
                .signalReason(reason)
                .filledAt(Instant.now())
                .build();
        orderRepo.save(order);

        session.setAvailableKrw(session.getAvailableKrw().add(netProceeds));
        session.setTotalKrw(session.getAvailableKrw());
        session.setRealizedPnl(session.getRealizedPnl().add(realizedPnl));
        session.setTotalFee(session.getTotalFee().add(fee));
        balanceRepo.save(session);

        final boolean tg = Boolean.TRUE.equals(session.getTelegramEnabled());
        final BigDecimal fFee = fee;
        Runnable report = () -> {
            log.info("모의 매도 체결 (sessionId={}): {} {}개 @ {} 손익: {} KRW",
                    pos.getSessionId(), pos.getCoinPair(), pos.getSize(), currentPrice, realizedPnl);
            if (tg) {
                telegramService.bufferTradeEvent(
                        TelegramNotificationService.sessionLabel("PAPER", pos.getSessionId()), pos.getCoinPair(), "SELL",
                        currentPrice, pos.getSize(), fFee, realizedPnl, reason);
            }
        };
        if (alignedClose) runAfterCommit(afterCommitRunner, report); else report.run();   // 선택 모드는 커밋 뒤 한 번(v1.147 3-2a)
    }

    /** 미실현손익·totalKrw 갱신 — PaperTradingService.updateUnrealizedPnl 원문과 같다. */
    public void updateUnrealizedPnl(Long sessionId, String coinPair, BigDecimal currentPrice,
                                    VirtualBalanceEntity session, PaperPositionRepository posRepoOverride,
                                    Function<String, BigDecimal> currentPriceLookup) {
        PaperPositionRepository positionRepo = posRepo(posRepoOverride);
        // 현재 코인 포지션 미실현손익 갱신
        positionRepo.findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN").ifPresent(pos -> {
            BigDecimal unrealized = currentPrice.subtract(pos.getAvgPrice()).multiply(pos.getSize());
            pos.setUnrealizedPnl(unrealized);
            positionRepo.save(pos);
        });

        // totalKrw = 가용 KRW + 세션 내 모든 오픈 포지션 평가금액 합산
        // (다중 코인 지원 시에도 정확한 총자산 계산)
        BigDecimal openPositionsValue = positionRepo.findBySessionIdAndStatus(sessionId, "OPEN")
                .stream()
                .map(pos -> {
                    BigDecimal price = pos.getCoinPair().equals(coinPair)
                            ? currentPrice
                            : currentPriceLookup.apply(pos.getCoinPair());
                    return pos.getSize().multiply(price);
                })
                .reduce(BigDecimal.ZERO, BigDecimal::add);

        // executeBuy/closePosition이 session을 저장했을 수 있으므로 최신 버전으로 재조회
        VirtualBalanceEntity freshSession = balanceRepo.findById(sessionId).orElse(session);
        freshSession.setTotalKrw(freshSession.getAvailableKrw().add(openPositionsValue));
        balanceRepo.save(freshSession);
    }
}
