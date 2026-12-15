package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.dto.AccountResponse;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.util.AopTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;

import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.reset;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;

/**
 * {@link LiveTradingService#reconcilePhantomPositions()} · §15-역 미추적 잔고 감지 결함 3건 회귀 테스트.
 *
 * <p>검증 대상:</p>
 * <ol>
 *   <li>결함 #1: LIVE OPEN 포지션이 0건이어도 DYNAMIC REAL·LIVE REAL 최근 24h 실패/취소 매수가 있으면
 *       조기 반환하지 않고 미추적 잔고를 감지해 {@code notifyLiveEmergency}를 발송한다.</li>
 *   <li>결함 #2: {@code DYN_PAPER} 및 {@code PAPER} 포지션이 실자금 추적량에 섞여 진짜 미추적 잔고를
 *       가리는 거짓 음성을 차단한다.</li>
 *   <li>결함 #3: {@code DYN_PAPER} 및 {@code PAPER}의 실패·취소 매수 주문이 에어드랍/수동 보유 코인에 대한
 *       실거래 비상 경보 오탐을 일으키지 않도록 차단한다.</li>
 *   <li>정상 대조군: DYNAMIC REAL이 OPEN/CLOSING으로 정상 추적 중인 코인과 최근 24h 실자금 실패 주문이
 *       없는 에어드랍(APENFT 등) 코인은 경보를 울리지 않는다.</li>
 * </ol>
 */
@DisplayName("§15-역 미추적 잔고 감지 — 결함 3건 해소 및 모의 격리 검증")
class LiveUntrackedBalancesDetectionTest extends IntegrationTestBase {

    @Autowired
    private LiveTradingService liveTradingService;

    @Autowired
    private LiveTradingSessionRepository liveSessionRepository;

    @Autowired
    private DynamicSessionRepository dynamicSessionRepository;

    @Autowired
    private PositionRepository positionRepository;

    @Autowired
    private OrderRepository orderRepository;

    @MockBean
    private UpbitOrderClient upbitOrderClient;

    @MockBean
    private TelegramNotificationService telegramService;

    @BeforeEach
    void setUp() {
        cleanAll();
        reset(upbitOrderClient, telegramService);
        resetLiveState();
    }

    @AfterEach
    void tearDown() {
        cleanAll();
        resetLiveState();
    }

    private void cleanAll() {
        orderRepository.deleteAll();
        positionRepository.deleteAll();
        liveSessionRepository.deleteAll();
        dynamicSessionRepository.deleteAll();
    }

    private void resetLiveState() {
        LiveTradingService target = AopTestUtils.getUltimateTargetObject(liveTradingService);
        target.resetPhantomAndUntrackedStateForTest();
    }

    private static AccountResponse acc(String currency, String balance, String locked) {
        AccountResponse r = new AccountResponse();
        r.setCurrency(currency);
        r.setBalance(balance == null ? null : new BigDecimal(balance));
        r.setLocked(locked == null ? null : new BigDecimal(locked));
        r.setAvgBuyPrice(BigDecimal.ZERO);
        return r;
    }

    private LiveTradingSessionEntity saveLiveSession(String sessionType, String coinPair) {
        return liveSessionRepository.save(LiveTradingSessionEntity.builder()
                .sessionType(sessionType)
                .strategyType("DAILY_SMA20")
                .coinPair(coinPair)
                .timeframe("H1")
                .initialCapital(new BigDecimal("20200"))
                .availableKrw(new BigDecimal("20200"))
                .totalAssetKrw(new BigDecimal("20200"))
                .investRatio(new BigDecimal("0.9900"))
                .stopLossPct(new BigDecimal("5.00"))
                .maxHoldHours(24)
                .circuitBreakerTripCount(0)
                .status("RUNNING")
                .startedAt(Instant.now().minus(2, ChronoUnit.HOURS))
                .build());
    }

