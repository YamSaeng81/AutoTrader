package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.entity.paper.PaperOrderEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;

/**
 * 모의투자 세션 읽기 전용 조회·진단 (PaperTradingService 분해 Phase 1, 2026-12-28).
 * 본문은 PaperTradingService 에서 그대로 옮겼다 — 반환 타입·격리 수준(REPEATABLE_READ)·수식 불변.
 */
@Service
@RequiredArgsConstructor
public class PaperSessionQueryService {

    private final VirtualBalanceRepository balanceRepo;
    private final PaperPositionRepository positionRepo;
    private final PaperOrderRepository orderRepo;
    private final MarketDataCacheRepository marketDataCacheRepo;

    @Transactional(readOnly = true)
    public VirtualBalanceEntity getSession(Long sessionId) {
        return balanceRepo.findById(sessionId)
                .orElseThrow(() -> new IllegalArgumentException("세션을 찾을 수 없습니다: id=" + sessionId));
    }

    @Transactional(readOnly = true)
    public VirtualBalanceEntity getSessionBalance(Long sessionId) {
        return getSession(sessionId);
    }

    /**
     * 잔고 + 청산 대기 수를 한 읽기 전용 트랜잭션·한 스냅샷(REPEATABLE READ)에서 읽는다 (2026-11-11, 총괄 v1.150 §3-3).
     * 대기가 있으면 응답은 기록된 총자산을 현재 평가로 내보내지 않는다(컨트롤러).
     */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public PaperTradingService.SessionValuation getSessionValuation(Long sessionId) {
        VirtualBalanceEntity s = getSession(sessionId);
        return new PaperTradingService.SessionValuation(s, positionRepo.findBySessionIdAndStatus(sessionId, "CLOSING").size());
    }

    /** 세션 목록 + 세션별 청산 대기 수 — 한 스냅샷(REPEATABLE READ), 대기 수는 묶음 질의 1회 (v1.150 §3-3). */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<PaperTradingService.SessionValuation> listSessionValuations() {
        List<VirtualBalanceEntity> sessions = balanceRepo.findAllByOrderByIdDesc();
        java.util.Map<Long, Long> pending = new java.util.HashMap<>();
        for (Object[] row : positionRepo.countClosingPerSession()) {
            pending.put(((Number) row[0]).longValue(), ((Number) row[1]).longValue());
        }
        return sessions.stream().map(s -> new PaperTradingService.SessionValuation(s, pending.getOrDefault(s.getId(), 0L))).toList();
    }

    @Transactional(readOnly = true)
    public List<VirtualBalanceEntity> listSessions() {
        return balanceRepo.findAllByOrderByIdDesc();
    }

    @Transactional(readOnly = true)
    public List<MarketDataCacheEntity> getChartCandles(Long sessionId) {
        VirtualBalanceEntity session = getSession(sessionId);
        Instant from = session.getStartedAt() != null ? session.getStartedAt() : Instant.now().minus(7, ChronoUnit.DAYS);
        Instant to = session.getStoppedAt() != null ? session.getStoppedAt() : Instant.now();
        return marketDataCacheRepo.findCandles(session.getCoinPair(), session.getTimeframe(), from, to);
    }

    @Transactional(readOnly = true)
    public List<PaperOrderEntity> getAllOrders(Long sessionId) {
        return orderRepo.findBySessionIdOrderByCreatedAtDesc(sessionId, Pageable.unpaged()).getContent();
    }

    @Transactional(readOnly = true)
    public List<PaperPositionEntity> getOpenPositions(Long sessionId) {
        // v1.148 W4: 청산 대기(CLOSING)도 아직 소유한 미정산 자산이다 — 상태 값 그대로 함께 돌려준다(OPEN 의 뜻은 바꾸지 않음).
        //    종전 PAPER 는 CLOSING 이 생기지 않으므로 결과가 같다.
        // v1.150 S3: 두 상태를 따로 읽어 합치지 않는다 — 한 SQL(status IN OPEN·CLOSING)로 한 스냅샷을 읽는다.
        return positionRepo.findHeldBySessionId(sessionId);
    }

    /** ReflectionTestUtils 로 PaperTradingService.positionRepo 를 대체한 테스트와 호환 확인용. */
    PaperPositionRepository positionRepoRef() {
        return this.positionRepo;
    }

    @Transactional(readOnly = true)
    public List<PaperPositionEntity> getAllPositions(Long sessionId) {
        return positionRepo.findBySessionId(sessionId);
    }

