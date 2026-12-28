package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import java.util.function.LongSupplier;
import java.util.function.Supplier;

/**
 * {@link PaperTradingService} 분해 Phase 3 — {@code LIVE_ALIGNED} 2단계 CLOSING 정산·정지·실시간 보호 청산 전담 서비스.
 *
 * <p>설계서({@code docs/PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md} §2 Phase 3)에 따라
 * {@code alignedLock} 을 공유하는 정지({@code stop*}), 2단계 청산 대기({@code markClosing*}·{@code settleClosing*}),
 * 캔들 불가 회차 청산({@code alignedExitsWithoutCandles}·{@code exitsWithoutCandles}),
 * 실시간 시세 보호({@code doOnAlignedRealtimePrice})를 집약한다.
 * 메모리 맵·잠금·경합 훅({@code alignedRaceHook})·보고 실패 카운터({@code alignedReportFailures})는
 * {@link PaperTradingService} 의 인스턴스 참조를 그대로 공유해 기존 회귀 테스트와 100% 호환된다.</p>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class PaperAlignedSettlement {

    static final long ALIGNED_RT_CHECK_INTERVAL_MS = 5_000;

    private final VirtualBalanceRepository balanceRepo;
    private final PaperPositionRepository positionRepo;
    private final TelegramNotificationService telegramService;
    private final OptimisticRetry optimisticRetry;
    private final RiskManagementService riskManagementService;

    /** 포지션 체결·청산 콜백 (Phase 3 통합 시 PaperExecutionEngine / PaperTradingService closePosition 위임). */
    @FunctionalInterface
    public interface PositionCloser {
        void close(PaperPositionEntity pos, BigDecimal signalPrice, VirtualBalanceEntity session,
                   String reason, ExitReason exitReason);
    }

    /** {@link PaperTradingService} 와 공유하는 실행 상태·협업 컨텍스트. */
    public record Context(
            Map<Long, Object> alignedLocks,
            Map<Long, Instant> alignedClosingDecidedAt,
            Map<String, Set<Long>> alignedClosingByCoin,
            Map<Long, BigDecimal> alignedPeakTotalKrw,
            Map<Long, BigDecimal> alignedPeakPersisted,
            Map<Long, com.cryptoautotrader.strategy.Strategy> sessionStatefulStrategies,
            Map<String, Deque<long[]>> alignedPriceHistory,
            Map<String, Long> alignedSpikeLastCheckMs,
            Map<String, Long> alignedRtLastCheckMs,
            Supplier<Set<String>> alignedCoinsSupplier,
            LongSupplier alignedNowMs,
            MarkPriceBook markPriceBook,
            PaperPositionRepository posRepoOverride,
            Function<String, BigDecimal> currentPriceLookup,
            Function<Long, Long> pendingCloseCountLookup,
            PositionCloser positionCloser
    ) {
        Object lockFor(Long sessionId) {
            return alignedLocks.computeIfAbsent(sessionId, k -> new Object());
        }
    }

    private PaperPositionRepository posRepo(Context ctx) {
        return ctx.posRepoOverride() != null ? ctx.posRepoOverride() : this.positionRepo;
    }

    private ExitRuleChecker exitChecker() {
        return riskManagementService.getExitRuleChecker();
    }

    /** 커밋 뒤 한 번 — 트랜잭션이 없으면 바로 실행한다(롤백 시 부수효과 방지, v1.147 3-2a). */
    public static void afterCommit(Runnable r) {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    runReport(r);
                }
            });
        } else {
            runReport(r);
        }
    }

    /** 커밋 뒤 보고 예외를 격리해 이미 확정된 매매·정지를 실패로 바꾸지 않는다(v1.148 W5). */
    public static void runReport(Runnable r) {
        try {
            r.run();
        } catch (RuntimeException e) {
            PaperTradingService.alignedReportFailures.incrementAndGet();
            log.warn("모의투자[LIVE_ALIGNED] 커밋 뒤 보고 실패 — 확정된 매매·상태는 그대로 ({})", e.getClass().getSimpleName());
        }
    }

    // ── 정지 (stopWithOutcome / stopOnce / stopAll) ────────────────────────────

    public PaperTradingService.SessionValuation stopWithOutcome(Long sessionId, Context ctx) {
        if (SessionDeletionGuard.isProtectedPaper(sessionId)) {
            throw new SessionDeletionGuard.DeletionBlockedException(
                    "모의 세션 #" + sessionId + " 은 보존 대상(522~587)이라 정지할 수 없습니다.");
        }
        PaperTradingService.SessionValuation outcome;
        if (balanceRepo.findById(sessionId).map(PaperAlignedSettlement::isAligned).orElse(false)) {
            synchronized (ctx.lockFor(sessionId)) {
                outcome = optimisticRetry.inNewTransaction("모의투자 정지 #" + sessionId,
                        st -> stopOnceWithCount(sessionId, ctx));
            }
        } else {
            outcome = optimisticRetry.inNewTransaction("모의투자 정지 #" + sessionId,
                    st -> stopOnceWithCount(sessionId, ctx));
        }
        VirtualBalanceEntity stopped = outcome.session();
        ctx.alignedPeakTotalKrw().remove(sessionId);
        ctx.alignedPeakPersisted().remove(sessionId);

        long pendingAfterStop = outcome.pendingCloseCount();
        if (Boolean.TRUE.equals(stopped.getTelegramEnabled()) && pendingAfterStop > 0) {
            runReport(() -> telegramService.notifyPaperSessionStoppedPendingClose(
                    sessionId, stopped.getStrategyName(), stopped.getCoinPair(), pendingAfterStop));
        } else if (Boolean.TRUE.equals(stopped.getTelegramEnabled())) {
            BigDecimal initial = stopped.getInitialCapital() != null
                    ? stopped.getInitialCapital() : stopped.getTotalKrw();
            double returnPct = initial.compareTo(BigDecimal.ZERO) > 0
                    ? stopped.getTotalKrw().subtract(initial)
                            .divide(initial, 4, RoundingMode.HALF_UP)
                            .multiply(BigDecimal.valueOf(100)).doubleValue()
                    : 0;
            Runnable notify = () -> telegramService.notifyPaperSessionStopped(
                    sessionId, stopped.getStrategyName(), stopped.getCoinPair(),
                    stopped.getTotalKrw(), returnPct);
            if (isAligned(stopped)) {
                runReport(notify);
            } else {
                notify.run();
            }
        }
        return outcome;
    }

    private PaperTradingService.SessionValuation stopOnceWithCount(Long sessionId, Context ctx) {
        VirtualBalanceEntity e = stopOnce(sessionId, ctx);
        long pending = isAligned(e) ? posRepo(ctx).findBySessionIdAndStatus(sessionId, "CLOSING").size() : 0;
        return new PaperTradingService.SessionValuation(e, pending);
    }

    private VirtualBalanceEntity stopOnce(Long sessionId, Context ctx) {
        VirtualBalanceEntity session = balanceRepo.findById(sessionId)
                .orElseThrow(() -> new IllegalArgumentException("세션을 찾을 수 없습니다: id=" + sessionId));
        if (!"RUNNING".equals(session.getStatus())) {
            throw new IllegalStateException("모의투자가 실행 중이 아닙니다.");
        }

        List<PaperPositionEntity> openPositions = posRepo(ctx).findBySessionIdAndStatus(sessionId, "OPEN");
        final boolean alignedStop = isAligned(session);
        openPositions.forEach(pos -> {
            if (alignedStop) {
                BigDecimal p = ctx.markPriceBook() == null ? null : ctx.markPriceBook().freshPrice(pos.getCoinPair(), Instant.now());
                if (MarkPriceBook.isPrice(p)) {
                    ctx.positionCloser().close(pos, p, session,
                            "모의투자 중단 - 강제 청산 (실시간 현재가 " + p.toPlainString() + ")", ExitReason.FORCED_STOP);
                } else {
                    markClosingInTx(pos, ExitReason.FORCED_STOP, "정지 — 유효 시세 없음", ctx);
                }
                return;
            }
            BigDecimal currentPrice = ctx.currentPriceLookup().apply(pos.getCoinPair());
            ctx.positionCloser().close(pos, currentPrice, session, "모의투자 중단 - 강제 청산", ExitReason.FORCED_STOP);
        });

        session.setStatus("STOPPED");
        session.setStoppedAt(Instant.now());
        ctx.sessionStatefulStrategies().remove(sessionId);

        log.info("모의투자 세션 중단 (id={}). 최종 자산: {} KRW", sessionId, session.getTotalKrw());
        return balanceRepo.save(session);
    }

    public List<PaperTradingService.SessionValuation> stopAll(
            Context ctx,
            Function<Long, PaperTradingService.SessionValuation> singleStopper) {
        Function<Long, PaperTradingService.SessionValuation> stopper =
                singleStopper != null ? singleStopper : id -> stopWithOutcome(id, ctx);
        List<VirtualBalanceEntity> allRunning = balanceRepo.findAllByOrderByIdDesc().stream()
                .filter(s -> "RUNNING".equals(s.getStatus()))
                .toList();
        List<VirtualBalanceEntity> runningSessions = allRunning.stream()
                .filter(s -> !SessionDeletionGuard.isProtectedPaper(s.getId()))
                .toList();
        if (runningSessions.size() < allRunning.size()) {
            log.info("세션 일괄 정지 — 보호 세션(522~587) {}건 제외", allRunning.size() - runningSessions.size());
        }
        List<PaperTradingService.SessionValuation> stopped = new ArrayList<>();
        for (VirtualBalanceEntity session : runningSessions) {
            Instant attemptAt = Instant.now().truncatedTo(ChronoUnit.MILLIS);
            try {
                stopped.add(stopper.apply(session.getId()));
            } catch (Exception e) {
                VirtualBalanceEntity now = balanceRepo.findById(session.getId()).orElse(null);
                if (now != null && "STOPPED".equals(now.getStatus()) && now.getStoppedAt() != null
                        && !now.getStoppedAt().isBefore(attemptAt)) {
                    long pending = isAligned(now) ? ctx.pendingCloseCountLookup().apply(now.getId()) : 0;
                    stopped.add(new PaperTradingService.SessionValuation(now, pending));
                    log.warn("세션 일괄 정지 — 정지는 DB 에 확정됨, 정지 뒤 처리 실패 (id={}, {})",
                            session.getId(), e.getClass().getSimpleName());
                } else {
                    log.warn("세션 일괄 정지 중 오류 (id={}): {}", session.getId(), e.getMessage());
                }
            }
        }
        log.info("모의투자 일괄 정지 완료. 정지된 세션 수: {}", stopped.size());
        return stopped;
    }

    // ── LIVE_ALIGNED 가격 청산 및 2단계 CLOSING 정산 ───────────────────────────

    public boolean alignedPriceExits(VirtualBalanceEntity session, PaperPositionEntity pos,
                                     BigDecimal price, String note, Context ctx) {
        PaperPositionEntity current = posRepo(ctx).findById(pos.getId()).orElse(pos);
        if ("CLOSING".equals(current.getStatus())) {
            settleClosingFresh(current, "시세 장부 유효 현재가" + note, ctx);
            return true;
        }
        if (pos.getTakeProfitPrice() != null && price.compareTo(pos.getTakeProfitPrice()) >= 0) {
            closeAligned(pos, price, session, "익절 발동" + note + " — 현재가 " + price.toPlainString() + " ≥ 익절가 "
                    + pos.getTakeProfitPrice().toPlainString(), ExitReason.TAKE_PROFIT, ctx);
            return true;
        }
        if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
            long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
            closeAligned(pos, price, session, String.format("시간 초과 청산%s — 보유 %d시간 ≥ %d시간",
                    note, heldHours, session.getMaxHoldHours()), ExitReason.TIME_STOP, ctx);
            return true;
        }
        BigDecimal pnlPct = price.subtract(pos.getAvgPrice()).divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100));
        BigDecimal rawStopLoss = session.getStopLossPct() != null
                ? session.getStopLossPct() : exitChecker().getConfig().getStopLossPct();
        boolean sl = pos.getStopLossPrice() != null
                ? price.compareTo(pos.getStopLossPrice()) <= 0
                : pnlPct.compareTo(rawStopLoss.negate()) <= 0;
        if (sl) {
            var profitTrailing = ExitRuleOverrides.from(session.getStrategyParams()).profitTrailingProfile();
            boolean isTrailingExit = ExitRuleChecker.isProfitTrailingExit(
                    profitTrailing, pos.getStopLossPrice(), pos.getAvgPrice());
            ExitReason slReason = isTrailingExit ? ExitReason.TRAILING_STOP : ExitReason.STOP_LOSS;
            String slDesc = isTrailingExit
                    ? "트레일링 익절 발동" + note + " -- 손익률 " + pnlPct + "%"
                    : "손절 발동" + note + " -- 손익률 " + pnlPct + "%";
            closeAligned(pos, price, session, slDesc, slReason, ctx);
            return true;
        }
        return false;
    }

    public void markClosingInTx(PaperPositionEntity pos, ExitReason reason, String why, Context ctx) {
        PaperPositionRepository repo = posRepo(ctx);
        PaperPositionEntity fresh = repo.findById(pos.getId()).orElse(null);
        if (fresh == null || !"OPEN".equals(fresh.getStatus())) return;
        Instant decided = Instant.now().truncatedTo(ChronoUnit.MICROS);
        fresh.setStatus("CLOSING");
        fresh.setExitReason(reason);
        fresh.setExitDecidedAt(decided);
        repo.save(fresh);
        Long posId = fresh.getId();
        String coin = fresh.getCoinPair();
        afterCommit(() -> {
            ctx.alignedClosingDecidedAt().putIfAbsent(posId, decided);
            ctx.alignedClosingByCoin().computeIfAbsent(coin, k -> ConcurrentHashMap.newKeySet()).add(posId);
            log.warn("모의투자[LIVE_ALIGNED] 청산 대기 — {} 판단 {} ({}) 유효 시세가 없어 첫 유효 시세에 정산한다 (posId={}, {})",
                    reason, decided, why, posId, coin);
        });
    }

    public void markClosing(PaperPositionEntity pos, ExitReason reason, String why, Context ctx) {
        optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 청산 대기 #" + pos.getId(), st -> {
            markClosingInTx(pos, reason, why, ctx);
            return null;
        });
    }

    public void settleClosing(PaperPositionEntity pos, BigDecimal price, String source, Context ctx) {
        if (!MarkPriceBook.isPrice(price)) return;
        Long posId = pos.getId();
        synchronized (ctx.lockFor(pos.getSessionId())) {
            optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 청산 대기 정산 #" + posId, st -> {
                PaperPositionEntity fresh = posRepo(ctx).findById(posId).orElse(null);
                VirtualBalanceEntity s = fresh == null ? null : balanceRepo.findById(fresh.getSessionId()).orElse(null);
                if (fresh == null || s == null || !"CLOSING".equals(fresh.getStatus())) return null;
                PaperTradingService.alignedRaceHook.accept("SETTLE_BEFORE_CLOSE#" + posId);
                Instant decided = fresh.getExitDecidedAt() != null
                        ? fresh.getExitDecidedAt() : ctx.alignedClosingDecidedAt().get(posId);
                ExitReason reason = fresh.getExitReason() != null ? fresh.getExitReason() : ExitReason.UNKNOWN;
                ctx.positionCloser().close(fresh, price, s,
                        "청산 대기 정산(" + reason + ", " + source + " " + price.toPlainString() + ") [청산 판단 "
                                + (decided == null ? "미상(V96 이전 기록)" : decided.toString()) + " / 체결가 시각 " + Instant.now() + "]",
                        reason);
                return null;
            });
            afterClosed(posId, pos.getCoinPair(), ctx);
        }
    }

    public void settleIsolated(Long posId, BigDecimal price, String source, Context ctx) {
        try {
            posRepo(ctx).findById(posId).ifPresent(pos -> settleClosing(pos, price, source, ctx));
        } catch (RuntimeException ex) {
            log.error("모의투자[LIVE_ALIGNED] 청산 대기 정산 실패 — 대기 유지, 다른 포지션은 계속 (posId={}, {})",
                    posId, ex.getClass().getSimpleName());
        }
    }

    public void settleClosingFresh(PaperPositionEntity pos, String source, Context ctx) {
        BigDecimal p = ctx.markPriceBook() == null ? null : ctx.markPriceBook().freshPrice(pos.getCoinPair(), Instant.now());
        if (!MarkPriceBook.isPrice(p)) {
            log.info("모의투자[LIVE_ALIGNED] 청산 대기 유지 — 유효 시세 없음 (posId={}, {})", pos.getId(), pos.getCoinPair());
            return;
        }
        settleClosing(pos, p, source, ctx);
    }

    public void afterClosed(Long posId, String coin, Context ctx) {
        boolean stillClosing = posRepo(ctx).findById(posId).map(x -> "CLOSING".equals(x.getStatus())).orElse(false);
        if (stillClosing) return;
        ctx.alignedClosingDecidedAt().remove(posId);
        Set<Long> set = ctx.alignedClosingByCoin().get(coin);
        if (set != null) {
            set.remove(posId);
            if (set.isEmpty()) ctx.alignedClosingByCoin().remove(coin, set);
        }
    }

    public void restoreAlignedClosing(Context ctx) {
        int n = 0;
        for (PaperPositionEntity p : posRepo(ctx).findByStatus("CLOSING")) {
            VirtualBalanceEntity s = balanceRepo.findById(p.getSessionId()).orElse(null);
            if (s == null || !isAligned(s)) continue;
            ctx.alignedClosingByCoin().computeIfAbsent(p.getCoinPair(), k -> ConcurrentHashMap.newKeySet()).add(p.getId());
            n++;
        }
        if (n > 0) log.warn("모의투자[LIVE_ALIGNED] 청산 대기 {}건 복원 — 첫 유효 시세에 정산한다(판단 시각 미상)", n);
    }

    public void settleClosingFromMarkBook(Context ctx) {
        if (ctx.alignedClosingByCoin().isEmpty() || ctx.markPriceBook() == null) return;
        for (var e : new ArrayList<>(ctx.alignedClosingByCoin().entrySet())) {
            BigDecimal p = ctx.markPriceBook().freshPrice(e.getKey(), Instant.now());
            if (!MarkPriceBook.isPrice(p)) continue;
            for (Long posId : new ArrayList<>(e.getValue())) {
                settleIsolated(posId, p, "시세 장부 유효 현재가", ctx);
            }
        }
    }

    public void closeAligned(PaperPositionEntity pos, BigDecimal signalPrice, VirtualBalanceEntity session,
                             String reason, ExitReason exitReason, Context ctx) {
        optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 청산 #" + pos.getId(), st -> {
            PaperPositionEntity fresh = posRepo(ctx).findById(pos.getId()).orElse(null);
            VirtualBalanceEntity s = balanceRepo.findById(session.getId()).orElse(null);
            if (fresh == null || s == null || !"OPEN".equals(fresh.getStatus())) {
                log.info("모의투자[LIVE_ALIGNED] 청산 생략 — 이미 닫힘 또는 청산 대기 (posId={})", pos.getId());
                return null;
            }
            ctx.positionCloser().close(fresh, signalPrice, s, reason, exitReason);
            return null;
        });
    }

    public void alignedExitsWithoutCandles(VirtualBalanceEntity session, String coinPair, Context ctx) {
        BigDecimal price = ctx.markPriceBook() == null ? null : ctx.markPriceBook().freshPrice(coinPair, Instant.now());
        Optional<PaperPositionEntity> closing = posRepo(ctx).findBySessionIdAndCoinPairAndStatus(session.getId(), coinPair, "CLOSING");
        if (closing.isPresent()) {
            if (MarkPriceBook.isPrice(price)) settleClosing(closing.get(), price, "실시간 현재가(캔들 판정 불가 회차)", ctx);
            return;
        }
        if (PaperTradingService.isH4Trend(session)) return;
        Optional<PaperPositionEntity> open = posRepo(ctx).findBySessionIdAndCoinPairAndStatus(session.getId(), coinPair, "OPEN");
        if (open.isEmpty()) return;
        if (price == null) {
            PaperPositionEntity pos = open.get();
            if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
                markClosing(pos, ExitReason.TIME_STOP, String.format("캔들 판정 불가 + 유효한 현재가 없음, 보유 %dh ≥ %dh",
                        Duration.between(pos.getOpenedAt(), Instant.now()).toHours(), session.getMaxHoldHours()), ctx);
                return;
            }
            log.warn("모의투자[LIVE_ALIGNED] 캔들 판정 불가 + 유효한 현재가 없음 — 가격 청산 판정 안 함 (sessionId={}, {})",
                    session.getId(), coinPair);
            return;
        }
        alignedPriceExits(session, open.get(), price, "(캔들 판정 불가 회차, 실시간 현재가 " + price.toPlainString() + ")", ctx);
    }

    public boolean exitsWithoutCandles(VirtualBalanceEntity session, String coinPair, Context ctx) {
        if (PaperTradingService.isH4Trend(session)) return false;
        Long sessionId = session.getId();
        Optional<PaperPositionEntity> openPos = posRepo(ctx)
                .findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN");
        if (openPos.isEmpty()) {
            return false;
        }
        PaperPositionEntity pos = openPos.get();
        BigDecimal price = ctx.markPriceBook() == null ? null : ctx.markPriceBook().freshPrice(coinPair, Instant.now());
        BigDecimal pnlPct = (price != null && pos.getAvgPrice() != null && pos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                ? price.subtract(pos.getAvgPrice())
                        .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                        .multiply(BigDecimal.valueOf(100))
                : null;
        String priceNote = price == null ? "유효한 현재가 없음" : "실시간 현재가 " + price;

        if (price != null && pos.getTakeProfitPrice() != null && price.compareTo(pos.getTakeProfitPrice()) >= 0) {
            log.info("모의투자 익절 발동 — 캔들 없음, {} (sessionId={}): {} 익절가={}",
                    priceNote, sessionId, coinPair, pos.getTakeProfitPrice());
            ctx.positionCloser().close(pos, price, session,
                    "익절 발동(캔들 판정 불가 회차, " + priceNote + ") — 익절가 " + pos.getTakeProfitPrice(),
                    ExitReason.TAKE_PROFIT);
            return true;
        }
        if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
            long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
            BigDecimal exitPrice = price;
            if (exitPrice == null || exitPrice.compareTo(BigDecimal.ZERO) <= 0) {
                BigDecimal fallback = ctx.currentPriceLookup().apply(coinPair);
                exitPrice = (fallback != null && fallback.compareTo(BigDecimal.ZERO) > 0) ? fallback : pos.getAvgPrice();
            }
            log.warn("모의투자 시간 초과 청산 — 캔들 없음, {} (sessionId={}): {} 보유 {}h ≥ {}h",
                    priceNote, sessionId, coinPair, heldHours, session.getMaxHoldHours());
            ctx.positionCloser().close(pos, exitPrice, session,
                    String.format("시간 초과 청산(캔들 판정 불가 회차, %s) — 보유 %d시간 ≥ %d시간",
                            priceNote, heldHours, session.getMaxHoldHours()),
                    ExitReason.TIME_STOP);
            return true;
        }
        if (price == null) {
            log.warn("모의투자 캔들 판정 불가 + 유효한 현재가 없음 — 가격 기반 SL/TP 미판정 (sessionId={}, {}, posId={})",
                    sessionId, coinPair, pos.getId());
            return false;
        }
        BigDecimal rawStopLoss = session.getStopLossPct() != null
                ? session.getStopLossPct() : exitChecker().getConfig().getStopLossPct();
        boolean slTriggered = pos.getStopLossPrice() != null
                ? price.compareTo(pos.getStopLossPrice()) <= 0
                : (pnlPct != null && pnlPct.compareTo(rawStopLoss.negate()) <= 0);
        if (slTriggered) {
            var profitTrailing = ExitRuleOverrides.from(session.getStrategyParams()).profitTrailingProfile();
            boolean isTrailingExit = ExitRuleChecker.isProfitTrailingExit(
                    profitTrailing, pos.getStopLossPrice(), pos.getAvgPrice());
            ExitReason slReason = isTrailingExit ? ExitReason.TRAILING_STOP : ExitReason.STOP_LOSS;
            String slDesc = isTrailingExit
                    ? "트레일링 익절 발동(캔들 판정 불가 회차, " + priceNote + ") — 손익률 " + pnlPct + "%"
                    : "손절 발동(캔들 판정 불가 회차, " + priceNote + ") — 손익률 " + pnlPct + "%";
            log.warn("모의투자 {} — 캔들 없음, {} (sessionId={}): {} 손익률={}%",
                    isTrailingExit ? "트레일링 익절 발동" : "손절 발동", priceNote, sessionId, coinPair, pnlPct);
            ctx.positionCloser().close(pos, price, session, slDesc, slReason);
            return true;
        }
        return false;
    }

    // ── 실시간 시세 보호 (LIVE_ALIGNED) ────────────────────────────────────────

    public void doOnAlignedRealtimePrice(RealtimePriceEvent event, Context ctx) {
        String coin = event.getCoinCode();
        Set<Long> closingHere = ctx.alignedClosingByCoin().get(coin);
        Set<String> alignedCoins = ctx.alignedCoinsSupplier().get();
        if (!alignedCoins.contains(coin) && (closingHere == null || closingHere.isEmpty())) return;
        BigDecimal price = event.getPrice();
        if (ctx.markPriceBook() != null && ctx.markPriceBook().isStale(event.getObservedAt(), Instant.now())) return;
        if (!MarkPriceBook.isPrice(price)) return;
        if (closingHere != null && !closingHere.isEmpty()) {
            for (Long posId : new ArrayList<>(closingHere)) {
                settleIsolated(posId, price, "실시간 현재가", ctx);
            }
        }
        if (!alignedCoins.contains(coin)) return;
        long now = ctx.alignedNowMs().getAsLong();

        Deque<long[]> history = ctx.alignedPriceHistory().computeIfAbsent(coin, k -> new ArrayDeque<>());
        BigDecimal spikeRate;
        synchronized (history) {
            history.addLast(new long[] {now, price.multiply(new BigDecimal("100000000")).longValue()});
            long[] first;
            while ((first = history.peekFirst()) != null && now - first[0] > PaperAlignedRiskGuard.ALIGNED_SPIKE_HISTORY_TTL_MS) {
                history.pollFirst();
            }
            spikeRate = PaperAlignedRiskGuard.alignedSpikeRate(history, now);
        }
        boolean spike = spikeRate.compareTo(PaperAlignedRiskGuard.ALIGNED_SPIKE_DOWN_THRESHOLD) <= 0
                || spikeRate.compareTo(PaperAlignedRiskGuard.ALIGNED_SPIKE_UP_THRESHOLD) >= 0;
        if (spike) {
            Long lastSpike = ctx.alignedSpikeLastCheckMs().get(coin);
            if (lastSpike != null && now - lastSpike < PaperAlignedRiskGuard.ALIGNED_SPIKE_CHECK_INTERVAL_MS) return;
            ctx.alignedSpikeLastCheckMs().put(coin, now);
        } else {
            Long last = ctx.alignedRtLastCheckMs().get(coin);
            if (last != null && now - last < ALIGNED_RT_CHECK_INTERVAL_MS) return;
        }
        ctx.alignedRtLastCheckMs().put(coin, now);

        PaperPositionRepository repo = posRepo(ctx);
        for (VirtualBalanceEntity s : balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING")) {
            if (!coin.equals(s.getCoinPair()) || !isAligned(s) || PaperTradingService.isH4Trend(s)) continue;
            synchronized (ctx.lockFor(s.getId())) {
                VirtualBalanceEntity session = balanceRepo.findById(s.getId()).orElse(null);
                if (session == null || !"RUNNING".equals(session.getStatus())) continue;
                Optional<PaperPositionEntity> open = repo.findBySessionIdAndCoinPairAndStatus(session.getId(), coin, "OPEN");
                if (open.isEmpty()) continue;
                PaperPositionEntity pos = open.get();
                if (pos.getAvgPrice() == null || pos.getAvgPrice().signum() <= 0) continue;
                BigDecimal pnlPct = price.subtract(pos.getAvgPrice()).divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                        .multiply(BigDecimal.valueOf(100));
                BigDecimal rawStopLoss = session.getStopLossPct() != null
                        ? session.getStopLossPct() : exitChecker().getConfig().getStopLossPct();
                boolean sl = pos.getStopLossPrice() != null
                        ? price.compareTo(pos.getStopLossPrice()) <= 0
                        : pnlPct.compareTo(rawStopLoss.negate()) <= 0;
                var profitTrailing = ExitRuleOverrides.from(session.getStrategyParams()).profitTrailingProfile();
                if (sl) {
                    PaperTradingService.alignedRaceHook.accept("RT_BEFORE_CLOSE");
                    boolean isTrailingExit = ExitRuleChecker.isProfitTrailingExit(
                            profitTrailing, pos.getStopLossPrice(), pos.getAvgPrice());
                    ExitReason slReason = isTrailingExit ? ExitReason.TRAILING_STOP : ExitReason.STOP_LOSS;
                    String slDesc = isTrailingExit
                            ? "실시간 트레일링 익절 — 손익률 " + pnlPct + "%"
                            : "실시간 손절 — 손익률 " + pnlPct + "%";
                    closeAligned(pos, price, session, slDesc, slReason, ctx);
                    continue;
                }
                if (pos.getEntryPrice() != null && pos.getTakeProfitPrice() != null) {
                    var updated = exitChecker().updateTrailingStops(price, pos.getEntryPrice(),
                            pos.getStopLossPrice(), pos.getTakeProfitPrice());
                    if (updated.getTakeProfitPrice().compareTo(pos.getTakeProfitPrice()) != 0) {
                        pos.setTakeProfitPrice(updated.getTakeProfitPrice());
                        repo.save(pos);
                    }
                }
                if (profitTrailing != null) {
                    BigDecimal trailedSl = exitChecker().applyProfitTrailingSl(
                            profitTrailing, price, pos.getAvgPrice(), pos.getStopLossPrice());
                    if (trailedSl != null && (pos.getStopLossPrice() == null
                            || trailedSl.compareTo(pos.getStopLossPrice()) > 0)) {
                        pos.setStopLossPrice(trailedSl);
                        repo.save(pos);
                    }
                }
            }
        }
    }

    private static boolean isAligned(VirtualBalanceEntity s) {
        return s != null && PaperExecutionMode.isLiveAligned(s.getStrategyParams());
    }
}
