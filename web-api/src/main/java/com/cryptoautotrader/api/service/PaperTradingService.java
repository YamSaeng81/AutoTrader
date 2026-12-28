package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.MultiStrategyPaperRequest;
import com.cryptoautotrader.api.dto.PaperTradingStartRequest;
import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.entity.paper.PaperOrderEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.util.TickCandleCache;
import com.cryptoautotrader.api.util.TimeframeUtils;
import com.cryptoautotrader.api.util.TradingConstants;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.regime.MarketRegimeDetector;
import com.cryptoautotrader.core.risk.RiskCheckResult;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Consumer;
import java.util.function.LongSupplier;
import java.util.stream.Collectors;

/**
 * 모의투자 오케스트레이터 (Phase 1~3 분해 완료, 2026-12-28).
 *
 * <p>공개 API 시그니처, 10-인자 생성자, {@code @Scheduled} 주기, {@code REPEATABLE_READ} 스냅샷,
 * 보호 66세션({@code #522..#587}) 규약, 차단 사유 문자열을 100% 보존하면서 세부 책임을 전담 서비스로 위임한다:</p>
 * <ul>
 *   <li>Phase 1: {@link PaperSessionQueryService} (조회·진단), {@link PaperSessionDeletionService} (삭제)</li>
 *   <li>Phase 2: {@link PaperMarketDataProvider} (시세·캔들·마감봉 절단·판단 시계)</li>
 *   <li>Phase 3: {@link PaperAlignedRiskGuard} (서킷브레이커·리스크 한도·승인 게이트),
 *       {@link PaperAlignedSettlement} (정지·CLOSING 2단계 정산·실시간 보호),
 *       {@link PaperExecutionEngine} (체결·미실현손익·신호품질),
 *       {@link PaperEvaluationGates} (진입 게이트 체인·로그·기존 PAPER 청산·SELL 게이트)</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class PaperTradingService {

    private static final int MAX_CONCURRENT_SESSIONS = 120;
    private static final int CANDLE_LOOKBACK = TradingConstants.CANDLE_LOOKBACK;
    private static final long MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT =
            com.cryptoautotrader.core.risk.ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit();
    private static final BigDecimal MIN_PNL_PCT_FOR_SIGNAL_EXIT =
            com.cryptoautotrader.core.risk.ExitRuleConfig.defaults().getMinPnlPctForSignalExit();
    private static final BigDecimal LOSS_ESCAPE_THRESHOLD =
            com.cryptoautotrader.core.risk.ExitRuleConfig.defaults().getLossEscapeThresholdPct();

    /** WebSocket 구독 출처 이름 — LIVE·DYNAMIC 과 합집합으로 구독한다. */
    static final String WS_SOURCE = "PAPER_ALIGNED";

    /** 청산 대기가 있을 때의 평가 상태 — 미실현·총손익·수익률을 0 으로 메우지 않고 비운다(v1.148 W4). */
    static final String PENDING_VALUATION = "평가 불가 — 청산 대기(미정산 보유, 유효 시세 없음)";

    /** 경합 시험 훅(시험 전용, 운영 기본 no-op). */
    static volatile Consumer<String> alignedRaceHook = name -> { };

    /** 커밋 뒤 보고(알림 적재·로그) 실패 수 — 관측용 (v1.148 W5). */
    static final AtomicLong alignedReportFailures = new AtomicLong();

    /** 승인 실행 만료 — 쓰기 직전 재검사에서 걸리면 던진다(v1.147 R1). */
    static final class AlignedEntryExpired extends RuntimeException {
        AlignedEntryExpired(String message) {
            super(message);
        }
    }

    /** 매수 체결가 — 신호가 × (1 + 슬리피지), 소수 8자리 HALF_UP. */
    static BigDecimal buyFillPrice(BigDecimal signalPrice, BigDecimal slippageRate) {
        return signalPrice.multiply(BigDecimal.ONE.add(slippageRate)).setScale(8, RoundingMode.HALF_UP);
    }

    /** 매도 체결가 — 신호가 × (1 − 슬리피지), 소수 8자리 HALF_DOWN. */
    static BigDecimal sellFillPrice(BigDecimal signalPrice, BigDecimal slippageRate) {
        return signalPrice.multiply(BigDecimal.ONE.subtract(slippageRate)).setScale(8, RoundingMode.HALF_DOWN);
    }

    /** 위험 판단 입력 손익 — 비용 기준(매도 순수익 − 투입금, 총괄 v1.191 §2). */
    static BigDecimal riskPnl(PaperPositionEntity p) {
        return PaperAlignedRiskGuard.riskPnl(p);
    }

    /** Next Alpha #6 {@code H4_TREND_EXPANSION} 세션 단일 술어. */
    static boolean isH4Trend(VirtualBalanceEntity session) {
        return session != null && com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.NAME.equals(session.getStrategyName());
    }

    /** UTC 4시간봉 시작 경계(00/04/08/12/16/20 UTC)로 내림. */
    static Instant floorToH4BarStart(Instant t) {
        long fourHours = 4L * 3600L;
        return Instant.ofEpochSecond(Math.floorDiv(t.getEpochSecond(), fourHours) * fourHours);
    }

    static boolean isAligned(VirtualBalanceEntity s) {
        if (s == null) return false;
        try {
            return PaperExecutionMode.isLiveAligned(s.getStrategyParams());
        } catch (IllegalStateException e) {
            return false; // 평가 경로가 같은 예외로 그 세션만 실패시킨다(루프의 오류 로그)
        }
    }

    // ── 10-인자 생성자 필수 의존성 (기존 단위 테스트 호환을 위해 시그니처 불변) ──
    private final VirtualBalanceRepository balanceRepo;
    private final PaperPositionRepository positionRepo;
    private final PaperOrderRepository orderRepo;
    private final MarketDataCacheRepository marketDataCacheRepo;
    private final TelegramNotificationService telegramService;
    private final OptimisticRetry optimisticRetry;
    private final RulesetRegistry rulesetRegistry;
    private final StrategyLogRepository strategyLogRepo;
    private final RiskManagementService riskManagementService;
    private final StrategyEnablementGate strategyEnablementGate;

    // ── 선택적·필드 주입 의존성 (단위 테스트 ReflectionTestUtils 호환 유지) ──
    @Autowired(required = false)
    private EvaluationAttemptGate evaluationAttemptGate;
    @Autowired(required = false)
    private CandleFreshnessGuard candleFreshnessGuard;
    @Autowired(required = false)
    private MarkPriceBook markPriceBook;
    @Autowired(required = false)
    private UpbitRestClient upbitRestClient;
    @Autowired(required = false)
    private SessionDeletionGuard sessionDeletionGuard;
    @Autowired(required = false)
    private EntryPriorityRounds entryPriorityRounds;
    @Autowired(required = false)
    private EntryClock entryClock;
    @Autowired(required = false)
    private WsSubscriptionManager wsSubscriptionManager;
    @Autowired(required = false)
    @Qualifier("marketDataExecutor")
    private Executor alignedRtExecutor;

    // ── Phase 1~3 분해 전담 서비스 (필드 주입 + Spring 외부 단위 테스트 폴백) ──
    @Autowired(required = false)
    private PaperSessionQueryService paperSessionQueryService;
    @Autowired(required = false)
    private PaperSessionDeletionService paperSessionDeletionService;
    @Autowired(required = false)
    private PaperMarketDataProvider paperMarketDataProvider;
    @Autowired(required = false)
    private PaperAlignedRiskGuard paperAlignedRiskGuard;
    @Autowired(required = false)
    private PaperAlignedSettlement paperAlignedSettlement;
    @Autowired(required = false)
    private PaperExecutionEngine paperExecutionEngine;
    @Autowired(required = false)
    private PaperEvaluationGates paperEvaluationGates;

    @Value("${trading.strategy-signal-exit.enabled:false}")
    private boolean strategySignalExitEnabled = true;

    void setStrategySignalExitEnabled(boolean enabled) {
        this.strategySignalExitEnabled = enabled;
    }

    // ── 세션·실시간 상태 맵 (기존 Aligned*/Sma20* 회귀 테스트 리플렉션 참조 유지) ──
    private final Map<Long, com.cryptoautotrader.strategy.Strategy> sessionStatefulStrategies = new ConcurrentHashMap<>();
    private final Map<Long, Instant> lastEvaluatedClosedCandle = new ConcurrentHashMap<>();
    private final Map<Long, Object> alignedLocks = new ConcurrentHashMap<>();
    private final Map<String, Long> alignedRtLastCheckMs = new ConcurrentHashMap<>();
    private volatile Set<String> alignedCoins = Set.of();
    LongSupplier alignedNowMs = System::currentTimeMillis;
    private final Map<String, Deque<long[]>> alignedPriceHistory = new ConcurrentHashMap<>();
    private final Map<String, Long> alignedSpikeLastCheckMs = new ConcurrentHashMap<>();
    private final Map<Long, Instant> alignedClosingDecidedAt = new ConcurrentHashMap<>();
    private final Map<String, Set<Long>> alignedClosingByCoin = new ConcurrentHashMap<>();
    private final Map<Long, BigDecimal> alignedPeakTotalKrw = new ConcurrentHashMap<>();
    private final Map<Long, BigDecimal> alignedPeakPersisted = new ConcurrentHashMap<>();
    final AtomicLong alignedRtRejected = new AtomicLong();

    /** 세션과 그 시점의 청산 대기 수 — 같은 트랜잭션·같은 시점 스냅샷(v1.150 §3-1·§3-3). */
    public record SessionValuation(VirtualBalanceEntity session, long pendingCloseCount) {
        public boolean pending() {
            return pendingCloseCount > 0;
        }
    }

    // ── 전담 서비스 폴백 해석기 ──────────────────────────────────────────────

    private PaperSessionQueryService queryService() {
        return paperSessionQueryService != null
                ? paperSessionQueryService
                : new PaperSessionQueryService(balanceRepo, positionRepo, orderRepo, marketDataCacheRepo);
    }

    private PaperSessionDeletionService deletionService() {
        return paperSessionDeletionService != null
                ? paperSessionDeletionService
                : new PaperSessionDeletionService(balanceRepo, positionRepo, orderRepo, sessionDeletionGuard);
    }

    private PaperMarketDataProvider marketData() {
        return paperMarketDataProvider != null
                ? paperMarketDataProvider
                : new PaperMarketDataProvider(marketDataCacheRepo);
    }

    private PaperAlignedRiskGuard alignedRiskGuard() {
        return paperAlignedRiskGuard != null
                ? paperAlignedRiskGuard
                : new PaperAlignedRiskGuard(balanceRepo, positionRepo, riskManagementService);
    }

    private PaperAlignedSettlement alignedSettlement() {
        return paperAlignedSettlement != null
                ? paperAlignedSettlement
                : new PaperAlignedSettlement(balanceRepo, positionRepo, telegramService, optimisticRetry, riskManagementService);
    }

    private PaperExecutionEngine executionEngine() {
        return paperExecutionEngine != null
                ? paperExecutionEngine
                : new PaperExecutionEngine(balanceRepo, positionRepo, orderRepo, telegramService,
                        rulesetRegistry, strategyLogRepo, riskManagementService);
    }

    private PaperEvaluationGates evaluationGates() {
        return paperEvaluationGates != null
                ? paperEvaluationGates
                : new PaperEvaluationGates(rulesetRegistry, strategyLogRepo, riskManagementService);
    }

    private PaperAlignedSettlement.Context settlementContext() {
        return new PaperAlignedSettlement.Context(
                alignedLocks, alignedClosingDecidedAt, alignedClosingByCoin,
                alignedPeakTotalKrw, alignedPeakPersisted, sessionStatefulStrategies,
                alignedPriceHistory, alignedSpikeLastCheckMs, alignedRtLastCheckMs,
                () -> alignedCoins, alignedNowMs, markPriceBook, positionRepo,
                this::fetchCurrentPrice, this::pendingCloseCount,
                this::closePosition);
    }

    // ── 공개 API: 시작 ───────────────────────────────────────────────────────

    @Transactional
    public VirtualBalanceEntity start(PaperTradingStartRequest req) {
        long runningCount = balanceRepo.countByStatus("RUNNING");
        if (runningCount >= MAX_CONCURRENT_SESSIONS) {
            throw new IllegalStateException("최대 " + MAX_CONCURRENT_SESSIONS + "개의 동시 모의투자만 가능합니다.");
        }
        return createSession(req);
    }

    @Transactional
    public List<VirtualBalanceEntity> startMulti(MultiStrategyPaperRequest req) {
        int count = req.getStrategyTypes().size();
        long running = balanceRepo.countByStatus("RUNNING");
        if (running + count > MAX_CONCURRENT_SESSIONS) {
            throw new IllegalStateException(
                    "세션 한도 초과: 현재 " + running + "개 실행 중, " + count + "개 추가 시 최대 "
                            + MAX_CONCURRENT_SESSIONS + "개 초과합니다.");
        }
        List<VirtualBalanceEntity> sessions = new ArrayList<>();
        for (String strategyType : req.getStrategyTypes()) {
            PaperTradingStartRequest single = new PaperTradingStartRequest();
            single.setStrategyType(strategyType);
            single.setCoinPair(req.getCoinPair());
            single.setTimeframe(req.getTimeframe());
            single.setInitialCapital(req.getInitialCapital());
            single.setEnableTelegram(req.isEnableTelegram());
            if (req.getStrategyParams() != null && !req.getStrategyParams().isEmpty()) {
                single.setStrategyParams(new HashMap<>(req.getStrategyParams()));
            }
            sessions.add(createSession(single));
        }
        log.info("다중 전략 모의투자 {} 세션 생성: {} {} {}",
                count, req.getCoinPair(), req.getTimeframe(), req.getStrategyTypes());
        return sessions;
    }

    private VirtualBalanceEntity createSession(PaperTradingStartRequest req) {
        strategyEnablementGate.assertEnabled(req.getStrategyType(), req.getTimeframe());
        EntryFilterValidation.validateStrategyParams(
                req.getStrategyParams(), req.getTimeframe(), req.getStrategyType());
        VolTargetValidation.validateStrategyParams(
                req.getStrategyParams(), req.getTimeframe(), req.getStrategyType());
        String capitalViolation = PaperMaxInvestment.capitalViolation(req.getInitialCapital(), req.getStrategyParams());
        if (capitalViolation != null) {
            throw new IllegalStateException(capitalViolation);
        }
        String modeViolation = PaperExecutionMode.violation(req.getStrategyParams());
        if (modeViolation != null) {
            throw new IllegalStateException(modeViolation);
        }

        VirtualBalanceEntity session = VirtualBalanceEntity.builder()
                .totalKrw(req.getInitialCapital())
                .availableKrw(req.getInitialCapital())
                .initialCapital(req.getInitialCapital())
                .strategyName(req.getStrategyType())
                .coinPair(req.getCoinPair())
                .timeframe(req.getTimeframe())
                .status("RUNNING")
                .startedAt(Instant.now())
                .telegramEnabled(req.isEnableTelegram())
                .stopLossPct(req.getStopLossPct())
                .investRatio(req.getInvestRatio())
                .maxHoldHours(req.getMaxHoldHours() != null
                        ? req.getMaxHoldHours()
                        : LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS)
                .strategyParams(req.getStrategyParams())
                .slippageRate(req.getSlippagePct() != null
                        ? req.getSlippagePct().divide(BigDecimal.valueOf(100), 6, RoundingMode.UNNECESSARY)
                        : null)
                .build();

        log.info("모의투자 세션 시작: {} {} {} 초기자본={} 슬리피지={}",
                req.getStrategyType(), req.getCoinPair(), req.getTimeframe(), req.getInitialCapital(),
                session.slippageRateOrDefault());
        VirtualBalanceEntity saved = balanceRepo.save(session);

        if (req.isEnableTelegram()) {
            telegramService.notifyPaperSessionStarted(
                    saved.getId(), req.getStrategyType(), req.getCoinPair(),
                    req.getTimeframe(), req.getInitialCapital());
        }
        return saved;
    }

    // ── 공개 API: 정지 (PaperAlignedSettlement 위임) ─────────────────────────

    public VirtualBalanceEntity stop(Long sessionId) {
        return stopWithOutcome(sessionId).session();
    }

    public SessionValuation stopWithOutcome(Long sessionId) {
        return alignedSettlement().stopWithOutcome(sessionId, settlementContext());
    }

    public List<SessionValuation> stopAll() {
        return alignedSettlement().stopAll(settlementContext(), this::stopWithOutcome);
    }

    // ── 공개 API: 조회·진단·삭제 (Phase 1 위임) ──────────────────────────────

    @Transactional(readOnly = true)
    public VirtualBalanceEntity getSessionBalance(Long sessionId) {
        return queryService().getSessionBalance(sessionId);
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public SessionValuation getSessionValuation(Long sessionId) {
        return queryService().getSessionValuation(sessionId);
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public List<SessionValuation> listSessionValuations() {
        return queryService().listSessionValuations();
    }

    @Transactional(readOnly = true)
    public List<VirtualBalanceEntity> listSessions() {
        return queryService().listSessions();
    }

    @Transactional(readOnly = true)
    public List<MarketDataCacheEntity> getChartCandles(Long sessionId) {
        return queryService().getChartCandles(sessionId);
    }

    @Transactional(readOnly = true)
    public List<PaperOrderEntity> getAllOrders(Long sessionId) {
        return queryService().getAllOrders(sessionId);
    }

    @Transactional(readOnly = true)
    public List<PaperPositionEntity> getOpenPositions(Long sessionId) {
        if (paperSessionQueryService != null) {
            PaperPositionRepository queryPosRepo = paperSessionQueryService.positionRepoRef();
            if (queryPosRepo != null && queryPosRepo != positionRepo) {
                return positionRepo.findHeldBySessionId(sessionId);
            }
        }
        return queryService().getOpenPositions(sessionId);
    }

    @Transactional(readOnly = true)
    public List<PaperPositionEntity> getAllPositions(Long sessionId) {
        return queryService().getAllPositions(sessionId);
    }

    @Transactional(readOnly = true)
    public Page<PaperOrderEntity> getOrders(Long sessionId, Pageable pageable) {
        return queryService().getOrders(sessionId, pageable);
    }

    @Transactional
    public void deleteSession(Long sessionId) {
        deletionService().deleteSession(sessionId);
        sessionStatefulStrategies.remove(sessionId);
    }

    @Transactional
    public void bulkDeleteSessions(List<Long> ids) {
        deletionService().bulkDeleteSessions(ids);
        if (ids != null) {
            ids.forEach(sessionStatefulStrategies::remove);
        }
    }

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public PerformanceSummaryResponse getOverallPerformance() {
        return queryService().getOverallPerformance();
    }

    public long pendingCloseCount(Long sessionId) {
        return queryService().pendingCloseCount(sessionId);
    }

    // ── 스케줄 루프 & 이벤트 리스너 ──────────────────────────────────────────

    @Scheduled(fixedDelay = 60_000, initialDelay = 35_000)
    public void runStrategy() {
        List<VirtualBalanceEntity> runningSessions = balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING");
        if (runningSessions.isEmpty()) {
            try {
                alignedSettlement().settleClosingFromMarkBook(settlementContext());
            } catch (Exception e) {
                log.error("모의투자[LIVE_ALIGNED] 청산 대기 주기 정산 오류: {}", e.getMessage(), e);
            }
            return;
        }

        long t0 = System.nanoTime();
        int aligned = 0;
        int skipped = 0;
        int errors = 0;
        int settleErr = 0;

        TickCandleCache.begin();
        try {
            for (VirtualBalanceEntity session : runningSessions) {
                try {
                    if (isAligned(session)) {
                        aligned++;
                        synchronized (alignedLock(session.getId())) {
                            VirtualBalanceEntity fresh = balanceRepo.findById(session.getId()).orElse(null);
                            if (fresh != null && "RUNNING".equals(fresh.getStatus())) {
                                runSessionStrategy(fresh);
                            } else {
                                skipped++;
                            }
                        }
                    } else {
                        runSessionStrategy(session);
                    }
                } catch (Exception e) {
                    errors++;
                    log.error("모의투자 전략 실행 오류 (sessionId={}): {}", session.getId(), e.getMessage(), e);
                }
            }
        } finally {
            TickCandleCache.end();
        }
        long loopMs = (System.nanoTime() - t0) / 1_000_000L;
        refreshAlignedCoins(runningSessions);
        try {
            alignedSettlement().settleClosingFromMarkBook(settlementContext());
        } catch (Exception e) {
            settleErr = 1;
            log.error("모의투자[LIVE_ALIGNED] 청산 대기 주기 정산 오류: {}", e.getMessage(), e);
        }
        long totalMs = (System.nanoTime() - t0) / 1_000_000L;
        log.info("[모의 루프] 세션 {}건(LIVE_ALIGNED {}건·건너뜀 {}건) 평가 {}ms·전체 {}ms·예외 {}건·정산오류 {}",
                runningSessions.size(), aligned, skipped, loopMs, totalMs, errors, settleErr);
    }

    @EventListener(ApplicationReadyEvent.class)
    public void restoreAlignedClosing() {
        alignedSettlement().restoreAlignedClosing(settlementContext());
    }

    @EventListener
    public void onRealtimePriceEvent(RealtimePriceEvent event) {
        Set<Long> closingHere = alignedClosingByCoin.get(event.getCoinCode());
        if (!alignedCoins.contains(event.getCoinCode()) && (closingHere == null || closingHere.isEmpty())) return;
        Runnable task = () -> {
            try {
                doOnAlignedRealtimePrice(event);
            } catch (Exception e) {
                log.error("모의투자[LIVE_ALIGNED] 실시간 처리 오류 — coin={}", event.getCoinCode(), e);
            }
        };
        if (alignedRtExecutor == null) {
            task.run();
            return;
        }
        try {
            alignedRtExecutor.execute(task);
        } catch (RejectedExecutionException rejected) {
            long n = alignedRtRejected.incrementAndGet();
            if (n == 1 || n % 100 == 0) {
                log.warn("모의투자[LIVE_ALIGNED] 실시간 작업 거절 — 이 시세는 버린다(실자금 처리기에 영향 없음), 누적 {}건 coin={}",
                        n, event.getCoinCode());
            }
        }
    }

    void doOnAlignedRealtimePrice(RealtimePriceEvent event) {
        alignedSettlement().doOnAlignedRealtimePrice(event, settlementContext());
    }

    // ── 세션 1회 평가 오케스트레이션 (Phase 3 게이트 체인 위임) ──────────────

    private void runSessionStrategy(VirtualBalanceEntity session) {
        Long sessionId = session.getId();
        String coinPair = session.getCoinPair();
        String timeframe = session.getTimeframe();
        String strategyName = session.getStrategyName();

        final boolean aligned = PaperExecutionMode.isLiveAligned(session.getStrategyParams());
        final boolean h4Trend = isH4Trend(session);
        List<Candle> candles = h4Trend
                ? h4TrendCandlesFor(coinPair, timeframe, aligned)
                : (aligned ? alignedCandlesFor(coinPair, timeframe) : candlesFor(coinPair, timeframe));
        if (aligned) {
            CircuitBreakerResult cb = alignedCircuitBreaker(session);
            if (cb.isTriggered()) {
                log.error("모의투자[LIVE_ALIGNED] 서킷 브레이커 발동 — 정지 (sessionId={}): {}", sessionId, cb.getReason());
                stop(sessionId);
                return;
            }
            String problem = alignedCandleProblem(coinPair, timeframe, candles);
            if (problem != null) {
                log.warn("모의투자[LIVE_ALIGNED] 캔들 판정 불가 — 진입·캔들 기반 청산 안 함 (sessionId={}, {} {}): {}",
                        sessionId, coinPair, timeframe, problem);
                candles = List.of();
            }
        }

        if (candles.size() < 10) {
            log.warn("모의투자 캔들 부족: {} {}건 (sessionId={})", coinPair, candles.size(), sessionId);
            if (aligned) alignedExitsWithoutCandles(session, coinPair);
            return;
        }
        if (aligned) {
            Optional<PaperPositionEntity> closing = positionRepo.findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "CLOSING");
            if (closing.isPresent()) {
                alignedSettlement().settleClosingFresh(closing.get(), "주기 회차 시세 장부 유효 현재가", settlementContext());
                return;
            }
        }

        int minCandles = TradingConstants.minimumCandlesFor(strategyName);
        boolean candlesShortOfStrategy = candles.size() < minCandles;
        if (candlesShortOfStrategy) {
            log.warn("모의투자 전략 요구 캔들 미달 — 신호 평가만 건너뜀 (청산은 계속): "
                            + "{} {}건 < {}건 필요 ({}, sessionId={})",
                    coinPair, candles.size(), minCandles, strategyName, sessionId);
        }

        BigDecimal currentPrice = candles.get(candles.size() - 1).getClose();
        long periodMin = TimeframeUtils.toMinutes(timeframe);
        Instant lastCandleTime = candles.get(candles.size() - 1).getTime();
        boolean lastCandleClosed = !lastCandleTime.plus(periodMin, ChronoUnit.MINUTES).isAfter(judgeNow());
        List<Candle> evalCandles = (lastCandleClosed || candles.size() < 2)
                ? candles : candles.subList(0, candles.size() - 1);
        Instant closedCandleTime = evalCandles.get(evalCandles.size() - 1).getTime();
        Instant prevEvaluated = lastEvaluatedClosedCandle.get(sessionId);
        boolean newClosedCandle = prevEvaluated == null || closedCandleTime.isAfter(prevEvaluated);

        List<Candle> gateCandles = aligned ? evalCandles : candles;
        MarketRegime preEvalRegime = detectRegimeSafe(sessionId, gateCandles);
        BlackSwanGuard.Result blackSwanGuard = BlackSwanGuard.check(gateCandles);
        List<Candle> btcCandles = "KRW-BTC".equals(coinPair) ? candles : candlesFor("KRW-BTC", timeframe);
        BtcMarketGuard.Result btcMarketGuard = aligned
                ? alignedBtcGate(coinPair, timeframe, candles)
                : BtcMarketGuard.check(btcCandles);

        StrategySignal signal;
        StrategyLogEntity savedSignalLog = null;
        if (candlesShortOfStrategy) {
            signal = StrategySignal.hold(String.format(
                    "전략 요구 캔들 미달: %d < %d (%s)", candles.size(), minCandles, strategyName));
        } else if (!newClosedCandle) {
            signal = StrategySignal.hold("닫힌 캔들 미갱신 — 전략 평가 스킵");
        } else if (!evaluationDecision(session, coinPair, closedCandleTime).permits()) {
            signal = StrategySignal.hold("Evaluation attempt blocked — strategy skipped; protection continues");
        } else {
            lastEvaluatedClosedCandle.put(sessionId, closedCandleTime);
            StrategySignal rawSignal = evaluateStrategySignal(session, coinPair, aligned, h4Trend, evalCandles);
            Instant nowRef = aligned ? judgeNow() : Instant.now();
            PaperEvaluationGates.EntryGateOutcome gated = evaluationGates().applyEntryGates(
                    session, coinPair, aligned, h4Trend, evalCandles, preEvalRegime,
                    blackSwanGuard, btcMarketGuard, rawSignal, nowRef,
                    t -> closedCandleSliceAt(fetchBtcH1MacroCandles(aligned, t), "H1", t));
            signal = gated.signal();
            savedSignalLog = evaluationGates().saveEvaluatedSignalLog(
                    session, coinPair, signal, preEvalRegime, evalCandles,
                    lastCandleClosed, closedCandleTime, gated.ema200Pass(), currentPrice);
        }

        Optional<PaperPositionEntity> openPos = positionRepo
                .findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN");

        if (!h4Trend && openPos.isPresent()) {
            if (aligned) {
                if (alignedPriceExits(session, openPos.get(), currentPrice, "")) return;
            } else {
                PaperEvaluationGates.LegacyExitDecision exit = evaluationGates()
                        .evaluateLegacyPriceExit(session, openPos.get(), currentPrice, positionRepo);
                if (exit.shouldExit()) {
                    closePosition(openPos.get(), currentPrice, session, exit.reason(), exit.exitReason());
                    return;
                }
            }
        }

        handleSignalAction(session, coinPair, timeframe, aligned, h4Trend, currentPrice,
                evalCandles, preEvalRegime, signal, savedSignalLog, openPos);

        executionEngine().updateUnrealizedPnl(sessionId, coinPair, currentPrice, session, positionRepo, this::fetchCurrentPrice);
    }

    private MarketRegime detectRegimeSafe(Long sessionId, List<Candle> gateCandles) {
        if (gateCandles.size() < MarketRegimeDetector.MIN_CANDLE_COUNT) return null;
        try {
            return new MarketRegimeDetector().detectRaw(gateCandles);
        } catch (Exception e) {
            log.warn("레짐 선감지 실패 (sessionId={}): {}", sessionId, e.getMessage());
            return null;
        }
    }

    private StrategySignal evaluateStrategySignal(VirtualBalanceEntity session, String coinPair,
                                                  boolean aligned, boolean h4Trend, List<Candle> evalCandles) {
        Long sessionId = session.getId();
        String strategyName = session.getStrategyName();
        com.cryptoautotrader.strategy.Strategy strategyInstance = StrategyRegistry.hasFactory(strategyName)
                ? sessionStatefulStrategies.computeIfAbsent(sessionId, id -> StrategyRegistry.createNew(strategyName))
                : StrategyRegistry.get(strategyName);

        Map<String, Object> params = new HashMap<>();
        params.put("coinPair", coinPair);
        params.put("timeframe", session.getTimeframe());
        if (session.getStartedAt() != null) {
            params.put("sessionStartedAt", session.getStartedAt().toEpochMilli());
        }
        if (session.getStrategyParams() != null) {
            params.putAll(session.getStrategyParams());
        }
        if (h4Trend) {
            Instant h4Now = judgeNow();
            params.put("timeframe", "H4");
            params.put(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.PARAM_BTC_CANDLES,
                    closedCandleSliceAt(h4TrendCandlesFor("KRW-BTC", "H4", aligned), "H4", h4Now));
            Optional<PaperPositionEntity> h4Open = positionRepo
                    .findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN");
            params.put(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.PARAM_IN_POSITION, h4Open.isPresent());
            h4Open.map(PaperPositionEntity::getOpenedAt).map(PaperTradingService::floorToH4BarStart)
                    .ifPresent(t -> params.put(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.PARAM_ENTRY_BAR_TIME, t));
        }
        StrategySignal signal = strategyInstance.evaluate(evalCandles, params);
        log.info("모의투자 신호 (sessionId={}): {} {} → {} ({})",
                sessionId, strategyName, coinPair, signal.getAction(), signal.getReason());
        return signal;
    }

    private void handleSignalAction(VirtualBalanceEntity session, String coinPair, String timeframe,
                                    boolean aligned, boolean h4Trend, BigDecimal currentPrice,
                                    List<Candle> evalCandles, MarketRegime preEvalRegime,
                                    StrategySignal finalSignal, StrategyLogEntity savedSignalLog,
                                    Optional<PaperPositionEntity> openPos) {
        Long sessionId = session.getId();
        switch (finalSignal.getAction()) {
            case BUY -> {
                if (openPos.isEmpty() && aligned && entryPriorityRounds != null && entryPriorityRounds.isActive()) {
                    final String regimeAtSignal = preEvalRegime != null ? preEvalRegime.name() : null;
                    final EntryPriorityRounds.RoundKey roundKey = new EntryPriorityRounds.RoundKey(
                            timeframe, evalCandles.get(evalCandles.size() - 1).getTime());
                    final Instant expiresAt = EntryPriorityRounds.expiry(roundKey);
                    String notQueued = entryPriorityRounds.submit(new EntryPriorityRounds.Candidate(
                                    EntryPriorityRounds.KIND_PAPER, sessionId, coinPair, roundKey,
                                    () -> approveAlignedEntry(sessionId, coinPair, finalSignal, regimeAtSignal, evalCandles, savedSignalLog, expiresAt),
                                    expired -> saveSignalQuality(savedSignalLog, false, expired)),
                            judgeNow());
                    if (notQueued != null) saveSignalQuality(savedSignalLog, false, notQueued);
                } else if (openPos.isEmpty()) {
                    if (aligned) {
                        RiskCheckResult risk = alignedRiskCheck(session);
                        if (!risk.isApproved()) {
                            log.warn("모의투자[LIVE_ALIGNED] 리스크 한도로 매수 차단 (sessionId={}): {}", sessionId, risk.getReason());
                            saveSignalQuality(savedSignalLog, false, "리스크 한도: " + risk.getReason());
                            return;
                        }
                    }
                    final String regime = preEvalRegime != null ? preEvalRegime.name() : null;
                    boolean bought = aligned
                            ? Boolean.TRUE.equals(optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 매수 #" + sessionId, st -> {
                                VirtualBalanceEntity fresh = balanceRepo.findById(sessionId).orElse(null);
                                if (fresh == null || !"RUNNING".equals(fresh.getStatus())) return false;
                                return executeBuy(sessionId, coinPair, currentPrice, fresh, finalSignal, evalCandles, regime);
                            }))
                            : executeBuy(sessionId, coinPair, currentPrice, session, finalSignal, evalCandles, regime);
                    saveSignalQuality(savedSignalLog, bought, bought ? null : "매수 실행 실패(최소주문/잔고 미달)");
                } else {
                    saveSignalQuality(savedSignalLog, false, "이미 포지션 보유 중");
                }
            }
            case SELL -> {
                if (openPos.isPresent()) {
                    PaperPositionEntity pos = openPos.get();
                    PaperEvaluationGates.SellGateDecision sell = evaluationGates().evaluateSellSignal(
                            session, pos, currentPrice, finalSignal, aligned, h4Trend,
                            strategySignalExitEnabled, aligned ? judgeNow() : Instant.now());
                    if (!sell.shouldClose()) {
                        saveSignalQuality(savedSignalLog, false, sell.blockedReason());
                    } else {
                        if (aligned) {
                            alignedSettlement().closeAligned(pos, currentPrice, session, sell.closeReason(),
                                    ExitReason.STRATEGY_SIGNAL, settlementContext());
                        } else {
                            closePosition(pos, currentPrice, session, sell.closeReason(), ExitReason.STRATEGY_SIGNAL);
                        }
                        saveSignalQuality(savedSignalLog, true, null);
                    }
                } else {
                    saveSignalQuality(savedSignalLog, false, "청산할 포지션 없음");
                }
            }
            default -> { /* HOLD */ }
        }
    }

    // ── LIVE_ALIGNED 회차 승인·코어 위임 (기존 테스트 리플렉션 시그니처 보존) ──

    String approveAlignedEntry(Long sessionId, String coinPair, StrategySignal signal, String marketRegime,
                               List<Candle> evalCandles, StrategyLogEntity signalLog, Instant expiresAt) {
        synchronized (alignedLock(sessionId)) {
            return optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 승인 #" + sessionId, st -> {
                String result;
                VirtualBalanceEntity session = balanceRepo.findById(sessionId).orElse(null);
                if (session == null || !"RUNNING".equals(session.getStatus())) {
                    result = "승인 차례에 세션이 실행 중이 아니다";
                } else if (positionRepo.findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN").isPresent()) {
                    result = "승인 차례에 이미 포지션이 있다";
                } else if (positionRepo.findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "CLOSING").isPresent()) {
                    result = "승인 차례에 포지션 청산 대기 중";
                } else {
                    List<Candle> latest = fetchRecentCandles(coinPair, session.getTimeframe());
                    if (alignedCandleProblem(coinPair, session.getTimeframe(), latest) != null) latest = List.of();
                    result = alignedRiskGuard().alignedApprovalGate(
                            session, coinPair, session.getTimeframe(), latest,
                            alignedPeakTotalKrw, alignedPeakPersisted, entryClock, positionRepo,
                            lat -> alignedBtcGate(coinPair, session.getTimeframe(), lat));
                    if (result == null && expiresAt != null && entryClock != null
                            && EntryPriorityRounds.isExpired(expiresAt, entryClock.now())) {
                        result = "승인 실행 만료(만료 " + expiresAt + ") — 모의 매수 없음";
                    }
                    if (result == null) {
                        BigDecimal priceNow = latest.get(latest.size() - 1).getClose();
                        alignedRaceHook.accept("APPROVE_BEFORE_BUY");
                        try {
                            boolean bought = executeBuy(sessionId, coinPair, priceNow, session, signal, evalCandles, marketRegime, expiresAt);
                            result = bought ? null : "매수 실행 실패(최소주문/잔고 미달)";
                        } catch (AlignedEntryExpired expired) {
                            result = expired.getMessage();
                        }
                    }
                }
                saveSignalQuality(signalLog, result == null, result);
                return result;
            });
        }
    }

    boolean exitsWithoutCandles(VirtualBalanceEntity session, String coinPair) {
        return alignedSettlement().exitsWithoutCandles(session, coinPair, settlementContext());
    }

    private Object alignedLock(Long sessionId) {
        return alignedLocks.computeIfAbsent(sessionId, k -> new Object());
    }

    private String alignedCandleProblem(String coinPair, String timeframe, List<Candle> candles) {
        Instant now = judgeNow();
        return CandleFreshnessGuard.problem(candles, timeframe, now,
                candleFreshnessGuard == null ? null : candleFreshnessGuard.maintenanceExemption(coinPair, timeframe, now));
    }

    private BtcMarketGuard.Result alignedBtcGate(String coinPair, String timeframe, List<Candle> ownCandles) {
        List<Candle> btc = "KRW-BTC".equals(coinPair) ? ownCandles : alignedCandlesFor("KRW-BTC", timeframe);
        Instant now = judgeNow();
        List<Candle> closedBtc = closedCandleSliceAt(btc, timeframe, now);
        return CandleFreshnessGuard.btcGate(timeframe, btc, closedBtc, now);
    }

    private boolean alignedPriceExits(VirtualBalanceEntity session, PaperPositionEntity pos, BigDecimal price, String note) {
        return alignedSettlement().alignedPriceExits(session, pos, price, note, settlementContext());
    }

    private void alignedExitsWithoutCandles(VirtualBalanceEntity session, String coinPair) {
        alignedSettlement().alignedExitsWithoutCandles(session, coinPair, settlementContext());
    }

    private CircuitBreakerResult alignedCircuitBreaker(VirtualBalanceEntity s) {
        return alignedRiskGuard().alignedCircuitBreaker(s, alignedPeakTotalKrw, alignedPeakPersisted, positionRepo);
    }

    private RiskCheckResult alignedRiskCheck(VirtualBalanceEntity s) {
        return alignedRiskGuard().alignedRiskCheck(s, entryClock, positionRepo);
    }

    private void refreshAlignedCoins(List<VirtualBalanceEntity> running) {
        Set<String> coins = running.stream().filter(PaperTradingService::isAligned)
                .map(VirtualBalanceEntity::getCoinPair)
                .collect(Collectors.toCollection(TreeSet::new));
        if (coins.equals(alignedCoins)) return;
        alignedCoins = Set.copyOf(coins);
        if (wsSubscriptionManager != null) wsSubscriptionManager.updateSource(WS_SOURCE, List.copyOf(coins));
    }

    private void saveSignalQuality(StrategyLogEntity logEntity, boolean wasExecuted, String blockedReason) {
        executionEngine().saveSignalQuality(logEntity, wasExecuted, blockedReason);
    }

    private boolean executeBuy(Long sessionId, String coinPair, BigDecimal signalPrice,
                               VirtualBalanceEntity session, StrategySignal signal,
                               List<Candle> evalCandles, String marketRegime) {
        return executeBuy(sessionId, coinPair, signalPrice, session, signal, evalCandles, marketRegime, null);
    }

    private boolean executeBuy(Long sessionId, String coinPair, BigDecimal signalPrice,
                               VirtualBalanceEntity session, StrategySignal signal,
                               List<Candle> evalCandles, String marketRegime, Instant expiresAt) {
        return executionEngine().executeBuy(sessionId, coinPair, signalPrice, session, signal,
                evalCandles, marketRegime, expiresAt, entryClock, positionRepo, PaperAlignedSettlement::afterCommit);
    }

    private void closePosition(PaperPositionEntity pos, BigDecimal signalPrice,
                               VirtualBalanceEntity session, String reason, ExitReason exitReason) {
        executionEngine().closePosition(pos, signalPrice, session, reason, exitReason,
                positionRepo, PaperAlignedSettlement::afterCommit);
    }

    // ── 시세·캔들 위임 (Phase 2 PaperMarketDataProvider) ─────────────────────

    private List<Candle> candlesFor(String coinPair, String timeframe) {
        return marketData().candlesFor(coinPair, timeframe);
    }

    private List<Candle> h4TrendCandlesFor(String coinPair, String timeframe, boolean aligned) {
        return marketData().h4TrendCandlesFor(coinPair, timeframe, aligned, entryClock);
    }

    private List<Candle> freshCandles(String coinPair, String timeframe, List<Candle> candles) {
        return marketData().freshCandles(coinPair, timeframe, candles, candleFreshnessGuard);
    }

    private BtcMarketGuard.Result btcMarketGate(String coinPair, String timeframe, List<Candle> ownCandles) {
        return marketData().btcMarketGate(coinPair, timeframe, ownCandles, candleFreshnessGuard);
    }

    private List<Candle> closedCandleSlice(List<Candle> candles, String timeframe) {
        return marketData().closedCandleSlice(candles, timeframe);
    }

    private List<Candle> closedCandleSliceAt(List<Candle> candles, String timeframe, Instant now) {
        return marketData().closedCandleSliceAt(candles, timeframe, now);
    }

    private List<Candle> fetchRecentCandles(String coinPair, String timeframe) {
        return marketData().fetchRecentCandles(coinPair, timeframe);
    }

    private List<Candle> alignedCandlesFor(String coinPair, String timeframe) {
        return marketData().alignedCandlesFor(coinPair, timeframe, entryClock);
    }

    private List<Candle> fetchBtcH1MacroCandles(boolean aligned, Instant to) {
        return marketData().fetchBtcH1MacroCandles(aligned, to);
    }

    private Instant judgeNow() {
        return marketData().judgeNow(entryClock);
    }

    private BigDecimal fetchCurrentPrice(String coinPair) {
        return marketData().fetchCurrentPrice(coinPair, upbitRestClient);
    }

    private EvaluationAttemptGate.Decision evaluationDecision(VirtualBalanceEntity session, String coin, Instant closed) {
        if (evaluationAttemptGate == null) return EvaluationAttemptGate.Decision.LEGACY;
        EvaluationAttemptGate.Decision decision = evaluationAttemptGate.decide(() -> new EvaluationAttemptLedger.Key(
                EvaluationAttemptLedger.Engine.PAPER, EvaluationAttemptLedger.Mode.PAPER, session.getId(), session.getStartedAt(),
                rulesetRegistry.hashFor(session), coin, session.getTimeframe(), closed));
        if (!decision.permits()) {
            log.warn("Evaluation attempt blocked: engine=PAPER sid={} coin={} decision={}", session.getId(), coin, decision);
        }
        return decision;
    }
}
