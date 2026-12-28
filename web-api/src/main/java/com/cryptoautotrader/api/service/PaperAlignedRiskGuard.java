package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.core.risk.RiskCheckResult;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.strategy.Candle;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Comparator;
import java.util.Deque;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

/**
 * {@link PaperTradingService} 분해 Phase 3 — {@code LIVE_ALIGNED} 모의 계좌 입력 위험 관문 전담 서비스.
 *
 * <p>설계서({@code docs/PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md} §2 Phase 3)에 따라
 * 세션 서킷 브레이커(MDD·연속 손실), 전역 위험 한도(일/주/월 총손실·포지션 수·자본 사용률·드로우다운),
 * 승인 차례 게이트, 급변 감지율 계산을 분리한다. 기존 {@code PaperTradingService} 의 피크 캐시 맵과
 * 차단 사유 문자열을 100% 그대로 보존한다.</p>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class PaperAlignedRiskGuard {

    static final long ALIGNED_SPIKE_WINDOW_MS = 30_000;
    static final long ALIGNED_SPIKE_HISTORY_TTL_MS = 60_000;
    static final long ALIGNED_SPIKE_CHECK_INTERVAL_MS = 1_000;
    static final BigDecimal ALIGNED_SPIKE_DOWN_THRESHOLD = new BigDecimal("-1.5");
    static final BigDecimal ALIGNED_SPIKE_UP_THRESHOLD = new BigDecimal("2.0");

    private final VirtualBalanceRepository balanceRepo;
    private final PaperPositionRepository positionRepo;
    private final RiskManagementService riskManagementService;

    /** LIVE 세션 서킷 브레이커와 같은 기준(MDD·연속 손실) — 입력은 이 모의 세션의 계좌 상태. */
    public CircuitBreakerResult alignedCircuitBreaker(
            VirtualBalanceEntity s,
            Map<Long, BigDecimal> peakTotalKrw,
            Map<Long, BigDecimal> peakPersisted,
            PaperPositionRepository posRepoOverride) {
        PaperPositionRepository posRepo = posRepoOverride != null ? posRepoOverride : this.positionRepo;
        BigDecimal total = nz(s.getTotalKrw());
        List<PaperPositionEntity> closed = posRepo.findBySessionIdAndStatus(s.getId(), "CLOSED");
        final Long sid = s.getId();
        BigDecimal peak = peakTotalKrw.computeIfAbsent(sid, k -> {
            BigDecimal stored = balanceRepo.findMddPeakKrw(sid);
            BigDecimal realized = realizedEquityPeak(s, closed);
            return stored == null ? realized : stored.max(realized);
        });
        BigDecimal newPeak = total.max(peak);
        peak = peakTotalKrw.merge(sid, newPeak, BigDecimal::max);
        persistMddPeak(sid, peak, peakPersisted);
        List<BigDecimal> pnlNewestFirst = closed.stream()
                .sorted(Comparator.comparing((PaperPositionEntity p) -> p.getClosedAt() == null ? Instant.EPOCH : p.getClosedAt())
                        .reversed())
                .map(PaperAlignedRiskGuard::riskPnl)
                .toList();
        return riskManagementService.checkCircuitBreakerFromValues(peak, s.getInitialCapital(), total, pnlNewestFirst);
    }

    /** 피크를 저장 열(mdd_peak_krw, V96)에 올린다(내리지 않음). 저장 실패는 판정을 바꾸지 않고 경고만 남긴다. */
    public void persistMddPeak(Long sessionId, BigDecimal peak, Map<Long, BigDecimal> peakPersisted) {
        if (peak == null || peak.signum() <= 0) return;
        BigDecimal scaled = peak.setScale(2, RoundingMode.DOWN);
        BigDecimal last = peakPersisted.get(sessionId);
        if (last != null && last.compareTo(scaled) >= 0) return;
        try {
            balanceRepo.raiseMddPeakKrw(sessionId, scaled);
            peakPersisted.merge(sessionId, scaled, BigDecimal::max);
        } catch (RuntimeException e) {
            log.warn("모의투자[LIVE_ALIGNED] MDD 피크 저장 실패 — 이번 판정은 메모리 피크로 (sessionId={}, {})",
                    sessionId, e.getClass().getSimpleName());
        }
    }

    /**
     * LIVE 전역 위험 한도 {@code checkRisk} 와 같은 식을 이 모의 세션 하나를 포트폴리오로 보고 판단한다.
     */
    public RiskCheckResult alignedRiskCheck(
            VirtualBalanceEntity s,
            EntryClock entryClockOverride,
            PaperPositionRepository posRepoOverride) {
        if (!riskManagementService.hasRiskConfig()) {
            return RiskCheckResult.reject("risk_config 행이 없다 — 신규 진입 차단(V88 기본 행 확인 필요)");
        }
        BigDecimal cap = nz(s.getInitialCapital());
        if (cap.signum() <= 0) {
            return RiskCheckResult.reject("초기 자본이 0 — 신규 진입 차단");
        }
        PaperPositionRepository posRepo = posRepoOverride != null ? posRepoOverride : this.positionRepo;
        List<PaperPositionEntity> closed = posRepo.findBySessionIdAndStatus(s.getId(), "CLOSED");
        Instant now = entryClockOverride != null ? entryClockOverride.now() : Instant.now();
        BigDecimal daily = alignedGrossLossPct(closed, now.minus(1, ChronoUnit.DAYS), cap);
        BigDecimal weekly = alignedGrossLossPct(closed, now.minus(7, ChronoUnit.DAYS), cap);
        BigDecimal monthly = alignedGrossLossPct(closed, now.minus(30, ChronoUnit.DAYS), cap);
        int openCount = posRepo.findBySessionIdAndStatus(s.getId(), "OPEN").size();
        BigDecimal util = cap.subtract(nz(s.getAvailableKrw())).max(BigDecimal.ZERO)
                .divide(cap, 4, RoundingMode.HALF_UP).multiply(new BigDecimal("100"));
        BigDecimal drawdown = cap.subtract(nz(s.getTotalKrw())).max(BigDecimal.ZERO)
                .divide(cap, 4, RoundingMode.HALF_UP).multiply(new BigDecimal("100"));
        return riskManagementService.riskEngineForPaper().check(daily, weekly, monthly, openCount, util, drawdown);
    }

    /**
     * LIVE {@code approvalTimeGate} 와 같은 순서 — 서킷 브레이커 → 위험 한도 → 최신 캔들 → 블랙스완 → BTC.
     */
    public String alignedApprovalGate(
            VirtualBalanceEntity session,
            String coinPair,
            String timeframe,
            List<Candle> latest,
            Map<Long, BigDecimal> peakTotalKrw,
            Map<Long, BigDecimal> peakPersisted,
            EntryClock entryClockOverride,
            PaperPositionRepository posRepoOverride,
            Function<List<Candle>, BtcMarketGuard.Result> alignedBtcGateLookup) {
        CircuitBreakerResult cb = alignedCircuitBreaker(session, peakTotalKrw, peakPersisted, posRepoOverride);
        if (cb.isTriggered()) {
            return "승인 차례에 서킷 브레이커 조건: " + cb.getReason();
        }
        RiskCheckResult risk = alignedRiskCheck(session, entryClockOverride, posRepoOverride);
        if (!risk.isApproved()) {
            return "리스크 한도: " + risk.getReason();
        }
        if (latest.size() < 10) {
            return "승인 차례에 최신 캔들을 못 읽었다(" + latest.size() + "건)";
        }
        BlackSwanGuard.Result blackSwan = BlackSwanGuard.check(latest);
        if (blackSwan.triggered()) {
            return "승인 차례에 BLACK_SWAN_GUARD 발동 — " + blackSwan.reason();
        }
        BtcMarketGuard.Result btc = alignedBtcGateLookup.apply(latest);
        if (btc.blocksEntry()) {
            return "승인 차례에 BTC_MARKET_GUARD " + (btc.unknown() ? "판정 불가" : "발동") + " — " + btc.reason();
        }
        return null;
    }

    /** 비용 기준 손익(매도 순수익 − 투입금, 양쪽 수수료 포함, 총괄 v1.191 §2). */
    public static BigDecimal riskPnl(PaperPositionEntity p) {
        return p.getRealizedPnl();
    }

    /** 실현 자산 경로의 고점 — 초기 자본에서 청산 순서대로 실현 손익을 더한 값의 최대. */
    static BigDecimal realizedEquityPeak(VirtualBalanceEntity s, List<PaperPositionEntity> closed) {
        BigDecimal eq = nz(s.getInitialCapital());
        BigDecimal peak = eq;
        for (PaperPositionEntity p : closed.stream()
                .sorted(Comparator.comparing((PaperPositionEntity x) -> x.getClosedAt() == null ? Instant.EPOCH : x.getClosedAt()))
                .toList()) {
            eq = eq.add(nz(p.getRealizedPnl()));
            peak = peak.max(eq);
        }
        return peak;
    }

    static BigDecimal alignedGrossLossPct(List<PaperPositionEntity> closed, Instant since, BigDecimal cap) {
        BigDecimal loss = closed.stream()
                .filter(p -> p.getClosedAt() != null && !p.getClosedAt().isBefore(since))
                .map(PaperAlignedRiskGuard::riskPnl).filter(v -> v != null && v.signum() < 0)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        return loss.abs().divide(cap, 4, RoundingMode.HALF_UP).multiply(new BigDecimal("100"));
    }

    /** LIVE {@code calcSpikeRate} 와 같은 식 — 30초 창의 첫 관측 대비 변화율(%). 이력은 [시각ms, 가격×1e8]. */
    public static BigDecimal alignedSpikeRate(Deque<long[]> history, long nowMs) {
        if (history == null || history.size() < 2) return BigDecimal.ZERO;
        long[] latest = history.peekLast();
        long[] windowStart = null;
        for (long[] snap : history) {
            if (nowMs - snap[0] <= ALIGNED_SPIKE_WINDOW_MS) {
                windowStart = snap;
                break;
            }
        }
        if (windowStart == null || windowStart == latest || windowStart[1] <= 0) return BigDecimal.ZERO;
        return BigDecimal.valueOf(latest[1]).subtract(BigDecimal.valueOf(windowStart[1]))
                .divide(BigDecimal.valueOf(windowStart[1]), 6, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100));
    }

    static BigDecimal nz(BigDecimal v) {
        return v == null ? BigDecimal.ZERO : v;
    }
}
