package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.PaperTradingStartRequest;
import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.entity.paper.PaperOrderEntity;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.util.TimeframeUtils;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.regime.MarketRegimeDetector;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.core.selector.Ema200RegimeGate;
import com.cryptoautotrader.core.selector.RangeRegimeGate;
import com.cryptoautotrader.exchange.upbit.UpbitCandleCollector;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import org.springframework.beans.factory.annotation.Autowired;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.api.util.TradingConstants;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.cryptoautotrader.api.dto.MultiStrategyPaperRequest;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import com.cryptoautotrader.core.risk.RiskCheckResult;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.api.util.TickCandleCache;

@Service
@RequiredArgsConstructor
@Slf4j
public class PaperTradingService {

    /**
     * 동시 실행 가능한 모의투자 세션 수.
     *
     * <p>2026-08-06 20 → 120으로 상향. 목적은 <b>코인 N개 × 전략 M개 격자 실험</b>이다
     * (예: 10코인 × 10전략 = 100세션). 실자본 매매가 시장 대비 알파 음수인 상태에서,
     * 실전 진입 빈도(6일 8거래)로는 통계적 유의성에 영원히 도달하지 못한다는 판단에 따른 것.</p>
     *
     * <p>세션 수가 늘어도 캔들 조회는 {@code (coinPair, timeframe)} 조합 수만큼만 발생한다
     * (아래 틱 단위 캐시). 100세션이 10코인을 쓰면 조회는 11회(코인 10 + BTC 가드 1)다.</p>
     */
    private static final int MAX_CONCURRENT_SESSIONS = 120;
    private static final BigDecimal FEE_RATE = TradingConstants.FEE_RATE;
    // 백테스트(BacktestEngine.MAX_LOOKBACK)·실거래(LiveTradingService.CANDLE_LOOKBACK)와 동일하게
    // 맞춰야 페이퍼 승격 판단이 실거래 신호와 같은 조건에서 검증된다.
    private static final int CANDLE_LOOKBACK = TradingConstants.CANDLE_LOOKBACK;

    // ── LIVE 정렬 상수 (2026-08-06) ───────────────────────────────────────────
    // 아래 3개는 LiveTradingService의 동일 이름 상수와 값이 반드시 같아야 한다.
    // 하나라도 어긋나면 "페이퍼에서 검증하고 실전에 올린다"는 절차가 다시 성립하지 않는다.

    /** 전략 SELL 최소 보유시간(분) — 진입 직후 동가 청산 패턴 차단. SL/TP는 이 게이트와 무관하게 항상 동작. */
    private static final long MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit();
    /** 본전 청산 차단 하한(%) — 이 미만 수익에서의 전략 SELL은 무시한다. */
    private static final BigDecimal MIN_PNL_PCT_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinPnlPctForSignalExit();
    /**
     * 손실 탈출 임계(%) — 이보다 더 잃고 있으면 본전 청산 차단을 풀어 전략 SELL을 허용한다.
     * 2026-08-18: −1.00 → −0.30. 단일 출처는 {@link ExitRuleConfig} (근거는 그 필드 javadoc).
     */
    private static final BigDecimal LOSS_ESCAPE_THRESHOLD =
            ExitRuleConfig.defaults().getLossEscapeThresholdPct();

    /** 업비트 최소 주문금액(KRW) — 실거래에서 못 넣는 주문을 페이퍼가 체결하면 모집단이 어긋난다. */
    private static final BigDecimal MIN_ORDER_KRW = new BigDecimal("5000");

    /**
     * 체결 슬리피지(0.001 = 0.1%) — 매수는 불리하게 높게, 매도는 불리하게 낮게 체결시킨다.
     *
     * <p>기존 페이퍼는 캔들 종가에 <b>정확히</b> 체결시켜 실거래에 없는 이점을 누렸다.
     * 백테스트(`BacktestEngine`)가 쓰는 0.1%와 같은 값으로 맞춰 세 엔진(백테스트·페이퍼·실전)의
     * 체결 가정을 통일한다. 실측 슬리피지는 LIVE BTC 기준 0.1% 수준이었다.</p>
     */
    /**
     * 매수 체결가 — 신호가 × (1 + 슬리피지), 소수 8자리 HALF_UP. 슬리피지는 세션별(V95)이고 없으면
     * {@link TradingConstants#PAPER_SLIPPAGE_PCT}. 반올림 규칙은 세션별 슬리피지 도입 전과 같다.
     */
    static BigDecimal buyFillPrice(BigDecimal signalPrice, BigDecimal slippageRate) {
        return signalPrice.multiply(BigDecimal.ONE.add(slippageRate)).setScale(8, RoundingMode.HALF_UP);
    }

    /** 매도 체결가 — 신호가 × (1 − 슬리피지), 소수 8자리 HALF_DOWN. 도입 전과 같은 반올림. */
    static BigDecimal sellFillPrice(BigDecimal signalPrice, BigDecimal slippageRate) {
        return signalPrice.multiply(BigDecimal.ONE.subtract(slippageRate)).setScale(8, RoundingMode.HALF_DOWN);
    }

    /** Stateful 전략 세션별 인스턴스 (COMPOSITE, COMPOSITE_MOMENTUM 등 상태 보유 전략) */
    private final Map<Long, com.cryptoautotrader.strategy.Strategy> sessionStatefulStrategies = new ConcurrentHashMap<>();

    /**
     * 세션별 마지막으로 평가한 <b>닫힌</b> 캔들 시각 — LIVE의 {@code lastEvaluatedClosedCandle}와 동일 목적.
     *
     * <p>이게 없으면 60초 스케줄이 같은 미완성 캔들을 반복 평가한다. 실전은 캔들이 닫힐 때
     * 1회만 평가하는데 페이퍼가 같은 캔들을 60번 다시 보면서 그때그때 변하는 종가로 판단하면,
     * 실전에 존재하지 않는 미세한 정보 이점이 생겨 성과가 부풀려진다.</p>
     */
    private final Map<Long, Instant> lastEvaluatedClosedCandle = new ConcurrentHashMap<>();

    private final VirtualBalanceRepository balanceRepo;
    private final PaperPositionRepository positionRepo;
    private final PaperOrderRepository orderRepo;
    private final MarketDataCacheRepository marketDataCacheRepo;
    private final TelegramNotificationService telegramService;
    /** 정지 중 동시 쓰기와 충돌하면 트랜잭션 단위로 재시도한다 (2026-10-07). */
    private final OptimisticRetry optimisticRetry;
    @org.springframework.beans.factory.annotation.Autowired
    private EvaluationAttemptGate evaluationAttemptGate;

    private final RulesetRegistry rulesetRegistry;
    private final StrategyLogRepository strategyLogRepo;
    private final RiskManagementService riskManagementService;
    private final StrategyEnablementGate strategyEnablementGate;

    /** 캔들 최신성·결측 판정 (선택적 주입 — 단위 테스트 생성자 호환 유지, LIVE · DYNAMIC 과 동일 관문). */
    @Autowired(required = false)
    private CandleFreshnessGuard candleFreshnessGuard;

    /** 캔들 판정 불가 회차의 보유 포지션 SL/TP 감시용 최신 실시간 시세 (LIVE 와 동일 경로). */
    @Autowired(required = false)
    private MarkPriceBook markPriceBook;

    /**
     * 전략 SELL 청산 전역 스위치 — LIVE · DYNAMIC · BACKTEST 와 동일 프로퍼티 공유 (Phase 0 Wave 1).
     * Spring 외부 단위 테스트 호환을 위해 초기값 true, Spring 구동 시 프로퍼티 주입.
     */
    @org.springframework.beans.factory.annotation.Value("${trading.strategy-signal-exit.enabled:false}")
    private boolean strategySignalExitEnabled = true;

    void setStrategySignalExitEnabled(boolean enabled) {
        this.strategySignalExitEnabled = enabled;
    }

    /** DB에서 ExitRuleChecker를 동적 로드하는 헬퍼 */
    private com.cryptoautotrader.core.risk.ExitRuleChecker exitChecker() {
        return riskManagementService.getExitRuleChecker();
    }

    // exchange-adapter 모듈 Bean이 없을 때 null 허용 (테스트/개발 환경 대비)
    @Autowired(required = false)
    private UpbitRestClient upbitRestClient;

    // ── 공개 API ──────────────────────────────────────────────

    @Transactional
    public VirtualBalanceEntity start(PaperTradingStartRequest req) {
        long runningCount = balanceRepo.countByStatus("RUNNING");
        if (runningCount >= MAX_CONCURRENT_SESSIONS) {
            throw new IllegalStateException("최대 " + MAX_CONCURRENT_SESSIONS + "개의 동시 모의투자만 가능합니다.");
        }
        return createSession(req);
    }