    @Transactional(readOnly = true)
    public Page<PaperOrderEntity> getOrders(Long sessionId, Pageable pageable) {
        return orderRepo.findBySessionIdOrderByCreatedAtDesc(sessionId, pageable);
    }

    // ── 성과 요약 ────────────────────────────────────────────────

    /**
     * 성과 요약 — 세션 금액·포지션 상태/건수·전체 합계를 한 읽기 전용 트랜잭션·한 스냅샷(REPEATABLE READ)에서 만든다
     * (2026-11-11, 총괄 v1.151 S5). 종전 READ COMMITTED 는 세션을 먼저 읽고 포지션을 나중에 읽어, 그 사이 정산이 커밋되면
     * 정산 전 금액과 정산 뒤 완료 표시가 섞였다. 읽기 잠금은 새로 걸지 않는다. 전체 위험 지표도 같은 스냅샷의 완료 목록을 쓴다.
     */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public PerformanceSummaryResponse getOverallPerformance() {
        List<VirtualBalanceEntity> sessions = balanceRepo.findAllByOrderByIdDesc();
        List<PaperPositionEntity> allClosed = new java.util.ArrayList<>();

        BigDecimal totalRealizedPnl = BigDecimal.ZERO;
        BigDecimal totalUnrealizedPnl = BigDecimal.ZERO;
        BigDecimal totalInitialCapital = BigDecimal.ZERO;
        BigDecimal totalFee = BigDecimal.ZERO;
        int totalTrades = 0;
        int totalWins = 0;
        int totalPending = 0;

        List<PerformanceSummaryResponse.SessionPerformance> sessionPerfs = new java.util.ArrayList<>();

        for (VirtualBalanceEntity session : sessions) {
            List<PaperPositionEntity> positions = positionRepo.findBySessionId(session.getId());
            List<PaperPositionEntity> closed = positions.stream().filter(p -> "CLOSED".equals(p.getStatus())).toList();
            allClosed.addAll(closed);
            List<PaperPositionEntity> open   = positions.stream().filter(p -> "OPEN".equals(p.getStatus())).toList();
            // v1.148 W4: 청산 대기는 미정산 보유다 — 완료 거래(closed)에 넣지 않고, 유효 시세가 없으니 미실현손익을 0 으로 메우지 않는다.
            int pending = (int) positions.stream().filter(p -> "CLOSING".equals(p.getStatus())).count();

            BigDecimal sessionUnrealized = open.stream()
                    .map(p -> p.getUnrealizedPnl() != null ? p.getUnrealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal sessionRealized = session.getRealizedPnl() != null ? session.getRealizedPnl() : BigDecimal.ZERO;
            BigDecimal sessionFee = session.getTotalFee() != null ? session.getTotalFee() : BigDecimal.ZERO;
            int wins = (int) closed.stream()
                    .filter(p -> p.getRealizedPnl() != null && p.getRealizedPnl().compareTo(BigDecimal.ZERO) > 0)
                    .count();

            BigDecimal sessionPnl = sessionRealized.add(sessionUnrealized);
            BigDecimal sessionReturn = session.getInitialCapital().compareTo(BigDecimal.ZERO) > 0
                    ? sessionPnl.divide(session.getInitialCapital(), 6, RoundingMode.HALF_UP)
                            .multiply(new BigDecimal("100")).setScale(2, RoundingMode.HALF_UP)
                    : BigDecimal.ZERO;
            BigDecimal sessionWinRate = closed.isEmpty() ? BigDecimal.ZERO
                    : new BigDecimal(wins).divide(new BigDecimal(closed.size()), 6, RoundingMode.HALF_UP)
                            .multiply(new BigDecimal("100")).setScale(1, RoundingMode.HALF_UP);

            RiskMetrics sessionRisk = computeRiskMetrics(closed, session.getInitialCapital());

            sessionPerfs.add(PerformanceSummaryResponse.SessionPerformance.builder()
                    .sessionId(session.getId())
                    .strategyType(session.getStrategyName())
                    .coinPair(session.getCoinPair())
                    .timeframe(session.getTimeframe())
                    .status(session.getStatus())
                    .initialCapital(session.getInitialCapital())
                    // v1.150 §3-3: 청산 대기가 있으면 기록 총자산은 현재 평가가 아니다 — currentAsset 을 비우고 마지막 기록값을 따로 준다.
                    .currentAsset(pending > 0 ? null : session.getTotalKrw())
                    .lastRecordedTotalKrw(pending > 0 ? session.getTotalKrw() : null)
                    .realizedPnl(sessionRealized)
                    .unrealizedPnl(pending > 0 ? null : sessionUnrealized)
                    .totalPnl(pending > 0 ? null : sessionPnl)
                    .returnRatePct(pending > 0 ? null : sessionReturn)
                    .pendingCloseCount(pending)
                    .valuationStatus(pending > 0 ? PaperTradingService.PENDING_VALUATION : "평가 완료")
                    .totalFee(sessionFee)
                    .totalTrades(closed.size())
                    .winCount(wins)
                    .winRatePct(sessionWinRate)
                    .startedAt(session.getStartedAt() != null ? session.getStartedAt().toString() : null)
                    .stoppedAt(session.getStoppedAt() != null ? session.getStoppedAt().toString() : null)
                    .mddPct(sessionRisk.mddPct)
                    .sharpeRatio(sessionRisk.sharpeRatio)
                    .sortinoRatio(sessionRisk.sortinoRatio)
                    .winLossRatio(sessionRisk.winLossRatio)
                    .avgProfitPct(sessionRisk.avgProfitPct)
                    .avgLossPct(sessionRisk.avgLossPct)
                    .maxConsecutiveLoss(sessionRisk.maxConsecutiveLoss)
                    .build());

            totalRealizedPnl = totalRealizedPnl.add(sessionRealized);
            totalUnrealizedPnl = totalUnrealizedPnl.add(sessionUnrealized);
            totalPending += pending;
            totalInitialCapital = totalInitialCapital.add(session.getInitialCapital());
            totalFee = totalFee.add(sessionFee);
            totalTrades += closed.size();
            totalWins += wins;
        }

        BigDecimal totalPnl = totalRealizedPnl.add(totalUnrealizedPnl);
        BigDecimal returnRate = totalInitialCapital.compareTo(BigDecimal.ZERO) > 0
                ? totalPnl.divide(totalInitialCapital, 6, RoundingMode.HALF_UP)
                        .multiply(new BigDecimal("100")).setScale(2, RoundingMode.HALF_UP)
                : BigDecimal.ZERO;
        BigDecimal winRatePct = totalTrades > 0
                ? new BigDecimal(totalWins).divide(new BigDecimal(totalTrades), 6, RoundingMode.HALF_UP)
                        .multiply(new BigDecimal("100")).setScale(1, RoundingMode.HALF_UP)
                : BigDecimal.ZERO;

        // 전체 포트폴리오 리스크 지표: 모든 세션 거래를 합산
        RiskMetrics overallRisk = computeRiskMetrics(allClosed, totalInitialCapital);

        return PerformanceSummaryResponse.builder()
                .totalRealizedPnl(totalRealizedPnl)
                .totalUnrealizedPnl(totalPending > 0 ? null : totalUnrealizedPnl)
                .totalPnl(totalPending > 0 ? null : totalPnl)
                .totalInitialCapital(totalInitialCapital)
                .returnRatePct(totalPending > 0 ? null : returnRate)
                .pendingCloseCount(totalPending)
                .valuationStatus(totalPending > 0 ? PaperTradingService.PENDING_VALUATION : "평가 완료")
                .totalFee(totalFee)
                .totalTrades(totalTrades)
                .winCount(totalWins)
                .lossCount(totalTrades - totalWins)
                .winRatePct(winRatePct)
                .mddPct(overallRisk.mddPct)
                .sharpeRatio(overallRisk.sharpeRatio)
                .sortinoRatio(overallRisk.sortinoRatio)
                .calmarRatio(overallRisk.calmarRatio)
                .winLossRatio(overallRisk.winLossRatio)
                .avgProfitPct(overallRisk.avgProfitPct)
                .avgLossPct(overallRisk.avgLossPct)
                .maxConsecutiveLoss(overallRisk.maxConsecutiveLoss)
                .sessions(sessionPerfs)
                .build();
    }

    // ── 리스크 지표 계산 ──────────────────────────────────────────────────────────

    static class RiskMetrics {
        BigDecimal mddPct;
        BigDecimal sharpeRatio;
        BigDecimal sortinoRatio;
        BigDecimal calmarRatio;
        BigDecimal winLossRatio;
        BigDecimal avgProfitPct;
        BigDecimal avgLossPct;
        int maxConsecutiveLoss;
    }

    /**
     * 종료된 포지션 목록으로 MDD·Sharpe·Sortino·승패비 등 리스크 지표를 계산한다.
     * 3건 미만이면 통계적으로 의미 없으므로 null 반환.
     */
    RiskMetrics computeRiskMetrics(List<PaperPositionEntity> closed, BigDecimal initialCapital) {
        RiskMetrics m = new RiskMetrics();
        if (closed.isEmpty()) return m;

        // closedAt 오름차순 정렬 (null이면 제외)
        List<PaperPositionEntity> sorted = closed.stream()
                .filter(p -> p.getClosedAt() != null && p.getRealizedPnl() != null)
                .sorted(java.util.Comparator.comparing(PaperPositionEntity::getClosedAt))
                .toList();
        if (sorted.isEmpty()) return m;

        // 거래별 수익률 (%)
        List<Double> returns = new ArrayList<>();
        List<Double> profits = new ArrayList<>();
        List<Double> losses  = new ArrayList<>();
        for (PaperPositionEntity pos : sorted) {
            if (pos.getEntryPrice() == null || pos.getSize() == null) continue;
            BigDecimal invested = pos.getEntryPrice().multiply(pos.getSize());
            if (invested.compareTo(BigDecimal.ZERO) <= 0) continue;
            double ret = pos.getRealizedPnl()
                    .divide(invested, 8, RoundingMode.HALF_UP)
                    .doubleValue() * 100.0;
            returns.add(ret);
            if (ret > 0) profits.add(ret);
            else if (ret < 0) losses.add(Math.abs(ret));
        }

        // MDD: 누적 자산 곡선으로 계산
        double equity = initialCapital.doubleValue();
        double peak   = equity;
        double minDD  = 0.0;
        for (PaperPositionEntity pos : sorted) {
            equity += pos.getRealizedPnl().doubleValue();
            if (equity > peak) peak = equity;
            if (peak > 0) {
                double dd = (equity - peak) / peak * 100.0;
                if (dd < minDD) minDD = dd;
            }
        }
        m.mddPct = BigDecimal.valueOf(minDD).setScale(2, RoundingMode.HALF_UP);

        // Sharpe·Sortino: 3건 이상부터 계산
        if (returns.size() >= 3) {
            double avg = returns.stream().mapToDouble(Double::doubleValue).average().orElse(0);
            double std = stdDevPopulation(returns, avg);
            if (std > 0) {
                m.sharpeRatio = BigDecimal.valueOf(avg / std).setScale(4, RoundingMode.HALF_UP);
            }
            double downStd = losses.isEmpty() ? 0.0 : stdDevPopulation(
                    losses.stream().map(v -> -v).toList(), 0.0);
            if (downStd > 0) {
                m.sortinoRatio = BigDecimal.valueOf(avg / downStd).setScale(4, RoundingMode.HALF_UP);
            }
        }

        // Calmar = 평균수익률 / |MDD|
        if (m.sharpeRatio != null && minDD < 0) {
            double avgRet = returns.stream().mapToDouble(Double::doubleValue).average().orElse(0);
            m.calmarRatio = BigDecimal.valueOf(avgRet / Math.abs(minDD)).setScale(4, RoundingMode.HALF_UP);
        }

        // 승패비·평균 수익/손실
        if (!profits.isEmpty() && !losses.isEmpty()) {
            double avgProfit = profits.stream().mapToDouble(Double::doubleValue).average().orElse(0);
            double avgLoss   = losses.stream().mapToDouble(Double::doubleValue).average().orElse(0);
            m.avgProfitPct   = BigDecimal.valueOf(avgProfit).setScale(2, RoundingMode.HALF_UP);
            m.avgLossPct     = BigDecimal.valueOf(-avgLoss).setScale(2, RoundingMode.HALF_UP);
            if (avgLoss > 0) {
                m.winLossRatio = BigDecimal.valueOf(avgProfit / avgLoss).setScale(4, RoundingMode.HALF_UP);
            }
        }

        // 최대 연속 손실
        int maxCons = 0, cons = 0;
        for (PaperPositionEntity pos : sorted) {
            if (pos.getRealizedPnl().compareTo(BigDecimal.ZERO) < 0) {
                maxCons = Math.max(maxCons, ++cons);
            } else {
                cons = 0;
            }
        }
        m.maxConsecutiveLoss = maxCons;
        return m;
    }

    double stdDevPopulation(List<Double> values, double mean) {
        if (values.size() < 2) return 0.0;
        double variance = values.stream().mapToDouble(v -> (v - mean) * (v - mean)).sum() / values.size();
        return Math.sqrt(variance);
    }

    /** 이 세션의 청산 대기 수 — 정지 API 가 정산 완료 여부를 알리는 데 쓴다. */
    public long pendingCloseCount(Long sessionId) {
        return positionRepo.findBySessionIdAndStatus(sessionId, "CLOSING").size();
    }
}
