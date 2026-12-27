package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

/**
 * /api/v1/trading/performance 의 DYNAMIC REAL 읽기 전용 요약 (2026-12-22, 1월 적용 준비).
 *
 * <p>대상: dynamic_session 중 tradingMode='REAL' 이고 status != 'DELETED'. 포지션은 session_kind='DYNAMIC' 만 읽는다
 * (DYN_PAPER·paper_trading 미조회). LIVE 집계 필드는 건드리지 않고 {@code dynamicRealSessions}·{@code dynamicSummary} 만 채운다.
 * 거래 수·승률 기준은 LIVE 요약과 같다: CLOSED + ExitReason.isTrade + closedSince 필터.</p>
 */
@Service
public class DynamicPerformanceSummaryService {

    private static final BigDecimal HUNDRED = new BigDecimal("100");

    private final DynamicSessionRepository dynamicSessionRepository;
    private final PositionRepository positionRepository;

    public DynamicPerformanceSummaryService(DynamicSessionRepository dynamicSessionRepository,
                                            PositionRepository positionRepository) {
        this.dynamicSessionRepository = dynamicSessionRepository;
        this.positionRepository = positionRepository;
    }

    @Transactional(readOnly = true)
    public void enrich(PerformanceSummaryResponse target, Instant closedSince) {
        if (target == null) return;
        List<DynamicSessionEntity> sessions = dynamicSessionRepository.findByTradingModeAndStatusNot("REAL", "DELETED").stream()
                .filter(s -> "REAL".equals(s.getTradingMode()))   // 저장소 조건의 방어적 재확인
                .filter(s -> !"DELETED".equals(s.getStatus()))
                .toList();

        List<PerformanceSummaryResponse.SessionPerformance> perfs = new ArrayList<>();
        BigDecimal capital = BigDecimal.ZERO, realized = BigDecimal.ZERO, unrealized = BigDecimal.ZERO;
        int trades = 0, wins = 0;

        for (DynamicSessionEntity s : sessions) {
            List<PositionEntity> positions = positionRepository.findBySessionKindAndSessionId("DYNAMIC", s.getId());
            List<PositionEntity> closed = positions.stream()
                    .filter(p -> "CLOSED".equals(p.getStatus()))
                    .filter(p -> ExitReason.isTrade(p.getExitReason()))
                    .filter(p -> closedSince == null || p.getClosedAt() == null || !p.getClosedAt().isBefore(closedSince))
                    .toList();
            List<PositionEntity> open = positions.stream().filter(p -> "OPEN".equals(p.getStatus())).toList();

            BigDecimal r = sum(closed, true);
            BigDecimal u = sum(open, false);
            BigDecimal fee = closed.stream().map(p -> nz(p.getPositionFee())).reduce(BigDecimal.ZERO, BigDecimal::add);
            int w = (int) closed.stream().filter(p -> p.getRealizedPnl() != null && p.getRealizedPnl().signum() > 0).count();
            BigDecimal init = nz(s.getInitialCapital());
            BigDecimal pnl = r.add(u);

            perfs.add(PerformanceSummaryResponse.SessionPerformance.builder()
                    .sessionId(s.getId())
                    .strategyType(s.getStrategyType())
                    .coinPair(s.getCurrentCoinPair())
                    .timeframe(s.getTimeframe())
                    .status(s.getStatus())
                    .initialCapital(init)
                    .currentAsset(s.getTotalAssetKrw())
                    .realizedPnl(r)
                    .unrealizedPnl(u)
                    .totalPnl(pnl)
                    .returnRatePct(rate(pnl, init))
                    .totalFee(fee)
                    .totalTrades(closed.size())
                    .winCount(w)
                    .winRatePct(winRate(w, closed.size()))
                    .startedAt(s.getStartedAt() != null ? s.getStartedAt().toString() : null)
                    .stoppedAt(s.getStoppedAt() != null ? s.getStoppedAt().toString() : null)
                    .build());

            capital = capital.add(init);
            realized = realized.add(r);
            unrealized = unrealized.add(u);
            trades += closed.size();
            wins += w;
        }
        BigDecimal total = realized.add(unrealized);
        target.setDynamicRealSessions(perfs);
        target.setDynamicSummary(PerformanceSummaryResponse.DynamicSummary.builder()
                .sessionCount(sessions.size())
                .totalInitialCapital(capital)
                .totalRealizedPnl(realized)
                .totalUnrealizedPnl(unrealized)
                .totalPnl(total)
                .returnRatePct(rate(total, capital))
                .totalTrades(trades)
                .winCount(wins)
                .winRatePct(winRate(wins, trades))
                .build());
    }

    private static BigDecimal sum(List<PositionEntity> ps, boolean realized) {
        return ps.stream().map(p -> nz(realized ? p.getRealizedPnl() : p.getUnrealizedPnl()))
                .reduce(BigDecimal.ZERO, BigDecimal::add);
    }

    private static BigDecimal nz(BigDecimal v) { return v != null ? v : BigDecimal.ZERO; }

    private static BigDecimal rate(BigDecimal pnl, BigDecimal base) {
        return base.signum() > 0
                ? pnl.divide(base, 6, RoundingMode.HALF_UP).multiply(HUNDRED).setScale(2, RoundingMode.HALF_UP)
                : BigDecimal.ZERO;
    }

    private static BigDecimal winRate(int wins, int n) {
        return n > 0
                ? new BigDecimal(wins).divide(new BigDecimal(n), 6, RoundingMode.HALF_UP).multiply(HUNDRED).setScale(1, RoundingMode.HALF_UP)
                : BigDecimal.ZERO;
    }
}