    private DynamicSessionEntity saveDynamicSession(String tradingMode) {
        return dynamicSessionRepository.save(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2")
                .timeframe("H1")
                .initialCapital(new BigDecimal("10000"))
                .tradingMode(tradingMode)
                .availableKrw(new BigDecimal("10000"))
                .totalAssetKrw(new BigDecimal("10000"))
                .investRatio(new BigDecimal("0.8000"))
                .stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING")
                .scanState("SCANNING")
                .maxCandidateSize(30)
                .targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000"))
                .maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60)
                .maxHoldHours(24)
                .circuitBreakerTripCount(0)
                .startedAt(Instant.now().minus(2, ChronoUnit.HOURS))
                .build());
    }

    private PositionEntity savePosition(String sessionKind, Long sessionId, String coinPair,
                                        String status, String size) {
        return positionRepository.save(PositionEntity.builder()
                .sessionKind(sessionKind)
                .sessionId(sessionId)
                .coinPair(coinPair)
                .side("BUY")
                .entryPrice(new BigDecimal("100000"))
                .avgPrice(new BigDecimal("100000"))
                .size(new BigDecimal(size))
                .investedKrw(new BigDecimal("10000"))
                .status(status)
                .openedAt(Instant.now().minus(2, ChronoUnit.HOURS))
                .build());
    }

    private OrderEntity saveBuyOrder(String sessionKind, Long sessionId, String coinPair,
                                     String state, Instant createdAt) {
        return orderRepository.save(OrderEntity.builder()
                .sessionKind(sessionKind)
                .sessionId(sessionId)
                .coinPair(coinPair)
                .side("BUY")
                .orderType("MARKET")
                .quantity(new BigDecimal("10000"))
                .state(state)
                .createdAt(createdAt)
                .build());
    }

    @Test
    @DisplayName("1. 결함 #1 해소: LIVE 오픈 포지션 0건 + DYNAMIC REAL FAILED 매수 시 3회 연속 감지로 비상 알림 1회 발송 및 쿨다운")
    void detectsUntrackedDynamicRealBalanceEvenWhenLiveHasNoOpenPositions() {
        DynamicSessionEntity dynReal = saveDynamicSession("REAL");
        OrderEntity failedBuy = saveBuyOrder(
                "DYNAMIC", dynReal.getId(), "KRW-ETH", "FAILED",
                Instant.now().minus(30, ChronoUnit.MINUTES));

        doReturn(List.of(
                acc("KRW", "55376.47", "0"),
                acc("ETH", "0.05", "0")
        )).when(upbitOrderClient).getAccounts();

        // 1~2회차: 연속 확인 누적 중 — 아직 알림 미발송
        liveTradingService.reconcilePhantomPositions();
        liveTradingService.reconcilePhantomPositions();
        verify(telegramService, never()).notifyLiveEmergency(anyString());

        // 3회차: 확정 — LIVE_EMERGENCY 정확히 1회 발송, 일반 알림(CUSTOM) 0회
        liveTradingService.reconcilePhantomPositions();
        verify(telegramService, times(1)).notifyLiveEmergency(contains("ETH"));
        verify(telegramService, times(1)).notifyLiveEmergency(contains("주문 " + failedBuy.getId()));
        verify(telegramService, never()).sendCustomNotification(anyString());

        // 4회차: 6시간 쿨다운으로 추가 발송 억제
        liveTradingService.reconcilePhantomPositions();
        verify(telegramService, times(1)).notifyLiveEmergency(anyString());
    }

    @Test
    @DisplayName("2. 결함 #1 추가: LIVE 오픈 포지션 0건 + LIVE REAL CANCELLED 매수(체결 오기록)도 3회 감지로 경보 발송")
    void detectsUntrackedLiveRealBalanceAfterCancelledBuyWhenNoOpenPositions() {
        LiveTradingSessionEntity liveReal = saveLiveSession("REAL", "KRW-BTC");
        saveBuyOrder("LIVE", liveReal.getId(), "KRW-BTC", "CANCELLED",
                Instant.now().minus(10, ChronoUnit.MINUTES));

        doReturn(List.of(acc("BTC", "0.0002", "0"))).when(upbitOrderClient).getAccounts();

        for (int i = 0; i < 3; i++) {
            liveTradingService.reconcilePhantomPositions();
        }

        verify(telegramService, times(1)).notifyLiveEmergency(contains("BTC"));
        verify(telegramService, never()).sendCustomNotification(anyString());
    }

    @Test
    @DisplayName("3. 결함 #2 해소: DYN_PAPER 오픈 포지션이 같은 코인을 보유해도 실자금 추적량에 섞이지 않는다")
    void excludesDynPaperPositionFromTrackedBalanceSoRealUntrackedIsNotMasked() {
        DynamicSessionEntity dynReal = saveDynamicSession("REAL");
        DynamicSessionEntity dynPaper = saveDynamicSession("PAPER");

        // DYN_PAPER가 거래소 보유량(0.05)보다 큰 0.20개를 모의 보유 중
        savePosition("DYN_PAPER", dynPaper.getId(), "KRW-ETH", "OPEN", "0.20");
        // 실자금 DYNAMIC REAL에 최근 24h FAILED 매수 존재
        saveBuyOrder("DYNAMIC", dynReal.getId(), "KRW-ETH", "FAILED",
                Instant.now().minus(20, ChronoUnit.MINUTES));

        doReturn(List.of(acc("ETH", "0.05", "0"))).when(upbitOrderClient).getAccounts();

        for (int i = 0; i < 3; i++) {
            liveTradingService.reconcilePhantomPositions();
        }

        // DYN_PAPER 수량이 배제되었으므로 미추적 0.05개로 정상 감지·경보
        verify(telegramService, times(1)).notifyLiveEmergency(contains("ETH"));
    }

    @Test
    @DisplayName("4. 결함 #3 해소: DYN_PAPER의 FAILED/CANCELLED 매수 주문은 수동 보유·에어드랍 코인에 오경보를 유발하지 않는다")
    void excludesDynPaperFailedBuyOrdersFromCulpritCheck() {
        DynamicSessionEntity dynPaper = saveDynamicSession("PAPER");
        saveBuyOrder("DYN_PAPER", dynPaper.getId(), "KRW-XRP", "FAILED",
                Instant.now().minus(15, ChronoUnit.MINUTES));

        doReturn(List.of(acc("XRP", "50.0", "0"))).when(upbitOrderClient).getAccounts();

        // Case A: LIVE 오픈 포지션 없음 → 실자금 실패 매수도 없으므로 거래소 조회 0회 · 알림 0회
        for (int i = 0; i < 3; i++) {
            liveTradingService.reconcilePhantomPositions();
        }
        verify(upbitOrderClient, never()).getAccounts();
        verify(telegramService, never()).notifyLiveEmergency(anyString());

        // Case B: LIVE 오픈 포지션이 있어 getAccounts()가 도는 상황에서도 DYN_PAPER 주문은 culprit 배제 → 알림 0회
        LiveTradingSessionEntity liveReal = saveLiveSession("REAL", "KRW-BTC");
        savePosition("LIVE", liveReal.getId(), "KRW-BTC", "OPEN", "0.001");
        doReturn(List.of(
                acc("BTC", "0.001", "0"),
                acc("XRP", "50.0", "0")
        )).when(upbitOrderClient).getAccounts();

        for (int i = 0; i < 3; i++) {
            liveTradingService.reconcilePhantomPositions();
        }
        verify(telegramService, never()).notifyLiveEmergency(anyString());
    }

    @Test
    @DisplayName("5. 정상 대조군: DYNAMIC REAL이 OPEN/CLOSING으로 정상 추적 중인 코인과 에어드랍(APENFT)은 무경보")
    void doesNotAlertForTrackedDynamicRealPositionsOrAirdropWithoutFailedBuy() {
        DynamicSessionEntity dynReal = saveDynamicSession("REAL");
        // 직전 실패 매수가 있었더라도 현재 DYNAMIC REAL이 OPEN(SOL)·CLOSING(ADA)으로 정상 추적 중
        savePosition("DYNAMIC", dynReal.getId(), "KRW-SOL", "OPEN", "1.0");
        savePosition("DYNAMIC", dynReal.getId(), "KRW-ADA", "CLOSING", "100.0");
        saveBuyOrder("DYNAMIC", dynReal.getId(), "KRW-SOL", "FAILED",
                Instant.now().minus(1, ChronoUnit.HOURS));
        saveBuyOrder("DYNAMIC", dynReal.getId(), "KRW-ADA", "CANCELLED",
                Instant.now().minus(1, ChronoUnit.HOURS));

        doReturn(List.of(
                acc("KRW", "55376.47", "0"),
                acc("SOL", "1.05", "0"),       // 105% <= 110% 허용 오차 안
                acc("ADA", "0", "100.0"),      // CLOSING locked 수량 일치
                acc("APENFT", "3070.99808821", "0") // 에어드랍 — 최근 24h 실자금 실패 주문 없음
        )).when(upbitOrderClient).getAccounts();

        for (int i = 0; i < 3; i++) {
            liveTradingService.reconcilePhantomPositions();
        }

        verify(telegramService, never()).notifyLiveEmergency(anyString());
        verify(telegramService, never()).sendCustomNotification(anyString());
    }

    @Test
    @DisplayName("6. 24시간 초과 오래된 실패 주문과 LIVE PAPER 세션 포지션·주문은 배제된다")
    void excludesExpiredFailedBuysAndLivePaperSessions() {
        LiveTradingSessionEntity liveReal = saveLiveSession("REAL", "KRW-DOGE");
        LiveTradingSessionEntity livePaper = saveLiveSession("PAPER", "KRW-LINK");

        // 25시간 전 FAILED 주문 (24h 윈도우 밖)
        saveBuyOrder("LIVE", liveReal.getId(), "KRW-DOGE", "FAILED",
                Instant.now().minus(25, ChronoUnit.HOURS));
        // LIVE PAPER 세션의 최근 FAILED 주문
        saveBuyOrder("LIVE", livePaper.getId(), "KRW-LINK", "FAILED",
                Instant.now().minus(10, ChronoUnit.MINUTES));

        doReturn(List.of(
                acc("DOGE", "100", "0"),
                acc("LINK", "1", "0")
        )).when(upbitOrderClient).getAccounts();

        for (int i = 0; i < 3; i++) {
            liveTradingService.reconcilePhantomPositions();
        }

        verify(upbitOrderClient, never()).getAccounts();
        verify(telegramService, never()).notifyLiveEmergency(anyString());

        // LIVE PAPER 포지션이 실자금 LINK 미추적을 가리지 않는지도 확인
        savePosition("LIVE", livePaper.getId(), "KRW-LINK", "OPEN", "5.0");
        saveBuyOrder("LIVE", liveReal.getId(), "KRW-LINK", "FAILED",
                Instant.now().minus(5, ChronoUnit.MINUTES));

        for (int i = 0; i < 3; i++) {
            liveTradingService.reconcilePhantomPositions();
        }

        verify(telegramService, times(1)).notifyLiveEmergency(contains("LINK"));
    }

    @Test
    @DisplayName("7. 대상 0건 시 거래소 호출 생략 및 거래소 null·예외 응답 안전 방어")
    void skipsExchangeCallWhenIdleAndHandlesNullOrExceptionSafely() {
        // LIVE 오픈 0건 + 최근 24h 실자금 실패 매수 0건 → getAccounts() 0회
        liveTradingService.reconcilePhantomPositions();
        verify(upbitOrderClient, never()).getAccounts();

        // 실자금 실패 매수 생성 후 거래소 null 응답·예외 응답 모두 예외 전파 없이 건너뜀
        DynamicSessionEntity dynReal = saveDynamicSession("REAL");
        saveBuyOrder("DYNAMIC", dynReal.getId(), "KRW-ETH", "FAILED",
                Instant.now().minus(10, ChronoUnit.MINUTES));

        doReturn(null).when(upbitOrderClient).getAccounts();
        liveTradingService.reconcilePhantomPositions();

        doThrow(new RuntimeException("계좌 조회 실패")).when(upbitOrderClient).getAccounts();
        liveTradingService.reconcilePhantomPositions();

        verify(telegramService, never()).notifyLiveEmergency(anyString());
    }
}
