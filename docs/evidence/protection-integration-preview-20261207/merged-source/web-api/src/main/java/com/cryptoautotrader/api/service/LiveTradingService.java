<<<<<<< C:\Users\SANGJO~1\AppData\Local\Temp\protection-709-preview-74pr4ikw\current.tmp
package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.LiveTradingStartRequest;
import com.cryptoautotrader.api.dto.MultiStrategyLiveTradingRequest;
import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.exception.SessionNotFoundException;
import com.cryptoautotrader.api.exception.SessionStateException;
import com.cryptoautotrader.api.dto.OrderRequest;
import com.cryptoautotrader.api.dto.TradingStatusResponse;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyConfigRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.util.TimeframeUtils;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.IndicatorUtils;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.api.util.TradingConstants;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.event.EventListener;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.scheduling.annotation.Async;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.cryptoautotrader.core.metrics.MetricsCalculator;
import com.cryptoautotrader.core.metrics.PerformanceReport;
import com.cryptoautotrader.core.model.OrderSide;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.regime.MarketRegimeDetector;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.RiskCheckResult;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.core.selector.Ema200RegimeGate;
import com.cryptoautotrader.core.selector.RangeRegimeGate;

import com.cryptoautotrader.api.discord.DiscordWebhookClient;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient;
import com.cryptoautotrader.exchange.upbit.dto.AccountResponse;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.api.util.TickCandleCache;

/**
 * 실전 매매 서비스 -- 다중 세션 지원
 * - 각 세션: 특정 종목 + 전략 + 타임프레임 + 투자금액 조합
 * - 최대 5개 동시 세션
 * - 세션별 시작/정지/비상정지
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class LiveTradingService {

    private static final int MAX_CONCURRENT_SESSIONS = 10;
    // 백테스트(BacktestEngine.MAX_LOOKBACK=500)와 동일하게 맞춰 백테스트·실거래 신호 괴리를 줄인다.
    private static final int CANDLE_LOOKBACK = TradingConstants.CANDLE_LOOKBACK;

    private static final BigDecimal FEE_RATE = TradingConstants.FEE_RATE;

    // ExitRuleConfig는 DB에서 동적 로드 — exitConfig() 메서드 사용

    // §11: BLOCKED 전략 목록은 StrategyLiveStatusRegistry 로 이전 — 필드 제거
    private static final List<String> ACTIVE_ORDER_STATES = TradingConstants.ACTIVE_ORDER_STATES;

    /**
     * 활성이지만 <b>취소할 수 없는</b> 상태 (V84) — 거래소 주문번호가 없다.
     *
     * <p>자금·슬롯은 점유한다(접수됐을 수 있으므로). 해소는 식별자 조회가 담당한다.</p>
     */
    private static final List<String> NON_CANCELLABLE_STATES =
            List.of("INTENT_READY", "SUBMITTING", "UNKNOWN");

    /**
     * 매수 예약의 트랜잭션 경계 (V85).
     *
     * <p>🔴 평가 스케줄러는 {@code @Transactional} 없이 돈다(2026-03-17 에 한 세션의 예외가 다른
     * 세션을 롤백시키지 않도록 떼어냈다). 그래서 예약 구간의 경계를 <b>여기서</b> 만든다 —
     * {@code @Transactional} 메서드로 쪼개면 자기 호출이 프록시를 우회해 조용히 무시된다.</p>
     *
     * <p>{@code REQUIRES_NEW} 다. 이 구간은 평가의 다른 작업과 생사를 같이할 이유가 없고, 계좌
     * 잠금을 <b>가능한 짧게</b> 쥐어야 다른 세션의 예약이 오래 기다리지 않는다.</p>
     */
    private org.springframework.transaction.support.TransactionTemplate reservationTx;

    @org.springframework.beans.factory.annotation.Autowired
    private org.springframework.transaction.PlatformTransactionManager reservationTxManager;

    @jakarta.annotation.PostConstruct
    void initReservationTx() {
        this.reservationTx = new org.springframework.transaction.support.TransactionTemplate(
                reservationTxManager);
        this.reservationTx.setPropagationBehavior(
                org.springframework.transaction.TransactionDefinition.PROPAGATION_REQUIRES_NEW);
    }

    /** StatefulStrategy(COMPOSITE/Grid 등) 세션별 독립 인스턴스 — 다중 세션 간 상태 오염 방지 */
    private final Map<Long, com.cryptoautotrader.strategy.Strategy> sessionStatefulStrategies = new ConcurrentHashMap<>();

    /**
     * 세션별 마지막으로 전략을 평가한 "닫힌 캔들" 시각.
     * 60초 스케줄로 같은 미완성 캔들을 반복 평가하지 않도록, 새 닫힌 캔들이 생긴 경우에만
     * 전략 신호를 평가한다(H1이면 1시간 1회, M15면 15분 1회). 손절/익절/서킷브레이커 감시는
     * 매 tick(60초) 그대로 수행된다.
     */
    private final Map<Long, Instant> lastEvaluatedClosedCandle = new ConcurrentHashMap<>();

    /** v1.152 D: 닫힌 봉 판정용 공통 시계(PAPER·회차와 같은 EntryClock). 없으면 시스템 시각. */
    @org.springframework.beans.factory.annotation.Autowired(required = false)
    private EntryClock entryClock;

    /** 낙폭 경고 쿨다운: 세션별 마지막 DRAWDOWN_WARNING 전송 시각 (30분 쿨다운) */
    private final Map<Long, Instant> lastDrawdownWarning = new ConcurrentHashMap<>();
    private static final long DRAWDOWN_WARNING_COOLDOWN_MIN = 30;

    /** WebSocket 실시간 손절 — 코인별 마지막 체크 시각 (5초 throttle) */
    private final Map<String, Long> rtStopLossLastCheckMs = new ConcurrentHashMap<>();
    private static final long RT_STOPLOSS_CHECK_INTERVAL_MS = 5_000;

    /**
     * 전략 SELL 신호로 청산하기 위한 최소 보유 시간 (분).
     * 진입 직후 SELL 신호(예: histDecreasing)로 동가 청산 → 수수료만 손실되는 패턴 방지.
     * SL/TP 도달은 이 가드와 무관하게 항상 작동한다.
     */
    private static final long MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit();
    /** 전략 SELL 신호 최소 수익률 가드: 이 미만이면 SELL 무시 (수수료+노이즈 본전 청산 방지). SL/TP/트레일링은 항상 동작. */
    private static final BigDecimal MIN_PNL_PCT_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinPnlPctForSignalExit();
    /**
     * 손실 탈출 임계: PnL이 이 값보다 낮으면(더 큰 손실) 본전 청산 가드를 우회해 전략 SELL 허용.
     * 노이즈 차단(본전 근처)은 유지하되, 손실이 누적되는 동안 전략의 조기 탈출 신호까지
     * 막아 SL까지 손실이 확대되는 구조를 방지한다.
     * (근거: 30일 분석 2026-06-30 — -1.8% 손실 중 STRONG_SELL 차단 → SL 대기로 손실 확대)
     *
     * <p>2026-08-18: 값을 −1.00 에서 −0.30 으로 상향하면서, 네 군데에 흩어져 있던 상수를
     * {@link ExitRuleConfig}(백테스트·모의·실전 공통 기본값) 하나로 모았다. 값이 갈리면
     * 백테스트 수치가 실전 거동을 반영하지 못한다 — 상향 근거는 그 필드 javadoc 참조.</p>
     */
    private static final BigDecimal LOSS_ESCAPE_THRESHOLD =
            ExitRuleConfig.defaults().getLossEscapeThresholdPct();

    /** 거래소 DOWN으로 비상 정지된 세션 ID 목록 — 복구 시 자동 재시작 대상 */
    private final Set<Long> exchangeStoppedSessionIds = ConcurrentHashMap.newKeySet();

    /**
     * 제한시험 전략 (N01, 2026-11-01) — {@code DAILY_SMA20} 은 56일 제한시험 전용이다(SID 203, F1 이 다른 실자금 SMA20 세션이 없음을
     * 확인한다). 제한시험은 중단 뒤 재개하지 않고 종료는 최초 {@code started_at} + 56일이므로 이 전략의 LIVE 세션은
     * ① 거래소 복구 자동 재시작 대상이 아니고({@link #restartAfterExchangeRecovery}) ② 수동 시작도 {@code CREATED} 이고
     * {@code started_at} 이 없는 최초 시작만 받는다({@link #startSession}).
     * 🔴 판별은 전략 이름이다(총괄 수용 2026-11-01) — 앞으로 만드는 LIVE {@code DAILY_SMA20} 세션도 모두 자동 복구되지 않고 정지 뒤 다시 시작할 수 없다.
     */
    public static final Set<String> LIMITED_TEST_STRATEGIES = Set.of("DAILY_SMA20");

    private static final DateTimeFormatter KST_FMT =
            DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.of("Asia/Seoul"));

    /** 급등/급락 감지 — 코인별 가격 이력 (최근 60초) */
    private final Map<String, Deque<PriceSnapshot>> priceHistory = new ConcurrentHashMap<>();
    /** 급등/급락 감지 시 단축 throttle (1초) */
    private final Map<String, Long> spikeCheckLastMs = new ConcurrentHashMap<>();

    /**
     * 보호선 첫 발동 (총괄 v1.155 §4-2 → v1.157 §125) — 마지막 전체 점검 뒤 OPEN 으로 남은 포지션의 실제 손절 판정 입력.
     * 점검 간격(5초/1초) 안이라도 어떤 보호선을 실제 판정 규칙대로 처음 발동하는 유효 시세는 한 번 점검한다. 매 틱 DB 조회를 하지 않고
     * 마지막 점검 결과만 쓴다 — 그 뒤 새로 열린 포지션은 다음 정기 점검(최대 5초)부터 반영된다(한계). {@link RealtimeProtectLines}
     */
    private final RealtimeProtectLines rtProtect = new RealtimeProtectLines();
    private static final long SPIKE_WINDOW_MS        = 30_000;   // 감지 윈도우 30초
    private static final long SPIKE_HISTORY_TTL_MS   = 60_000;   // 버퍼 보존 60초
    private static final long SPIKE_CHECK_INTERVAL_MS = 1_000;   // 급등락 시 1초 throttle
    private static final BigDecimal SPIKE_DOWN_THRESHOLD  = new BigDecimal("-1.5");  // -1.5%/30s
    private static final BigDecimal SPIKE_UP_THRESHOLD    = new BigDecimal("2.0");   // +2.0%/30s
    // SL_TIGHTEN_MARGIN / TRAILING_STOP_MARGIN — DB에서 동적 로드, exitConfig() 호출

    private final LiveTradingSessionRepository sessionRepository;
    private final PositionRepository positionRepository;
    private final OrderRepository orderRepository;
    private final StrategyConfigRepository strategyConfigRepository;
    private final MarketDataCacheRepository candleDataRepository;
    private final OrderExecutionEngine orderExecutionEngine;
    private final PositionService positionService;
    private final ExchangeHealthMonitor exchangeHealthMonitor;
    private final TelegramNotificationService telegramService;
    @org.springframework.beans.factory.annotation.Autowired
    private EvaluationAttemptGate evaluationAttemptGate;

    private final RulesetRegistry rulesetRegistry;
    private final StrategyLogRepository strategyLogRepository;
    private final RiskManagementService riskManagementService;
    private final ApplicationEventPublisher eventPublisher;
    private final SessionBalanceUpdater balanceUpdater;
    /** 전환+복원을 한 트랜잭션으로 묶고 충돌 시 재시도한다 (2026-10-07). */
    private final OptimisticRetry optimisticRetry;
    /** 포지션 원자적 전환 — 트랜잭션 없는 스케줄러에서도 안전하다 (2026-10-07). */
    private final PositionStateTransition positionStateTransition;
    private final com.cryptoautotrader.core.portfolio.PortfolioManager portfolioManager;
    private final StrategyLiveStatusRegistry strategyLiveStatusRegistry;
    private final WalkForwardValidationGate walkForwardValidationGate;
    private final StrategyEnablementGate strategyEnablementGate;
    private final ExecutionDriftTracker executionDriftTracker;
    private final WsSubscriptionManager wsSubscriptionManager;

    /** 활성 세션 상태 목록 — 자본 배정 합산 시 사용 (§8) */
    private static final List<String> ACTIVE_SESSION_STATUSES = List.of("RUNNING", "CREATED");

    /** 세션 생성 시 최신 잔고 반영을 위한 강제 동기화 (선택적 — API Key 미설정 시 null) */
    @Autowired(required = false)
    private PortfolioSyncService portfolioSyncService;

    /** 배정·예약의 직렬화 지점 — 세션 생성·재시작도 매수 예약과 같은 잠금을 지난다 (2026-10-12). */
    @Autowired
    private CapitalReservationService capitalReservationService;

    /** 신규 진입의 코인 우선순위 — 등록 단계에서는 같은 평가 회차 후보를 사전 순서로 승인한다 (2026-10-14). */
    @Autowired
    private EntryPriorityRounds entryPriorityRounds;

    /** 호가창 조회용 (선택적 의존성 — exchange-adapter 빈이 없을 경우 null) */
    @Autowired(required = false)
    private UpbitRestClient upbitRestClient;

    /** Discord 알림용 (선택적 의존성) */
    @Autowired(required = false)
    private DiscordWebhookClient discordClient;

    /** WebSocket 클라이언트 (선택적 — exchange-adapter 빈이 없을 경우 null) */
    @Autowired(required = false)
    private UpbitWebSocketClient wsClient;

    /** 거래소 실잔고 조회용 (선택적 — API Key 미설정 시 null). §15 팬텀 포지션 대조에 사용 */
    @Autowired(required = false)
    private UpbitOrderClient upbitOrderClient;

    /**
     * 자기 프록시 — 같은 클래스의 {@code @Transactional} 메서드를 <b>트랜잭션을 거쳐</b> 부를 때 쓴다 (2026-10-19).
     *
     * <p>🔴 운영 2026-10-19: 거래소 복구 이벤트가 {@code startSession} 을 직접 불러 트랜잭션 없이 돌았고, 계좌 잠금 검사가
     * 그것을 거절해 LIVE 202 재시작이 실패했다. 자기 호출은 프록시를 우회하므로 {@code @Transactional} 이 조용히 무시된다.</p>
     */
    @Autowired
    @org.springframework.context.annotation.Lazy
    private LiveTradingService self;

    /** 정지 후 정리 대기 (V87) — 정지가 남긴 포지션을 닫힐 때까지 맡는다. */
    @Autowired
    private com.cryptoautotrader.api.repository.PositionCleanupRepository positionCleanupRepository;

    @Autowired
    private PositionCleanupRegistrar positionCleanupRegistrar;

    /** DB에서 ExitRuleConfig를 동적 로드하는 헬퍼 */
    private com.cryptoautotrader.core.risk.ExitRuleConfig exitConfig() {
        return riskManagementService.getExitRuleConfig();
    }

    // -- 거래소 DOWN 이벤트 수신 -- 모든 세션 비상 정지 ----------

    @EventListener
    public void onExchangeDown(ExchangeDownEvent event) {
        log.error("거래소 DOWN 이벤트 수신 -- 모든 실전매매 세션을 비상 정지합니다.");

        // 비상 정지 전 RUNNING 세션 ID 저장 (복구 시 재시작 대상)
        List<LiveTradingSessionEntity> runningSessions = sessionRepository.findByStatus("RUNNING");
        List<String> sessionSummaries = runningSessions.stream()
                .map(s -> s.getStrategyType() + " " + s.getCoinPair() + "[" + s.getTimeframe() + "]")
                .collect(Collectors.toList());
        runningSessions.forEach(s -> exchangeStoppedSessionIds.add(s.getId()));

        // Telegram 알림
        telegramService.notifyExchangeDown(event.getReason());

        // Discord ALERT
        sendDiscordEmergencyStopAlert(event.getReason(), sessionSummaries);

        // 🔴 프록시로 부른다 (2026-10-19) — 시험에서 검증된 경로(트랜잭션 안의 전체 비상 정지)와 같게 한다.
        self.emergencyStopAll();
    }

    @EventListener
    @Async("marketDataExecutor")
    public void onExchangeRecovered(ExchangeRecoveredEvent event) {
        if (exchangeStoppedSessionIds.isEmpty()) {
            log.info("거래소 복구 감지 — 재시작 대상 세션 없음");
            return;
        }

        log.info("거래소 복구 감지 — {} 세션 자동 재시작 시도", exchangeStoppedSessionIds.size());

        List<Long> toRestart = new ArrayList<>(exchangeStoppedSessionIds);
        exchangeStoppedSessionIds.removeAll(toRestart);

        List<String> restarted = new ArrayList<>();
        List<String> failed    = new ArrayList<>();

        for (Long sessionId : toRestart) {
            try {
                // 🔴 2026-10-19: 프록시를 거쳐 **수동 시작과 같은 트랜잭션·잠금·검사**로 재시작한다. 종전에는 STOPPED 를 먼저
                //    저장한 뒤 startSession 을 직접 불렀다 — 트랜잭션 없이 돌아 거절됐고, 실패해도 정지 원인(EMERGENCY_STOPPED)이
                //    지워졌다. 이제 상태 전환과 검사가 한 트랜잭션이라 거절되면 EMERGENCY_STOPPED 그대로 남는다.
                LiveTradingSessionEntity session = self.restartAfterExchangeRecovery(sessionId);
                if (session == null) continue;   // 사라졌거나 사람이 손댄 세션 — 사유는 로그에 남겼다
                restarted.add(session.getStrategyType() + " " + session.getCoinPair()
                        + "[" + session.getTimeframe() + "]");
                log.info("세션 자동 재시작 완료: id={} {} {}", sessionId,
                        session.getStrategyType(), session.getCoinPair());
            } catch (Exception e) {
                // 거래소가 다시 DOWN 이라 거절됐으면 다음 복구 때 다시 시도한다. 자본·등록 거절은 사람이 판단한다.
                boolean downAgain = exchangeHealthMonitor != null && "DOWN".equals(exchangeHealthMonitor.getStatus());
                if (downAgain) exchangeStoppedSessionIds.add(sessionId);
                log.error("세션 자동 재시작 실패: id={} — {} (EMERGENCY_STOPPED 유지{})", sessionId, e.getMessage(),
                        downAgain ? ", 거래소 DOWN — 다음 복구 때 다시 시도" : ", 재시작은 사람이 판단");
                failed.add("세션#" + sessionId + "(" + e.getMessage() + ")");
            }
        }

        // Telegram 알림
        telegramService.notifyExchangeRecovered(restarted, failed);

        // Discord ALERT
        sendDiscordRecoveryAlert(restarted, failed);
    }

    // -- 세션 생성 -----------------------------------------------

    /**
     * 새 매매 세션 생성 (아직 시작하지 않음 -- status=STOPPED)
     * UI 버튼 중복 클릭 등 동시 요청 시 세션이 중복 생성되지 않도록 synchronized
     */
    @Transactional
    public synchronized LiveTradingSessionEntity createSession(LiveTradingStartRequest req) {
        // 2026-12-03 최소안A — 서버가 채우는 입력 키(호가·세션 문맥)는 생성 요청에서 받지 않는다. 모든 부수 효과보다 먼저.
        ReservedStrategyInputs.rejectOnRealCreate(req.getStrategyParams(), "LIVE");
        // v1.241 §3 — 1회 제한 옵션(strategy_params.maxEntries)은 생략하거나 정수 1 만. 잘못된 값은 자본 배정·계좌 동기화·저장보다 먼저 거절한다.
        LiveEntryLimit.validateForCreate(req.getStrategyParams());
        // 비활성 전략 차단 — DYNAMIC에만 있던 검사를 2026-08-18에 이 경로에도 건다.
        // kill criteria가 폐기 시 전략을 비활성화하는 목적(같은 전략으로 새 세션을 만들어
        // 재개하는 것을 막는 것)이 세 진입점 중 하나만 막혀 있으면 달성되지 않는다.
        // 타임프레임까지 확인한다 (2026-09-08 V80) — 폐기된 (전략, 타임프레임) 재생성 차단.
        strategyEnablementGate.assertEnabled(req.getStrategyType(), req.getTimeframe());

        long runningCount = sessionRepository.countByStatus("RUNNING");
        if (runningCount >= MAX_CONCURRENT_SESSIONS) {
            throw new SessionStateException(
                    "최대 " + MAX_CONCURRENT_SESSIONS + "개의 동시 매매 세션만 가능합니다. "
                            + "현재 " + runningCount + "개 실행 중.");
        }

        // §8 자본 초과 배정 방지: 세션 생성 직전 거래소 잔고를 즉시 동기화하여 최신값 기준으로 검증
        if (portfolioSyncService != null) {
            portfolioSyncService.syncBalance();
        }
        // 🔴 배정 검사는 **매수 예약과 같은 잠금** 아래에서 한다 (2026-10-12).
        //
        //    종전 검사는 ① 계좌 잔고가 0 이면(= 동기화 전) **건너뛰었고** ② 세션 가용 KRW 합만
        //    봤다. 가용 KRW 는 예약이 **이미 차감된** 값인데 그 돈은 체결 전까지 계좌에 남아 있으므로,
        //    열린 주문의 돈을 다른 세션에 **다시 배정**할 수 있었다. ③ 등록한 단계 자본 상한은 보지
        //    않았다 — 계좌에 다른 자금이 있으면 단계 상한을 넘는 배정도 통과했다.
        if (req.getInitialCapital() == null) {
            throw new SessionStateException("투자금(initialCapital)이 없다");
        }
        CapitalReservationService.Decision allocation = capitalReservationService.checkSessionAllocation(
                "LIVE", null, req.getInitialCapital(), req.getInitialCapital());
        if (!allocation.approved()) {
            throw new SessionStateException("자본 초과 배정 (" + allocation.code() + "): "
                    + allocation.message() + ". 기존 세션을 정지하거나 투자금을 줄이세요.");
        }

        // 전략 유효성 검증
        try {
            StrategyRegistry.get(req.getStrategyType());
        } catch (Exception e) {
            throw new IllegalArgumentException("지원하지 않는 전략입니다: " + req.getStrategyType());
        }

        // 전략 거버넌스 검증 — BLOCKED/DEPRECATED 전략은 실전 세션 생성 자체를 차단한다.
        // StrategyLiveStatusRegistry는 기존에 필드로만 주입되고 실제 강제력이 없었다(2026-06-01 감사 갭1).
        if (strategyLiveStatusRegistry.isBlocked(req.getStrategyType())) {
            StrategyLiveStatusRegistry.StatusEntry status = strategyLiveStatusRegistry.getStatus(req.getStrategyType());
            throw new SessionStateException(String.format(
                    "전략 '%s'은(는) 실전 세션 생성이 차단되었습니다 (%s): %s",
                    req.getStrategyType(), status.readiness(), status.reason()));
        }

        // 신호 기대값 검증 게이트 — Walk Forward로 out-of-sample 기대값>0이 증명된 전략만 통과.
        // 기본은 비활성(플래그 off)이라 당장은 강제하지 않는다.
        try {
            walkForwardValidationGate.throwIfBlocked(
                    req.getStrategyType(), req.getCoinPair(), req.getTimeframe());
        } catch (IllegalArgumentException e) {
            throw new SessionStateException(e.getMessage());
        }

        // TEST_TIMED: 코인/타임프레임/원금 강제 고정
        if ("TEST_TIMED".equals(req.getStrategyType())) {
            req.setCoinPair("KRW-ETH");
            req.setTimeframe("M1");
            req.setInitialCapital(BigDecimal.valueOf(10000));
        }

        BigDecimal stopLoss = req.getStopLossPct() != null
                ? req.getStopLossPct() : exitConfig().getStopLossPct();
        BigDecimal rawRatio = req.getInvestRatio();
        // 프론트엔드가 1~100 정수(예: 80)로 보내는 경우 0~1 범위로 변환
        if (rawRatio != null && rawRatio.compareTo(BigDecimal.ONE) > 0) {
            rawRatio = rawRatio.divide(BigDecimal.valueOf(100), 4, RoundingMode.HALF_UP);
        }
        BigDecimal investRatio = rawRatio != null
                ? rawRatio.max(new BigDecimal("0.01")).min(BigDecimal.ONE)
                : new BigDecimal("0.2500");

        LiveTradingSessionEntity session = LiveTradingSessionEntity.builder()
                .strategyType(req.getStrategyType())
                .coinPair(req.getCoinPair())
                .timeframe(req.getTimeframe())
                .initialCapital(req.getInitialCapital())
                .availableKrw(req.getInitialCapital())
                .totalAssetKrw(req.getInitialCapital())
                .investRatio(investRatio)
                .maxInvestment(req.getMaxInvestment())
                .status("CREATED")
                .strategyParams(req.getStrategyParams() != null
                        ? req.getStrategyParams() : Collections.emptyMap())
                .stopLossPct(stopLoss)
                .maxHoldHours(req.getMaxHoldHours() != null
                        ? req.getMaxHoldHours()
                        : LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS)
                .build();

        session = sessionRepository.save(session);
        log.info("실전매매 세션 생성: id={} {} {} {} 초기자본={}",
                session.getId(), req.getStrategyType(), req.getCoinPair(),
                req.getTimeframe(), req.getInitialCapital());
        return session;
    }

    // -- 다중 세션 일괄 생성 ----------------------------------------

    /**
     * 동일 조건(코인/타임프레임/투자금)으로 여러 전략을 한 번에 세션 등록 (CREATED 상태).
     * 현재 running 수 + 추가 수가 최대 한도를 초과하면 거부한다.
     */
    @Transactional
    public List<LiveTradingSessionEntity> createMultipleSessions(MultiStrategyLiveTradingRequest req) {
        int count = req.getStrategyTypes().size();
        long runningCount = sessionRepository.countByStatus("RUNNING");
        if (runningCount + count > MAX_CONCURRENT_SESSIONS) {
            throw new SessionStateException(
                    "세션 한도 초과: 현재 " + runningCount + "개 실행 중, " + count + "개 추가 시 최대 "
                            + MAX_CONCURRENT_SESSIONS + "개 초과합니다.");
        }

        List<LiveTradingSessionEntity> sessions = new ArrayList<>();
        for (String strategyType : req.getStrategyTypes()) {
            LiveTradingStartRequest single = new LiveTradingStartRequest();
            single.setStrategyType(strategyType);
            single.setCoinPair(req.getCoinPair());
            single.setTimeframe(req.getTimeframe());
            single.setInitialCapital(req.getInitialCapital());
            single.setStopLossPct(req.getStopLossPct());
            single.setInvestRatio(req.getInvestRatio());
            sessions.add(createSession(single));
        }
        log.info("다중 전략 실전매매 {} 세션 생성: {} {} {}",
                count, req.getCoinPair(), req.getTimeframe(), req.getStrategyTypes());
        return sessions;
    }

    // -- 세션 시작 -----------------------------------------------

    /**
     * 세션 시작 -- STOPPED 상태의 세션을 RUNNING으로 전환
     */
    @Transactional
    public LiveTradingSessionEntity startSession(Long sessionId) {
        // 🔴 잠금 순서 계좌 → 세션 (2026-10-14). 스냅숏은 잠금 밖에서 갱신하고, 세션은 **잠근 뒤에** 처음 읽는다 —
        //    잠그기 전에 읽은 엔티티를 저장하면 그 사이 늦은 체결 반영(주문 → 포지션 → 세션)이 바꾼 행과 버전이 엇갈려
        //    시작이 낙관적 잠금 실패로 끝난다. 잠근 뒤 읽으면 커밋까지 아무도 그 행을 바꾸지 못한다.
        // 🔴 삭제 보호(2026-12-01, review-delete-guard §2): DELETED(보존 이력)는 다시 시작하지 않는다. 거래소 동기화·계좌 잠금·
        //    배정 검사·상태 변경 전에 잠금 없는 상태 읽기로 먼저 거절하고(엔티티는 아직 읽지 않는다), 삭제와 엇갈린 경우는
        //    아래 세션 행 잠금 뒤 다시 본다. 삭제도 같은 행을 잠그므로 둘은 직렬화된다. 잠금 순서(계좌 → 세션)는 그대로다.
        // 🔴 세션 실행 잠금 (12-02 야간 §1): 새 실행(started_at)을 만들기 전, 다른 어떤 잠금보다 먼저 잡는다 — 기대값 있는 정지가 확인부터
        //    커밋까지 쥔 잠금이다. 기다리는 동안 다른 잠금을 쥐지 않으므로 순환이 없다. 계좌 동기화(외부 호출) 동안에도 쥐지만 막는 것은
        //    같은 세션의 기대값 있는 정지뿐이다. {@link SessionExecutionGuard} 참조.
        lockExecution(sessionId);
        requireNotDeleted(sessionRepository.readStatus(sessionId).orElse(null), sessionId);
        if (portfolioSyncService != null) {
            portfolioSyncService.syncBalance();
        }
        capitalReservationService.lockAccountBeforeSession("LIVE 세션 시작 #" + sessionId);
        requireNotDeleted(sessionRepository.lockAndReadStatus(sessionId).orElse(null), sessionId);
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);

        if ("RUNNING".equals(session.getStatus())) {
            throw new SessionStateException("세션이 이미 실행 중입니다: id=" + sessionId);
        }
        // 🔴 N01 보완 (2026-11-01 총괄): 제한시험은 최초 시작(CREATED·started_at 없음)만 받는다. 정지·비상정지 뒤 수동 시작이
        //    startLocked 를 지나면 재개 금지가 깨지고 started_at 이 덮여 56일 기산점이 밀린다. 거절은 예외라 상태·시각·주문이 그대로다.
        if (LIMITED_TEST_STRATEGIES.contains(session.getStrategyType())
                && !("CREATED".equals(session.getStatus()) && session.getStartedAt() == null)) {
            log.warn("제한시험 세션 #{} ({}) 재시작 거절 — 상태 {}·started_at {} (최초 시작만 허용)",
                    sessionId, session.getStrategyType(), session.getStatus(), session.getStartedAt());
            throw new SessionStateException("제한시험 세션은 최초 시작(CREATED·started_at 없음)만 허용합니다 — 정지 뒤 재개할 수 없습니다: id="
                    + sessionId + " 상태=" + session.getStatus());
        }
        return startLocked(sessionId, session);
    }

    /** DELETED(삭제된 보존 이력) 세션 시작 거절 — 409. 상태를 바꾸지 않는다. NULL(행 없음)은 기존 404 경로가 처리한다. */
    private static void requireNotDeleted(String status, Long sessionId) {
        if ("DELETED".equals(status)) {
            throw new SessionStateException("삭제된 세션(DELETED, 보존 이력)은 다시 시작할 수 없습니다: id=" + sessionId);
        }
    }

    /**
     * 거래소 복구 뒤 자동 재시작 (2026-10-19) — <b>거래소 DOWN 으로 비상 정지된 그대로인</b> 세션만 다시 켠다.
     *
     * <p>잠금·검사는 {@link #startSession} 과 같다(같은 {@link #startLocked}). 잠근 뒤 상태가 {@code EMERGENCY_STOPPED} 가 아니면
     * 정지 뒤 사람이 손댄 것이다(수동 정지·시작·삭제) — 켜지 않는다. 검사에서 거절되면 예외가 이 트랜잭션을 되돌려
     * {@code EMERGENCY_STOPPED} 가 남는다.</p>
     *
     * @return 재시작한 세션, 대상이 아니면 {@code null}
     */
    @Transactional
    public LiveTradingSessionEntity restartAfterExchangeRecovery(Long sessionId) {
        lockExecution(sessionId);   // 세션 실행 잠금 — startSession 과 같은 위치·이유 (12-02 야간 §1)
        if (portfolioSyncService != null) {
            portfolioSyncService.syncBalance();
        }
        capitalReservationService.lockAccountBeforeSession("LIVE 세션 복구 재시작 #" + sessionId);
        if (sessionRepository.lockAndReadStatus(sessionId).isEmpty()) {
            log.warn("재시작 대상 세션 없음: id={}", sessionId);
            return null;
        }
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);
        if (!"EMERGENCY_STOPPED".equals(session.getStatus())) {
            log.warn("거래소 복구 — 세션 #{} 는 비상 정지 뒤 상태가 {} 로 바뀌었다(사람의 조작) — 자동 재시작하지 않는다",
                    sessionId, session.getStatus());
            return null;
        }
        // 🔴 N01 (2026-11-01): 제한시험은 중단 뒤 재개하지 않고 종료는 최초 started_at + 56일이다(LIMITED_LIVE_TEST_PLAN §5-8 F4·F5·§6-2).
        //    startLocked 는 started_at 을 지금으로 덮으므로 다시 켜면 재개 금지와 기산점이 함께 깨진다. 일반 세션의 자동 복구는 그대로다.
        if (LIMITED_TEST_STRATEGIES.contains(session.getStrategyType())) {
            log.warn("거래소 복구 — 세션 #{} ({}) 는 제한시험이다 — 자동 재시작하지 않는다(EMERGENCY_STOPPED·started_at {} 유지)",
                    sessionId, session.getStrategyType(), session.getStartedAt());
            return null;
        }
        return startLocked(sessionId, session);
    }

    /** 계좌·세션 잠금을 쥔 뒤의 시작 본체 — 수동 시작과 복구 재시작이 같은 검사를 지난다. */
    private LiveTradingSessionEntity startLocked(Long sessionId, LiveTradingSessionEntity session) {
        // 동시 실행 세션 수 제한 확인
        long runningCount = sessionRepository.countByStatus("RUNNING");
        if (runningCount >= MAX_CONCURRENT_SESSIONS) {
            throw new SessionStateException(
                    "최대 " + MAX_CONCURRENT_SESSIONS + "개의 동시 매매 세션만 가능합니다.");
        }

        // 거래소 상태 확인
        if (exchangeHealthMonitor != null && "DOWN".equals(exchangeHealthMonitor.getStatus())) {
            throw new SessionStateException("거래소 연결이 DOWN 상태입니다. 연결 복구 후 시작하세요.");
        }

        // 🔴 재시작도 생성과 **같은 잠금·같은 규칙**이다 (2026-10-12). 이 세션 자신은 합에서 빼고
        //    다시 더한다 — 이미 CREATED 로 세어진 경우의 중복을 구조로 없앤다.
        //    스냅숏은 잠금 **밖에서** 갱신했다(맨 앞 — 외부 호출 중에 잠금을 쥐지 않는다).
        CapitalReservationService.Decision allocation = capitalReservationService.checkSessionAllocation(
                "LIVE", sessionId, session.getInitialCapital(), session.getAvailableKrw());
        if (!allocation.approved()) {
            throw new SessionStateException("자본 초과 (" + allocation.code() + "): " + allocation.message());
        }

        session.setStatus("RUNNING");
        session.setStartedAt(Instant.now());
        session.setStoppedAt(null);
        session = sessionRepository.save(session);

        log.info("실전매매 세션 시작: id={} {} {} {}",
                sessionId, session.getStrategyType(), session.getCoinPair(), session.getTimeframe());
        telegramService.notifySessionStarted(
                sessionId, session.getStrategyType(), session.getCoinPair(),
                session.getTimeframe(), session.getInitialCapital().longValue());
        refreshWsSubscription();
        return session;
    }

    // -- 세션 정지 -----------------------------------------------

    /** 세션 실행 잠금·기대 실행 확인 (12-02 야간 §1) — 없으면(수동 조립 시험) 기대값 있는 정지는 거절한다. */
    @Autowired(required = false)
    private SessionExecutionGuard executionGuard;

    /**
     * 기대 실행 식별자가 있는 정지 — 기대값이 지금 RUNNING 실행의 started_at 과 같을 때만 기존 정지를 한다. 다르면 취소·청산·상태 전이 없이
     * {@link com.cryptoautotrader.api.exception.ExecutionChangedException}(409). {@code null} 이면 기존 {@link #stopSession(Long)} 그대로다.
     * 확인과 본체가 같은 세션 실행 잠금 안에 있다 — {@link SessionExecutionGuard} 참조.
     */
    @Transactional
    public LiveTradingSessionEntity stopSession(Long sessionId, Instant expectedStartedAt) {
        requireExpectedExecution(sessionId, expectedStartedAt);
        return stopSession(sessionId);
    }

    /** 기대 실행 식별자가 있는 비상 정지 — 계약은 {@link #stopSession(Long, Instant)} 와 같다. */
    @Transactional
    public LiveTradingSessionEntity emergencyStopSession(Long sessionId, Instant expectedStartedAt) {
        requireExpectedExecution(sessionId, expectedStartedAt);
        return emergencyStopSession(sessionId);
    }

    /** 새 실행을 만드는 시작·복구 재시작의 세션 실행 잠금 — 구성 요소가 없는 수동 조립 시험에서는 잡지 않는다(기존 동작). */
    private void lockExecution(Long sessionId) {
        if (executionGuard != null) {
            executionGuard.lockExecution(SessionExecutionGuard.Table.LIVE, sessionId);
        }
    }

    private void requireExpectedExecution(Long sessionId, Instant expectedStartedAt) {
        if (expectedStartedAt == null) return;
        if (executionGuard == null) {
            throw new IllegalStateException("기대 실행 확인 수단이 없다 — 정지하지 않는다: id=" + sessionId);
        }
        executionGuard.requireExpectedExecution(SessionExecutionGuard.Table.LIVE, sessionId, expectedStartedAt);
    }

    /**
     * 세션 정지 -- 해당 세션의 열린 포지션을 청산하고 STOPPED로 전환
     */
    @Transactional
    public LiveTradingSessionEntity stopSession(Long sessionId) {
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);

        if (!"RUNNING".equals(session.getStatus())) {
            throw new SessionStateException("세션이 실행 중이 아닙니다: id=" + sessionId);
        }

        // PENDING/SUBMITTED 매수 주문 먼저 취소 — closeSessionPositions()에서 KRW 복원이 가능하도록
        // (취소 없이 closeSessionPositions()를 호출하면 size=0 포지션의 PENDING 주문이 아직 FAILED/CANCELLED 상태가
        //  아니므로 KRW 복원 조건을 충족하지 못해 투자금이 소실됨)
        cancelSessionActiveOrders(sessionId);

        // 해당 세션의 열린 포지션 청산
        closeSessionPositions(session, "세션 정지 -- 포지션 청산");

        sessionStatefulStrategies.remove(sessionId);
        lastDrawdownWarning.remove(sessionId);
        lastEvaluatedClosedCandle.remove(sessionId);

        // 🔴 2026-10-07: 종전에는 위에서 읽은 엔티티를 그대로 `sessionRepository.save(session)` 했다.
        //    그 사이 60초 평가 루프가 같은 행에 쓰면 @Version 이 어긋나 커밋에서
        //    ObjectOptimisticLockingFailureException 이 나고 **주문 취소·포지션 청산까지 전부
        //    롤백**된다 — 모의투자에서 `PAPER#331` 로 실측된 사고다(개입 #3). 자동정지가 OFF 라
        //    위험 경보 대응은 사람이 이 호출을 하므로 실패하면 "정지시켰다고 생각했는데 안 된"
        //    상태가 된다.
        //
        //    🔴 그렇다고 **정지 전체를 재시도로 감싸서는 안 된다.** `executeSessionSell` 이 부르는
        //    `orderExecutionEngine.submitOrder` 는 `@Async`(별도 스레드·별도 트랜잭션)라
        //    **롤백을 벗어난다.** 첫 시도에서 이미 거래소로 나간 시장가 매도는 되돌아오지 않으므로
        //    재시도는 **이중 매도**가 된다 — 2026-08-18 에 `markClosingIfOpen` 으로 막은 바로 그
        //    사고(LIVE 198 의 SELL 8724·8725 연속 제출)를 되살리는 셈이다. DYNAMIC 에도 같은 계열의
        //    실측 기록이 있다(세션 49: 21회 시도로 available_krw 10,000 → 174,752, 포지션 OPEN 잔존).
        //
        //    그래서 **상태 전환만** 재조회+낙관적 잠금 재시도 경로로 돌린다. 충돌 지점은 세션 행이고,
        //    청산은 다시 실행하지 않는다. DYNAMIC `stopSession` 이 2026-08-19 에 택한 해법과 같다.
        session = balanceUpdater.apply(sessionId, s -> {
            s.setStatus("STOPPED");
            s.setStoppedAt(Instant.now());
        });

        log.info("실전매매 세션 정지: id={} 최종 자산: {} KRW",
                sessionId, session.getTotalAssetKrw());

        // 🔴 **정지는 "신규 승인 차단" 까지만 보장한다** (2026-10-12, V84).
        //
        //    거래소 호출이 트랜잭션 밖으로 나갔으므로, claim 커밋과 외부 호출 사이에 이 정지가
        //    끼어들 수 있다. 이미 claim 된 주문이 나가는 것은 막을 방법이 없다 — 접수 가능성이
        //    있기 때문이다. 그러므로 미해결 제출이 남은 세션을 **정리 완료로 보지 않는다.**
        //
        //    🔴 그 주문은 접수됐을 수 있고, 그렇다면 **장부에 없는 포지션이 거래소에 있다.**
        //    자동으로 종결하거나 자금을 복원하면 그 사실을 지우는 셈이므로 하지 않는다 —
        //    추적(5초 폴러의 식별자 조회)은 세션 상태와 무관하게 계속되고, 종결은 사람이 한다.
        long unresolved = orderRepository.countUnresolvedSubmissions("LIVE", sessionId);
        if (unresolved > 0) {
            log.warn("🔴 정지했으나 **정리 미완료** — 미해결 제출 {}건이 남았다 (sessionId={}). "
                    + "그 주문은 접수됐을 수 있으므로 자금·슬롯을 점유한 것으로 두고 추적을 계속한다. "
                    + "종결은 근거를 확인한 사람이 한다.", unresolved, sessionId);
            try {
                telegramService.notifyCleanupIncomplete(sessionId, unresolved);
            } catch (Exception e) {
                log.warn("정리 미완료 알림 실패 (sessionId={}): {}", sessionId, e.getMessage());
            }
        }

        double returnPct = session.getTotalAssetKrw()
                .subtract(session.getInitialCapital())
                .divide(session.getInitialCapital(), 4, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100))
                .doubleValue();
        telegramService.notifySessionStopped(
                sessionId, session.getCoinPair(), returnPct,
                session.getTotalAssetKrw().longValue(), false);
        refreshWsSubscription();
        return session;
    }

    // -- 세션 비상 정지 -------------------------------------------

    /**
     * 특정 세션 비상 정지 -- 활성 주문 취소 + 포지션 시장가 청산
     */
    @Transactional
    public LiveTradingSessionEntity emergencyStopSession(Long sessionId) {
        return emergencyStopSession(sessionId, s -> {});
    }

    /**
     * 비상 정지 — 서킷 브레이커 기록처럼 상태 전환과 <b>같은 행에 함께 써야 하는</b> 필드가 있을 때 쓴다
     * (DYNAMIC {@code emergencyStop(sessionId, extraMutations)} 와 같은 형태).
     *
     * <p>🔴 2026-10-14 (선행 조건 5-b): 종전에는 앞서 읽은 세션 엔티티에 상태를 쓰고 {@code sessionRepository.save} 했다.
     * 청산 중 같은 행에 다른 쓰기가 들어오면(평가 루프·체결 반영·size=0 복원) 커밋에서 낙관적 잠금 충돌로 <b>정지 전체가
     * 롤백</b>됐다 — 실측(`LiveEmergencyStopUnderConcurrentWriteTest`): 매도는 이미 거래소로 나갔는데(@Async) 세션은
     * RUNNING, 포지션은 OPEN 으로 되돌아갔다. 10-07 일반 정지에서 고친 바로 그 형태다. 상태 전환만 재조회·재시도
     * 경로({@code balanceUpdater})로 쓴다 — 청산은 다시 실행하지 않는다(이중 매도 방지).</p>
     */
    @Transactional
    public LiveTradingSessionEntity emergencyStopSession(Long sessionId,
                                                         java.util.function.Consumer<LiveTradingSessionEntity> extraMutations) {
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);

        log.error("실전매매 세션 비상 정지: id={}", sessionId);

        // 해당 세션의 활성 주문 취소
        cancelSessionActiveOrders(sessionId);

        // 해당 세션의 열린 포지션 시장가 청산
        closeSessionPositions(session, "비상 정지 -- 강제 시장가 청산");

        sessionStatefulStrategies.remove(sessionId);
        lastDrawdownWarning.remove(sessionId);
        lastEvaluatedClosedCandle.remove(sessionId);
        session = balanceUpdater.apply(sessionId, s -> {
            extraMutations.accept(s);
            s.setStatus("EMERGENCY_STOPPED");
            s.setStoppedAt(Instant.now());
        });

        log.error("실전매매 세션 비상 정지 완료: id={}", sessionId);

        double returnPct = session.getTotalAssetKrw()
                .subtract(session.getInitialCapital())
                .divide(session.getInitialCapital(), 4, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100))
                .doubleValue();
        telegramService.notifySessionStopped(
                sessionId, session.getCoinPair(), returnPct,
                session.getTotalAssetKrw().longValue(), true);
        refreshWsSubscription();
        return session;
    }

    /**
     * 전체 비상 정지 -- 모든 RUNNING 세션을 비상 정지
     */
    /**
     * 전체 비상 정지 — 실제 주문 실행.
     * §10: 손실 큰 세션 우선 청산 + rate limit 는 OrderExecutionEngine 이 제어.
     */
    @Transactional
    public void emergencyStopAll() {
        emergencyStopAll(false);
    }

    /**
     * 전체 비상 정지.
     * @param dryRun true 이면 실제 주문을 내지 않고 청산 시나리오만 로그에 기록한다.
     *               §10 — 비상 청산 dry-run 모드.
     */
    @Transactional
    public void emergencyStopAll(boolean dryRun) {
        log.error("전체 비상 정지 실행! (dryRun={})", dryRun);

        // 모든 활성 주문 취소
        if (!dryRun) {
            int cancelledOrders = orderExecutionEngine.cancelAllActiveOrders();
            log.info("전체 비상 정지: {}건 주문 취소", cancelledOrders);
        }

        List<LiveTradingSessionEntity> runningSessions =
                sessionRepository.findByStatus("RUNNING");

        // §10 우선순위: 손실 큰 세션(totalAssetKrw - initialCapital 가장 낮은 것)부터 청산
        runningSessions.sort((a, b) -> {
            BigDecimal lossA = a.getTotalAssetKrw().subtract(a.getInitialCapital());
            BigDecimal lossB = b.getTotalAssetKrw().subtract(b.getInitialCapital());
            return lossA.compareTo(lossB); // 오름차순 — 큰 손실이 먼저
        });

        for (LiveTradingSessionEntity session : runningSessions) {
            try {
                double returnPct = session.getTotalAssetKrw()
                        .subtract(session.getInitialCapital())
                        .divide(session.getInitialCapital(), 4, RoundingMode.HALF_UP)
                        .multiply(BigDecimal.valueOf(100))
                        .doubleValue();

                if (dryRun) {
                    int openPositions = positionRepository
                            .findBySessionKindAndSessionIdAndStatus("LIVE", session.getId(), "OPEN").size();
                    log.warn("[DRY-RUN] 비상 청산 대상: sessionId={} coin={} 수익률={}% 열린포지션={}건",
                            session.getId(), session.getCoinPair(), returnPct, openPositions);
                    continue;
                }

                closeSessionPositions(session, "전체 비상 정지 -- 강제 시장가 청산");
                // 🔴 2026-10-14: 앞서 읽은 엔티티를 save 하지 않는다 — 한 세션의 버전 충돌이 이 메서드의 트랜잭션 전체를
                //    rollback-only 로 만들어 **모든 세션의 정지가 되돌아갔다**(실측: UnexpectedRollbackException, 매도는 이미 나감).
                LiveTradingSessionEntity stopped = balanceUpdater.apply(session.getId(), s -> {
                    s.setStatus("EMERGENCY_STOPPED");
                    s.setStoppedAt(Instant.now());
                });
                sessionStatefulStrategies.remove(session.getId());
                lastDrawdownWarning.remove(session.getId());
                lastEvaluatedClosedCandle.remove(session.getId());
                session = stopped;
                telegramService.notifySessionStopped(
                        session.getId(), session.getCoinPair(), returnPct,
                        session.getTotalAssetKrw().longValue(), true);
            } catch (Exception e) {
                log.error("세션 비상 정지 실패 (id={}): {}", session.getId(), e.getMessage());
            }
        }

        log.error("전체 비상 정지 완료: {}개 세션 {} (dryRun={})",
                runningSessions.size(), dryRun ? "시뮬레이션" : "정지", dryRun);
        if (!dryRun) {
            refreshWsSubscription();
        }
    }

    // -- 세션 삭제 -----------------------------------------------

    /** 삭제 보호(2026-12-01) — 필드 주입: 생성자 인자를 늘리지 않는다(직접 생성하는 시험 보호). */
    @org.springframework.beans.factory.annotation.Autowired
    private SessionDeletionGuard sessionDeletionGuard;

    /**
     * 세션 삭제 -- 확인된 PAPER 세션만, 잔여가 없을 때만 (삭제 보호 2026-12-01).
     *
     * <p>REAL·자금 모드 미확인 세션은 상태와 무관하게 거절한다(원장 보존). 세션 행을 먼저 잠그고(신규 진입 승인과 같은 잠금)
     * 그 뒤 읽은 상태로 판정한다. <b>OPEN 포지션을 장부만 CLOSED 로 바꾸던 동작은 제거했다</b> — 잔여가 있으면 거절한다.
     * 거래소 매도·취소는 하지 않는다.</p>
     *
     * <p>soft-delete: 행을 물리적으로 지우지 않고 status="DELETED"로 표시한다.
     * 주문/포지션/전략로그의 session_id 링크를 보존하므로, 삭제 후에도 이력·주문로그·전략로그에서
     * 해당 세션을 번호로 선택·조회·CSV 다운로드할 수 있다. (과거: deleteById + session_id NULL 처리
     * → 삭제 세션의 주문이 미귀속되어 분석 불가했던 문제를 해소.)</p>
     */
    @Transactional
    public void deleteSession(Long sessionId) {
        sessionRepository.lockAndReadStatus(sessionId)
                .orElseThrow(() -> new SessionNotFoundException(sessionId));
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);
        if ("RUNNING".equals(session.getStatus())) {
            throw new SessionStateException("실행 중인 세션은 삭제할 수 없습니다. 먼저 정지하세요. (LIVE #" + sessionId + " 상태 RUNNING)");
        }
        sessionDeletionGuard.requireDeletableSession("LIVE #" + sessionId, session.getSessionType(), session.getStatus(), "LIVE", sessionId);

        // soft-delete — 행/링크 보존, 상태만 DELETED (이력·주문로그·전략로그 조회 유지)
        session.setStatus("DELETED");
        if (session.getStoppedAt() == null) session.setStoppedAt(Instant.now());
        sessionRepository.save(session);
        sessionStatefulStrategies.remove(sessionId);
        lastDrawdownWarning.remove(sessionId);
        lastEvaluatedClosedCandle.remove(sessionId);
        log.info("실전매매 세션 삭제(soft) 완료: id={} → status=DELETED", sessionId);
    }

    // -- 세션 조회 -----------------------------------------------

    /**
     * 세션 상세 조회
     */
    @Transactional(readOnly = true)
    public LiveTradingSessionEntity getSession(Long sessionId) {
        return getSessionOrThrow(sessionId);
    }

    /**
     * 전체 세션 목록 (최신순)
     */
    @Transactional(readOnly = true)
    public List<LiveTradingSessionEntity> listSessions() {
        return sessionRepository.findAllByOrderByCreatedAtDesc();
    }

    /**
     * 세션 인덱스 — 세션 선택 UI(주문로그/전략로그 콤보박스)용 통합 목록.
     *
     * <p>라이브 세션 테이블(삭제 포함, soft-delete 후 DELETED 로 잔존) + 전략로그에만 존재하는
     * 세션(이미 hard-delete 됐거나 모의투자 세션)을 합쳐 sessionId 내림차순으로 반환한다.
     * 각 항목: {sessionId, strategyType, coinPair, status, sessionType}.
     * status: RUNNING/STOPPED/EMERGENCY_STOPPED/CREATED/DELETED/PAPER, sessionType: LIVE/PAPER.</p>
     */
    @Transactional(readOnly = true)
    public List<Map<String, Object>> getSessionIndex() {
        Map<Long, Map<String, Object>> byId = new LinkedHashMap<>();

        // 1) 라이브 세션 테이블 (DELETED 포함)
        for (LiveTradingSessionEntity s : sessionRepository.findAllByOrderByCreatedAtDesc()) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("sessionId", s.getId());
            m.put("strategyType", s.getStrategyType());
            m.put("coinPair", s.getCoinPair());
            m.put("status", s.getStatus());
            m.put("sessionType", "LIVE");
            byId.put(s.getId(), m);
        }

        // 2) 전략로그에만 존재하는 세션 (hard-delete 된 라이브 or 모의투자)
        // DYNAMIC 세션 로그는 DynamicTradingService.getSessionIndex() 가 별도로 다룬다 — 여기서
        // 건너뛰지 않으면 session_id 가 우연히 겹치는 라이브 세션과 충돌하거나 "삭제된 라이브
        // 세션"으로 잘못 분류된다.
        for (Object[] row : strategyLogRepository.findDistinctSessionRefs()) {
            Long sid = row[0] != null ? ((Number) row[0]).longValue() : null;
            String sType = (String) row[1];   // LIVE / PAPER / DYNAMIC
            if (sid == null || byId.containsKey(sid)) continue;
            if (!"LIVE".equalsIgnoreCase(sType) && !"PAPER".equalsIgnoreCase(sType)) continue;
            boolean paper = "PAPER".equalsIgnoreCase(sType);
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("sessionId", sid);
            m.put("strategyType", row[2]);
            m.put("coinPair", row[3]);
            m.put("status", paper ? "PAPER" : "DELETED");
            m.put("sessionType", paper ? "PAPER" : "LIVE");
            byId.put(sid, m);
        }

        return byId.values().stream()
                .sorted(Comparator.comparingLong(
                        (Map<String, Object> m) -> ((Number) m.get("sessionId")).longValue()).reversed())
                .toList();
    }

    /**
     * 특정 세션의 포지션 목록
     */
    @Transactional(readOnly = true)
    public List<PositionEntity> getSessionPositions(Long sessionId) {
        getSessionOrThrow(sessionId); // 존재 확인
        return positionRepository.findBySessionKindAndSessionId("LIVE", sessionId);
    }

    /**
     * 특정 세션의 주문 내역 (페이징)
     */
    @Transactional(readOnly = true)
    public Page<OrderEntity> getSessionOrders(Long sessionId, Pageable pageable) {
        getSessionOrThrow(sessionId); // 존재 확인
        return orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", sessionId, pageable);
    }

    // -- 전체 상태 요약 -------------------------------------------

    /**
     * 전체 매매 상태 요약
     */
    public TradingStatusResponse getGlobalStatus() {
        long runningCount = sessionRepository.countByStatus("RUNNING");
        long totalCount = sessionRepository.count();
        // position/"order" 는 실전매매와 동적 멀티코인이 공용으로 쓰는 테이블이라 session_kind 로
        // 한정하지 않으면 실전매매 요약에 동적 세션의 보유/주문/손익이 섞여 집계된다.
        int openPositionCount = (int) positionRepository
                .countBySessionKindAndSessionIdIsNotNullAndStatus("LIVE", "OPEN");
        int activeOrderCount = (int) orderRepository
                .countBySessionKindAndSessionIdIsNotNullAndStateIn("LIVE", ACTIVE_ORDER_STATES);
        BigDecimal totalPnl = positionService.getTotalPnl("LIVE");
        String exchangeHealth = exchangeHealthMonitor != null
                ? exchangeHealthMonitor.getStatus() : "UNKNOWN";

        // 전체 상태 결정: RUNNING 세션이 있으면 RUNNING, 없으면 STOPPED
        String globalStatus = runningCount > 0 ? "RUNNING" : "STOPPED";

        return TradingStatusResponse.builder()
                .status(globalStatus)
                .openPositions(openPositionCount)
                .activeOrders(activeOrderCount)
                .totalPnl(totalPnl)
                .startedAt(null) // 다중 세션에서는 개별 세션의 startedAt 참조
                .exchangeHealth(exchangeHealth)
                .runningSessions((int) runningCount)
                .totalSessions((int) totalCount)
                .build();
    }

    /**
     * 현재 매매 활성 여부 -- RUNNING 세션이 하나라도 있으면 true
     */
    public boolean isTradingActive() {
        return sessionRepository.countByStatus("RUNNING") > 0;
    }

    // -- 스케줄: RUNNING 세션 순회하며 전략 실행 (60초 간격) -------

    @Scheduled(fixedDelay = 60_000, initialDelay = 45_000)
    public void executeStrategies() {
        List<LiveTradingSessionEntity> runningSessions =
                sessionRepository.findByStatus("RUNNING");

        if (runningSessions.isEmpty()) {
            return;
        }

        // 틱 캔들 캐시 (2026-09-08) — 여러 세션이 같은 (코인, 타임프레임) 을 볼 때 조회를 한 번으로
        // 줄인다. PAPER 에만 있던 것을 세 엔진 공용으로 올렸다(TickCandleCache javadoc 참조).
        TickCandleCache.begin();
        try {
            for (LiveTradingSessionEntity session : runningSessions) {
                try {
                    evaluateAndExecuteSession(session);
                } catch (Exception e) {
                    log.error("세션 전략 실행 오류 (sessionId={}, {}): {}",
                            session.getId(), session.getStrategyType(), e.getMessage(), e);
                }
            }
        } finally {
            TickCandleCache.end();
        }
    }

    // -- 내부: 세션별 전략 평가 및 주문 실행 ----------------------

    private void evaluateAndExecuteSession(LiveTradingSessionEntity session) {
        Long sessionId = session.getId();
        // DB에서 최신 상태 재확인 — stopSession()/emergencyStop() 동시 호출 race condition 방지
        // (session 재할당 금지: lambda 참조에서 effectively-final 위반 방지)
        boolean stillRunning = sessionRepository.findById(sessionId)
                .map(s -> "RUNNING".equals(s.getStatus()))
                .orElse(false);
        if (!stillRunning) {
            log.debug("세션 상태 변경 감지 — 평가 스킵 (sessionId={})", sessionId);
            return;
        }

        // ── MDD 피크 자본 갱신 ────────────────────────────────
        // 직접 save()는 stale 엔티티(스케줄 tick 시작 시점 스냅샷) 저장이라 @Version 충돌 시
        // 이 tick의 세션 평가 전체가 예외로 스킵될 수 있었다 — balanceUpdater 경유로 낙관적 락
        // 재시도 보장 (DynamicTradingService.updateMddPeak과 동일 원칙, 2026-07-02 감사 D-5).
        BigDecimal currentTotal = session.getTotalAssetKrw();
        if (session.getMddPeakCapital() == null
                || currentTotal.compareTo(session.getMddPeakCapital()) > 0) {
            balanceUpdater.apply(sessionId, s -> {
                if (s.getMddPeakCapital() == null
                        || s.getTotalAssetKrw().compareTo(s.getMddPeakCapital()) > 0) {
                    s.setMddPeakCapital(s.getTotalAssetKrw());
                }
            });
        }

        // ── 서킷 브레이커 체크 ────────────────────────────────
        CircuitBreakerResult cbResult = riskManagementService.checkCircuitBreaker(session);
        if (cbResult.isTriggered()) {
            log.error("서킷 브레이커 발동 (sessionId={}): {}", sessionId, cbResult.getReason());
            // 🔴 2026-10-14 (선행 조건 5-b): 종전에는 틱 시작에 읽어 둔 엔티티에 발동 기록을 쓰고 save 한 뒤 비상 정지를
            //    불렀다. 그 사이 같은 행에 쓰기가 있으면 save 가 낙관적 잠금으로 실패해 **발동 기록도 비상 정지도 없이**
            //    틱이 끝났다(실측). 발동 기록을 비상 정지의 상태 전환과 같은 재조회·재시도 갱신 하나로 쓴다.
            String reason = cbResult.getReason();
            Instant trippedAt = Instant.now();
            emergencyStopSession(sessionId, s -> {
                s.setCircuitBreakerTriggeredAt(trippedAt);
                s.setCircuitBreakerReason(reason);
                // 누적 횟수 — 발동 시각은 덮어써지므로 반복 여부는 이 카운터로만 남는다
                // (kill criteria CB_REPEAT 판정, docs/KILL_CRITERIA.md §4.A)
                s.setCircuitBreakerTripCount(s.getCircuitBreakerTripCount() + 1);
            });
            return;
        }

        String coinPair = session.getCoinPair();
        String timeframe = session.getTimeframe();
        String strategyType = session.getStrategyType();

        // 🔴 (2026-10-15 리뷰 7회차) 최신 완료 봉이 없거나 결측이 많으면 빈 목록 — 아래 절대 하한에서 이 회차를 건너뛴다.
        //    낡은 캐시의 종가로 청산·진입을 판정하지 않는다(CandleFreshnessGuard).
        List<Candle> candles = freshCandles(coinPair, timeframe, fetchRecentCandles(coinPair, timeframe));

        // 🔴 절대 하한 — 현재가조차 못 잡으면 청산 판정도 불가하므로 사이클을 통째로 건너뛴다.
        //    이 아래의 "전략 요구량 미달"과는 **다른 층위**다. 아래를 참조할 것.
        if (candles.size() < 10) {
            log.warn("캔들 부족: {} {} {}건 (sessionId={})",
                    coinPair, timeframe, candles.size(), sessionId);
            // 🔴 (2026-10-15 리뷰 7회차) 건너뛰는 것은 캔들이 필요한 판정(전략·진입·캔들 종가 기반 청산)뿐이다. 시간 초과 청산과
            //    유효한 실시간 현재가가 있을 때의 손절·익절은 여기서 계속한다 — 캔들 공백이 청산 누락으로 돌아오지 않게.
            //    주문 추적·정리는 별도 스케줄러라 이 회차와 무관하다.
            exitsWithoutCandles(session, coinPair);
            return;
        }

        // ⚠️ 2026-09-22 (Wave 4-N): 전략이 선언한 최소 캔들 수를 여기서 **읽어만 두고**,
        //    미달이면 아래에서 **전략 평가만** 건너뛴다. 사이클을 return 하지 않는다.
        //
        // 종전에는 기준이 하드코딩 10 뿐이었다. 10 은 어떤 전략의 요구량도 아니다 —
        // HEIKIN_ASHI_STOCH 205 · COMPOSITE_PULLBACK_MTF 201 · GRID 100.
        // 그래서 10~204 구간에서는 평가에 들어가고 전략 내부 가드가 "데이터 부족" HOLD 를
        // 돌려줬다. 신호는 틀리지 않지만 **장기 지표가 조용히 비활성된 채로 도는 것을
        // 아무도 모른다** — 세션은 정상 RUNNING 으로 보이고 남는 건 HOLD 사유뿐이다.
        //
        // 🔴 엔진 패리티 위반이었다. BacktestEngine:92 와 DynamicTradingService:844 는
        //    진작부터 getMinimumCandleCount() 를 쓴다(동적 경로는 2026-08-31 에 같은
        //    하드코딩 15 를 걷어냈다). **고정코인 LIVE/PAPER 경로만 기준이 달랐다.**
        //
        // 🔴 그런데 동적 경로처럼 `continue`(= 여기선 return) 로 막으면 안 된다.
        //    이 메서드는 캔들 가드 **뒤에서** 보유 포지션의 손절·익절·시간청산을 처리한다.
        //    문턱만 205 로 올리면 캔들이 모자란 동안 **열린 포지션이 방치된다** —
        //    지금까지 정상 처리되던 10~204 구간이 통째로 사각지대가 된다.
        //    동적 세션은 진입 후보를 훑는 루프라 그 구간에 포지션이 거의 없어 문제가 없었다.
        //    **같은 수정을 그대로 옮기면 안 되는 이유다.**
        int minCandles = TradingConstants.minimumCandlesFor(strategyType);
        boolean candlesShortOfStrategy = candles.size() < minCandles;
        if (candlesShortOfStrategy) {
            log.warn("전략 요구 캔들 미달 — 신호 평가만 건너뜀 (청산 로직은 계속): "
                            + "{} {} {}건 < {}건 필요 ({}, sessionId={})",
                    coinPair, timeframe, candles.size(), minCandles, strategyType, sessionId);
        }

        // 전략 평가 전 시장 레짐 선감지 — params 주입에 사용
        // (이전엔 evaluate 후 감지되었으나 ADX 필터 우회 등 평가-전 결정에 사용하기 위해 선행)
        //
        // detectRaw() 사용 이유: detect()는 stateful hysteresis(holdCount)를 쓰는데,
        // 매 평가마다 detector를 새로 만들면 holdCount가 항상 0으로 리셋되어 신규 레짐이
        // HYSTERESIS_CANDLES(3)에 도달하지 못하고 기본 previousRegime(RANGE)만 반환된다.
        // 즉 실제 시장이 TREND/VOLATILITY여도 항상 RANGE로 오판되던 버그가 있었다.
        // 선감지는 순간 레짐만 필요하므로 hysteresis 없는 detectRaw()로 실제 값을 사용한다.
        // (hysteresis가 필요한 전략은 내부에 persistent detector를 보유 — 영향 없음)
        MarketRegime preEvalRegime = null;
        if (candles.size() >= MarketRegimeDetector.MIN_CANDLE_COUNT) {
            try {
                preEvalRegime = new MarketRegimeDetector().detectRaw(candles);
            } catch (Exception e) {
                log.warn("레짐 선감지 실패 (sessionId={}): {}", sessionId, e.getMessage());
            }
        }

        // 전략 신호 평가
        Map<String, Object> params = new java.util.HashMap<>(
                session.getStrategyParams() != null ? session.getStrategyParams() : Collections.emptyMap());
        params.put("coinPair", coinPair);
        // 타임프레임도 전략에 알린다 (2026-09-08) — COMPOSITE 계열이 레짐별 가중치를
        // 조회할 때 이 값으로 키를 좁힌다. 같은 전략·코인·레짐이라도 H1/M15 성적은
        // 부호가 반대인 경우가 있어, 합치면 가중치가 서로 상쇄된다.
        params.put("timeframe", session.getTimeframe());
        if (session.getStartedAt() != null) {
            params.put("sessionStartedAt", session.getStartedAt().toEpochMilli());
        }
        // RANGE 레짐에서 ADX 임계 완화 금지:
        // 이전에 adxThreshold=15.0 완화 코드가 있었으나 추세 추종 전략이 횡보장에서
        // 더 많은 신호를 발생시켜 손실을 키우는 원인이 됨 (30일 분석 2026-06-30 제거).
        // ORDERBOOK_IMBALANCE 전략: REST API로 실시간 호가창 주입 (캔들 근사 대신 실값 사용)
        if ("ORDERBOOK_IMBALANCE".equals(strategyType) && upbitRestClient != null) {
            try {
                List<Map<String, Object>> orderbook = upbitRestClient.getOrderbook(coinPair);
                if (!orderbook.isEmpty()) {
                    Map<String, Object> ob = orderbook.get(0);
                    params.put("bidVolume", ob.get("total_bid_size"));
                    params.put("askVolume", ob.get("total_ask_size"));
                }
            } catch (Exception e) {
                log.warn("호가창 조회 실패, 캔들 근사 방식으로 대체 (sessionId={}): {}", sessionId, e.getMessage());
            }
        }
        BigDecimal currentPrice = candles.get(candles.size() - 1).getClose();

        // BLACK_SWAN_GUARD — 매 tick 최신 캔들로 평가(닫힌 캔들 게이팅과 무관, 안전장치는 즉시 반응해야 함).
        BlackSwanGuard.Result blackSwanGuard = BlackSwanGuard.check(candles);

        // BTC_MARKET_GUARD — BTC 1시간 급락 시 코인 무관 전체 신규 진입 차단(2026-07-02 codex 분석 §6).
        // BTC 세션은 candles 재사용, 그 외 코인은 별도 조회(같은 timeframe, DB 캐시 조회라 저비용).
        // 🔴 2026-10-15 리뷰 8회차: BTC 캔들이 없거나 낡으면 "미발동" 이 아니라 판정 불가 — 매수를 막는다(DYNAMIC 과 같다).
        BtcMarketGuard.Result btcMarketGuard = btcMarketGate(coinPair, timeframe, candles);

        // 시장 레짐 — evaluate 전에 이미 감지됨 (preEvalRegime). 재감지 불필요.
        final String regimeName = preEvalRegime != null ? preEvalRegime.name() : null;

        // ── 닫힌 캔들 게이팅 ──────────────────────────────────────────────────
        // 60초 스케줄이 같은 미완성 캔들을 반복 평가하지 않도록, 새 닫힌 캔들이 생긴 경우에만
        // 전략 신호를 평가한다(H1=1시간 1회, M15=15분 1회). 손절/익절·서킷브레이커 감시는
        // 이 게이트와 무관하게 매 tick(60초) 그대로 수행된다.
        long periodMin = TimeframeUtils.toMinutes(timeframe);
        Instant lastCandleTime = candles.get(candles.size() - 1).getTime();
        // v1.152 D: 닫힌 봉 판정은 공통 시계(EntryClock — 운영 기본 시스템 UTC, 회차 마감 E 와 같은 시계)로 본다.
        boolean lastCandleClosed = !lastCandleTime.plus(periodMin, ChronoUnit.MINUTES).isAfter(entryClock != null ? entryClock.now() : Instant.now());
        // 마지막 캔들이 아직 형성 중이면 직전(닫힌) 캔들 기준으로 평가한다 — 백테스트와 동일 의미.
        List<Candle> evalCandles = (lastCandleClosed || candles.size() < 2)
                ? candles : candles.subList(0, candles.size() - 1);
        Instant closedCandleTime = evalCandles.get(evalCandles.size() - 1).getTime();
        Instant prevEvaluated = lastEvaluatedClosedCandle.get(sessionId);
        boolean newClosedCandle = prevEvaluated == null || closedCandleTime.isAfter(prevEvaluated);

        StrategySignal signal;
        StrategyLogEntity savedSignalLog = null;
        if (candlesShortOfStrategy) {
            // 전략 요구 캔들 미달 (Wave 4-N) — 신호 평가만 건너뛴다.
            // 🔴 사이클을 return 하지 않는 것이 요점이다. 아래의 손절·익절·시간청산이
            //    그대로 돌아야 한다 — 캔들이 모자라다고 열린 포지션을 방치할 수는 없다.
            // 종전에는 이 구간에서 평가에 들어간 뒤 전략 내부 가드가 HOLD 를 돌려줬다.
            // 결과는 같지만 **이유가 밖에서 보이지 않았다** — 이제 사유가 신호에 남는다.
            signal = StrategySignal.hold(String.format(
                    "전략 요구 캔들 미달: %d < %d (%s)", candles.size(), minCandles, strategyType));
        } else if (!newClosedCandle) {
            // 이미 평가한 닫힌 캔들 — 전략 신호 평가 스킵 (손절/익절 감시는 아래에서 계속).
            log.debug("닫힌 캔들 미갱신 — 전략 평가 스킵 (sessionId={}, closedCandle={})",
                    sessionId, closedCandleTime);
            signal = StrategySignal.hold("닫힌 캔들 미갱신 — 전략 평가 스킵");
        } else if (!evaluationDecision(session,coinPair,closedCandleTime).permits()) {
            signal = StrategySignal.hold("Evaluation attempt blocked — strategy skipped; protection continues");
        } else {
            lastEvaluatedClosedCandle.put(sessionId, closedCandleTime);
            com.cryptoautotrader.strategy.Strategy strategyInstance =
                    StrategyRegistry.hasFactory(strategyType)
                            ? sessionStatefulStrategies.computeIfAbsent(sessionId,
                                    id -> StrategyRegistry.createNew(strategyType))
                            : StrategyRegistry.get(strategyType);
            signal = strategyInstance.evaluate(evalCandles, params);
            log.debug("세션 전략 신호 (sessionId={}): {} {} -> {} ({})",
                    sessionId, strategyType, coinPair, signal.getAction(), signal.getReason());

            // EMA200 레짐 필터: BUY 신호를 EMA200 위에서만 허용 (DOGE 예외는 2026-07-15 제거 — 세션 189 반증).
            // 백테스트(BacktestEngine)와 동일 로직을 Ema200RegimeGate 단일 진실 소스로 통합 (P1-B).
            // 평균회귀 계열(isExempt)은 EMA200 아래 과매도 진입이 전제라 게이트를 건너뛴다.
            boolean ema200Pass = Ema200RegimeGate.isExempt(strategyType)
                    || Ema200RegimeGate.allowsBuy(evalCandles, coinPair);
            if (signal.getAction() == StrategySignal.Action.BUY && !ema200Pass) {
                log.debug("EMA200 레짐 필터 — BUY 차단 (sessionId={}, {})", sessionId, coinPair);
                signal = StrategySignal.hold("EMA200 레짐 필터 — 현재가 EMA200 이하");
            }

            // RANGE 레짐 게이트: 추세 추종 전략의 신규 BUY 진입 차단 (SELL은 기존 포지션 청산이므로 허용).
            // 근거: 30일 신호품질 분석 2026-06-30 — RANGE 레짐 실전 승률 18.8%, -10,981원 손실.
            if (preEvalRegime == MarketRegime.RANGE
                    && signal.getAction() == StrategySignal.Action.BUY
                    && RangeRegimeGate.isBlocked(strategyType)) {
                log.debug("RANGE 레짐 게이트 — BUY 차단 (sessionId={}, {}, {})", sessionId, strategyType, coinPair);
                signal = StrategySignal.hold("RANGE 레짐 — 추세 추종 전략 횡보장 신규 진입 차단");
            }

            // BLACK_SWAN_GUARD: 코인별 서킷 브레이커 — 1시간 내 -5% 급락 또는 거래량 5배 급증 시
            // 신규 진입 차단 (2026-04-30 로드맵 ⭐⭐⭐, 2026-07-02 구현). 코인 단위 게이트이며
            // 청산(SELL)에는 영향 없음 — 보유 포지션은 SL/TP가 항상 별도로 방어한다(아래 SL 강화 참조).
            if (signal.getAction() == StrategySignal.Action.BUY && blackSwanGuard.triggered()) {
                log.warn("BLACK_SWAN_GUARD 발동 — BUY 차단 (sessionId={}, {}): {}",
                        sessionId, coinPair, blackSwanGuard.reason());
                signal = StrategySignal.hold("BLACK_SWAN_GUARD 발동 — " + blackSwanGuard.reason());
            }

            // BTC_MARKET_GUARD: BTC 1시간 -1.5% 이상 급락 시 코인 무관 전체 신규 진입 차단.
            // 업비트 KRW 마켓은 BTC와 알트 상관관계가 높아 BTC 급락이 알트 동반 급락으로
            // 이어지는 경우가 많다 (2026-07-02 codex 분석 §6). 청산(SELL)에는 영향 없음.
            if (signal.getAction() == StrategySignal.Action.BUY && btcMarketGuard.blocksEntry()) {
                String what = btcMarketGuard.unknown() ? "판정 불가" : "발동";
                log.warn("BTC_MARKET_GUARD {} — BUY 차단 (sessionId={}, {}): {}",
                        what, sessionId, coinPair, btcMarketGuard.reason());
                signal = StrategySignal.hold("BTC_MARKET_GUARD " + what + " — " + btcMarketGuard.reason());
            }

            // 전략 로그 DB 저장 (신호 품질 + 레짐 + 지표 스냅샷)
            try {
                // BUY/SELL 신호의 confidence: strength(0~100) → 0.0~1.0
                BigDecimal conf = (signal.getAction() != StrategySignal.Action.HOLD)
                        ? signal.getStrength().divide(BigDecimal.valueOf(100), 4, RoundingMode.HALF_UP)
                        : null;
                StrategyLogEntity logEntity = StrategyLogEntity.builder()
                        .rulesetHash(rulesetRegistry.hashFor(session))
                        .strategyName(strategyType)
                        .coinPair(coinPair)
                        .timeframe(session.getTimeframe())
                        .signal(signal.getAction().name())
                        .reason(signal.getReason())
                        .marketRegime(regimeName)
                        .sessionType("LIVE")
                        .sessionId(sessionId)
                        .signalPrice(currentPrice)
                        .confidenceScore(conf)
                        .indicatorsJson(buildIndicatorsJson(evalCandles, closedCandleTime, lastCandleClosed, ema200Pass))
                        .build();
                savedSignalLog = strategyLogRepository.save(logEntity);
            } catch (Exception e) {
                log.warn("전략 로그 저장 실패: {}", e.getMessage());
            }
        }

        Optional<PositionEntity> openPos = positionRepository
                .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "OPEN");

        // ── 익절/손절 체크 (전략 신호보다 우선) ──────────────────
        if (openPos.isPresent()) {
            PositionEntity pos = openPos.get();
            BigDecimal pnlPct = currentPrice.subtract(pos.getAvgPrice())
                    .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                    .multiply(BigDecimal.valueOf(100));
            BigDecimal rawStopLoss = session.getStopLossPct() != null
                    ? session.getStopLossPct() : exitConfig().getStopLossPct();

            // BLACK_SWAN_GUARD — 발동 시 알림만 보내고 **SL은 건드리지 않는다**.
            //
            // 2026-08-06 개편(동적 세션 2026-07-31 개편을 LIVE에도 이식): 이전에는 발동 시
            // 현재가 기준 1×ATR로 SL을 단방향 조임(ratchet)했다. 이는 방향이 정반대인 구조적
            // 오류다 — 변동성이 폭증할 때 SL을 **좁히면** 정상 등락에 확실히 걸린다. 동적 세션
            // 실측 피해: pos 2368(KAITO, 조임 후 SL -3.54%)과 2375(EDGE, -2.96%)가 둘 다
            // 강제청산됐고 KAITO는 4시간 뒤 **+1.23%**로 회복했다 — 조임이 없었다면 이익이었을
            // 포지션을 조임이 손실로 확정시켰다. 실계좌인 LIVE에 이 경로가 더 오래 남아 있었다.
            //
            // 블랙스완 방어는 신규 진입 차단(위 BUY 게이트)이 담당하며 그쪽은 실제로 유효하다.
            // 보유 포지션의 방어는 진입 시점에 확정된 SL이 그대로 담당한다.
            if (blackSwanGuard.triggered()) {
                log.warn("BLACK_SWAN_GUARD 발동 (sessionId={}, {}): {} — SL 유지 {} (조임 없음)",
                        sessionId, coinPair, blackSwanGuard.reason(), pos.getStopLossPrice());
            }

            // 익절 체크: 저장된 takeProfitPrice 도달 시 청산
            if (pos.getTakeProfitPrice() != null
                    && currentPrice.compareTo(pos.getTakeProfitPrice()) >= 0) {
                log.info("익절 발동 (sessionId={}): {} 현재가={} 익절가={} 손익률={}%",
                        sessionId, coinPair, currentPrice, pos.getTakeProfitPrice(), pnlPct);
                executeSessionSell(session, pos, currentPrice,
                        "익절 발동 — 현재가 " + currentPrice + " ≥ 익절가 " + pos.getTakeProfitPrice(),
                        ExitReason.TAKE_PROFIT);
                return;
            }

            // 시간 초과 청산 (time stop, 2026-08-06 DYNAMIC과 통합) — SL/TP는 가격 기반이라
            // 저변동 종목에서는 영원히 도달하지 않는다. 세션 194 BTC 136시간 고착이 이 갭의
            // 실측 사례다. 기본값 0(비활성)이라 명시적으로 켠 세션에만 영향을 준다.
            if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
                long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
                log.warn("시간 초과 청산 (sessionId={}): {} 보유 {}h ≥ {}h pnl={}%",
                        sessionId, coinPair, heldHours, session.getMaxHoldHours(), pnlPct);
                // 🔴 알림은 **청산에 성공한 뒤에만** 보낸다 (2026-10-07) — 순서를 뒤집으면 청산
                //    실패 시 매 틱 알림만 나간다. LIVE 201 이 그 구조로 4일간 5,800건을 보냈다.
                if (executeSessionSell(session, pos, currentPrice, String.format(
                        "시간 초과 청산 — 보유 %d시간 ≥ %d시간 (pnl %s%%)",
                        heldHours, session.getMaxHoldHours(), pnlPct.setScale(2, RoundingMode.HALF_UP)),
                        ExitReason.TIME_STOP)) {
                    telegramService.notifyTimeStop(coinPair, heldHours, session.getMaxHoldHours(),
                            pnlPct.doubleValue(), sessionId);
                }
                return;
            }

            // 낙폭 경고: 손절 한도의 50% 이상 손실이고 아직 손절 미도달 시 (30분 쿨다운)
            BigDecimal stopLossNeg = rawStopLoss.negate();
            BigDecimal warningThreshold = stopLossNeg.multiply(new BigDecimal("0.5"));
            if (pnlPct.compareTo(warningThreshold) <= 0 && pnlPct.compareTo(stopLossNeg) > 0) {
                Instant lastWarn = lastDrawdownWarning.get(sessionId);
                boolean cooldownPassed = lastWarn == null ||
                        Duration.between(lastWarn, Instant.now()).toMinutes() >= DRAWDOWN_WARNING_COOLDOWN_MIN;
                if (cooldownPassed) {
                    telegramService.notifyDrawdownWarning(
                            sessionId, coinPair, pnlPct.doubleValue(), rawStopLoss.doubleValue());
                    lastDrawdownWarning.put(sessionId, Instant.now());
                }
            }

            // 손절 체크: 저장된 stopLossPrice 우선, 없으면 세션 stopLossPct % 비교 (기존 포지션 하위 호환)
            boolean slTriggered = (pos.getStopLossPrice() != null)
                    ? currentPrice.compareTo(pos.getStopLossPrice()) <= 0
                    : pnlPct.compareTo(stopLossNeg) <= 0;
            if (slTriggered) {
                log.warn("손절 발동 (sessionId={}): {} 현재가={} 손익률={}% (손절가={}/한도={}%)",
                        sessionId, coinPair, currentPrice, pnlPct,
                        pos.getStopLossPrice() != null ? pos.getStopLossPrice() : "pct",
                        rawStopLoss);
                // 🔴 알림은 청산 성공 뒤에만 — 위 time stop 과 같은 이유다 (2026-10-07).
                if (executeSessionSell(session, pos, currentPrice,
                        "손절 발동 -- 손익률 " + pnlPct + "%", ExitReason.STOP_LOSS)) {
                    telegramService.notifyStopLoss(coinPair, pnlPct.doubleValue(), sessionId);
                }
                return;
            }
        }

        final StrategySignal finalSignal = signal;
        final StrategyLogEntity signalLogRef = savedSignalLog;
        try {
        switch (signal.getAction()) {
            case BUY -> {
                boolean hasClosingPos = positionRepository
                        .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "CLOSING").isPresent();
                if (openPos.isEmpty() && !hasClosingPos) {
                    String buyReason = String.format("전략 신호: %s -- %s", strategyType, finalSignal.getReason());
                    if (entryPriorityRounds.isActive()) {
                        // 🔴 등록 단계 (2026-10-14, 선행 조건 3-e): 여기서 사지 않는다. 같은 마감 캔들의 후보를 모아 마감 뒤
                        //    사전 등록 순서로 승인한다 — 평가가 빨리 끝난 세션이 슬롯을 먼저 갖지 않게.
                        final String regimeAtSignal = regimeName;
                        final List<Candle> candlesAtSignal = evalCandles;
                        final EntryPriorityRounds.RoundKey roundKey =
                                new EntryPriorityRounds.RoundKey(timeframe, candlesAtSignal.get(candlesAtSignal.size() - 1).getTime());
                        final Instant expiresAt = EntryPriorityRounds.expiry(roundKey);
                        String notQueued = entryPriorityRounds.submit(new EntryPriorityRounds.Candidate(
                                "LIVE", sessionId, coinPair, roundKey,
                                () -> approveQueuedEntry(sessionId, coinPair, buyReason, finalSignal,
                                        regimeAtSignal, candlesAtSignal, signalLogRef, expiresAt),
                                expired -> saveSignalQuality(signalLogRef, false, expired)),
                                judgeNow());   // 후보 접수 판단 시각 — 회차 마감과 같은 판단 시계(v1.155 §3)
                        if (notQueued != null) {
                            saveSignalQuality(signalLogRef, false, notQueued);
                        }
                        return;
                    }
                    RiskCheckResult riskResult = riskManagementService.checkRisk();
                    if (!riskResult.isApproved()) {
                        log.warn("리스크 한도 초과로 매수 차단 (sessionId={}): {}", sessionId, riskResult.getReason());
                        saveSignalQuality(signalLogRef, false, "리스크 한도: " + riskResult.getReason());
                        return;
                    }
                    executeSessionBuy(session, coinPair, currentPrice, buyReason, finalSignal, regimeName, evalCandles, null);
                    saveSignalQuality(signalLogRef, true, null);
                } else {
                    String reason;
                    if (openPos.isPresent()) {
                        // 신호 강도와 현재 포지션 손익률 비교 — 향후 피라미딩/교체 정책 데이터 수집용
                        PositionEntity heldPos = openPos.get();
                        BigDecimal newStrength = finalSignal.getStrength() != null
                                ? finalSignal.getStrength() : BigDecimal.ZERO;
                        BigDecimal heldPnlPct = (heldPos.getAvgPrice() != null
                                && heldPos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                                ? currentPrice.subtract(heldPos.getAvgPrice())
                                        .divide(heldPos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                                        .multiply(BigDecimal.valueOf(100))
                                        .setScale(2, RoundingMode.HALF_UP)
                                : BigDecimal.ZERO;
                        long heldMin = heldPos.getOpenedAt() != null
                                ? Duration.between(heldPos.getOpenedAt(), Instant.now()).toMinutes() : -1;
                        reason = String.format(
                                "이미 포지션 보유 중 (신규신호강도=%s, 보유포지션 pnl=%s%%, 보유시간=%d분)",
                                newStrength.toPlainString(), heldPnlPct.toPlainString(), heldMin);
                    } else {
                        reason = "포지션 청산 진행 중";
                    }
                    saveSignalQuality(signalLogRef, false, reason);
                }
            }
            case SELL -> {
                if (openPos.isPresent()) {
                    PositionEntity pos = openPos.get();
                    Instant openedAt = pos.getOpenedAt();
                    long heldMinutes = openedAt != null
                            ? Duration.between(openedAt, judgeNow()).toMinutes()   // B01 접점 ③ 최소 보유 시간 (v1.154 §5)
                            : Long.MAX_VALUE;
                    BigDecimal heldPnlPctSell = (pos.getAvgPrice() != null
                            && pos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                            ? currentPrice.subtract(pos.getAvgPrice())
                                    .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                                    .multiply(BigDecimal.valueOf(100))
                                    .setScale(3, RoundingMode.HALF_UP)
                            : BigDecimal.ZERO;
                    // 판정은 SignalExitGate 공용 (2026-09-08) — 그 전에는 같은 조건식이 네 벌이었다.
                    // 로그·기록 방식은 엔진마다 다르므로 그 부분만 여기 남긴다.
                    SignalExitGate.Decision sellGate = SignalExitGate.decide(
                            heldMinutes, heldPnlPctSell,
                            MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT, MIN_PNL_PCT_FOR_SIGNAL_EXIT,
                            LOSS_ESCAPE_THRESHOLD);
                    if (!sellGate.allowed()) {
                        log.info("SELL 신호 차단 (sessionId={}): {} {}", sessionId, coinPair, sellGate.reason());
                        saveSignalQuality(signalLogRef, false, sellGate.reason());
                    } else {
                        executeSessionSell(session, pos, currentPrice,
                                String.format("전략 신호: %s -- %s (pnl=%s%%)",
                                        strategyType, finalSignal.getReason(), heldPnlPctSell.toPlainString()),
                                ExitReason.STRATEGY_SIGNAL);
                        saveSignalQuality(signalLogRef, true, null);
                    }
                } else {
                    saveSignalQuality(signalLogRef, false, "청산할 포지션 없음");
                }
            }
            default -> { /* HOLD — 신호 품질 추적 불필요 */ }
        }
        } catch (RuntimeException e) {
            // BUY/SELL 처리 중 예외 — saveSignalQuality 미갱신으로 신호 로그가 초기 상태(blockedReason=null)로
            // 남아 "실행 0건" 가짜 통계 발생. 예외 사유를 명시적으로 기록한 뒤 상위로 재전파.
            if (signalLogRef != null && finalSignal.getAction() != StrategySignal.Action.HOLD) {
                String exMsg = e.getClass().getSimpleName()
                        + (e.getMessage() != null ? ": " + e.getMessage() : "");
                if (exMsg.length() > 480) exMsg = exMsg.substring(0, 480);
                saveSignalQuality(signalLogRef, false, "예외: " + exMsg);
            }
            throw e;
        }

        // 미실현 손익 업데이트
        updateSessionUnrealizedPnl(session, coinPair, currentPrice);
    }

    /**
     * 회차 승인 차례에 부른다 (2026-10-14) — 평가 때와 지금 사이에 바뀐 것을 다시 확인한 뒤 같은 매수 경로를 탄다.
     *
     * <p>🔴 2026-10-15: 승인은 평가보다 최대 마감 유예(5분)만큼 늦다. 즉시 진입이었다면 주문 직전에 봤을 것을 <b>승인 시점에 다시
     * 본다</b> — 정지 상태 · 보유 · 세션 서킷 브레이커 · 전역 위험 한도 · 최신 캔들의 블랙스완·BTC 급락 관문(이 엔진은 진행 중
     * 캔들로 매 틱 판정한다). 주문 금액은 승인 시점에 다시 읽은 가용 자금으로, 가격(수량·손절·익절 기준)은 승인 시점 현재가로
     * 계산한다 — 즉시 진입이 주문 직전 현재가를 쓰던 것과 같은 의미다. 공유 풀 한도·슬롯·손실 한도는 예약 경계가 본다.</p>
     *
     * @return 진입했으면 {@code null}, 아니면 사유
     */
    String approveQueuedEntry(Long sessionId, String coinPair, String reason,
                              StrategySignal signal, String marketRegime, List<Candle> evalCandles,
                              StrategyLogEntity signalLog) {
        return approveQueuedEntry(sessionId, coinPair, reason, signal, marketRegime, evalCandles, signalLog, null);
    }

    /** @param entryExpiresAt 승인 실행 만료(N15) — 계좌 잠금 안 예약 직전에 다시 본다. {@code null} 이면 보지 않는다. */
    String approveQueuedEntry(Long sessionId, String coinPair, String reason,
                              StrategySignal signal, String marketRegime, List<Candle> evalCandles,
                              StrategyLogEntity signalLog, Instant entryExpiresAt) {
        String result;
        LiveTradingSessionEntity session = sessionRepository.findById(sessionId).orElse(null);
        if (session == null || !"RUNNING".equals(session.getStatus())) {
            result = "승인 차례에 세션이 실행 중이 아니다";
        } else if (positionRepository.findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "OPEN").isPresent()
                || positionRepository.findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "CLOSING").isPresent()) {
            result = "승인 차례에 이미 포지션이 있다";
        } else {
            List<Candle> latest = freshCandles(coinPair, session.getTimeframe(), fetchRecentCandles(coinPair, session.getTimeframe()));
            result = approvalTimeGate(session, coinPair, latest);
            if (result == null) {
                BigDecimal priceNow = latest.get(latest.size() - 1).getClose();
                result = executeSessionBuy(session, coinPair, priceNow, reason, signal, marketRegime, evalCandles, entryExpiresAt);
            }
        }
        saveSignalQuality(signalLog, result == null, result);
        return result;
    }

    /** 승인 시점 관문 — 통과면 {@code null}. 서킷 브레이커가 걸렸으면 진입만 막는다(정지는 다음 틱의 평가가 한다). */
    private String approvalTimeGate(LiveTradingSessionEntity session, String coinPair, List<Candle> latest) {
        CircuitBreakerResult cb = riskManagementService.checkCircuitBreaker(session);
        if (cb.isTriggered()) {
            return "승인 차례에 서킷 브레이커 조건: " + cb.getReason();
        }
        RiskCheckResult riskResult = riskManagementService.checkRisk();
        if (!riskResult.isApproved()) {
            return "리스크 한도: " + riskResult.getReason();
        }
        if (latest.size() < 10) {
            return "승인 차례에 최신 캔들을 못 읽었다(" + latest.size() + "건)";
        }
        BlackSwanGuard.Result blackSwan = BlackSwanGuard.check(latest);
        if (blackSwan.triggered()) {
            return "승인 차례에 BLACK_SWAN_GUARD 발동 — " + blackSwan.reason();
        }
        BtcMarketGuard.Result btcGuard = btcMarketGate(coinPair, session.getTimeframe(), latest);
        if (btcGuard.blocksEntry()) {
            return "승인 차례에 BTC_MARKET_GUARD " + (btcGuard.unknown() ? "판정 불가" : "발동") + " — " + btcGuard.reason();
        }
        return null;
    }

    /** @return 주문 의도를 만들고 실행기에 넘겼으면 {@code null}, 아니면 사유 (2026-10-14 — 회차 승인이 결과를 알아야 한다) */
    private String executeSessionBuy(LiveTradingSessionEntity session,
                                    String coinPair, BigDecimal price, String reason,
                                    StrategySignal signal, String marketRegime,
                                    List<Candle> evalCandles, Instant entryExpiresAt) {
        // 사전 검증: 이미 이 세션에 활성 BUY 주문이 있으면 스킵 (orphan 포지션 방지)
        boolean hasPendingBuy = orderRepository.existsBySessionIdAndCoinPairAndSideAndStateIn(
                session.getId(), coinPair, "BUY", ACTIVE_ORDER_STATES);
        if (hasPendingBuy) {
            log.warn("매수 스킵: 세션({})에 이미 활성 BUY 주문이 있습니다 ({})", session.getId(), coinPair);
            return "이미 활성 매수 주문이 있다";
        }
        // 🔴 총괄 v1.191 §2: 연속 손실 줄에 확정 비용을 못 구한 청산이 걸리면 신규 매수만 막는다(즉시·회차 승인 공통 — 둘 다 여기를 지난다).
        //    서킷 브레이커 발동(비상 정지)이 아니며 보유·청산 경로는 건드리지 않는다.
        String costBlock = riskManagementService.costBasisEntryBlock(session);
        if (costBlock != null) {
            log.warn("매수 차단: 세션({}) {}", session.getId(), costBlock);
            return costBlock;
        }

        BigDecimal ratio = session.getInvestRatio() != null ? session.getInvestRatio() : exitConfig().getInvestRatio();
        BigDecimal baseAmount = session.getAvailableKrw().multiply(ratio);
        // 🔴 요청액은 예약 전에 둘째 자리 버림 — 이 금액으로 최소 주문·한도를 보고 예약한다 (리뷰 2026-10-31, {@link BalanceAmounts}).
        BigDecimal investAmount = BalanceAmounts.buyRequest(session.getMaxInvestment() != null
                ? baseAmount.min(session.getMaxInvestment())
                : baseAmount);
        if (investAmount.compareTo(BigDecimal.valueOf(5000)) < 0) {
            log.warn("매수 불가: 가용 자금 부족 ({}) sessionId={}",
                    session.getAvailableKrw(), session.getId());
            return "가용 자금 부족(최소 주문 5,000 미달)";
        }

        BigDecimal quantity = investAmount.divide(price, 8, RoundingMode.DOWN);
        if (quantity.compareTo(BigDecimal.ZERO) <= 0) {
            return "수량 0";
        }

        // 🔴 §8 한도 확인은 **예약 트랜잭션 안으로 옮겼다** (2026-10-12, V85).
        //
        //    종전에는 여기서 합계를 읽고 판단한 뒤, 포지션을 만들고 주문을 제출하고 **그다음에**
        //    차감했다. 읽기와 쓰기 사이에 직렬화가 없어 두 세션이 같은 합계를 읽고 둘 다 통과했다
        //    — 실측 **승인 2건 / 예약 합계 6,000 > 상한 5,000**(`ConcurrentEntryCapTest`).
        //
        //    🔴 거래소의 잔고 부족 거절을 안전장치로 쓸 수 없다. 계좌에 여유 자금이 있으면 로컬
        //    상한을 넘은 주문도 접수되고, 그 응답이 유실되면 초과분이 불명으로 남는다.
        //    그래서 한도 확인·자금 예약·슬롯·주문 의도를 계좌 잠금 아래 한 트랜잭션으로 묶는다.

        // SL/TP 계산 — ATR 기반 (2026-08-06, DYNAMIC과 ExitRuleCalculator 공유로 통합).
        // 이전에는 세션 stopLossPct 고정값만 썼다 — 07-31 DYNAMIC 개편이 LIVE엔 반쪽만
        // 적용된 상태였고, 세션 194 BTC가 136시간 물려 있던 원인 중 하나였다(SL 폭 자체는
        // 원인이 아니지만, 이제 두 서비스가 같은 함수를 쓰므로 앞으로의 개편은 자동으로
        // 양쪽에 적용된다).
        // 세션 strategy_params 의 slAtrMultiplier/tpRrMultiplier 오버라이드를 적용한다(손절폭 A/B).
        ExitRuleOverrides exitOverrides = ExitRuleOverrides.from(session.getStrategyParams());
        BigDecimal slPct = ExitRuleCalculator.resolveStopLossPct(
                session.getStopLossPct(), evalCandles, price, exitOverrides);
        BigDecimal atrStopLossPrice = price.multiply(BigDecimal.ONE.subtract(
                        slPct.divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP)))
                .setScale(8, RoundingMode.HALF_DOWN);

        // 전략 제안 SL은 존중하되 더 넓은 쪽을 채택한다 — 제안값이 ATR 기준보다 타이트하면
        // 휩쏘로 이어진다(DYNAMIC 07-31 개편과 동일한 근거).
        // exitOverrides 가 걸린 세션(손절폭 A/B)은 예외 — suggestedStopLoss 가 세션 오버라이드를
        // 모른 채 arm 과 무관하게 동일해서, min() 을 타면 오버라이드가 조용히 무효화된다(2026-08-24).
        BigDecimal stopLossPrice = (!exitOverrides.isPresent() && signal != null && signal.getSuggestedStopLoss() != null)
                ? signal.getSuggestedStopLoss().min(atrStopLossPrice)
                : atrStopLossPrice;

        BigDecimal takeProfitPrice = ExitRuleCalculator.resolveTakeProfitPrice(
                price, stopLossPrice, signal != null ? signal.getSuggestedTakeProfit() : null,
                exitOverrides);

        // 포지션 생성 (세션 연결)
        // size=0 으로 초기화: 주문 체결(FILLED) 후 handleBuyFill()에서 실제 체결 수량으로 갱신됨
        // 체결 전 size=0 이므로 updateSessionUnrealizedPnl()에서 totalAssetKrw가 가격에 따라 변동하지 않음
        String rulesetHash = rulesetRegistry.hashFor(session);
        PositionEntity pos = PositionEntity.builder()
                .rulesetHash(rulesetHash)
                .coinPair(coinPair)
                .side("BUY")
                .entryPrice(price)
                .avgPrice(price)
                .size(BigDecimal.ZERO)
                .investedKrw(investAmount)   // 차감된 KRW — 주문 엔티티 없이도 복원 가능하도록 저장
                .entryAllocationKrw(investAmount)   // 진입 배정액 — 포지션별 CAPITAL_LOSS 의 분모, 바뀌지 않는다 (V90)
                .status("OPEN")
                .sessionId(session.getId())
                .stopLossPrice(stopLossPrice)
                .takeProfitPrice(takeProfitPrice)
                .marketRegime(marketRegime)  // 진입 시점 시장 레짐
                .build();
        // 시장가 매수는 Upbit price 타입: quantity 필드에 KRW 금액(investAmount)을 전달해야 함
        OrderRequest order = new OrderRequest();
        order.setCoinPair(coinPair);
        order.setSide("BUY");
        order.setOrderType("MARKET");
        order.setQuantity(investAmount);
        order.setReason(reason);
        order.setSignalPrice(price);  // §14 drift 측정 기준가 — 신호 평가 시점 현재가
        order.setSessionId(session.getId());
        order.setSessionKind("LIVE");
        order.setEntryExpiresAt(entryExpiresAt);   // N15 — 잠금 안 예약 직전 만료 재검사

        // 🔴 **한도 확인 · 자금 예약 · 슬롯 · 주문 의도를 한 트랜잭션으로** (V85).
        //
        //    `reserveAndPrepareIntent` 가 계좌 잠금을 쥐고 한도를 보고 자금을 차감한다. 포지션은
        //    같은 트랜잭션에서 만들어 그 id 를 넘기므로 네 가지가 함께 커밋되거나 함께 롤백된다.
        //    거절은 `ReservationRejected` 로 올라와 트랜잭션을 되돌린다 — 오류가 아니므로 조용히
        //    끝낸다.
        //
        //    🔴 제출은 **커밋 이후**다. 미커밋 포지션을 @Async 스레드가 참조하는 종전 구조의
        //    위험이 사라진다 — 주문 의도도 이 트랜잭션에서 커밋되므로 참조할 것이 모두 확정이다.
        final PositionEntity posToCreate = pos;
        Long preparedOrderId;
        try {
            preparedOrderId = reservationTx.execute(st -> {
                PositionEntity saved = positionRepository.save(posToCreate);
                order.setPositionId(saved.getId());
                return orderExecutionEngine.reserveAndPrepareIntent(order);
            });
        } catch (OrderExecutionEngine.ReservationRejected rejected) {
            // 🔴 거절은 슬롯·의도와 함께 **롤백**됐다 — 차감 없는 size=0 포지션이 남지 않는다.
            log.warn("매수 예약이 거절돼 롤백했다 (sessionId={}, {}, 사유={}): {}",
                    session.getId(), coinPair, rejected.getCode(), rejected.getMessage());
            return "예약 거절(" + rejected.getCode() + "): " + rejected.getMessage();
        }
        if (preparedOrderId == null) {
            log.warn("[§8] 매수 차단: 한도를 넘어 예약하지 않았다 (sessionId={}, 매수금={})",
                    session.getId(), investAmount);
            return "예약하지 않았다";
        }

        try {
            orderExecutionEngine.submitPreparedOrder(preparedOrderId, order);
        } catch (RuntimeException dispatchFailed) {
            // 🔴 실행기가 작업을 받지 못했다(큐 포화 등). 이 의도를 claim 할 작업은 생기지 않으므로
            //    **지금 철회한다** — 시간이 지나기를 기다리지 않는다. 조건부라 경합이 있어도 안전하다.
            log.error("매수 의도를 실행기에 넘기지 못했다 — 철회한다 (orderId={}, sessionId={}): {}",
                    preparedOrderId, session.getId(), dispatchFailed.getMessage());
            orderExecutionEngine.withdrawUndispatchedIntent(preparedOrderId,
                    "실행기 디스패치 실패 — 제출하지 않았다: " + dispatchFailed.getClass().getSimpleName());
            return "실행기 디스패치 실패";
        }

        log.info("실전 매수 주문 (sessionId={}): {} {}개 @ {} 사유: {}",
                session.getId(), coinPair, quantity, price, reason);
        return null;
    }

    /**
     * @param exitReason 집계용 청산 사유 (V73). CLOSING 전환과 같은 UPDATE 로 기록되므로
     *                   비동기 매도가 확정되는 reconcile 시점까지 보존된다.
     */
    /**
     * 세션 포지션 청산. <b>CLOSING 전환에 성공했을 때만 {@code true}</b> 를 돌려준다 (2026-10-07).
     *
     * <p>🔴 종전에는 {@code void} 였고 호출부가 <b>청산 시도 전에</b> 텔레그램 알림을 보냈다.
     * 그래서 청산이 실패하면 <b>알림만 나가고 포지션은 남아</b> 다음 틱에 같은 분기를 다시 탔다 —
     * LIVE 201 KRW-DOGE 가 이 구조로 하루 1,442건을 4일간 보냈다
     * ({@link PositionStateTransition} 참조). 반환값을 보고 <b>실제로 청산된 경우에만</b> 알리도록
     * 호출부를 바꿨다. 근본 원인(트랜잭션 없는 전환)은 따로 고쳤고, 이것은 <b>다음에 다른 이유로
     * 청산이 실패해도 알림이 폭주하지 않게 하는 방어</b>다.</p>
     *
     * @return CLOSING 전환에 성공해 매도 주문을 제출했으면 {@code true}.
     *         수량 미감지·이미 CLOSING·매수 취소 정리 등으로 주문을 내지 않았으면 {@code false}.
     */
    private boolean executeSessionSell(LiveTradingSessionEntity session,
                                     PositionEntity pos, BigDecimal currentPrice,
                                     String reason, ExitReason exitReason) {
        // 매도 수량 검증 — position.size=null or 0 이면 매수 체결 미감지 상태
        if (pos.getSize() == null || pos.getSize().compareTo(BigDecimal.ZERO) <= 0) {
            // 매수 주문이 취소/실패됐는지 확인
            // 🔴 체결 없음이 **확인된** 매수만 (V87) — 확인되지 않은 CANCELLED 는 체결됐을 수 있다.
            Optional<OrderEntity> cancelledBuy = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                    .filter(OrderExecutionEngine::isConfirmedUnfilledBuy)
                    .findFirst();

            if (cancelledBuy.isPresent()) {
                // 매수 취소 확정 — 포지션 종료 + 차감됐던 KRW 복원
                // 원자적 CLOSE: reconcileOrphanBuyPositions()와 동시 실행 시 이중 KRW 복원 방지
                OrderEntity buyOrder = cancelledBuy.get();
                int closed = positionStateTransition.closeIfOpen(pos.getId(), Instant.now());
                if (closed == 0) {
                    log.debug("executeSessionSell: size=0 포지션 이미 정리됨, KRW 복원 스킵 (posId={})", pos.getId());
                    return false;
                }
                BigDecimal toRestore = restorableKrw(buyOrder, pos);
                if (toRestore != null) {
                    log.warn("매수 취소/실패 확인 — KRW 복원 (posId={}, sessionId={}, 복원금액={})",
                            pos.getId(), session.getId(), toRestore);
                    final BigDecimal restoreAmount = toRestore;
                    balanceUpdater.apply(session.getId(),
                            s -> s.setAvailableKrw(s.getAvailableKrw().add(restoreAmount)));
                }
                return false;
            }

            // 아직 주문 체결 대기 중 — 다음 틱 재시도
            log.warn("매도 건너뜀: position.size={} (sessionId={}, posId={}). 매수 체결 미감지 — 다음 틱에 재시도됩니다.",
                    pos.getSize(), session.getId(), pos.getId());
            return false;
        }

        // 원자적 CLOSING 전환 — status='OPEN'일 때만 전환하고, 아니면 매도 주문을 제출하지 않는다.
        //
        // 2026-08-18: 기존에는 setStatus("CLOSING") + save() 였다. 이 방식은 "이미 다른 경로가
        // 매도 중"인 상태를 감지하지 못해 같은 포지션에 시장가 매도를 두 번 낼 수 있다. 실제로
        // time stop 최초 발동 시 LIVE 198이 60초 간격으로 SELL 8724(FILLED)·8725(HTTP 400
        // insufficient_funds_ask)를 연달아 제출했다.
        //
        // DYNAMIC은 2026-07-02 감사(#2 시장가 이중 매도 race)에서 이미 markClosingIfOpen으로
        // 전환했는데 LIVE에는 이식되지 않았다 — 같은 계정을 공유하므로 LIVE의 중복 매도가
        // 다른 세션 포지션의 코인을 팔 수 있어 위험은 오히려 LIVE 쪽이 크다.
        // 주문 요청 — sessionId/positionId를 request에 미리 설정 (@Async 리턴값 의존 회피)
        OrderRequest order = new OrderRequest();
        order.setCoinPair(pos.getCoinPair());
        order.setSide("SELL");
        order.setOrderType("MARKET");
        order.setQuantity(pos.getSize());
        order.setReason(reason);
        order.setSignalPrice(currentPrice);  // §14 drift 측정 기준가 — 청산 트리거 시점 현재가
        order.setSessionId(session.getId());
        order.setSessionKind("LIVE");
        order.setPositionId(pos.getId());
        // 🔴 v1.158 결정 3: CLOSING 전환과 매도 의도를 한 트랜잭션으로 — 의도 생성 전 청산 확인이 주문 부재로 OPEN 되돌리는 경합 제거.
        if (!orderExecutionEngine.markClosingWithSellIntent(pos.getId(), Instant.now(), exitReason, order).marked()) {
            log.debug("매도 건너뜀: 이미 CLOSING/CLOSED (posId={}, sessionId={})",
                    pos.getId(), session.getId());
            return false;
        }

        // KRW 복원·손익 확정은 reconcileClosingPositions()에서 실제 체결가 기반으로 처리
        log.info("실전 매도 주문 제출 (sessionId={}): {} {}개 (CLOSING 상태, 체결 대기)",
                session.getId(), pos.getCoinPair(), pos.getSize());
        return true;
    }

    private void updateSessionUnrealizedPnl(LiveTradingSessionEntity session,
                                              String coinPair, BigDecimal currentPrice) {
        positionRepository.findBySessionKindAndSessionIdAndCoinPairAndStatus(
                "LIVE", session.getId(), coinPair, "OPEN").ifPresent(pos -> {
            BigDecimal unrealized = currentPrice.subtract(pos.getAvgPrice())
                    .multiply(pos.getSize());
            // 🔴 엔티티 저장이 아니라 한 열만 — 낡은 엔티티로 행 전체를 덮으면 그 사이 다른 경로가 커밋한 CLOSED·CLOSING 이 되돌아간다
            //    (재시작 시험 S18b 이중 매도, 2026-10-16). DYNAMIC 과 같다.
            positionRepository.updateUnrealizedPnlIfOpen(pos.getId(), unrealized);

            // 세션 총자산 업데이트 (size=0이면 매수 미체결 상태 — totalAssetKrw 갱신 보류)
            if (pos.getSize().compareTo(BigDecimal.ZERO) > 0) {
                final BigDecimal posValue = pos.getSize().multiply(currentPrice);
                // 낙관적 락 하에서 availableKrw 최신값을 기준으로 재계산
                balanceUpdater.apply(session.getId(),
                        s -> s.setTotalAssetKrw(s.getAvailableKrw().add(posValue)));
            }
        });
    }

    // -- 내부: 세션 포지션 청산 ----------------------------------

    private void closeSessionPositions(LiveTradingSessionEntity session, String reason) {
        List<PositionEntity> openPositions =
                positionRepository.findBySessionKindAndSessionIdAndStatus("LIVE", session.getId(), "OPEN");

        for (PositionEntity pos : openPositions) {
            try {
                // size=0 포지션: 매수 체결 미완료 상태 — 매수 주문의 상태로 가른다 (SELL 주문 불필요)
                if (pos.getSize().compareTo(BigDecimal.ZERO) <= 0) {
                    EmptyPositionOutcome outcome = settleEmptyPosition(pos, session.getId());
                    if (outcome == EmptyPositionOutcome.WAITING) {
                        // 🔴 열어 두고 **정리 대기로 등록한다** (V87). 늦은 체결이 오면 수량이 생기고, 정리
                        //    작업이 정지의 청산 정책으로 닫는다. 철회·체결 없는 취소가 확인되면 예약을 복원한다.
                        registerStopCleanup(pos, session.getId());
                        log.warn("정지 — 매수 확인 전인 size=0 포지션은 열어 두고 정리 대기로 둔다 "
                                + "(posId={}, sessionId={})", pos.getId(), session.getId());
                    }
                    continue;
                }
                // 원자적 CLOSING 전환 — executeSessionSell과 동일 이유(중복 매도 방지, 2026-08-18).
                // 정지/비상정지 경로가 tick의 매도와 겹칠 수 있다.
                // 운영자 개입 청산 — 청산가가 시장이 아니라 정지 시각으로 정해진다.
                OrderRequest sellOrder = new OrderRequest();
                sellOrder.setCoinPair(pos.getCoinPair());
                sellOrder.setSide("SELL");
                sellOrder.setOrderType("MARKET");
                sellOrder.setQuantity(pos.getSize());
                sellOrder.setReason(reason);
                sellOrder.setSessionId(session.getId());
                sellOrder.setSessionKind("LIVE");
                sellOrder.setPositionId(pos.getId());
                // 🔴 v1.158 결정 3: CLOSING 전환과 매도 의도를 한 트랜잭션으로 — 의도 생성 전 청산 확인이 주문 부재로 OPEN 되돌리는 경합 제거.
                if (!orderExecutionEngine.markClosingWithSellIntent(pos.getId(), Instant.now(),
                        ExitReason.FORCED_STOP, sellOrder).marked()) {
                    log.debug("세션 청산 건너뜀: 이미 CLOSING/CLOSED (posId={}, sessionId={})",
                            pos.getId(), session.getId());
                    continue;
                }

                // 🔴 정리 대기로 등록한다 (V87) — 이 매도가 실패해 OPEN 으로 되돌아가도 정리 작업이 다시 낸다.
                //    완료는 포지션이 CLOSED 로 확인될 때만이다.
                registerStopCleanup(pos, session.getId());

                log.info("세션 포지션 청산 주문: sessionId={} {} 수량={}",
                        session.getId(), pos.getCoinPair(), pos.getSize());
            } catch (Exception e) {
                log.error("세션 포지션 청산 실패 (sessionId={}, posId={}): {}",
                        session.getId(), pos.getId(), e.getMessage());
            }
        }
        // 🔴 닫히지 않은 포지션은 **모두** 정리 대기로 등록한다 — 위 처리가 끝난 **뒤에** 다시 읽는다 (2026-10-29, #5).
        //    매도가 진행 중인 CLOSING 포지션은 그 매도가 실패·취소돼 OPEN 으로 되돌아가면 정지된 세션에서 아무도 다시 팔지 않는다
        //    (2026-10-13). 종전에는 CLOSING 을 **위 처리 전에** 한 번 읽고, OPEN 은 CLOSING 전환에 성공한 것만 등록했다 —
        //    그 사이 WS 손절·평가 틱이 먼저 CLOSING 으로 바꾸면 전환이 0 을 받아 **등록 없이 건너뛰었다**
        //    (`StopVersusInFlightExitRaceTest` 재현: 정지 STOPPED · 포지션 CLOSING · 정리 대기 없음). 등록은 중복되지 않는다.
        //    위에서 예외로 건너뛴 OPEN 포지션도 여기서 등록돼 정리 작업이 다시 낸다. 등록만 하고 매도는 내지 않는다.
        //    🔴 두 상태를 **한 SQL** 로 읽는다 (리뷰 29차) — CLOSING·OPEN 을 따로 읽으면 그 사이 거절된 매도가 OPEN 으로 되돌아오고
        //    WS 가 다시 CLOSING 으로 바꾼 포지션을 둘 다 놓쳤다(`StopVersusInFlightExitRaceTest` 두 조회 사이 뒤집힘).
        positionRepository.findBySessionKindAndSessionIdAndStatusIn("LIVE", session.getId(), List.of("OPEN", "CLOSING"))
                .forEach(p -> registerStopCleanup(p, session.getId()));
    }

    /**
     * 미체결 매수 포지션의 KRW 복원 — <b>포지션 전환과 잔액 반영을 한 트랜잭션으로 묶는다</b>
     * (2026-10-07).
     *
     * <p>🔴 왜 한 트랜잭션이어야 하는가. 종전에는 {@code closeIfOpen}(바깥 트랜잭션에 참여)으로
     * 가드하고 복원은 {@code balanceUpdater}(REQUIRES_NEW)로 했다. 그러면 <b>복원만 독립 커밋되고
     * 바깥 트랜잭션이 롤백</b>될 수 있다 → 포지션은 {@code OPEN} 으로 되돌아오고, 다음 시도가 다시
     * 복원한다. <b>가드가 롤백에는 무력하다</b> — 같은 KRW 가 두 번 들어간다. DYNAMIC 세션 49 가
     * 그 유형으로 {@code available_krw} 10,000 → 174,752 까지 불어난 전례가 있다.</p>
     *
     * <p>그래서 전환과 잔액 반영을 <b>하나의 REQUIRES_NEW 트랜잭션</b>에 넣는다. 둘은 함께 커밋되거나
     * 함께 롤백되므로, 바깥이 롤백돼도 이 쌍은 깨지지 않고 재시도는 {@code closeIfOpen == 0} 으로
     * 건너뛴다. 세션 엔티티도 <b>그 트랜잭션 안에서 다시 읽는다</b>(분리 엔티티 저장 금지).</p>
     *
     * <p>🔴 이것은 <b>중복 복원</b>을 막는 것이고 <b>복원의 정당성</b>은 보장하지 않는다. 응답 불명
     * 경로에서 {@code FAILED} 는 "거래소가 거절했다" 는 뜻이 아니므로, 그 상태에서 복원하면 실제로는
     * 쓰인 자금을 되돌린다 — 그 문제는 불명 주문 상태 설계로만 해결된다
     * ({@code LIVE_RISK_IMPLEMENTATION_REVIEW.md}).</p>
     *
     * @return 이 호출이 전환에 성공해 복원을 수행했으면 {@code true}
     */
    private boolean restorePositionKrwAtomically(Long positionId, Long sessionId, BigDecimal restore) {
        return optimisticRetry.inNewTransaction(
                "미체결 매수 KRW 복원 pos#" + positionId, st -> {
                    if (positionStateTransition.closeIfOpen(positionId, Instant.now()) == 0) {
                        return Boolean.FALSE;
                    }
                    LiveTradingSessionEntity fresh = sessionRepository.findById(sessionId).orElseThrow(
                            () -> new IllegalStateException("세션을 찾을 수 없습니다: id=" + sessionId));
                    fresh.setAvailableKrw(fresh.getAvailableKrw().add(restore));
                    sessionRepository.save(fresh);
                    return Boolean.TRUE;
                });
    }

    /**
     * 🔴 <b>취소할 수 없는 상태는 건너뛴다</b> (2026-10-12, V84).
     *
     * <p>{@code INTENT_READY}·{@code SUBMITTING}·{@code UNKNOWN} 은 활성(자금·슬롯 점유)이지만
     * <b>거래소 주문번호가 없다</b> — 취소 요청을 보낼 대상이 없으므로 취소가 불가능하다.</p>
     *
     * <p>🔴 걸러내지 않으면 {@code cancelOrder} 가 "취소 불가 상태" 로 예외를 던지고, 그 예외는
     * {@code @Transactional} 안에서 났으므로 <b>정지 트랜잭션 전체가 rollback-only 로 표시된다.</b>
     * 아래 {@code catch} 가 예외를 삼켜도 커밋 시점에
     * {@code UnexpectedRollbackException} 이 나면서 <b>정지가 깨진다</b> — 시험
     * {@code ClaimAndUnknownTrackingTest} 가 실제로 이 경로를 잡았다.</p>
     *
     * <p>건너뛴 주문은 버려지지 않는다. 5초 폴러가 <b>식별자로 조회</b>해 해소하고, 그동안 세션은
     * 정리 미완료로 남는다.</p>
     */
    /**
     * 복원할 금액 — <b>실제로 차감한 값</b>만 되돌린다 (V85).
     *
     * <p>🔴 종전에는 {@code order.quantity}(요청 KRW)를 복원액으로 썼다. 그런데 그 값은 예약이
     * <b>실제로 일어났는지</b>를 말하지 않는다 — 한도 거절로 차감된 적이 없는 주문을 복원하면
     * <b>없던 돈이 생긴다.</b></p>
     *
     * <p>🔴 <b>과거 데이터를 재해석하지 않는다.</b> V84 이전 주문은 식별자가 없고 당시에는 제출
     * 경로가 항상 차감했으므로, 그 주문만 {@code quantity} 폴백을 쓴다. V84 이후 주문인데 예약액이
     * 비어 있으면 <b>차감된 적이 없다</b>는 뜻이므로 복원하지 않는다.</p>
     *
     * @return 복원할 금액, 복원해서는 안 되면 {@code null}
     */
    private BigDecimal restorableKrw(OrderEntity buyOrder, PositionEntity pos) {
        if (buyOrder != null) {
            if (buyOrder.getReservedKrw() != null) {
                return buyOrder.getReservedKrw();
            }
            if (buyOrder.getClientOrderId() != null) {
                log.warn("🔴 예약액이 없는 V84+ 주문이다 — 차감된 적이 없으므로 복원하지 않는다 "
                        + "(orderId={})", buyOrder.getId());
                return null;
            }
            if (buyOrder.getQuantity() != null) {
                return buyOrder.getQuantity();
            }
        }
        return pos != null ? pos.getInvestedKrw() : null;
    }

    /**
     * 정지 — 세션의 미종결 매수에 <b>취소를 요청한다</b> (2026-10-13).
     *
     * <p>🔴 {@code cancelOrder} 가 아니라 {@code requestCancel} 이다. {@code cancelOrder} 는 결과 불명에서
     * 예외를 던지고, 프록시를 지난 예외는 <b>정지 트랜잭션을 롤백 전용으로 만든다</b> — 아래에서 삼켜도
     * 커밋에서 정지 전체가 깨진다.</p>
     *
     * <p>🔴 응답을 잃은 주문({@code SUBMITTING}·{@code UNKNOWN})은 <b>식별자로</b> 취소를 요청한다.
     * {@code INTENT_READY} 는 나간 적이 없으므로 대상이 아니다(claim 이 정지를 보고 철회한다). 요청은
     * 확정이 아니다 — 확인되지 않은 주문은 활성으로 남아 폴러가 계속 조회·재요청한다.</p>
     */
    private void cancelSessionActiveOrders(Long sessionId) {
        List<OrderEntity> activeOrders = orderRepository
                .findBySessionIdAndStateIn(sessionId, ACTIVE_ORDER_STATES);
        for (OrderEntity order : activeOrders) {
            if (order.getSessionKind() != null && !"LIVE".equals(order.getSessionKind())) {
                continue;   // 세션 번호는 LIVE·DYNAMIC 이 따로 매긴다 — 다른 종류의 같은 번호를 건드리지 않는다
            }
            if (!"BUY".equalsIgnoreCase(order.getSide())) {
                // 🔴 매도는 취소하지 않는다 (2026-10-13 변경) — 위험 축소이고 정지의 청산 정책과 같은 방향이다.
                //    종전에는 진행 중 매도까지 취소해, CLOSING 포지션이 OPEN 으로 되돌아간 뒤 아무도 팔지 않았다.
                continue;
            }
            if (NON_CANCELLABLE_STATES.contains(order.getState()) && order.getClientOrderId() == null) {
                log.warn("🔴 취소할 수단이 없다 — 거래소 주문번호도 식별자도 없다. 사람이 확인해야 한다 "
                        + "(sessionId={}, orderId={}, state={})", sessionId, order.getId(), order.getState());
                continue;
            }
            OrderExecutionEngine.CancelOutcome outcome = orderExecutionEngine.requestCancel(order.getId());
            log.info("정지 — 주문 취소 요청: sessionId={} orderId={} state={} → {}",
                    sessionId, order.getId(), order.getState(), outcome);
        }
    }

    /** size=0 포지션 처리 결과 (V87). */
    private enum EmptyPositionOutcome {
        /** 매수가 진행 중이거나 확인 전이다 — 열어 둔다. */
        WAITING,
        /** 체결 없음이 확인된 매수의 예약을 복원하고 닫았다. */
        RESTORED,
        /** 복원할 차감이 없어 닫기만 했다. */
        CLOSED_ONLY,
        /** 다른 경로가 먼저 닫았다. */
        ALREADY_CLOSED
    }

    /**
     * size=0 포지션을 매수 주문의 상태로 가른다 — 정지와 정리 작업이 같은 규칙을 쓴다 (V87, DYNAMIC 과 같은 규칙).
     *
     * <ul>
     *   <li>진행 중·회계 대기·<b>확인되지 않은 취소</b> — 열어 둔다. 늦은 체결이 반영될 곳을 남긴다.</li>
     *   <li>체결 없음이 확인된 매수 — 닫기와 예약 복원을 한 트랜잭션으로, 닫기에 성공한 쪽만 복원한다.</li>
     *   <li>복원할 차감이 없다 — 닫기만 한다.</li>
     * </ul>
     */
    private EmptyPositionOutcome settleEmptyPosition(PositionEntity pos, Long sessionId) {
        List<OrderEntity> buys = orderRepository.findByPositionIdOrderByCreatedAtDesc(pos.getId())
                .stream().filter(o -> "BUY".equalsIgnoreCase(o.getSide())).toList();
        boolean waiting = buys.stream().anyMatch(o -> ACTIVE_ORDER_STATES.contains(o.getState())
                || "FILLED".equals(o.getState())
                || OrderExecutionEngine.isUnconfirmedCancelledBuy(o));
        if (waiting) {
            return EmptyPositionOutcome.WAITING;
        }
        OrderEntity unfilled = buys.stream()
                .filter(OrderExecutionEngine::isConfirmedUnfilledBuy).findFirst().orElse(null);
        BigDecimal restore = unfilled == null ? null : restorableKrw(unfilled, pos);
        if (restore != null) {
            boolean restored = restorePositionKrwAtomically(pos.getId(), sessionId, restore);
            log.warn("size=0 포지션 — 체결 없는 매수 예약 {} (posId={}, sessionId={}, 복원={})",
                    restored ? "복원·종료" : "이미 정리됨", pos.getId(), sessionId, restore);
            return restored ? EmptyPositionOutcome.RESTORED : EmptyPositionOutcome.ALREADY_CLOSED;
        }
        return positionStateTransition.closeIfOpen(pos.getId(), Instant.now()) == 1
                ? EmptyPositionOutcome.CLOSED_ONLY : EmptyPositionOutcome.ALREADY_CLOSED;
    }

    /**
     * 정리 대기 등록 — 🔴 <b>자기 트랜잭션에서 바로 커밋한다.</b> 정지의 바깥 트랜잭션에서 넣으면 그 행
     * 잠금을 정지가 끝날 때까지 쥔다. 같은 포지션을 등록하려는 체결 회계 트랜잭션은 세션 행을 쥔 채 그
     * 잠금을 기다리고, 정지의 안쪽 갱신(세션 상태)은 그 세션 행을 기다린다 — 같은 스레드의 바깥·안쪽
     * 사이에 걸린 대기라 DB 가 교착으로 잡지 못한다(§8 중첩 잠금 규칙).
     */
    private void registerStopCleanup(PositionEntity pos, Long sessionId) {
        positionCleanupRegistrar.register(pos.getId(), "LIVE", sessionId,
                com.cryptoautotrader.api.entity.PositionCleanupEntity.REASON_STOPPED_OPEN);
    }

    /**
     * 정지가 남긴 포지션의 <b>정리 작업</b> (V87, 10초 주기).
     *
     * <p>정지는 그 시점에 열린 포지션만 청산한다. 진행 중이던 매수가 정지 후에 체결되거나 정지 청산의
     * 매도가 실패해 OPEN 으로 되돌아가면 그 포지션을 맡는 곳이 없었다. 정리 대기에 오른 포지션을 이
     * 작업이 <b>정지의 청산 정책</b>(시장가 매도, 사유 FORCED_STOP)으로 닫는다.</p>
     *
     * <ul>
     *   <li>🔴 <b>중복 청산 제출을 막는다</b> — 이 포지션의 매도가 진행 중이면 내지 않고, OPEN → CLOSING
     *       조건부 전환에 성공한 쪽만 낸다.</li>
     *   <li>🔴 <b>완료는 포지션이 CLOSED 로 확인될 때만이다</b> — 매도를 제출했다는 사실로 완료 처리하지 않는다.</li>
     *   <li>세션이 다시 실행 중이면 손대지 않는다 — 전략이 관리한다. 다시 정지되면 이어서 맡는다.</li>
     * </ul>
     */
    @Scheduled(fixedDelay = 10_000)
    public void cleanupStoppedSessionPositions() {
        // 🔴 행마다 자기 트랜잭션이다 — 한 행의 저장소 예외가 묶음 트랜잭션을 롤백 전용으로 만들면, 그 회차의 다른 행의
        //    CLOSING 전환·매도 제출까지 롤백되고 같은 행이 매 회차 다시 막는다(한 행이 정리 전체를 멈춘다).
        List<com.cryptoautotrader.api.entity.PositionCleanupEntity> pending =
                positionCleanupRepository.findPending("LIVE");
        for (com.cryptoautotrader.api.entity.PositionCleanupEntity c : pending) {
            try {
                optimisticRetry.inNewTransaction("정지 정리 pos#" + c.getPositionId(), st -> {
                    cleanupOne(c);
                    return null;
                });
            } catch (Exception e) {
                log.error("정지 정리 실패 — 다음 회차에 다시 시도한다 (posId={}): {}",
                        c.getPositionId(), e.getMessage(), e);
            }
        }
    }

    private void cleanupOne(com.cryptoautotrader.api.entity.PositionCleanupEntity c) {
        Long posId = c.getPositionId();
        PositionEntity pos = positionRepository.findById(posId).orElse(null);
        if (pos == null || "CLOSED".equals(pos.getStatus())) {
            completeCleanup(c, "포지션 CLOSED 확인");
            return;
        }
        String status = sessionRepository.findById(c.getSessionId())
                .map(LiveTradingSessionEntity::getStatus).orElse("MISSING");
        if ("RUNNING".equals(status)) {
            positionCleanupRepository.note(posId, "세션 실행 중 — 전략이 관리한다");
            return;
        }
        if ("CLOSING".equals(pos.getStatus())) {
            positionCleanupRepository.note(posId, "청산 매도 체결 대기");
            return;
        }
        if (pos.getSize() == null || pos.getSize().compareTo(BigDecimal.ZERO) <= 0) {
            EmptyPositionOutcome outcome = settleEmptyPosition(pos, c.getSessionId());
            if (outcome == EmptyPositionOutcome.WAITING) {
                positionCleanupRepository.note(posId, "매수 확인 대기 — 진행 중·회계 대기·취소 미확인");
            } else {
                completeCleanup(c, "size=0 정리: " + outcome);
            }
            return;
        }
        // 🔴 체결됐지만 아직 포지션에 반영되지 않은 매도가 있으면 **다시 팔지 않는다.** 응답을 잃은 매도가 나중에
        //    체결로 확인되는 경우다(그동안 CLOSING 이 시간 초과로 OPEN 으로 되돌아갔을 수 있다). CLOSING 으로만
        //    돌려 청산 확정이 그 체결을 반영하게 한다.
        boolean unappliedFill = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .anyMatch(o -> "FILLED".equals(o.getState()) && autoApplicableSell(o));
        if (unappliedFill) {
            positionStateTransition.markClosingIfOpen(posId, Instant.now(), ExitReason.FORCED_STOP);
            positionCleanupRepository.note(posId, "체결된 매도 반영 대기 — 다시 팔지 않는다");
            return;
        }
        boolean sellInFlight = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .anyMatch(o -> "SELL".equalsIgnoreCase(o.getSide()) && ACTIVE_ORDER_STATES.contains(o.getState()));
        if (sellInFlight) {
            positionCleanupRepository.note(posId, "매도 진행 중 — 다시 내지 않는다");
            return;
        }
        // 🔴 다시 내는 것은 앞선 매도가 **체결 없이 끝났다는 근거**가 있을 때만이다 (2026-10-13). 근거 없는 FAILED·
        //    확인 없는 CANCELLED 는 나갔다가 체결됐을 수 있다 — 다시 팔면 이중 매도다. 사람이 확인할 때까지 대기한다.
        OrderEntity unproven = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .filter(o -> "SELL".equalsIgnoreCase(o.getSide()) && OrderExecutionEngine.isTerminalWithoutNoFillProof(o))
                .findFirst().orElse(null);
        if (unproven != null) {
            needsHuman(c, "앞선 매도(orderId=" + unproven.getId() + ", " + unproven.getState()
                    + ")가 체결 없이 끝났다는 근거가 없다 — 다시 내지 않는다. 사람 확인 필요");
            return;
        }
        // 🔴 거래소가 매도를 명시적으로 거절한 것이 상한만큼 쌓이면 다시 내지 않는다 (2026-10-14) — 잔고 부족·최소 금액 미달
        //    같은 거절은 같은 요청을 다시 내도 반복된다. 사람이 원인을 확인할 때까지 대기로 둔다.
        long rejected = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .filter(o -> "SELL".equalsIgnoreCase(o.getSide())
                        && OrderExecutionEngine.EXCHANGE_REJECTED.equals(o.getFailureCode()))
                .count();
        if (rejected >= CLEANUP_MAX_REJECTED_SELLS) {
            needsHuman(c, "매도가 거래소에서 " + rejected + "회 거절됐다 — 다시 내지 않는다. 사람 확인 필요");
            return;
        }
        // 🔴 직전 제출이 아직 주문으로 나타나지 않았으면 기다린다. 제출은 커밋 뒤 비동기라, 실행기 적체 중에는
        //    청산 확정이 "매도 주문 없음" 으로 CLOSING 을 OPEN 으로 되돌린 뒤에야 의도가 생길 수 있다. 그 사이에
        //    다시 내면 매도가 두 번 나간다. 유예가 지나도 나타나지 않으면(재시작으로 제출 전에 사라짐) 다시 낸다.
        if (c.getLastAttemptAt() != null
                && Duration.between(c.getLastAttemptAt(), Instant.now()).compareTo(CLEANUP_SUBMIT_GRACE) < 0) {
            boolean appeared = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                    .anyMatch(o -> "SELL".equalsIgnoreCase(o.getSide()) && o.getCreatedAt() != null
                            && !o.getCreatedAt().isBefore(c.getLastAttemptAt()));
            if (!appeared) {
                positionCleanupRepository.note(posId, "직전 제출이 아직 주문으로 나타나지 않았다 — 유예 중");
                return;
            }
        }
        OrderRequest sellOrder = new OrderRequest();
        sellOrder.setCoinPair(pos.getCoinPair());
        sellOrder.setSide("SELL");
        sellOrder.setOrderType("MARKET");
        sellOrder.setQuantity(pos.getSize());
        sellOrder.setReason("정지 후 정리 — 포지션 청산");
        sellOrder.setSessionId(c.getSessionId());
        sellOrder.setSessionKind("LIVE");
        sellOrder.setPositionId(posId);
        // 🔴 커밋 뒤에 낸다 — CLOSING 전환이 롤백되면 의도도 매도도 없다.
        // 🔴 v1.158 결정 3: CLOSING 전환과 매도 의도를 한 트랜잭션으로 — 의도 생성 전 청산 확인이 주문 부재로 OPEN 되돌리는 경합 제거.
        // 🔴 시도 시각은 의도 저장 **전에** 잡는다 — 의도가 CLOSING 과 같은 트랜잭션에서 생기므로, 위 "직전 제출이 주문으로 나타났나"
        //    대조(생성 시각 ≥ 시도 시각)가 이 시도의 의도를 자기 것으로 알아보게 한다(v1.158 결정 3).
        Instant attemptAt = Instant.now();
        if (!orderExecutionEngine.markClosingWithSellIntent(posId, attemptAt, ExitReason.FORCED_STOP, sellOrder).marked()) {
            positionCleanupRepository.note(posId, "다른 경로가 먼저 청산을 시작했다");
            return;
        }
        positionCleanupRepository.recordAttempt(posId, attemptAt, "정지 청산 매도 제출 (수량 " + pos.getSize() + ")");
        log.warn("정지 후 정리 — 청산 매도 제출 (posId={}, sessionId={}, 수량={}, 사유={})",
                posId, c.getSessionId(), pos.getSize(), c.getReason());
    }

    /** 정리 작업이 거래소 거절 뒤 매도를 다시 내는 상한 (2026-10-14). */
    private static final int CLEANUP_MAX_REJECTED_SELLS = 2;

    /** 정리 작업의 직전 제출이 주문으로 나타나기를 기다리는 시간 (V87). */
    private static final Duration CLEANUP_SUBMIT_GRACE = Duration.ofMinutes(2);

    /**
     * 사람 확인이 필요한 상태로 둔다 — 메모를 남기고, 이 상태에 **처음 들어갈 때만** 경보를 보낸다(매 회차 보내지 않는다).
     * 포지션과 정리 대기는 그대로 둔다(완료 아님).
     */
    private void needsHuman(com.cryptoautotrader.api.entity.PositionCleanupEntity c, String note) {
        positionCleanupRepository.note(c.getPositionId(), note);
        if (!note.equals(c.getLastNote())) {
            log.error("🔴 정지 후 정리가 사람 확인을 기다린다 (posId={}, sessionId={}): {}", c.getPositionId(), c.getSessionId(), note);
            try {
                telegramService.notifyCleanupNeedsHuman("LIVE", c.getSessionId(), c.getPositionId(), note);
            } catch (Exception e) {
                log.warn("정리 중단 경보 실패 (posId={}): {}", c.getPositionId(), e.getMessage());
            }
        }
    }

    private void completeCleanup(com.cryptoautotrader.api.entity.PositionCleanupEntity c, String note) {
        if (positionCleanupRepository.markDone(c.getPositionId(), Instant.now(), note) == 1) {
            long remaining = positionCleanupRepository.countPending("LIVE", c.getSessionId());
            long unresolved = orderRepository.countUnresolvedSubmissions("LIVE", c.getSessionId());
            log.info("정지 정리 완료 (posId={}, sessionId={}, {}) — 세션 정리 대기 {}건, 미해결 제출 {}건",
                    c.getPositionId(), c.getSessionId(), note, remaining, unresolved);
        }
    }

    // -- 내부: 유틸 -----------------------------------------------

    @Transactional(readOnly = true)
    public List<MarketDataCacheEntity> getChartCandles(Long sessionId) {
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);
        Instant from = session.getStartedAt() != null ? session.getStartedAt() : Instant.now().minus(7, ChronoUnit.DAYS);
        Instant to = session.getStoppedAt() != null ? session.getStoppedAt() : Instant.now();
        return candleDataRepository.findCandles(session.getCoinPair(), session.getTimeframe(), from, to);
    }

    @Transactional(readOnly = true)
    public List<OrderEntity> getAllSessionOrders(Long sessionId) {
        getSessionOrThrow(sessionId);
        return orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", sessionId);
    }

    // -- 성과 요약 -----------------------------------------------

    @Transactional(readOnly = true)
    public PerformanceSummaryResponse getPerformanceSummary() {
        return getPerformanceSummary(null);
    }

    /**
     * 성과 요약 — closedSince 지정 시 그 시각 이후 청산된 포지션만 집계에 반영한다.
     *
     * <p>2026-06-23 P0 수정 이전 청산 포지션은 매도 체결가 미확보로 realizedPnl이 항상
     * -매도수수료로 기록된 "가짜 본전"이 다수(143건) 섞여 있어 승률·평균손익 등이 구조적으로
     * 왜곡된다. 원 체결가가 애초에 저장되지 않아 소급 보정이 불가능하므로, 오염 구간을 데이터
     * 변경 없이 기간 필터로 제외할 수 있게 한다 (2026-07-02 감사 P-3).</p>
     */
    @Transactional(readOnly = true)
    public PerformanceSummaryResponse getPerformanceSummary(Instant closedSince) {
        // soft-delete(2026-06-15) 이후 DELETED 세션도 행이 남아있다 — 삭제할수록 총 투자원금이
        // 계속 누적되고 수익률·승률·Sharpe가 희석되는 문제(2026-07-02 감사) 방지를 위해 제외한다.
        // DELETED 세션의 주문/전략로그는 getSessionIndex()로 계속 조회 가능하므로 감사 목적엔 영향 없음.
        List<LiveTradingSessionEntity> sessions = sessionRepository.findAll().stream()
                .filter(s -> !"DELETED".equals(s.getStatus()))
                .toList();

        // 세션 수와 무관하게 단 1회 쿼리로 전체 포지션 로드 (N+1 방지)
        List<Long> sessionIds = sessions.stream().map(LiveTradingSessionEntity::getId).toList();
        List<PositionEntity> allPositions = sessionIds.isEmpty()
                ? List.of() : positionRepository.findBySessionIdIn(sessionIds);
        Map<Long, List<PositionEntity>> positionsBySession = allPositions.stream()
                .collect(Collectors.groupingBy(PositionEntity::getSessionId));

        // 청산 경로 분류(S-2)용 — 포지션에 연결된 전체 주문을 한 번에 로드해 positionId로 그룹핑
        List<Long> positionIds = allPositions.stream().map(PositionEntity::getId).toList();
        Map<Long, List<OrderEntity>> ordersByPosition = positionIds.isEmpty()
                ? Map.of()
                : orderRepository.findByPositionIdIn(positionIds).stream()
                        .collect(Collectors.groupingBy(OrderEntity::getPositionId));

        BigDecimal totalRealizedPnl = BigDecimal.ZERO;
        BigDecimal totalUnrealizedPnl = BigDecimal.ZERO;
        BigDecimal totalInitialCapital = BigDecimal.ZERO;
        BigDecimal totalFeeAccum = BigDecimal.ZERO;
        int totalTrades = 0;
        int totalWins = 0;

        List<PerformanceSummaryResponse.SessionPerformance> sessionPerfs = new ArrayList<>();

        List<PositionEntity> allClosedPositions = new ArrayList<>();

        for (LiveTradingSessionEntity session : sessions) {
            List<PositionEntity> positions = positionsBySession.getOrDefault(session.getId(), List.of());
            List<PositionEntity> closed = positions.stream()
                    .filter(p -> "CLOSED".equals(p.getStatus()))
                    // v1.193 §2 — 진입 예약 거절 빈 슬롯은 거래가 아니다(거래 수·승률 분모에서 제외)
                    .filter(p -> com.cryptoautotrader.api.entity.ExitReason.isTrade(p.getExitReason()))
                    .filter(p -> closedSince == null || p.getClosedAt() == null || !p.getClosedAt().isBefore(closedSince))
                    .toList();
            List<PositionEntity> open   = positions.stream().filter(p -> "OPEN".equals(p.getStatus())).toList();

            BigDecimal sessionRealized = closed.stream()
                    .map(p -> p.getRealizedPnl() != null ? p.getRealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal sessionUnrealized = open.stream()
                    .map(p -> p.getUnrealizedPnl() != null ? p.getUnrealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal sessionFee = closed.stream()
                    .map(p -> p.getPositionFee() != null ? p.getPositionFee() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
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

            // 세션별 리스크 조정 지표 계산
            List<TradeRecord> sessionTrades = toTradeRecords(closed);
            PerformanceReport sessionReport = MetricsCalculator.calculate(sessionTrades, session.getInitialCapital());

            // 세션 내 레짐별 성과 집계
            Map<String, PerformanceSummaryResponse.RegimeStat> sessionRegime = buildRegimeBreakdown(closed);

            // 세션 내 청산 경로별 성과 집계 (S-2)
            Map<String, PerformanceSummaryResponse.RegimeStat> sessionExitReason =
                    buildExitReasonBreakdown(closed, ordersByPosition);

            sessionPerfs.add(PerformanceSummaryResponse.SessionPerformance.builder()
                    .sessionId(session.getId())
                    .strategyType(session.getStrategyType())
                    .coinPair(session.getCoinPair())
                    .timeframe(session.getTimeframe())
                    .status(session.getStatus())
                    .initialCapital(session.getInitialCapital())
                    .currentAsset(session.getTotalAssetKrw())
                    .realizedPnl(sessionRealized)
                    .unrealizedPnl(sessionUnrealized)
                    .totalPnl(sessionPnl)
                    .returnRatePct(sessionReturn)
                    .totalFee(sessionFee)
                    .totalTrades(closed.size())
                    .winCount(wins)
                    .winRatePct(sessionWinRate)
                    .startedAt(session.getStartedAt() != null ? session.getStartedAt().toString() : null)
                    .stoppedAt(session.getStoppedAt() != null ? session.getStoppedAt().toString() : null)
                    .mddPct(sessionReport.getMddPct())
                    .sharpeRatio(sessionReport.getSharpeRatio())
                    .sortinoRatio(sessionReport.getSortinoRatio())
                    .winLossRatio(sessionReport.getWinLossRatio())
                    .avgProfitPct(sessionReport.getAvgProfitPct())
                    .avgLossPct(sessionReport.getAvgLossPct())
                    .maxConsecutiveLoss(sessionReport.getMaxConsecutiveLoss())
                    .monthlyReturns(sessionReport.getMonthlyReturns())
                    .regimeBreakdown(sessionRegime)
                    .exitReasonBreakdown(sessionExitReason)
                    .build());

            totalRealizedPnl = totalRealizedPnl.add(sessionRealized);
            totalUnrealizedPnl = totalUnrealizedPnl.add(sessionUnrealized);
            totalInitialCapital = totalInitialCapital.add(session.getInitialCapital());
            totalFeeAccum = totalFeeAccum.add(sessionFee);
            totalTrades += closed.size();
            totalWins += wins;
            allClosedPositions.addAll(closed);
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

        // 전체 포트폴리오 리스크 조정 지표 + 레짐별 집계 + 청산 경로별 집계(S-2)
        List<TradeRecord> allTrades = toTradeRecords(allClosedPositions);
        PerformanceReport globalReport = MetricsCalculator.calculate(allTrades, totalInitialCapital);
        Map<String, PerformanceSummaryResponse.RegimeStat> globalRegime = buildRegimeBreakdown(allClosedPositions);
        Map<String, PerformanceSummaryResponse.RegimeStat> globalExitReason =
                buildExitReasonBreakdown(allClosedPositions, ordersByPosition);

        return PerformanceSummaryResponse.builder()
                .totalRealizedPnl(totalRealizedPnl)
                .totalUnrealizedPnl(totalUnrealizedPnl)
                .totalPnl(totalPnl)
                .totalInitialCapital(totalInitialCapital)
                .returnRatePct(returnRate)
                .totalFee(totalFeeAccum)
                .totalTrades(totalTrades)
                .winCount(totalWins)
                .lossCount(totalTrades - totalWins)
                .winRatePct(winRatePct)
                .mddPct(globalReport.getMddPct())
                .sharpeRatio(globalReport.getSharpeRatio())
                .sortinoRatio(globalReport.getSortinoRatio())
                .calmarRatio(globalReport.getCalmarRatio())
                .winLossRatio(globalReport.getWinLossRatio())
                .recoveryFactor(globalReport.getRecoveryFactor())
                .avgProfitPct(globalReport.getAvgProfitPct())
                .avgLossPct(globalReport.getAvgLossPct())
                .maxConsecutiveLoss(globalReport.getMaxConsecutiveLoss())
                .monthlyReturns(globalReport.getMonthlyReturns())
                .regimeBreakdown(globalRegime)
                .exitReasonBreakdown(globalExitReason)
                .sessions(sessionPerfs)
                .build();
    }

    /**
     * 청산 완료 포지션을 청산 경로별(SL/TP/전략SELL/강제청산/팬텀/매수실패)로 집계한다 (S-2).
     * BUY_FAILED(매수 자체가 체결된 적 없는 무효 포지션)는 실거래가 아니므로 집계에서 제외한다.
     */
    private Map<String, PerformanceSummaryResponse.RegimeStat> buildExitReasonBreakdown(
            List<PositionEntity> closedPositions, Map<Long, List<OrderEntity>> ordersByPosition) {
        Map<String, List<PositionEntity>> byCategory = closedPositions.stream()
                .filter(p -> ExitReasonClassifier.classify(p, ordersByPosition.getOrDefault(p.getId(), List.of()))
                        != ExitReasonClassifier.Category.BUY_FAILED)
                .collect(Collectors.groupingBy(p ->
                        ExitReasonClassifier.classify(p, ordersByPosition.getOrDefault(p.getId(), List.of())).name()));

        Map<String, PerformanceSummaryResponse.RegimeStat> result = new java.util.LinkedHashMap<>();
        for (Map.Entry<String, List<PositionEntity>> entry : byCategory.entrySet()) {
            List<PositionEntity> positions = entry.getValue();
            int trades = positions.size();
            int wins = (int) positions.stream()
                    .filter(p -> p.getRealizedPnl() != null && p.getRealizedPnl().compareTo(BigDecimal.ZERO) > 0)
                    .count();
            BigDecimal totalPnl = positions.stream()
                    .map(p -> p.getRealizedPnl() != null ? p.getRealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal winRate = trades > 0
                    ? new BigDecimal(wins).divide(new BigDecimal(trades), 4, RoundingMode.HALF_UP)
                            .multiply(new BigDecimal("100")).setScale(1, RoundingMode.HALF_UP)
                    : BigDecimal.ZERO;
            result.put(entry.getKey(), PerformanceSummaryResponse.RegimeStat.builder()
                    .trades(trades).wins(wins).winRatePct(winRate).totalPnl(totalPnl).build());
        }
        return result;
    }

    /** 청산 완료 포지션을 레짐별로 집계 */
    private Map<String, PerformanceSummaryResponse.RegimeStat> buildRegimeBreakdown(List<PositionEntity> closedPositions) {
        Map<String, List<PositionEntity>> byRegime = closedPositions.stream()
                .collect(Collectors.groupingBy(p ->
                        p.getMarketRegime() != null ? p.getMarketRegime() : "UNKNOWN"));

        Map<String, PerformanceSummaryResponse.RegimeStat> result = new java.util.LinkedHashMap<>();
        for (Map.Entry<String, List<PositionEntity>> entry : byRegime.entrySet()) {
            List<PositionEntity> positions = entry.getValue();
            int trades = positions.size();
            int wins = (int) positions.stream()
                    .filter(p -> p.getRealizedPnl() != null && p.getRealizedPnl().compareTo(BigDecimal.ZERO) > 0)
                    .count();
            BigDecimal totalPnl = positions.stream()
                    .map(p -> p.getRealizedPnl() != null ? p.getRealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal winRate = trades > 0
                    ? new BigDecimal(wins).divide(new BigDecimal(trades), 4, RoundingMode.HALF_UP)
                            .multiply(new BigDecimal("100")).setScale(1, RoundingMode.HALF_UP)
                    : BigDecimal.ZERO;
            result.put(entry.getKey(), PerformanceSummaryResponse.RegimeStat.builder()
                    .trades(trades).wins(wins).winRatePct(winRate).totalPnl(totalPnl).build());
        }
        return result;
    }

    /** 신호 품질 로그 실행 결과 업데이트 (null-safe) */
    private void saveSignalQuality(StrategyLogEntity logEntity, boolean wasExecuted, String blockedReason) {
        if (logEntity == null) return;
        try {
            logEntity.setWasExecuted(wasExecuted);
            logEntity.setBlockedReason(blockedReason);
            strategyLogRepository.save(logEntity);
        } catch (Exception e) {
            log.warn("신호 품질 로그 업데이트 실패: {}", e.getMessage());
        }
    }

    /** 청산 완료 포지션을 MetricsCalculator용 TradeRecord로 변환 */
    private List<TradeRecord> toTradeRecords(List<PositionEntity> closedPositions) {
        return closedPositions.stream()
                .filter(p -> p.getClosedAt() != null && p.getRealizedPnl() != null)
                .sorted(java.util.Comparator.comparing(PositionEntity::getClosedAt))
                .map(p -> TradeRecord.builder()
                        .side(OrderSide.SELL)
                        .price(p.getAvgPrice() != null ? p.getAvgPrice() : BigDecimal.ZERO)
                        .quantity(BigDecimal.ZERO)
                        .fee(p.getPositionFee() != null ? p.getPositionFee() : BigDecimal.ZERO)
                        .slippage(BigDecimal.ZERO)
                        .pnl(p.getRealizedPnl())
                        .cumulativePnl(BigDecimal.ZERO)
                        .executedAt(p.getClosedAt())
                        .build())
                .toList();
    }

    // -- 서버 시작 복구 --------------------------------------------------

    /**
     * 서버 재시작 복구 — 미처리 주문 정리 + 고아 포지션 KRW 복원
     *
     * 처리 대상:
     * 1) PENDING + exchangeOrderId=null → FAILED (거래소에 제출되지 못한 주문)
     * 2) OPEN + size=0 포지션 중 활성 매수 주문이 없고 CANCELLED/FAILED 매수가 확정된 것
     *    → 포지션 CLOSED + 세션 KRW 복원
     */
    @EventListener(ApplicationReadyEvent.class)
    @Transactional
    public void reconcileOnStartup() {
        log.info("서버 시작 복구: 미처리 주문 및 고아 포지션 정리 시작");
        try {
            reconcileInternal();
        } catch (Exception e) {
            log.error("서버 시작 복구 중 오류 발생 (WebSocket 연결은 계속 진행): {}", e.getMessage(), e);
        } finally {
            initWebSocket();
        }
    }

    private void reconcileInternal() {

        // 1. 거래소에 제출되지 못한 PENDING 주문 → FAILED
        List<OrderEntity> stuckPending = orderRepository.findByStateIn(List.of("PENDING"))
                .stream()
                .filter(o -> o.getExchangeOrderId() == null)
                .toList();
        for (OrderEntity order : stuckPending) {
            order.setState("FAILED");
            orderRepository.save(order);
            log.warn("재시작 복구: 미제출 PENDING 주문 → FAILED (orderId={})", order.getId());
        }

        // 2. size=0 OPEN 포지션 — 활성 매수 없고 CANCELLED/FAILED 매수 있으면 종료 + KRW 복원
        // LIVE 세션 소속만 처리 — DYNAMIC 포지션은 DynamicTradingService 의 전용 reconciler가 처리한다
        // (live_trading_session 과 dynamic_session 은 별도 BIGSERIAL 이라 session_id 값이 겹칠 수 있어
        //  여기서 잘못 처리하면 엉뚱한 라이브 세션의 KRW 를 복원/오염시킬 수 있다)
        List<PositionEntity> orphanPositions = positionRepository.findBySessionKindAndStatus("LIVE", "OPEN")
                .stream()
                .filter(pos -> pos.getSize().compareTo(BigDecimal.ZERO) <= 0)
                .toList();
        int recoveredCount = 0;
        for (PositionEntity pos : orphanPositions) {
            List<OrderEntity> buyOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                    .toList();

            // 🔴 체결 없음이 확인된 매수만 (V87). 확인되지 않은 CANCELLED 는 재조회가 확인할 때까지 둔다.
            boolean hasCancelledBuy = buyOrders.stream()
                    .anyMatch(OrderExecutionEngine::isConfirmedUnfilledBuy);
            boolean hasActiveBuy = buyOrders.stream()
                    .anyMatch(o -> ACTIVE_ORDER_STATES.contains(o.getState())
                            || OrderExecutionEngine.isUnconfirmedCancelledBuy(o));

            if (hasCancelledBuy && !hasActiveBuy) {
                pos.setStatus("CLOSED");
                pos.setClosedAt(Instant.now());
                positionRepository.save(pos);

                if (pos.getSessionId() != null) {
                    sessionRepository.findById(pos.getSessionId()).ifPresent(session -> {
                        buyOrders.stream()
                                .filter(OrderExecutionEngine::isConfirmedUnfilledBuy)
                                .findFirst()
                                .ifPresent(buyOrder -> {
                                    BigDecimal restore = restorableKrw(buyOrder, pos);
                                    if (restore != null) {
                                        session.setAvailableKrw(
                                                session.getAvailableKrw().add(restore));
                                        sessionRepository.save(session);
                                    }
                                });
                        log.warn("재시작 복구: 고아 포지션 종료 + KRW 복원 (posId={}, sessionId={})",
                                pos.getId(), pos.getSessionId());
                    });
                }
                recoveredCount++;
            }
        }

        log.info("서버 시작 복구 완료: FAILED 처리 {}건, 고아 포지션 복구 {}건 / 검사 {}건",
                stuckPending.size(), recoveredCount, orphanPositions.size());

        // 3. 재시작 전 CLOSING 상태로 남은 포지션 — 연결된 SELL 주문 기반으로 확정/롤백
        // LIVE 세션 소속만 처리 — DYNAMIC 은 DynamicTradingService.reconcileDynamicClosingPositions() 가 처리
        List<PositionEntity> closingPositions = positionRepository.findBySessionKindAndStatus("LIVE", "CLOSING");
        for (PositionEntity pos : closingPositions) {
            // 🔴 이미 포지션에 반영한 매도는 빼고 본다 (V87) — 부분 체결 뒤 남은 수량을 다시 팔 때 앞의 매도를
            //    다시 집으면 대금이 두 번 들어가고 남은 수량이 팔리기 전에 포지션이 닫힌다.
            List<OrderEntity> sellOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(this::autoApplicableSell)
                    .toList();
            if (sellOrders.isEmpty()) {
                pos.setStatus("OPEN");
                positionRepository.save(pos);
                log.warn("재시작 복구: CLOSING 포지션에 연결된 SELL 주문 없음 — OPEN 롤백 (posId={})", pos.getId());
            } else {
                OrderEntity latestSell = sellOrders.get(0);
                if ("FILLED".equals(latestSell.getState())) {
                    finalizeSellPosition(pos, latestSell);
                } else if ("FAILED".equals(latestSell.getState()) || "CANCELLED".equals(latestSell.getState())) {
                    pos.setStatus("OPEN");
                    positionRepository.save(pos);
                    log.warn("재시작 복구: CLOSING 포지션 OPEN 롤백 (posId={}, orderState={})",
                            pos.getId(), latestSell.getState());
                }
                // PENDING/SUBMITTED → 이후 reconcileClosingPositions에서 처리
            }
        }

    }

    /** 웹소켓 틱 하나 — 수신 기록과 시세 이벤트. */
    void onWsTick(com.cryptoautotrader.exchange.upbit.dto.TickerData ticker) {
        // 실제 WS 틱 수신 기록 — "연결됨이지만 조용히 멎은" 상태 감지에 사용
        exchangeHealthMonitor.markWsTick();
        // 체결 시각을 싣는다 — 없으면 메시지 시각(틱은 체결 때 온다). 시세 장부의 최신성 기준이다(2026-10-15).
        eventPublisher.publishEvent(new RealtimePriceEvent(ticker.getCode(), ticker.getTradePrice(),
                ticker.getTradeTimestamp() != null ? ticker.getTradeTimestamp() : ticker.getTimestamp(),
                RealtimePriceEvent.WS_TRADE));
    }

    /** WebSocket 리스너 등록 및 구독 연결 — reconcileOnStartup의 finally에서 항상 호출 */
    private void initWebSocket() {
        if (wsClient != null) {
            wsClient.addTickerListener(this::onWsTick);
            wsClient.setConnectionStateListener(exchangeHealthMonitor::setWebSocketConnected);
            log.info("WebSocket 실시간 시세 리스너 등록 완료");
        }
        refreshWsSubscription();
    }

    // ── §9 REST ticker fallback ───────────────────────────────────────────

    /** WS 끊김 후 REST fallback 시작까지 대기 시간 (초) */
    private static final long WS_FALLBACK_THRESHOLD_SEC = 30;
    /** REST fallback 진입 여부 — 로그 중복 방지 */
    private volatile boolean restFallbackActive = false;
    /** 세션별 마지막 SL 점검 시각 — 미점검 경고용 */
    private final Map<Long, Instant> lastSlCheckAt = new ConcurrentHashMap<>();
    /** SL 미점검 경고 임계값 */
    private static final long SL_STALE_WARN_MINUTES = TradingConstants.SL_STALE_WARN_MINUTES;

    /**
     * §9 — WS 끊김 >30초 지속 시 REST ticker 로 실시간 가격 대체 폴링.
     * WS 가 복구되면 자동으로 비활성화된다.
     * 5초 주기 — 평상시 WS 가 살아있으면 첫 조건문에서 즉시 리턴하므로 부하 거의 없음.
     *
     * <p><b>폴백 대상 = WS 구독 목록 전체 (2026-08-05 수정)</b>. 이전에는 대상 코인을
     * {@code live_trading_session}에서만 뽑아, <b>동적(멀티코인) 세션이 보유한 코인은 폴백에서
     * 통째로 빠졌다</b>. 그 결과 WS가 멎으면 동적 세션의 SL 감시는 60초 폴링만 남는다.</p>
     *
     * <p>실측 피해 — 2026-08-03 pos 2383 KRW-ELSA: SL 76.19를 뚫었는데 <b>74.50에서야</b>
     * 60초 폴링이 잡아(2.21%p 초과) 최종 −8.33%로 청산됐다. 청산 사유가
     * {@code 손절}(폴링)이고 하루 뒤 KRW-META2는 {@code 실시간 손절(WS)}로 정상 동작한 것이
     * 이 경로 누락의 증거다. 이제 {@link WsSubscriptionManager#getSubscribedCoins()}를 쓰므로
     * LIVE·DYNAMIC 어느 쪽이 늘어도 폴백이 자동으로 따라간다.</p>
     *
     * <p><b>남는 한계</b>: {@code isWsUnhealthy}는 전역 틱 신선도만 본다. LIVE 코인(BTC 등)이
     * 계속 틱을 주는 동안 특정 코인의 구독만 조용히 끊기면 폴백이 발동하지 않는다.
     * 코인별 틱 신선도 추적은 별도 과제.</p>
     */
    @Scheduled(fixedDelay = 5_000)
    public void pollRestTickerFallback() {
        // 명시적 다운뿐 아니라 "연결됨이지만 틱이 멎은" 조용한 정지도 폴백 발동 대상
        if (!exchangeHealthMonitor.isWsUnhealthy(WS_FALLBACK_THRESHOLD_SEC)) {
            if (restFallbackActive) {
                log.info("[§9] WS 정상화 감지(틱 재개) — REST ticker fallback 비활성화");
                restFallbackActive = false;
            }
            return;
        }
        if (upbitRestClient == null) return;

        // 감시 중인 전 코인 = WS 구독 합집합 (LIVE + DYNAMIC). 세션 테이블을 직접 훑지 않는다.
        List<String> coins = wsSubscriptionManager.getSubscribedCoins();
        if (coins.isEmpty()) return;

        if (!restFallbackActive) {
            log.warn("[§9] WS 이상(끊김/틱정지) >{}초 지속 — REST ticker fallback 활성화 (감시 코인 {}개 {})",
                    WS_FALLBACK_THRESHOLD_SEC, coins.size(), coins);
            restFallbackActive = true;
        }

        String markets = String.join(",", coins);

        try {
            List<Map<String, Object>> tickers = upbitRestClient.getTicker(markets);
            for (Map<String, Object> ticker : tickers) {
                Object marketObj = ticker.get("market");
                Object tradePriceObj = ticker.get("trade_price");
                if (marketObj == null || tradePriceObj == null) continue;
                // 🔴 N19 보완 (총괄 v1.123): market 이 문자열이 아니면 이 항목만 건너뛴다(예전에는 형변환 예외로 배치 catch → 뒤 코인 발행 0).
                // 건너뜀 WARN 에는 고정 사유·부호만 싣는다 — REST 응답의 market 원문·가격·예외 문구는 출력하지 않는다.
                if (!(marketObj instanceof String market)) {
                    log.warn("[§9] REST 폴백 시세 항목 건너뜀 — 코인 형식이 문자열이 아님");
                    continue;
                }
                // 🔴 N19 (2026-11-05): 항목별 입력 방어 — 숫자 변환 실패는 이 항목의 입력 오류로만 건너뛴다. 예전에는 배치 전체의
                // catch 로 넘어가 뒤의 다른 정상 코인 발행까지 막았다. 발행기 등 내부 예외는 여기서 잡지 않는다(아래 기존 catch).
                BigDecimal tradePrice;
                try {
                    tradePrice = new BigDecimal(tradePriceObj.toString());
                } catch (NumberFormatException e) {
                    log.warn("[§9] REST 폴백 시세 항목 건너뜀 — 가격 형식이 숫자가 아님");
                    continue;
                }
                // 🔴 N19: 가격(양수)만 발행한다 — 시세 장부·처리기(N16)·강제 갱신(N17)과 같은 정의. 원문 값은 싣지 않는다.
                if (!MarkPriceBook.isPrice(tradePrice)) {
                    log.warn("[§9] REST 폴백 시세 항목 건너뜀 — 가격이 아님 (부호={})",
                            tradePrice.signum() == 0 ? "0" : "음수");
                    continue;
                }
                eventPublisher.publishEvent(new RealtimePriceEvent(market, tradePrice, restTradeTime(ticker),
                        RealtimePriceEvent.REST_TRADE));
            }
        } catch (Exception e) {
            log.error("[§9] REST ticker fallback 실패: {}", e.getMessage());
        }
    }

    /**
     * §9 — SL 점검 시각 기록 (onRealtimePriceEvent 내부에서 호출).
     */
    private void recordSlCheck(Long sessionId) {
        lastSlCheckAt.put(sessionId, Instant.now());
    }

    /**
     * §9 — SL 미점검 세션 감시. 3분 이상 SL 체크를 받지 못한 RUNNING 세션이 있으면
     * 경고와 함께 <b>그 코인 하나만 REST로 즉시 강제 갱신</b>을 시도한다 (2026-08-06 추가).
     *
     * <p><b>왜 알림만으로는 부족한가</b>: {@link #pollRestTickerFallback}은 이미 WS 전역 폴백을
     * 두고 있지만, {@code isWsUnhealthy}는 <b>전역 틱 신선도</b>만 본다. 다른 코인(BTC 등)이
     * 계속 틱을 주는 동안 <b>이 세션의 코인만</b> 구독이 조용히 끊기면 전역 판정은 "정상"이라
     * 폴백이 발동하지 않는다(2026-08-05 {@link #pollRestTickerFallback} 문서의 "남는 한계").
     * 그동안은 이 워치독이 경보만 보내고 사람이 직접 조치할 때까지 SL 감시가 비어 있었다.</p>
     *
     * <p><b>복구 방법</b>: {@link #forceRefreshPrice}로 이 코인만 REST 시세를 가져와
     * {@link RealtimePriceEvent}를 발행한다 — 정상 WS 틱과 완전히 동일한 경로(SL/TP 판정,
     * throttle)를 타므로 새로운 매매 로직을 추가하는 게 아니라 "끊긴 틱 하나를 대신 채워주는"
     * 것에 지나지 않는다. 이 강제 갱신 자체가 실패하면(거래소 API 오류 등) 알림 문구로
     * 구분해 사람이 개입해야 함을 명확히 한다.</p>
     */
    @Scheduled(fixedDelay = 60_000)
    public void warnStaleSlCheck() {
        List<LiveTradingSessionEntity> sessions = sessionRepository.findByStatus("RUNNING");
        Instant threshold = Instant.now().minus(SL_STALE_WARN_MINUTES, ChronoUnit.MINUTES);
        for (LiveTradingSessionEntity s : sessions) {
            // OPEN 포지션이 없으면 SL 체크 대상 아님
            boolean hasOpen = positionRepository
                    .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", s.getId(), s.getCoinPair(), "OPEN")
                    .isPresent();
            if (!hasOpen) continue;

            Instant last = lastSlCheckAt.get(s.getId());
            if (last == null || last.isBefore(threshold)) {
                log.warn("[§9] SL 미점검 경고: sessionId={} coin={} 마지막체크={} ({}분 초과)",
                        s.getId(), s.getCoinPair(),
                        last != null ? last : "기록없음", SL_STALE_WARN_MINUTES);

                // 🔴 N02 보완 (2026-11-01 총괄): 발행 성공은 SL 점검 재개가 아니다 — 처리기는 비동기이고 낡은 시세는 거절한다.
                //    실제 점검은 lastSlCheckAt 갱신으로만 확인되며, 기록이 없으면 다음 주기에 이 경보가 다시 나간다.
                //    (cad3939 문구: "REST로 해당 코인 시세를 즉시 강제 갱신해 SL 감시를 재개했습니다." — 낡은 시세에도 나갔다)
                ForceRefreshResult refresh = forceRefreshPrice(s.getCoinPair());
                Instant now = Instant.now();
                String detail = switch (refresh.outcome()) {
                    case PUBLISHED -> String.format("REST로 해당 코인 시세를 강제 갱신해(%s) SL 점검 이벤트를 발행했습니다 — "
                            + "실제 점검 기록은 다음 주기에 확인하며, 그때도 없으면 다시 알립니다.", refresh.describeAge(now));
                    case STALE -> String.format("REST 시세도 %s 값이라(기준 %d초) SL 점검에 쓰지 않았습니다 — 점검·매도 없음.",
                            refresh.describeAge(now), markPriceBook.maxAgeSeconds());
                    case FAILED -> "자동 복구도 실패 — WS/거래소 상태를 직접 확인하세요.";
                    // 🔴 N17: 가격 이상은 통신 실패·낡음과 다른 원인이다 — 이벤트를 내보내지 않았고 점검·매도도 없다.
                    case INVALID_PRICE -> String.format("REST 시세가 가격으로 볼 수 없는 값(trade_price %s, %s)이라 "
                            + "SL 점검에 쓰지 않았습니다 — 점검·매도 없음. 거래소 시세 응답을 확인하세요.",
                            refresh.describePrice(), refresh.describeAge(now));
                };
                telegramService.sendCustomNotification(String.format(
                        "⚠️ SL 미점검 %d분 초과: 세션 %d (%s). %s",
                        SL_STALE_WARN_MINUTES, s.getId(), s.getCoinPair(), detail));
            }
        }
    }

    /**
     * 특정 코인 하나만 REST로 즉시 시세를 가져와 {@link RealtimePriceEvent}를 발행한다.
     * {@link #warnStaleSlCheck}가 개별 코인의 SL 미점검(전역 WS는 정상인데 이 코인만 조용히
     * 끊긴 경우)을 발견했을 때, 사람 개입 없이 그 자리에서 즉시 한 번 복구를 시도하는 용도.
     * 실패해도 다음 60초 주기에 다시 시도되며, 그사이엔 알림 문구로 자동 복구 실패를 알린다.
     *
     * <p>🔴 N02 보완 (2026-11-01): 결과는 조회·발행 결과다({@link ForceRefreshResult}) — 낡은 시세면 {@code STALE}(처리기가 거절),
     * 신선하면 {@code PUBLISHED}(점검은 비동기로, 아직 확인 전).</p>
     *
     * <p>🔴 N17 (2026-11-05): 체결가가 0·음수면 발행하지 않고 {@code INVALID_PRICE}. 누락·null·형식 이상은 기존대로 {@code FAILED}.</p>
     */
    ForceRefreshResult forceRefreshPrice(String coinPair) {
        if (upbitRestClient == null) return ForceRefreshResult.failed();
        try {
            List<Map<String, Object>> tickers = upbitRestClient.getTicker(coinPair);
            ForceRefreshResult result = ForceRefreshResult.failed();
            for (Map<String, Object> ticker : tickers) {
                String market = (String) ticker.get("market");
                Object tradePriceObj = ticker.get("trade_price");
                if (market == null || tradePriceObj == null) continue;
                BigDecimal tradePrice = new BigDecimal(tradePriceObj.toString());
                Instant observedAt = restTradeTime(ticker);
                // 🔴 N17 (2026-11-05): 가격 검사 뒤에만 발행한다 — 0·음수는 처리기(N16)가 버릴 값이고, 발행하면 감시기가 "발행"으로 분류했다.
                if (!MarkPriceBook.isPrice(tradePrice)) {
                    // 🔴 O1 (2026-11-07 총괄 v1.134): REST market·가격 원문을 출력 인자로 넘기지 않는다 — 유한한 분류(0/음수)만.
                    log.warn("[§9] REST 강제 갱신 시세가 가격이 아님 — 발행하지 않음 (가격 분류={})",
                            tradePrice.signum() == 0 ? "0" : "음수");
                    result = ForceRefreshResult.invalidPrice(observedAt, tradePrice);
                    continue;
                }
                eventPublisher.publishEvent(new RealtimePriceEvent(market, tradePrice, observedAt,
                        RealtimePriceEvent.REST_TRADE));
                boolean stale = markPriceBook != null && markPriceBook.isStale(observedAt, Instant.now());
                result = new ForceRefreshResult(stale ? ForceRefreshResult.Outcome.STALE : ForceRefreshResult.Outcome.PUBLISHED, observedAt);
            }
            return result;
        } catch (Exception e) {
            // 🔴 O1 (2026-11-07 총괄 v1.134): 예외 메시지·Throwable 을 넘기지 않는다(응답·URL 원문이 섞일 수 있다). 수준(ERROR)·건수는 그대로.
            log.error("[§9] SL 미점검 세션 강제 복구 실패 — 조회·변환 예외(원문 생략)");
            return ForceRefreshResult.failed();
        }
    }

    /**
     * CLOSING 포지션 타임아웃 — 이 시간 초과 시 OPEN 롤백.
     * OrderExecutionEngine.ORDER_TIMEOUT(5분)보다 반드시 길어야 한다 — 같으면 CLOSING이
     * OPEN으로 롤백된 직후 지연 체결된 FILLED가 뒤늦게 도착해도 reconcileClosingPositions는
     * CLOSING 상태만 스캔하므로 그 체결을 놓치고, 팬텀 감지(최소 10분)까지 방치되는 race가
     * 있었다 (2026-07-02 감사 D-5).
     */
    private static final long CLOSING_TIMEOUT_MINUTES = TradingConstants.CLOSING_TIMEOUT_MINUTES;

    // ── §15 팬텀 포지션 대조 (DB OPEN vs 거래소 실잔고) ───────────────
    /** 거래소 보유량이 DB 기대량의 이 비율 미만이면 '코인 소멸'로 간주 (5%) */
    private static final BigDecimal PHANTOM_BALANCE_RATIO = new BigDecimal("0.05");
    /** 팬텀 확정 전 연속 감지 횟수 (60초 주기 × 3 ≈ 3분 지속 확인) — 매수 직후 잔고 반영 지연 오판 방지 */
    private static final int PHANTOM_CONFIRM_COUNT = 3;
    /** 팬텀 대조 대상 최소 보유 시간 (분) — 갓 매수한 포지션의 잔고 settle 지연 제외 */
    private static final long PHANTOM_MIN_AGE_MINUTES = 10;
    /** 포지션별 연속 팬텀 감지 횟수 */
    private final Map<Long, Integer> phantomDetectionCount = new ConcurrentHashMap<>();

    // ── §15-역: 추적 안 되는 잔고 감지 (거래소 보유 > DB 추적, 경고만) ──
    /** 거래소 보유가 DB 추적량의 이 비율을 초과하면 '추적 안 되는 잔고'로 의심 (110%) */
    private static final BigDecimal UNTRACKED_MARGIN_RATIO = new BigDecimal("1.10");
    /** 동일 통화 추적-누락 알림 쿨다운 (시간) — 스팸 방지 */
    private static final long UNTRACKED_ALERT_COOLDOWN_HOURS = 6;
    /** 통화별 연속 추적-누락 감지 횟수 */
    private final Map<String, Integer> untrackedDetectionCount = new ConcurrentHashMap<>();
    /** 통화별 마지막 추적-누락 알림 시각 */
    private final Map<String, Instant> untrackedAlertCooldown = new ConcurrentHashMap<>();

    /**
     * CLOSING 포지션 처리 — 매도 주문 체결/실패에 따라 청산 확정 또는 롤백 (5초 주기)
     *
     * executeSessionSell()은 포지션을 CLOSING으로만 표시하고 비동기 주문 제출.
     * 이 메서드가 실제 체결 결과를 확인해 처리한다:
     * - FILLED → 실제 체결가 기반 손익/수수료 확정 + 세션 KRW 복원
     * - FAILED / CANCELLED → OPEN 롤백 (다음 틱에서 재시도)
     * - 5분 초과 미체결 → OPEN 롤백 (좀비 포지션 방지 — BUY 신호 영구 차단 방어)
     */
    @Scheduled(fixedDelay = 5000)
    @Transactional
    public void reconcileClosingPositions() {
        // LIVE 세션 소속만 처리 — DYNAMIC 은 DynamicTradingService.reconcileDynamicClosingPositions() 가 처리
        List<PositionEntity> closingPositions = positionRepository.findBySessionKindAndStatus("LIVE", "CLOSING");
        if (closingPositions.isEmpty()) return;

        for (PositionEntity pos : closingPositions) {
            // 🔴 이미 포지션에 반영한 매도는 빼고 본다 (V87) — 부분 체결 뒤 남은 수량을 다시 팔 때 앞의 매도를
            //    다시 집으면 대금이 두 번 들어가고 남은 수량이 팔리기 전에 포지션이 닫힌다.
            List<OrderEntity> sellOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(this::autoApplicableSell)
                    .toList();

            if (sellOrders.isEmpty()) {
                log.warn("CLOSING 포지션에 SELL 주문 없음 — OPEN 롤백 (posId={})", pos.getId());
                pos.setStatus("OPEN");
                pos.setClosingAt(null);
                positionRepository.save(pos);
                continue;
            }

            // ⚠️ 2026-08-18: 최신 주문이 아니라 **FILLED 주문을 먼저 본다** — DYNAMIC이 08-03에
            //    받은 수정(reconcileDynamicClosingPositions)을 LIVE에 이식한 것이다.
            //    매도가 FILLED된 뒤 후처리가 롤백되면 다음 틱이 재매도를 시도해 FAILED가 쌓이는데,
            //    `sellOrders.get(0)`(최신순)이 그 FAILED를 집으면 **OPEN 롤백 분기**를 탄다.
            //    코인은 이미 팔렸으므로 이 롤백은 유령 포지션과 매도 재시도 루프를 낳는다
            //    (07-31 DYNAMIC 세션 38 RLUSD, 08-18 LIVE 198 XRP 가 같은 시그니처).
            //    체결은 되돌릴 수 없는 사실이므로, FILLED가 하나라도 있으면 그것이 진실이다.
            OrderEntity filledSell = sellOrders.stream()
                    .filter(o -> "FILLED".equals(o.getState()))
                    .findFirst()   // sellOrders는 createdAt DESC — 가장 최근 체결분
                    .orElse(null);
            if (filledSell != null) {
                if (sellOrders.indexOf(filledSell) > 0) {
                    log.warn("매도 주문 다건 — FAILED 재시도 뒤의 FILLED를 채택 "
                                    + "(posId={}, 채택 orderId={}, 후속 주문 {}건)",
                            pos.getId(), filledSell.getId(), sellOrders.indexOf(filledSell));
                }
                finalizeSellPosition(pos, filledSell);
                continue;
            }

            OrderEntity latestSell = sellOrders.get(0);
            switch (latestSell.getState()) {
                case "FILLED" -> finalizeSellPosition(pos, latestSell);
                case "FAILED", "CANCELLED" -> {
                    log.warn("매도 주문 {} — 포지션 OPEN 롤백 (orderId={}, posId={}, sessionId={})",
                            latestSell.getState(), latestSell.getId(), pos.getId(), pos.getSessionId());
                    pos.setStatus("OPEN");
                    pos.setClosingAt(null);
                    positionRepository.save(pos);
                }
                default -> {
                    // PENDING/SUBMITTED/PARTIAL_FILLED — 체결 대기
                    // 단, closingAt 기준 5분 초과 시 좀비 포지션 방지를 위해 OPEN 롤백
                    Instant closingAt = pos.getClosingAt();
                    if (closingAt != null &&
                            Duration.between(closingAt, Instant.now()).toMinutes() >= CLOSING_TIMEOUT_MINUTES) {
                        log.warn("CLOSING 타임아웃 ({}분 초과) — OPEN 롤백 (posId={}, sessionId={}, orderId={}, state={})",
                                CLOSING_TIMEOUT_MINUTES, pos.getId(), pos.getSessionId(),
                                latestSell.getId(), latestSell.getState());
                        pos.setStatus("OPEN");
                        pos.setClosingAt(null);
                        positionRepository.save(pos);
                    }
                }
            }
        }
    }

    /**
     * §15 팬텀 포지션 안전망 — DB는 OPEN(보유 중)이나 거래소 실잔고가 비어있는 포지션을 청산 확정한다 (60초 주기).
     *
     * <p>배경: 시장가 손절 매도가 거래소에서 실제 체결됐는데, 주문 5분 타임아웃 자동취소가
     * (이미 done 이라 거래소 취소가 실패해도) 로컬 상태를 CANCELLED 로 박아버려 포지션이 OPEN 으로
     * 롤백 → 무한 매도 재시도 + 허위 미실현 손익이 발생하던 버그를 자가 치유한다.
     * (근본 차단은 OrderExecutionEngine 의 취소 전/취소 실패 시 체결 재확인 로직이 담당.)</p>
     *
     * <p>안전장치:
     * <ul>
     *   <li>거래소 보유량(free+locked)이 DB 기대량의 5% 미만일 때만 팬텀으로 간주.
     *       진행 중 매도는 코인이 locked → 보유량 &gt; 0 이므로 자연히 제외된다.</li>
     *   <li>3회 연속(≈3분) 감지돼야 확정 — 매수 직후 잔고 반영 지연 오판 방지.</li>
     *   <li>보유 10분 미만 포지션 제외.</li>
     * </ul></p>
     */
    @Scheduled(fixedDelay = 60_000)
    @Transactional
    public void reconcilePhantomPositions() {
        if (upbitOrderClient == null) return; // API Key 미설정(모의/키없음) — 거래소 대조 불가

        // LIVE 세션 소속만 청산 확정 대상으로 삼는다 — 청산 시 balanceUpdater(LiveTradingSessionRepository
        // 전용)로 KRW를 복원하므로 DYNAMIC 포지션을 여기서 처리하면 세션 ID 충돌로 엉뚱한 라이브 세션의
        // 잔고가 오염될 수 있다. (expectedByCurrency 계산에서 DYNAMIC 보유량이 빠지는 것은 과소추정일
        // 뿐이라 안전한 방향이다 — 거래소 실보유량은 항상 expected 이상으로 잡혀 오탐을 만들지 않는다.)
        List<PositionEntity> openPositions = positionRepository.findBySessionKindAndStatus("LIVE", "OPEN").stream()
                .filter(p -> p.getSize() != null && p.getSize().compareTo(BigDecimal.ZERO) > 0)
                .filter(p -> p.getSessionId() != null)
                .toList();
        if (openPositions.isEmpty()) {
            phantomDetectionCount.clear();
            return;
        }

        // 거래소 실잔고 1회 조회 → 통화별 보유량(free+locked) 맵
        Map<String, BigDecimal> heldByCurrency;
        try {
            heldByCurrency = upbitOrderClient.getAccounts().stream()
                    .filter(a -> a.getCurrency() != null)
                    .collect(Collectors.toMap(
                            AccountResponse::getCurrency,
                            a -> (a.getBalance() != null ? a.getBalance() : BigDecimal.ZERO)
                                    .add(a.getLocked() != null ? a.getLocked() : BigDecimal.ZERO),
                            (x, y) -> x));
        } catch (Exception e) {
            log.warn("[§15] 거래소 잔고 조회 실패 — 팬텀 대조 건너뜀: {}", e.getMessage());
            return;
        }

        // 통화별 DB 기대 보유량 합산 (다중 세션이 동일 코인을 보유할 수 있으므로)
        Map<String, BigDecimal> expectedByCurrency = new HashMap<>();
        for (PositionEntity p : openPositions) {
            expectedByCurrency.merge(currencyOf(p.getCoinPair()), p.getSize(), BigDecimal::add);
        }

        Set<Long> suspectedThisCycle = ConcurrentHashMap.newKeySet();

        for (PositionEntity pos : openPositions) {
            String cur = currencyOf(pos.getCoinPair());
            BigDecimal expected = expectedByCurrency.getOrDefault(cur, BigDecimal.ZERO);
            BigDecimal held = heldByCurrency.getOrDefault(cur, BigDecimal.ZERO);

            // 거래소 보유량이 기대량의 5% 이상이면 정상 — 팬텀 아님
            if (expected.compareTo(BigDecimal.ZERO) <= 0
                    || held.compareTo(expected.multiply(PHANTOM_BALANCE_RATIO)) >= 0) {
                continue;
            }
            // 보유 10분 미만 — 매수 직후 잔고 반영 지연 가능, 제외
            if (pos.getOpenedAt() != null
                    && Duration.between(pos.getOpenedAt(), Instant.now()).toMinutes() < PHANTOM_MIN_AGE_MINUTES) {
                continue;
            }

            suspectedThisCycle.add(pos.getId());
            int count = phantomDetectionCount.merge(pos.getId(), 1, Integer::sum);
            log.warn("[§15] 팬텀 포지션 의심 ({}/{}): posId={} {} DB보유={} 거래소보유={} sessionId={}",
                    count, PHANTOM_CONFIRM_COUNT, pos.getId(), pos.getCoinPair(),
                    pos.getSize(), held, pos.getSessionId());

            if (count >= PHANTOM_CONFIRM_COUNT) {
                reconcilePhantomPosition(pos, held);
                phantomDetectionCount.remove(pos.getId());
                suspectedThisCycle.remove(pos.getId());
            }
        }

        // 이번 주기에 팬텀으로 잡히지 않은 포지션의 카운터는 리셋 (일시적 잔고 흔들림 무시)
        phantomDetectionCount.keySet().retainAll(suspectedThisCycle);

        // §15-역방향: 거래소엔 코인이 있는데 DB는 미보유로 기록한 '추적 안 되는 잔고' 감지 (경고만)
        detectUntrackedBalances(heldByCurrency);
    }

    /**
     * §15-역 — 거래소 보유량이 DB 추적량을 초과하는 통화를 감지해 경고한다 (자동 처리 없음).
     *
     * <p>매수 체결이 실패로 오기록되면 코인은 거래소에 있는데 DB는 미보유로 알아 추적이 끊긴다.
     * dust·수동 입금과 구분하기 위해 <b>최근 24h 내 FAILED/CANCELLED 매수 주문이 있는 통화</b>에만,
     * 3회 연속 확인 + 6시간 쿨다운으로 텔레그램 경고를 보낸다.</p>
     */
    private void detectUntrackedBalances(Map<String, BigDecimal> heldByCurrency) {
        // DB 추적량 = OPEN(size>0) + CLOSING 포지션 합산 (진행 중 매도의 locked 코인 포함)
        Map<String, BigDecimal> trackedByCurrency = new HashMap<>();
        for (String status : List.of("OPEN", "CLOSING")) {
            for (PositionEntity p : positionRepository.findByStatus(status)) {
                if (p.getSize() != null && p.getSize().compareTo(BigDecimal.ZERO) > 0) {
                    trackedByCurrency.merge(currencyOf(p.getCoinPair()), p.getSize(), BigDecimal::add);
                }
            }
        }

        Set<String> suspected = ConcurrentHashMap.newKeySet();
        for (Map.Entry<String, BigDecimal> e : heldByCurrency.entrySet()) {
            String cur = e.getKey();
            if ("KRW".equals(cur)) continue;
            BigDecimal held = e.getValue();
            if (held == null || held.compareTo(BigDecimal.ZERO) <= 0) continue;

            BigDecimal tracked = trackedByCurrency.getOrDefault(cur, BigDecimal.ZERO);
            // 거래소 보유가 DB 추적량의 110% 이하면 정상 (수수료·반올림 여유) — 스킵
            if (held.compareTo(tracked.multiply(UNTRACKED_MARGIN_RATIO)) <= 0) continue;

            // 원인으로 의심되는 최근(24h) 매수 실패/취소 주문 — dust/수동입금과 구분
            OrderEntity culprit = findRecentFailedBuy(cur);
            if (culprit == null) continue;

            BigDecimal untracked = held.subtract(tracked);
            suspected.add(cur);
            int count = untrackedDetectionCount.merge(cur, 1, Integer::sum);
            log.warn("[§15-역] 추적 안 되는 잔고 의심 ({}/{}): {} 거래소보유={} DB추적={} 미추적={} (의심주문 orderId={})",
                    count, PHANTOM_CONFIRM_COUNT, cur, held, tracked, untracked, culprit.getId());

            if (count >= PHANTOM_CONFIRM_COUNT) {
                Instant last = untrackedAlertCooldown.get(cur);
                boolean cooled = last == null
                        || Duration.between(last, Instant.now()).toHours() >= UNTRACKED_ALERT_COOLDOWN_HOURS;
                if (cooled) {
                    untrackedAlertCooldown.put(cur, Instant.now());
                    log.error("[§15-역] 추적 안 되는 잔고 확정: {} 미추적 수량={}. 매수 체결이 실패로 오기록된 것으로 의심 — 수동 확인 필요 (orderId={}).",
                            cur, untracked, culprit.getId());
                    telegramService.sendCustomNotification(String.format(
                            "⚠️ 추적 안 되는 잔고 감지: %s%n" +
                            "거래소엔 코인이 있는데 DB는 미보유로 기록돼 있습니다 (미추적 ≈ %s).%n" +
                            "매수 체결이 실패로 오기록됐을 수 있어요 — 주문 %d 및 계좌를 확인하세요.",
                            cur, untracked.toPlainString(), culprit.getId()));
                }
            }
        }
        untrackedDetectionCount.keySet().retainAll(suspected);
    }

    /** 최근 24시간 내 해당 통화의 FAILED/CANCELLED 매수 주문 (가장 최근 1건) */
    private OrderEntity findRecentFailedBuy(String currency) {
        String coinPair = "KRW-" + currency;
        Instant from = Instant.now().minus(24, ChronoUnit.HOURS);
        return orderRepository.findByCreatedAtBetweenOrderByCreatedAtDesc(from, Instant.now()).stream()
                .filter(o -> coinPair.equalsIgnoreCase(o.getCoinPair()))
                .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                .filter(o -> "FAILED".equals(o.getState()) || "CANCELLED".equals(o.getState()))
                .findFirst().orElse(null);
    }

    /** "KRW-ADA" → "ADA" */
    private String currencyOf(String coinPair) {
        if (coinPair == null) return "";
        int i = coinPair.indexOf('-');
        return i >= 0 ? coinPair.substring(i + 1) : coinPair;
    }

    /**
     * 팬텀 포지션 청산 확정 — 거래소에서 코인이 이미 사라진(매도 체결됨) 포지션을 CLOSED 처리.
     * 실제 체결가를 알 수 없으므로 최선 추정가로 손익을 기록하고, 수동 확인 알림을 보낸다.
     */
    private void reconcilePhantomPosition(PositionEntity pos, BigDecimal exchangeHeld) {
        // 원자적 CLOSE — 동시 reconcile / executeSessionSell 과의 이중 처리 방지
        int closed = positionStateTransition.closeIfOpen(pos.getId(), Instant.now());
        if (closed == 0) {
            log.debug("[§15] 팬텀 포지션 이미 정리됨 — 스킵 (posId={})", pos.getId());
            return;
        }

        BigDecimal exitPrice = resolvePhantomExitPrice(pos);
        BigDecimal soldQty = pos.getSize();
        BigDecimal proceeds = soldQty.multiply(exitPrice);
        BigDecimal fee = proceeds.multiply(FEE_RATE);
        BigDecimal netProceeds = proceeds.subtract(fee);
        BigDecimal realizedPnl = netProceeds.subtract(soldQty.multiply(pos.getAvgPrice()));

        // closeIfOpen 은 status/closedAt 만 변경했으므로 나머지 손익 필드를 반영
        pos.setStatus("CLOSED");
        pos.setClosedAt(Instant.now());
        // 🔴 누적한다 (총괄 v1.157 §125-7) — 부분 매도로 이미 확정한 실현손익(주문 행 원천에도 있다)을 덮어 지우지 않는다.
        //    이 값은 확정분 + 남은 수량의 추정분이다. 추정분은 주문 행이 없어 전역 확정 손실 합(주문 원천)에 들어가지 않는다.
        final BigDecimal confirmedBefore = nzFee(pos.getRealizedPnl());
        pos.setRealizedPnl(confirmedBefore.add(realizedPnl));
        pos.setPositionFee(nzFee(pos.getPositionFee()).add(fee));   // 누적 (2026-10-14, 매도 확정과 같은 규칙)
        pos.setUnrealizedPnl(BigDecimal.ZERO);
        positionRepository.save(pos);

        final Long sessionId = pos.getSessionId();
        boolean hasOpenPosition = positionRepository
                .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, pos.getCoinPair(), "OPEN")
                .isPresent();
        // 잔액에는 추정 순입금을 두 자리로 반올림해 넣는다 (리뷰 2026-10-31, {@link BalanceAmounts}) — 매도 확정과 같은 규칙.
        final BigDecimal balanceCredit = BalanceAmounts.toBalance(netProceeds);
        // 🔴 같은 트랜잭션 안에서 갱신한다 (총괄 v1.157 §125-7) — 종전 apply(REQUIRES_NEW)는 입금만 독립 커밋돼, 이 확정이 롤백되면
        //    포지션은 OPEN 으로 남고 다음 주기 재확정에서 같은 추정 순입금이 두 번 들어갔다(실제 PG ③). 정산과 같은 applyWithin 규칙.
        balanceUpdater.applyWithin(sessionId, s -> {
            BigDecimal newAvailableKrw = s.getAvailableKrw().add(balanceCredit);
            s.setAvailableKrw(newAvailableKrw);
            if (!hasOpenPosition) {
                s.setTotalAssetKrw(newAvailableKrw);
            } else {
                s.setTotalAssetKrw(s.getTotalAssetKrw().subtract(fee));
            }
        });

        log.warn("[§15] 팬텀 포지션 청산 확정 (추정가 기반): posId={} {} {}개 추정체결가={} 추정손익={} 수수료={} (거래소보유={}, 앞선 확정 실현손익={}). "
                        + "실제 체결가는 알 수 없어 추정값으로 기록 — 수동 확인 권장.",
                pos.getId(), pos.getCoinPair(), soldQty, exitPrice, realizedPnl, fee, exchangeHeld, confirmedBefore);

        telegramService.sendCustomNotification(String.format(
                "🔧 팬텀 포지션 자동 정리: 세션 %d %s%n" +
                "거래소엔 코인이 없는데 DB는 보유 중이던 포지션을 청산 처리했습니다.%n" +
                "추정 체결가 %s / 추정 손익 %s KRW (실제값과 다를 수 있어 확인 필요).",
                sessionId, pos.getCoinPair(),
                exitPrice.toPlainString(),
                realizedPnl.setScale(0, RoundingMode.HALF_UP).toPlainString()));
    }

    /** 팬텀 청산 추정 체결가: 최근 FILLED 매도가 → 손절가 → 최신 캔들 종가 → 평균단가 순 */
    private BigDecimal resolvePhantomExitPrice(PositionEntity pos) {
        // 1) 이 포지션의 가장 최근 FILLED 매도 체결가 (가장 신뢰도 높음)
        BigDecimal filledSell = orderRepository.findByPositionIdOrderByCreatedAtDesc(pos.getId()).stream()
                .filter(o -> "SELL".equalsIgnoreCase(o.getSide()))
                .filter(o -> "FILLED".equals(o.getState()) && o.getPrice() != null
                        && o.getPrice().compareTo(BigDecimal.ZERO) > 0)
                .map(OrderEntity::getPrice)
                .findFirst().orElse(null);
        if (filledSell != null) return filledSell;

        // 2) 손절가 — 대부분의 팬텀은 손절 매도에서 발생하므로 합리적 근사
        if (pos.getStopLossPrice() != null && pos.getStopLossPrice().compareTo(BigDecimal.ZERO) > 0) {
            return pos.getStopLossPrice();
        }

        // 3) 최신 캔들 종가
        BigDecimal latestClose = latestCandleClose(pos);
        if (latestClose != null && latestClose.compareTo(BigDecimal.ZERO) > 0) return latestClose;

        // 4) 평균 단가 (최후 폴백 — 손익 0 근처로 기록)
        return pos.getAvgPrice();
    }

    private BigDecimal latestCandleClose(PositionEntity pos) {
        try {
            LiveTradingSessionEntity session = sessionRepository.findById(pos.getSessionId()).orElse(null);
            if (session == null || session.getTimeframe() == null) return null;
            List<MarketDataCacheEntity> candles = candleDataRepository.findCandles(
                    pos.getCoinPair(), session.getTimeframe(),
                    Instant.now().minus(7, ChronoUnit.DAYS), Instant.now());
            if (candles.isEmpty()) return null;
            return candles.get(candles.size() - 1).getClose();
        } catch (Exception e) {
            return null;
        }
    }

    /**
     * 고아 매수 포지션 주기 정리 — OPEN + size=0 포지션 중 FAILED/CANCELLED 매수가 확정된 것을 정리 (30초 주기)
     *
     * reconcileOnStartup()은 서버 시작 시 1회만 실행되므로,
     * 런타임 중 발생하는 FAILED 매수로 인한 고아 포지션은 이 스케줄러가 처리한다.
     * - FAILED/CANCELLED 매수 확정 + 활성 매수 없음 → 포지션 CLOSED + 세션 KRW 복원
     */
    @Scheduled(fixedDelay = 30_000)
    @Transactional
    public void reconcileOrphanBuyPositions() {
        // LIVE 세션 소속만 처리 — DYNAMIC 은 DynamicTradingService.reconcileDynamicOrphanBuyPositions() 가 처리
        List<PositionEntity> orphanPositions = positionRepository.findBySessionKindAndStatus("LIVE", "OPEN")
                .stream()
                .filter(pos -> pos.getSize() != null && pos.getSize().compareTo(BigDecimal.ZERO) <= 0)
                .toList();
        if (orphanPositions.isEmpty()) return;

        for (PositionEntity pos : orphanPositions) {
            List<OrderEntity> buyOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                    .toList();

            // 🔴 체결 없음이 확인된 매수만 전액 복원한다 (V87). 확인되지 않은 CANCELLED 는 체결됐을 수
            //    있으므로 진행 중과 같이 본다 — 재조회(OrderExecutionEngine)가 확인하면 다음 회차에 정리된다.
            boolean hasCancelledBuy = buyOrders.stream()
                    .anyMatch(OrderExecutionEngine::isConfirmedUnfilledBuy);
            boolean hasActiveBuy = buyOrders.stream()
                    .anyMatch(o -> ACTIVE_ORDER_STATES.contains(o.getState())
                            || OrderExecutionEngine.isUnconfirmedCancelledBuy(o));

            if (hasCancelledBuy && !hasActiveBuy) {
                // 정상 경로: FAILED/CANCELLED 주문에서 복원금액 확인
                // 원자적 CLOSE — executeSessionSell()과 동시 실행 시 이중 KRW 복원 방지
                int closed = positionStateTransition.closeIfOpen(pos.getId(), Instant.now());
                if (closed == 0) {
                    log.debug("고아 포지션 이미 정리됨, KRW 복원 스킵 (posId={})", pos.getId());
                    continue;
                }

                if (pos.getSessionId() != null) {
                    OrderEntity closedBuy = buyOrders.stream()
                            .filter(OrderExecutionEngine::isConfirmedUnfilledBuy)
                            .findFirst()
                            .orElse(null);
                    BigDecimal toRestore = restorableKrw(closedBuy, pos);
                    if (toRestore != null) {
                        final BigDecimal restoreAmount = toRestore;
                        balanceUpdater.apply(pos.getSessionId(),
                                s -> s.setAvailableKrw(s.getAvailableKrw().add(restoreAmount)));
                        log.info("고아 포지션 정리: KRW 복원 (posId={}, sessionId={}, 복원금액={})",
                                pos.getId(), pos.getSessionId(), restoreAmount);
                    }
                }
                log.warn("고아 포지션 정리 완료 (posId={}, coinPair={})", pos.getId(), pos.getCoinPair());

            } else if (!hasActiveBuy && buyOrders.isEmpty() && pos.getSessionId() != null) {
                // 예외 경로: 주문 엔티티가 아예 없는 경우 (async 스레드 DB 오류 등)
                // 포지션 생성 후 5분 이상 경과 시 orphan으로 간주하고 investedKrw 기준으로 복원
                boolean isOldEnough = pos.getOpenedAt() != null
                        && Duration.between(pos.getOpenedAt(), Instant.now()).toMinutes() >= 5;
                if (isOldEnough) {
                    pos.setStatus("CLOSED");
                    pos.setClosedAt(Instant.now());
                    positionRepository.save(pos);
                    if (pos.getInvestedKrw() != null) {
                        final BigDecimal investedKrw = pos.getInvestedKrw();
                        balanceUpdater.apply(pos.getSessionId(),
                                s -> s.setAvailableKrw(s.getAvailableKrw().add(investedKrw)));
                        log.warn("고아 포지션 정리 (주문 없음): KRW 복원 (posId={}, sessionId={}, 복원금액={})",
                                pos.getId(), pos.getSessionId(), investedKrw);
                    } else {
                        log.error("고아 포지션 정리 실패: investedKrw 없음 — KRW 복원 불가 (posId={}). 수동 확인 필요.", pos.getId());
                    }
                }
            }
        }
    }

    /**
     * 매도 주문 체결 확정 — 실제 체결가 기반 손익/수수료 계산 + 세션 KRW 복원
     * 멱등성 보장: 이미 CLOSED인 포지션은 중복 처리하지 않음
     */
    private static BigDecimal nzFee(BigDecimal v) {
        return v == null ? BigDecimal.ZERO : v;
    }

    /** 판별 불가 매도(V87 이전, 반영 표시 없음)를 가리는 정책 — 없으면(단위 시험) 종전대로 반영 표시만 본다. */
    @Autowired(required = false)
    private LegacySellPolicy legacySellPolicy;

    /**
     * 자동 반영 후보인 미반영 매도인가 (2026-10-19). 🔴 V87 이전의 반영 표시 없는 매도는 반영됐는지 판별할 수 없다 — 자동 반영하면 이미 반영된
     * 대금을 두 번 넣고 수량을 줄인다(격리 포지션이 CLOSING 이 될 때 재현). 사람이 격리 해제로 판정할 때까지 후보에서 뺀다.
     */
    private boolean autoApplicableSell(OrderEntity o) {
        if (!"SELL".equalsIgnoreCase(o.getSide()) || o.getSellAppliedAt() != null) return false;
        return legacySellPolicy == null || !legacySellPolicy.isUnverifiableLegacy(o);
    }

    private void finalizeSellPosition(PositionEntity pos, OrderEntity filledOrder) {
        // 멱등성 guard — reconcileOnStartup() + reconcileClosingPositions() 동시 호출 방어
        if ("CLOSED".equals(pos.getStatus())) {
            log.debug("finalizeSellPosition 스킵: 이미 CLOSED (posId={})", pos.getId());
            return;
        }
        // 🔴 마지막 방어선 (2026-10-19) — 판별 불가 매도는 자동 반영하지 않는다(대금 이중 반영 방지). 사람의 격리 해제를 기다린다.
        if (legacySellPolicy != null && legacySellPolicy.isUnverifiableLegacy(filledOrder)) {
            log.error("매도 확정 보류 — 판별 불가 매도(V87 이전·반영 표시 없음)는 자동 반영하지 않는다 — 격리 해제로 판정하라 (posId={}, orderId={})",
                    pos.getId(), filledOrder.getId());
            return;
        }
        // ⚠️ 체결가가 확정되지 않은 주문은 finalize 하지 않는다 (방어선 2).
        //    과거: fillPrice = pos.getAvgPrice() 로 대체 → realizedPnl 이 항상 -매도수수료로
        //    기록되는 "가짜 본전" 버그(2026-05-31 실전 로그 분석에서 포지션 146건 확인).
        //    보류하면 포지션이 OPEN 으로 남아 다음 reconcile(10s)에서 실제 체결가로 재시도된다.
        BigDecimal fillPrice = filledOrder.getPrice();
        if (fillPrice == null) {
            log.warn("매도 체결가 미확정 — finalize 보류, 다음 reconcile 재시도 (posId={}, orderId={})",
                    pos.getId(), filledOrder.getId());
            return;
        }
        // 🔴 **이 매도를 반영할 권한을 먼저 얻는다** (2026-10-13, 실제 재시작 시험 S7 에서 발견). 재기동 직후 기동 복구와
        //    5초 청산 확정이 같은 CLOSING 포지션을 50ms 간격으로 각각 확정해 LIVE 대금이 두 번 들어갔다
        //    (잔액 12,935.59, 맞는 값 9,997.06). 조건부 표시(sell_applied_at IS NULL → now)를 먼저 쓰고 1행을 받은 쪽만
        //    확정한다 — 상대는 이 행 잠금을 기다렸다가 0행을 받는다. 포지션·대금과 같은 트랜잭션이라 함께 롤백된다.
        if (orderRepository.markSellApplied(filledOrder.getId(), Instant.now()) == 0) {
            log.info("매도 확정 건너뜀 — 다른 경로가 이 매도를 이미 반영했다 (posId={}, orderId={})",
                    pos.getId(), filledOrder.getId());
            return;
        }
        BigDecimal soldQty = filledOrder.getFilledQuantity() != null
                ? filledOrder.getFilledQuantity() : pos.getSize();

        // 🔴 거래소 보고 대금·수수료를 쓴다 (2026-10-14) — 없으면 추정하고 출처를 남긴다. 쓴 값은 주문의 반영값으로
        //    기록해, 뒤늦은 보고·정정은 정산이 그 차이만 반영한다.
        OrderSettlementService.SellAmounts amounts =
                OrderSettlementService.SellAmounts.of(filledOrder, soldQty, fillPrice, FEE_RATE);
        BigDecimal proceeds = amounts.funds();
        BigDecimal fee = amounts.fee();
        BigDecimal netProceeds = amounts.net();
        BigDecimal realizedPnl = netProceeds.subtract(soldQty.multiply(pos.getAvgPrice()));
        OrderSettlementService.recordSellApplied(orderRepository, filledOrder, amounts);

        // 부분 체결 후 취소(D-3): 판 수량이 포지션 전체보다 적으면 잔여 수량은 여전히 보유 중이다.
        // 전체 CLOSED로 확정하면 안 팔린 코인이 추적에서 사라지므로, 잔여분을 남기고 OPEN 유지한다.
        boolean isPartial = soldQty.compareTo(pos.getSize()) < 0;
        if (isPartial) {
            pos.setSize(pos.getSize().subtract(soldQty));
            pos.setRealizedPnl(pos.getRealizedPnl().add(realizedPnl));
            pos.setPositionFee(pos.getPositionFee().add(fee));
            pos.setStatus("OPEN");
            pos.setClosingAt(null);
        } else {
            // 🔴 앞 부분 매도 손익에 더한다 (총괄 v1.155 §4-1, 2026-11-12) — 덮어쓰면 부분 매도 뒤 최종 매도가 앞 다리 손익을
            //    지워 연속 손실·성과가 마지막 다리만 본다(실제 PG: −1,000.50 + −2,000 이 −2,000 으로, 손실→이익이면 이익으로).
            pos.setRealizedPnl(nzFee(pos.getRealizedPnl()).add(realizedPnl));
            // 🔴 덮어쓰지 않고 더한다 (2026-10-14, DYNAMIC 2026-09-07 수정과 같은 규칙) — 덮어쓰면 매수 때 기록한 수수료가
            //    사라져 position_fee 가 매도분만 담는다.
            pos.setPositionFee(nzFee(pos.getPositionFee()).add(fee));
            pos.setUnrealizedPnl(BigDecimal.ZERO);
            pos.setStatus("CLOSED");
            pos.setClosedAt(Instant.now());
        }
        positionRepository.save(pos);

        if (pos.getSessionId() != null) {
            final Long sessionId = pos.getSessionId();
            // 잔여 포지션 유무 — 부분 체결이면 이 포지션 자체가 잔존하므로 항상 true
            boolean hasOpenPosition = isPartial || positionRepository
                    .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, pos.getCoinPair(), "OPEN")
                    .isPresent();

            // 🔴 대금은 확정과 **같은 트랜잭션**에서 넣는다 (2026-10-13). 종전 REQUIRES_NEW 는 대금만 따로 커밋돼, 확정이
            //    롤백되면(포지션·반영 표시가 되돌아감) 다음 시도가 대금을 또 넣었다. 바깥은 이 세션 행을 먼저 쓰지
            //    않으므로 같은 트랜잭션 갱신이 안전하다(§8).
            //    🔴 잔액에는 순입금을 두 자리로 반올림해 넣는다 (리뷰 2026-10-31, {@link BalanceAmounts}) — 실현손익은 8자리 그대로.
            final BigDecimal balanceCredit = amounts.balanceCredit();
            balanceUpdater.applyWithin(sessionId, s -> {
                BigDecimal newAvailableKrw = s.getAvailableKrw().add(balanceCredit);
                s.setAvailableKrw(newAvailableKrw);
                if (!hasOpenPosition) {
                    s.setTotalAssetKrw(newAvailableKrw);
                } else {
                    s.setTotalAssetKrw(s.getTotalAssetKrw().subtract(fee));
                }
            });
            log.info("매도 체결 확정 (sessionId={}, posId={}, partial={}): {} {}개 @ {} 손익={} 수수료={}",
                    sessionId, pos.getId(), isPartial, pos.getCoinPair(),
                    soldQty, fillPrice, realizedPnl, fee);
            telegramService.bufferTradeEvent(
                    TelegramNotificationService.sessionLabel("LIVE", sessionId), pos.getCoinPair(), "SELL",
                    fillPrice, soldQty, fee, realizedPnl, isPartial ? "전략 매도(부분체결)" : "전략 매도");

            // §14 drift 기록 — 청산 트리거 시점 가격(order.signalPrice) vs 실제 체결가.
            // 과거엔 매수 평균단가를 기준가로 써서 slippage가 포지션 손익률 전체로 기록되는
            // 버그가 있었다(2026-07-08, DriftAlert 오탐 — 손실 0.5%↑ 매도 1건이 7일간 매시간 알림).
            // signalPrice 미보존 주문(V54 이전 생성분)은 record()가 생략 처리한다.
            sessionRepository.findById(sessionId).ifPresent(s ->
                executionDriftTracker.record(
                        sessionId, pos.getSessionKind(), pos.getCoinPair(), s.getStrategyType(),
                        "SELL", filledOrder.getSignalPrice(), fillPrice, Instant.now()));
        }
    }

    private LiveTradingSessionEntity getSessionOrThrow(Long sessionId) {
        return sessionRepository.findById(sessionId)
                .orElseThrow(() -> new SessionNotFoundException(sessionId));
    }

    /**
     * WebSocket 실시간 시세 이벤트 핸들러 — 코인별 5초 throttle 손절 체크
     *
     * WS 콜백 스레드(upbit-ws-scheduler)에서 직접 DB 접근하면 ping/pong 스케줄링이 지연될 수 있으므로
     * ApplicationEventPublisher → @Async("marketDataExecutor") 패턴으로 디커플링.
     *
     * <p>2026-11-12 (총괄 v1.153 F): 이벤트 수신·실행기 접수는 {@link RealtimeProtectionDispatcher} 가 한다(같은 marketDataExecutor 스레드에서
     * 이 메서드를 프록시로 부른다). 실행기 포화의 접수 거절이 발행 쪽·다른 리스너로 번지지 않게 하려는 것이다. 처리 내용·트랜잭션은 그대로다.</p>
     */
    @Transactional
    public void onRealtimePriceEvent(RealtimePriceEvent event) {
        try {
        doOnRealtimePriceEvent(event);
        } catch (Exception e) {
            log.error("[onRealtimePriceEvent] 처리 중 예외 발생 — coinCode={}, price={}", event.getCoinCode(), event.getPrice(), e);
        }
    }

    private void doOnRealtimePriceEvent(RealtimePriceEvent event) {
        String coinCode = event.getCoinCode();
        BigDecimal price = event.getPrice();
        long now = System.currentTimeMillis();

        // 🔴 N02 (2026-11-01): 관측 시각이 유효기간을 넘은 가격은 현재가가 아니다 — 시세 장부와 같은 정의(MarkPriceBook).
        //    이력·점검 간격·SL 점검 시각을 남기기 전에 버린다. 낡은 체결가로 손절 매도를 내거나 TP 를 올리지 않는다.
        if (markPriceBook != null && markPriceBook.isStale(event.getObservedAt(), Instant.now())) {
            log.debug("낡은 실시간 시세 무시: {} {} 관측 {}", coinCode, price, event.getObservedAt());
            return;
        }

        // 🔴 N16 (2026-11-05): 가격이 아닌 값(null·0·음수)은 버린다 — 시세 장부와 같은 정의({@link MarkPriceBook#isPrice}).
        //    0 은 '손절가 이하'로 읽혀 보호 매도를 냈고, null 은 이력·점검 시각을 오염시켜 다음 정상 가격의 점검을 막거나 가렸다.
        //    운영 웹소켓 파서는 체결가가 없는 ticker 를 0 으로 메운다. 이력·점검 간격·SL 점검 시각을 남기기 전에 버린다.
        if (!MarkPriceBook.isPrice(price)) {
            log.warn("가격이 아닌 실시간 시세 무시: {} {} 관측 {} 출처 {}", coinCode, price, event.getObservedAt(), event.getSource());
            return;
        }

        // 1. 가격 이력 업데이트 (throttle 전 — 항상 기록)
        updatePriceHistory(coinCode, price, now);

        // 2. 급등/급락 감지
        BigDecimal spikeRate = calcSpikeRate(coinCode, now);
        boolean spikeDown = spikeRate.compareTo(SPIKE_DOWN_THRESHOLD) <= 0;
        boolean spikeUp   = spikeRate.compareTo(SPIKE_UP_THRESHOLD) >= 0;

        // 3. throttle — 급등락 시 1초, 평상시 5초. 단, 남은 보호선을 실제 손절 판정 규칙대로 처음 발동하는 유효 시세는
        //    간격과 무관하게 한 번 점검한다(v1.155 §4-2 → v1.157 §125: 근사선 조기 점검이 실제 첫 발동을 소비하지 않는다).
        boolean firstCross = rtProtect.firstHit(coinCode, price);
        if (firstCross) {
            log.info("보호선 첫 발동 — 점검 간격과 무관하게 점검: {} {}", coinCode, price);
        } else if (spikeDown || spikeUp) {
            Long lastSpike = spikeCheckLastMs.get(coinCode);
            if (lastSpike != null && now - lastSpike < SPIKE_CHECK_INTERVAL_MS) return;
            spikeCheckLastMs.put(coinCode, now);
            log.info("급{}락 감지: {} {}%/30s",
                    spikeDown ? "하" : "상", coinCode, spikeRate.setScale(2, RoundingMode.HALF_UP));
        } else {
            Long lastMs = rtStopLossLastCheckMs.get(coinCode);
            if (lastMs != null && now - lastMs < RT_STOPLOSS_CHECK_INTERVAL_MS) return;
        }
        rtStopLossLastCheckMs.put(coinCode, now);

        List<LiveTradingSessionEntity> sessions = sessionRepository.findByStatus("RUNNING");
        RealtimeProtectLines.Collector nextLines = rtProtect.collector();   // 이번 점검 뒤에도 OPEN 으로 남는 포지션의 손절 판정 입력
        for (LiveTradingSessionEntity session : sessions) {
            if (!coinCode.equals(session.getCoinPair())) continue;

            Optional<PositionEntity> openPos = positionRepository
                    .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", session.getId(), coinCode, "OPEN");
            if (openPos.isEmpty()) continue;

            PositionEntity pos = openPos.get();
            if (pos.getAvgPrice() == null || pos.getAvgPrice().compareTo(BigDecimal.ZERO) <= 0) continue;

            BigDecimal pnlPct = RealtimeProtectLines.pnlPct(price, pos.getAvgPrice());

            BigDecimal stopLossPct = session.getStopLossPct() != null
                    ? session.getStopLossPct() : exitConfig().getStopLossPct();

            // §9 SL 점검 시각 기록
            recordSlCheck(session.getId());

            // 기존 손절 체크 (stopLossPrice 절대가 우선, 없으면 stopLossPct %) — 첫 발동 판단과 같은 메서드(v1.157 §125)
            boolean slTriggered = RealtimeProtectLines.stopHit(price, pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct);

            if (slTriggered) {
                // O3 (2026-11-07 총괄 v1.134): REST 폴백 시세도 이 처리기를 지난다 — 출처를 단정하지 않는 '실시간 손절'.
                log.warn("실시간 손절 발동: sessionId={}, {}, 손익={}%",
                        session.getId(), coinCode, pnlPct);
                // 🔴 알림은 청산 성공 뒤에만 (2026-10-07) — 폴링 경로와 같은 이유다.
                if (executeSessionSell(session, pos, price, "실시간 손절 — 손익률 " + pnlPct + "%",
                        ExitReason.STOP_LOSS)) {
                    telegramService.notifyStopLoss(coinCode, pnlPct.doubleValue(), session.getId());
                } else {
                    // 매도 실패 — 계속 보유. 이미 발동 구간이라 다음 시세는 첫 발동이 아니고 종전 간격대로 다시 점검한다(유계).
                    nextLines.add(pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct, null);
                }
                continue;
            }
            // LIVE 실시간 처리기는 익절로 매도하지 않는다(익절가는 아래 트레일링만) — 손절 판정 입력만 남긴다.
            nextLines.add(pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct, null);

            // 급락 처리 — 2026-08-06 제거. SL을 좁히지 않는다.
            //
            // 이전에는 급락 + 손실 중이면 현재가 기준 trailingSlMargin(0.3%)으로 SL을 단방향
            // 조였다. 위 BLACK_SWAN ratchet과 동일한 구조적 오류이며, 마진이 0.3%로 훨씬 좁아
            // 실질적으로 **급락을 감지한 순간 다음 틱에 강제청산**을 예약하는 동작이었다.
            // 급락 중 반등으로 회복될 포지션까지 바닥에서 확정 손실로 만든다.
            //
            // 하락 방어는 진입 시점에 확정된 SL이 담당한다(위 손절 체크가 매 틱 평가). 급등 시
            // TP 트레일링은 이익을 잠그는 반대 방향이라 그대로 유지한다.
            if (spikeDown && pnlPct.compareTo(BigDecimal.ZERO) < 0) {
                log.warn("급락 감지 (sessionId={}, {}): 손익={}% — SL 유지 {} (조임 없음)",
                        session.getId(), coinCode, pnlPct, pos.getStopLossPrice());
            }

            // TP 트레일링 (단방향 ratchet, 고점 추적) — 2026-09-08 부터 세 엔진 공용
            // ExitRuleChecker.updateTrailingStops 를 쓴다.
            //
            // 그 전에는 여기서 `spikeUp`(30초 +2.0%) 에 걸린 틱에서만 자체 공식으로 TP 를
            // 올렸다. PAPER 는 수익이면 매 틱 올렸으므로, 완만하게 오르는 포지션은
            // LIVE 에서만 TP 가 고정된 채로 남았다 — 같은 전략이 엔진마다 다르게 청산됐다.
            // 급등 판정은 위 throttle(급등락 1초 / 평상시 5초)에만 계속 쓰인다.
            if (pos.getEntryPrice() != null && pos.getTakeProfitPrice() != null) {
                var updatedLevels = riskManagementService.getExitRuleChecker().updateTrailingStops(
                        price, pos.getEntryPrice(),
                        pos.getStopLossPrice(), pos.getTakeProfitPrice());
                if (updatedLevels.getTakeProfitPrice().compareTo(pos.getTakeProfitPrice()) != 0) {
                    log.info("TP 트레일링: sessionId={}, {} TP {} → {}",
                            session.getId(), coinCode,
                            pos.getTakeProfitPrice(), updatedLevels.getTakeProfitPrice());
                    pos.setTakeProfitPrice(updatedLevels.getTakeProfitPrice());
                    positionRepository.save(pos);
                }
            }
        }
        nextLines.store(coinCode);
    }

    private void updatePriceHistory(String coin, BigDecimal price, long nowMs) {
        Deque<PriceSnapshot> history = priceHistory.computeIfAbsent(coin, k -> new ArrayDeque<>());
        synchronized (history) {
            history.addLast(new PriceSnapshot(nowMs, price));
            // TTL 초과 항목 제거
            PriceSnapshot first;
            while ((first = history.peekFirst()) != null && nowMs - first.timestampMs > SPIKE_HISTORY_TTL_MS) {
                history.pollFirst();
            }
        }
    }

    private BigDecimal calcSpikeRate(String coin, long nowMs) {
        Deque<PriceSnapshot> history = priceHistory.get(coin);
        if (history == null) return BigDecimal.ZERO;

        synchronized (history) {
            if (history.size() < 2) return BigDecimal.ZERO;

            PriceSnapshot latest = history.peekLast();
            PriceSnapshot windowStart = null;
            for (PriceSnapshot snap : history) {
                if (nowMs - snap.timestampMs <= SPIKE_WINDOW_MS) {
                    windowStart = snap;
                    break;
                }
            }
            if (windowStart == null || windowStart == latest) return BigDecimal.ZERO;
            if (windowStart.price.compareTo(BigDecimal.ZERO) <= 0) return BigDecimal.ZERO;

            return latest.price.subtract(windowStart.price)
                    .divide(windowStart.price, 6, RoundingMode.HALF_UP)
                    .multiply(BigDecimal.valueOf(100));
        }
    }

    /**
     * RUNNING 세션의 구독 코인 목록에 맞게 WebSocket 구독을 갱신한다.
     * 세션 시작/정지/비상정지 및 서버 재시작 시 호출된다.
     */
    private void refreshWsSubscription() {
        if (wsClient == null) return;
        List<String> coins = sessionRepository.findByStatus("RUNNING").stream()
                .map(LiveTradingSessionEntity::getCoinPair)
                .distinct()
                .collect(Collectors.toList());
        // 실제 connect()/disconnect() 호출은 WsSubscriptionManager 가 DYNAMIC 소스와 합집합을
        // 계산해 단일 진실 소스로 수행한다 (직접 호출 시 서로의 구독을 지워버림).
        wsSubscriptionManager.updateSource("LIVE", coins);
    }

    private static final class PriceSnapshot {
        final long timestampMs;
        final BigDecimal price;
        PriceSnapshot(long ts, BigDecimal p) { this.timestampMs = ts; this.price = p; }
    }

    @Autowired(required = false)
    private CandleFreshnessGuard candleFreshnessGuard;

    @Autowired(required = false)
    private MarkPriceBook markPriceBook;

    /**
     * 캔들을 쓸 수 없는 회차의 청산 (2026-10-15 리뷰 7회차) — 정상 경로와 같은 순서(익절 → 시간 초과 → 손절), 같은 조건.
     * 현재가는 받은 지 기준(120초) 이내의 실시간 시세만 쓴다. 없으면 가격 기반 손절·익절은 판정하지 않고(낡은 값은 현재가가 아니다)
     * 시간 초과만 판정한다 — 시장가 매도라 가격이 필요 없다.
     *
     * @return 청산 매도를 시도했으면 true
     */
    boolean exitsWithoutCandles(LiveTradingSessionEntity session, String coinPair) {
        Long sessionId = session.getId();
        Optional<PositionEntity> openPos = positionRepository
                .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "OPEN");
        if (openPos.isEmpty()) return false;
        PositionEntity pos = openPos.get();
        BigDecimal price = markPriceBook == null ? null : markPriceBook.freshPrice(coinPair, Instant.now());
        BigDecimal pnlPct = price == null ? null : price.subtract(pos.getAvgPrice())
                .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP).multiply(BigDecimal.valueOf(100));
        String priceNote = price == null ? "유효한 현재가 없음" : "실시간 현재가 " + price;

        if (price != null && pos.getTakeProfitPrice() != null && price.compareTo(pos.getTakeProfitPrice()) >= 0) {
            log.info("익절 발동 — 캔들 없음, {} (sessionId={}): {} 익절가={}", priceNote, sessionId, coinPair, pos.getTakeProfitPrice());
            executeSessionSell(session, pos, price, "익절 발동(캔들 판정 불가 회차, " + priceNote + ") — 익절가 "
                    + pos.getTakeProfitPrice(), ExitReason.TAKE_PROFIT);
            return true;
        }
        if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
            long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
            log.warn("시간 초과 청산 — 캔들 없음, {} (sessionId={}): {} 보유 {}h ≥ {}h", priceNote, sessionId, coinPair,
                    heldHours, session.getMaxHoldHours());
            if (executeSessionSell(session, pos, price, String.format("시간 초과 청산(캔들 판정 불가 회차, %s) — 보유 %d시간 ≥ %d시간",
                    priceNote, heldHours, session.getMaxHoldHours()), ExitReason.TIME_STOP)) {
                telegramService.notifyTimeStop(coinPair, heldHours, session.getMaxHoldHours(),
                        pnlPct == null ? Double.NaN : pnlPct.doubleValue(), sessionId);
            }
            return true;
        }
        if (price == null) {
            log.warn("캔들 판정 불가 + 유효한 현재가 없음 — 가격 기반 손절·익절을 이 회차에 판정하지 못했다 (sessionId={}, {}, posId={})",
                    sessionId, coinPair, pos.getId());
            return false;
        }
        BigDecimal rawStopLoss = session.getStopLossPct() != null ? session.getStopLossPct() : exitConfig().getStopLossPct();
        boolean slTriggered = pos.getStopLossPrice() != null
                ? price.compareTo(pos.getStopLossPrice()) <= 0
                : pnlPct.compareTo(rawStopLoss.negate()) <= 0;
        if (slTriggered) {
            log.warn("손절 발동 — 캔들 없음, {} (sessionId={}): {} 손익률={}%", priceNote, sessionId, coinPair, pnlPct);
            if (executeSessionSell(session, pos, price, "손절 발동(캔들 판정 불가 회차, " + priceNote + ") -- 손익률 " + pnlPct + "%",
                    ExitReason.STOP_LOSS)) {
                telegramService.notifyStopLoss(coinPair, pnlPct.doubleValue(), sessionId);
            }
            return true;
        }
        return false;
    }

    /** 세션 거래 코인의 캔들 — 최신 완료 봉·결측 조건을 어기면 빈 목록(판정 불가). BTC 관문 캔들에는 쓰지 않는다. */
    private List<Candle> freshCandles(String coinPair, String timeframe, List<Candle> candles) {
        return candleFreshnessGuard == null ? candles : candleFreshnessGuard.filter("LIVE", coinPair, timeframe, candles, judgeNow());
    }

    /**
     * LIVE 판단 시각 (총괄 v1.154 §5 B01, 2026-11-12) — 공통 시계({@link EntryClock}), 운영 기본은 시스템 UTC 라 동작 같다.
     * 쓰는 곳은 세 접점뿐: 캔들 조회 상한({@link #loadRecentCandles}), 캔들 최신성 관문({@link #freshCandles}), 신호 매도 최소 보유 시간.
     * DB 감사·주문·체결 시각, 실시간 손절 throttle, 시간 손절·DYNAMIC 은 실제 시각 그대로다.
     */
    private Instant judgeNow() {
        return entryClock != null ? entryClock.now() : Instant.now();
    }

    /**
     * BTC 급락 관문 — BTC 캔들이 없거나 낡으면 판정 불가({@link BtcMarketGuard.Result#unknown}). BTC 세션은 이미 최신성을 거른 자기
     * 캔들을 쓴다(낡았으면 빈 목록 → 판정 불가). 이 엔진은 진행 중 봉까지 넣어 매 틱 판정한다(종전과 같다).
     */
    private BtcMarketGuard.Result btcMarketGate(String coinPair, String timeframe, List<Candle> ownCandles) {
        List<Candle> btc = "KRW-BTC".equals(coinPair) ? ownCandles : fetchRecentCandles("KRW-BTC", timeframe);
        return candleFreshnessGuard == null
                ? CandleFreshnessGuard.btcGate(timeframe, btc, btc, Instant.now())
                : candleFreshnessGuard.btcGate("LIVE", timeframe, btc, btc);
    }

    private List<Candle> fetchRecentCandles(String coinPair, String timeframe) {
        // 틱 스코프가 열려 있으면 같은 (코인, 타임프레임) 은 틱당 1회만 DB를 친다.
        // 스코프 밖(웹소켓 콜백 등)에서는 종전대로 매번 조회한다 — 동작은 같다.
        return TickCandleCache.get(coinPair, timeframe, () -> loadRecentCandles(coinPair, timeframe));
    }

    private List<Candle> loadRecentCandles(String coinPair, String timeframe) {
        Instant to = judgeNow();   // B01 접점 ① 캔들 조회 상한 (v1.154 §5)
        Instant from = to.minus(CANDLE_LOOKBACK * TimeframeUtils.toMinutes(timeframe), ChronoUnit.MINUTES);

        return candleDataRepository.findCandles(coinPair, timeframe, from, to).stream()
                .map(c -> Candle.builder()
                        .time(c.getTime()).open(c.getOpen()).high(c.getHigh())
                        .low(c.getLow()).close(c.getClose()).volume(c.getVolume())
                        .build())
                .toList();
    }

    /**
     * 전략 로그용 지표 스냅샷 JSON. 스키마 변경 없이 기존 {@code indicators_json}(jsonb) 컬럼을
     * 재사용해 운영 테스트 분석에 필요한 컨텍스트(닫힌 캔들 기준 여부, 당시 ADX/ATR, EMA200 통과)를
     * 함께 남긴다.
     */
    private String buildIndicatorsJson(List<Candle> candles, Instant closedCandleTime,
                                       boolean lastCandleClosed, boolean ema200Pass) {
        try {
            BigDecimal adx = IndicatorUtils.adx(candles, 14);
            BigDecimal atr = IndicatorUtils.atr(candles, 14);
            return String.format(java.util.Locale.ROOT,
                    "{\"closedCandleBased\":true,\"lastCandleClosed\":%b,\"closedCandleTime\":\"%s\","
                    + "\"adx14\":%s,\"atr14\":%s,\"ema200Pass\":%b}",
                    lastCandleClosed, closedCandleTime,
                    adx != null ? adx.toPlainString() : "null",
                    atr != null ? atr.toPlainString() : "null",
                    ema200Pass);
        } catch (Exception e) {
            log.debug("지표 스냅샷 JSON 생성 실패 (sessionId 무관): {}", e.getMessage());
            return null;
        }
    }

    // ── Discord ALERT 헬퍼 ─────────────────────────────────────────────────────

    /** 거래소 DOWN → 비상 정지 Discord ALERT 전송 */
    private void sendDiscordEmergencyStopAlert(String reason, List<String> sessionSummaries) {
        if (discordClient == null) return;
        try {
            String sessionList = sessionSummaries.isEmpty() ? "없음"
                    : sessionSummaries.stream().map(s -> "• " + s).collect(Collectors.joining("\n"));
            com.fasterxml.jackson.databind.node.ObjectNode embed = discordClient.embed(
                    "🚨 거래소 통신 오류 — 비상 정지",
                    "Upbit 연결 오류로 모든 세션이 비상 정지되었습니다.\n복구 후 자동 재시작됩니다.",
                    DiscordWebhookClient.COLOR_RED);
            discordClient.addField(embed, "사유", reason, false);
            discordClient.addField(embed, "정지된 세션 (" + sessionSummaries.size() + "개)", sessionList, false);
            discordClient.addField(embed, "시각", KST_FMT.format(Instant.now()) + " KST", true);
            discordClient.sendEmbed("ALERT", embed, "EXCHANGE_DOWN");
        } catch (Exception e) {
            log.warn("Discord 비상정지 알림 전송 실패: {}", e.getMessage());
        }
    }

    /** 거래소 복구 → 세션 재시작 Discord ALERT 전송 */
    private void sendDiscordRecoveryAlert(List<String> restarted, List<String> failed) {
        if (discordClient == null) return;
        try {
            boolean hasFailures = !failed.isEmpty();
            String title = hasFailures ? "⚠️ 거래소 복구 — 일부 세션 재시작 실패" : "✅ 거래소 복구 — 세션 자동 재시작 완료";
            int color = hasFailures ? DiscordWebhookClient.COLOR_YELLOW : DiscordWebhookClient.COLOR_GREEN;
            com.fasterxml.jackson.databind.node.ObjectNode embed = discordClient.embed(title,
                    "Upbit 연결이 복구되어 비상 정지 세션을 재시작했습니다.", color);
            if (!restarted.isEmpty()) {
                discordClient.addField(embed, "✅ 재시작 완료 (" + restarted.size() + "개)",
                        restarted.stream().map(s -> "• " + s).collect(Collectors.joining("\n")), false);
            }
            if (hasFailures) {
                discordClient.addField(embed, "❌ 재시작 실패 (" + failed.size() + "개)",
                        failed.stream().map(s -> "• " + s).collect(Collectors.joining("\n")), false);
            }
            discordClient.addField(embed, "시각", KST_FMT.format(Instant.now()) + " KST", true);
            discordClient.sendEmbed("ALERT", embed, "EXCHANGE_RECOVERED");
        } catch (Exception e) {
            log.warn("Discord 복구 알림 전송 실패: {}", e.getMessage());
        }
    }



    /**
     * REST 시세의 체결 시각 — 응답에 없으면 {@link Instant#EPOCH}(신선하지 않음). 🔴 받은 시각으로 메우지 않는다: 체결이 드문 코인의
     * 낡은 체결가를 다시 받은 것을 신선한 가격으로 인정하게 된다(2026-10-15 리뷰 8회차 후속).
     */
    private static Instant restTradeTime(Map<String, Object> ticker) {
        Instant t = RealtimePriceEvent.tradeTime(ticker);
        return t != null ? t : Instant.EPOCH;
    }
    private EvaluationAttemptGate.Decision evaluationDecision(LiveTradingSessionEntity session, String coin, Instant closed) {
        if (evaluationAttemptGate == null) return EvaluationAttemptGate.Decision.LEGACY;
        EvaluationAttemptGate.Decision decision=evaluationAttemptGate.decide(()->new EvaluationAttemptLedger.Key(
                EvaluationAttemptLedger.Engine.LIVE, EvaluationAttemptLedger.Mode.REAL, session.getId(), session.getStartedAt(),
                rulesetRegistry.hashFor(session),coin,session.getTimeframe(),closed));
        if (!decision.permits()) log.warn("Evaluation attempt blocked: engine=LIVE sid={} coin={} decision={}",session.getId(),coin,decision);
        return decision;
    }

}
=======
package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.LiveTradingStartRequest;
import com.cryptoautotrader.api.dto.MultiStrategyLiveTradingRequest;
import com.cryptoautotrader.api.dto.PerformanceSummaryResponse;
import com.cryptoautotrader.api.exception.SessionNotFoundException;
import com.cryptoautotrader.api.exception.SessionStateException;
import com.cryptoautotrader.api.dto.OrderRequest;
import com.cryptoautotrader.api.dto.TradingStatusResponse;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.entity.MarketDataCacheEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyConfigRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.util.TimeframeUtils;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.IndicatorUtils;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.api.util.TradingConstants;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.event.EventListener;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.scheduling.annotation.Async;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.cryptoautotrader.core.metrics.MetricsCalculator;
import com.cryptoautotrader.core.metrics.PerformanceReport;
import com.cryptoautotrader.core.model.OrderSide;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.regime.MarketRegimeDetector;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.RiskCheckResult;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.core.selector.Ema200RegimeGate;
import com.cryptoautotrader.core.selector.RangeRegimeGate;

import com.cryptoautotrader.api.discord.DiscordWebhookClient;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient;
import com.cryptoautotrader.exchange.upbit.dto.AccountResponse;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.api.util.TickCandleCache;

/**
 * 실전 매매 서비스 -- 다중 세션 지원
 * - 각 세션: 특정 종목 + 전략 + 타임프레임 + 투자금액 조합
 * - 최대 5개 동시 세션
 * - 세션별 시작/정지/비상정지
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class LiveTradingService {

    private static final int MAX_CONCURRENT_SESSIONS = 10;
    // 백테스트(BacktestEngine.MAX_LOOKBACK=500)와 동일하게 맞춰 백테스트·실거래 신호 괴리를 줄인다.
    private static final int CANDLE_LOOKBACK = TradingConstants.CANDLE_LOOKBACK;

    private static final BigDecimal FEE_RATE = TradingConstants.FEE_RATE;

    // ExitRuleConfig는 DB에서 동적 로드 — exitConfig() 메서드 사용

    // §11: BLOCKED 전략 목록은 StrategyLiveStatusRegistry 로 이전 — 필드 제거
    private static final List<String> ACTIVE_ORDER_STATES = TradingConstants.ACTIVE_ORDER_STATES;

    /**
     * 활성이지만 <b>취소할 수 없는</b> 상태 (V84) — 거래소 주문번호가 없다.
     *
     * <p>자금·슬롯은 점유한다(접수됐을 수 있으므로). 해소는 식별자 조회가 담당한다.</p>
     */
    private static final List<String> NON_CANCELLABLE_STATES =
            List.of("INTENT_READY", "SUBMITTING", "UNKNOWN");

    /**
     * 매수 예약의 트랜잭션 경계 (V85).
     *
     * <p>🔴 평가 스케줄러는 {@code @Transactional} 없이 돈다(2026-03-17 에 한 세션의 예외가 다른
     * 세션을 롤백시키지 않도록 떼어냈다). 그래서 예약 구간의 경계를 <b>여기서</b> 만든다 —
     * {@code @Transactional} 메서드로 쪼개면 자기 호출이 프록시를 우회해 조용히 무시된다.</p>
     *
     * <p>{@code REQUIRES_NEW} 다. 이 구간은 평가의 다른 작업과 생사를 같이할 이유가 없고, 계좌
     * 잠금을 <b>가능한 짧게</b> 쥐어야 다른 세션의 예약이 오래 기다리지 않는다.</p>
     */
    private org.springframework.transaction.support.TransactionTemplate reservationTx;

    @org.springframework.beans.factory.annotation.Autowired
    private org.springframework.transaction.PlatformTransactionManager reservationTxManager;

    @jakarta.annotation.PostConstruct
    void initReservationTx() {
        this.reservationTx = new org.springframework.transaction.support.TransactionTemplate(
                reservationTxManager);
        this.reservationTx.setPropagationBehavior(
                org.springframework.transaction.TransactionDefinition.PROPAGATION_REQUIRES_NEW);
    }

    /** StatefulStrategy(COMPOSITE/Grid 등) 세션별 독립 인스턴스 — 다중 세션 간 상태 오염 방지 */
    private final Map<Long, com.cryptoautotrader.strategy.Strategy> sessionStatefulStrategies = new ConcurrentHashMap<>();

    /**
     * 세션별 마지막으로 전략을 평가한 "닫힌 캔들" 시각.
     * 60초 스케줄로 같은 미완성 캔들을 반복 평가하지 않도록, 새 닫힌 캔들이 생긴 경우에만
     * 전략 신호를 평가한다(H1이면 1시간 1회, M15면 15분 1회). 손절/익절/서킷브레이커 감시는
     * 매 tick(60초) 그대로 수행된다.
     */
    private final Map<Long, Instant> lastEvaluatedClosedCandle = new ConcurrentHashMap<>();

    /** v1.152 D: 닫힌 봉 판정용 공통 시계(PAPER·회차와 같은 EntryClock). 없으면 시스템 시각. */
    @org.springframework.beans.factory.annotation.Autowired(required = false)
    private EntryClock entryClock;

    /** 낙폭 경고 쿨다운: 세션별 마지막 DRAWDOWN_WARNING 전송 시각 (30분 쿨다운) */
    private final Map<Long, Instant> lastDrawdownWarning = new ConcurrentHashMap<>();
    private static final long DRAWDOWN_WARNING_COOLDOWN_MIN = 30;

    /** WebSocket 실시간 손절 — 코인별 마지막 체크 시각 (5초 throttle) */
    private final Map<String, Long> rtStopLossLastCheckMs = new ConcurrentHashMap<>();
    private static final long RT_STOPLOSS_CHECK_INTERVAL_MS = 5_000;

    /**
     * 전략 SELL 신호로 청산하기 위한 최소 보유 시간 (분).
     * 진입 직후 SELL 신호(예: histDecreasing)로 동가 청산 → 수수료만 손실되는 패턴 방지.
     * SL/TP 도달은 이 가드와 무관하게 항상 작동한다.
     */
    private static final long MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit();
    /** 전략 SELL 신호 최소 수익률 가드: 이 미만이면 SELL 무시 (수수료+노이즈 본전 청산 방지). SL/TP/트레일링은 항상 동작. */
    private static final BigDecimal MIN_PNL_PCT_FOR_SIGNAL_EXIT =
            ExitRuleConfig.defaults().getMinPnlPctForSignalExit();
    /**
     * 손실 탈출 임계: PnL이 이 값보다 낮으면(더 큰 손실) 본전 청산 가드를 우회해 전략 SELL 허용.
     * 노이즈 차단(본전 근처)은 유지하되, 손실이 누적되는 동안 전략의 조기 탈출 신호까지
     * 막아 SL까지 손실이 확대되는 구조를 방지한다.
     * (근거: 30일 분석 2026-06-30 — -1.8% 손실 중 STRONG_SELL 차단 → SL 대기로 손실 확대)
     *
     * <p>2026-08-18: 값을 −1.00 에서 −0.30 으로 상향하면서, 네 군데에 흩어져 있던 상수를
     * {@link ExitRuleConfig}(백테스트·모의·실전 공통 기본값) 하나로 모았다. 값이 갈리면
     * 백테스트 수치가 실전 거동을 반영하지 못한다 — 상향 근거는 그 필드 javadoc 참조.</p>
     */
    private static final BigDecimal LOSS_ESCAPE_THRESHOLD =
            ExitRuleConfig.defaults().getLossEscapeThresholdPct();

    /** 거래소 DOWN으로 비상 정지된 세션 ID 목록 — 복구 시 자동 재시작 대상 */
    private final Set<Long> exchangeStoppedSessionIds = ConcurrentHashMap.newKeySet();

    /**
     * 제한시험 전략 (N01, 2026-11-01) — {@code DAILY_SMA20} 은 56일 제한시험 전용이다(SID 203, F1 이 다른 실자금 SMA20 세션이 없음을
     * 확인한다). 제한시험은 중단 뒤 재개하지 않고 종료는 최초 {@code started_at} + 56일이므로 이 전략의 LIVE 세션은
     * ① 거래소 복구 자동 재시작 대상이 아니고({@link #restartAfterExchangeRecovery}) ② 수동 시작도 {@code CREATED} 이고
     * {@code started_at} 이 없는 최초 시작만 받는다({@link #startSession}).
     * 🔴 판별은 전략 이름이다(총괄 수용 2026-11-01) — 앞으로 만드는 LIVE {@code DAILY_SMA20} 세션도 모두 자동 복구되지 않고 정지 뒤 다시 시작할 수 없다.
     */
    public static final Set<String> LIMITED_TEST_STRATEGIES = Set.of("DAILY_SMA20");

    private static final DateTimeFormatter KST_FMT =
            DateTimeFormatter.ofPattern("HH:mm").withZone(ZoneId.of("Asia/Seoul"));

    /** 급등/급락 감지 — 코인별 가격 이력 (최근 60초) */
    private final Map<String, Deque<PriceSnapshot>> priceHistory = new ConcurrentHashMap<>();
    /** 급등/급락 감지 시 단축 throttle (1초) */
    private final Map<String, Long> spikeCheckLastMs = new ConcurrentHashMap<>();

    /**
     * 보호선 첫 발동 (총괄 v1.155 §4-2 → v1.157 §125) — 마지막 전체 점검 뒤 OPEN 으로 남은 포지션의 실제 손절 판정 입력.
     * 점검 간격(5초/1초) 안이라도 어떤 보호선을 실제 판정 규칙대로 처음 발동하는 유효 시세는 한 번 점검한다. 매 틱 DB 조회를 하지 않고
     * 마지막 점검 결과만 쓴다 — 그 뒤 새로 열린 포지션은 다음 정기 점검(최대 5초)부터 반영된다(한계). {@link RealtimeProtectLines}
     */
    private final RealtimeProtectLines rtProtect = new RealtimeProtectLines();
    private static final long SPIKE_WINDOW_MS        = 30_000;   // 감지 윈도우 30초
    private static final long SPIKE_HISTORY_TTL_MS   = 60_000;   // 버퍼 보존 60초
    private static final long SPIKE_CHECK_INTERVAL_MS = 1_000;   // 급등락 시 1초 throttle
    private static final BigDecimal SPIKE_DOWN_THRESHOLD  = new BigDecimal("-1.5");  // -1.5%/30s
    private static final BigDecimal SPIKE_UP_THRESHOLD    = new BigDecimal("2.0");   // +2.0%/30s
    // SL_TIGHTEN_MARGIN / TRAILING_STOP_MARGIN — DB에서 동적 로드, exitConfig() 호출

    private final LiveTradingSessionRepository sessionRepository;
    private final PositionRepository positionRepository;
    private final OrderRepository orderRepository;
    private final StrategyConfigRepository strategyConfigRepository;
    private final MarketDataCacheRepository candleDataRepository;
    private final OrderExecutionEngine orderExecutionEngine;
    private final PositionService positionService;
    private final ExchangeHealthMonitor exchangeHealthMonitor;
    private final TelegramNotificationService telegramService;
    private final RulesetRegistry rulesetRegistry;
    private final StrategyLogRepository strategyLogRepository;
    private final RiskManagementService riskManagementService;
    private final ApplicationEventPublisher eventPublisher;
    private final SessionBalanceUpdater balanceUpdater;
    /** 전환+복원을 한 트랜잭션으로 묶고 충돌 시 재시도한다 (2026-10-07). */
    private final OptimisticRetry optimisticRetry;
    /** 포지션 원자적 전환 — 트랜잭션 없는 스케줄러에서도 안전하다 (2026-10-07). */
    private final PositionStateTransition positionStateTransition;
    private final com.cryptoautotrader.core.portfolio.PortfolioManager portfolioManager;
    private final StrategyLiveStatusRegistry strategyLiveStatusRegistry;
    private final WalkForwardValidationGate walkForwardValidationGate;
    private final StrategyEnablementGate strategyEnablementGate;
    private final ExecutionDriftTracker executionDriftTracker;
    private final WsSubscriptionManager wsSubscriptionManager;

    /** 활성 세션 상태 목록 — 자본 배정 합산 시 사용 (§8) */
    private static final List<String> ACTIVE_SESSION_STATUSES = List.of("RUNNING", "CREATED");

    /** 세션 생성 시 최신 잔고 반영을 위한 강제 동기화 (선택적 — API Key 미설정 시 null) */
    @Autowired(required = false)
    private PortfolioSyncService portfolioSyncService;

    /** 배정·예약의 직렬화 지점 — 세션 생성·재시작도 매수 예약과 같은 잠금을 지난다 (2026-10-12). */
    @Autowired
    private CapitalReservationService capitalReservationService;

    /** 신규 진입의 코인 우선순위 — 등록 단계에서는 같은 평가 회차 후보를 사전 순서로 승인한다 (2026-10-14). */
    @Autowired
    private EntryPriorityRounds entryPriorityRounds;

    /** 호가창 조회용 (선택적 의존성 — exchange-adapter 빈이 없을 경우 null) */
    @Autowired(required = false)
    private UpbitRestClient upbitRestClient;

    /** Discord 알림용 (선택적 의존성) */
    @Autowired(required = false)
    private DiscordWebhookClient discordClient;

    /** WebSocket 클라이언트 (선택적 — exchange-adapter 빈이 없을 경우 null) */
    @Autowired(required = false)
    private UpbitWebSocketClient wsClient;

    /** 거래소 실잔고 조회용 (선택적 — API Key 미설정 시 null). §15 팬텀 포지션 대조에 사용 */
    @Autowired(required = false)
    private UpbitOrderClient upbitOrderClient;

    /**
     * 자기 프록시 — 같은 클래스의 {@code @Transactional} 메서드를 <b>트랜잭션을 거쳐</b> 부를 때 쓴다 (2026-10-19).
     *
     * <p>🔴 운영 2026-10-19: 거래소 복구 이벤트가 {@code startSession} 을 직접 불러 트랜잭션 없이 돌았고, 계좌 잠금 검사가
     * 그것을 거절해 LIVE 202 재시작이 실패했다. 자기 호출은 프록시를 우회하므로 {@code @Transactional} 이 조용히 무시된다.</p>
     */
    @Autowired
    @org.springframework.context.annotation.Lazy
    private LiveTradingService self;

    /** 정지 후 정리 대기 (V87) — 정지가 남긴 포지션을 닫힐 때까지 맡는다. */
    @Autowired
    private com.cryptoautotrader.api.repository.PositionCleanupRepository positionCleanupRepository;

    @Autowired
    private PositionCleanupRegistrar positionCleanupRegistrar;

    /** DB에서 ExitRuleConfig를 동적 로드하는 헬퍼 */
    private com.cryptoautotrader.core.risk.ExitRuleConfig exitConfig() {
        return riskManagementService.getExitRuleConfig();
    }

    // -- 거래소 DOWN 이벤트 수신 -- 모든 세션 비상 정지 ----------

    @EventListener
    public void onExchangeDown(ExchangeDownEvent event) {
        log.error("거래소 DOWN 이벤트 수신 -- 모든 실전매매 세션을 비상 정지합니다.");

        // 비상 정지 전 RUNNING 세션 ID 저장 (복구 시 재시작 대상)
        List<LiveTradingSessionEntity> runningSessions = sessionRepository.findByStatus("RUNNING");
        List<String> sessionSummaries = runningSessions.stream()
                .map(s -> s.getStrategyType() + " " + s.getCoinPair() + "[" + s.getTimeframe() + "]")
                .collect(Collectors.toList());
        runningSessions.forEach(s -> exchangeStoppedSessionIds.add(s.getId()));

        // Telegram 알림
        telegramService.notifyExchangeDown(event.getReason());

        // Discord ALERT
        sendDiscordEmergencyStopAlert(event.getReason(), sessionSummaries);

        // 🔴 프록시로 부른다 (2026-10-19) — 시험에서 검증된 경로(트랜잭션 안의 전체 비상 정지)와 같게 한다.
        self.emergencyStopAll();
    }

    @EventListener
    @Async("marketDataExecutor")
    public void onExchangeRecovered(ExchangeRecoveredEvent event) {
        if (exchangeStoppedSessionIds.isEmpty()) {
            log.info("거래소 복구 감지 — 재시작 대상 세션 없음");
            return;
        }

        log.info("거래소 복구 감지 — {} 세션 자동 재시작 시도", exchangeStoppedSessionIds.size());

        List<Long> toRestart = new ArrayList<>(exchangeStoppedSessionIds);
        exchangeStoppedSessionIds.removeAll(toRestart);

        List<String> restarted = new ArrayList<>();
        List<String> failed    = new ArrayList<>();

        for (Long sessionId : toRestart) {
            try {
                // 🔴 2026-10-19: 프록시를 거쳐 **수동 시작과 같은 트랜잭션·잠금·검사**로 재시작한다. 종전에는 STOPPED 를 먼저
                //    저장한 뒤 startSession 을 직접 불렀다 — 트랜잭션 없이 돌아 거절됐고, 실패해도 정지 원인(EMERGENCY_STOPPED)이
                //    지워졌다. 이제 상태 전환과 검사가 한 트랜잭션이라 거절되면 EMERGENCY_STOPPED 그대로 남는다.
                LiveTradingSessionEntity session = self.restartAfterExchangeRecovery(sessionId);
                if (session == null) continue;   // 사라졌거나 사람이 손댄 세션 — 사유는 로그에 남겼다
                restarted.add(session.getStrategyType() + " " + session.getCoinPair()
                        + "[" + session.getTimeframe() + "]");
                log.info("세션 자동 재시작 완료: id={} {} {}", sessionId,
                        session.getStrategyType(), session.getCoinPair());
            } catch (Exception e) {
                // 거래소가 다시 DOWN 이라 거절됐으면 다음 복구 때 다시 시도한다. 자본·등록 거절은 사람이 판단한다.
                boolean downAgain = exchangeHealthMonitor != null && "DOWN".equals(exchangeHealthMonitor.getStatus());
                if (downAgain) exchangeStoppedSessionIds.add(sessionId);
                log.error("세션 자동 재시작 실패: id={} — {} (EMERGENCY_STOPPED 유지{})", sessionId, e.getMessage(),
                        downAgain ? ", 거래소 DOWN — 다음 복구 때 다시 시도" : ", 재시작은 사람이 판단");
                failed.add("세션#" + sessionId + "(" + e.getMessage() + ")");
            }
        }

        // Telegram 알림
        telegramService.notifyExchangeRecovered(restarted, failed);

        // Discord ALERT
        sendDiscordRecoveryAlert(restarted, failed);
    }

    // -- 세션 생성 -----------------------------------------------

    /**
     * 새 매매 세션 생성 (아직 시작하지 않음 -- status=STOPPED)
     * UI 버튼 중복 클릭 등 동시 요청 시 세션이 중복 생성되지 않도록 synchronized
     */
    @Transactional
    public synchronized LiveTradingSessionEntity createSession(LiveTradingStartRequest req) {
        // 2026-12-03 최소안A — 서버가 채우는 입력 키(호가·세션 문맥)는 생성 요청에서 받지 않는다. 모든 부수 효과보다 먼저.
        ReservedStrategyInputs.rejectOnRealCreate(req.getStrategyParams(), "LIVE");
        // v1.241 §3 — 1회 제한 옵션(strategy_params.maxEntries)은 생략하거나 정수 1 만. 잘못된 값은 자본 배정·계좌 동기화·저장보다 먼저 거절한다.
        LiveEntryLimit.validateForCreate(req.getStrategyParams());
        // 비활성 전략 차단 — DYNAMIC에만 있던 검사를 2026-08-18에 이 경로에도 건다.
        // kill criteria가 폐기 시 전략을 비활성화하는 목적(같은 전략으로 새 세션을 만들어
        // 재개하는 것을 막는 것)이 세 진입점 중 하나만 막혀 있으면 달성되지 않는다.
        // 타임프레임까지 확인한다 (2026-09-08 V80) — 폐기된 (전략, 타임프레임) 재생성 차단.
        strategyEnablementGate.assertEnabled(req.getStrategyType(), req.getTimeframe());

        long runningCount = sessionRepository.countByStatus("RUNNING");
        if (runningCount >= MAX_CONCURRENT_SESSIONS) {
            throw new SessionStateException(
                    "최대 " + MAX_CONCURRENT_SESSIONS + "개의 동시 매매 세션만 가능합니다. "
                            + "현재 " + runningCount + "개 실행 중.");
        }

        // §8 자본 초과 배정 방지: 세션 생성 직전 거래소 잔고를 즉시 동기화하여 최신값 기준으로 검증
        if (portfolioSyncService != null) {
            portfolioSyncService.syncBalance();
        }
        // 🔴 배정 검사는 **매수 예약과 같은 잠금** 아래에서 한다 (2026-10-12).
        //
        //    종전 검사는 ① 계좌 잔고가 0 이면(= 동기화 전) **건너뛰었고** ② 세션 가용 KRW 합만
        //    봤다. 가용 KRW 는 예약이 **이미 차감된** 값인데 그 돈은 체결 전까지 계좌에 남아 있으므로,
        //    열린 주문의 돈을 다른 세션에 **다시 배정**할 수 있었다. ③ 등록한 단계 자본 상한은 보지
        //    않았다 — 계좌에 다른 자금이 있으면 단계 상한을 넘는 배정도 통과했다.
        if (req.getInitialCapital() == null) {
            throw new SessionStateException("투자금(initialCapital)이 없다");
        }
        CapitalReservationService.Decision allocation = capitalReservationService.checkSessionAllocation(
                "LIVE", null, req.getInitialCapital(), req.getInitialCapital());
        if (!allocation.approved()) {
            throw new SessionStateException("자본 초과 배정 (" + allocation.code() + "): "
                    + allocation.message() + ". 기존 세션을 정지하거나 투자금을 줄이세요.");
        }

        // 전략 유효성 검증
        try {
            StrategyRegistry.get(req.getStrategyType());
        } catch (Exception e) {
            throw new IllegalArgumentException("지원하지 않는 전략입니다: " + req.getStrategyType());
        }

        // 전략 거버넌스 검증 — BLOCKED/DEPRECATED 전략은 실전 세션 생성 자체를 차단한다.
        // StrategyLiveStatusRegistry는 기존에 필드로만 주입되고 실제 강제력이 없었다(2026-06-01 감사 갭1).
        if (strategyLiveStatusRegistry.isBlocked(req.getStrategyType())) {
            StrategyLiveStatusRegistry.StatusEntry status = strategyLiveStatusRegistry.getStatus(req.getStrategyType());
            throw new SessionStateException(String.format(
                    "전략 '%s'은(는) 실전 세션 생성이 차단되었습니다 (%s): %s",
                    req.getStrategyType(), status.readiness(), status.reason()));
        }

        // 신호 기대값 검증 게이트 — Walk Forward로 out-of-sample 기대값>0이 증명된 전략만 통과.
        // 기본은 비활성(플래그 off)이라 당장은 강제하지 않는다.
        try {
            walkForwardValidationGate.throwIfBlocked(
                    req.getStrategyType(), req.getCoinPair(), req.getTimeframe());
        } catch (IllegalArgumentException e) {
            throw new SessionStateException(e.getMessage());
        }

        // TEST_TIMED: 코인/타임프레임/원금 강제 고정
        if ("TEST_TIMED".equals(req.getStrategyType())) {
            req.setCoinPair("KRW-ETH");
            req.setTimeframe("M1");
            req.setInitialCapital(BigDecimal.valueOf(10000));
        }

        BigDecimal stopLoss = req.getStopLossPct() != null
                ? req.getStopLossPct() : exitConfig().getStopLossPct();
        BigDecimal rawRatio = req.getInvestRatio();
        // 프론트엔드가 1~100 정수(예: 80)로 보내는 경우 0~1 범위로 변환
        if (rawRatio != null && rawRatio.compareTo(BigDecimal.ONE) > 0) {
            rawRatio = rawRatio.divide(BigDecimal.valueOf(100), 4, RoundingMode.HALF_UP);
        }
        BigDecimal investRatio = rawRatio != null
                ? rawRatio.max(new BigDecimal("0.01")).min(BigDecimal.ONE)
                : new BigDecimal("0.2500");

        LiveTradingSessionEntity session = LiveTradingSessionEntity.builder()
                .strategyType(req.getStrategyType())
                .coinPair(req.getCoinPair())
                .timeframe(req.getTimeframe())
                .initialCapital(req.getInitialCapital())
                .availableKrw(req.getInitialCapital())
                .totalAssetKrw(req.getInitialCapital())
                .investRatio(investRatio)
                .maxInvestment(req.getMaxInvestment())
                .status("CREATED")
                .strategyParams(req.getStrategyParams() != null
                        ? req.getStrategyParams() : Collections.emptyMap())
                .stopLossPct(stopLoss)
                .maxHoldHours(req.getMaxHoldHours() != null
                        ? req.getMaxHoldHours()
                        : LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS)
                .build();

        session = sessionRepository.save(session);
        log.info("실전매매 세션 생성: id={} {} {} {} 초기자본={}",
                session.getId(), req.getStrategyType(), req.getCoinPair(),
                req.getTimeframe(), req.getInitialCapital());
        return session;
    }

    // -- 다중 세션 일괄 생성 ----------------------------------------

    /**
     * 동일 조건(코인/타임프레임/투자금)으로 여러 전략을 한 번에 세션 등록 (CREATED 상태).
     * 현재 running 수 + 추가 수가 최대 한도를 초과하면 거부한다.
     */
    @Transactional
    public List<LiveTradingSessionEntity> createMultipleSessions(MultiStrategyLiveTradingRequest req) {
        int count = req.getStrategyTypes().size();
        long runningCount = sessionRepository.countByStatus("RUNNING");
        if (runningCount + count > MAX_CONCURRENT_SESSIONS) {
            throw new SessionStateException(
                    "세션 한도 초과: 현재 " + runningCount + "개 실행 중, " + count + "개 추가 시 최대 "
                            + MAX_CONCURRENT_SESSIONS + "개 초과합니다.");
        }

        List<LiveTradingSessionEntity> sessions = new ArrayList<>();
        for (String strategyType : req.getStrategyTypes()) {
            LiveTradingStartRequest single = new LiveTradingStartRequest();
            single.setStrategyType(strategyType);
            single.setCoinPair(req.getCoinPair());
            single.setTimeframe(req.getTimeframe());
            single.setInitialCapital(req.getInitialCapital());
            single.setStopLossPct(req.getStopLossPct());
            single.setInvestRatio(req.getInvestRatio());
            sessions.add(createSession(single));
        }
        log.info("다중 전략 실전매매 {} 세션 생성: {} {} {}",
                count, req.getCoinPair(), req.getTimeframe(), req.getStrategyTypes());
        return sessions;
    }

    // -- 세션 시작 -----------------------------------------------

    /**
     * 세션 시작 -- STOPPED 상태의 세션을 RUNNING으로 전환
     */
    @Transactional
    public LiveTradingSessionEntity startSession(Long sessionId) {
        // 🔴 잠금 순서 계좌 → 세션 (2026-10-14). 스냅숏은 잠금 밖에서 갱신하고, 세션은 **잠근 뒤에** 처음 읽는다 —
        //    잠그기 전에 읽은 엔티티를 저장하면 그 사이 늦은 체결 반영(주문 → 포지션 → 세션)이 바꾼 행과 버전이 엇갈려
        //    시작이 낙관적 잠금 실패로 끝난다. 잠근 뒤 읽으면 커밋까지 아무도 그 행을 바꾸지 못한다.
        // 🔴 삭제 보호(2026-12-01, review-delete-guard §2): DELETED(보존 이력)는 다시 시작하지 않는다. 거래소 동기화·계좌 잠금·
        //    배정 검사·상태 변경 전에 잠금 없는 상태 읽기로 먼저 거절하고(엔티티는 아직 읽지 않는다), 삭제와 엇갈린 경우는
        //    아래 세션 행 잠금 뒤 다시 본다. 삭제도 같은 행을 잠그므로 둘은 직렬화된다. 잠금 순서(계좌 → 세션)는 그대로다.
        // 🔴 세션 실행 잠금 (12-02 야간 §1): 새 실행(started_at)을 만들기 전, 다른 어떤 잠금보다 먼저 잡는다 — 기대값 있는 정지가 확인부터
        //    커밋까지 쥔 잠금이다. 기다리는 동안 다른 잠금을 쥐지 않으므로 순환이 없다. 계좌 동기화(외부 호출) 동안에도 쥐지만 막는 것은
        //    같은 세션의 기대값 있는 정지뿐이다. {@link SessionExecutionGuard} 참조.
        lockExecution(sessionId);
        requireNotDeleted(sessionRepository.readStatus(sessionId).orElse(null), sessionId);
        if (portfolioSyncService != null) {
            portfolioSyncService.syncBalance();
        }
        capitalReservationService.lockAccountBeforeSession("LIVE 세션 시작 #" + sessionId);
        requireNotDeleted(sessionRepository.lockAndReadStatus(sessionId).orElse(null), sessionId);
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);

        if ("RUNNING".equals(session.getStatus())) {
            throw new SessionStateException("세션이 이미 실행 중입니다: id=" + sessionId);
        }
        // 🔴 N01 보완 (2026-11-01 총괄): 제한시험은 최초 시작(CREATED·started_at 없음)만 받는다. 정지·비상정지 뒤 수동 시작이
        //    startLocked 를 지나면 재개 금지가 깨지고 started_at 이 덮여 56일 기산점이 밀린다. 거절은 예외라 상태·시각·주문이 그대로다.
        if (LIMITED_TEST_STRATEGIES.contains(session.getStrategyType())
                && !("CREATED".equals(session.getStatus()) && session.getStartedAt() == null)) {
            log.warn("제한시험 세션 #{} ({}) 재시작 거절 — 상태 {}·started_at {} (최초 시작만 허용)",
                    sessionId, session.getStrategyType(), session.getStatus(), session.getStartedAt());
            throw new SessionStateException("제한시험 세션은 최초 시작(CREATED·started_at 없음)만 허용합니다 — 정지 뒤 재개할 수 없습니다: id="
                    + sessionId + " 상태=" + session.getStatus());
        }
        return startLocked(sessionId, session);
    }

    /** DELETED(삭제된 보존 이력) 세션 시작 거절 — 409. 상태를 바꾸지 않는다. NULL(행 없음)은 기존 404 경로가 처리한다. */
    private static void requireNotDeleted(String status, Long sessionId) {
        if ("DELETED".equals(status)) {
            throw new SessionStateException("삭제된 세션(DELETED, 보존 이력)은 다시 시작할 수 없습니다: id=" + sessionId);
        }
    }

    /**
     * 거래소 복구 뒤 자동 재시작 (2026-10-19) — <b>거래소 DOWN 으로 비상 정지된 그대로인</b> 세션만 다시 켠다.
     *
     * <p>잠금·검사는 {@link #startSession} 과 같다(같은 {@link #startLocked}). 잠근 뒤 상태가 {@code EMERGENCY_STOPPED} 가 아니면
     * 정지 뒤 사람이 손댄 것이다(수동 정지·시작·삭제) — 켜지 않는다. 검사에서 거절되면 예외가 이 트랜잭션을 되돌려
     * {@code EMERGENCY_STOPPED} 가 남는다.</p>
     *
     * @return 재시작한 세션, 대상이 아니면 {@code null}
     */
    @Transactional
    public LiveTradingSessionEntity restartAfterExchangeRecovery(Long sessionId) {
        lockExecution(sessionId);   // 세션 실행 잠금 — startSession 과 같은 위치·이유 (12-02 야간 §1)
        if (portfolioSyncService != null) {
            portfolioSyncService.syncBalance();
        }
        capitalReservationService.lockAccountBeforeSession("LIVE 세션 복구 재시작 #" + sessionId);
        if (sessionRepository.lockAndReadStatus(sessionId).isEmpty()) {
            log.warn("재시작 대상 세션 없음: id={}", sessionId);
            return null;
        }
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);
        if (!"EMERGENCY_STOPPED".equals(session.getStatus())) {
            log.warn("거래소 복구 — 세션 #{} 는 비상 정지 뒤 상태가 {} 로 바뀌었다(사람의 조작) — 자동 재시작하지 않는다",
                    sessionId, session.getStatus());
            return null;
        }
        // 🔴 N01 (2026-11-01): 제한시험은 중단 뒤 재개하지 않고 종료는 최초 started_at + 56일이다(LIMITED_LIVE_TEST_PLAN §5-8 F4·F5·§6-2).
        //    startLocked 는 started_at 을 지금으로 덮으므로 다시 켜면 재개 금지와 기산점이 함께 깨진다. 일반 세션의 자동 복구는 그대로다.
        if (LIMITED_TEST_STRATEGIES.contains(session.getStrategyType())) {
            log.warn("거래소 복구 — 세션 #{} ({}) 는 제한시험이다 — 자동 재시작하지 않는다(EMERGENCY_STOPPED·started_at {} 유지)",
                    sessionId, session.getStrategyType(), session.getStartedAt());
            return null;
        }
        return startLocked(sessionId, session);
    }

    /** 계좌·세션 잠금을 쥔 뒤의 시작 본체 — 수동 시작과 복구 재시작이 같은 검사를 지난다. */
    private LiveTradingSessionEntity startLocked(Long sessionId, LiveTradingSessionEntity session) {
        // 동시 실행 세션 수 제한 확인
        long runningCount = sessionRepository.countByStatus("RUNNING");
        if (runningCount >= MAX_CONCURRENT_SESSIONS) {
            throw new SessionStateException(
                    "최대 " + MAX_CONCURRENT_SESSIONS + "개의 동시 매매 세션만 가능합니다.");
        }

        // 거래소 상태 확인
        if (exchangeHealthMonitor != null && "DOWN".equals(exchangeHealthMonitor.getStatus())) {
            throw new SessionStateException("거래소 연결이 DOWN 상태입니다. 연결 복구 후 시작하세요.");
        }

        // 🔴 재시작도 생성과 **같은 잠금·같은 규칙**이다 (2026-10-12). 이 세션 자신은 합에서 빼고
        //    다시 더한다 — 이미 CREATED 로 세어진 경우의 중복을 구조로 없앤다.
        //    스냅숏은 잠금 **밖에서** 갱신했다(맨 앞 — 외부 호출 중에 잠금을 쥐지 않는다).
        CapitalReservationService.Decision allocation = capitalReservationService.checkSessionAllocation(
                "LIVE", sessionId, session.getInitialCapital(), session.getAvailableKrw());
        if (!allocation.approved()) {
            throw new SessionStateException("자본 초과 (" + allocation.code() + "): " + allocation.message());
        }

        session.setStatus("RUNNING");
        session.setStartedAt(Instant.now());
        session.setStoppedAt(null);
        session = sessionRepository.save(session);

        log.info("실전매매 세션 시작: id={} {} {} {}",
                sessionId, session.getStrategyType(), session.getCoinPair(), session.getTimeframe());
        telegramService.notifySessionStarted(
                sessionId, session.getStrategyType(), session.getCoinPair(),
                session.getTimeframe(), session.getInitialCapital().longValue());
        refreshWsSubscription();
        return session;
    }

    // -- 세션 정지 -----------------------------------------------

    /** 세션 실행 잠금·기대 실행 확인 (12-02 야간 §1) — 없으면(수동 조립 시험) 기대값 있는 정지는 거절한다. */
    @Autowired(required = false)
    private SessionExecutionGuard executionGuard;

    /**
     * 기대 실행 식별자가 있는 정지 — 기대값이 지금 RUNNING 실행의 started_at 과 같을 때만 기존 정지를 한다. 다르면 취소·청산·상태 전이 없이
     * {@link com.cryptoautotrader.api.exception.ExecutionChangedException}(409). {@code null} 이면 기존 {@link #stopSession(Long)} 그대로다.
     * 확인과 본체가 같은 세션 실행 잠금 안에 있다 — {@link SessionExecutionGuard} 참조.
     */
    @Transactional
    public LiveTradingSessionEntity stopSession(Long sessionId, Instant expectedStartedAt) {
        requireExpectedExecution(sessionId, expectedStartedAt);
        return stopSession(sessionId);
    }

    /** 기대 실행 식별자가 있는 비상 정지 — 계약은 {@link #stopSession(Long, Instant)} 와 같다. */
    @Transactional
    public LiveTradingSessionEntity emergencyStopSession(Long sessionId, Instant expectedStartedAt) {
        requireExpectedExecution(sessionId, expectedStartedAt);
        return emergencyStopSession(sessionId);
    }

    /** 새 실행을 만드는 시작·복구 재시작의 세션 실행 잠금 — 구성 요소가 없는 수동 조립 시험에서는 잡지 않는다(기존 동작). */
    private void lockExecution(Long sessionId) {
        if (executionGuard != null) {
            executionGuard.lockExecution(SessionExecutionGuard.Table.LIVE, sessionId);
        }
    }

    private void requireExpectedExecution(Long sessionId, Instant expectedStartedAt) {
        if (expectedStartedAt == null) return;
        if (executionGuard == null) {
            throw new IllegalStateException("기대 실행 확인 수단이 없다 — 정지하지 않는다: id=" + sessionId);
        }
        executionGuard.requireExpectedExecution(SessionExecutionGuard.Table.LIVE, sessionId, expectedStartedAt);
    }

    /**
     * 세션 정지 -- 해당 세션의 열린 포지션을 청산하고 STOPPED로 전환
     */
    @Transactional
    public LiveTradingSessionEntity stopSession(Long sessionId) {
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);

        if (!"RUNNING".equals(session.getStatus())) {
            throw new SessionStateException("세션이 실행 중이 아닙니다: id=" + sessionId);
        }

        // PENDING/SUBMITTED 매수 주문 먼저 취소 — closeSessionPositions()에서 KRW 복원이 가능하도록
        // (취소 없이 closeSessionPositions()를 호출하면 size=0 포지션의 PENDING 주문이 아직 FAILED/CANCELLED 상태가
        //  아니므로 KRW 복원 조건을 충족하지 못해 투자금이 소실됨)
        cancelSessionActiveOrders(sessionId);

        // 해당 세션의 열린 포지션 청산
        closeSessionPositions(session, "세션 정지 -- 포지션 청산");

        sessionStatefulStrategies.remove(sessionId);
        lastDrawdownWarning.remove(sessionId);
        lastEvaluatedClosedCandle.remove(sessionId);

        // 🔴 2026-10-07: 종전에는 위에서 읽은 엔티티를 그대로 `sessionRepository.save(session)` 했다.
        //    그 사이 60초 평가 루프가 같은 행에 쓰면 @Version 이 어긋나 커밋에서
        //    ObjectOptimisticLockingFailureException 이 나고 **주문 취소·포지션 청산까지 전부
        //    롤백**된다 — 모의투자에서 `PAPER#331` 로 실측된 사고다(개입 #3). 자동정지가 OFF 라
        //    위험 경보 대응은 사람이 이 호출을 하므로 실패하면 "정지시켰다고 생각했는데 안 된"
        //    상태가 된다.
        //
        //    🔴 그렇다고 **정지 전체를 재시도로 감싸서는 안 된다.** `executeSessionSell` 이 부르는
        //    `orderExecutionEngine.submitOrder` 는 `@Async`(별도 스레드·별도 트랜잭션)라
        //    **롤백을 벗어난다.** 첫 시도에서 이미 거래소로 나간 시장가 매도는 되돌아오지 않으므로
        //    재시도는 **이중 매도**가 된다 — 2026-08-18 에 `markClosingIfOpen` 으로 막은 바로 그
        //    사고(LIVE 198 의 SELL 8724·8725 연속 제출)를 되살리는 셈이다. DYNAMIC 에도 같은 계열의
        //    실측 기록이 있다(세션 49: 21회 시도로 available_krw 10,000 → 174,752, 포지션 OPEN 잔존).
        //
        //    그래서 **상태 전환만** 재조회+낙관적 잠금 재시도 경로로 돌린다. 충돌 지점은 세션 행이고,
        //    청산은 다시 실행하지 않는다. DYNAMIC `stopSession` 이 2026-08-19 에 택한 해법과 같다.
        session = balanceUpdater.apply(sessionId, s -> {
            s.setStatus("STOPPED");
            s.setStoppedAt(Instant.now());
        });

        log.info("실전매매 세션 정지: id={} 최종 자산: {} KRW",
                sessionId, session.getTotalAssetKrw());

        // 🔴 **정지는 "신규 승인 차단" 까지만 보장한다** (2026-10-12, V84).
        //
        //    거래소 호출이 트랜잭션 밖으로 나갔으므로, claim 커밋과 외부 호출 사이에 이 정지가
        //    끼어들 수 있다. 이미 claim 된 주문이 나가는 것은 막을 방법이 없다 — 접수 가능성이
        //    있기 때문이다. 그러므로 미해결 제출이 남은 세션을 **정리 완료로 보지 않는다.**
        //
        //    🔴 그 주문은 접수됐을 수 있고, 그렇다면 **장부에 없는 포지션이 거래소에 있다.**
        //    자동으로 종결하거나 자금을 복원하면 그 사실을 지우는 셈이므로 하지 않는다 —
        //    추적(5초 폴러의 식별자 조회)은 세션 상태와 무관하게 계속되고, 종결은 사람이 한다.
        long unresolved = orderRepository.countUnresolvedSubmissions("LIVE", sessionId);
        if (unresolved > 0) {
            log.warn("🔴 정지했으나 **정리 미완료** — 미해결 제출 {}건이 남았다 (sessionId={}). "
                    + "그 주문은 접수됐을 수 있으므로 자금·슬롯을 점유한 것으로 두고 추적을 계속한다. "
                    + "종결은 근거를 확인한 사람이 한다.", unresolved, sessionId);
            try {
                telegramService.notifyCleanupIncomplete(sessionId, unresolved);
            } catch (Exception e) {
                log.warn("정리 미완료 알림 실패 (sessionId={}): {}", sessionId, e.getMessage());
            }
        }

        double returnPct = session.getTotalAssetKrw()
                .subtract(session.getInitialCapital())
                .divide(session.getInitialCapital(), 4, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100))
                .doubleValue();
        telegramService.notifySessionStopped(
                sessionId, session.getCoinPair(), returnPct,
                session.getTotalAssetKrw().longValue(), false);
        refreshWsSubscription();
        return session;
    }

    // -- 세션 비상 정지 -------------------------------------------

    /**
     * 특정 세션 비상 정지 -- 활성 주문 취소 + 포지션 시장가 청산
     */
    @Transactional
    public LiveTradingSessionEntity emergencyStopSession(Long sessionId) {
        return emergencyStopSession(sessionId, s -> {});
    }

    /**
     * 비상 정지 — 서킷 브레이커 기록처럼 상태 전환과 <b>같은 행에 함께 써야 하는</b> 필드가 있을 때 쓴다
     * (DYNAMIC {@code emergencyStop(sessionId, extraMutations)} 와 같은 형태).
     *
     * <p>🔴 2026-10-14 (선행 조건 5-b): 종전에는 앞서 읽은 세션 엔티티에 상태를 쓰고 {@code sessionRepository.save} 했다.
     * 청산 중 같은 행에 다른 쓰기가 들어오면(평가 루프·체결 반영·size=0 복원) 커밋에서 낙관적 잠금 충돌로 <b>정지 전체가
     * 롤백</b>됐다 — 실측(`LiveEmergencyStopUnderConcurrentWriteTest`): 매도는 이미 거래소로 나갔는데(@Async) 세션은
     * RUNNING, 포지션은 OPEN 으로 되돌아갔다. 10-07 일반 정지에서 고친 바로 그 형태다. 상태 전환만 재조회·재시도
     * 경로({@code balanceUpdater})로 쓴다 — 청산은 다시 실행하지 않는다(이중 매도 방지).</p>
     */
    @Transactional
    public LiveTradingSessionEntity emergencyStopSession(Long sessionId,
                                                         java.util.function.Consumer<LiveTradingSessionEntity> extraMutations) {
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);

        log.error("실전매매 세션 비상 정지: id={}", sessionId);

        // 해당 세션의 활성 주문 취소
        cancelSessionActiveOrders(sessionId);

        // 해당 세션의 열린 포지션 시장가 청산
        closeSessionPositions(session, "비상 정지 -- 강제 시장가 청산");

        sessionStatefulStrategies.remove(sessionId);
        lastDrawdownWarning.remove(sessionId);
        lastEvaluatedClosedCandle.remove(sessionId);
        session = balanceUpdater.apply(sessionId, s -> {
            extraMutations.accept(s);
            s.setStatus("EMERGENCY_STOPPED");
            s.setStoppedAt(Instant.now());
        });

        log.error("실전매매 세션 비상 정지 완료: id={}", sessionId);

        double returnPct = session.getTotalAssetKrw()
                .subtract(session.getInitialCapital())
                .divide(session.getInitialCapital(), 4, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100))
                .doubleValue();
        telegramService.notifySessionStopped(
                sessionId, session.getCoinPair(), returnPct,
                session.getTotalAssetKrw().longValue(), true);
        refreshWsSubscription();
        return session;
    }

    /**
     * 전체 비상 정지 -- 모든 RUNNING 세션을 비상 정지
     */
    /**
     * 전체 비상 정지 — 실제 주문 실행.
     * §10: 손실 큰 세션 우선 청산 + rate limit 는 OrderExecutionEngine 이 제어.
     */
    @Transactional
    public void emergencyStopAll() {
        emergencyStopAll(false);
    }

    /**
     * 전체 비상 정지.
     * @param dryRun true 이면 실제 주문을 내지 않고 청산 시나리오만 로그에 기록한다.
     *               §10 — 비상 청산 dry-run 모드.
     */
    @Transactional
    public void emergencyStopAll(boolean dryRun) {
        log.error("전체 비상 정지 실행! (dryRun={})", dryRun);

        // 모든 활성 주문 취소
        if (!dryRun) {
            int cancelledOrders = orderExecutionEngine.cancelAllActiveOrders();
            log.info("전체 비상 정지: {}건 주문 취소", cancelledOrders);
        }

        List<LiveTradingSessionEntity> runningSessions =
                sessionRepository.findByStatus("RUNNING");

        // §10 우선순위: 손실 큰 세션(totalAssetKrw - initialCapital 가장 낮은 것)부터 청산
        runningSessions.sort((a, b) -> {
            BigDecimal lossA = a.getTotalAssetKrw().subtract(a.getInitialCapital());
            BigDecimal lossB = b.getTotalAssetKrw().subtract(b.getInitialCapital());
            return lossA.compareTo(lossB); // 오름차순 — 큰 손실이 먼저
        });

        for (LiveTradingSessionEntity session : runningSessions) {
            try {
                double returnPct = session.getTotalAssetKrw()
                        .subtract(session.getInitialCapital())
                        .divide(session.getInitialCapital(), 4, RoundingMode.HALF_UP)
                        .multiply(BigDecimal.valueOf(100))
                        .doubleValue();

                if (dryRun) {
                    int openPositions = positionRepository
                            .findBySessionKindAndSessionIdAndStatus("LIVE", session.getId(), "OPEN").size();
                    log.warn("[DRY-RUN] 비상 청산 대상: sessionId={} coin={} 수익률={}% 열린포지션={}건",
                            session.getId(), session.getCoinPair(), returnPct, openPositions);
                    continue;
                }

                closeSessionPositions(session, "전체 비상 정지 -- 강제 시장가 청산");
                // 🔴 2026-10-14: 앞서 읽은 엔티티를 save 하지 않는다 — 한 세션의 버전 충돌이 이 메서드의 트랜잭션 전체를
                //    rollback-only 로 만들어 **모든 세션의 정지가 되돌아갔다**(실측: UnexpectedRollbackException, 매도는 이미 나감).
                LiveTradingSessionEntity stopped = balanceUpdater.apply(session.getId(), s -> {
                    s.setStatus("EMERGENCY_STOPPED");
                    s.setStoppedAt(Instant.now());
                });
                sessionStatefulStrategies.remove(session.getId());
                lastDrawdownWarning.remove(session.getId());
                lastEvaluatedClosedCandle.remove(session.getId());
                session = stopped;
                telegramService.notifySessionStopped(
                        session.getId(), session.getCoinPair(), returnPct,
                        session.getTotalAssetKrw().longValue(), true);
            } catch (Exception e) {
                log.error("세션 비상 정지 실패 (id={}): {}", session.getId(), e.getMessage());
            }
        }

        log.error("전체 비상 정지 완료: {}개 세션 {} (dryRun={})",
                runningSessions.size(), dryRun ? "시뮬레이션" : "정지", dryRun);
        if (!dryRun) {
            refreshWsSubscription();
        }
    }

    // -- 세션 삭제 -----------------------------------------------

    /** 삭제 보호(2026-12-01) — 필드 주입: 생성자 인자를 늘리지 않는다(직접 생성하는 시험 보호). */
    @org.springframework.beans.factory.annotation.Autowired
    private SessionDeletionGuard sessionDeletionGuard;

    /**
     * 세션 삭제 -- 확인된 PAPER 세션만, 잔여가 없을 때만 (삭제 보호 2026-12-01).
     *
     * <p>REAL·자금 모드 미확인 세션은 상태와 무관하게 거절한다(원장 보존). 세션 행을 먼저 잠그고(신규 진입 승인과 같은 잠금)
     * 그 뒤 읽은 상태로 판정한다. <b>OPEN 포지션을 장부만 CLOSED 로 바꾸던 동작은 제거했다</b> — 잔여가 있으면 거절한다.
     * 거래소 매도·취소는 하지 않는다.</p>
     *
     * <p>soft-delete: 행을 물리적으로 지우지 않고 status="DELETED"로 표시한다.
     * 주문/포지션/전략로그의 session_id 링크를 보존하므로, 삭제 후에도 이력·주문로그·전략로그에서
     * 해당 세션을 번호로 선택·조회·CSV 다운로드할 수 있다. (과거: deleteById + session_id NULL 처리
     * → 삭제 세션의 주문이 미귀속되어 분석 불가했던 문제를 해소.)</p>
     */
    @Transactional
    public void deleteSession(Long sessionId) {
        sessionRepository.lockAndReadStatus(sessionId)
                .orElseThrow(() -> new SessionNotFoundException(sessionId));
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);
        if ("RUNNING".equals(session.getStatus())) {
            throw new SessionStateException("실행 중인 세션은 삭제할 수 없습니다. 먼저 정지하세요. (LIVE #" + sessionId + " 상태 RUNNING)");
        }
        sessionDeletionGuard.requireDeletableSession("LIVE #" + sessionId, session.getSessionType(), session.getStatus(), "LIVE", sessionId);

        // soft-delete — 행/링크 보존, 상태만 DELETED (이력·주문로그·전략로그 조회 유지)
        session.setStatus("DELETED");
        if (session.getStoppedAt() == null) session.setStoppedAt(Instant.now());
        sessionRepository.save(session);
        sessionStatefulStrategies.remove(sessionId);
        lastDrawdownWarning.remove(sessionId);
        lastEvaluatedClosedCandle.remove(sessionId);
        log.info("실전매매 세션 삭제(soft) 완료: id={} → status=DELETED", sessionId);
    }

    // -- 세션 조회 -----------------------------------------------

    /**
     * 세션 상세 조회
     */
    @Transactional(readOnly = true)
    public LiveTradingSessionEntity getSession(Long sessionId) {
        return getSessionOrThrow(sessionId);
    }

    /**
     * 전체 세션 목록 (최신순)
     */
    @Transactional(readOnly = true)
    public List<LiveTradingSessionEntity> listSessions() {
        return sessionRepository.findAllByOrderByCreatedAtDesc();
    }

    /**
     * 세션 인덱스 — 세션 선택 UI(주문로그/전략로그 콤보박스)용 통합 목록.
     *
     * <p>라이브 세션 테이블(삭제 포함, soft-delete 후 DELETED 로 잔존) + 전략로그에만 존재하는
     * 세션(이미 hard-delete 됐거나 모의투자 세션)을 합쳐 sessionId 내림차순으로 반환한다.
     * 각 항목: {sessionId, strategyType, coinPair, status, sessionType}.
     * status: RUNNING/STOPPED/EMERGENCY_STOPPED/CREATED/DELETED/PAPER, sessionType: LIVE/PAPER.</p>
     */
    @Transactional(readOnly = true)
    public List<Map<String, Object>> getSessionIndex() {
        Map<Long, Map<String, Object>> byId = new LinkedHashMap<>();

        // 1) 라이브 세션 테이블 (DELETED 포함)
        for (LiveTradingSessionEntity s : sessionRepository.findAllByOrderByCreatedAtDesc()) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("sessionId", s.getId());
            m.put("strategyType", s.getStrategyType());
            m.put("coinPair", s.getCoinPair());
            m.put("status", s.getStatus());
            m.put("sessionType", "LIVE");
            byId.put(s.getId(), m);
        }

        // 2) 전략로그에만 존재하는 세션 (hard-delete 된 라이브 or 모의투자)
        // DYNAMIC 세션 로그는 DynamicTradingService.getSessionIndex() 가 별도로 다룬다 — 여기서
        // 건너뛰지 않으면 session_id 가 우연히 겹치는 라이브 세션과 충돌하거나 "삭제된 라이브
        // 세션"으로 잘못 분류된다.
        for (Object[] row : strategyLogRepository.findDistinctSessionRefs()) {
            Long sid = row[0] != null ? ((Number) row[0]).longValue() : null;
            String sType = (String) row[1];   // LIVE / PAPER / DYNAMIC
            if (sid == null || byId.containsKey(sid)) continue;
            if (!"LIVE".equalsIgnoreCase(sType) && !"PAPER".equalsIgnoreCase(sType)) continue;
            boolean paper = "PAPER".equalsIgnoreCase(sType);
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("sessionId", sid);
            m.put("strategyType", row[2]);
            m.put("coinPair", row[3]);
            m.put("status", paper ? "PAPER" : "DELETED");
            m.put("sessionType", paper ? "PAPER" : "LIVE");
            byId.put(sid, m);
        }

        return byId.values().stream()
                .sorted(Comparator.comparingLong(
                        (Map<String, Object> m) -> ((Number) m.get("sessionId")).longValue()).reversed())
                .toList();
    }

    /**
     * 특정 세션의 포지션 목록
     */
    @Transactional(readOnly = true)
    public List<PositionEntity> getSessionPositions(Long sessionId) {
        getSessionOrThrow(sessionId); // 존재 확인
        return positionRepository.findBySessionKindAndSessionId("LIVE", sessionId);
    }

    /**
     * 특정 세션의 주문 내역 (페이징)
     */
    @Transactional(readOnly = true)
    public Page<OrderEntity> getSessionOrders(Long sessionId, Pageable pageable) {
        getSessionOrThrow(sessionId); // 존재 확인
        return orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", sessionId, pageable);
    }

    // -- 전체 상태 요약 -------------------------------------------

    /**
     * 전체 매매 상태 요약
     */
    public TradingStatusResponse getGlobalStatus() {
        long runningCount = sessionRepository.countByStatus("RUNNING");
        long totalCount = sessionRepository.count();
        // position/"order" 는 실전매매와 동적 멀티코인이 공용으로 쓰는 테이블이라 session_kind 로
        // 한정하지 않으면 실전매매 요약에 동적 세션의 보유/주문/손익이 섞여 집계된다.
        int openPositionCount = (int) positionRepository
                .countBySessionKindAndSessionIdIsNotNullAndStatus("LIVE", "OPEN");
        int activeOrderCount = (int) orderRepository
                .countBySessionKindAndSessionIdIsNotNullAndStateIn("LIVE", ACTIVE_ORDER_STATES);
        BigDecimal totalPnl = positionService.getTotalPnl("LIVE");
        String exchangeHealth = exchangeHealthMonitor != null
                ? exchangeHealthMonitor.getStatus() : "UNKNOWN";

        // 전체 상태 결정: RUNNING 세션이 있으면 RUNNING, 없으면 STOPPED
        String globalStatus = runningCount > 0 ? "RUNNING" : "STOPPED";

        return TradingStatusResponse.builder()
                .status(globalStatus)
                .openPositions(openPositionCount)
                .activeOrders(activeOrderCount)
                .totalPnl(totalPnl)
                .startedAt(null) // 다중 세션에서는 개별 세션의 startedAt 참조
                .exchangeHealth(exchangeHealth)
                .runningSessions((int) runningCount)
                .totalSessions((int) totalCount)
                .build();
    }

    /**
     * 현재 매매 활성 여부 -- RUNNING 세션이 하나라도 있으면 true
     */
    public boolean isTradingActive() {
        return sessionRepository.countByStatus("RUNNING") > 0;
    }

    // -- 스케줄: RUNNING 세션 순회하며 전략 실행 (60초 간격) -------

    @Scheduled(fixedDelay = 60_000, initialDelay = 45_000)
    public void executeStrategies() {
        List<LiveTradingSessionEntity> runningSessions =
                sessionRepository.findByStatus("RUNNING");

        if (runningSessions.isEmpty()) {
            return;
        }

        // 틱 캔들 캐시 (2026-09-08) — 여러 세션이 같은 (코인, 타임프레임) 을 볼 때 조회를 한 번으로
        // 줄인다. PAPER 에만 있던 것을 세 엔진 공용으로 올렸다(TickCandleCache javadoc 참조).
        TickCandleCache.begin();
        try {
            for (LiveTradingSessionEntity session : runningSessions) {
                try {
                    evaluateAndExecuteSession(session);
                } catch (Exception e) {
                    log.error("세션 전략 실행 오류 (sessionId={}, {}): {}",
                            session.getId(), session.getStrategyType(), e.getMessage(), e);
                }
            }
        } finally {
            TickCandleCache.end();
        }
    }

    // -- 내부: 세션별 전략 평가 및 주문 실행 ----------------------

    private void evaluateAndExecuteSession(LiveTradingSessionEntity session) {
        Long sessionId = session.getId();
        // DB에서 최신 상태 재확인 — stopSession()/emergencyStop() 동시 호출 race condition 방지
        // (session 재할당 금지: lambda 참조에서 effectively-final 위반 방지)
        boolean stillRunning = sessionRepository.findById(sessionId)
                .map(s -> "RUNNING".equals(s.getStatus()))
                .orElse(false);
        if (!stillRunning) {
            log.debug("세션 상태 변경 감지 — 평가 스킵 (sessionId={})", sessionId);
            return;
        }

        // ── MDD 피크 자본 갱신 ────────────────────────────────
        // 직접 save()는 stale 엔티티(스케줄 tick 시작 시점 스냅샷) 저장이라 @Version 충돌 시
        // 이 tick의 세션 평가 전체가 예외로 스킵될 수 있었다 — balanceUpdater 경유로 낙관적 락
        // 재시도 보장 (DynamicTradingService.updateMddPeak과 동일 원칙, 2026-07-02 감사 D-5).
        BigDecimal currentTotal = session.getTotalAssetKrw();
        if (session.getMddPeakCapital() == null
                || currentTotal.compareTo(session.getMddPeakCapital()) > 0) {
            balanceUpdater.apply(sessionId, s -> {
                if (s.getMddPeakCapital() == null
                        || s.getTotalAssetKrw().compareTo(s.getMddPeakCapital()) > 0) {
                    s.setMddPeakCapital(s.getTotalAssetKrw());
                }
            });
        }

        // ── 서킷 브레이커 체크 ────────────────────────────────
        CircuitBreakerResult cbResult = riskManagementService.checkCircuitBreaker(session);
        if (cbResult.isTriggered()) {
            log.error("서킷 브레이커 발동 (sessionId={}): {}", sessionId, cbResult.getReason());
            // 🔴 2026-10-14 (선행 조건 5-b): 종전에는 틱 시작에 읽어 둔 엔티티에 발동 기록을 쓰고 save 한 뒤 비상 정지를
            //    불렀다. 그 사이 같은 행에 쓰기가 있으면 save 가 낙관적 잠금으로 실패해 **발동 기록도 비상 정지도 없이**
            //    틱이 끝났다(실측). 발동 기록을 비상 정지의 상태 전환과 같은 재조회·재시도 갱신 하나로 쓴다.
            String reason = cbResult.getReason();
            Instant trippedAt = Instant.now();
            emergencyStopSession(sessionId, s -> {
                s.setCircuitBreakerTriggeredAt(trippedAt);
                s.setCircuitBreakerReason(reason);
                // 누적 횟수 — 발동 시각은 덮어써지므로 반복 여부는 이 카운터로만 남는다
                // (kill criteria CB_REPEAT 판정, docs/KILL_CRITERIA.md §4.A)
                s.setCircuitBreakerTripCount(s.getCircuitBreakerTripCount() + 1);
            });
            return;
        }

        String coinPair = session.getCoinPair();
        String timeframe = session.getTimeframe();
        String strategyType = session.getStrategyType();

        // 🔴 (2026-10-15 리뷰 7회차) 최신 완료 봉이 없거나 결측이 많으면 빈 목록 — 아래 절대 하한에서 이 회차를 건너뛴다.
        //    낡은 캐시의 종가로 청산·진입을 판정하지 않는다(CandleFreshnessGuard).
        List<Candle> candles = freshCandles(coinPair, timeframe, fetchRecentCandles(coinPair, timeframe));

        // 🔴 절대 하한 — 현재가조차 못 잡으면 청산 판정도 불가하므로 사이클을 통째로 건너뛴다.
        //    이 아래의 "전략 요구량 미달"과는 **다른 층위**다. 아래를 참조할 것.
        if (candles.size() < 10) {
            log.warn("캔들 부족: {} {} {}건 (sessionId={})",
                    coinPair, timeframe, candles.size(), sessionId);
            // 🔴 (2026-10-15 리뷰 7회차) 건너뛰는 것은 캔들이 필요한 판정(전략·진입·캔들 종가 기반 청산)뿐이다. 시간 초과 청산과
            //    유효한 실시간 현재가가 있을 때의 손절·익절은 여기서 계속한다 — 캔들 공백이 청산 누락으로 돌아오지 않게.
            //    주문 추적·정리는 별도 스케줄러라 이 회차와 무관하다.
            exitsWithoutCandles(session, coinPair);
            return;
        }

        // ⚠️ 2026-09-22 (Wave 4-N): 전략이 선언한 최소 캔들 수를 여기서 **읽어만 두고**,
        //    미달이면 아래에서 **전략 평가만** 건너뛴다. 사이클을 return 하지 않는다.
        //
        // 종전에는 기준이 하드코딩 10 뿐이었다. 10 은 어떤 전략의 요구량도 아니다 —
        // HEIKIN_ASHI_STOCH 205 · COMPOSITE_PULLBACK_MTF 201 · GRID 100.
        // 그래서 10~204 구간에서는 평가에 들어가고 전략 내부 가드가 "데이터 부족" HOLD 를
        // 돌려줬다. 신호는 틀리지 않지만 **장기 지표가 조용히 비활성된 채로 도는 것을
        // 아무도 모른다** — 세션은 정상 RUNNING 으로 보이고 남는 건 HOLD 사유뿐이다.
        //
        // 🔴 엔진 패리티 위반이었다. BacktestEngine:92 와 DynamicTradingService:844 는
        //    진작부터 getMinimumCandleCount() 를 쓴다(동적 경로는 2026-08-31 에 같은
        //    하드코딩 15 를 걷어냈다). **고정코인 LIVE/PAPER 경로만 기준이 달랐다.**
        //
        // 🔴 그런데 동적 경로처럼 `continue`(= 여기선 return) 로 막으면 안 된다.
        //    이 메서드는 캔들 가드 **뒤에서** 보유 포지션의 손절·익절·시간청산을 처리한다.
        //    문턱만 205 로 올리면 캔들이 모자란 동안 **열린 포지션이 방치된다** —
        //    지금까지 정상 처리되던 10~204 구간이 통째로 사각지대가 된다.
        //    동적 세션은 진입 후보를 훑는 루프라 그 구간에 포지션이 거의 없어 문제가 없었다.
        //    **같은 수정을 그대로 옮기면 안 되는 이유다.**
        int minCandles = TradingConstants.minimumCandlesFor(strategyType);
        boolean candlesShortOfStrategy = candles.size() < minCandles;
        if (candlesShortOfStrategy) {
            log.warn("전략 요구 캔들 미달 — 신호 평가만 건너뜀 (청산 로직은 계속): "
                            + "{} {} {}건 < {}건 필요 ({}, sessionId={})",
                    coinPair, timeframe, candles.size(), minCandles, strategyType, sessionId);
        }

        // 전략 평가 전 시장 레짐 선감지 — params 주입에 사용
        // (이전엔 evaluate 후 감지되었으나 ADX 필터 우회 등 평가-전 결정에 사용하기 위해 선행)
        //
        // detectRaw() 사용 이유: detect()는 stateful hysteresis(holdCount)를 쓰는데,
        // 매 평가마다 detector를 새로 만들면 holdCount가 항상 0으로 리셋되어 신규 레짐이
        // HYSTERESIS_CANDLES(3)에 도달하지 못하고 기본 previousRegime(RANGE)만 반환된다.
        // 즉 실제 시장이 TREND/VOLATILITY여도 항상 RANGE로 오판되던 버그가 있었다.
        // 선감지는 순간 레짐만 필요하므로 hysteresis 없는 detectRaw()로 실제 값을 사용한다.
        // (hysteresis가 필요한 전략은 내부에 persistent detector를 보유 — 영향 없음)
        MarketRegime preEvalRegime = null;
        if (candles.size() >= MarketRegimeDetector.MIN_CANDLE_COUNT) {
            try {
                preEvalRegime = new MarketRegimeDetector().detectRaw(candles);
            } catch (Exception e) {
                log.warn("레짐 선감지 실패 (sessionId={}): {}", sessionId, e.getMessage());
            }
        }

        // 전략 신호 평가
        Map<String, Object> params = new java.util.HashMap<>(
                session.getStrategyParams() != null ? session.getStrategyParams() : Collections.emptyMap());
        params.put("coinPair", coinPair);
        // 타임프레임도 전략에 알린다 (2026-09-08) — COMPOSITE 계열이 레짐별 가중치를
        // 조회할 때 이 값으로 키를 좁힌다. 같은 전략·코인·레짐이라도 H1/M15 성적은
        // 부호가 반대인 경우가 있어, 합치면 가중치가 서로 상쇄된다.
        params.put("timeframe", session.getTimeframe());
        if (session.getStartedAt() != null) {
            params.put("sessionStartedAt", session.getStartedAt().toEpochMilli());
        }
        // RANGE 레짐에서 ADX 임계 완화 금지:
        // 이전에 adxThreshold=15.0 완화 코드가 있었으나 추세 추종 전략이 횡보장에서
        // 더 많은 신호를 발생시켜 손실을 키우는 원인이 됨 (30일 분석 2026-06-30 제거).
        // ORDERBOOK_IMBALANCE 전략: REST API로 실시간 호가창 주입 (캔들 근사 대신 실값 사용)
        if ("ORDERBOOK_IMBALANCE".equals(strategyType) && upbitRestClient != null) {
            try {
                List<Map<String, Object>> orderbook = upbitRestClient.getOrderbook(coinPair);
                if (!orderbook.isEmpty()) {
                    Map<String, Object> ob = orderbook.get(0);
                    params.put("bidVolume", ob.get("total_bid_size"));
                    params.put("askVolume", ob.get("total_ask_size"));
                }
            } catch (Exception e) {
                log.warn("호가창 조회 실패, 캔들 근사 방식으로 대체 (sessionId={}): {}", sessionId, e.getMessage());
            }
        }
        BigDecimal currentPrice = candles.get(candles.size() - 1).getClose();

        // BLACK_SWAN_GUARD — 매 tick 최신 캔들로 평가(닫힌 캔들 게이팅과 무관, 안전장치는 즉시 반응해야 함).
        BlackSwanGuard.Result blackSwanGuard = BlackSwanGuard.check(candles);

        // BTC_MARKET_GUARD — BTC 1시간 급락 시 코인 무관 전체 신규 진입 차단(2026-07-02 codex 분석 §6).
        // BTC 세션은 candles 재사용, 그 외 코인은 별도 조회(같은 timeframe, DB 캐시 조회라 저비용).
        // 🔴 2026-10-15 리뷰 8회차: BTC 캔들이 없거나 낡으면 "미발동" 이 아니라 판정 불가 — 매수를 막는다(DYNAMIC 과 같다).
        BtcMarketGuard.Result btcMarketGuard = btcMarketGate(coinPair, timeframe, candles);

        // 시장 레짐 — evaluate 전에 이미 감지됨 (preEvalRegime). 재감지 불필요.
        final String regimeName = preEvalRegime != null ? preEvalRegime.name() : null;

        // ── 닫힌 캔들 게이팅 ──────────────────────────────────────────────────
        // 60초 스케줄이 같은 미완성 캔들을 반복 평가하지 않도록, 새 닫힌 캔들이 생긴 경우에만
        // 전략 신호를 평가한다(H1=1시간 1회, M15=15분 1회). 손절/익절·서킷브레이커 감시는
        // 이 게이트와 무관하게 매 tick(60초) 그대로 수행된다.
        long periodMin = TimeframeUtils.toMinutes(timeframe);
        Instant lastCandleTime = candles.get(candles.size() - 1).getTime();
        // v1.152 D: 닫힌 봉 판정은 공통 시계(EntryClock — 운영 기본 시스템 UTC, 회차 마감 E 와 같은 시계)로 본다.
        boolean lastCandleClosed = !lastCandleTime.plus(periodMin, ChronoUnit.MINUTES).isAfter(entryClock != null ? entryClock.now() : Instant.now());
        // 마지막 캔들이 아직 형성 중이면 직전(닫힌) 캔들 기준으로 평가한다 — 백테스트와 동일 의미.
        List<Candle> evalCandles = (lastCandleClosed || candles.size() < 2)
                ? candles : candles.subList(0, candles.size() - 1);
        Instant closedCandleTime = evalCandles.get(evalCandles.size() - 1).getTime();
        Instant prevEvaluated = lastEvaluatedClosedCandle.get(sessionId);
        boolean newClosedCandle = prevEvaluated == null || closedCandleTime.isAfter(prevEvaluated);

        StrategySignal signal;
        StrategyLogEntity savedSignalLog = null;
        if (candlesShortOfStrategy) {
            // 전략 요구 캔들 미달 (Wave 4-N) — 신호 평가만 건너뛴다.
            // 🔴 사이클을 return 하지 않는 것이 요점이다. 아래의 손절·익절·시간청산이
            //    그대로 돌아야 한다 — 캔들이 모자라다고 열린 포지션을 방치할 수는 없다.
            // 종전에는 이 구간에서 평가에 들어간 뒤 전략 내부 가드가 HOLD 를 돌려줬다.
            // 결과는 같지만 **이유가 밖에서 보이지 않았다** — 이제 사유가 신호에 남는다.
            signal = StrategySignal.hold(String.format(
                    "전략 요구 캔들 미달: %d < %d (%s)", candles.size(), minCandles, strategyType));
        } else if (!newClosedCandle) {
            // 이미 평가한 닫힌 캔들 — 전략 신호 평가 스킵 (손절/익절 감시는 아래에서 계속).
            log.debug("닫힌 캔들 미갱신 — 전략 평가 스킵 (sessionId={}, closedCandle={})",
                    sessionId, closedCandleTime);
            signal = StrategySignal.hold("닫힌 캔들 미갱신 — 전략 평가 스킵");
        } else {
            lastEvaluatedClosedCandle.put(sessionId, closedCandleTime);
            com.cryptoautotrader.strategy.Strategy strategyInstance =
                    StrategyRegistry.hasFactory(strategyType)
                            ? sessionStatefulStrategies.computeIfAbsent(sessionId,
                                    id -> StrategyRegistry.createNew(strategyType))
                            : StrategyRegistry.get(strategyType);
            signal = strategyInstance.evaluate(evalCandles, params);
            log.debug("세션 전략 신호 (sessionId={}): {} {} -> {} ({})",
                    sessionId, strategyType, coinPair, signal.getAction(), signal.getReason());

            // EMA200 레짐 필터: BUY 신호를 EMA200 위에서만 허용 (DOGE 예외는 2026-07-15 제거 — 세션 189 반증).
            // 백테스트(BacktestEngine)와 동일 로직을 Ema200RegimeGate 단일 진실 소스로 통합 (P1-B).
            // 평균회귀 계열(isExempt)은 EMA200 아래 과매도 진입이 전제라 게이트를 건너뛴다.
            boolean ema200Pass = Ema200RegimeGate.isExempt(strategyType)
                    || Ema200RegimeGate.allowsBuy(evalCandles, coinPair);
            if (signal.getAction() == StrategySignal.Action.BUY && !ema200Pass) {
                log.debug("EMA200 레짐 필터 — BUY 차단 (sessionId={}, {})", sessionId, coinPair);
                signal = StrategySignal.hold("EMA200 레짐 필터 — 현재가 EMA200 이하");
            }

            // RANGE 레짐 게이트: 추세 추종 전략의 신규 BUY 진입 차단 (SELL은 기존 포지션 청산이므로 허용).
            // 근거: 30일 신호품질 분석 2026-06-30 — RANGE 레짐 실전 승률 18.8%, -10,981원 손실.
            if (preEvalRegime == MarketRegime.RANGE
                    && signal.getAction() == StrategySignal.Action.BUY
                    && RangeRegimeGate.isBlocked(strategyType)) {
                log.debug("RANGE 레짐 게이트 — BUY 차단 (sessionId={}, {}, {})", sessionId, strategyType, coinPair);
                signal = StrategySignal.hold("RANGE 레짐 — 추세 추종 전략 횡보장 신규 진입 차단");
            }

            // BLACK_SWAN_GUARD: 코인별 서킷 브레이커 — 1시간 내 -5% 급락 또는 거래량 5배 급증 시
            // 신규 진입 차단 (2026-04-30 로드맵 ⭐⭐⭐, 2026-07-02 구현). 코인 단위 게이트이며
            // 청산(SELL)에는 영향 없음 — 보유 포지션은 SL/TP가 항상 별도로 방어한다(아래 SL 강화 참조).
            if (signal.getAction() == StrategySignal.Action.BUY && blackSwanGuard.triggered()) {
                log.warn("BLACK_SWAN_GUARD 발동 — BUY 차단 (sessionId={}, {}): {}",
                        sessionId, coinPair, blackSwanGuard.reason());
                signal = StrategySignal.hold("BLACK_SWAN_GUARD 발동 — " + blackSwanGuard.reason());
            }

            // BTC_MARKET_GUARD: BTC 1시간 -1.5% 이상 급락 시 코인 무관 전체 신규 진입 차단.
            // 업비트 KRW 마켓은 BTC와 알트 상관관계가 높아 BTC 급락이 알트 동반 급락으로
            // 이어지는 경우가 많다 (2026-07-02 codex 분석 §6). 청산(SELL)에는 영향 없음.
            if (signal.getAction() == StrategySignal.Action.BUY && btcMarketGuard.blocksEntry()) {
                String what = btcMarketGuard.unknown() ? "판정 불가" : "발동";
                log.warn("BTC_MARKET_GUARD {} — BUY 차단 (sessionId={}, {}): {}",
                        what, sessionId, coinPair, btcMarketGuard.reason());
                signal = StrategySignal.hold("BTC_MARKET_GUARD " + what + " — " + btcMarketGuard.reason());
            }

            // 전략 로그 DB 저장 (신호 품질 + 레짐 + 지표 스냅샷)
            try {
                // BUY/SELL 신호의 confidence: strength(0~100) → 0.0~1.0
                BigDecimal conf = (signal.getAction() != StrategySignal.Action.HOLD)
                        ? signal.getStrength().divide(BigDecimal.valueOf(100), 4, RoundingMode.HALF_UP)
                        : null;
                StrategyLogEntity logEntity = StrategyLogEntity.builder()
                        .rulesetHash(rulesetRegistry.hashFor(session))
                        .strategyName(strategyType)
                        .coinPair(coinPair)
                        .timeframe(session.getTimeframe())
                        .signal(signal.getAction().name())
                        .reason(signal.getReason())
                        .marketRegime(regimeName)
                        .sessionType("LIVE")
                        .sessionId(sessionId)
                        .signalPrice(currentPrice)
                        .confidenceScore(conf)
                        .indicatorsJson(buildIndicatorsJson(evalCandles, closedCandleTime, lastCandleClosed, ema200Pass))
                        .build();
                savedSignalLog = strategyLogRepository.save(logEntity);
            } catch (Exception e) {
                log.warn("전략 로그 저장 실패: {}", e.getMessage());
            }
        }

        Optional<PositionEntity> openPos = positionRepository
                .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "OPEN");

        // ── 익절/손절 체크 (전략 신호보다 우선) ──────────────────
        if (openPos.isPresent()) {
            PositionEntity pos = openPos.get();
            BigDecimal pnlPct = currentPrice.subtract(pos.getAvgPrice())
                    .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                    .multiply(BigDecimal.valueOf(100));
            BigDecimal rawStopLoss = session.getStopLossPct() != null
                    ? session.getStopLossPct() : exitConfig().getStopLossPct();

            // BLACK_SWAN_GUARD — 발동 시 알림만 보내고 **SL은 건드리지 않는다**.
            //
            // 2026-08-06 개편(동적 세션 2026-07-31 개편을 LIVE에도 이식): 이전에는 발동 시
            // 현재가 기준 1×ATR로 SL을 단방향 조임(ratchet)했다. 이는 방향이 정반대인 구조적
            // 오류다 — 변동성이 폭증할 때 SL을 **좁히면** 정상 등락에 확실히 걸린다. 동적 세션
            // 실측 피해: pos 2368(KAITO, 조임 후 SL -3.54%)과 2375(EDGE, -2.96%)가 둘 다
            // 강제청산됐고 KAITO는 4시간 뒤 **+1.23%**로 회복했다 — 조임이 없었다면 이익이었을
            // 포지션을 조임이 손실로 확정시켰다. 실계좌인 LIVE에 이 경로가 더 오래 남아 있었다.
            //
            // 블랙스완 방어는 신규 진입 차단(위 BUY 게이트)이 담당하며 그쪽은 실제로 유효하다.
            // 보유 포지션의 방어는 진입 시점에 확정된 SL이 그대로 담당한다.
            if (blackSwanGuard.triggered()) {
                log.warn("BLACK_SWAN_GUARD 발동 (sessionId={}, {}): {} — SL 유지 {} (조임 없음)",
                        sessionId, coinPair, blackSwanGuard.reason(), pos.getStopLossPrice());
            }

            // 익절 체크: 저장된 takeProfitPrice 도달 시 청산
            if (pos.getTakeProfitPrice() != null
                    && currentPrice.compareTo(pos.getTakeProfitPrice()) >= 0) {
                log.info("익절 발동 (sessionId={}): {} 현재가={} 익절가={} 손익률={}%",
                        sessionId, coinPair, currentPrice, pos.getTakeProfitPrice(), pnlPct);
                executeSessionSell(session, pos, currentPrice,
                        "익절 발동 — 현재가 " + currentPrice + " ≥ 익절가 " + pos.getTakeProfitPrice(),
                        ExitReason.TAKE_PROFIT);
                return;
            }

            // 시간 초과 청산 (time stop, 2026-08-06 DYNAMIC과 통합) — SL/TP는 가격 기반이라
            // 저변동 종목에서는 영원히 도달하지 않는다. 세션 194 BTC 136시간 고착이 이 갭의
            // 실측 사례다. 기본값 0(비활성)이라 명시적으로 켠 세션에만 영향을 준다.
            if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
                long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
                log.warn("시간 초과 청산 (sessionId={}): {} 보유 {}h ≥ {}h pnl={}%",
                        sessionId, coinPair, heldHours, session.getMaxHoldHours(), pnlPct);
                // 🔴 알림은 **청산에 성공한 뒤에만** 보낸다 (2026-10-07) — 순서를 뒤집으면 청산
                //    실패 시 매 틱 알림만 나간다. LIVE 201 이 그 구조로 4일간 5,800건을 보냈다.
                if (executeSessionSell(session, pos, currentPrice, String.format(
                        "시간 초과 청산 — 보유 %d시간 ≥ %d시간 (pnl %s%%)",
                        heldHours, session.getMaxHoldHours(), pnlPct.setScale(2, RoundingMode.HALF_UP)),
                        ExitReason.TIME_STOP)) {
                    telegramService.notifyTimeStop(coinPair, heldHours, session.getMaxHoldHours(),
                            pnlPct.doubleValue(), sessionId);
                }
                return;
            }

            // 낙폭 경고: 손절 한도의 50% 이상 손실이고 아직 손절 미도달 시 (30분 쿨다운)
            BigDecimal stopLossNeg = rawStopLoss.negate();
            BigDecimal warningThreshold = stopLossNeg.multiply(new BigDecimal("0.5"));
            if (pnlPct.compareTo(warningThreshold) <= 0 && pnlPct.compareTo(stopLossNeg) > 0) {
                Instant lastWarn = lastDrawdownWarning.get(sessionId);
                boolean cooldownPassed = lastWarn == null ||
                        Duration.between(lastWarn, Instant.now()).toMinutes() >= DRAWDOWN_WARNING_COOLDOWN_MIN;
                if (cooldownPassed) {
                    telegramService.notifyDrawdownWarning(
                            sessionId, coinPair, pnlPct.doubleValue(), rawStopLoss.doubleValue());
                    lastDrawdownWarning.put(sessionId, Instant.now());
                }
            }

            // 손절 체크: 저장된 stopLossPrice 우선, 없으면 세션 stopLossPct % 비교 (기존 포지션 하위 호환)
            boolean slTriggered = (pos.getStopLossPrice() != null)
                    ? currentPrice.compareTo(pos.getStopLossPrice()) <= 0
                    : pnlPct.compareTo(stopLossNeg) <= 0;
            if (slTriggered) {
                log.warn("손절 발동 (sessionId={}): {} 현재가={} 손익률={}% (손절가={}/한도={}%)",
                        sessionId, coinPair, currentPrice, pnlPct,
                        pos.getStopLossPrice() != null ? pos.getStopLossPrice() : "pct",
                        rawStopLoss);
                // 🔴 알림은 청산 성공 뒤에만 — 위 time stop 과 같은 이유다 (2026-10-07).
                if (executeSessionSell(session, pos, currentPrice,
                        "손절 발동 -- 손익률 " + pnlPct + "%", ExitReason.STOP_LOSS)) {
                    telegramService.notifyStopLoss(coinPair, pnlPct.doubleValue(), sessionId);
                }
                return;
            }
        }

        final StrategySignal finalSignal = signal;
        final StrategyLogEntity signalLogRef = savedSignalLog;
        try {
        switch (signal.getAction()) {
            case BUY -> {
                boolean hasClosingPos = positionRepository
                        .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "CLOSING").isPresent();
                if (openPos.isEmpty() && !hasClosingPos) {
                    String buyReason = String.format("전략 신호: %s -- %s", strategyType, finalSignal.getReason());
                    if (entryPriorityRounds.isActive()) {
                        // 🔴 등록 단계 (2026-10-14, 선행 조건 3-e): 여기서 사지 않는다. 같은 마감 캔들의 후보를 모아 마감 뒤
                        //    사전 등록 순서로 승인한다 — 평가가 빨리 끝난 세션이 슬롯을 먼저 갖지 않게.
                        final String regimeAtSignal = regimeName;
                        final List<Candle> candlesAtSignal = evalCandles;
                        final EntryPriorityRounds.RoundKey roundKey =
                                new EntryPriorityRounds.RoundKey(timeframe, candlesAtSignal.get(candlesAtSignal.size() - 1).getTime());
                        final Instant expiresAt = EntryPriorityRounds.expiry(roundKey);
                        String notQueued = entryPriorityRounds.submit(new EntryPriorityRounds.Candidate(
                                "LIVE", sessionId, coinPair, roundKey,
                                () -> approveQueuedEntry(sessionId, coinPair, buyReason, finalSignal,
                                        regimeAtSignal, candlesAtSignal, signalLogRef, expiresAt),
                                expired -> saveSignalQuality(signalLogRef, false, expired)),
                                judgeNow());   // 후보 접수 판단 시각 — 회차 마감과 같은 판단 시계(v1.155 §3)
                        if (notQueued != null) {
                            saveSignalQuality(signalLogRef, false, notQueued);
                        }
                        return;
                    }
                    RiskCheckResult riskResult = riskManagementService.checkRisk();
                    if (!riskResult.isApproved()) {
                        log.warn("리스크 한도 초과로 매수 차단 (sessionId={}): {}", sessionId, riskResult.getReason());
                        saveSignalQuality(signalLogRef, false, "리스크 한도: " + riskResult.getReason());
                        return;
                    }
                    executeSessionBuy(session, coinPair, currentPrice, buyReason, finalSignal, regimeName, evalCandles, null);
                    saveSignalQuality(signalLogRef, true, null);
                } else {
                    String reason;
                    if (openPos.isPresent()) {
                        // 신호 강도와 현재 포지션 손익률 비교 — 향후 피라미딩/교체 정책 데이터 수집용
                        PositionEntity heldPos = openPos.get();
                        BigDecimal newStrength = finalSignal.getStrength() != null
                                ? finalSignal.getStrength() : BigDecimal.ZERO;
                        BigDecimal heldPnlPct = (heldPos.getAvgPrice() != null
                                && heldPos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                                ? currentPrice.subtract(heldPos.getAvgPrice())
                                        .divide(heldPos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                                        .multiply(BigDecimal.valueOf(100))
                                        .setScale(2, RoundingMode.HALF_UP)
                                : BigDecimal.ZERO;
                        long heldMin = heldPos.getOpenedAt() != null
                                ? Duration.between(heldPos.getOpenedAt(), Instant.now()).toMinutes() : -1;
                        reason = String.format(
                                "이미 포지션 보유 중 (신규신호강도=%s, 보유포지션 pnl=%s%%, 보유시간=%d분)",
                                newStrength.toPlainString(), heldPnlPct.toPlainString(), heldMin);
                    } else {
                        reason = "포지션 청산 진행 중";
                    }
                    saveSignalQuality(signalLogRef, false, reason);
                }
            }
            case SELL -> {
                if (openPos.isPresent()) {
                    PositionEntity pos = openPos.get();
                    Instant openedAt = pos.getOpenedAt();
                    long heldMinutes = openedAt != null
                            ? Duration.between(openedAt, judgeNow()).toMinutes()   // B01 접점 ③ 최소 보유 시간 (v1.154 §5)
                            : Long.MAX_VALUE;
                    BigDecimal heldPnlPctSell = (pos.getAvgPrice() != null
                            && pos.getAvgPrice().compareTo(BigDecimal.ZERO) > 0)
                            ? currentPrice.subtract(pos.getAvgPrice())
                                    .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP)
                                    .multiply(BigDecimal.valueOf(100))
                                    .setScale(3, RoundingMode.HALF_UP)
                            : BigDecimal.ZERO;
                    // 판정은 SignalExitGate 공용 (2026-09-08) — 그 전에는 같은 조건식이 네 벌이었다.
                    // 로그·기록 방식은 엔진마다 다르므로 그 부분만 여기 남긴다.
                    SignalExitGate.Decision sellGate = SignalExitGate.decide(
                            heldMinutes, heldPnlPctSell,
                            MIN_HOLD_MINUTES_FOR_SIGNAL_EXIT, MIN_PNL_PCT_FOR_SIGNAL_EXIT,
                            LOSS_ESCAPE_THRESHOLD);
                    if (!sellGate.allowed()) {
                        log.info("SELL 신호 차단 (sessionId={}): {} {}", sessionId, coinPair, sellGate.reason());
                        saveSignalQuality(signalLogRef, false, sellGate.reason());
                    } else {
                        executeSessionSell(session, pos, currentPrice,
                                String.format("전략 신호: %s -- %s (pnl=%s%%)",
                                        strategyType, finalSignal.getReason(), heldPnlPctSell.toPlainString()),
                                ExitReason.STRATEGY_SIGNAL);
                        saveSignalQuality(signalLogRef, true, null);
                    }
                } else {
                    saveSignalQuality(signalLogRef, false, "청산할 포지션 없음");
                }
            }
            default -> { /* HOLD — 신호 품질 추적 불필요 */ }
        }
        } catch (RuntimeException e) {
            // BUY/SELL 처리 중 예외 — saveSignalQuality 미갱신으로 신호 로그가 초기 상태(blockedReason=null)로
            // 남아 "실행 0건" 가짜 통계 발생. 예외 사유를 명시적으로 기록한 뒤 상위로 재전파.
            if (signalLogRef != null && finalSignal.getAction() != StrategySignal.Action.HOLD) {
                String exMsg = e.getClass().getSimpleName()
                        + (e.getMessage() != null ? ": " + e.getMessage() : "");
                if (exMsg.length() > 480) exMsg = exMsg.substring(0, 480);
                saveSignalQuality(signalLogRef, false, "예외: " + exMsg);
            }
            throw e;
        }

        // 미실현 손익 업데이트
        updateSessionUnrealizedPnl(session, coinPair, currentPrice);
    }

    /**
     * 회차 승인 차례에 부른다 (2026-10-14) — 평가 때와 지금 사이에 바뀐 것을 다시 확인한 뒤 같은 매수 경로를 탄다.
     *
     * <p>🔴 2026-10-15: 승인은 평가보다 최대 마감 유예(5분)만큼 늦다. 즉시 진입이었다면 주문 직전에 봤을 것을 <b>승인 시점에 다시
     * 본다</b> — 정지 상태 · 보유 · 세션 서킷 브레이커 · 전역 위험 한도 · 최신 캔들의 블랙스완·BTC 급락 관문(이 엔진은 진행 중
     * 캔들로 매 틱 판정한다). 주문 금액은 승인 시점에 다시 읽은 가용 자금으로, 가격(수량·손절·익절 기준)은 승인 시점 현재가로
     * 계산한다 — 즉시 진입이 주문 직전 현재가를 쓰던 것과 같은 의미다. 공유 풀 한도·슬롯·손실 한도는 예약 경계가 본다.</p>
     *
     * @return 진입했으면 {@code null}, 아니면 사유
     */
    String approveQueuedEntry(Long sessionId, String coinPair, String reason,
                              StrategySignal signal, String marketRegime, List<Candle> evalCandles,
                              StrategyLogEntity signalLog) {
        return approveQueuedEntry(sessionId, coinPair, reason, signal, marketRegime, evalCandles, signalLog, null);
    }

    /** @param entryExpiresAt 승인 실행 만료(N15) — 계좌 잠금 안 예약 직전에 다시 본다. {@code null} 이면 보지 않는다. */
    String approveQueuedEntry(Long sessionId, String coinPair, String reason,
                              StrategySignal signal, String marketRegime, List<Candle> evalCandles,
                              StrategyLogEntity signalLog, Instant entryExpiresAt) {
        String result;
        LiveTradingSessionEntity session = sessionRepository.findById(sessionId).orElse(null);
        if (session == null || !"RUNNING".equals(session.getStatus())) {
            result = "승인 차례에 세션이 실행 중이 아니다";
        } else if (positionRepository.findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "OPEN").isPresent()
                || positionRepository.findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "CLOSING").isPresent()) {
            result = "승인 차례에 이미 포지션이 있다";
        } else {
            List<Candle> latest = freshCandles(coinPair, session.getTimeframe(), fetchRecentCandles(coinPair, session.getTimeframe()));
            result = approvalTimeGate(session, coinPair, latest);
            if (result == null) {
                BigDecimal priceNow = latest.get(latest.size() - 1).getClose();
                result = executeSessionBuy(session, coinPair, priceNow, reason, signal, marketRegime, evalCandles, entryExpiresAt);
            }
        }
        saveSignalQuality(signalLog, result == null, result);
        return result;
    }

    /** 승인 시점 관문 — 통과면 {@code null}. 서킷 브레이커가 걸렸으면 진입만 막는다(정지는 다음 틱의 평가가 한다). */
    private String approvalTimeGate(LiveTradingSessionEntity session, String coinPair, List<Candle> latest) {
        CircuitBreakerResult cb = riskManagementService.checkCircuitBreaker(session);
        if (cb.isTriggered()) {
            return "승인 차례에 서킷 브레이커 조건: " + cb.getReason();
        }
        RiskCheckResult riskResult = riskManagementService.checkRisk();
        if (!riskResult.isApproved()) {
            return "리스크 한도: " + riskResult.getReason();
        }
        if (latest.size() < 10) {
            return "승인 차례에 최신 캔들을 못 읽었다(" + latest.size() + "건)";
        }
        BlackSwanGuard.Result blackSwan = BlackSwanGuard.check(latest);
        if (blackSwan.triggered()) {
            return "승인 차례에 BLACK_SWAN_GUARD 발동 — " + blackSwan.reason();
        }
        BtcMarketGuard.Result btcGuard = btcMarketGate(coinPair, session.getTimeframe(), latest);
        if (btcGuard.blocksEntry()) {
            return "승인 차례에 BTC_MARKET_GUARD " + (btcGuard.unknown() ? "판정 불가" : "발동") + " — " + btcGuard.reason();
        }
        return null;
    }

    /** @return 주문 의도를 만들고 실행기에 넘겼으면 {@code null}, 아니면 사유 (2026-10-14 — 회차 승인이 결과를 알아야 한다) */
    private String executeSessionBuy(LiveTradingSessionEntity session,
                                    String coinPair, BigDecimal price, String reason,
                                    StrategySignal signal, String marketRegime,
                                    List<Candle> evalCandles, Instant entryExpiresAt) {
        // 사전 검증: 이미 이 세션에 활성 BUY 주문이 있으면 스킵 (orphan 포지션 방지)
        boolean hasPendingBuy = orderRepository.existsBySessionIdAndCoinPairAndSideAndStateIn(
                session.getId(), coinPair, "BUY", ACTIVE_ORDER_STATES);
        if (hasPendingBuy) {
            log.warn("매수 스킵: 세션({})에 이미 활성 BUY 주문이 있습니다 ({})", session.getId(), coinPair);
            return "이미 활성 매수 주문이 있다";
        }
        // 🔴 총괄 v1.191 §2: 연속 손실 줄에 확정 비용을 못 구한 청산이 걸리면 신규 매수만 막는다(즉시·회차 승인 공통 — 둘 다 여기를 지난다).
        //    서킷 브레이커 발동(비상 정지)이 아니며 보유·청산 경로는 건드리지 않는다.
        String costBlock = riskManagementService.costBasisEntryBlock(session);
        if (costBlock != null) {
            log.warn("매수 차단: 세션({}) {}", session.getId(), costBlock);
            return costBlock;
        }

        BigDecimal ratio = session.getInvestRatio() != null ? session.getInvestRatio() : exitConfig().getInvestRatio();
        BigDecimal baseAmount = session.getAvailableKrw().multiply(ratio);
        // 🔴 요청액은 예약 전에 둘째 자리 버림 — 이 금액으로 최소 주문·한도를 보고 예약한다 (리뷰 2026-10-31, {@link BalanceAmounts}).
        BigDecimal investAmount = BalanceAmounts.buyRequest(session.getMaxInvestment() != null
                ? baseAmount.min(session.getMaxInvestment())
                : baseAmount);
        if (investAmount.compareTo(BigDecimal.valueOf(5000)) < 0) {
            log.warn("매수 불가: 가용 자금 부족 ({}) sessionId={}",
                    session.getAvailableKrw(), session.getId());
            return "가용 자금 부족(최소 주문 5,000 미달)";
        }

        BigDecimal quantity = investAmount.divide(price, 8, RoundingMode.DOWN);
        if (quantity.compareTo(BigDecimal.ZERO) <= 0) {
            return "수량 0";
        }

        // 🔴 §8 한도 확인은 **예약 트랜잭션 안으로 옮겼다** (2026-10-12, V85).
        //
        //    종전에는 여기서 합계를 읽고 판단한 뒤, 포지션을 만들고 주문을 제출하고 **그다음에**
        //    차감했다. 읽기와 쓰기 사이에 직렬화가 없어 두 세션이 같은 합계를 읽고 둘 다 통과했다
        //    — 실측 **승인 2건 / 예약 합계 6,000 > 상한 5,000**(`ConcurrentEntryCapTest`).
        //
        //    🔴 거래소의 잔고 부족 거절을 안전장치로 쓸 수 없다. 계좌에 여유 자금이 있으면 로컬
        //    상한을 넘은 주문도 접수되고, 그 응답이 유실되면 초과분이 불명으로 남는다.
        //    그래서 한도 확인·자금 예약·슬롯·주문 의도를 계좌 잠금 아래 한 트랜잭션으로 묶는다.

        // SL/TP 계산 — ATR 기반 (2026-08-06, DYNAMIC과 ExitRuleCalculator 공유로 통합).
        // 이전에는 세션 stopLossPct 고정값만 썼다 — 07-31 DYNAMIC 개편이 LIVE엔 반쪽만
        // 적용된 상태였고, 세션 194 BTC가 136시간 물려 있던 원인 중 하나였다(SL 폭 자체는
        // 원인이 아니지만, 이제 두 서비스가 같은 함수를 쓰므로 앞으로의 개편은 자동으로
        // 양쪽에 적용된다).
        // 세션 strategy_params 의 slAtrMultiplier/tpRrMultiplier 오버라이드를 적용한다(손절폭 A/B).
        ExitRuleOverrides exitOverrides = ExitRuleOverrides.from(session.getStrategyParams());
        BigDecimal slPct = ExitRuleCalculator.resolveStopLossPct(
                session.getStopLossPct(), evalCandles, price, exitOverrides);
        BigDecimal atrStopLossPrice = price.multiply(BigDecimal.ONE.subtract(
                        slPct.divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP)))
                .setScale(8, RoundingMode.HALF_DOWN);

        // 전략 제안 SL은 존중하되 더 넓은 쪽을 채택한다 — 제안값이 ATR 기준보다 타이트하면
        // 휩쏘로 이어진다(DYNAMIC 07-31 개편과 동일한 근거).
        // exitOverrides 가 걸린 세션(손절폭 A/B)은 예외 — suggestedStopLoss 가 세션 오버라이드를
        // 모른 채 arm 과 무관하게 동일해서, min() 을 타면 오버라이드가 조용히 무효화된다(2026-08-24).
        BigDecimal stopLossPrice = (!exitOverrides.isPresent() && signal != null && signal.getSuggestedStopLoss() != null)
                ? signal.getSuggestedStopLoss().min(atrStopLossPrice)
                : atrStopLossPrice;

        BigDecimal takeProfitPrice = ExitRuleCalculator.resolveTakeProfitPrice(
                price, stopLossPrice, signal != null ? signal.getSuggestedTakeProfit() : null,
                exitOverrides);

        // 포지션 생성 (세션 연결)
        // size=0 으로 초기화: 주문 체결(FILLED) 후 handleBuyFill()에서 실제 체결 수량으로 갱신됨
        // 체결 전 size=0 이므로 updateSessionUnrealizedPnl()에서 totalAssetKrw가 가격에 따라 변동하지 않음
        String rulesetHash = rulesetRegistry.hashFor(session);
        PositionEntity pos = PositionEntity.builder()
                .rulesetHash(rulesetHash)
                .coinPair(coinPair)
                .side("BUY")
                .entryPrice(price)
                .avgPrice(price)
                .size(BigDecimal.ZERO)
                .investedKrw(investAmount)   // 차감된 KRW — 주문 엔티티 없이도 복원 가능하도록 저장
                .entryAllocationKrw(investAmount)   // 진입 배정액 — 포지션별 CAPITAL_LOSS 의 분모, 바뀌지 않는다 (V90)
                .status("OPEN")
                .sessionId(session.getId())
                .stopLossPrice(stopLossPrice)
                .takeProfitPrice(takeProfitPrice)
                .marketRegime(marketRegime)  // 진입 시점 시장 레짐
                .build();
        // 시장가 매수는 Upbit price 타입: quantity 필드에 KRW 금액(investAmount)을 전달해야 함
        OrderRequest order = new OrderRequest();
        order.setCoinPair(coinPair);
        order.setSide("BUY");
        order.setOrderType("MARKET");
        order.setQuantity(investAmount);
        order.setReason(reason);
        order.setSignalPrice(price);  // §14 drift 측정 기준가 — 신호 평가 시점 현재가
        order.setSessionId(session.getId());
        order.setSessionKind("LIVE");
        order.setEntryExpiresAt(entryExpiresAt);   // N15 — 잠금 안 예약 직전 만료 재검사

        // 🔴 **한도 확인 · 자금 예약 · 슬롯 · 주문 의도를 한 트랜잭션으로** (V85).
        //
        //    `reserveAndPrepareIntent` 가 계좌 잠금을 쥐고 한도를 보고 자금을 차감한다. 포지션은
        //    같은 트랜잭션에서 만들어 그 id 를 넘기므로 네 가지가 함께 커밋되거나 함께 롤백된다.
        //    거절은 `ReservationRejected` 로 올라와 트랜잭션을 되돌린다 — 오류가 아니므로 조용히
        //    끝낸다.
        //
        //    🔴 제출은 **커밋 이후**다. 미커밋 포지션을 @Async 스레드가 참조하는 종전 구조의
        //    위험이 사라진다 — 주문 의도도 이 트랜잭션에서 커밋되므로 참조할 것이 모두 확정이다.
        final PositionEntity posToCreate = pos;
        Long preparedOrderId;
        try {
            preparedOrderId = reservationTx.execute(st -> {
                PositionEntity saved = positionRepository.save(posToCreate);
                order.setPositionId(saved.getId());
                return orderExecutionEngine.reserveAndPrepareIntent(order);
            });
        } catch (OrderExecutionEngine.ReservationRejected rejected) {
            // 🔴 거절은 슬롯·의도와 함께 **롤백**됐다 — 차감 없는 size=0 포지션이 남지 않는다.
            log.warn("매수 예약이 거절돼 롤백했다 (sessionId={}, {}, 사유={}): {}",
                    session.getId(), coinPair, rejected.getCode(), rejected.getMessage());
            return "예약 거절(" + rejected.getCode() + "): " + rejected.getMessage();
        }
        if (preparedOrderId == null) {
            log.warn("[§8] 매수 차단: 한도를 넘어 예약하지 않았다 (sessionId={}, 매수금={})",
                    session.getId(), investAmount);
            return "예약하지 않았다";
        }

        try {
            orderExecutionEngine.submitPreparedOrder(preparedOrderId, order);
        } catch (RuntimeException dispatchFailed) {
            // 🔴 실행기가 작업을 받지 못했다(큐 포화 등). 이 의도를 claim 할 작업은 생기지 않으므로
            //    **지금 철회한다** — 시간이 지나기를 기다리지 않는다. 조건부라 경합이 있어도 안전하다.
            log.error("매수 의도를 실행기에 넘기지 못했다 — 철회한다 (orderId={}, sessionId={}): {}",
                    preparedOrderId, session.getId(), dispatchFailed.getMessage());
            orderExecutionEngine.withdrawUndispatchedIntent(preparedOrderId,
                    "실행기 디스패치 실패 — 제출하지 않았다: " + dispatchFailed.getClass().getSimpleName());
            return "실행기 디스패치 실패";
        }

        log.info("실전 매수 주문 (sessionId={}): {} {}개 @ {} 사유: {}",
                session.getId(), coinPair, quantity, price, reason);
        return null;
    }

    /**
     * @param exitReason 집계용 청산 사유 (V73). CLOSING 전환과 같은 UPDATE 로 기록되므로
     *                   비동기 매도가 확정되는 reconcile 시점까지 보존된다.
     */
    /**
     * 세션 포지션 청산. <b>CLOSING 전환에 성공했을 때만 {@code true}</b> 를 돌려준다 (2026-10-07).
     *
     * <p>🔴 종전에는 {@code void} 였고 호출부가 <b>청산 시도 전에</b> 텔레그램 알림을 보냈다.
     * 그래서 청산이 실패하면 <b>알림만 나가고 포지션은 남아</b> 다음 틱에 같은 분기를 다시 탔다 —
     * LIVE 201 KRW-DOGE 가 이 구조로 하루 1,442건을 4일간 보냈다
     * ({@link PositionStateTransition} 참조). 반환값을 보고 <b>실제로 청산된 경우에만</b> 알리도록
     * 호출부를 바꿨다. 근본 원인(트랜잭션 없는 전환)은 따로 고쳤고, 이것은 <b>다음에 다른 이유로
     * 청산이 실패해도 알림이 폭주하지 않게 하는 방어</b>다.</p>
     *
     * @return CLOSING 전환에 성공해 매도 주문을 제출했으면 {@code true}.
     *         수량 미감지·이미 CLOSING·매수 취소 정리 등으로 주문을 내지 않았으면 {@code false}.
     */
    private boolean executeSessionSell(LiveTradingSessionEntity session,
                                     PositionEntity pos, BigDecimal currentPrice,
                                     String reason, ExitReason exitReason) {
        // 매도 수량 검증 — position.size=null or 0 이면 매수 체결 미감지 상태
        if (pos.getSize() == null || pos.getSize().compareTo(BigDecimal.ZERO) <= 0) {
            // 매수 주문이 취소/실패됐는지 확인
            // 🔴 체결 없음이 **확인된** 매수만 (V87) — 확인되지 않은 CANCELLED 는 체결됐을 수 있다.
            Optional<OrderEntity> cancelledBuy = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                    .filter(OrderExecutionEngine::isConfirmedUnfilledBuy)
                    .findFirst();

            if (cancelledBuy.isPresent()) {
                // 매수 취소 확정 — 포지션 종료 + 차감됐던 KRW 복원
                // 원자적 CLOSE: reconcileOrphanBuyPositions()와 동시 실행 시 이중 KRW 복원 방지
                OrderEntity buyOrder = cancelledBuy.get();
                int closed = positionStateTransition.closeIfOpen(pos.getId(), Instant.now());
                if (closed == 0) {
                    log.debug("executeSessionSell: size=0 포지션 이미 정리됨, KRW 복원 스킵 (posId={})", pos.getId());
                    return false;
                }
                BigDecimal toRestore = restorableKrw(buyOrder, pos);
                if (toRestore != null) {
                    log.warn("매수 취소/실패 확인 — KRW 복원 (posId={}, sessionId={}, 복원금액={})",
                            pos.getId(), session.getId(), toRestore);
                    final BigDecimal restoreAmount = toRestore;
                    balanceUpdater.apply(session.getId(),
                            s -> s.setAvailableKrw(s.getAvailableKrw().add(restoreAmount)));
                }
                return false;
            }

            // 아직 주문 체결 대기 중 — 다음 틱 재시도
            log.warn("매도 건너뜀: position.size={} (sessionId={}, posId={}). 매수 체결 미감지 — 다음 틱에 재시도됩니다.",
                    pos.getSize(), session.getId(), pos.getId());
            return false;
        }

        // 원자적 CLOSING 전환 — status='OPEN'일 때만 전환하고, 아니면 매도 주문을 제출하지 않는다.
        //
        // 2026-08-18: 기존에는 setStatus("CLOSING") + save() 였다. 이 방식은 "이미 다른 경로가
        // 매도 중"인 상태를 감지하지 못해 같은 포지션에 시장가 매도를 두 번 낼 수 있다. 실제로
        // time stop 최초 발동 시 LIVE 198이 60초 간격으로 SELL 8724(FILLED)·8725(HTTP 400
        // insufficient_funds_ask)를 연달아 제출했다.
        //
        // DYNAMIC은 2026-07-02 감사(#2 시장가 이중 매도 race)에서 이미 markClosingIfOpen으로
        // 전환했는데 LIVE에는 이식되지 않았다 — 같은 계정을 공유하므로 LIVE의 중복 매도가
        // 다른 세션 포지션의 코인을 팔 수 있어 위험은 오히려 LIVE 쪽이 크다.
        // 주문 요청 — sessionId/positionId를 request에 미리 설정 (@Async 리턴값 의존 회피)
        OrderRequest order = new OrderRequest();
        order.setCoinPair(pos.getCoinPair());
        order.setSide("SELL");
        order.setOrderType("MARKET");
        order.setQuantity(pos.getSize());
        order.setReason(reason);
        order.setSignalPrice(currentPrice);  // §14 drift 측정 기준가 — 청산 트리거 시점 현재가
        order.setSessionId(session.getId());
        order.setSessionKind("LIVE");
        order.setPositionId(pos.getId());
        // 🔴 v1.158 결정 3: CLOSING 전환과 매도 의도를 한 트랜잭션으로 — 의도 생성 전 청산 확인이 주문 부재로 OPEN 되돌리는 경합 제거.
        if (!orderExecutionEngine.markClosingWithSellIntent(pos.getId(), Instant.now(), exitReason, order).marked()) {
            log.debug("매도 건너뜀: 이미 CLOSING/CLOSED (posId={}, sessionId={})",
                    pos.getId(), session.getId());
            return false;
        }

        // KRW 복원·손익 확정은 reconcileClosingPositions()에서 실제 체결가 기반으로 처리
        log.info("실전 매도 주문 제출 (sessionId={}): {} {}개 (CLOSING 상태, 체결 대기)",
                session.getId(), pos.getCoinPair(), pos.getSize());
        return true;
    }

    private void updateSessionUnrealizedPnl(LiveTradingSessionEntity session,
                                              String coinPair, BigDecimal currentPrice) {
        positionRepository.findBySessionKindAndSessionIdAndCoinPairAndStatus(
                "LIVE", session.getId(), coinPair, "OPEN").ifPresent(pos -> {
            BigDecimal unrealized = currentPrice.subtract(pos.getAvgPrice())
                    .multiply(pos.getSize());
            // 🔴 엔티티 저장이 아니라 한 열만 — 낡은 엔티티로 행 전체를 덮으면 그 사이 다른 경로가 커밋한 CLOSED·CLOSING 이 되돌아간다
            //    (재시작 시험 S18b 이중 매도, 2026-10-16). DYNAMIC 과 같다.
            positionRepository.updateUnrealizedPnlIfOpen(pos.getId(), unrealized);

            // 세션 총자산 업데이트 (size=0이면 매수 미체결 상태 — totalAssetKrw 갱신 보류)
            if (pos.getSize().compareTo(BigDecimal.ZERO) > 0) {
                final BigDecimal posValue = pos.getSize().multiply(currentPrice);
                // 낙관적 락 하에서 availableKrw 최신값을 기준으로 재계산
                balanceUpdater.apply(session.getId(),
                        s -> s.setTotalAssetKrw(s.getAvailableKrw().add(posValue)));
            }
        });
    }

    // -- 내부: 세션 포지션 청산 ----------------------------------

    private void closeSessionPositions(LiveTradingSessionEntity session, String reason) {
        List<PositionEntity> openPositions =
                positionRepository.findBySessionKindAndSessionIdAndStatus("LIVE", session.getId(), "OPEN");

        for (PositionEntity pos : openPositions) {
            try {
                // size=0 포지션: 매수 체결 미완료 상태 — 매수 주문의 상태로 가른다 (SELL 주문 불필요)
                if (pos.getSize().compareTo(BigDecimal.ZERO) <= 0) {
                    EmptyPositionOutcome outcome = settleEmptyPosition(pos, session.getId());
                    if (outcome == EmptyPositionOutcome.WAITING) {
                        // 🔴 열어 두고 **정리 대기로 등록한다** (V87). 늦은 체결이 오면 수량이 생기고, 정리
                        //    작업이 정지의 청산 정책으로 닫는다. 철회·체결 없는 취소가 확인되면 예약을 복원한다.
                        registerStopCleanup(pos, session.getId());
                        log.warn("정지 — 매수 확인 전인 size=0 포지션은 열어 두고 정리 대기로 둔다 "
                                + "(posId={}, sessionId={})", pos.getId(), session.getId());
                    }
                    continue;
                }
                // 원자적 CLOSING 전환 — executeSessionSell과 동일 이유(중복 매도 방지, 2026-08-18).
                // 정지/비상정지 경로가 tick의 매도와 겹칠 수 있다.
                // 운영자 개입 청산 — 청산가가 시장이 아니라 정지 시각으로 정해진다.
                OrderRequest sellOrder = new OrderRequest();
                sellOrder.setCoinPair(pos.getCoinPair());
                sellOrder.setSide("SELL");
                sellOrder.setOrderType("MARKET");
                sellOrder.setQuantity(pos.getSize());
                sellOrder.setReason(reason);
                sellOrder.setSessionId(session.getId());
                sellOrder.setSessionKind("LIVE");
                sellOrder.setPositionId(pos.getId());
                // 🔴 v1.158 결정 3: CLOSING 전환과 매도 의도를 한 트랜잭션으로 — 의도 생성 전 청산 확인이 주문 부재로 OPEN 되돌리는 경합 제거.
                if (!orderExecutionEngine.markClosingWithSellIntent(pos.getId(), Instant.now(),
                        ExitReason.FORCED_STOP, sellOrder).marked()) {
                    log.debug("세션 청산 건너뜀: 이미 CLOSING/CLOSED (posId={}, sessionId={})",
                            pos.getId(), session.getId());
                    continue;
                }

                // 🔴 정리 대기로 등록한다 (V87) — 이 매도가 실패해 OPEN 으로 되돌아가도 정리 작업이 다시 낸다.
                //    완료는 포지션이 CLOSED 로 확인될 때만이다.
                registerStopCleanup(pos, session.getId());

                log.info("세션 포지션 청산 주문: sessionId={} {} 수량={}",
                        session.getId(), pos.getCoinPair(), pos.getSize());
            } catch (Exception e) {
                log.error("세션 포지션 청산 실패 (sessionId={}, posId={}): {}",
                        session.getId(), pos.getId(), e.getMessage());
            }
        }
        // 🔴 닫히지 않은 포지션은 **모두** 정리 대기로 등록한다 — 위 처리가 끝난 **뒤에** 다시 읽는다 (2026-10-29, #5).
        //    매도가 진행 중인 CLOSING 포지션은 그 매도가 실패·취소돼 OPEN 으로 되돌아가면 정지된 세션에서 아무도 다시 팔지 않는다
        //    (2026-10-13). 종전에는 CLOSING 을 **위 처리 전에** 한 번 읽고, OPEN 은 CLOSING 전환에 성공한 것만 등록했다 —
        //    그 사이 WS 손절·평가 틱이 먼저 CLOSING 으로 바꾸면 전환이 0 을 받아 **등록 없이 건너뛰었다**
        //    (`StopVersusInFlightExitRaceTest` 재현: 정지 STOPPED · 포지션 CLOSING · 정리 대기 없음). 등록은 중복되지 않는다.
        //    위에서 예외로 건너뛴 OPEN 포지션도 여기서 등록돼 정리 작업이 다시 낸다. 등록만 하고 매도는 내지 않는다.
        //    🔴 두 상태를 **한 SQL** 로 읽는다 (리뷰 29차) — CLOSING·OPEN 을 따로 읽으면 그 사이 거절된 매도가 OPEN 으로 되돌아오고
        //    WS 가 다시 CLOSING 으로 바꾼 포지션을 둘 다 놓쳤다(`StopVersusInFlightExitRaceTest` 두 조회 사이 뒤집힘).
        positionRepository.findBySessionKindAndSessionIdAndStatusIn("LIVE", session.getId(), List.of("OPEN", "CLOSING"))
                .forEach(p -> registerStopCleanup(p, session.getId()));
    }

    /**
     * 미체결 매수 포지션의 KRW 복원 — <b>포지션 전환과 잔액 반영을 한 트랜잭션으로 묶는다</b>
     * (2026-10-07).
     *
     * <p>🔴 왜 한 트랜잭션이어야 하는가. 종전에는 {@code closeIfOpen}(바깥 트랜잭션에 참여)으로
     * 가드하고 복원은 {@code balanceUpdater}(REQUIRES_NEW)로 했다. 그러면 <b>복원만 독립 커밋되고
     * 바깥 트랜잭션이 롤백</b>될 수 있다 → 포지션은 {@code OPEN} 으로 되돌아오고, 다음 시도가 다시
     * 복원한다. <b>가드가 롤백에는 무력하다</b> — 같은 KRW 가 두 번 들어간다. DYNAMIC 세션 49 가
     * 그 유형으로 {@code available_krw} 10,000 → 174,752 까지 불어난 전례가 있다.</p>
     *
     * <p>그래서 전환과 잔액 반영을 <b>하나의 REQUIRES_NEW 트랜잭션</b>에 넣는다. 둘은 함께 커밋되거나
     * 함께 롤백되므로, 바깥이 롤백돼도 이 쌍은 깨지지 않고 재시도는 {@code closeIfOpen == 0} 으로
     * 건너뛴다. 세션 엔티티도 <b>그 트랜잭션 안에서 다시 읽는다</b>(분리 엔티티 저장 금지).</p>
     *
     * <p>🔴 이것은 <b>중복 복원</b>을 막는 것이고 <b>복원의 정당성</b>은 보장하지 않는다. 응답 불명
     * 경로에서 {@code FAILED} 는 "거래소가 거절했다" 는 뜻이 아니므로, 그 상태에서 복원하면 실제로는
     * 쓰인 자금을 되돌린다 — 그 문제는 불명 주문 상태 설계로만 해결된다
     * ({@code LIVE_RISK_IMPLEMENTATION_REVIEW.md}).</p>
     *
     * @return 이 호출이 전환에 성공해 복원을 수행했으면 {@code true}
     */
    private boolean restorePositionKrwAtomically(Long positionId, Long sessionId, BigDecimal restore) {
        return optimisticRetry.inNewTransaction(
                "미체결 매수 KRW 복원 pos#" + positionId, st -> {
                    if (positionStateTransition.closeIfOpen(positionId, Instant.now()) == 0) {
                        return Boolean.FALSE;
                    }
                    LiveTradingSessionEntity fresh = sessionRepository.findById(sessionId).orElseThrow(
                            () -> new IllegalStateException("세션을 찾을 수 없습니다: id=" + sessionId));
                    fresh.setAvailableKrw(fresh.getAvailableKrw().add(restore));
                    sessionRepository.save(fresh);
                    return Boolean.TRUE;
                });
    }

    /**
     * 🔴 <b>취소할 수 없는 상태는 건너뛴다</b> (2026-10-12, V84).
     *
     * <p>{@code INTENT_READY}·{@code SUBMITTING}·{@code UNKNOWN} 은 활성(자금·슬롯 점유)이지만
     * <b>거래소 주문번호가 없다</b> — 취소 요청을 보낼 대상이 없으므로 취소가 불가능하다.</p>
     *
     * <p>🔴 걸러내지 않으면 {@code cancelOrder} 가 "취소 불가 상태" 로 예외를 던지고, 그 예외는
     * {@code @Transactional} 안에서 났으므로 <b>정지 트랜잭션 전체가 rollback-only 로 표시된다.</b>
     * 아래 {@code catch} 가 예외를 삼켜도 커밋 시점에
     * {@code UnexpectedRollbackException} 이 나면서 <b>정지가 깨진다</b> — 시험
     * {@code ClaimAndUnknownTrackingTest} 가 실제로 이 경로를 잡았다.</p>
     *
     * <p>건너뛴 주문은 버려지지 않는다. 5초 폴러가 <b>식별자로 조회</b>해 해소하고, 그동안 세션은
     * 정리 미완료로 남는다.</p>
     */
    /**
     * 복원할 금액 — <b>실제로 차감한 값</b>만 되돌린다 (V85).
     *
     * <p>🔴 종전에는 {@code order.quantity}(요청 KRW)를 복원액으로 썼다. 그런데 그 값은 예약이
     * <b>실제로 일어났는지</b>를 말하지 않는다 — 한도 거절로 차감된 적이 없는 주문을 복원하면
     * <b>없던 돈이 생긴다.</b></p>
     *
     * <p>🔴 <b>과거 데이터를 재해석하지 않는다.</b> V84 이전 주문은 식별자가 없고 당시에는 제출
     * 경로가 항상 차감했으므로, 그 주문만 {@code quantity} 폴백을 쓴다. V84 이후 주문인데 예약액이
     * 비어 있으면 <b>차감된 적이 없다</b>는 뜻이므로 복원하지 않는다.</p>
     *
     * @return 복원할 금액, 복원해서는 안 되면 {@code null}
     */
    private BigDecimal restorableKrw(OrderEntity buyOrder, PositionEntity pos) {
        if (buyOrder != null) {
            if (buyOrder.getReservedKrw() != null) {
                return buyOrder.getReservedKrw();
            }
            if (buyOrder.getClientOrderId() != null) {
                log.warn("🔴 예약액이 없는 V84+ 주문이다 — 차감된 적이 없으므로 복원하지 않는다 "
                        + "(orderId={})", buyOrder.getId());
                return null;
            }
            if (buyOrder.getQuantity() != null) {
                return buyOrder.getQuantity();
            }
        }
        return pos != null ? pos.getInvestedKrw() : null;
    }

    /**
     * 정지 — 세션의 미종결 매수에 <b>취소를 요청한다</b> (2026-10-13).
     *
     * <p>🔴 {@code cancelOrder} 가 아니라 {@code requestCancel} 이다. {@code cancelOrder} 는 결과 불명에서
     * 예외를 던지고, 프록시를 지난 예외는 <b>정지 트랜잭션을 롤백 전용으로 만든다</b> — 아래에서 삼켜도
     * 커밋에서 정지 전체가 깨진다.</p>
     *
     * <p>🔴 응답을 잃은 주문({@code SUBMITTING}·{@code UNKNOWN})은 <b>식별자로</b> 취소를 요청한다.
     * {@code INTENT_READY} 는 나간 적이 없으므로 대상이 아니다(claim 이 정지를 보고 철회한다). 요청은
     * 확정이 아니다 — 확인되지 않은 주문은 활성으로 남아 폴러가 계속 조회·재요청한다.</p>
     */
    private void cancelSessionActiveOrders(Long sessionId) {
        List<OrderEntity> activeOrders = orderRepository
                .findBySessionIdAndStateIn(sessionId, ACTIVE_ORDER_STATES);
        for (OrderEntity order : activeOrders) {
            if (order.getSessionKind() != null && !"LIVE".equals(order.getSessionKind())) {
                continue;   // 세션 번호는 LIVE·DYNAMIC 이 따로 매긴다 — 다른 종류의 같은 번호를 건드리지 않는다
            }
            if (!"BUY".equalsIgnoreCase(order.getSide())) {
                // 🔴 매도는 취소하지 않는다 (2026-10-13 변경) — 위험 축소이고 정지의 청산 정책과 같은 방향이다.
                //    종전에는 진행 중 매도까지 취소해, CLOSING 포지션이 OPEN 으로 되돌아간 뒤 아무도 팔지 않았다.
                continue;
            }
            if (NON_CANCELLABLE_STATES.contains(order.getState()) && order.getClientOrderId() == null) {
                log.warn("🔴 취소할 수단이 없다 — 거래소 주문번호도 식별자도 없다. 사람이 확인해야 한다 "
                        + "(sessionId={}, orderId={}, state={})", sessionId, order.getId(), order.getState());
                continue;
            }
            OrderExecutionEngine.CancelOutcome outcome = orderExecutionEngine.requestCancel(order.getId());
            log.info("정지 — 주문 취소 요청: sessionId={} orderId={} state={} → {}",
                    sessionId, order.getId(), order.getState(), outcome);
        }
    }

    /** size=0 포지션 처리 결과 (V87). */
    private enum EmptyPositionOutcome {
        /** 매수가 진행 중이거나 확인 전이다 — 열어 둔다. */
        WAITING,
        /** 체결 없음이 확인된 매수의 예약을 복원하고 닫았다. */
        RESTORED,
        /** 복원할 차감이 없어 닫기만 했다. */
        CLOSED_ONLY,
        /** 다른 경로가 먼저 닫았다. */
        ALREADY_CLOSED
    }

    /**
     * size=0 포지션을 매수 주문의 상태로 가른다 — 정지와 정리 작업이 같은 규칙을 쓴다 (V87, DYNAMIC 과 같은 규칙).
     *
     * <ul>
     *   <li>진행 중·회계 대기·<b>확인되지 않은 취소</b> — 열어 둔다. 늦은 체결이 반영될 곳을 남긴다.</li>
     *   <li>체결 없음이 확인된 매수 — 닫기와 예약 복원을 한 트랜잭션으로, 닫기에 성공한 쪽만 복원한다.</li>
     *   <li>복원할 차감이 없다 — 닫기만 한다.</li>
     * </ul>
     */
    private EmptyPositionOutcome settleEmptyPosition(PositionEntity pos, Long sessionId) {
        List<OrderEntity> buys = orderRepository.findByPositionIdOrderByCreatedAtDesc(pos.getId())
                .stream().filter(o -> "BUY".equalsIgnoreCase(o.getSide())).toList();
        boolean waiting = buys.stream().anyMatch(o -> ACTIVE_ORDER_STATES.contains(o.getState())
                || "FILLED".equals(o.getState())
                || OrderExecutionEngine.isUnconfirmedCancelledBuy(o));
        if (waiting) {
            return EmptyPositionOutcome.WAITING;
        }
        OrderEntity unfilled = buys.stream()
                .filter(OrderExecutionEngine::isConfirmedUnfilledBuy).findFirst().orElse(null);
        BigDecimal restore = unfilled == null ? null : restorableKrw(unfilled, pos);
        if (restore != null) {
            boolean restored = restorePositionKrwAtomically(pos.getId(), sessionId, restore);
            log.warn("size=0 포지션 — 체결 없는 매수 예약 {} (posId={}, sessionId={}, 복원={})",
                    restored ? "복원·종료" : "이미 정리됨", pos.getId(), sessionId, restore);
            return restored ? EmptyPositionOutcome.RESTORED : EmptyPositionOutcome.ALREADY_CLOSED;
        }
        return positionStateTransition.closeIfOpen(pos.getId(), Instant.now()) == 1
                ? EmptyPositionOutcome.CLOSED_ONLY : EmptyPositionOutcome.ALREADY_CLOSED;
    }

    /**
     * 정리 대기 등록 — 🔴 <b>자기 트랜잭션에서 바로 커밋한다.</b> 정지의 바깥 트랜잭션에서 넣으면 그 행
     * 잠금을 정지가 끝날 때까지 쥔다. 같은 포지션을 등록하려는 체결 회계 트랜잭션은 세션 행을 쥔 채 그
     * 잠금을 기다리고, 정지의 안쪽 갱신(세션 상태)은 그 세션 행을 기다린다 — 같은 스레드의 바깥·안쪽
     * 사이에 걸린 대기라 DB 가 교착으로 잡지 못한다(§8 중첩 잠금 규칙).
     */
    private void registerStopCleanup(PositionEntity pos, Long sessionId) {
        positionCleanupRegistrar.register(pos.getId(), "LIVE", sessionId,
                com.cryptoautotrader.api.entity.PositionCleanupEntity.REASON_STOPPED_OPEN);
    }

    /**
     * 정지가 남긴 포지션의 <b>정리 작업</b> (V87, 10초 주기).
     *
     * <p>정지는 그 시점에 열린 포지션만 청산한다. 진행 중이던 매수가 정지 후에 체결되거나 정지 청산의
     * 매도가 실패해 OPEN 으로 되돌아가면 그 포지션을 맡는 곳이 없었다. 정리 대기에 오른 포지션을 이
     * 작업이 <b>정지의 청산 정책</b>(시장가 매도, 사유 FORCED_STOP)으로 닫는다.</p>
     *
     * <ul>
     *   <li>🔴 <b>중복 청산 제출을 막는다</b> — 이 포지션의 매도가 진행 중이면 내지 않고, OPEN → CLOSING
     *       조건부 전환에 성공한 쪽만 낸다.</li>
     *   <li>🔴 <b>완료는 포지션이 CLOSED 로 확인될 때만이다</b> — 매도를 제출했다는 사실로 완료 처리하지 않는다.</li>
     *   <li>세션이 다시 실행 중이면 손대지 않는다 — 전략이 관리한다. 다시 정지되면 이어서 맡는다.</li>
     * </ul>
     */
    @Scheduled(fixedDelay = 10_000)
    public void cleanupStoppedSessionPositions() {
        // 🔴 행마다 자기 트랜잭션이다 — 한 행의 저장소 예외가 묶음 트랜잭션을 롤백 전용으로 만들면, 그 회차의 다른 행의
        //    CLOSING 전환·매도 제출까지 롤백되고 같은 행이 매 회차 다시 막는다(한 행이 정리 전체를 멈춘다).
        List<com.cryptoautotrader.api.entity.PositionCleanupEntity> pending =
                positionCleanupRepository.findPending("LIVE");
        for (com.cryptoautotrader.api.entity.PositionCleanupEntity c : pending) {
            try {
                optimisticRetry.inNewTransaction("정지 정리 pos#" + c.getPositionId(), st -> {
                    cleanupOne(c);
                    return null;
                });
            } catch (Exception e) {
                log.error("정지 정리 실패 — 다음 회차에 다시 시도한다 (posId={}): {}",
                        c.getPositionId(), e.getMessage(), e);
            }
        }
    }

    private void cleanupOne(com.cryptoautotrader.api.entity.PositionCleanupEntity c) {
        Long posId = c.getPositionId();
        PositionEntity pos = positionRepository.findById(posId).orElse(null);
        if (pos == null || "CLOSED".equals(pos.getStatus())) {
            completeCleanup(c, "포지션 CLOSED 확인");
            return;
        }
        String status = sessionRepository.findById(c.getSessionId())
                .map(LiveTradingSessionEntity::getStatus).orElse("MISSING");
        if ("RUNNING".equals(status)) {
            positionCleanupRepository.note(posId, "세션 실행 중 — 전략이 관리한다");
            return;
        }
        if ("CLOSING".equals(pos.getStatus())) {
            positionCleanupRepository.note(posId, "청산 매도 체결 대기");
            return;
        }
        if (pos.getSize() == null || pos.getSize().compareTo(BigDecimal.ZERO) <= 0) {
            EmptyPositionOutcome outcome = settleEmptyPosition(pos, c.getSessionId());
            if (outcome == EmptyPositionOutcome.WAITING) {
                positionCleanupRepository.note(posId, "매수 확인 대기 — 진행 중·회계 대기·취소 미확인");
            } else {
                completeCleanup(c, "size=0 정리: " + outcome);
            }
            return;
        }
        // 🔴 체결됐지만 아직 포지션에 반영되지 않은 매도가 있으면 **다시 팔지 않는다.** 응답을 잃은 매도가 나중에
        //    체결로 확인되는 경우다(그동안 CLOSING 이 시간 초과로 OPEN 으로 되돌아갔을 수 있다). CLOSING 으로만
        //    돌려 청산 확정이 그 체결을 반영하게 한다.
        boolean unappliedFill = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .anyMatch(o -> "FILLED".equals(o.getState()) && autoApplicableSell(o));
        if (unappliedFill) {
            positionStateTransition.markClosingIfOpen(posId, Instant.now(), ExitReason.FORCED_STOP);
            positionCleanupRepository.note(posId, "체결된 매도 반영 대기 — 다시 팔지 않는다");
            return;
        }
        boolean sellInFlight = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .anyMatch(o -> "SELL".equalsIgnoreCase(o.getSide()) && ACTIVE_ORDER_STATES.contains(o.getState()));
        if (sellInFlight) {
            positionCleanupRepository.note(posId, "매도 진행 중 — 다시 내지 않는다");
            return;
        }
        // 🔴 다시 내는 것은 앞선 매도가 **체결 없이 끝났다는 근거**가 있을 때만이다 (2026-10-13). 근거 없는 FAILED·
        //    확인 없는 CANCELLED 는 나갔다가 체결됐을 수 있다 — 다시 팔면 이중 매도다. 사람이 확인할 때까지 대기한다.
        OrderEntity unproven = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .filter(o -> "SELL".equalsIgnoreCase(o.getSide()) && OrderExecutionEngine.isTerminalWithoutNoFillProof(o))
                .findFirst().orElse(null);
        if (unproven != null) {
            needsHuman(c, "앞선 매도(orderId=" + unproven.getId() + ", " + unproven.getState()
                    + ")가 체결 없이 끝났다는 근거가 없다 — 다시 내지 않는다. 사람 확인 필요");
            return;
        }
        // 🔴 거래소가 매도를 명시적으로 거절한 것이 상한만큼 쌓이면 다시 내지 않는다 (2026-10-14) — 잔고 부족·최소 금액 미달
        //    같은 거절은 같은 요청을 다시 내도 반복된다. 사람이 원인을 확인할 때까지 대기로 둔다.
        long rejected = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                .filter(o -> "SELL".equalsIgnoreCase(o.getSide())
                        && OrderExecutionEngine.EXCHANGE_REJECTED.equals(o.getFailureCode()))
                .count();
        if (rejected >= CLEANUP_MAX_REJECTED_SELLS) {
            needsHuman(c, "매도가 거래소에서 " + rejected + "회 거절됐다 — 다시 내지 않는다. 사람 확인 필요");
            return;
        }
        // 🔴 직전 제출이 아직 주문으로 나타나지 않았으면 기다린다. 제출은 커밋 뒤 비동기라, 실행기 적체 중에는
        //    청산 확정이 "매도 주문 없음" 으로 CLOSING 을 OPEN 으로 되돌린 뒤에야 의도가 생길 수 있다. 그 사이에
        //    다시 내면 매도가 두 번 나간다. 유예가 지나도 나타나지 않으면(재시작으로 제출 전에 사라짐) 다시 낸다.
        if (c.getLastAttemptAt() != null
                && Duration.between(c.getLastAttemptAt(), Instant.now()).compareTo(CLEANUP_SUBMIT_GRACE) < 0) {
            boolean appeared = orderRepository.findByPositionIdOrderByCreatedAtDesc(posId).stream()
                    .anyMatch(o -> "SELL".equalsIgnoreCase(o.getSide()) && o.getCreatedAt() != null
                            && !o.getCreatedAt().isBefore(c.getLastAttemptAt()));
            if (!appeared) {
                positionCleanupRepository.note(posId, "직전 제출이 아직 주문으로 나타나지 않았다 — 유예 중");
                return;
            }
        }
        OrderRequest sellOrder = new OrderRequest();
        sellOrder.setCoinPair(pos.getCoinPair());
        sellOrder.setSide("SELL");
        sellOrder.setOrderType("MARKET");
        sellOrder.setQuantity(pos.getSize());
        sellOrder.setReason("정지 후 정리 — 포지션 청산");
        sellOrder.setSessionId(c.getSessionId());
        sellOrder.setSessionKind("LIVE");
        sellOrder.setPositionId(posId);
        // 🔴 커밋 뒤에 낸다 — CLOSING 전환이 롤백되면 의도도 매도도 없다.
        // 🔴 v1.158 결정 3: CLOSING 전환과 매도 의도를 한 트랜잭션으로 — 의도 생성 전 청산 확인이 주문 부재로 OPEN 되돌리는 경합 제거.
        // 🔴 시도 시각은 의도 저장 **전에** 잡는다 — 의도가 CLOSING 과 같은 트랜잭션에서 생기므로, 위 "직전 제출이 주문으로 나타났나"
        //    대조(생성 시각 ≥ 시도 시각)가 이 시도의 의도를 자기 것으로 알아보게 한다(v1.158 결정 3).
        Instant attemptAt = Instant.now();
        if (!orderExecutionEngine.markClosingWithSellIntent(posId, attemptAt, ExitReason.FORCED_STOP, sellOrder).marked()) {
            positionCleanupRepository.note(posId, "다른 경로가 먼저 청산을 시작했다");
            return;
        }
        positionCleanupRepository.recordAttempt(posId, attemptAt, "정지 청산 매도 제출 (수량 " + pos.getSize() + ")");
        log.warn("정지 후 정리 — 청산 매도 제출 (posId={}, sessionId={}, 수량={}, 사유={})",
                posId, c.getSessionId(), pos.getSize(), c.getReason());
    }

    /** 정리 작업이 거래소 거절 뒤 매도를 다시 내는 상한 (2026-10-14). */
    private static final int CLEANUP_MAX_REJECTED_SELLS = 2;

    /** 정리 작업의 직전 제출이 주문으로 나타나기를 기다리는 시간 (V87). */
    private static final Duration CLEANUP_SUBMIT_GRACE = Duration.ofMinutes(2);

    /**
     * 사람 확인이 필요한 상태로 둔다 — 메모를 남기고, 이 상태에 **처음 들어갈 때만** 경보를 보낸다(매 회차 보내지 않는다).
     * 포지션과 정리 대기는 그대로 둔다(완료 아님).
     */
    private void needsHuman(com.cryptoautotrader.api.entity.PositionCleanupEntity c, String note) {
        positionCleanupRepository.note(c.getPositionId(), note);
        if (!note.equals(c.getLastNote())) {
            log.error("🔴 정지 후 정리가 사람 확인을 기다린다 (posId={}, sessionId={}): {}", c.getPositionId(), c.getSessionId(), note);
            try {
                telegramService.notifyCleanupNeedsHuman("LIVE", c.getSessionId(), c.getPositionId(), note);
            } catch (Exception e) {
                log.warn("정리 중단 경보 실패 (posId={}): {}", c.getPositionId(), e.getMessage());
            }
        }
    }

    private void completeCleanup(com.cryptoautotrader.api.entity.PositionCleanupEntity c, String note) {
        if (positionCleanupRepository.markDone(c.getPositionId(), Instant.now(), note) == 1) {
            long remaining = positionCleanupRepository.countPending("LIVE", c.getSessionId());
            long unresolved = orderRepository.countUnresolvedSubmissions("LIVE", c.getSessionId());
            log.info("정지 정리 완료 (posId={}, sessionId={}, {}) — 세션 정리 대기 {}건, 미해결 제출 {}건",
                    c.getPositionId(), c.getSessionId(), note, remaining, unresolved);
        }
    }

    // -- 내부: 유틸 -----------------------------------------------

    @Transactional(readOnly = true)
    public List<MarketDataCacheEntity> getChartCandles(Long sessionId) {
        LiveTradingSessionEntity session = getSessionOrThrow(sessionId);
        Instant from = session.getStartedAt() != null ? session.getStartedAt() : Instant.now().minus(7, ChronoUnit.DAYS);
        Instant to = session.getStoppedAt() != null ? session.getStoppedAt() : Instant.now();
        return candleDataRepository.findCandles(session.getCoinPair(), session.getTimeframe(), from, to);
    }

    @Transactional(readOnly = true)
    public List<OrderEntity> getAllSessionOrders(Long sessionId) {
        getSessionOrThrow(sessionId);
        return orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", sessionId);
    }

    // -- 성과 요약 -----------------------------------------------

    @Transactional(readOnly = true)
    public PerformanceSummaryResponse getPerformanceSummary() {
        return getPerformanceSummary(null);
    }

    /**
     * 성과 요약 — closedSince 지정 시 그 시각 이후 청산된 포지션만 집계에 반영한다.
     *
     * <p>2026-06-23 P0 수정 이전 청산 포지션은 매도 체결가 미확보로 realizedPnl이 항상
     * -매도수수료로 기록된 "가짜 본전"이 다수(143건) 섞여 있어 승률·평균손익 등이 구조적으로
     * 왜곡된다. 원 체결가가 애초에 저장되지 않아 소급 보정이 불가능하므로, 오염 구간을 데이터
     * 변경 없이 기간 필터로 제외할 수 있게 한다 (2026-07-02 감사 P-3).</p>
     */
    @Transactional(readOnly = true)
    public PerformanceSummaryResponse getPerformanceSummary(Instant closedSince) {
        // soft-delete(2026-06-15) 이후 DELETED 세션도 행이 남아있다 — 삭제할수록 총 투자원금이
        // 계속 누적되고 수익률·승률·Sharpe가 희석되는 문제(2026-07-02 감사) 방지를 위해 제외한다.
        // DELETED 세션의 주문/전략로그는 getSessionIndex()로 계속 조회 가능하므로 감사 목적엔 영향 없음.
        List<LiveTradingSessionEntity> sessions = sessionRepository.findAll().stream()
                .filter(s -> !"DELETED".equals(s.getStatus()))
                .toList();

        // 세션 수와 무관하게 단 1회 쿼리로 전체 포지션 로드 (N+1 방지)
        List<Long> sessionIds = sessions.stream().map(LiveTradingSessionEntity::getId).toList();
        List<PositionEntity> allPositions = sessionIds.isEmpty()
                ? List.of() : positionRepository.findBySessionIdIn(sessionIds);
        Map<Long, List<PositionEntity>> positionsBySession = allPositions.stream()
                .collect(Collectors.groupingBy(PositionEntity::getSessionId));

        // 청산 경로 분류(S-2)용 — 포지션에 연결된 전체 주문을 한 번에 로드해 positionId로 그룹핑
        List<Long> positionIds = allPositions.stream().map(PositionEntity::getId).toList();
        Map<Long, List<OrderEntity>> ordersByPosition = positionIds.isEmpty()
                ? Map.of()
                : orderRepository.findByPositionIdIn(positionIds).stream()
                        .collect(Collectors.groupingBy(OrderEntity::getPositionId));

        BigDecimal totalRealizedPnl = BigDecimal.ZERO;
        BigDecimal totalUnrealizedPnl = BigDecimal.ZERO;
        BigDecimal totalInitialCapital = BigDecimal.ZERO;
        BigDecimal totalFeeAccum = BigDecimal.ZERO;
        int totalTrades = 0;
        int totalWins = 0;

        List<PerformanceSummaryResponse.SessionPerformance> sessionPerfs = new ArrayList<>();

        List<PositionEntity> allClosedPositions = new ArrayList<>();

        for (LiveTradingSessionEntity session : sessions) {
            List<PositionEntity> positions = positionsBySession.getOrDefault(session.getId(), List.of());
            List<PositionEntity> closed = positions.stream()
                    .filter(p -> "CLOSED".equals(p.getStatus()))
                    // v1.193 §2 — 진입 예약 거절 빈 슬롯은 거래가 아니다(거래 수·승률 분모에서 제외)
                    .filter(p -> com.cryptoautotrader.api.entity.ExitReason.isTrade(p.getExitReason()))
                    .filter(p -> closedSince == null || p.getClosedAt() == null || !p.getClosedAt().isBefore(closedSince))
                    .toList();
            List<PositionEntity> open   = positions.stream().filter(p -> "OPEN".equals(p.getStatus())).toList();

            BigDecimal sessionRealized = closed.stream()
                    .map(p -> p.getRealizedPnl() != null ? p.getRealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal sessionUnrealized = open.stream()
                    .map(p -> p.getUnrealizedPnl() != null ? p.getUnrealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal sessionFee = closed.stream()
                    .map(p -> p.getPositionFee() != null ? p.getPositionFee() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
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

            // 세션별 리스크 조정 지표 계산
            List<TradeRecord> sessionTrades = toTradeRecords(closed);
            PerformanceReport sessionReport = MetricsCalculator.calculate(sessionTrades, session.getInitialCapital());

            // 세션 내 레짐별 성과 집계
            Map<String, PerformanceSummaryResponse.RegimeStat> sessionRegime = buildRegimeBreakdown(closed);

            // 세션 내 청산 경로별 성과 집계 (S-2)
            Map<String, PerformanceSummaryResponse.RegimeStat> sessionExitReason =
                    buildExitReasonBreakdown(closed, ordersByPosition);

            sessionPerfs.add(PerformanceSummaryResponse.SessionPerformance.builder()
                    .sessionId(session.getId())
                    .strategyType(session.getStrategyType())
                    .coinPair(session.getCoinPair())
                    .timeframe(session.getTimeframe())
                    .status(session.getStatus())
                    .initialCapital(session.getInitialCapital())
                    .currentAsset(session.getTotalAssetKrw())
                    .realizedPnl(sessionRealized)
                    .unrealizedPnl(sessionUnrealized)
                    .totalPnl(sessionPnl)
                    .returnRatePct(sessionReturn)
                    .totalFee(sessionFee)
                    .totalTrades(closed.size())
                    .winCount(wins)
                    .winRatePct(sessionWinRate)
                    .startedAt(session.getStartedAt() != null ? session.getStartedAt().toString() : null)
                    .stoppedAt(session.getStoppedAt() != null ? session.getStoppedAt().toString() : null)
                    .mddPct(sessionReport.getMddPct())
                    .sharpeRatio(sessionReport.getSharpeRatio())
                    .sortinoRatio(sessionReport.getSortinoRatio())
                    .winLossRatio(sessionReport.getWinLossRatio())
                    .avgProfitPct(sessionReport.getAvgProfitPct())
                    .avgLossPct(sessionReport.getAvgLossPct())
                    .maxConsecutiveLoss(sessionReport.getMaxConsecutiveLoss())
                    .monthlyReturns(sessionReport.getMonthlyReturns())
                    .regimeBreakdown(sessionRegime)
                    .exitReasonBreakdown(sessionExitReason)
                    .build());

            totalRealizedPnl = totalRealizedPnl.add(sessionRealized);
            totalUnrealizedPnl = totalUnrealizedPnl.add(sessionUnrealized);
            totalInitialCapital = totalInitialCapital.add(session.getInitialCapital());
            totalFeeAccum = totalFeeAccum.add(sessionFee);
            totalTrades += closed.size();
            totalWins += wins;
            allClosedPositions.addAll(closed);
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

        // 전체 포트폴리오 리스크 조정 지표 + 레짐별 집계 + 청산 경로별 집계(S-2)
        List<TradeRecord> allTrades = toTradeRecords(allClosedPositions);
        PerformanceReport globalReport = MetricsCalculator.calculate(allTrades, totalInitialCapital);
        Map<String, PerformanceSummaryResponse.RegimeStat> globalRegime = buildRegimeBreakdown(allClosedPositions);
        Map<String, PerformanceSummaryResponse.RegimeStat> globalExitReason =
                buildExitReasonBreakdown(allClosedPositions, ordersByPosition);

        return PerformanceSummaryResponse.builder()
                .totalRealizedPnl(totalRealizedPnl)
                .totalUnrealizedPnl(totalUnrealizedPnl)
                .totalPnl(totalPnl)
                .totalInitialCapital(totalInitialCapital)
                .returnRatePct(returnRate)
                .totalFee(totalFeeAccum)
                .totalTrades(totalTrades)
                .winCount(totalWins)
                .lossCount(totalTrades - totalWins)
                .winRatePct(winRatePct)
                .mddPct(globalReport.getMddPct())
                .sharpeRatio(globalReport.getSharpeRatio())
                .sortinoRatio(globalReport.getSortinoRatio())
                .calmarRatio(globalReport.getCalmarRatio())
                .winLossRatio(globalReport.getWinLossRatio())
                .recoveryFactor(globalReport.getRecoveryFactor())
                .avgProfitPct(globalReport.getAvgProfitPct())
                .avgLossPct(globalReport.getAvgLossPct())
                .maxConsecutiveLoss(globalReport.getMaxConsecutiveLoss())
                .monthlyReturns(globalReport.getMonthlyReturns())
                .regimeBreakdown(globalRegime)
                .exitReasonBreakdown(globalExitReason)
                .sessions(sessionPerfs)
                .build();
    }

    /**
     * 청산 완료 포지션을 청산 경로별(SL/TP/전략SELL/강제청산/팬텀/매수실패)로 집계한다 (S-2).
     * BUY_FAILED(매수 자체가 체결된 적 없는 무효 포지션)는 실거래가 아니므로 집계에서 제외한다.
     */
    private Map<String, PerformanceSummaryResponse.RegimeStat> buildExitReasonBreakdown(
            List<PositionEntity> closedPositions, Map<Long, List<OrderEntity>> ordersByPosition) {
        Map<String, List<PositionEntity>> byCategory = closedPositions.stream()
                .filter(p -> ExitReasonClassifier.classify(p, ordersByPosition.getOrDefault(p.getId(), List.of()))
                        != ExitReasonClassifier.Category.BUY_FAILED)
                .collect(Collectors.groupingBy(p ->
                        ExitReasonClassifier.classify(p, ordersByPosition.getOrDefault(p.getId(), List.of())).name()));

        Map<String, PerformanceSummaryResponse.RegimeStat> result = new java.util.LinkedHashMap<>();
        for (Map.Entry<String, List<PositionEntity>> entry : byCategory.entrySet()) {
            List<PositionEntity> positions = entry.getValue();
            int trades = positions.size();
            int wins = (int) positions.stream()
                    .filter(p -> p.getRealizedPnl() != null && p.getRealizedPnl().compareTo(BigDecimal.ZERO) > 0)
                    .count();
            BigDecimal totalPnl = positions.stream()
                    .map(p -> p.getRealizedPnl() != null ? p.getRealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal winRate = trades > 0
                    ? new BigDecimal(wins).divide(new BigDecimal(trades), 4, RoundingMode.HALF_UP)
                            .multiply(new BigDecimal("100")).setScale(1, RoundingMode.HALF_UP)
                    : BigDecimal.ZERO;
            result.put(entry.getKey(), PerformanceSummaryResponse.RegimeStat.builder()
                    .trades(trades).wins(wins).winRatePct(winRate).totalPnl(totalPnl).build());
        }
        return result;
    }

    /** 청산 완료 포지션을 레짐별로 집계 */
    private Map<String, PerformanceSummaryResponse.RegimeStat> buildRegimeBreakdown(List<PositionEntity> closedPositions) {
        Map<String, List<PositionEntity>> byRegime = closedPositions.stream()
                .collect(Collectors.groupingBy(p ->
                        p.getMarketRegime() != null ? p.getMarketRegime() : "UNKNOWN"));

        Map<String, PerformanceSummaryResponse.RegimeStat> result = new java.util.LinkedHashMap<>();
        for (Map.Entry<String, List<PositionEntity>> entry : byRegime.entrySet()) {
            List<PositionEntity> positions = entry.getValue();
            int trades = positions.size();
            int wins = (int) positions.stream()
                    .filter(p -> p.getRealizedPnl() != null && p.getRealizedPnl().compareTo(BigDecimal.ZERO) > 0)
                    .count();
            BigDecimal totalPnl = positions.stream()
                    .map(p -> p.getRealizedPnl() != null ? p.getRealizedPnl() : BigDecimal.ZERO)
                    .reduce(BigDecimal.ZERO, BigDecimal::add);
            BigDecimal winRate = trades > 0
                    ? new BigDecimal(wins).divide(new BigDecimal(trades), 4, RoundingMode.HALF_UP)
                            .multiply(new BigDecimal("100")).setScale(1, RoundingMode.HALF_UP)
                    : BigDecimal.ZERO;
            result.put(entry.getKey(), PerformanceSummaryResponse.RegimeStat.builder()
                    .trades(trades).wins(wins).winRatePct(winRate).totalPnl(totalPnl).build());
        }
        return result;
    }

    /** 신호 품질 로그 실행 결과 업데이트 (null-safe) */
    private void saveSignalQuality(StrategyLogEntity logEntity, boolean wasExecuted, String blockedReason) {
        if (logEntity == null) return;
        try {
            logEntity.setWasExecuted(wasExecuted);
            logEntity.setBlockedReason(blockedReason);
            strategyLogRepository.save(logEntity);
        } catch (Exception e) {
            log.warn("신호 품질 로그 업데이트 실패: {}", e.getMessage());
        }
    }

    /** 청산 완료 포지션을 MetricsCalculator용 TradeRecord로 변환 */
    private List<TradeRecord> toTradeRecords(List<PositionEntity> closedPositions) {
        return closedPositions.stream()
                .filter(p -> p.getClosedAt() != null && p.getRealizedPnl() != null)
                .sorted(java.util.Comparator.comparing(PositionEntity::getClosedAt))
                .map(p -> TradeRecord.builder()
                        .side(OrderSide.SELL)
                        .price(p.getAvgPrice() != null ? p.getAvgPrice() : BigDecimal.ZERO)
                        .quantity(BigDecimal.ZERO)
                        .fee(p.getPositionFee() != null ? p.getPositionFee() : BigDecimal.ZERO)
                        .slippage(BigDecimal.ZERO)
                        .pnl(p.getRealizedPnl())
                        .cumulativePnl(BigDecimal.ZERO)
                        .executedAt(p.getClosedAt())
                        .build())
                .toList();
    }

    // -- 서버 시작 복구 --------------------------------------------------

    /**
     * 서버 재시작 복구 — 미처리 주문 정리 + 고아 포지션 KRW 복원
     *
     * 처리 대상:
     * 1) PENDING + exchangeOrderId=null → FAILED (거래소에 제출되지 못한 주문)
     * 2) OPEN + size=0 포지션 중 활성 매수 주문이 없고 CANCELLED/FAILED 매수가 확정된 것
     *    → 포지션 CLOSED + 세션 KRW 복원
     */
    @EventListener(ApplicationReadyEvent.class)
    @Transactional
    public void reconcileOnStartup() {
        log.info("서버 시작 복구: 미처리 주문 및 고아 포지션 정리 시작");
        try {
            reconcileInternal();
        } catch (Exception e) {
            log.error("서버 시작 복구 중 오류 발생 (WebSocket 연결은 계속 진행): {}", e.getMessage(), e);
        } finally {
            initWebSocket();
        }
    }

    private void reconcileInternal() {

        // 1. 거래소에 제출되지 못한 PENDING 주문 → FAILED
        List<OrderEntity> stuckPending = orderRepository.findByStateIn(List.of("PENDING"))
                .stream()
                .filter(o -> o.getExchangeOrderId() == null)
                .toList();
        for (OrderEntity order : stuckPending) {
            order.setState("FAILED");
            orderRepository.save(order);
            log.warn("재시작 복구: 미제출 PENDING 주문 → FAILED (orderId={})", order.getId());
        }

        // 2. size=0 OPEN 포지션 — 활성 매수 없고 CANCELLED/FAILED 매수 있으면 종료 + KRW 복원
        // LIVE 세션 소속만 처리 — DYNAMIC 포지션은 DynamicTradingService 의 전용 reconciler가 처리한다
        // (live_trading_session 과 dynamic_session 은 별도 BIGSERIAL 이라 session_id 값이 겹칠 수 있어
        //  여기서 잘못 처리하면 엉뚱한 라이브 세션의 KRW 를 복원/오염시킬 수 있다)
        List<PositionEntity> orphanPositions = positionRepository.findBySessionKindAndStatus("LIVE", "OPEN")
                .stream()
                .filter(pos -> pos.getSize().compareTo(BigDecimal.ZERO) <= 0)
                .toList();
        int recoveredCount = 0;
        for (PositionEntity pos : orphanPositions) {
            List<OrderEntity> buyOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                    .toList();

            // 🔴 체결 없음이 확인된 매수만 (V87). 확인되지 않은 CANCELLED 는 재조회가 확인할 때까지 둔다.
            boolean hasCancelledBuy = buyOrders.stream()
                    .anyMatch(OrderExecutionEngine::isConfirmedUnfilledBuy);
            boolean hasActiveBuy = buyOrders.stream()
                    .anyMatch(o -> ACTIVE_ORDER_STATES.contains(o.getState())
                            || OrderExecutionEngine.isUnconfirmedCancelledBuy(o));

            if (hasCancelledBuy && !hasActiveBuy) {
                pos.setStatus("CLOSED");
                pos.setClosedAt(Instant.now());
                positionRepository.save(pos);

                if (pos.getSessionId() != null) {
                    sessionRepository.findById(pos.getSessionId()).ifPresent(session -> {
                        buyOrders.stream()
                                .filter(OrderExecutionEngine::isConfirmedUnfilledBuy)
                                .findFirst()
                                .ifPresent(buyOrder -> {
                                    BigDecimal restore = restorableKrw(buyOrder, pos);
                                    if (restore != null) {
                                        session.setAvailableKrw(
                                                session.getAvailableKrw().add(restore));
                                        sessionRepository.save(session);
                                    }
                                });
                        log.warn("재시작 복구: 고아 포지션 종료 + KRW 복원 (posId={}, sessionId={})",
                                pos.getId(), pos.getSessionId());
                    });
                }
                recoveredCount++;
            }
        }

        log.info("서버 시작 복구 완료: FAILED 처리 {}건, 고아 포지션 복구 {}건 / 검사 {}건",
                stuckPending.size(), recoveredCount, orphanPositions.size());

        // 3. 재시작 전 CLOSING 상태로 남은 포지션 — 연결된 SELL 주문 기반으로 확정/롤백
        // LIVE 세션 소속만 처리 — DYNAMIC 은 DynamicTradingService.reconcileDynamicClosingPositions() 가 처리
        List<PositionEntity> closingPositions = positionRepository.findBySessionKindAndStatus("LIVE", "CLOSING");
        for (PositionEntity pos : closingPositions) {
            // 🔴 이미 포지션에 반영한 매도는 빼고 본다 (V87) — 부분 체결 뒤 남은 수량을 다시 팔 때 앞의 매도를
            //    다시 집으면 대금이 두 번 들어가고 남은 수량이 팔리기 전에 포지션이 닫힌다.
            List<OrderEntity> sellOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(this::autoApplicableSell)
                    .toList();
            if (sellOrders.isEmpty()) {
                pos.setStatus("OPEN");
                positionRepository.save(pos);
                log.warn("재시작 복구: CLOSING 포지션에 연결된 SELL 주문 없음 — OPEN 롤백 (posId={})", pos.getId());
            } else {
                OrderEntity latestSell = sellOrders.get(0);
                if ("FILLED".equals(latestSell.getState())) {
                    finalizeSellPosition(pos, latestSell);
                } else if ("FAILED".equals(latestSell.getState()) || "CANCELLED".equals(latestSell.getState())) {
                    pos.setStatus("OPEN");
                    positionRepository.save(pos);
                    log.warn("재시작 복구: CLOSING 포지션 OPEN 롤백 (posId={}, orderState={})",
                            pos.getId(), latestSell.getState());
                }
                // PENDING/SUBMITTED → 이후 reconcileClosingPositions에서 처리
            }
        }

    }

    /** 웹소켓 틱 하나 — 수신 기록과 시세 이벤트. */
    void onWsTick(com.cryptoautotrader.exchange.upbit.dto.TickerData ticker) {
        // 실제 WS 틱 수신 기록 — "연결됨이지만 조용히 멎은" 상태 감지에 사용
        exchangeHealthMonitor.markWsTick();
        // 체결 시각을 싣는다 — 없으면 메시지 시각(틱은 체결 때 온다). 시세 장부의 최신성 기준이다(2026-10-15).
        eventPublisher.publishEvent(new RealtimePriceEvent(ticker.getCode(), ticker.getTradePrice(),
                ticker.getTradeTimestamp() != null ? ticker.getTradeTimestamp() : ticker.getTimestamp(),
                RealtimePriceEvent.WS_TRADE));
    }

    /** WebSocket 리스너 등록 및 구독 연결 — reconcileOnStartup의 finally에서 항상 호출 */
    private void initWebSocket() {
        if (wsClient != null) {
            wsClient.addTickerListener(this::onWsTick);
            wsClient.setConnectionStateListener(exchangeHealthMonitor::setWebSocketConnected);
            log.info("WebSocket 실시간 시세 리스너 등록 완료");
        }
        refreshWsSubscription();
    }

    // ── §9 REST ticker fallback ───────────────────────────────────────────

    /** WS 끊김 후 REST fallback 시작까지 대기 시간 (초) */
    private static final long WS_FALLBACK_THRESHOLD_SEC = 30;
    /** REST fallback 진입 여부 — 로그 중복 방지 */
    private volatile boolean restFallbackActive = false;
    /** 세션별 마지막 SL 점검 시각 — 미점검 경고용 */
    private final Map<Long, Instant> lastSlCheckAt = new ConcurrentHashMap<>();
    /** SL 미점검 경고 임계값 */
    private static final long SL_STALE_WARN_MINUTES = TradingConstants.SL_STALE_WARN_MINUTES;

    /**
     * §9 — WS 끊김 >30초 지속 시 REST ticker 로 실시간 가격 대체 폴링.
     * WS 가 복구되면 자동으로 비활성화된다.
     * 5초 주기 — 평상시 WS 가 살아있으면 첫 조건문에서 즉시 리턴하므로 부하 거의 없음.
     *
     * <p><b>폴백 대상 = WS 구독 목록 전체 (2026-08-05 수정)</b>. 이전에는 대상 코인을
     * {@code live_trading_session}에서만 뽑아, <b>동적(멀티코인) 세션이 보유한 코인은 폴백에서
     * 통째로 빠졌다</b>. 그 결과 WS가 멎으면 동적 세션의 SL 감시는 60초 폴링만 남는다.</p>
     *
     * <p>실측 피해 — 2026-08-03 pos 2383 KRW-ELSA: SL 76.19를 뚫었는데 <b>74.50에서야</b>
     * 60초 폴링이 잡아(2.21%p 초과) 최종 −8.33%로 청산됐다. 청산 사유가
     * {@code 손절}(폴링)이고 하루 뒤 KRW-META2는 {@code 실시간 손절(WS)}로 정상 동작한 것이
     * 이 경로 누락의 증거다. 이제 {@link WsSubscriptionManager#getSubscribedCoins()}를 쓰므로
     * LIVE·DYNAMIC 어느 쪽이 늘어도 폴백이 자동으로 따라간다.</p>
     *
     * <p><b>남는 한계</b>: {@code isWsUnhealthy}는 전역 틱 신선도만 본다. LIVE 코인(BTC 등)이
     * 계속 틱을 주는 동안 특정 코인의 구독만 조용히 끊기면 폴백이 발동하지 않는다.
     * 코인별 틱 신선도 추적은 별도 과제.</p>
     */
    @Scheduled(fixedDelay = 5_000)
    public void pollRestTickerFallback() {
        // 명시적 다운뿐 아니라 "연결됨이지만 틱이 멎은" 조용한 정지도 폴백 발동 대상
        if (!exchangeHealthMonitor.isWsUnhealthy(WS_FALLBACK_THRESHOLD_SEC)) {
            if (restFallbackActive) {
                log.info("[§9] WS 정상화 감지(틱 재개) — REST ticker fallback 비활성화");
                restFallbackActive = false;
            }
            return;
        }
        if (upbitRestClient == null) return;

        // 감시 중인 전 코인 = WS 구독 합집합 (LIVE + DYNAMIC). 세션 테이블을 직접 훑지 않는다.
        List<String> coins = wsSubscriptionManager.getSubscribedCoins();
        if (coins.isEmpty()) return;

        if (!restFallbackActive) {
            log.warn("[§9] WS 이상(끊김/틱정지) >{}초 지속 — REST ticker fallback 활성화 (감시 코인 {}개 {})",
                    WS_FALLBACK_THRESHOLD_SEC, coins.size(), coins);
            restFallbackActive = true;
        }

        String markets = String.join(",", coins);

        try {
            List<Map<String, Object>> tickers = upbitRestClient.getTicker(markets);
            for (Map<String, Object> ticker : tickers) {
                Object marketObj = ticker.get("market");
                Object tradePriceObj = ticker.get("trade_price");
                if (marketObj == null || tradePriceObj == null) continue;
                // 🔴 N19 보완 (총괄 v1.123): market 이 문자열이 아니면 이 항목만 건너뛴다(예전에는 형변환 예외로 배치 catch → 뒤 코인 발행 0).
                // 건너뜀 WARN 에는 고정 사유·부호만 싣는다 — REST 응답의 market 원문·가격·예외 문구는 출력하지 않는다.
                if (!(marketObj instanceof String market)) {
                    log.warn("[§9] REST 폴백 시세 항목 건너뜀 — 코인 형식이 문자열이 아님");
                    continue;
                }
                // 🔴 N19 (2026-11-05): 항목별 입력 방어 — 숫자 변환 실패는 이 항목의 입력 오류로만 건너뛴다. 예전에는 배치 전체의
                // catch 로 넘어가 뒤의 다른 정상 코인 발행까지 막았다. 발행기 등 내부 예외는 여기서 잡지 않는다(아래 기존 catch).
                BigDecimal tradePrice;
                try {
                    tradePrice = new BigDecimal(tradePriceObj.toString());
                } catch (NumberFormatException e) {
                    log.warn("[§9] REST 폴백 시세 항목 건너뜀 — 가격 형식이 숫자가 아님");
                    continue;
                }
                // 🔴 N19: 가격(양수)만 발행한다 — 시세 장부·처리기(N16)·강제 갱신(N17)과 같은 정의. 원문 값은 싣지 않는다.
                if (!MarkPriceBook.isPrice(tradePrice)) {
                    log.warn("[§9] REST 폴백 시세 항목 건너뜀 — 가격이 아님 (부호={})",
                            tradePrice.signum() == 0 ? "0" : "음수");
                    continue;
                }
                eventPublisher.publishEvent(new RealtimePriceEvent(market, tradePrice, restTradeTime(ticker),
                        RealtimePriceEvent.REST_TRADE));
            }
        } catch (Exception e) {
            log.error("[§9] REST ticker fallback 실패: {}", e.getMessage());
        }
    }

    /** Clear transient throttling only after a confirmed failed-sell rollback commits. */
    private static void runAfterCommit(Runnable action) {
        if (!org.springframework.transaction.support.TransactionSynchronizationManager.isSynchronizationActive()) {
            action.run();
            return;
        }
        org.springframework.transaction.support.TransactionSynchronizationManager.registerSynchronization(
                new org.springframework.transaction.support.TransactionSynchronization() {
                    @Override public void afterCommit() { action.run(); }
                });
    }

    /**
     * §9 — SL 점검 시각 기록 (onRealtimePriceEvent 내부에서 호출).
     */
    private void recordSlCheck(Long sessionId) {
        lastSlCheckAt.put(sessionId, Instant.now());
    }

    /**
     * §9 — SL 미점검 세션 감시. 3분 이상 SL 체크를 받지 못한 RUNNING 세션이 있으면
     * 경고와 함께 <b>그 코인 하나만 REST로 즉시 강제 갱신</b>을 시도한다 (2026-08-06 추가).
     *
     * <p><b>왜 알림만으로는 부족한가</b>: {@link #pollRestTickerFallback}은 이미 WS 전역 폴백을
     * 두고 있지만, {@code isWsUnhealthy}는 <b>전역 틱 신선도</b>만 본다. 다른 코인(BTC 등)이
     * 계속 틱을 주는 동안 <b>이 세션의 코인만</b> 구독이 조용히 끊기면 전역 판정은 "정상"이라
     * 폴백이 발동하지 않는다(2026-08-05 {@link #pollRestTickerFallback} 문서의 "남는 한계").
     * 그동안은 이 워치독이 경보만 보내고 사람이 직접 조치할 때까지 SL 감시가 비어 있었다.</p>
     *
     * <p><b>복구 방법</b>: {@link #forceRefreshPrice}로 이 코인만 REST 시세를 가져와
     * {@link RealtimePriceEvent}를 발행한다 — 정상 WS 틱과 완전히 동일한 경로(SL/TP 판정,
     * throttle)를 타므로 새로운 매매 로직을 추가하는 게 아니라 "끊긴 틱 하나를 대신 채워주는"
     * 것에 지나지 않는다. 이 강제 갱신 자체가 실패하면(거래소 API 오류 등) 알림 문구로
     * 구분해 사람이 개입해야 함을 명확히 한다.</p>
     */
    @Scheduled(fixedDelay = 60_000)
    public void warnStaleSlCheck() {
        List<LiveTradingSessionEntity> sessions = sessionRepository.findByStatus("RUNNING");
        Instant threshold = Instant.now().minus(SL_STALE_WARN_MINUTES, ChronoUnit.MINUTES);
        for (LiveTradingSessionEntity s : sessions) {
            // OPEN 포지션이 없으면 SL 체크 대상 아님
            boolean hasOpen = positionRepository
                    .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", s.getId(), s.getCoinPair(), "OPEN")
                    .isPresent();
            if (!hasOpen) continue;

            Instant last = lastSlCheckAt.get(s.getId());
            if (last == null || last.isBefore(threshold)) {
                log.warn("[§9] SL 미점검 경고: sessionId={} coin={} 마지막체크={} ({}분 초과)",
                        s.getId(), s.getCoinPair(),
                        last != null ? last : "기록없음", SL_STALE_WARN_MINUTES);

                // 🔴 N02 보완 (2026-11-01 총괄): 발행 성공은 SL 점검 재개가 아니다 — 처리기는 비동기이고 낡은 시세는 거절한다.
                //    실제 점검은 lastSlCheckAt 갱신으로만 확인되며, 기록이 없으면 다음 주기에 이 경보가 다시 나간다.
                //    (cad3939 문구: "REST로 해당 코인 시세를 즉시 강제 갱신해 SL 감시를 재개했습니다." — 낡은 시세에도 나갔다)
                ForceRefreshResult refresh = forceRefreshPrice(s.getCoinPair());
                Instant now = Instant.now();
                String detail = switch (refresh.outcome()) {
                    case PUBLISHED -> String.format("REST로 해당 코인 시세를 강제 갱신해(%s) SL 점검 이벤트를 발행했습니다 — "
                            + "실제 점검 기록은 다음 주기에 확인하며, 그때도 없으면 다시 알립니다.", refresh.describeAge(now));
                    case STALE -> String.format("REST 시세도 %s 값이라(기준 %d초) SL 점검에 쓰지 않았습니다 — 점검·매도 없음.",
                            refresh.describeAge(now), markPriceBook.maxAgeSeconds());
                    case FAILED -> "자동 복구도 실패 — WS/거래소 상태를 직접 확인하세요.";
                    // 🔴 N17: 가격 이상은 통신 실패·낡음과 다른 원인이다 — 이벤트를 내보내지 않았고 점검·매도도 없다.
                    case INVALID_PRICE -> String.format("REST 시세가 가격으로 볼 수 없는 값(trade_price %s, %s)이라 "
                            + "SL 점검에 쓰지 않았습니다 — 점검·매도 없음. 거래소 시세 응답을 확인하세요.",
                            refresh.describePrice(), refresh.describeAge(now));
                };
                telegramService.sendCustomNotification(String.format(
                        "⚠️ SL 미점검 %d분 초과: 세션 %d (%s). %s",
                        SL_STALE_WARN_MINUTES, s.getId(), s.getCoinPair(), detail));
            }
        }
    }

    /**
     * 특정 코인 하나만 REST로 즉시 시세를 가져와 {@link RealtimePriceEvent}를 발행한다.
     * {@link #warnStaleSlCheck}가 개별 코인의 SL 미점검(전역 WS는 정상인데 이 코인만 조용히
     * 끊긴 경우)을 발견했을 때, 사람 개입 없이 그 자리에서 즉시 한 번 복구를 시도하는 용도.
     * 실패해도 다음 60초 주기에 다시 시도되며, 그사이엔 알림 문구로 자동 복구 실패를 알린다.
     *
     * <p>🔴 N02 보완 (2026-11-01): 결과는 조회·발행 결과다({@link ForceRefreshResult}) — 낡은 시세면 {@code STALE}(처리기가 거절),
     * 신선하면 {@code PUBLISHED}(점검은 비동기로, 아직 확인 전).</p>
     *
     * <p>🔴 N17 (2026-11-05): 체결가가 0·음수면 발행하지 않고 {@code INVALID_PRICE}. 누락·null·형식 이상은 기존대로 {@code FAILED}.</p>
     */
    ForceRefreshResult forceRefreshPrice(String coinPair) {
        if (upbitRestClient == null) return ForceRefreshResult.failed();
        try {
            List<Map<String, Object>> tickers = upbitRestClient.getTicker(coinPair);
            ForceRefreshResult result = ForceRefreshResult.failed();
            for (Map<String, Object> ticker : tickers) {
                String market = (String) ticker.get("market");
                Object tradePriceObj = ticker.get("trade_price");
                if (market == null || tradePriceObj == null) continue;
                BigDecimal tradePrice = new BigDecimal(tradePriceObj.toString());
                Instant observedAt = restTradeTime(ticker);
                // 🔴 N17 (2026-11-05): 가격 검사 뒤에만 발행한다 — 0·음수는 처리기(N16)가 버릴 값이고, 발행하면 감시기가 "발행"으로 분류했다.
                if (!MarkPriceBook.isPrice(tradePrice)) {
                    // 🔴 O1 (2026-11-07 총괄 v1.134): REST market·가격 원문을 출력 인자로 넘기지 않는다 — 유한한 분류(0/음수)만.
                    log.warn("[§9] REST 강제 갱신 시세가 가격이 아님 — 발행하지 않음 (가격 분류={})",
                            tradePrice.signum() == 0 ? "0" : "음수");
                    result = ForceRefreshResult.invalidPrice(observedAt, tradePrice);
                    continue;
                }
                eventPublisher.publishEvent(new RealtimePriceEvent(market, tradePrice, observedAt,
                        RealtimePriceEvent.REST_TRADE));
                boolean stale = markPriceBook != null && markPriceBook.isStale(observedAt, Instant.now());
                result = new ForceRefreshResult(stale ? ForceRefreshResult.Outcome.STALE : ForceRefreshResult.Outcome.PUBLISHED, observedAt);
            }
            return result;
        } catch (Exception e) {
            // 🔴 O1 (2026-11-07 총괄 v1.134): 예외 메시지·Throwable 을 넘기지 않는다(응답·URL 원문이 섞일 수 있다). 수준(ERROR)·건수는 그대로.
            log.error("[§9] SL 미점검 세션 강제 복구 실패 — 조회·변환 예외(원문 생략)");
            return ForceRefreshResult.failed();
        }
    }

    /**
     * CLOSING 포지션 타임아웃 — 이 시간 초과 시 OPEN 롤백.
     * OrderExecutionEngine.ORDER_TIMEOUT(5분)보다 반드시 길어야 한다 — 같으면 CLOSING이
     * OPEN으로 롤백된 직후 지연 체결된 FILLED가 뒤늦게 도착해도 reconcileClosingPositions는
     * CLOSING 상태만 스캔하므로 그 체결을 놓치고, 팬텀 감지(최소 10분)까지 방치되는 race가
     * 있었다 (2026-07-02 감사 D-5).
     */
    private static final long CLOSING_TIMEOUT_MINUTES = TradingConstants.CLOSING_TIMEOUT_MINUTES;

    // ── §15 팬텀 포지션 대조 (DB OPEN vs 거래소 실잔고) ───────────────
    /** 거래소 보유량이 DB 기대량의 이 비율 미만이면 '코인 소멸'로 간주 (5%) */
    private static final BigDecimal PHANTOM_BALANCE_RATIO = new BigDecimal("0.05");
    /** 팬텀 확정 전 연속 감지 횟수 (60초 주기 × 3 ≈ 3분 지속 확인) — 매수 직후 잔고 반영 지연 오판 방지 */
    private static final int PHANTOM_CONFIRM_COUNT = 3;
    /** 팬텀 대조 대상 최소 보유 시간 (분) — 갓 매수한 포지션의 잔고 settle 지연 제외 */
    private static final long PHANTOM_MIN_AGE_MINUTES = 10;
    /** 포지션별 연속 팬텀 감지 횟수 */
    private final Map<Long, Integer> phantomDetectionCount = new ConcurrentHashMap<>();

    // ── §15-역: 추적 안 되는 잔고 감지 (거래소 보유 > DB 추적, 경고만) ──
    /** 거래소 보유가 DB 추적량의 이 비율을 초과하면 '추적 안 되는 잔고'로 의심 (110%) */
    private static final BigDecimal UNTRACKED_MARGIN_RATIO = new BigDecimal("1.10");
    /** 동일 통화 추적-누락 알림 쿨다운 (시간) — 스팸 방지 */
    private static final long UNTRACKED_ALERT_COOLDOWN_HOURS = 6;
    /** 통화별 연속 추적-누락 감지 횟수 */
    private final Map<String, Integer> untrackedDetectionCount = new ConcurrentHashMap<>();
    /** 통화별 마지막 추적-누락 알림 시각 */
    private final Map<String, Instant> untrackedAlertCooldown = new ConcurrentHashMap<>();

    /**
     * CLOSING 포지션 처리 — 매도 주문 체결/실패에 따라 청산 확정 또는 롤백 (5초 주기)
     *
     * executeSessionSell()은 포지션을 CLOSING으로만 표시하고 비동기 주문 제출.
     * 이 메서드가 실제 체결 결과를 확인해 처리한다:
     * - FILLED → 실제 체결가 기반 손익/수수료 확정 + 세션 KRW 복원
     * - FAILED / CANCELLED → OPEN 롤백 (다음 틱에서 재시도)
     * - 5분 초과 미체결 → OPEN 롤백 (좀비 포지션 방지 — BUY 신호 영구 차단 방어)
     */
    @Scheduled(fixedDelay = 5000)
    @Transactional
    public void reconcileClosingPositions() {
        // LIVE 세션 소속만 처리 — DYNAMIC 은 DynamicTradingService.reconcileDynamicClosingPositions() 가 처리
        List<PositionEntity> closingPositions = positionRepository.findBySessionKindAndStatus("LIVE", "CLOSING");
        if (closingPositions.isEmpty()) return;

        for (PositionEntity pos : closingPositions) {
            // 🔴 이미 포지션에 반영한 매도는 빼고 본다 (V87) — 부분 체결 뒤 남은 수량을 다시 팔 때 앞의 매도를
            //    다시 집으면 대금이 두 번 들어가고 남은 수량이 팔리기 전에 포지션이 닫힌다.
            List<OrderEntity> sellOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(this::autoApplicableSell)
                    .toList();

            if (sellOrders.isEmpty()) {
                log.warn("CLOSING 포지션에 SELL 주문 없음 — OPEN 롤백 (posId={})", pos.getId());
                pos.setStatus("OPEN");
                pos.setClosingAt(null);
                positionRepository.save(pos);
                runAfterCommit(() -> rtStopLossLastCheckMs.remove(pos.getCoinPair()));
                continue;
            }

            // ⚠️ 2026-08-18: 최신 주문이 아니라 **FILLED 주문을 먼저 본다** — DYNAMIC이 08-03에
            //    받은 수정(reconcileDynamicClosingPositions)을 LIVE에 이식한 것이다.
            //    매도가 FILLED된 뒤 후처리가 롤백되면 다음 틱이 재매도를 시도해 FAILED가 쌓이는데,
            //    `sellOrders.get(0)`(최신순)이 그 FAILED를 집으면 **OPEN 롤백 분기**를 탄다.
            //    코인은 이미 팔렸으므로 이 롤백은 유령 포지션과 매도 재시도 루프를 낳는다
            //    (07-31 DYNAMIC 세션 38 RLUSD, 08-18 LIVE 198 XRP 가 같은 시그니처).
            //    체결은 되돌릴 수 없는 사실이므로, FILLED가 하나라도 있으면 그것이 진실이다.
            OrderEntity filledSell = sellOrders.stream()
                    .filter(o -> "FILLED".equals(o.getState()))
                    .findFirst()   // sellOrders는 createdAt DESC — 가장 최근 체결분
                    .orElse(null);
            if (filledSell != null) {
                if (sellOrders.indexOf(filledSell) > 0) {
                    log.warn("매도 주문 다건 — FAILED 재시도 뒤의 FILLED를 채택 "
                                    + "(posId={}, 채택 orderId={}, 후속 주문 {}건)",
                            pos.getId(), filledSell.getId(), sellOrders.indexOf(filledSell));
                }
                finalizeSellPosition(pos, filledSell);
                continue;
            }

            OrderEntity latestSell = sellOrders.get(0);
            switch (latestSell.getState()) {
                case "FILLED" -> finalizeSellPosition(pos, latestSell);
                case "FAILED", "CANCELLED" -> {
                    log.warn("매도 주문 {} — 포지션 OPEN 롤백 (orderId={}, posId={}, sessionId={})",
                            latestSell.getState(), latestSell.getId(), pos.getId(), pos.getSessionId());
                    pos.setStatus("OPEN");
                    pos.setClosingAt(null);
                    positionRepository.save(pos);
                    runAfterCommit(() -> rtStopLossLastCheckMs.remove(pos.getCoinPair()));
                }
                default -> {
                    // PENDING/SUBMITTED/PARTIAL_FILLED — 체결 대기
                    // 단, closingAt 기준 5분 초과 시 좀비 포지션 방지를 위해 OPEN 롤백
                    Instant closingAt = pos.getClosingAt();
                    if (closingAt != null &&
                            Duration.between(closingAt, Instant.now()).toMinutes() >= CLOSING_TIMEOUT_MINUTES) {
                        log.warn("CLOSING 타임아웃 ({}분 초과) — OPEN 롤백 (posId={}, sessionId={}, orderId={}, state={})",
                                CLOSING_TIMEOUT_MINUTES, pos.getId(), pos.getSessionId(),
                                latestSell.getId(), latestSell.getState());
                        pos.setStatus("OPEN");
                        pos.setClosingAt(null);
                        positionRepository.save(pos);
                    }
                }
            }
        }
    }

    /**
     * §15 팬텀 포지션 안전망 — DB는 OPEN(보유 중)이나 거래소 실잔고가 비어있는 포지션을 청산 확정한다 (60초 주기).
     *
     * <p>배경: 시장가 손절 매도가 거래소에서 실제 체결됐는데, 주문 5분 타임아웃 자동취소가
     * (이미 done 이라 거래소 취소가 실패해도) 로컬 상태를 CANCELLED 로 박아버려 포지션이 OPEN 으로
     * 롤백 → 무한 매도 재시도 + 허위 미실현 손익이 발생하던 버그를 자가 치유한다.
     * (근본 차단은 OrderExecutionEngine 의 취소 전/취소 실패 시 체결 재확인 로직이 담당.)</p>
     *
     * <p>안전장치:
     * <ul>
     *   <li>거래소 보유량(free+locked)이 DB 기대량의 5% 미만일 때만 팬텀으로 간주.
     *       진행 중 매도는 코인이 locked → 보유량 &gt; 0 이므로 자연히 제외된다.</li>
     *   <li>3회 연속(≈3분) 감지돼야 확정 — 매수 직후 잔고 반영 지연 오판 방지.</li>
     *   <li>보유 10분 미만 포지션 제외.</li>
     * </ul></p>
     */
    @Scheduled(fixedDelay = 60_000)
    @Transactional
    public void reconcilePhantomPositions() {
        if (upbitOrderClient == null) return; // API Key 미설정(모의/키없음) — 거래소 대조 불가

        // LIVE 세션 소속만 청산 확정 대상으로 삼는다 — 청산 시 balanceUpdater(LiveTradingSessionRepository
        // 전용)로 KRW를 복원하므로 DYNAMIC 포지션을 여기서 처리하면 세션 ID 충돌로 엉뚱한 라이브 세션의
        // 잔고가 오염될 수 있다. (expectedByCurrency 계산에서 DYNAMIC 보유량이 빠지는 것은 과소추정일
        // 뿐이라 안전한 방향이다 — 거래소 실보유량은 항상 expected 이상으로 잡혀 오탐을 만들지 않는다.)
        List<PositionEntity> openPositions = positionRepository.findBySessionKindAndStatus("LIVE", "OPEN").stream()
                .filter(p -> p.getSize() != null && p.getSize().compareTo(BigDecimal.ZERO) > 0)
                .filter(p -> p.getSessionId() != null)
                .toList();
        if (openPositions.isEmpty()) {
            phantomDetectionCount.clear();
            return;
        }

        // 거래소 실잔고 1회 조회 → 통화별 보유량(free+locked) 맵
        Map<String, BigDecimal> heldByCurrency;
        try {
            heldByCurrency = upbitOrderClient.getAccounts().stream()
                    .filter(a -> a.getCurrency() != null)
                    .collect(Collectors.toMap(
                            AccountResponse::getCurrency,
                            a -> (a.getBalance() != null ? a.getBalance() : BigDecimal.ZERO)
                                    .add(a.getLocked() != null ? a.getLocked() : BigDecimal.ZERO),
                            (x, y) -> x));
        } catch (Exception e) {
            log.warn("[§15] 거래소 잔고 조회 실패 — 팬텀 대조 건너뜀: {}", e.getMessage());
            return;
        }

        // 통화별 DB 기대 보유량 합산 (다중 세션이 동일 코인을 보유할 수 있으므로)
        Map<String, BigDecimal> expectedByCurrency = new HashMap<>();
        for (PositionEntity p : openPositions) {
            expectedByCurrency.merge(currencyOf(p.getCoinPair()), p.getSize(), BigDecimal::add);
        }

        Set<Long> suspectedThisCycle = ConcurrentHashMap.newKeySet();

        for (PositionEntity pos : openPositions) {
            String cur = currencyOf(pos.getCoinPair());
            BigDecimal expected = expectedByCurrency.getOrDefault(cur, BigDecimal.ZERO);
            BigDecimal held = heldByCurrency.getOrDefault(cur, BigDecimal.ZERO);

            // 거래소 보유량이 기대량의 5% 이상이면 정상 — 팬텀 아님
            if (expected.compareTo(BigDecimal.ZERO) <= 0
                    || held.compareTo(expected.multiply(PHANTOM_BALANCE_RATIO)) >= 0) {
                continue;
            }
            // 보유 10분 미만 — 매수 직후 잔고 반영 지연 가능, 제외
            if (pos.getOpenedAt() != null
                    && Duration.between(pos.getOpenedAt(), Instant.now()).toMinutes() < PHANTOM_MIN_AGE_MINUTES) {
                continue;
            }

            suspectedThisCycle.add(pos.getId());
            int count = phantomDetectionCount.merge(pos.getId(), 1, Integer::sum);
            log.warn("[§15] 팬텀 포지션 의심 ({}/{}): posId={} {} DB보유={} 거래소보유={} sessionId={}",
                    count, PHANTOM_CONFIRM_COUNT, pos.getId(), pos.getCoinPair(),
                    pos.getSize(), held, pos.getSessionId());

            if (count >= PHANTOM_CONFIRM_COUNT) {
                reconcilePhantomPosition(pos, held);
                phantomDetectionCount.remove(pos.getId());
                suspectedThisCycle.remove(pos.getId());
            }
        }

        // 이번 주기에 팬텀으로 잡히지 않은 포지션의 카운터는 리셋 (일시적 잔고 흔들림 무시)
        phantomDetectionCount.keySet().retainAll(suspectedThisCycle);

        // §15-역방향: 거래소엔 코인이 있는데 DB는 미보유로 기록한 '추적 안 되는 잔고' 감지 (경고만)
        detectUntrackedBalances(heldByCurrency);
    }

    /**
     * §15-역 — 거래소 보유량이 DB 추적량을 초과하는 통화를 감지해 경고한다 (자동 처리 없음).
     *
     * <p>매수 체결이 실패로 오기록되면 코인은 거래소에 있는데 DB는 미보유로 알아 추적이 끊긴다.
     * dust·수동 입금과 구분하기 위해 <b>최근 24h 내 FAILED/CANCELLED 매수 주문이 있는 통화</b>에만,
     * 3회 연속 확인 + 6시간 쿨다운으로 텔레그램 경고를 보낸다.</p>
     */
    private void detectUntrackedBalances(Map<String, BigDecimal> heldByCurrency) {
        // DB 추적량 = OPEN(size>0) + CLOSING 포지션 합산 (진행 중 매도의 locked 코인 포함)
        Map<String, BigDecimal> trackedByCurrency = new HashMap<>();
        for (String status : List.of("OPEN", "CLOSING")) {
            for (PositionEntity p : positionRepository.findByStatus(status)) {
                if (p.getSize() != null && p.getSize().compareTo(BigDecimal.ZERO) > 0) {
                    trackedByCurrency.merge(currencyOf(p.getCoinPair()), p.getSize(), BigDecimal::add);
                }
            }
        }

        Set<String> suspected = ConcurrentHashMap.newKeySet();
        for (Map.Entry<String, BigDecimal> e : heldByCurrency.entrySet()) {
            String cur = e.getKey();
            if ("KRW".equals(cur)) continue;
            BigDecimal held = e.getValue();
            if (held == null || held.compareTo(BigDecimal.ZERO) <= 0) continue;

            BigDecimal tracked = trackedByCurrency.getOrDefault(cur, BigDecimal.ZERO);
            // 거래소 보유가 DB 추적량의 110% 이하면 정상 (수수료·반올림 여유) — 스킵
            if (held.compareTo(tracked.multiply(UNTRACKED_MARGIN_RATIO)) <= 0) continue;

            // 원인으로 의심되는 최근(24h) 매수 실패/취소 주문 — dust/수동입금과 구분
            OrderEntity culprit = findRecentFailedBuy(cur);
            if (culprit == null) continue;

            BigDecimal untracked = held.subtract(tracked);
            suspected.add(cur);
            int count = untrackedDetectionCount.merge(cur, 1, Integer::sum);
            log.warn("[§15-역] 추적 안 되는 잔고 의심 ({}/{}): {} 거래소보유={} DB추적={} 미추적={} (의심주문 orderId={})",
                    count, PHANTOM_CONFIRM_COUNT, cur, held, tracked, untracked, culprit.getId());

            if (count >= PHANTOM_CONFIRM_COUNT) {
                Instant last = untrackedAlertCooldown.get(cur);
                boolean cooled = last == null
                        || Duration.between(last, Instant.now()).toHours() >= UNTRACKED_ALERT_COOLDOWN_HOURS;
                if (cooled) {
                    untrackedAlertCooldown.put(cur, Instant.now());
                    log.error("[§15-역] 추적 안 되는 잔고 확정: {} 미추적 수량={}. 매수 체결이 실패로 오기록된 것으로 의심 — 수동 확인 필요 (orderId={}).",
                            cur, untracked, culprit.getId());
                    telegramService.sendCustomNotification(String.format(
                            "⚠️ 추적 안 되는 잔고 감지: %s%n" +
                            "거래소엔 코인이 있는데 DB는 미보유로 기록돼 있습니다 (미추적 ≈ %s).%n" +
                            "매수 체결이 실패로 오기록됐을 수 있어요 — 주문 %d 및 계좌를 확인하세요.",
                            cur, untracked.toPlainString(), culprit.getId()));
                }
            }
        }
        untrackedDetectionCount.keySet().retainAll(suspected);
    }

    /** 최근 24시간 내 해당 통화의 FAILED/CANCELLED 매수 주문 (가장 최근 1건) */
    private OrderEntity findRecentFailedBuy(String currency) {
        String coinPair = "KRW-" + currency;
        Instant from = Instant.now().minus(24, ChronoUnit.HOURS);
        return orderRepository.findByCreatedAtBetweenOrderByCreatedAtDesc(from, Instant.now()).stream()
                .filter(o -> coinPair.equalsIgnoreCase(o.getCoinPair()))
                .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                .filter(o -> "FAILED".equals(o.getState()) || "CANCELLED".equals(o.getState()))
                .findFirst().orElse(null);
    }

    /** "KRW-ADA" → "ADA" */
    private String currencyOf(String coinPair) {
        if (coinPair == null) return "";
        int i = coinPair.indexOf('-');
        return i >= 0 ? coinPair.substring(i + 1) : coinPair;
    }

    /**
     * 팬텀 포지션 청산 확정 — 거래소에서 코인이 이미 사라진(매도 체결됨) 포지션을 CLOSED 처리.
     * 실제 체결가를 알 수 없으므로 최선 추정가로 손익을 기록하고, 수동 확인 알림을 보낸다.
     */
    private void reconcilePhantomPosition(PositionEntity pos, BigDecimal exchangeHeld) {
        // 원자적 CLOSE — 동시 reconcile / executeSessionSell 과의 이중 처리 방지
        int closed = positionStateTransition.closeIfOpen(pos.getId(), Instant.now());
        if (closed == 0) {
            log.debug("[§15] 팬텀 포지션 이미 정리됨 — 스킵 (posId={})", pos.getId());
            return;
        }

        BigDecimal exitPrice = resolvePhantomExitPrice(pos);
        BigDecimal soldQty = pos.getSize();
        BigDecimal proceeds = soldQty.multiply(exitPrice);
        BigDecimal fee = proceeds.multiply(FEE_RATE);
        BigDecimal netProceeds = proceeds.subtract(fee);
        BigDecimal realizedPnl = netProceeds.subtract(soldQty.multiply(pos.getAvgPrice()));

        // closeIfOpen 은 status/closedAt 만 변경했으므로 나머지 손익 필드를 반영
        pos.setStatus("CLOSED");
        pos.setClosedAt(Instant.now());
        // 🔴 누적한다 (총괄 v1.157 §125-7) — 부분 매도로 이미 확정한 실현손익(주문 행 원천에도 있다)을 덮어 지우지 않는다.
        //    이 값은 확정분 + 남은 수량의 추정분이다. 추정분은 주문 행이 없어 전역 확정 손실 합(주문 원천)에 들어가지 않는다.
        final BigDecimal confirmedBefore = nzFee(pos.getRealizedPnl());
        pos.setRealizedPnl(confirmedBefore.add(realizedPnl));
        pos.setPositionFee(nzFee(pos.getPositionFee()).add(fee));   // 누적 (2026-10-14, 매도 확정과 같은 규칙)
        pos.setUnrealizedPnl(BigDecimal.ZERO);
        positionRepository.save(pos);

        final Long sessionId = pos.getSessionId();
        boolean hasOpenPosition = positionRepository
                .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, pos.getCoinPair(), "OPEN")
                .isPresent();
        // 잔액에는 추정 순입금을 두 자리로 반올림해 넣는다 (리뷰 2026-10-31, {@link BalanceAmounts}) — 매도 확정과 같은 규칙.
        final BigDecimal balanceCredit = BalanceAmounts.toBalance(netProceeds);
        // 🔴 같은 트랜잭션 안에서 갱신한다 (총괄 v1.157 §125-7) — 종전 apply(REQUIRES_NEW)는 입금만 독립 커밋돼, 이 확정이 롤백되면
        //    포지션은 OPEN 으로 남고 다음 주기 재확정에서 같은 추정 순입금이 두 번 들어갔다(실제 PG ③). 정산과 같은 applyWithin 규칙.
        balanceUpdater.applyWithin(sessionId, s -> {
            BigDecimal newAvailableKrw = s.getAvailableKrw().add(balanceCredit);
            s.setAvailableKrw(newAvailableKrw);
            if (!hasOpenPosition) {
                s.setTotalAssetKrw(newAvailableKrw);
            } else {
                s.setTotalAssetKrw(s.getTotalAssetKrw().subtract(fee));
            }
        });

        log.warn("[§15] 팬텀 포지션 청산 확정 (추정가 기반): posId={} {} {}개 추정체결가={} 추정손익={} 수수료={} (거래소보유={}, 앞선 확정 실현손익={}). "
                        + "실제 체결가는 알 수 없어 추정값으로 기록 — 수동 확인 권장.",
                pos.getId(), pos.getCoinPair(), soldQty, exitPrice, realizedPnl, fee, exchangeHeld, confirmedBefore);

        telegramService.sendCustomNotification(String.format(
                "🔧 팬텀 포지션 자동 정리: 세션 %d %s%n" +
                "거래소엔 코인이 없는데 DB는 보유 중이던 포지션을 청산 처리했습니다.%n" +
                "추정 체결가 %s / 추정 손익 %s KRW (실제값과 다를 수 있어 확인 필요).",
                sessionId, pos.getCoinPair(),
                exitPrice.toPlainString(),
                realizedPnl.setScale(0, RoundingMode.HALF_UP).toPlainString()));
    }

    /** 팬텀 청산 추정 체결가: 최근 FILLED 매도가 → 손절가 → 최신 캔들 종가 → 평균단가 순 */
    private BigDecimal resolvePhantomExitPrice(PositionEntity pos) {
        // 1) 이 포지션의 가장 최근 FILLED 매도 체결가 (가장 신뢰도 높음)
        BigDecimal filledSell = orderRepository.findByPositionIdOrderByCreatedAtDesc(pos.getId()).stream()
                .filter(o -> "SELL".equalsIgnoreCase(o.getSide()))
                .filter(o -> "FILLED".equals(o.getState()) && o.getPrice() != null
                        && o.getPrice().compareTo(BigDecimal.ZERO) > 0)
                .map(OrderEntity::getPrice)
                .findFirst().orElse(null);
        if (filledSell != null) return filledSell;

        // 2) 손절가 — 대부분의 팬텀은 손절 매도에서 발생하므로 합리적 근사
        if (pos.getStopLossPrice() != null && pos.getStopLossPrice().compareTo(BigDecimal.ZERO) > 0) {
            return pos.getStopLossPrice();
        }

        // 3) 최신 캔들 종가
        BigDecimal latestClose = latestCandleClose(pos);
        if (latestClose != null && latestClose.compareTo(BigDecimal.ZERO) > 0) return latestClose;

        // 4) 평균 단가 (최후 폴백 — 손익 0 근처로 기록)
        return pos.getAvgPrice();
    }

    private BigDecimal latestCandleClose(PositionEntity pos) {
        try {
            LiveTradingSessionEntity session = sessionRepository.findById(pos.getSessionId()).orElse(null);
            if (session == null || session.getTimeframe() == null) return null;
            List<MarketDataCacheEntity> candles = candleDataRepository.findCandles(
                    pos.getCoinPair(), session.getTimeframe(),
                    Instant.now().minus(7, ChronoUnit.DAYS), Instant.now());
            if (candles.isEmpty()) return null;
            return candles.get(candles.size() - 1).getClose();
        } catch (Exception e) {
            return null;
        }
    }

    /**
     * 고아 매수 포지션 주기 정리 — OPEN + size=0 포지션 중 FAILED/CANCELLED 매수가 확정된 것을 정리 (30초 주기)
     *
     * reconcileOnStartup()은 서버 시작 시 1회만 실행되므로,
     * 런타임 중 발생하는 FAILED 매수로 인한 고아 포지션은 이 스케줄러가 처리한다.
     * - FAILED/CANCELLED 매수 확정 + 활성 매수 없음 → 포지션 CLOSED + 세션 KRW 복원
     */
    @Scheduled(fixedDelay = 30_000)
    @Transactional
    public void reconcileOrphanBuyPositions() {
        // LIVE 세션 소속만 처리 — DYNAMIC 은 DynamicTradingService.reconcileDynamicOrphanBuyPositions() 가 처리
        List<PositionEntity> orphanPositions = positionRepository.findBySessionKindAndStatus("LIVE", "OPEN")
                .stream()
                .filter(pos -> pos.getSize() != null && pos.getSize().compareTo(BigDecimal.ZERO) <= 0)
                .toList();
        if (orphanPositions.isEmpty()) return;

        for (PositionEntity pos : orphanPositions) {
            List<OrderEntity> buyOrders = orderRepository
                    .findByPositionIdOrderByCreatedAtDesc(pos.getId())
                    .stream()
                    .filter(o -> "BUY".equalsIgnoreCase(o.getSide()))
                    .toList();

            // 🔴 체결 없음이 확인된 매수만 전액 복원한다 (V87). 확인되지 않은 CANCELLED 는 체결됐을 수
            //    있으므로 진행 중과 같이 본다 — 재조회(OrderExecutionEngine)가 확인하면 다음 회차에 정리된다.
            boolean hasCancelledBuy = buyOrders.stream()
                    .anyMatch(OrderExecutionEngine::isConfirmedUnfilledBuy);
            boolean hasActiveBuy = buyOrders.stream()
                    .anyMatch(o -> ACTIVE_ORDER_STATES.contains(o.getState())
                            || OrderExecutionEngine.isUnconfirmedCancelledBuy(o));

            if (hasCancelledBuy && !hasActiveBuy) {
                // 정상 경로: FAILED/CANCELLED 주문에서 복원금액 확인
                // 원자적 CLOSE — executeSessionSell()과 동시 실행 시 이중 KRW 복원 방지
                int closed = positionStateTransition.closeIfOpen(pos.getId(), Instant.now());
                if (closed == 0) {
                    log.debug("고아 포지션 이미 정리됨, KRW 복원 스킵 (posId={})", pos.getId());
                    continue;
                }

                if (pos.getSessionId() != null) {
                    OrderEntity closedBuy = buyOrders.stream()
                            .filter(OrderExecutionEngine::isConfirmedUnfilledBuy)
                            .findFirst()
                            .orElse(null);
                    BigDecimal toRestore = restorableKrw(closedBuy, pos);
                    if (toRestore != null) {
                        final BigDecimal restoreAmount = toRestore;
                        balanceUpdater.apply(pos.getSessionId(),
                                s -> s.setAvailableKrw(s.getAvailableKrw().add(restoreAmount)));
                        log.info("고아 포지션 정리: KRW 복원 (posId={}, sessionId={}, 복원금액={})",
                                pos.getId(), pos.getSessionId(), restoreAmount);
                    }
                }
                log.warn("고아 포지션 정리 완료 (posId={}, coinPair={})", pos.getId(), pos.getCoinPair());

            } else if (!hasActiveBuy && buyOrders.isEmpty() && pos.getSessionId() != null) {
                // 예외 경로: 주문 엔티티가 아예 없는 경우 (async 스레드 DB 오류 등)
                // 포지션 생성 후 5분 이상 경과 시 orphan으로 간주하고 investedKrw 기준으로 복원
                boolean isOldEnough = pos.getOpenedAt() != null
                        && Duration.between(pos.getOpenedAt(), Instant.now()).toMinutes() >= 5;
                if (isOldEnough) {
                    pos.setStatus("CLOSED");
                    pos.setClosedAt(Instant.now());
                    positionRepository.save(pos);
                    if (pos.getInvestedKrw() != null) {
                        final BigDecimal investedKrw = pos.getInvestedKrw();
                        balanceUpdater.apply(pos.getSessionId(),
                                s -> s.setAvailableKrw(s.getAvailableKrw().add(investedKrw)));
                        log.warn("고아 포지션 정리 (주문 없음): KRW 복원 (posId={}, sessionId={}, 복원금액={})",
                                pos.getId(), pos.getSessionId(), investedKrw);
                    } else {
                        log.error("고아 포지션 정리 실패: investedKrw 없음 — KRW 복원 불가 (posId={}). 수동 확인 필요.", pos.getId());
                    }
                }
            }
        }
    }

    /**
     * 매도 주문 체결 확정 — 실제 체결가 기반 손익/수수료 계산 + 세션 KRW 복원
     * 멱등성 보장: 이미 CLOSED인 포지션은 중복 처리하지 않음
     */
    private static BigDecimal nzFee(BigDecimal v) {
        return v == null ? BigDecimal.ZERO : v;
    }

    /** 판별 불가 매도(V87 이전, 반영 표시 없음)를 가리는 정책 — 없으면(단위 시험) 종전대로 반영 표시만 본다. */
    @Autowired(required = false)
    private LegacySellPolicy legacySellPolicy;

    /**
     * 자동 반영 후보인 미반영 매도인가 (2026-10-19). 🔴 V87 이전의 반영 표시 없는 매도는 반영됐는지 판별할 수 없다 — 자동 반영하면 이미 반영된
     * 대금을 두 번 넣고 수량을 줄인다(격리 포지션이 CLOSING 이 될 때 재현). 사람이 격리 해제로 판정할 때까지 후보에서 뺀다.
     */
    private boolean autoApplicableSell(OrderEntity o) {
        if (!"SELL".equalsIgnoreCase(o.getSide()) || o.getSellAppliedAt() != null) return false;
        return legacySellPolicy == null || !legacySellPolicy.isUnverifiableLegacy(o);
    }

    private void finalizeSellPosition(PositionEntity pos, OrderEntity filledOrder) {
        // 멱등성 guard — reconcileOnStartup() + reconcileClosingPositions() 동시 호출 방어
        if ("CLOSED".equals(pos.getStatus())) {
            log.debug("finalizeSellPosition 스킵: 이미 CLOSED (posId={})", pos.getId());
            return;
        }
        // 🔴 마지막 방어선 (2026-10-19) — 판별 불가 매도는 자동 반영하지 않는다(대금 이중 반영 방지). 사람의 격리 해제를 기다린다.
        if (legacySellPolicy != null && legacySellPolicy.isUnverifiableLegacy(filledOrder)) {
            log.error("매도 확정 보류 — 판별 불가 매도(V87 이전·반영 표시 없음)는 자동 반영하지 않는다 — 격리 해제로 판정하라 (posId={}, orderId={})",
                    pos.getId(), filledOrder.getId());
            return;
        }
        // ⚠️ 체결가가 확정되지 않은 주문은 finalize 하지 않는다 (방어선 2).
        //    과거: fillPrice = pos.getAvgPrice() 로 대체 → realizedPnl 이 항상 -매도수수료로
        //    기록되는 "가짜 본전" 버그(2026-05-31 실전 로그 분석에서 포지션 146건 확인).
        //    보류하면 포지션이 OPEN 으로 남아 다음 reconcile(10s)에서 실제 체결가로 재시도된다.
        BigDecimal fillPrice = filledOrder.getPrice();
        if (fillPrice == null) {
            log.warn("매도 체결가 미확정 — finalize 보류, 다음 reconcile 재시도 (posId={}, orderId={})",
                    pos.getId(), filledOrder.getId());
            return;
        }
        // 🔴 **이 매도를 반영할 권한을 먼저 얻는다** (2026-10-13, 실제 재시작 시험 S7 에서 발견). 재기동 직후 기동 복구와
        //    5초 청산 확정이 같은 CLOSING 포지션을 50ms 간격으로 각각 확정해 LIVE 대금이 두 번 들어갔다
        //    (잔액 12,935.59, 맞는 값 9,997.06). 조건부 표시(sell_applied_at IS NULL → now)를 먼저 쓰고 1행을 받은 쪽만
        //    확정한다 — 상대는 이 행 잠금을 기다렸다가 0행을 받는다. 포지션·대금과 같은 트랜잭션이라 함께 롤백된다.
        if (orderRepository.markSellApplied(filledOrder.getId(), Instant.now()) == 0) {
            log.info("매도 확정 건너뜀 — 다른 경로가 이 매도를 이미 반영했다 (posId={}, orderId={})",
                    pos.getId(), filledOrder.getId());
            return;
        }
        BigDecimal soldQty = filledOrder.getFilledQuantity() != null
                ? filledOrder.getFilledQuantity() : pos.getSize();

        // 🔴 거래소 보고 대금·수수료를 쓴다 (2026-10-14) — 없으면 추정하고 출처를 남긴다. 쓴 값은 주문의 반영값으로
        //    기록해, 뒤늦은 보고·정정은 정산이 그 차이만 반영한다.
        OrderSettlementService.SellAmounts amounts =
                OrderSettlementService.SellAmounts.of(filledOrder, soldQty, fillPrice, FEE_RATE);
        BigDecimal proceeds = amounts.funds();
        BigDecimal fee = amounts.fee();
        BigDecimal netProceeds = amounts.net();
        BigDecimal realizedPnl = netProceeds.subtract(soldQty.multiply(pos.getAvgPrice()));
        OrderSettlementService.recordSellApplied(orderRepository, filledOrder, amounts);

        // 부분 체결 후 취소(D-3): 판 수량이 포지션 전체보다 적으면 잔여 수량은 여전히 보유 중이다.
        // 전체 CLOSED로 확정하면 안 팔린 코인이 추적에서 사라지므로, 잔여분을 남기고 OPEN 유지한다.
        boolean isPartial = soldQty.compareTo(pos.getSize()) < 0;
        if (isPartial) {
            pos.setSize(pos.getSize().subtract(soldQty));
            pos.setRealizedPnl(pos.getRealizedPnl().add(realizedPnl));
            pos.setPositionFee(pos.getPositionFee().add(fee));
            pos.setStatus("OPEN");
            pos.setClosingAt(null);
            runAfterCommit(() -> rtStopLossLastCheckMs.remove(pos.getCoinPair()));
        } else {
            // 🔴 앞 부분 매도 손익에 더한다 (총괄 v1.155 §4-1, 2026-11-12) — 덮어쓰면 부분 매도 뒤 최종 매도가 앞 다리 손익을
            //    지워 연속 손실·성과가 마지막 다리만 본다(실제 PG: −1,000.50 + −2,000 이 −2,000 으로, 손실→이익이면 이익으로).
            pos.setRealizedPnl(nzFee(pos.getRealizedPnl()).add(realizedPnl));
            // 🔴 덮어쓰지 않고 더한다 (2026-10-14, DYNAMIC 2026-09-07 수정과 같은 규칙) — 덮어쓰면 매수 때 기록한 수수료가
            //    사라져 position_fee 가 매도분만 담는다.
            pos.setPositionFee(nzFee(pos.getPositionFee()).add(fee));
            pos.setUnrealizedPnl(BigDecimal.ZERO);
            pos.setStatus("CLOSED");
            pos.setClosedAt(Instant.now());
        }
        positionRepository.save(pos);

        if (pos.getSessionId() != null) {
            final Long sessionId = pos.getSessionId();
            // 잔여 포지션 유무 — 부분 체결이면 이 포지션 자체가 잔존하므로 항상 true
            boolean hasOpenPosition = isPartial || positionRepository
                    .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, pos.getCoinPair(), "OPEN")
                    .isPresent();

            // 🔴 대금은 확정과 **같은 트랜잭션**에서 넣는다 (2026-10-13). 종전 REQUIRES_NEW 는 대금만 따로 커밋돼, 확정이
            //    롤백되면(포지션·반영 표시가 되돌아감) 다음 시도가 대금을 또 넣었다. 바깥은 이 세션 행을 먼저 쓰지
            //    않으므로 같은 트랜잭션 갱신이 안전하다(§8).
            //    🔴 잔액에는 순입금을 두 자리로 반올림해 넣는다 (리뷰 2026-10-31, {@link BalanceAmounts}) — 실현손익은 8자리 그대로.
            final BigDecimal balanceCredit = amounts.balanceCredit();
            balanceUpdater.applyWithin(sessionId, s -> {
                BigDecimal newAvailableKrw = s.getAvailableKrw().add(balanceCredit);
                s.setAvailableKrw(newAvailableKrw);
                if (!hasOpenPosition) {
                    s.setTotalAssetKrw(newAvailableKrw);
                } else {
                    s.setTotalAssetKrw(s.getTotalAssetKrw().subtract(fee));
                }
            });
            log.info("매도 체결 확정 (sessionId={}, posId={}, partial={}): {} {}개 @ {} 손익={} 수수료={}",
                    sessionId, pos.getId(), isPartial, pos.getCoinPair(),
                    soldQty, fillPrice, realizedPnl, fee);
            telegramService.bufferTradeEvent(
                    TelegramNotificationService.sessionLabel("LIVE", sessionId), pos.getCoinPair(), "SELL",
                    fillPrice, soldQty, fee, realizedPnl, isPartial ? "전략 매도(부분체결)" : "전략 매도");

            // §14 drift 기록 — 청산 트리거 시점 가격(order.signalPrice) vs 실제 체결가.
            // 과거엔 매수 평균단가를 기준가로 써서 slippage가 포지션 손익률 전체로 기록되는
            // 버그가 있었다(2026-07-08, DriftAlert 오탐 — 손실 0.5%↑ 매도 1건이 7일간 매시간 알림).
            // signalPrice 미보존 주문(V54 이전 생성분)은 record()가 생략 처리한다.
            sessionRepository.findById(sessionId).ifPresent(s ->
                executionDriftTracker.record(
                        sessionId, pos.getSessionKind(), pos.getCoinPair(), s.getStrategyType(),
                        "SELL", filledOrder.getSignalPrice(), fillPrice, Instant.now()));
        }
    }

    private LiveTradingSessionEntity getSessionOrThrow(Long sessionId) {
        return sessionRepository.findById(sessionId)
                .orElseThrow(() -> new SessionNotFoundException(sessionId));
    }

    /**
     * WebSocket 실시간 시세 이벤트 핸들러 — 코인별 5초 throttle 손절 체크
     *
     * WS 콜백 스레드(upbit-ws-scheduler)에서 직접 DB 접근하면 ping/pong 스케줄링이 지연될 수 있으므로
     * ApplicationEventPublisher → @Async("marketDataExecutor") 패턴으로 디커플링.
     *
     * <p>2026-11-12 (총괄 v1.153 F): 이벤트 수신·실행기 접수는 {@link RealtimeProtectionDispatcher} 가 한다(같은 marketDataExecutor 스레드에서
     * 이 메서드를 프록시로 부른다). 실행기 포화의 접수 거절이 발행 쪽·다른 리스너로 번지지 않게 하려는 것이다. 처리 내용·트랜잭션은 그대로다.</p>
     */
    @org.springframework.transaction.event.TransactionalEventListener(phase = org.springframework.transaction.event.TransactionPhase.AFTER_COMMIT, fallbackExecution = true)
    public void onCommittedPositionExposureChanged(PositionExposureChangedEvent event) {
        if (!"LIVE".equals(event.sessionKind())) return;
        rtProtect.invalidate(event.coinPair());
        rtStopLossLastCheckMs.remove(event.coinPair());
        spikeCheckLastMs.remove(event.coinPair());
    }

    @Transactional
    public void onRealtimePriceEvent(RealtimePriceEvent event) {
        try {
        doOnRealtimePriceEvent(event);
        } catch (Exception e) {
            log.error("[onRealtimePriceEvent] 처리 중 예외 발생 — coinCode={}, price={}", event.getCoinCode(), event.getPrice(), e);
        }
    }

    private void doOnRealtimePriceEvent(RealtimePriceEvent event) {
        String coinCode = event.getCoinCode();
        long protectGeneration = rtProtect.generation(coinCode);
        BigDecimal price = event.getPrice();
        long now = System.currentTimeMillis();

        // 🔴 N02 (2026-11-01): 관측 시각이 유효기간을 넘은 가격은 현재가가 아니다 — 시세 장부와 같은 정의(MarkPriceBook).
        //    이력·점검 간격·SL 점검 시각을 남기기 전에 버린다. 낡은 체결가로 손절 매도를 내거나 TP 를 올리지 않는다.
        if (markPriceBook != null && markPriceBook.isStale(event.getObservedAt(), Instant.now())) {
            log.debug("낡은 실시간 시세 무시: {} {} 관측 {}", coinCode, price, event.getObservedAt());
            return;
        }

        // 🔴 N16 (2026-11-05): 가격이 아닌 값(null·0·음수)은 버린다 — 시세 장부와 같은 정의({@link MarkPriceBook#isPrice}).
        //    0 은 '손절가 이하'로 읽혀 보호 매도를 냈고, null 은 이력·점검 시각을 오염시켜 다음 정상 가격의 점검을 막거나 가렸다.
        //    운영 웹소켓 파서는 체결가가 없는 ticker 를 0 으로 메운다. 이력·점검 간격·SL 점검 시각을 남기기 전에 버린다.
        if (!MarkPriceBook.isPrice(price)) {
            log.warn("가격이 아닌 실시간 시세 무시: {} {} 관측 {} 출처 {}", coinCode, price, event.getObservedAt(), event.getSource());
            return;
        }

        // 1. 가격 이력 업데이트 (throttle 전 — 항상 기록)
        updatePriceHistory(coinCode, price, now);

        // 2. 급등/급락 감지
        BigDecimal spikeRate = calcSpikeRate(coinCode, now);
        boolean spikeDown = spikeRate.compareTo(SPIKE_DOWN_THRESHOLD) <= 0;
        boolean spikeUp   = spikeRate.compareTo(SPIKE_UP_THRESHOLD) >= 0;

        // 3. throttle — 급등락 시 1초, 평상시 5초. 단, 남은 보호선을 실제 손절 판정 규칙대로 처음 발동하는 유효 시세는
        //    간격과 무관하게 한 번 점검한다(v1.155 §4-2 → v1.157 §125: 근사선 조기 점검이 실제 첫 발동을 소비하지 않는다).
        boolean firstCross = rtProtect.firstHit(coinCode, price, protectGeneration);
        if (firstCross) {
            log.info("보호선 첫 발동 — 점검 간격과 무관하게 점검: {} {}", coinCode, price);
        } else if (spikeDown || spikeUp) {
            Long lastSpike = spikeCheckLastMs.get(coinCode);
            if (lastSpike != null && now - lastSpike < SPIKE_CHECK_INTERVAL_MS) return;
            spikeCheckLastMs.put(coinCode, now);
            log.info("급{}락 감지: {} {}%/30s",
                    spikeDown ? "하" : "상", coinCode, spikeRate.setScale(2, RoundingMode.HALF_UP));
        } else {
            Long lastMs = rtStopLossLastCheckMs.get(coinCode);
            if (lastMs != null && now - lastMs < RT_STOPLOSS_CHECK_INTERVAL_MS) return;
        }
        rtStopLossLastCheckMs.put(coinCode, now);

        List<LiveTradingSessionEntity> sessions = sessionRepository.findByStatus("RUNNING");
        RealtimeProtectLines.Collector nextLines = rtProtect.collector(protectGeneration);   // 이번 점검 뒤에도 OPEN 으로 남는 포지션의 손절 판정 입력
        for (LiveTradingSessionEntity session : sessions) {
            if (!coinCode.equals(session.getCoinPair())) continue;

            List<PositionEntity> openPositions = positionRepository
                    .findBySessionKindAndSessionIdAndCoinPairAndStatusList("LIVE", session.getId(), coinCode, "OPEN");
            if (openPositions.isEmpty()) continue;

            // Duplicate OPEN rows are anomalous, but each retained protection line must still be checked.
            if (openPositions.size() > 1) {
                log.error("🔴 LIVE 중복 OPEN 포지션 {}건 — 보호선은 모두 점검하고 수동 확인 필요 (id={}, posIds={})",
                        openPositions.size(), session.getId(),
                        openPositions.stream().map(PositionEntity::getId).toList());
            }
            boolean sellIntentPending = orderRepository
                    .existsBySessionKindAndSessionIdAndCoinPairAndSideAndStateIn("LIVE", session.getId(), coinCode,
                            "SELL", OrderExecutionEngine.ACTIVE_STATES);
            for (PositionEntity pos : openPositions) {
            if (pos.getAvgPrice() == null || pos.getAvgPrice().compareTo(BigDecimal.ZERO) <= 0) continue;

            BigDecimal pnlPct = RealtimeProtectLines.pnlPct(price, pos.getAvgPrice());

            BigDecimal stopLossPct = session.getStopLossPct() != null
                    ? session.getStopLossPct() : exitConfig().getStopLossPct();

            // §9 SL 점검 시각 기록
            recordSlCheck(session.getId());

            // 기존 손절 체크 (stopLossPrice 절대가 우선, 없으면 stopLossPct %) — 첫 발동 판단과 같은 메서드(v1.157 §125)
            boolean slTriggered = RealtimeProtectLines.stopHit(price, pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct);

            if (slTriggered) {
                if (sellIntentPending) {
                    // Keep sibling exposure OPEN and protected while another LIVE SELL intent is unresolved.
                    nextLines.add(pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct, null);
                    continue;
                }
                sellIntentPending = true;
                // O3 (2026-11-07 총괄 v1.134): REST 폴백 시세도 이 처리기를 지난다 — 출처를 단정하지 않는 '실시간 손절'.
                log.warn("실시간 손절 발동: sessionId={}, {}, 손익={}%",
                        session.getId(), coinCode, pnlPct);
                // 🔴 알림은 청산 성공 뒤에만 (2026-10-07) — 폴링 경로와 같은 이유다.
                if (executeSessionSell(session, pos, price, "실시간 손절 — 손익률 " + pnlPct + "%",
                        ExitReason.STOP_LOSS)) {
                    telegramService.notifyStopLoss(coinCode, pnlPct.doubleValue(), session.getId());
                } else {
                    // 매도 실패 — 계속 보유. 이미 발동 구간이라 다음 시세는 첫 발동이 아니고 종전 간격대로 다시 점검한다(유계).
                    nextLines.add(pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct, null);
                }
                continue;
            }
            // LIVE 실시간 처리기는 익절로 매도하지 않는다(익절가는 아래 트레일링만) — 손절 판정 입력만 남긴다.
            nextLines.add(pos.getAvgPrice(), pos.getStopLossPrice(), stopLossPct, null);

            // 급락 처리 — 2026-08-06 제거. SL을 좁히지 않는다.
            //
            // 이전에는 급락 + 손실 중이면 현재가 기준 trailingSlMargin(0.3%)으로 SL을 단방향
            // 조였다. 위 BLACK_SWAN ratchet과 동일한 구조적 오류이며, 마진이 0.3%로 훨씬 좁아
            // 실질적으로 **급락을 감지한 순간 다음 틱에 강제청산**을 예약하는 동작이었다.
            // 급락 중 반등으로 회복될 포지션까지 바닥에서 확정 손실로 만든다.
            //
            // 하락 방어는 진입 시점에 확정된 SL이 담당한다(위 손절 체크가 매 틱 평가). 급등 시
            // TP 트레일링은 이익을 잠그는 반대 방향이라 그대로 유지한다.
            if (spikeDown && pnlPct.compareTo(BigDecimal.ZERO) < 0) {
                log.warn("급락 감지 (sessionId={}, {}): 손익={}% — SL 유지 {} (조임 없음)",
                        session.getId(), coinCode, pnlPct, pos.getStopLossPrice());
            }

            // TP 트레일링 (단방향 ratchet, 고점 추적) — 2026-09-08 부터 세 엔진 공용
            // ExitRuleChecker.updateTrailingStops 를 쓴다.
            //
            // 그 전에는 여기서 `spikeUp`(30초 +2.0%) 에 걸린 틱에서만 자체 공식으로 TP 를
            // 올렸다. PAPER 는 수익이면 매 틱 올렸으므로, 완만하게 오르는 포지션은
            // LIVE 에서만 TP 가 고정된 채로 남았다 — 같은 전략이 엔진마다 다르게 청산됐다.
            // 급등 판정은 위 throttle(급등락 1초 / 평상시 5초)에만 계속 쓰인다.
            if (pos.getEntryPrice() != null && pos.getTakeProfitPrice() != null) {
                var updatedLevels = riskManagementService.getExitRuleChecker().updateTrailingStops(
                        price, pos.getEntryPrice(),
                        pos.getStopLossPrice(), pos.getTakeProfitPrice());
                if (updatedLevels.getTakeProfitPrice().compareTo(pos.getTakeProfitPrice()) != 0) {
                    log.info("TP 트레일링: sessionId={}, {} TP {} → {}",
                            session.getId(), coinCode,
                            pos.getTakeProfitPrice(), updatedLevels.getTakeProfitPrice());
                    pos.setTakeProfitPrice(updatedLevels.getTakeProfitPrice());
                    positionRepository.save(pos);
                }
            }
            }
        }
        if (!nextLines.store(coinCode)) {
            rtStopLossLastCheckMs.remove(coinCode);
            spikeCheckLastMs.remove(coinCode);
        }
    }

    private void updatePriceHistory(String coin, BigDecimal price, long nowMs) {
        Deque<PriceSnapshot> history = priceHistory.computeIfAbsent(coin, k -> new ArrayDeque<>());
        synchronized (history) {
            history.addLast(new PriceSnapshot(nowMs, price));
            // TTL 초과 항목 제거
            PriceSnapshot first;
            while ((first = history.peekFirst()) != null && nowMs - first.timestampMs > SPIKE_HISTORY_TTL_MS) {
                history.pollFirst();
            }
        }
    }

    private BigDecimal calcSpikeRate(String coin, long nowMs) {
        Deque<PriceSnapshot> history = priceHistory.get(coin);
        if (history == null) return BigDecimal.ZERO;

        synchronized (history) {
            if (history.size() < 2) return BigDecimal.ZERO;

            PriceSnapshot latest = history.peekLast();
            PriceSnapshot windowStart = null;
            for (PriceSnapshot snap : history) {
                if (nowMs - snap.timestampMs <= SPIKE_WINDOW_MS) {
                    windowStart = snap;
                    break;
                }
            }
            if (windowStart == null || windowStart == latest) return BigDecimal.ZERO;
            if (windowStart.price.compareTo(BigDecimal.ZERO) <= 0) return BigDecimal.ZERO;

            return latest.price.subtract(windowStart.price)
                    .divide(windowStart.price, 6, RoundingMode.HALF_UP)
                    .multiply(BigDecimal.valueOf(100));
        }
    }

    /**
     * RUNNING 세션의 구독 코인 목록에 맞게 WebSocket 구독을 갱신한다.
     * 세션 시작/정지/비상정지 및 서버 재시작 시 호출된다.
     */
    private void refreshWsSubscription() {
        if (wsClient == null) return;
        List<String> coins = sessionRepository.findByStatus("RUNNING").stream()
                .map(LiveTradingSessionEntity::getCoinPair)
                .distinct()
                .collect(Collectors.toList());
        // 실제 connect()/disconnect() 호출은 WsSubscriptionManager 가 DYNAMIC 소스와 합집합을
        // 계산해 단일 진실 소스로 수행한다 (직접 호출 시 서로의 구독을 지워버림).
        wsSubscriptionManager.updateSource("LIVE", coins);
    }

    private static final class PriceSnapshot {
        final long timestampMs;
        final BigDecimal price;
        PriceSnapshot(long ts, BigDecimal p) { this.timestampMs = ts; this.price = p; }
    }

    @Autowired(required = false)
    private CandleFreshnessGuard candleFreshnessGuard;

    @Autowired(required = false)
    private MarkPriceBook markPriceBook;

    /**
     * 캔들을 쓸 수 없는 회차의 청산 (2026-10-15 리뷰 7회차) — 정상 경로와 같은 순서(익절 → 시간 초과 → 손절), 같은 조건.
     * 현재가는 받은 지 기준(120초) 이내의 실시간 시세만 쓴다. 없으면 가격 기반 손절·익절은 판정하지 않고(낡은 값은 현재가가 아니다)
     * 시간 초과만 판정한다 — 시장가 매도라 가격이 필요 없다.
     *
     * @return 청산 매도를 시도했으면 true
     */
    boolean exitsWithoutCandles(LiveTradingSessionEntity session, String coinPair) {
        Long sessionId = session.getId();
        Optional<PositionEntity> openPos = positionRepository
                .findBySessionKindAndSessionIdAndCoinPairAndStatus("LIVE", sessionId, coinPair, "OPEN");
        if (openPos.isEmpty()) return false;
        PositionEntity pos = openPos.get();
        BigDecimal price = markPriceBook == null ? null : markPriceBook.freshPrice(coinPair, Instant.now());
        BigDecimal pnlPct = price == null ? null : price.subtract(pos.getAvgPrice())
                .divide(pos.getAvgPrice(), 6, RoundingMode.HALF_UP).multiply(BigDecimal.valueOf(100));
        String priceNote = price == null ? "유효한 현재가 없음" : "실시간 현재가 " + price;

        if (price != null && pos.getTakeProfitPrice() != null && price.compareTo(pos.getTakeProfitPrice()) >= 0) {
            log.info("익절 발동 — 캔들 없음, {} (sessionId={}): {} 익절가={}", priceNote, sessionId, coinPair, pos.getTakeProfitPrice());
            executeSessionSell(session, pos, price, "익절 발동(캔들 판정 불가 회차, " + priceNote + ") — 익절가 "
                    + pos.getTakeProfitPrice(), ExitReason.TAKE_PROFIT);
            return true;
        }
        if (ExitRuleCalculator.shouldTimeStop(session.getMaxHoldHours(), pos.getOpenedAt(), Instant.now())) {
            long heldHours = Duration.between(pos.getOpenedAt(), Instant.now()).toHours();
            log.warn("시간 초과 청산 — 캔들 없음, {} (sessionId={}): {} 보유 {}h ≥ {}h", priceNote, sessionId, coinPair,
                    heldHours, session.getMaxHoldHours());
            if (executeSessionSell(session, pos, price, String.format("시간 초과 청산(캔들 판정 불가 회차, %s) — 보유 %d시간 ≥ %d시간",
                    priceNote, heldHours, session.getMaxHoldHours()), ExitReason.TIME_STOP)) {
                telegramService.notifyTimeStop(coinPair, heldHours, session.getMaxHoldHours(),
                        pnlPct == null ? Double.NaN : pnlPct.doubleValue(), sessionId);
            }
            return true;
        }
        if (price == null) {
            log.warn("캔들 판정 불가 + 유효한 현재가 없음 — 가격 기반 손절·익절을 이 회차에 판정하지 못했다 (sessionId={}, {}, posId={})",
                    sessionId, coinPair, pos.getId());
            return false;
        }
        BigDecimal rawStopLoss = session.getStopLossPct() != null ? session.getStopLossPct() : exitConfig().getStopLossPct();
        boolean slTriggered = pos.getStopLossPrice() != null
                ? price.compareTo(pos.getStopLossPrice()) <= 0
                : pnlPct.compareTo(rawStopLoss.negate()) <= 0;
        if (slTriggered) {
            log.warn("손절 발동 — 캔들 없음, {} (sessionId={}): {} 손익률={}%", priceNote, sessionId, coinPair, pnlPct);
            if (executeSessionSell(session, pos, price, "손절 발동(캔들 판정 불가 회차, " + priceNote + ") -- 손익률 " + pnlPct + "%",
                    ExitReason.STOP_LOSS)) {
                telegramService.notifyStopLoss(coinPair, pnlPct.doubleValue(), sessionId);
            }
            return true;
        }
        return false;
    }

    /** 세션 거래 코인의 캔들 — 최신 완료 봉·결측 조건을 어기면 빈 목록(판정 불가). BTC 관문 캔들에는 쓰지 않는다. */
    private List<Candle> freshCandles(String coinPair, String timeframe, List<Candle> candles) {
        return candleFreshnessGuard == null ? candles : candleFreshnessGuard.filter("LIVE", coinPair, timeframe, candles, judgeNow());
    }

    /**
     * LIVE 판단 시각 (총괄 v1.154 §5 B01, 2026-11-12) — 공통 시계({@link EntryClock}), 운영 기본은 시스템 UTC 라 동작 같다.
     * 쓰는 곳은 세 접점뿐: 캔들 조회 상한({@link #loadRecentCandles}), 캔들 최신성 관문({@link #freshCandles}), 신호 매도 최소 보유 시간.
     * DB 감사·주문·체결 시각, 실시간 손절 throttle, 시간 손절·DYNAMIC 은 실제 시각 그대로다.
     */
    private Instant judgeNow() {
        return entryClock != null ? entryClock.now() : Instant.now();
    }

    /**
     * BTC 급락 관문 — BTC 캔들이 없거나 낡으면 판정 불가({@link BtcMarketGuard.Result#unknown}). BTC 세션은 이미 최신성을 거른 자기
     * 캔들을 쓴다(낡았으면 빈 목록 → 판정 불가). 이 엔진은 진행 중 봉까지 넣어 매 틱 판정한다(종전과 같다).
     */
    private BtcMarketGuard.Result btcMarketGate(String coinPair, String timeframe, List<Candle> ownCandles) {
        List<Candle> btc = "KRW-BTC".equals(coinPair) ? ownCandles : fetchRecentCandles("KRW-BTC", timeframe);
        return candleFreshnessGuard == null
                ? CandleFreshnessGuard.btcGate(timeframe, btc, btc, Instant.now())
                : candleFreshnessGuard.btcGate("LIVE", timeframe, btc, btc);
    }

    private List<Candle> fetchRecentCandles(String coinPair, String timeframe) {
        // 틱 스코프가 열려 있으면 같은 (코인, 타임프레임) 은 틱당 1회만 DB를 친다.
        // 스코프 밖(웹소켓 콜백 등)에서는 종전대로 매번 조회한다 — 동작은 같다.
        return TickCandleCache.get(coinPair, timeframe, () -> loadRecentCandles(coinPair, timeframe));
    }

    private List<Candle> loadRecentCandles(String coinPair, String timeframe) {
        Instant to = judgeNow();   // B01 접점 ① 캔들 조회 상한 (v1.154 §5)
        Instant from = to.minus(CANDLE_LOOKBACK * TimeframeUtils.toMinutes(timeframe), ChronoUnit.MINUTES);

        return candleDataRepository.findCandles(coinPair, timeframe, from, to).stream()
                .map(c -> Candle.builder()
                        .time(c.getTime()).open(c.getOpen()).high(c.getHigh())
                        .low(c.getLow()).close(c.getClose()).volume(c.getVolume())
                        .build())
                .toList();
    }

    /**
     * 전략 로그용 지표 스냅샷 JSON. 스키마 변경 없이 기존 {@code indicators_json}(jsonb) 컬럼을
     * 재사용해 운영 테스트 분석에 필요한 컨텍스트(닫힌 캔들 기준 여부, 당시 ADX/ATR, EMA200 통과)를
     * 함께 남긴다.
     */
    private String buildIndicatorsJson(List<Candle> candles, Instant closedCandleTime,
                                       boolean lastCandleClosed, boolean ema200Pass) {
        try {
            BigDecimal adx = IndicatorUtils.adx(candles, 14);
            BigDecimal atr = IndicatorUtils.atr(candles, 14);
            return String.format(java.util.Locale.ROOT,
                    "{\"closedCandleBased\":true,\"lastCandleClosed\":%b,\"closedCandleTime\":\"%s\","
                    + "\"adx14\":%s,\"atr14\":%s,\"ema200Pass\":%b}",
                    lastCandleClosed, closedCandleTime,
                    adx != null ? adx.toPlainString() : "null",
                    atr != null ? atr.toPlainString() : "null",
                    ema200Pass);
        } catch (Exception e) {
            log.debug("지표 스냅샷 JSON 생성 실패 (sessionId 무관): {}", e.getMessage());
            return null;
        }
    }

    // ── Discord ALERT 헬퍼 ─────────────────────────────────────────────────────

    /** 거래소 DOWN → 비상 정지 Discord ALERT 전송 */
    private void sendDiscordEmergencyStopAlert(String reason, List<String> sessionSummaries) {
        if (discordClient == null) return;
        try {
            String sessionList = sessionSummaries.isEmpty() ? "없음"
                    : sessionSummaries.stream().map(s -> "• " + s).collect(Collectors.joining("\n"));
            com.fasterxml.jackson.databind.node.ObjectNode embed = discordClient.embed(
                    "🚨 거래소 통신 오류 — 비상 정지",
                    "Upbit 연결 오류로 모든 세션이 비상 정지되었습니다.\n복구 후 자동 재시작됩니다.",
                    DiscordWebhookClient.COLOR_RED);
            discordClient.addField(embed, "사유", reason, false);
            discordClient.addField(embed, "정지된 세션 (" + sessionSummaries.size() + "개)", sessionList, false);
            discordClient.addField(embed, "시각", KST_FMT.format(Instant.now()) + " KST", true);
            discordClient.sendEmbed("ALERT", embed, "EXCHANGE_DOWN");
        } catch (Exception e) {
            log.warn("Discord 비상정지 알림 전송 실패: {}", e.getMessage());
        }
    }

    /** 거래소 복구 → 세션 재시작 Discord ALERT 전송 */
    private void sendDiscordRecoveryAlert(List<String> restarted, List<String> failed) {
        if (discordClient == null) return;
        try {
            boolean hasFailures = !failed.isEmpty();
            String title = hasFailures ? "⚠️ 거래소 복구 — 일부 세션 재시작 실패" : "✅ 거래소 복구 — 세션 자동 재시작 완료";
            int color = hasFailures ? DiscordWebhookClient.COLOR_YELLOW : DiscordWebhookClient.COLOR_GREEN;
            com.fasterxml.jackson.databind.node.ObjectNode embed = discordClient.embed(title,
                    "Upbit 연결이 복구되어 비상 정지 세션을 재시작했습니다.", color);
            if (!restarted.isEmpty()) {
                discordClient.addField(embed, "✅ 재시작 완료 (" + restarted.size() + "개)",
                        restarted.stream().map(s -> "• " + s).collect(Collectors.joining("\n")), false);
            }
            if (hasFailures) {
                discordClient.addField(embed, "❌ 재시작 실패 (" + failed.size() + "개)",
                        failed.stream().map(s -> "• " + s).collect(Collectors.joining("\n")), false);
            }
            discordClient.addField(embed, "시각", KST_FMT.format(Instant.now()) + " KST", true);
            discordClient.sendEmbed("ALERT", embed, "EXCHANGE_RECOVERED");
        } catch (Exception e) {
            log.warn("Discord 복구 알림 전송 실패: {}", e.getMessage());
        }
    }



    /**
     * REST 시세의 체결 시각 — 응답에 없으면 {@link Instant#EPOCH}(신선하지 않음). 🔴 받은 시각으로 메우지 않는다: 체결이 드문 코인의
     * 낡은 체결가를 다시 받은 것을 신선한 가격으로 인정하게 된다(2026-10-15 리뷰 8회차 후속).
     */
    private static Instant restTradeTime(Map<String, Object> ticker) {
        Instant t = RealtimePriceEvent.tradeTime(ticker);
        return t != null ? t : Instant.EPOCH;
    }
}
>>>>>>> C:\Users\SANGJO~1\AppData\Local\Temp\protection-709-preview-74pr4ikw\patched.tmp