    /**
     * 동일 조건(코인/타임프레임/투자금)으로 여러 전략을 한 번에 모의투자 등록.
     * 세션 한도 초과 여부를 일괄 사전 검증한 뒤 각 전략마다 독립 세션을 생성한다.
     */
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
                single.setStrategyParams(new java.util.HashMap<>(req.getStrategyParams()));
            }
            sessions.add(createSession(single));
        }
        log.info("다중 전략 모의투자 {} 세션 생성: {} {} {}",
                count, req.getCoinPair(), req.getTimeframe(), req.getStrategyTypes());
        return sessions;
    }

    private VirtualBalanceEntity createSession(PaperTradingStartRequest req) {
        // 비활성 전략 차단 (2026-08-18) — start/startMulti 양쪽이 여기를 거치므로 한 곳에서 막는다.
        // 페이퍼에도 거는 이유: 페이퍼에서 죽은 전략을 페이퍼로 다시 돌릴 이유가 없다.
        // 타임프레임까지 확인한다 (2026-09-08 V80) — 폐기된 (전략, 타임프레임) 재생성 차단.
        strategyEnablementGate.assertEnabled(req.getStrategyType(), req.getTimeframe());
        EntryFilterValidation.validateStrategyParams(
                req.getStrategyParams(), req.getTimeframe(), req.getStrategyType());
        VolTargetValidation.validateStrategyParams(
                req.getStrategyParams(), req.getTimeframe(), req.getStrategyType());
        // 1회 매수 상한·최소 원금 (2026-11-10, PaperMaxInvestment) — DTO 검증을 거치지 않는 호출도 같은 조건으로 막는다.
        String capitalViolation = PaperMaxInvestment.capitalViolation(req.getInitialCapital(), req.getStrategyParams());
        if (capitalViolation != null) {
            throw new IllegalStateException(capitalViolation);
        }
        // 실행 모드(2026-11-10, PaperExecutionMode) — 잘못된 값은 만들지 않는다.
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
                // LIVE 세션과 동일 조건으로 돌리기 위한 설정 (V66) — 미지정이면 risk_config 기본값으로 폴백
                .stopLossPct(req.getStopLossPct())
                .investRatio(req.getInvestRatio())
                .maxHoldHours(req.getMaxHoldHours() != null
                        ? req.getMaxHoldHours()
                        : LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS)
                // A/B 파라미터 (2026-08-24 누락 발견) — LIVE·DYNAMIC 은 처음부터 넘기고 있었는데
                // PAPER 만 빌더에서 빠져 있었다. 그 결과 strategyParams 를 실어 만든 세션이
                // 조용히 기본 규칙으로 돌고 **대조군과 구별 불가능한 중복 표본**이 됐다
                // (손절폭 A/B 1차 시도에서 40세션이 그렇게 만들어졌다).
                .strategyParams(req.getStrategyParams())
                // 세션별 슬리피지 (V95) — 요청은 %, 저장은 비율. 미지정이면 NULL 로 두어 종전 상수를 쓴다.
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

    /**
     * 모의투자 세션 정지 — 열린 포지션을 청산하고 {@code STOPPED} 로 전환한다.
     *
     * <p>🔴 <b>{@code @Transactional} 을 떼고 {@link OptimisticRetry} 로 감쌌다 (2026-10-07).</b>
     * 종전에는 이 메서드 전체가 한 트랜잭션이어서, 트랜잭션이 열려 있는 동안 60초 평가 루프가
     * 같은 세션 행에 쓰면 커밋에서 낙관적 잠금으로 터지고 <b>청산까지 전부 롤백</b>됐다 —
     * 2026-10-02 01:53Z 의 {@code PAPER#331} 이 그 사례이며 사람이 재호출해서 풀었다(개입 #3).
     * 자동정지가 OFF 라 위험 경보 대응은 사람이 이 호출을 하므로, <b>실패를 사람이 기억해서
     * 재시도하는 설계는 신뢰할 수 없다.</b> 재시도는 호출 안에서 흡수한다.</p>
     *
     * <p>재시도가 안전하려면 <b>트랜잭션에 참여하지 않는 부수 효과가 성공 뒤로 빠져 있어야
     * 한다.</b> 그래서 텔레그램 발송을 트랜잭션 밖으로 옮겼다 — 종전에는 커밋 <b>전에</b> 보냈으므로
     * <b>롤백된 정지에 대해서도 "중단됨" 알림이 나갈 수 있는 구조였다.</b> 🔴 다만 {@code PAPER#331}
     * 에서 그 알림이 실제로 나갔는지는 <b>기록이 없어 미확인</b>이다 — 구조상 가능했다는 것까지만
     * 말한다. 옮긴 것으로 끝이 아니라 <b>최종 커밋이 성공한 뒤에만 한 번</b> 나가야 하므로,
     * 그것을 {@code PaperStopUnderConcurrentWriteTest} 에서 검증한다(재시도 후 성공 시 1회 이하,
     * 재시도를 모두 소진해 실패하면 0회이고 세션은 {@code RUNNING} 으로 남는다).</p>
     *
     * <p>🔴 <b>왜 모의투자는 전체 재시도가 안전하고 실전은 아닌가.</b> 여기서 청산은
     * {@code positionRepo/orderRepo/balanceRepo.save()} 뿐이라 롤백이 전부 되돌린다. 반면
     * {@code LiveTradingService.stopSession} 의 청산은 {@code orderExecutionEngine.submitOrder}
     * ({@code @Async} — 별도 스레드·별도 트랜잭션)를 거치므로 <b>이미 거래소로 나간 시장가 매도가
     * 롤백되지 않는다.</b> 거기서 전체를 재시도하면 <b>이중 매도</b>가 된다(2026-08-18 LIVE 198 의
     * SELL 8724·8725, DYNAMIC 세션 49 의 대금 중복 지급이 실측 사례다). 그래서 실전·동적은
     * <b>상태 전환만</b> 재시도 경로로 돌린다.</p>
     *
     * <p>⚠️ 모의투자에도 롤백되지 않는 부수 효과가 하나 있다 — {@code closePosition} 안의
     * {@code telegramService.bufferTradeEvent}. 재시도가 일어나면 <b>거래 이벤트가 중복
     * 버퍼링될 수 있다.</b> 돈이나 상태가 아니라 알림·기록의 중복이며, 정지 자체가 실패하는 것보다
     * 낫다고 판단해 받아들인다. 여기 적어 두는 이유는 나중에 중복 알림을 보고 원인을 다시
     * 추적하지 않게 하려는 것이다.</p>
     *
     * <p>🔴 <b>이 한계를 남기는 데는 조건이 있다: 버퍼된 이벤트를 확정 체결 기록으로 쓰지 않는다.</b>
     * 롤백된 시도의 이벤트도 버퍼에 남으므로, 그것을 집계·성과·판정의 근거로 삼으면 <b>일어나지
     * 않은 거래가 섞인다.</b> 확정 기록은 {@code paper_trading.position}·{@code "order"} 의 커밋된
     * 행이며, 버퍼는 사람에게 알리는 용도로만 쓴다.</p>
     */
    public VirtualBalanceEntity stop(Long sessionId) {
        return stopWithOutcome(sessionId).session();
    }

    /**
     * 세션과 그 시점의 청산 대기 수 — <b>같은 트랜잭션·같은 시점</b>에서 읽은 한 쌍 (2026-11-11, 총괄 v1.150 §3-1·§3-3).
     * 대기 수를 응답 직전에 따로 다시 세면 그 사이 정산이 끝나 0 이 되고, 정산 전의 옛 엔티티 총액을 "최종 자산"으로 내보낼 수 있다.
     */
    public record SessionValuation(VirtualBalanceEntity session, long pendingCloseCount) {
        public boolean pending() {
            return pendingCloseCount > 0;
        }
    }

    /**
     * 정지 — 결과는 DB 커밋으로 정한다 (2026-11-11, 총괄 v1.150 §3-1). 대기 수는 정지를 커밋하는 같은 트랜잭션 안에서 센다.
     *
     * <p>🔴 LIVE_ALIGNED 의 정지 알림(대기·완료)은 커밋 뒤 보고다 — 예외는 {@link #runReport} 로 고정 경고·실패 수로만 남기고, 이미 커밋된
     * 정지를 실패로 바꾸지 않는다(종전에는 예외가 호출자로 올라가 단건은 예외, 일괄은 확정된 세션을 결과에서 뺐다). 정지를 다시 실행하지
     * 않는다. 종전 PAPER 의 알림 호출은 그대로다.</p>
     */
    public SessionValuation stopWithOutcome(Long sessionId) {
        // 🔴 보호 66세션(PAPER #522..587) — 조회·잠금 전에 정지를 거절한다(409).
        if (SessionDeletionGuard.isProtectedPaper(sessionId)) {
            throw new SessionDeletionGuard.DeletionBlockedException(
                    "모의 세션 #" + sessionId + " 은 보존 대상(522~587)이라 정지할 수 없습니다.");
        }
        SessionValuation outcome;
        if (balanceRepo.findById(sessionId).map(PaperTradingService::isAligned).orElse(false)) {
            // LIVE_ALIGNED — 평가·승인·실시간 처리기와 같은 세션 잠금 안에서 정지한다 (2026-11-11, §3-2). 승인이 매수를 쓰는 중이면
            // 그 트랜잭션이 끝난 뒤 정지가 그 포지션까지 강제 청산한다. 종전 PAPER 는 잠금 없이 그대로다.
            synchronized (alignedLock(sessionId)) {
                outcome = optimisticRetry.inNewTransaction("모의투자 정지 #" + sessionId, st -> stopOnceWithCount(sessionId));
            }
        } else {
            outcome = optimisticRetry.inNewTransaction("모의투자 정지 #" + sessionId, st -> stopOnceWithCount(sessionId));
        }
        VirtualBalanceEntity stopped = outcome.session();
        // 청산 대기(CLOSING)는 지우지 않는다 — 첫 유효 시세에 정산한다(v1.147 R2).
        alignedPeakTotalKrw.remove(sessionId);
        alignedPeakPersisted.remove(sessionId);

        // 🔴 트랜잭션 밖 — 커밋이 끝난 뒤에만 알린다. 재시도가 있어도 한 번만 나간다.
        long pendingAfterStop = outcome.pendingCloseCount();
        if (Boolean.TRUE.equals(stopped.getTelegramEnabled()) && pendingAfterStop > 0) {
            // v1.148 W4: 청산 대기가 남았으면 "최종 자산"으로 알리지 않는다. 대기는 LIVE_ALIGNED 에만 생긴다.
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

    /** 정지 1회 시도 + 같은 트랜잭션 안의 청산 대기 수(LIVE_ALIGNED 만, 종전은 늘 0). */
    private SessionValuation stopOnceWithCount(Long sessionId) {
        VirtualBalanceEntity e = stopOnce(sessionId);
        long pending = isAligned(e) ? positionRepo.findBySessionIdAndStatus(sessionId, "CLOSING").size() : 0;
        return new SessionValuation(e, pending);
    }

    /**
     * 정지 1회 시도 — {@link OptimisticRetry} 가 제공한 트랜잭션 안에서 실행된다.
     *
     * <p>🔴 이미 {@code STOPPED} 면 {@code IllegalStateException} 을 던지므로 <b>재시도가 이중
     * 청산으로 이어지지 않는다</b> — 롤백된 시도는 상태를 되돌려 놓으므로 다시 시도할 때
     * {@code RUNNING} 이고, 커밋에 성공한 뒤에는 더 호출되지 않는다.</p>
     */
    private VirtualBalanceEntity stopOnce(Long sessionId) {
        VirtualBalanceEntity session = getSession(sessionId);
        if (!"RUNNING".equals(session.getStatus())) {
            throw new IllegalStateException("모의투자가 실행 중이 아닙니다.");
        }

        List<PaperPositionEntity> openPositions = positionRepo.findBySessionIdAndStatus(sessionId, "OPEN");
        final boolean alignedStop = isAligned(session);
        openPositions.forEach(pos -> {
            if (alignedStop) {
                // LIVE_ALIGNED (2026-11-11, 총괄 v1.147 R2): 유효 가격(시세 장부의 기존 유효기간 계약)이 있을 때만 그 가격으로 정산한다.
                // 없으면 0원·오래된 봉 종가로 체결하지 않고 청산 대기(CLOSING, FORCED_STOP)로 두며 첫 유효 시세에서 한 번 정산한다.
                BigDecimal p = markPriceBook == null ? null : markPriceBook.freshPrice(pos.getCoinPair(), Instant.now());
                if (MarkPriceBook.isPrice(p)) {
                    closePosition(pos, p, session, "모의투자 중단 - 강제 청산 (실시간 현재가 " + p.toPlainString() + ")", ExitReason.FORCED_STOP);
                } else {
                    markClosingInTx(pos, ExitReason.FORCED_STOP, "정지 — 유효 시세 없음");
                }
                return;
            }
            BigDecimal currentPrice = fetchCurrentPrice(pos.getCoinPair());
            closePosition(pos, currentPrice, session, "모의투자 중단 - 강제 청산", ExitReason.FORCED_STOP);
        });

        session.setStatus("STOPPED");
        session.setStoppedAt(Instant.now());
        // ⚠️ 인메모리 상태 제거는 롤백되지 않는다. 재시도에는 안전하지만(멱등), 모든 시도가
        //    실패하면 세션은 RUNNING 인데 전략 상태만 버려진 채 남는다 — 그 경우 다음 평가에서
        //    새로 만들어진다.
        sessionStatefulStrategies.remove(sessionId);

        log.info("모의투자 세션 중단 (id={}). 최종 자산: {} KRW", sessionId, session.getTotalKrw());
        return balanceRepo.save(session);
    }

    /**
     * 일괄 정지 — 세션마다 {@link #stopWithOutcome} 의 독립 트랜잭션이다 (2026-11-11, 총괄 v1.150 §3-1).
     *
     * <p>🔴 바깥 트랜잭션을 두지 않는다. 종전의 바깥 {@code @Transactional} 은 각 정지가 이미 새 트랜잭션으로 커밋되므로 원자성을 주지 않고,
     * 1차 캐시에 옛 RUNNING 엔티티를 붙잡아 실패 뒤 DB 재확인을 가렸다. 정지 호출이 예외로 끝나도 DB 에 이번 시도 뒤 STOPPED 로 커밋됐으면
     * 정지 성공으로 결과에 넣고(대기 수는 다시 센다), 다음 세션 처리를 계속한다. 정지를 다시 실행하지 않는다.</p>
     */
    public List<SessionValuation> stopAll() {
        List<VirtualBalanceEntity> allRunning = balanceRepo.findAllByOrderByIdDesc().stream()
                .filter(s -> "RUNNING".equals(s.getStatus()))
                .toList();
        // 보호 66세션(522~587)은 일괄 정지 대상에서 제외한다.
        List<VirtualBalanceEntity> runningSessions = allRunning.stream()
                .filter(s -> !SessionDeletionGuard.isProtectedPaper(s.getId()))
                .toList();
        if (runningSessions.size() < allRunning.size()) {
            log.info("세션 일괄 정지 — 보호 세션(522~587) {}건 제외", allRunning.size() - runningSessions.size());
        }
        List<SessionValuation> stopped = new ArrayList<>();
        for (VirtualBalanceEntity session : runningSessions) {
            Instant attemptAt = Instant.now().truncatedTo(ChronoUnit.MILLIS);
            try {
                stopped.add(stopWithOutcome(session.getId()));
            } catch (Exception e) {
                VirtualBalanceEntity now = balanceRepo.findById(session.getId()).orElse(null);
                if (now != null && "STOPPED".equals(now.getStatus()) && now.getStoppedAt() != null
                        && !now.getStoppedAt().isBefore(attemptAt)) {
                    long pending = isAligned(now) ? pendingCloseCount(now.getId()) : 0;
                    stopped.add(new SessionValuation(now, pending));
                    log.warn("세션 일괄 정지 — 정지는 DB 에 확정됨, 정지 뒤 처리 실패 (id={}, {})", session.getId(), e.getClass().getSimpleName());
                } else {
                    log.warn("세션 일괄 정지 중 오류 (id={}): {}", session.getId(), e.getMessage());
                }
            }
        }
        log.info("모의투자 일괄 정지 완료. 정지된 세션 수: {}", stopped.size());
        return stopped;
    }

    @Transactional(readOnly = true)
    public VirtualBalanceEntity getSessionBalance(Long sessionId) {
        return getSession(sessionId);
    }

    /**
     * 잔고 + 청산 대기 수를 한 읽기 전용 트랜잭션·한 스냅샷(REPEATABLE READ)에서 읽는다 (2026-11-11, 총괄 v1.150 §3-3).
     * 대기가 있으면 응답은 기록된 총자산을 현재 평가로 내보내지 않는다(컨트롤러).
     */
    @Transactional(readOnly = true, isolation = org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    public SessionValuation getSessionValuation(Long sessionId) {
        VirtualBalanceEntity s = getSession(sessionId);
        return new SessionValuation(s, positionRepo.findBySessionIdAndStatus(sessionId, "CLOSING").size());
    }

    /** 세션 목록 + 세션별 청산 대기 수 — 한 스냅샷(REPEATABLE READ), 대기 수는 묶음 질의 1회 (v1.150 §3-3). */
    @Transactional(readOnly = true, isolation = org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
    public List<SessionValuation> listSessionValuations() {
        List<VirtualBalanceEntity> sessions = balanceRepo.findAllByOrderByIdDesc();
        java.util.Map<Long, Long> pending = new java.util.HashMap<>();
        for (Object[] row : positionRepo.countClosingPerSession()) {
            pending.put(((Number) row[0]).longValue(), ((Number) row[1]).longValue());
        }
        return sessions.stream().map(s -> new SessionValuation(s, pending.getOrDefault(s.getId(), 0L))).toList();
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

    @Transactional(readOnly = true)
    public List<PaperPositionEntity> getAllPositions(Long sessionId) {
        return positionRepo.findBySessionId(sessionId);
    }

    @Transactional(readOnly = true)
    public Page<PaperOrderEntity> getOrders(Long sessionId, Pageable pageable) {
        return orderRepo.findBySessionIdOrderByCreatedAtDesc(sessionId, pageable);
    }

    /** 삭제 보호(2026-12-01) — 필드 주입: 생성자 인자를 늘리지 않는다. */
    @org.springframework.beans.factory.annotation.Autowired
    private SessionDeletionGuard sessionDeletionGuard;

    /**
     * 모의투자 세션 이력 단건 삭제 (삭제 보호 2026-12-01).
     * <ul>
     *   <li>NULL·없는 ID → IllegalArgumentException(404).</li>
     *   <li>보존 범위 522~587 → 거절(IllegalStateException).</li>
     *   <li>행을 잠근 뒤: STOPPED 가 아니면(RUNNING·불명) 거절, CLOSING(청산 대기)·OPEN·불명 포지션, 미체결(PENDING)·불명 주문이 있으면 거절.</li>
     * </ul>
     * 거절은 아무것도 지우지 않는다.
     */
    @Transactional
    public void deleteSession(Long sessionId) {
        if (sessionId == null) {
            throw new IllegalArgumentException("세션 ID 가 필요합니다.");
        }
        sessionDeletionGuard.requireNoProtectedPaper(List.of(sessionId));
        // v1.148 W2 의 청산 대기 거절 포함 — 잠근 행·커밋된 포지션 상태로 판정한다(정산 커밋 전이면 CLOSING 을 보고 거절).
        sessionDeletionGuard.lockAndRequireDeletablePaper(List.of(sessionId));
        orderRepo.deleteBySessionId(sessionId);
        positionRepo.deleteBySessionId(sessionId);
        balanceRepo.deleteById(sessionId);
        sessionStatefulStrategies.remove(sessionId);
        log.info("모의투자 세션 이력 삭제 완료: id={}", sessionId);
    }

    /**
     * 모의투자 세션 이력 다건 삭제 (삭제 보호 2026-12-01 — 전부 아니면 전무).
     * <ul>
     *   <li>목록이 NULL·비어 있음, 원소 NULL, 없는 ID → IllegalArgumentException, 한 건도 지우지 않음.</li>
     *   <li>중복 ID 는 한 번으로 본다(같은 세션을 두 번 지우지 않음).</li>
     *   <li>보존 범위 522~587 이 하나라도 있거나, 단건 삭제 조건에 걸리는 세션이 하나라도 있으면 전체 거절.</li>
     * </ul>
     * 종전(v1.148 W3)에는 막힌 세션을 건너뛰고 나머지를 지웠다 — 이제는 요청 전체를 거절한다.
     */
    @Transactional
    public void bulkDeleteSessions(List<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            throw new IllegalArgumentException("삭제할 세션 ID 목록이 비어 있습니다.");
        }
        if (ids.stream().anyMatch(java.util.Objects::isNull)) {
            throw new IllegalArgumentException("세션 ID 목록에 NULL 이 있습니다 — 요청 전체를 거절합니다.");
        }
        List<Long> deletableIds = new java.util.ArrayList<>(new java.util.LinkedHashSet<>(ids));
        sessionDeletionGuard.requireNoProtectedPaper(deletableIds);
        sessionDeletionGuard.lockAndRequireDeletablePaper(deletableIds);
        orderRepo.deleteBySessionIdIn(deletableIds);
        positionRepo.deleteBySessionIdIn(deletableIds);
        balanceRepo.deleteAllByIdInBatch(deletableIds);
        log.info("모의투자 세션 이력 다건 삭제 완료: ids={}", deletableIds);
    }

    // ── 성과 요약 ────────────────────────────────────────────────

    /**
     * 성과 요약 — 세션 금액·포지션 상태/건수·전체 합계를 한 읽기 전용 트랜잭션·한 스냅샷(REPEATABLE READ)에서 만든다
     * (2026-11-11, 총괄 v1.151 S5). 종전 READ COMMITTED 는 세션을 먼저 읽고 포지션을 나중에 읽어, 그 사이 정산이 커밋되면
     * 정산 전 금액과 정산 뒤 완료 표시가 섞였다. 읽기 잠금은 새로 걸지 않는다. 전체 위험 지표도 같은 스냅샷의 완료 목록을 쓴다.
     */
    @Transactional(readOnly = true, isolation = org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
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
                    .valuationStatus(pending > 0 ? PENDING_VALUATION : "평가 완료")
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
                .valuationStatus(totalPending > 0 ? PENDING_VALUATION : "평가 완료")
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

    private static class RiskMetrics {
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
    private RiskMetrics computeRiskMetrics(List<PaperPositionEntity> closed, BigDecimal initialCapital) {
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

    private double stdDevPopulation(List<Double> values, double mean) {
        if (values.size() < 2) return 0.0;
        double variance = values.stream().mapToDouble(v -> (v - mean) * (v - mean)).sum() / values.size();
        return Math.sqrt(variance);
    }

    // ── 스케줄: MarketDataSyncService 실행(0s) 후 35초 뒤 전략 실행 ──

    @Scheduled(fixedDelay = 60_000, initialDelay = 35_000)
    public void runStrategy() {
        List<VirtualBalanceEntity> runningSessions = balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING");
        if (runningSessions.isEmpty()) {
            // 실행 중 세션이 없어도 정지된 선택 모드 세션의 청산 대기는 정산한다(v1.147 R2 — 첫 실행에서 이 반환이 정산을 막았다).
            try {
                settleClosingFromMarkBook();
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

        // 이번 틱 동안만 유효한 캔들 캐시 — 격자 실험(코인 N × 전략 M)에서 같은 (코인,타임프레임)을
        // 세션마다 다시 조회하는 낭비를 없앤다. 100세션이 10코인을 쓰면 500행 쿼리가 200회 → 11회
        // (코인 10 + BTC 가드 1)로 줄어든다. 틱마다 새로 만들므로 stale 데이터 위험은 없다.
        //
        // 2026-09-08: 여기 있던 로컬 Map 을 TickCandleCache 로 옮겼다 — LIVE·DYNAMIC 에는 이 캐시가
        // 없어 08-19 감사가 "PAPER 에만 있는 것" 으로 기록했던 항목이다. 이제 셋이 같은 구현을 쓴다.
        TickCandleCache.begin();
        try {
            for (VirtualBalanceEntity session : runningSessions) {
                try {
                    if (isAligned(session)) {
                        aligned++;
                        // LIVE_ALIGNED — 실시간 처리기·회차 승인과 같은 세션 잠금 안에서, 잠금 뒤 다시 읽은 행으로 평가한다.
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
            settleClosingFromMarkBook();
        } catch (Exception e) {
            settleErr = 1;
            log.error("모의투자[LIVE_ALIGNED] 청산 대기 주기 정산 오류: {}", e.getMessage(), e);
        }
        long totalMs = (System.nanoTime() - t0) / 1_000_000L;
        log.info("[모의 루프] 세션 {}건(LIVE_ALIGNED {}건·건너뜀 {}건) 평가 {}ms·전체 {}ms·예외 {}건·정산오류 {}",
                runningSessions.size(), aligned, skipped, loopMs, totalMs, errors, settleErr);
    }

    /** 틱 캐시를 경유한 캔들 조회 — 같은 (코인, 타임프레임)은 틱당 1회만 DB를 친다. */
    private List<Candle> candlesFor(String coinPair, String timeframe) {
        return TickCandleCache.get(coinPair, timeframe, () -> fetchRecentCandles(coinPair, timeframe));
    }

    // ── 내부 메서드 ───────────────────────────────────────────

    /**
     * 세션 1회 평가 — <b>{@code LiveTradingService.processSessionTick}과 동일한 순서·게이트</b>로 구성한다.
     *
     * <p><b>2026-08-06 LIVE 정렬</b>: 이전 구현은 게이트가 하나도 없이 신호가 나오는 대로 매매했다.
     * 실전 로그에서 "BUY 신호 86건 전량 진입 게이트 차단"처럼 대부분의 BUY가 걸러지는데도
     * 페이퍼는 그걸 전부 체결해, 두 엔진의 <b>거래 모집단 자체가 달랐다</b>. 그 상태의 페이퍼 성적은
     * 실전 예측에 쓸 수 없다. 아래 순서·상수는 LIVE와 1:1로 맞춰야 하며, 한쪽만 바꾸면 안 된다.</p>
     *
     * <p><b>의도적으로 적용하지 않는 LIVE 로직</b>(자본 배정 게이트라 페이퍼의 목적과 상충):
     * {@code StrategyLiveStatusRegistry.isBlocked}, {@code WalkForwardValidationGate},
     * {@code §8 cross-session 잔고 가드}. 페이퍼는 <b>미검증 전략을 검증하기 위한</b> 도구이므로
     * "검증되지 않아 차단" 규칙을 적용하면 존재 이유가 사라진다.</p>
     */
    private void runSessionStrategy(VirtualBalanceEntity session) {
        Long sessionId = session.getId();
        String coinPair = session.getCoinPair();
        String timeframe = session.getTimeframe();
        String strategyName = session.getStrategyName();

        final boolean aligned = PaperExecutionMode.isLiveAligned(session.getStrategyParams());
        // 선택 모드는 판단 시계로 조회 상한을 정한다(총괄 v1.155 §3). 키 없는 기존 PAPER(522~587 등)는 종전 경로·시각·캐시 그대로 보존.
        final boolean h4Trend = isH4Trend(session);
        List<Candle> candles = h4Trend
                ? h4TrendCandlesFor(coinPair, timeframe, aligned)   // Next Alpha #6 전용 900봉 — 기존 세션 500봉 경로 불변
                : (aligned ? alignedCandlesFor(coinPair, timeframe) : candlesFor(coinPair, timeframe));
        if (aligned) {
            // LIVE 틱 시작의 세션 서킷 브레이커와 같은 자리·같은 기준 — 발동이면 정지(강제 청산)하고 이 틱은 끝낸다. 입력은 이 모의 계좌다.
            CircuitBreakerResult cb = alignedCircuitBreaker(session);
            if (cb.isTriggered()) {
                log.error("모의투자[LIVE_ALIGNED] 서킷 브레이커 발동 — 정지 (sessionId={}): {}", sessionId, cb.getReason());
                stop(sessionId);
                return;
            }
        }
        if (aligned) {
            // LIVE freshCandles 와 같은 판정(최신 완료 봉·결측·공식 점검 공백). LIVE 의 공유 상태(stale 지도·경보)는 건드리지 않는다.
            String problem = alignedCandleProblem(coinPair, timeframe, candles);
            if (problem != null) {
                log.warn("모의투자[LIVE_ALIGNED] 캔들 판정 불가 — 진입·캔들 기반 청산 안 함 (sessionId={}, {} {}): {}",
                        sessionId, coinPair, timeframe, problem);
                candles = List.of();
            }
        }

        // 🔴 절대 하한 — 캔들이 부족하거나 최신성 관문에서 제외된 회차에도
        // 보유 포지션의 SL/TP/TIME_STOP 감시는 중단하지 않는다 (LIVE exitsWithoutCandles 와 동일).
        if (candles.size() < 10) {
            log.warn("모의투자 캔들 부족: {} {}건 (sessionId={})", coinPair, candles.size(), sessionId);
            if (aligned) alignedExitsWithoutCandles(session, coinPair);
            return;
        }
        if (aligned) {
            // 청산 대기(이미 내린 청산 판단)가 있으면 다른 판단보다 먼저, 정해 둔 사유로 이 회차 현재가에 정산한다(v1.147 R3).
            // 대기 중에는 새 진입·새 청산 판단을 하지 않는다(LIVE 의 CLOSING 과 같다).
            Optional<PaperPositionEntity> closing = positionRepo.findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "CLOSING");
            if (closing.isPresent()) {
                // 🔴 v1.148 W1: 완성 봉 종가(판단 이전 가격)로 정산하지 않는다. 봉 최신성 통과와 현재 시세 유효기간은 다른 계약이다 —
                //    시세 장부의 기존 유효기간 안 가격만 쓰고, 없으면 계속 CLOSING(매도·정산 0)이다.
                settleClosingFresh(closing.get(), "주기 회차 시세 장부 유효 현재가");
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

        // ── 닫힌 캔들 게이팅 먼저 확정 ────────────────────────────────────────
        // LIVE_ALIGNED(신규 기본)는 레짐·BlackSwan·BTC 관문도 닫힌 봉 기준으로 Phase 0 정합성을 따르고,
        // 키 없는 기존 PAPER(522~587 전향 검증 66세션)는 사전 등록 무결성을 위해 종전 경로(candles)를 그대로 보존한다.
        long periodMin = TimeframeUtils.toMinutes(timeframe);
        Instant lastCandleTime = candles.get(candles.size() - 1).getTime();
        // v1.152 D: 닫힌 봉 판정은 공통 시계(EntryClock — 운영 기본 시스템 UTC, 회차 마감 E 와 같은 시계)로 본다.
        boolean lastCandleClosed = !lastCandleTime.plus(periodMin, ChronoUnit.MINUTES).isAfter(entryClock != null ? entryClock.now() : Instant.now());
        List<Candle> evalCandles = (lastCandleClosed || candles.size() < 2)
                ? candles : candles.subList(0, candles.size() - 1);
        Instant closedCandleTime = evalCandles.get(evalCandles.size() - 1).getTime();
        Instant prevEvaluated = lastEvaluatedClosedCandle.get(sessionId);
        boolean newClosedCandle = prevEvaluated == null || closedCandleTime.isAfter(prevEvaluated);

        // 전략 평가 전 시장 레짐 선감지 — detectRaw() 사용 이유는 LIVE와 동일(매번 새 detector라 hysteresis가 항상 RANGE로 오판됨).
        List<Candle> gateCandles = aligned ? evalCandles : candles;
        MarketRegime preEvalRegime = null;
        if (gateCandles.size() >= MarketRegimeDetector.MIN_CANDLE_COUNT) {
            try {
                preEvalRegime = new MarketRegimeDetector().detectRaw(gateCandles);
            } catch (Exception e) {
                log.warn("레짐 선감지 실패 (sessionId={}): {}", sessionId, e.getMessage());
            }
        }

        // 안전장치 2종: LIVE_ALIGNED 는 닫힌 봉 + BTC 판정 불가 차단(LIVE·DYNAMIC·BACKTEST 통일), 기존 PAPER 는 종전 경로 유지.
        BlackSwanGuard.Result blackSwanGuard = BlackSwanGuard.check(gateCandles);
        List<Candle> btcCandles = "KRW-BTC".equals(coinPair)
                ? candles : candlesFor("KRW-BTC", timeframe);
        BtcMarketGuard.Result btcMarketGuard = aligned
                ? alignedBtcGate(coinPair, timeframe, candles)
                : BtcMarketGuard.check(btcCandles);

        StrategySignal signal;
        StrategyLogEntity savedSignalLog = null;
        if (candlesShortOfStrategy) {
            // 전략 요구 캔들 미달 (Wave 4-N) — 신호 평가만 건너뛴다.
            // 손절/익절/타임스톱은 아래에서 그대로 돌아간다.
            signal = StrategySignal.hold(String.format(
                    "전략 요구 캔들 미달: %d < %d (%s)", candles.size(), minCandles, strategyName));
        } else if (!newClosedCandle) {
            // 이미 평가한 닫힌 캔들 — 전략 평가 스킵. 손절/익절/타임스톱 감시는 아래에서 계속된다.
            signal = StrategySignal.hold("닫힌 캔들 미갱신 — 전략 평가 스킵");
        } else if (!evaluationDecision(session,coinPair,closedCandleTime).permits()) {
            signal = StrategySignal.hold("Evaluation attempt blocked — strategy skipped; protection continues");
        } else {
            lastEvaluatedClosedCandle.put(sessionId, closedCandleTime);

            com.cryptoautotrader.strategy.Strategy strategyInstance =
                    StrategyRegistry.hasFactory(strategyName)
                            ? sessionStatefulStrategies.computeIfAbsent(sessionId,
                                    id -> StrategyRegistry.createNew(strategyName))
                            : StrategyRegistry.get(strategyName);

            Map<String, Object> params = new java.util.HashMap<>();
            params.put("coinPair", coinPair);
            // 타임프레임도 전략에 알린다 (2026-09-08) — COMPOSITE 계열이 레짐별 가중치를
            // 조회할 때 이 값으로 키를 좁힌다. 같은 전략·코인·레짐이라도 H1/M15 성적은
            // 부호가 반대인 경우가 있어, 합치면 가중치가 서로 상쇄된다.
            params.put("timeframe", session.getTimeframe());
            if (session.getStartedAt() != null) {
                params.put("sessionStartedAt", session.getStartedAt().toEpochMilli());
            }
            // 세션 오버라이드(V74) — 지문에 실리므로 A/B 두 팔이 다른 표본으로 갈린다.
            if (session.getStrategyParams() != null) {
                params.putAll(session.getStrategyParams());
            }
            if (h4Trend) {
                // Next Alpha #6 전용 입력 — BTC H4 레짐·보유 상태·진입 체결 봉 시각(최고 종가 재계산용)
                Instant h4Now = entryClock != null ? entryClock.now() : Instant.now();
                params.put("timeframe", "H4");
                params.put(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.PARAM_BTC_CANDLES,
                        closedCandleSliceAt(h4TrendCandlesFor("KRW-BTC", "H4", aligned), "H4", h4Now));
                Optional<PaperPositionEntity> h4Open = positionRepo
                        .findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN");
                params.put(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.PARAM_IN_POSITION, h4Open.isPresent());
                h4Open.map(PaperPositionEntity::getOpenedAt).map(PaperTradingService::floorToH4BarStart)
                        .ifPresent(t -> params.put(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.PARAM_ENTRY_BAR_TIME, t));
            }
            signal = strategyInstance.evaluate(evalCandles, params);
            log.info("모의투자 신호 (sessionId={}): {} {} → {} ({})",
                    sessionId, strategyName, coinPair, signal.getAction(), signal.getReason());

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
                Instant nowRef = aligned ? judgeNow() : Instant.now();
                List<Candle> btcH1Macro = entryFilter.blockBtcBearMacro()
                        ? closedCandleSliceAt(fetchBtcH1MacroCandles(aligned, nowRef), "H1", nowRef)
                        : null;
                var efRes = com.cryptoautotrader.core.risk.EntryFilterGate.check(entryFilter, evalCandles, btcH1Macro, nowRef);
                if (!efRes.allowed()) {
                    log.info("모의투자 ENTRY_FILTER_GATE 차단 (sessionId={}, {}): {}",
                            sessionId, coinPair, efRes.reason());
                    signal = StrategySignal.hold(efRes.reason());
                }
            }

            // 전략 로그 DB 저장
            try {
                BigDecimal conf = (signal.getAction() != StrategySignal.Action.HOLD)
                        ? signal.getStrength().divide(BigDecimal.valueOf(100), 4, RoundingMode.HALF_UP)
                        : null;
                StrategyLogEntity logEntity = StrategyLogEntity.builder()
                        .rulesetHash(rulesetRegistry.hashFor(session))
                        .strategyName(strategyName)
                        .coinPair(coinPair)
                        .timeframe(session.getTimeframe())
                        .signal(signal.getAction().name())
                        .reason(signal.getReason())
                        .marketRegime(preEvalRegime != null ? preEvalRegime.name() : null)
                        // 2026-08-19: PAPER 로그 7,238건이 전부 indicators_json NULL 이었다.
                        // FD13 (2026-12-16): 이미 계산한 ema200Pass 를 누락 없이 기록한다.
                        .indicatorsJson(com.cryptoautotrader.api.util.IndicatorSnapshot.of(
                                evalCandles, lastCandleClosed, closedCandleTime, ema200Pass))
                        .sessionType("PAPER")
                        .sessionId(sessionId)
                        // signalPrice 누락 시 SignalQualityService 사후 평가(4h/24h)에서 영구 제외된다
                        // — 2026-07-15 운영 DB 분석: PAPER 로그 24,820건 전량 signal_price NULL의 원인.
                        .signalPrice(currentPrice)
                        .confidenceScore(conf)
                        .build();
                savedSignalLog = strategyLogRepo.save(logEntity);
            } catch (Exception e) {
                log.warn("전략 로그 저장 실패: {}", e.getMessage());
            }
        }

        Optional<PaperPositionEntity> openPos = positionRepo
                .findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN");

        // ── 손절/익절/타임스톱 (전략 신호보다 우선) ──────────────────────────
        if (h4Trend) {
            // Next Alpha #6: 고정 SL/TP·트레일링·시간 초과 청산 우회 — 전략 자체 LL24/Chandelier SELL 이 청산을 전담한다.
        } else if (openPos.isPresent() && aligned) {
            // LIVE 평가 회차와 같은 순서·조건 — 익절 → 시간 초과 → 손절. 트레일링은 실시간 처리기에서만(LIVE 와 같다).
            if (alignedPriceExits(session, openPos.get(), currentPrice, "")) return;
        } else if (openPos.isPresent()) {
            PaperPositionEntity pos = openPos.get();

            // 키 없는 기존 PAPER(522~587 전향 검증 66세션)는 581994e6 원래 순서(트레일링 갱신 → SL/TP 청산 판정)를
            // 그대로 보존해 청산 행의 take_profit_price 기록 필드까지 동일하게 유지한다.
            if (pos.getStopLossPrice() != null && pos.getTakeProfitPrice() != null && pos.getEntryPrice() != null) {
                var updatedLevels = exitChecker().updateTrailingStops(
                        currentPrice, pos.getEntryPrice(),
                        pos.getStopLossPrice(), pos.getTakeProfitPrice());
                if (updatedLevels.getStopLossPrice().compareTo(pos.getStopLossPrice()) != 0
                        || updatedLevels.getTakeProfitPrice().compareTo(pos.getTakeProfitPrice()) != 0) {
                    pos.setStopLossPrice(updatedLevels.getStopLossPrice());
                    pos.setTakeProfitPrice(updatedLevels.getTakeProfitPrice());
                    positionRepo.save(pos);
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
                // ExitType 은 SL/TP 를 이미 구분하고 있었는데 여기서 버려지고 있었다 (V73)
                closePosition(pos, currentPrice, session, desc, reason);
                return;
            }
            // 옵트인 이익 구간 전용 트레일링 SL (I6: 이번 틱 판정 이후 갱신 → 다음 틱부터 적용)
            if (profitTrailing != null && pos.getAvgPrice() != null) {
                BigDecimal trailedSl = exitChecker().applyProfitTrailingSl(
                        profitTrailing, currentPrice, pos.getAvgPrice(), pos.getStopLossPrice());
                if (trailedSl != null && (pos.getStopLossPrice() == null
                        || trailedSl.compareTo(pos.getStopLossPrice()) > 0)) {
                    pos.setStopLossPrice(trailedSl);
                    positionRepo.save(pos);
                }
            }

            // time stop — LIVE와 동일하게 ExitRuleCalculator로 판정. 기본 비활성(0)이라
            // 명시적으로 켠 세션에만 영향을 준다.
            if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
                long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
                log.warn("모의투자 시간 초과 청산 (sessionId={}): {} 보유 {}h ≥ {}h",
                        sessionId, coinPair, heldHours, session.getMaxHoldHours());
                closePosition(pos, currentPrice, session, String.format(
                        "시간 초과 청산 — 보유 %d시간 ≥ %d시간", heldHours, session.getMaxHoldHours()),
                        ExitReason.TIME_STOP);
                return;
            }
        }

        final StrategySignal finalSignal = signal;
        switch (signal.getAction()) {
            case BUY -> {
                if (openPos.isEmpty() && aligned && entryPriorityRounds != null && entryPriorityRounds.isActive()) {
                    // LIVE 와 같은 회차 — 접수만 하고, 마감 D 뒤 승인 차례에 다시 확인해 그 시각 가격으로 체결한다(만료 E 이상이면 없음).
                    final String regimeAtSignal = preEvalRegime != null ? preEvalRegime.name() : null;
                    final List<Candle> candlesAtSignal = evalCandles;
                    final StrategyLogEntity logRef = savedSignalLog;
                    final EntryPriorityRounds.RoundKey roundKey = new EntryPriorityRounds.RoundKey(
                            timeframe, candlesAtSignal.get(candlesAtSignal.size() - 1).getTime());
                    final Instant expiresAt = EntryPriorityRounds.expiry(roundKey);
                    String notQueued = entryPriorityRounds.submit(new EntryPriorityRounds.Candidate(
                            EntryPriorityRounds.KIND_PAPER, sessionId, coinPair, roundKey,
                            () -> approveAlignedEntry(sessionId, coinPair, finalSignal, regimeAtSignal, candlesAtSignal, logRef, expiresAt),
                            expired -> saveSignalQuality(logRef, false, expired)),
                            judgeNow());   // 후보 접수 판단 시각 — 회차 마감과 같은 판단 시계(v1.155 §3)
                    if (notQueued != null) saveSignalQuality(savedSignalLog, false, notQueued);
                    return;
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
                    final BigDecimal buyPrice = currentPrice;
                    // 선택 모드: 포지션·주문·차감을 한 트랜잭션으로(v1.147 3-2a). 종전 PAPER 는 그대로.
                    boolean bought = aligned
                            ? Boolean.TRUE.equals(optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 매수 #" + sessionId, st -> {
                                VirtualBalanceEntity fresh = balanceRepo.findById(sessionId).orElse(null);
                                if (fresh == null || !"RUNNING".equals(fresh.getStatus())) return false;
                                return executeBuy(sessionId, coinPair, buyPrice, fresh, finalSignal, evalCandles, regime);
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
                    long heldMinutes = pos.getOpenedAt() != null
                            ? Duration.between(pos.getOpenedAt(), aligned ? judgeNow() : Instant.now()).toMinutes()   // 선택 모드는 판단 시계(v1.155 §3)
                            : Long.MAX_VALUE;
                    BigDecimal heldPnlPct = (pos.getAvgPrice() != null
                            && pos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                            ? currentPrice.subtract(pos.getAvgPrice())
                                    .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                                    .multiply(BigDecimal.valueOf(100))
                                    .setScale(3, RoundingMode.HALF_UP)
                            : BigDecimal.ZERO;

                    // LIVE_ALIGNED(신규 기본)는 LIVE·DYNAMIC·BACKTEST와 동일하게 전략 SELL 스위치·오버라이드·타임프레임별 최소 보유시간을 적용한다.
                    // 키 없는 기존 PAPER(전향 검증 522~587)는 사전 등록 무결성을 위해 581994e6의 전략 SELL 경로를 코드 수준까지 보존한다.
                    if (h4Trend) {
                        // Next Alpha #6: SignalExitGate 본전 차단·최소 보유 우회 — 전략 LL24/Chandelier SELL 을 그대로 실행한다.
                        String why = String.format("전략 신호: %s -- %s (pnl=%s%%)",
                                strategyName, finalSignal.getReason(), heldPnlPct.toPlainString());
                        if (aligned) {
                            closeAligned(pos, currentPrice, session, why, ExitReason.STRATEGY_SIGNAL);
                        } else {
                            closePosition(pos, currentPrice, session, why, ExitReason.STRATEGY_SIGNAL);
                        }
                        saveSignalQuality(savedSignalLog, true, null);
                        break;
                    }
                    long effectiveMinHold;
                    BigDecimal minPnlForSell;
                    BigDecimal lossEscape;
                    if (aligned) {
                        ExitRuleOverrides sellOverrides = ExitRuleOverrides.from(session.getStrategyParams());
                        if (!sellOverrides.resolveStrategySignalExitEnabled(strategyName, strategySignalExitEnabled)) {
                            saveSignalQuality(savedSignalLog, false,
                                    String.format("전략 SELL 청산 비활성화 (pnl=%s%%) — TP/SL/TIME_STOP 만 사용",
                                            heldPnlPct.toPlainString()));
                            break;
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
                        log.info("모의투자 SELL 차단 (sessionId={}): {} {}", sessionId, coinPair, sellGate.reason());
                        saveSignalQuality(savedSignalLog, false, sellGate.reason());
                    } else {
                        String why = String.format("전략 신호: %s -- %s (pnl=%s%%)",
                                strategyName, finalSignal.getReason(), heldPnlPct.toPlainString());
                        if (aligned) {
                            closeAligned(pos, currentPrice, session, why, ExitReason.STRATEGY_SIGNAL);   // 한 트랜잭션(v1.147 3-2a)
                        } else {
                            closePosition(pos, currentPrice, session, why, ExitReason.STRATEGY_SIGNAL);
                        }
                        saveSignalQuality(savedSignalLog, true, null);
                    }
                } else {
                    saveSignalQuality(savedSignalLog, false, "청산할 포지션 없음");
                }
            }
            default -> { /* HOLD — 신호 품질 추적 불필요 */ }
        }

        updateUnrealizedPnl(sessionId, coinPair, currentPrice, session);
    }

    // ── LIVE_ALIGNED 실행 모드 (2026-11-10, PaperExecutionMode) ─────────────────────
    //
    // 선택한 새 검증 세션만 쓴다. 공통 판단(전략·관문·회차·만료·청산 조건)은 LIVE 와 같은 함수/빈을 쓰고, 모의 잔액·포지션·체결
    // (슬리피지·수수료)만 PAPER 어댑터다.
    //
    // 2026-11-11 (총괄 v1.145 §3-2) 보완:
    //  - 판단 평균가는 체결가(LIVE 체결 평균가와 같은 관례), 비용 원가는 investedKrw(수수료 포함). 종전 PAPER 는 그대로다.
    //  - 실시간 손절 확인 간격: 평상시 5초, 급변(30초 −1.5%/+2.0%) 1초 — LIVE 와 같은 상수.
    //  - 위험 관문: 세션 서킷 브레이커(MDD·연속 손실)와 전역 한도(일/주/월 손실·포지션 수·자본 사용률·드로우다운)를 **이 모의 세션의
    //    계좌 상태**를 입력으로, 같은 risk_config 임계값으로 판단한다. REAL 계좌·공유 풀·§8 예약은 읽지도 쓰지도 않는다.
    //    공유 풀 한도(CapitalPoolLimits)·§8 예약은 실자금 배정 장치라 모의 계좌 대응물이 없다(남은 차이).
    //  - 가격 없는 시간 청산: 판단 시각을 기록해 두고 첫 유효 현재가에 체결한다(LIVE 는 그 자리에서 시장가 의도).
    //  - 승인 차례는 세션 행을 다시 읽는 한 트랜잭션이고, 정지는 같은 세션 잠금을 잡는다.

    @Autowired(required = false)
    private EntryPriorityRounds entryPriorityRounds;

    @Autowired(required = false)
    private EntryClock entryClock;

    @Autowired(required = false)
    private WsSubscriptionManager wsSubscriptionManager;

    /** WebSocket 구독 출처 이름 — LIVE·DYNAMIC 과 합집합으로 구독한다. LIVE_ALIGNED 세션이 없으면 출처 자체가 없다. */
    static final String WS_SOURCE = "PAPER_ALIGNED";

    private final Map<Long, Object> alignedLocks = new ConcurrentHashMap<>();
    private final Map<String, Long> alignedRtLastCheckMs = new ConcurrentHashMap<>();
    /** LIVE_ALIGNED RUNNING 세션의 코인 — 실시간 처리기가 해당 없는 시세를 DB 조회 없이 버리는 데 쓴다. */
    private volatile java.util.Set<String> alignedCoins = java.util.Set.of();

    private static final long ALIGNED_RT_CHECK_INTERVAL_MS = 5_000;   // LIVE RT_STOPLOSS_CHECK_INTERVAL_MS 와 같다

    /**
     * 경합 시험 훅 (2026-11-11, 총괄 v1.145 §3-2 비동기 경계) — 승인·실시간 처리기의 쓰기 직전을 latch 로 고정하는 데만 쓴다.
     * 운영은 아무것도 하지 않는 기본값이다({@code CrashPoint.pause} 와 같은 성격, 시험 전용).
     */
    static volatile java.util.function.Consumer<String> alignedRaceHook = name -> { };

    /** 실시간 처리기의 시계 — 시험이 간격 경계를 고정하는 데만 바꾼다. 운영은 시스템 시계다. */
    java.util.function.LongSupplier alignedNowMs = System::currentTimeMillis;

    // LIVE 급변 감지와 같은 상수 (SPIKE_*) — 평상시 5초, 급변 1초.
    private final Map<String, java.util.Deque<long[]>> alignedPriceHistory = new ConcurrentHashMap<>();
    private final Map<String, Long> alignedSpikeLastCheckMs = new ConcurrentHashMap<>();
    private static final long ALIGNED_SPIKE_WINDOW_MS = 30_000;
    private static final long ALIGNED_SPIKE_HISTORY_TTL_MS = 60_000;
    private static final long ALIGNED_SPIKE_CHECK_INTERVAL_MS = 1_000;
    private static final BigDecimal ALIGNED_SPIKE_DOWN_THRESHOLD = new BigDecimal("-1.5");
    private static final BigDecimal ALIGNED_SPIKE_UP_THRESHOLD = new BigDecimal("2.0");

    /**
     * 청산 대기(포지션 status=CLOSING, exit_reason=결정한 사유)의 판단 시각과 코인 (2026-11-11, 총괄 v1.147 R2~R4). 대기 자체는 DB 에 있고
     * 재기동 때 {@link #restoreAlignedClosing} 이 코인·포지션을 다시 올린다. 판단 시각은 position.exit_decided_at(V96)에 저장한다 — 이 지도는
     * 같은 프로세스 안의 보조 표시일 뿐이고, 정산 사유의 판단 시각은 저장 열을 먼저 쓴다(v1.148 §3-3).
     */
    private final Map<Long, Instant> alignedClosingDecidedAt = new ConcurrentHashMap<>();
    private final Map<String, java.util.Set<Long>> alignedClosingByCoin = new ConcurrentHashMap<>();

    /** 세션 총자산 피크 (MDD 분모) — LIVE mddPeakCapital 대응. 메모리는 캐시이고 원본은 virtual_balance.mdd_peak_krw(V96)다(v1.148 §3-3). */
    private final Map<Long, BigDecimal> alignedPeakTotalKrw = new ConcurrentHashMap<>();
    /** 이 프로세스가 저장 열에 이미 올린 피크 — 같은 값 반복 쓰기를 줄일 뿐, 원본은 저장 열이다. */
    private final Map<Long, BigDecimal> alignedPeakPersisted = new ConcurrentHashMap<>();

    private Object alignedLock(Long sessionId) {
        return alignedLocks.computeIfAbsent(sessionId, k -> new Object());
    }

    /** Next Alpha #6 {@code H4_TREND_EXPANSION} 세션 단일 술어 — 모든 신규 분기는 이 안에서만 동작한다. */
    static boolean isH4Trend(VirtualBalanceEntity session) {
        return session != null && com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.NAME.equals(session.getStrategyName());
    }

    /** UTC 4시간 경계로 내림한 봉 시작 시각 (00/04/08/12/16/20시). */
    static Instant floorToH4BarStart(Instant t) {
        long period = 4L * 3600L;
        return Instant.ofEpochSecond(Math.floorDiv(t.getEpochSecond(), period) * period);
    }

    /** H4 추세 전용 900봉 조회 — 전용 캐시 키로 기존 500봉 캐시와 분리한다. */
    private List<Candle> h4TrendCandlesFor(String coinPair, String timeframe, boolean aligned) {
        String key = timeframe + (aligned ? "@h4trend900@판단시계" : "@h4trend900");
        Instant to = aligned ? judgeNow() : Instant.now();
        return TickCandleCache.get(coinPair, key, () -> fetchRecentCandles(coinPair, timeframe, to,
                com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.RECOMMENDED_EMA_WARMUP_BARS));
    }

    private static boolean isAligned(VirtualBalanceEntity s) {
        try {
            return PaperExecutionMode.isLiveAligned(s.getStrategyParams());
        } catch (IllegalStateException e) {
            return false;   // 평가 경로가 같은 예외로 그 세션만 실패시킨다(루프의 오류 로그)
        }
    }

    /** LIVE {@code freshCandles} 와 같은 판정 — 판정 불가면 사유, 쓸 수 있으면 {@code null}. 공유 stale 지도·경보는 건드리지 않는다. */
    private String alignedCandleProblem(String coinPair, String timeframe, List<Candle> candles) {
        Instant now = judgeNow();   // v1.155 §3 — 판단 시계
        return CandleFreshnessGuard.problem(candles, timeframe, now,
                candleFreshnessGuard == null ? null : candleFreshnessGuard.maintenanceExemption(coinPair, timeframe, now));
    }

    /** LIVE {@code btcMarketGate} 와 같은 판정 — 최신성은 진행 중 봉 포함, 급락 판정은 닫힌 봉 슬라이스(Phase 0 통일). */
    private BtcMarketGuard.Result alignedBtcGate(String coinPair, String timeframe, List<Candle> ownCandles) {
        List<Candle> btc = "KRW-BTC".equals(coinPair) ? ownCandles : alignedCandlesFor("KRW-BTC", timeframe);
        Instant now = judgeNow();   // v1.155 §3 — 판단 시계
        List<Candle> closedBtc = closedCandleSliceAt(btc, timeframe, now);
        return CandleFreshnessGuard.btcGate(timeframe, btc, closedBtc, now,
                candleFreshnessGuard == null ? null : candleFreshnessGuard.maintenanceExemption("KRW-BTC", timeframe, now));
    }

    /**
     * LIVE 평가 회차의 가격 청산과 같은 순서·조건(익절 → 시간 초과 → 손절). 손절가가 없으면 세션 손절률로 본다.
     *
     * @return 청산했으면 true
     */
    private boolean alignedPriceExits(VirtualBalanceEntity session, PaperPositionEntity pos, BigDecimal price, String note) {
        // 이미 내린 청산 판단(청산 대기)은 이후 가격으로 사유를 다시 고르지 않는다(v1.147 R3).
        PaperPositionEntity current = positionRepo.findById(pos.getId()).orElse(pos);
        if ("CLOSING".equals(current.getStatus())) {
            settleClosingFresh(current, "시세 장부 유효 현재가" + note);   // v1.148 W1: 넘어온 가격(봉 종가일 수 있음)은 쓰지 않는다
            return true;
        }
        if (pos.getTakeProfitPrice() != null && price.compareTo(pos.getTakeProfitPrice()) >= 0) {
            closeAligned(pos, price, session, "익절 발동" + note + " — 현재가 " + price.toPlainString() + " ≥ 익절가 "
                    + pos.getTakeProfitPrice().toPlainString(), ExitReason.TAKE_PROFIT);
            return true;
        }
        if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
            long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
            closeAligned(pos, price, session, String.format("시간 초과 청산%s — 보유 %d시간 ≥ %d시간",
                    note, heldHours, session.getMaxHoldHours()), ExitReason.TIME_STOP);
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
            boolean isTrailingExit = com.cryptoautotrader.core.risk.ExitRuleChecker.isProfitTrailingExit(
                    profitTrailing, pos.getStopLossPrice(), pos.getAvgPrice());
            ExitReason slReason = isTrailingExit ? ExitReason.TRAILING_STOP : ExitReason.STOP_LOSS;
            String slDesc = isTrailingExit
                    ? "트레일링 익절 발동" + note + " -- 손익률 " + pnlPct + "%"
                    : "손절 발동" + note + " -- 손익률 " + pnlPct + "%";
            closeAligned(pos, price, session, slDesc, slReason);
            return true;
        }
        return false;
    }

    // ── 청산 대기 (2026-11-11, 총괄 v1.147 R2~R4) ─────────────────────────────────────────

    /** 커밋 뒤 한 번 — 트랜잭션이 없으면 바로. 롤백·재시도된 시도의 부수효과(알림 적재·메모리 상태·성공 로그)를 남기지 않는다(v1.147 3-2a). */
    private static void afterCommit(Runnable r) {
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

    /** 청산 대기가 있을 때의 평가 상태 — 미실현·총손익·수익률을 0 으로 메우지 않고 비운다(v1.148 W4). */
    static final String PENDING_VALUATION = "평가 불가 — 청산 대기(미정산 보유, 유효 시세 없음)";

    /** 커밋 뒤 보고(알림 적재·로그) 실패 수 — 관측용 (v1.148 W5). */
    static final java.util.concurrent.atomic.AtomicLong alignedReportFailures = new java.util.concurrent.atomic.AtomicLong();

    /**
     * 🔴 v1.148 W5: 커밋 뒤 보고의 예외는 이미 확정된 매매를 실패로 바꾸지 않는다. 종전에는 afterCommit 예외가 트랜잭션 호출자까지 올라가
     * 커밋된 매수가 "승인 중 오류"로 보고됐다. 확정 결과는 DB 커밋이 정하고, 보고 실패는 고정 경고와 수로만 남긴다(예외 종류만 적는다).
     * 재시도·외부 재전송은 하지 않는다.
     */
    private static void runReport(Runnable r) {
        try {
            r.run();
        } catch (RuntimeException e) {
            alignedReportFailures.incrementAndGet();
            log.warn("모의투자[LIVE_ALIGNED] 커밋 뒤 보고 실패 — 확정된 매매·상태는 그대로 ({})", e.getClass().getSimpleName());
        }
    }

    /** 이미 트랜잭션 안 — OPEN 이면 CLOSING 으로 바꾸고 결정한 사유를 적는다. 메모리 표시는 커밋 뒤. */
    private void markClosingInTx(PaperPositionEntity pos, ExitReason reason, String why) {
        PaperPositionEntity fresh = positionRepo.findById(pos.getId()).orElse(null);
        if (fresh == null || !"OPEN".equals(fresh.getStatus())) return;
        // DB(TIMESTAMP/TIMESTAMPTZ)가 마이크로초까지 저장하므로 같은 정밀도로 잘라 메모리·로그·저장값을 맞춘다.
        Instant decided = Instant.now().truncatedTo(ChronoUnit.MICROS);
        fresh.setStatus("CLOSING");
        fresh.setExitReason(reason);
        fresh.setExitDecidedAt(decided);   // v1.148 §3-3: 판단 시각을 사유·상태와 같은 트랜잭션에 저장(재기동 보존)
        positionRepo.save(fresh);
        Long posId = fresh.getId();
        String coin = fresh.getCoinPair();
        afterCommit(() -> {
            alignedClosingDecidedAt.putIfAbsent(posId, decided);
            alignedClosingByCoin.computeIfAbsent(coin, k -> ConcurrentHashMap.newKeySet()).add(posId);
            log.warn("모의투자[LIVE_ALIGNED] 청산 대기 — {} 판단 {} ({}) 유효 시세가 없어 첫 유효 시세에 정산한다 (posId={}, {})",
                    reason, decided, why, posId, coin);
        });
    }

    private void markClosing(PaperPositionEntity pos, ExitReason reason, String why) {
        optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 청산 대기 #" + pos.getId(), st -> {
            markClosingInTx(pos, reason, why);
            return null;
        });
    }

    /**
     * 청산 대기 정산 — 유효 가격에서 한 번. 사유는 대기 때 정한 값 그대로다(가격으로 다시 고르지 않는다). 트랜잭션 안에서 다시 읽어 CLOSING
     * 일 때만 닫는다. 0·음수·null 가격이면 아무것도 하지 않는다.
     */
    private void settleClosing(PaperPositionEntity pos, BigDecimal price, String source) {
        if (!MarkPriceBook.isPrice(price)) return;
        Long posId = pos.getId();
        synchronized (alignedLock(pos.getSessionId())) {
            optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 청산 대기 정산 #" + posId, st -> {
                PaperPositionEntity fresh = positionRepo.findById(posId).orElse(null);
                VirtualBalanceEntity s = fresh == null ? null : balanceRepo.findById(fresh.getSessionId()).orElse(null);
                if (fresh == null || s == null || !"CLOSING".equals(fresh.getStatus())) return null;
                alignedRaceHook.accept("SETTLE_BEFORE_CLOSE#" + posId);
                Instant decided = fresh.getExitDecidedAt() != null ? fresh.getExitDecidedAt() : alignedClosingDecidedAt.get(posId);
                ExitReason reason = fresh.getExitReason() != null ? fresh.getExitReason() : ExitReason.UNKNOWN;
                closePosition(fresh, price, s, "청산 대기 정산(" + reason + ", " + source + " " + price.toPlainString() + ") [청산 판단 "
                        + (decided == null ? "미상(V96 이전 기록)" : decided.toString()) + " / 체결가 시각 " + Instant.now() + "]", reason);
                return null;
            });
            afterClosed(posId, pos.getCoinPair());
        }
    }

    /**
     * 한 포지션의 정산 실패가 다른 세션·포지션의 청산 대기 정산을 막지 않게 한다(v1.148 §3-1.5). 실패한 포지션은 CLOSING 으로 남아
     * 다음 유효 시세에 다시 시도된다.
     */
    private void settleIsolated(Long posId, BigDecimal price, String source) {
        try {
            positionRepo.findById(posId).ifPresent(pos -> settleClosing(pos, price, source));
        } catch (RuntimeException ex) {
            log.error("모의투자[LIVE_ALIGNED] 청산 대기 정산 실패 — 대기 유지, 다른 포지션은 계속 (posId={}, {})",
                    posId, ex.getClass().getSimpleName());
        }
    }

    /** 시세 장부의 기존 유효기간 안 가격으로만 정산한다(v1.148 W1). 없으면 아무것도 하지 않는다 — 계속 CLOSING. */
    private void settleClosingFresh(PaperPositionEntity pos, String source) {
        BigDecimal p = markPriceBook == null ? null : markPriceBook.freshPrice(pos.getCoinPair(), Instant.now());
        if (!MarkPriceBook.isPrice(p)) {
            log.info("모의투자[LIVE_ALIGNED] 청산 대기 유지 — 유효 시세 없음 (posId={}, {})", pos.getId(), pos.getCoinPair());
            return;
        }
        settleClosing(pos, p, source);
    }

    /** 닫힌 뒤(커밋된 뒤) 메모리 표시를 지운다. DB 가 CLOSING 이 아니면 지운다 — 정산이 실패했으면 남는다. */
    private void afterClosed(Long posId, String coin) {
        boolean stillClosing = positionRepo.findById(posId).map(x -> "CLOSING".equals(x.getStatus())).orElse(false);
        if (stillClosing) return;
        alignedClosingDecidedAt.remove(posId);
        java.util.Set<Long> set = alignedClosingByCoin.get(coin);
        if (set != null) {
            set.remove(posId);
            if (set.isEmpty()) alignedClosingByCoin.remove(coin, set);
        }
    }

    /** 이 세션의 청산 대기 수 — 정지 API 가 정산 완료 여부를 알리는 데 쓴다. */
    public long pendingCloseCount(Long sessionId) {
        return positionRepo.findBySessionIdAndStatus(sessionId, "CLOSING").size();
    }

    /** 재기동 복원 — DB 의 CLOSING 포지션(선택 모드)을 실시간·주기 정산 대상에 다시 올린다. 판단 시각은 미상이다. */
    @org.springframework.context.event.EventListener(org.springframework.boot.context.event.ApplicationReadyEvent.class)
    public void restoreAlignedClosing() {
        int n = 0;
        for (PaperPositionEntity p : positionRepo.findByStatus("CLOSING")) {
            VirtualBalanceEntity s = balanceRepo.findById(p.getSessionId()).orElse(null);
            if (s == null || !isAligned(s)) continue;
            alignedClosingByCoin.computeIfAbsent(p.getCoinPair(), k -> ConcurrentHashMap.newKeySet()).add(p.getId());
            n++;
        }
        if (n > 0) log.warn("모의투자[LIVE_ALIGNED] 청산 대기 {}건 복원 — 첫 유효 시세에 정산한다(판단 시각 미상)", n);
    }

    /** 주기 정산 — 청산 대기 코인마다 시세 장부의 유효 가격이 있으면 정산한다(정지된 세션 포함). */
    private void settleClosingFromMarkBook() {
        if (alignedClosingByCoin.isEmpty() || markPriceBook == null) return;
        for (var e : new java.util.ArrayList<>(alignedClosingByCoin.entrySet())) {
            BigDecimal p = markPriceBook.freshPrice(e.getKey(), Instant.now());
            if (!MarkPriceBook.isPrice(p)) continue;
            for (Long posId : new java.util.ArrayList<>(e.getValue())) {
                settleIsolated(posId, p, "시세 장부 유효 현재가");
            }
        }
    }

    /**
     * LIVE_ALIGNED 청산 — 포지션·주문·잔액 쓰기를 한 트랜잭션으로 묶고, 안에서 다시 읽은 행이 OPEN 일 때만 닫는다 (2026-11-11).
     * 세션 잠금이 같은 프로세스의 경합을 막고, 트랜잭션이 부분 반영을 막는다. 종전 PAPER 의 {@link #closePosition} 은 그대로다.
     */
    private void closeAligned(PaperPositionEntity pos, BigDecimal signalPrice, VirtualBalanceEntity session,
                              String reason, ExitReason exitReason) {
        optimisticRetry.inNewTransaction("모의투자[LIVE_ALIGNED] 청산 #" + pos.getId(), st -> {
            PaperPositionEntity fresh = positionRepo.findById(pos.getId()).orElse(null);
            VirtualBalanceEntity s = balanceRepo.findById(session.getId()).orElse(null);
            if (fresh == null || s == null || !"OPEN".equals(fresh.getStatus())) {
                log.info("모의투자[LIVE_ALIGNED] 청산 생략 — 이미 닫힘 또는 청산 대기 (posId={})", pos.getId());
                return null;
            }
            closePosition(fresh, signalPrice, s, reason, exitReason);
            return null;
        });
    }

    /**
     * 캔들을 쓸 수 없는 회차 — LIVE {@code exitsWithoutCandles} 와 같이 받은 지 기준 이내의 실시간 현재가만 쓴다. 없으면 가격 청산을
     * 판정하지 않는다. LIVE 는 가격 없이 시간 초과 시장가 매도를 내지만 모의 체결에는 가격이 필요해, 그 경우 **판단 시각을 기록**하고
     * 첫 유효 현재가에 체결한다(판단·체결가 시각을 사유에 나눠 남긴다).
     */
    private void alignedExitsWithoutCandles(VirtualBalanceEntity session, String coinPair) {
        BigDecimal price = markPriceBook == null ? null : markPriceBook.freshPrice(coinPair, Instant.now());
        Optional<PaperPositionEntity> closing = positionRepo.findBySessionIdAndCoinPairAndStatus(session.getId(), coinPair, "CLOSING");
        if (closing.isPresent()) {
            if (MarkPriceBook.isPrice(price)) settleClosing(closing.get(), price, "실시간 현재가(캔들 판정 불가 회차)");
            return;
        }
        if (isH4Trend(session)) return;   // Next Alpha #6: 실시간 가격 청산 우회 — 전략 청산 전담
        Optional<PaperPositionEntity> open = positionRepo.findBySessionIdAndCoinPairAndStatus(session.getId(), coinPair, "OPEN");
        if (open.isEmpty()) return;
        if (price == null) {
            PaperPositionEntity pos = open.get();
            if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
                // LIVE 는 여기서 가격 없이 시장가 매도 의도를 낸다(CLOSING). 모의 체결에는 가격이 필요하므로 같은 판단을 청산 대기로 남기고
                // 첫 유효 현재가(실시간 처리기·다음 회차·시세 장부 주기 정산)에 그 사유 그대로 체결한다.
                markClosing(pos, ExitReason.TIME_STOP, String.format("캔들 판정 불가 + 유효한 현재가 없음, 보유 %dh ≥ %dh",
                        Duration.between(pos.getOpenedAt(), Instant.now()).toHours(), session.getMaxHoldHours()));
                return;
            }
            log.warn("모의투자[LIVE_ALIGNED] 캔들 판정 불가 + 유효한 현재가 없음 — 가격 청산 판정 안 함 (sessionId={}, {})",
                    session.getId(), coinPair);
            return;
        }
        alignedPriceExits(session, open.get(), price, "(캔들 판정 불가 회차, 실시간 현재가 " + price.toPlainString() + ")");
    }

    // ── 모의 계좌 입력의 위험 관문 (2026-11-11, §3-2) ─────────────────────────────────────────

    private static BigDecimal nz(BigDecimal v) {
        return v == null ? BigDecimal.ZERO : v;
    }

    /** LIVE 세션 서킷 브레이커와 같은 기준(MDD·연속 손실) — 입력은 이 모의 세션의 총자산 피크·초기 자본·총자산·청산 손익. */
    private CircuitBreakerResult alignedCircuitBreaker(VirtualBalanceEntity s) {
        BigDecimal total = nz(s.getTotalKrw());
        List<PaperPositionEntity> closed = positionRepo.findBySessionIdAndStatus(s.getId(), "CLOSED");
        // MDD 피크 — v1.148 §3-3: 저장 열(mdd_peak_krw, V96)이 원본이다. 메모리에 없으면(재기동 뒤) 저장값과 실현 자산 경로 중 큰 값에서
        // 시작하고, 새 고점은 조건부 갱신(올리기만)으로 저장한다. 저장값이 없던 과거 세션은 실현 경로만 쓴다 — 알 수 없는 미실현 고점은 추정하지 않는다.
        final Long sid = s.getId();
        BigDecimal peak = alignedPeakTotalKrw.computeIfAbsent(sid, k -> {
            BigDecimal stored = balanceRepo.findMddPeakKrw(sid);
            BigDecimal realized = realizedEquityPeak(s, closed);
            return stored == null ? realized : stored.max(realized);
        });
        BigDecimal newPeak = total.max(peak);
        peak = alignedPeakTotalKrw.merge(sid, newPeak, BigDecimal::max);
        persistMddPeak(sid, peak);
        List<BigDecimal> pnlNewestFirst = closed.stream()
                .sorted(java.util.Comparator.comparing((PaperPositionEntity p) -> p.getClosedAt() == null ? Instant.EPOCH : p.getClosedAt())
                        .reversed())
                .map(PaperTradingService::riskPnl)
                .toList();
        return riskManagementService.checkCircuitBreakerFromValues(peak, s.getInitialCapital(), total, pnlNewestFirst);
    }

    /** 피크를 저장 열에 올린다(내리지 않음). 저장 실패는 판정을 바꾸지 않고 경고만 — 다음 회차에 다시 올린다. */
    private void persistMddPeak(Long sessionId, BigDecimal peak) {
        if (peak == null || peak.signum() <= 0) return;
        BigDecimal scaled = peak.setScale(2, RoundingMode.DOWN);
        BigDecimal last = alignedPeakPersisted.get(sessionId);
        if (last != null && last.compareTo(scaled) >= 0) return;   // 이미 저장한 값 이하 — 쓰기 없음
        try {
            balanceRepo.raiseMddPeakKrw(sessionId, scaled);
            alignedPeakPersisted.merge(sessionId, scaled, BigDecimal::max);
        } catch (RuntimeException e) {
            log.warn("모의투자[LIVE_ALIGNED] MDD 피크 저장 실패 — 이번 판정은 메모리 피크로 (sessionId={}, {})",
                    sessionId, e.getClass().getSimpleName());
        }
    }

    /**
     * LIVE 전역 위험 한도 {@code checkRisk} 와 같은 식(일/주/월 총손실률·열린 포지션 수·자본 사용률·드로우다운)을 **이 모의 세션 하나**를
     * 포트폴리오로 보고 판단한다. 분모는 세션 초기 자본, 손실은 이 세션의 청산 손익 중 손실만 합산(LIVE 와 같은 gross loss).
     */
    private RiskCheckResult alignedRiskCheck(VirtualBalanceEntity s) {
        if (!riskManagementService.hasRiskConfig()) {
            return RiskCheckResult.reject("risk_config 행이 없다 — 신규 진입 차단(V88 기본 행 확인 필요)");
        }
        BigDecimal cap = nz(s.getInitialCapital());
        if (cap.signum() <= 0) {
            return RiskCheckResult.reject("초기 자본이 0 — 신규 진입 차단");
        }
        List<PaperPositionEntity> closed = positionRepo.findBySessionIdAndStatus(s.getId(), "CLOSED");
        // 창의 기준 시각은 공통 시계(운영 기본 시스템 UTC — 동작 같음). 시험이 일/주/월 경계를 시계로 옮길 수 있게 한다 (2026-11-12, 총괄 v1.153 E).
        Instant now = entryClock != null ? entryClock.now() : Instant.now();
        BigDecimal daily = alignedGrossLossPct(closed, now.minus(1, ChronoUnit.DAYS), cap);
        BigDecimal weekly = alignedGrossLossPct(closed, now.minus(7, ChronoUnit.DAYS), cap);
        BigDecimal monthly = alignedGrossLossPct(closed, now.minus(30, ChronoUnit.DAYS), cap);
        int openCount = positionRepo.findBySessionIdAndStatus(s.getId(), "OPEN").size();
        BigDecimal util = cap.subtract(nz(s.getAvailableKrw())).max(BigDecimal.ZERO)
                .divide(cap, 4, RoundingMode.HALF_UP).multiply(new BigDecimal("100"));
        BigDecimal drawdown = cap.subtract(nz(s.getTotalKrw())).max(BigDecimal.ZERO)
                .divide(cap, 4, RoundingMode.HALF_UP).multiply(new BigDecimal("100"));
        return riskManagementService.riskEngineForPaper().check(daily, weekly, monthly, openCount, util, drawdown);
    }

    /**
     * 위험 판단 입력 손익 — <b>비용 기준</b>(매도 순수익 − 투입금, 양쪽 수수료 포함) (총괄 v1.191 §2, 2026-11-19).
     *
     * <p>🔴 v1.147 R5 는 LIVE 관례(매수 수수료를 되더한 값)로 맞췄다. LIVE·DYNAMIC REAL 의 손실 합·연속 손실이 비용 기준으로 바뀌었으므로
     * 같은 판정을 유지하려면 이쪽도 비용 기준이어야 한다. 선택 모드의 {@code realizedPnl} 이 이미 매도 순수익 − investedKrw(대금+매수 수수료)라
     * 그대로 쓴다. 성적표 값과 같다. 가격 판단(SL/TP 평균가)은 바꾸지 않는다.</p>
     */
    static BigDecimal riskPnl(PaperPositionEntity p) {
        return p.getRealizedPnl();
    }

    /** 실현 자산 경로의 고점 — 초기 자본에서 청산 순서대로 실현 손익(현금 기준)을 더한 값의 최대. */
    private static BigDecimal realizedEquityPeak(VirtualBalanceEntity s, List<PaperPositionEntity> closed) {
        BigDecimal eq = nz(s.getInitialCapital());
        BigDecimal peak = eq;
        for (PaperPositionEntity p : closed.stream()
                .sorted(java.util.Comparator.comparing((PaperPositionEntity x) -> x.getClosedAt() == null ? Instant.EPOCH : x.getClosedAt()))
                .toList()) {
            eq = eq.add(nz(p.getRealizedPnl()));
            peak = peak.max(eq);
        }
        return peak;
    }

    private static BigDecimal alignedGrossLossPct(List<PaperPositionEntity> closed, Instant since, BigDecimal cap) {
        BigDecimal loss = closed.stream()
                .filter(p -> p.getClosedAt() != null && !p.getClosedAt().isBefore(since))
                .map(PaperTradingService::riskPnl).filter(v -> v != null && v.signum() < 0)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
        return loss.abs().divide(cap, 4, RoundingMode.HALF_UP).multiply(new BigDecimal("100"));
    }

    /**
     * 회차 승인 차례 — LIVE {@code approveQueuedEntry}·{@code approvalTimeGate} 와 같은 재확인(실행 중·보유·최신 캔들·블랙스완·BTC),
     * 그 시각 최신 종가로 체결, 만료 E 이상이면 체결하지 않는다.
     *
     * @return 진입했으면 {@code null}, 아니면 사유
     */
    String approveAlignedEntry(Long sessionId, String coinPair, StrategySignal signal, String marketRegime,
                               List<Candle> evalCandles, StrategyLogEntity signalLog, Instant expiresAt) {
        synchronized (alignedLock(sessionId)) {
            // 🔴 세션 재확인부터 포지션·주문·차감 저장까지 한 트랜잭션이다 (2026-11-11, §3-2 비동기 경계). 종전에는 트랜잭션 밖이라
            //    E검사 뒤 정지가 커밋되면 포지션·주문은 저장되고 세션 차감만 낙관적 잠금으로 실패해 정지된 세션에 열린 포지션이 남았다
            //    (B05 재현). 충돌이면 다시 읽어 다시 판단한다 — 정지됐으면 매수 없음.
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
                    result = alignedApprovalGate(session, coinPair, session.getTimeframe(), latest);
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

    /** LIVE {@code approvalTimeGate} 와 같은 순서 — 서킷 브레이커 → 위험 한도 → 최신 캔들 → 블랙스완 → BTC. 처음 둘은 모의 계좌 입력이다. */
    private String alignedApprovalGate(VirtualBalanceEntity session, String coinPair, String timeframe, List<Candle> latest) {
        CircuitBreakerResult cb = alignedCircuitBreaker(session);
        if (cb.isTriggered()) {
            return "승인 차례에 서킷 브레이커 조건: " + cb.getReason();
        }
        RiskCheckResult risk = alignedRiskCheck(session);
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
        BtcMarketGuard.Result btc = alignedBtcGate(coinPair, timeframe, latest);
        if (btc.blocksEntry()) {
            return "승인 차례에 BTC_MARKET_GUARD " + (btc.unknown() ? "판정 불가" : "발동") + " — " + btc.reason();
        }
        return null;
    }

    /** RUNNING LIVE_ALIGNED 세션의 코인을 실시간 처리기·WebSocket 구독에 반영한다. 없으면 출처를 지운다(변화 없으면 아무것도 안 함). */
    private void refreshAlignedCoins(List<VirtualBalanceEntity> running) {
        java.util.Set<String> coins = running.stream().filter(PaperTradingService::isAligned)
                .map(VirtualBalanceEntity::getCoinPair)
                .collect(java.util.stream.Collectors.toCollection(java.util.TreeSet::new));
        if (coins.equals(alignedCoins)) return;
        alignedCoins = java.util.Set.copyOf(coins);
        if (wsSubscriptionManager != null) wsSubscriptionManager.updateSource(WS_SOURCE, List.copyOf(coins));
    }

    /**
     * 실시간 시세 — LIVE {@code onRealtimePriceEvent} 와 같은 조건(낡은 시세·가격 아님 무시, 코인별 평상시 5초·급변 1초 간격, 손절가
     * 이하면 손절, 아니면 익절 트레일링). LIVE_ALIGNED 세션이 없는 코인은 DB 를 보지 않고 버린다. 가격 없는 회차에 판단한 시간 초과 청산은
     * 여기 첫 유효 현재가에 체결한다.
     */
    @org.springframework.context.event.EventListener
    public void onRealtimePriceEvent(RealtimePriceEvent event) {
        // 🔴 (2026-11-11, 총괄 v1.145 §3-3) 발행 스레드에서 먼저 거른다. 종전 @Async 리스너는 코인과 무관하게 시세 이벤트마다
        //    marketDataExecutor 에 작업을 하나 더했다(LIVE·DYNAMIC 2 → 3). 그 실행기는 거절 시 예외를 던지고(AbortPolicy), 이벤트
        //    리스너는 차례로 불리므로 거절 예외가 다른 리스너의 그 이벤트 수신을 끊을 수 있다. 선택 모드 코인이 아니면 작업을 만들지 않고,
        //    거절되면 이 PAPER 작업만 버린다 — 예외를 발행 쪽으로 올리지 않는다.
        java.util.Set<Long> closingHere = alignedClosingByCoin.get(event.getCoinCode());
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
        } catch (java.util.concurrent.RejectedExecutionException rejected) {
            long n = alignedRtRejected.incrementAndGet();
            if (n == 1 || n % 100 == 0) {
                log.warn("모의투자[LIVE_ALIGNED] 실시간 작업 거절 — 이 시세는 버린다(실자금 처리기에 영향 없음), 누적 {}건 coin={}",
                        n, event.getCoinCode());
            }
        }
    }

    /** 선택 모드 실시간 작업의 실행기 — LIVE·DYNAMIC 과 같은 marketDataExecutor. 없으면(단위 시험) 호출 스레드에서 처리한다. */
    @Autowired(required = false)
    @org.springframework.beans.factory.annotation.Qualifier("marketDataExecutor")
    private java.util.concurrent.Executor alignedRtExecutor;

    /** 거절로 버린 선택 모드 실시간 작업 수 (관측용). */
    final java.util.concurrent.atomic.AtomicLong alignedRtRejected = new java.util.concurrent.atomic.AtomicLong();

    void doOnAlignedRealtimePrice(RealtimePriceEvent event) {
        String coin = event.getCoinCode();
        java.util.Set<Long> closingHere = alignedClosingByCoin.get(coin);
        if (!alignedCoins.contains(coin) && (closingHere == null || closingHere.isEmpty())) return;
        BigDecimal price = event.getPrice();
        if (markPriceBook != null && markPriceBook.isStale(event.getObservedAt(), Instant.now())) return;
        if (!MarkPriceBook.isPrice(price)) return;
        // 이미 내린 청산 판단(청산 대기)은 손절 확인 간격과 무관하게 **첫 유효 현재가**에 정산한다(v1.147 R4). 정지된 세션도 포함.
        if (closingHere != null && !closingHere.isEmpty()) {
            for (Long posId : new java.util.ArrayList<>(closingHere)) {
                settleIsolated(posId, price, "실시간 현재가");
            }
        }
        if (!alignedCoins.contains(coin)) return;
        long now = alignedNowMs.getAsLong();

        // LIVE 와 같은 순서 — 이력은 간격 전에 항상 기록, 급변(30초 −1.5%/+2.0%)이면 1초, 아니면 5초 간격.
        java.util.Deque<long[]> history = alignedPriceHistory.computeIfAbsent(coin, k -> new java.util.ArrayDeque<>());
        BigDecimal spikeRate;
        synchronized (history) {
            history.addLast(new long[] {now, price.multiply(new BigDecimal("100000000")).longValue()});
            long[] first;
            while ((first = history.peekFirst()) != null && now - first[0] > ALIGNED_SPIKE_HISTORY_TTL_MS) history.pollFirst();
            spikeRate = alignedSpikeRate(history, now);
        }
        boolean spike = spikeRate.compareTo(ALIGNED_SPIKE_DOWN_THRESHOLD) <= 0 || spikeRate.compareTo(ALIGNED_SPIKE_UP_THRESHOLD) >= 0;
        if (spike) {
            Long lastSpike = alignedSpikeLastCheckMs.get(coin);
            if (lastSpike != null && now - lastSpike < ALIGNED_SPIKE_CHECK_INTERVAL_MS) return;
            alignedSpikeLastCheckMs.put(coin, now);
        } else {
            Long last = alignedRtLastCheckMs.get(coin);
            if (last != null && now - last < ALIGNED_RT_CHECK_INTERVAL_MS) return;
        }
        alignedRtLastCheckMs.put(coin, now);

        for (VirtualBalanceEntity s : balanceRepo.findByStatusOrderByStartedAtAsc("RUNNING")) {
            if (!coin.equals(s.getCoinPair()) || !isAligned(s) || isH4Trend(s)) continue;   // H4 추세는 실시간 가격 청산 우회
            synchronized (alignedLock(s.getId())) {
                VirtualBalanceEntity session = balanceRepo.findById(s.getId()).orElse(null);
                if (session == null || !"RUNNING".equals(session.getStatus())) continue;
                Optional<PaperPositionEntity> open = positionRepo.findBySessionIdAndCoinPairAndStatus(session.getId(), coin, "OPEN");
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
                    alignedRaceHook.accept("RT_BEFORE_CLOSE");
                    boolean isTrailingExit = com.cryptoautotrader.core.risk.ExitRuleChecker.isProfitTrailingExit(
                            profitTrailing, pos.getStopLossPrice(), pos.getAvgPrice());
                    ExitReason slReason = isTrailingExit ? ExitReason.TRAILING_STOP : ExitReason.STOP_LOSS;
                    String slDesc = isTrailingExit
                            ? "실시간 트레일링 익절 — 손익률 " + pnlPct + "%"
                            : "실시간 손절 — 손익률 " + pnlPct + "%";
                    closeAligned(pos, price, session, slDesc, slReason);
                    continue;
                }
                if (pos.getEntryPrice() != null && pos.getTakeProfitPrice() != null) {
                    var updated = exitChecker().updateTrailingStops(price, pos.getEntryPrice(),
                            pos.getStopLossPrice(), pos.getTakeProfitPrice());
                    if (updated.getTakeProfitPrice().compareTo(pos.getTakeProfitPrice()) != 0) {
                        pos.setTakeProfitPrice(updated.getTakeProfitPrice());
                        positionRepo.save(pos);
                    }
                }
                if (profitTrailing != null) {
                    BigDecimal trailedSl = exitChecker().applyProfitTrailingSl(
                            profitTrailing, price, pos.getAvgPrice(), pos.getStopLossPrice());
                    if (trailedSl != null && (pos.getStopLossPrice() == null
                            || trailedSl.compareTo(pos.getStopLossPrice()) > 0)) {
                        pos.setStopLossPrice(trailedSl);
                        positionRepo.save(pos);
                    }
                }
            }
        }
    }

    /** LIVE {@code calcSpikeRate} 와 같은 식 — 30초 창의 첫 관측 대비 변화율(%). 이력은 [시각ms, 가격×1e8]. */
    private static BigDecimal alignedSpikeRate(java.util.Deque<long[]> history, long nowMs) {
        if (history.size() < 2) return BigDecimal.ZERO;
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

    /** 신호 품질(실행 여부/차단 사유) 기록 — LIVE의 동명 메서드와 동일 목적. */
    private void saveSignalQuality(StrategyLogEntity logEntity, boolean wasExecuted, String blockedReason) {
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
     * 모의 매수 — LIVE {@code executeSessionBuy}와 동일한 투자금 산정·SL/TP 공식·최소주문 제약을 쓴다.
     *
     * @param evalCandles ATR 기반 손절폭 산정용 (닫힌 캔들 기준 — LIVE와 동일)
     * @return 실제로 체결됐으면 true (신호 품질 로그의 wasExecuted에 그대로 반영)
     */
    /**
     * @param marketRegime 진입 시점 시장 레짐 (V73). 틱에서 이미 계산한 값을 넘긴다 —
     *                     여기서 다시 구하면 같은 틱 안에서 값이 갈릴 수 있다.
     */
    private boolean executeBuy(Long sessionId, String coinPair, BigDecimal signalPrice,
                                VirtualBalanceEntity session, StrategySignal signal,
                                List<Candle> evalCandles, String marketRegime) {
        return executeBuy(sessionId, coinPair, signalPrice, session, signal, evalCandles, marketRegime, null);
    }

    /** 승인 실행 만료 — 쓰기 직전 재검사에서 걸리면 던진다. 아무것도 쓰기 전이다(v1.147 R1). */
    static final class AlignedEntryExpired extends RuntimeException {
        AlignedEntryExpired(String message) {
            super(message);
        }
    }

    /**
     * @param expiresAt 회차 승인 실행 만료 E (선택 모드 승인만). 마지막 지연 가능한 조회(규칙 지문) 뒤, 첫 쓰기 직전에 같은 시계로 다시 본다.
     *                  그 시점이 확정 경계다 — 쓰기를 시작한 매수는 같은 트랜잭션으로 모두 반영되거나(커밋) 모두 되돌려진다(예외). 이미 확정된
     *                  체결을 나중에 취소하지 않는다. LIVE 의 "잠금 안 예약 직전 E 재확인"과 같은 자리다.
     */
    private boolean executeBuy(Long sessionId, String coinPair, BigDecimal signalPrice,
                                VirtualBalanceEntity session, StrategySignal signal,
                                List<Candle> evalCandles, String marketRegime, Instant expiresAt) {
        // 투자금: LIVE와 동일하게 availableKrw × investRatio (세션값 우선, 없으면 risk_config 기본값)
        BigDecimal ratio = session.getInvestRatio() != null
                ? session.getInvestRatio() : exitChecker().getConfig().getInvestRatio();
        com.cryptoautotrader.core.risk.VolTargetProfile vtProfile =
                com.cryptoautotrader.core.risk.VolTargetProfile.fromMap(session.getStrategyParams());
        BigDecimal vtScale = null;
        final boolean h4Trend = isH4Trend(session);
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
        BigDecimal price = buyFillPrice(signalPrice, session.slippageRateOrDefault());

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
            alignedRaceHook.accept("BUY_BEFORE_WRITE");
            Instant at = entryClock != null ? entryClock.now() : Instant.now();
            if (EntryPriorityRounds.isExpired(expiresAt, at)) {
                throw new AlignedEntryExpired("승인 실행 만료(쓰기 직전 판정 " + at + ", 만료 " + expiresAt + ") — 모의 매수 없음");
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
        if (alignedMode) alignedRaceHook.accept("WRITE_AFTER_POSITION");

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
        if (alignedMode) afterCommit(report); else report.run();   // 선택 모드는 커밋 뒤 한 번(v1.147 3-2a)
        return true;
    }

    /**
     * @param exitReason 집계용 청산 사유 (V73). {@code reason} 자유 텍스트는 사람이 읽을
     *                   정보를, 이 값은 GROUP BY 가능한 축을 담당한다 — 둘 다 필요하다.
     */
    private void closePosition(PaperPositionEntity pos, BigDecimal signalPrice,
                               VirtualBalanceEntity session, String reason,
                               ExitReason exitReason) {
        // 체결 슬리피지 — 매도는 신호가보다 불리하게(낮게) 체결된다 (매수 반대 방향). 세션값이 없으면 종전 상수(V95).
        BigDecimal currentPrice = sellFillPrice(signalPrice, session.slippageRateOrDefault());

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
        if (alignedClose) alignedRaceHook.accept("WRITE_AFTER_POSITION");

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
        if (alignedClose) afterCommit(report); else report.run();   // 선택 모드는 커밋 뒤 한 번(v1.147 3-2a)
    }

    private void updateUnrealizedPnl(Long sessionId, String coinPair, BigDecimal currentPrice,
                                      VirtualBalanceEntity session) {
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
                            : fetchCurrentPrice(pos.getCoinPair());
                    return pos.getSize().multiply(price);
                })
                .reduce(BigDecimal.ZERO, BigDecimal::add);

        // executeBuy/closePosition이 session을 저장했을 수 있으므로 최신 버전으로 재조회
        VirtualBalanceEntity freshSession = balanceRepo.findById(sessionId).orElse(session);
        freshSession.setTotalKrw(freshSession.getAvailableKrw().add(openPositionsValue));
        balanceRepo.save(freshSession);
    }

    private VirtualBalanceEntity getSession(Long sessionId) {
        return balanceRepo.findById(sessionId)
                .orElseThrow(() -> new IllegalArgumentException("세션을 찾을 수 없습니다: id=" + sessionId));
    }

    /**
     * 캔들을 쓸 수 없는 회차(결측·지연·부족)의 보유 포지션 안전 청산 — LIVE {@code exitsWithoutCandles} 와
     * 동일한 순서(익절 → 시간 초과 → 손절)로 청산만 판정하고 신규 진입은 하지 않는다.
     *
     * @return 청산 매도를 실행했으면 true
     */
    boolean exitsWithoutCandles(VirtualBalanceEntity session, String coinPair) {
        if (isH4Trend(session)) return false;   // Next Alpha #6: 가격 청산 우회 — 전략 청산 전담
        Long sessionId = session.getId();
        Optional<PaperPositionEntity> openPos = positionRepo
                .findBySessionIdAndCoinPairAndStatus(sessionId, coinPair, "OPEN");
        if (openPos.isEmpty()) {
            return false;
        }
        PaperPositionEntity pos = openPos.get();
        BigDecimal price = markPriceBook == null ? null : markPriceBook.freshPrice(coinPair, Instant.now());
        BigDecimal pnlPct = (price != null && pos.getAvgPrice() != null && pos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                ? price.subtract(pos.getAvgPrice())
                        .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                        .multiply(BigDecimal.valueOf(100))
                : null;
        String priceNote = price == null ? "유효한 현재가 없음" : "실시간 현재가 " + price;

        if (price != null && pos.getTakeProfitPrice() != null && price.compareTo(pos.getTakeProfitPrice()) >= 0) {
            log.info("모의투자 익절 발동 — 캔들 없음, {} (sessionId={}): {} 익절가={}",
                    priceNote, sessionId, coinPair, pos.getTakeProfitPrice());
            closePosition(pos, price, session,
                    "익절 발동(캔들 판정 불가 회차, " + priceNote + ") — 익절가 " + pos.getTakeProfitPrice(),
                    ExitReason.TAKE_PROFIT);
            return true;
        }
        if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
            long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
            BigDecimal exitPrice = price;
            if (exitPrice == null || exitPrice.compareTo(BigDecimal.ZERO) <= 0) {
                BigDecimal fallback = fetchCurrentPrice(coinPair);
                exitPrice = (fallback != null && fallback.compareTo(BigDecimal.ZERO) > 0) ? fallback : pos.getAvgPrice();
            }
            log.warn("모의투자 시간 초과 청산 — 캔들 없음, {} (sessionId={}): {} 보유 {}h ≥ {}h",
                    priceNote, sessionId, coinPair, heldHours, session.getMaxHoldHours());
            closePosition(pos, exitPrice, session,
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
            boolean isTrailingExit = com.cryptoautotrader.core.risk.ExitRuleChecker.isProfitTrailingExit(
                    profitTrailing, pos.getStopLossPrice(), pos.getAvgPrice());
            ExitReason slReason = isTrailingExit ? ExitReason.TRAILING_STOP : ExitReason.STOP_LOSS;
            String slDesc = isTrailingExit
                    ? "트레일링 익절 발동(캔들 판정 불가 회차, " + priceNote + ") — 손익률 " + pnlPct + "%"
                    : "손절 발동(캔들 판정 불가 회차, " + priceNote + ") — 손익률 " + pnlPct + "%";
            log.warn("모의투자 {} — 캔들 없음, {} (sessionId={}): {} 손익률={}%",
                    isTrailingExit ? "트레일링 익절 발동" : "손절 발동", priceNote, sessionId, coinPair, pnlPct);
            closePosition(pos, price, session, slDesc, slReason);
            return true;
        }
        return false;
    }

    /** 캔들 최신성·결측 필터 — LIVE · DYNAMIC 과 동일 관문 적용 (Phase 0 Wave 1). */
    private List<Candle> freshCandles(String coinPair, String timeframe, List<Candle> candles) {
        return candleFreshnessGuard == null ? candles : candleFreshnessGuard.filter("PAPER", coinPair, timeframe, candles);
    }

    /** BTC 급락 관문 — 닫힌 봉 + 판정 불가 차단으로 LIVE · DYNAMIC 과 통일 (Phase 0 Wave 1). */
    private BtcMarketGuard.Result btcMarketGate(String coinPair, String timeframe, List<Candle> ownCandles) {
        List<Candle> btc = "KRW-BTC".equals(coinPair) ? ownCandles : candlesFor("KRW-BTC", timeframe);
        List<Candle> closedBtc = closedCandleSlice(btc, timeframe);
        return candleFreshnessGuard == null
                ? CandleFreshnessGuard.btcGate(timeframe, btc, closedBtc, Instant.now())
                : candleFreshnessGuard.btcGate("PAPER", timeframe, btc, closedBtc);
    }

    private List<Candle> closedCandleSlice(List<Candle> candles, String timeframe) {
        return closedCandleSliceAt(candles, timeframe, Instant.now());
    }

    private List<Candle> closedCandleSliceAt(List<Candle> candles, String timeframe, Instant now) {
        if (candles == null || candles.size() < 2) return candles == null ? List.of() : candles;
        long periodMin = TimeframeUtils.toMinutes(timeframe);
        Instant lastTime = candles.get(candles.size() - 1).getTime();
        boolean closed = !lastTime.plus(periodMin, ChronoUnit.MINUTES).isAfter(now);
        return closed ? candles : candles.subList(0, candles.size() - 1);
    }

    private List<Candle> fetchRecentCandles(String coinPair, String timeframe) {
        return fetchRecentCandles(coinPair, timeframe, Instant.now());
    }

    /**
     * 선택 모드(LIVE_ALIGNED) 캔들 — 조회 상한을 판단 시계로(총괄 v1.155 §3, LIVE {@code loadRecentCandles} 와 같은 접점). 틱 캐시는 키 없는 PAPER 와
     * 다른 키를 쓴다 — 시험 시계와 실제 시각이 다를 때 한 틱 안에서 서로의 조회 결과를 섞지 않는다(운영은 두 시각이 같다).
     */
    private List<Candle> alignedCandlesFor(String coinPair, String timeframe) {
        return TickCandleCache.get(coinPair, timeframe + "@판단시계", () -> fetchRecentCandles(coinPair, timeframe, judgeNow()));
    }

    /** F1(BTC 매크로 480H/168H SMA) 전용 600봉 조회 — 전용 캐시 키로 기존 500봉 캐시와 분리한다. */
    private List<Candle> fetchBtcH1MacroCandles(boolean aligned, Instant to) {
        String cacheKey = aligned ? "H1@entryFilter600@판단시계" : "H1@entryFilter600";
        return TickCandleCache.get("KRW-BTC", cacheKey, () -> {
            Instant from = to.minus(600, ChronoUnit.HOURS);
            return marketDataCacheRepo.findCandles("KRW-BTC", "H1", from, to).stream()
                    .map(c -> Candle.builder()
                            .time(c.getTime()).open(c.getOpen()).high(c.getHigh())
                            .low(c.getLow()).close(c.getClose()).volume(c.getVolume())
                            .build())
                    .toList();
        });
    }

    /** 선택 모드 판단 시각 — 공통 시계(운영 기본 시스템 UTC). 감사·체결·주문 생성·실시간 시세 시각에는 쓰지 않는다. */
    private Instant judgeNow() {
        return entryClock != null ? entryClock.now() : Instant.now();
    }

    private List<Candle> fetchRecentCandles(String coinPair, String timeframe, Instant to) {
        return fetchRecentCandles(coinPair, timeframe, to, CANDLE_LOOKBACK);
    }

    private List<Candle> fetchRecentCandles(String coinPair, String timeframe, Instant to, int lookback) {
        Instant from = to.minus((long) lookback * TimeframeUtils.toMinutes(timeframe), ChronoUnit.MINUTES);

        // MarketDataSyncService 가 미리 DB에 저장한 캔들만 사용
        return marketDataCacheRepo.findCandles(coinPair, timeframe, from, to).stream()
                .map(c -> Candle.builder()
                        .time(c.getTime()).open(c.getOpen()).high(c.getHigh())
                        .low(c.getLow()).close(c.getClose()).volume(c.getVolume())
                        .build())
                .toList();
    }

    private BigDecimal fetchCurrentPrice(String coinPair) {
        // DB에서 가장 최근 M1 캔들 조회
        Instant now = Instant.now();
        Instant from = now.minus(5, ChronoUnit.MINUTES);
        List<MarketDataCacheEntity> recent = marketDataCacheRepo.findCandles(coinPair, "M1", from, now);
        if (!recent.isEmpty()) {
            return recent.get(recent.size() - 1).getClose();
        }
        // M1 캔들이 없으면 주입된 UpbitRestClient 통해 폴백 조회
        if (upbitRestClient != null) {
            try {
                UpbitCandleCollector collector = new UpbitCandleCollector(upbitRestClient);
                List<Candle> candles = collector.fetchCandles(coinPair, "M1", from, now);
                if (!candles.isEmpty()) {
                    return candles.get(candles.size() - 1).getClose();
                }
            } catch (Exception e) {
                log.warn("현재가 조회 실패: {}", e.getMessage());
            }
        }
        return BigDecimal.ZERO;
    }


    private EvaluationAttemptGate.Decision evaluationDecision(com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity session, String coin, Instant closed) {
        if (evaluationAttemptGate == null) return EvaluationAttemptGate.Decision.LEGACY;
        EvaluationAttemptGate.Decision decision=evaluationAttemptGate.decide(()->new EvaluationAttemptLedger.Key(
                EvaluationAttemptLedger.Engine.PAPER, EvaluationAttemptLedger.Mode.PAPER, session.getId(), session.getStartedAt(),
                rulesetRegistry.hashFor(session),coin,session.getTimeframe(),closed));
        if (!decision.permits()) log.warn("Evaluation attempt blocked: engine=PAPER sid={} coin={} decision={}",session.getId(),coin,decision);
        return decision;
    }

}
