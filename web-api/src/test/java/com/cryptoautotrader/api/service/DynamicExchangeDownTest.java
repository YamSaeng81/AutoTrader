package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.PositionCleanupEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.core.annotation.Order;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;
import java.util.function.Consumer;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 거래소 연결 끊김({@link ExchangeDownEvent}) 시 {@link DynamicTradingService}의
 * 실자금({@code REAL}) 동적 세션 비상 정지 및 정리 대기 등록 안전망을 검증한다.
 */
@ExtendWith(MockitoExtension.class)
class DynamicExchangeDownTest {

    @Mock private DynamicSessionRepository dynamicSessionRepo;
    @Mock private PositionRepository positionRepository;
    @Mock private OrderRepository orderRepository;
    @Mock private WatchlistFilterService watchlistFilterService;
    @Mock private SharedUniverseService sharedUniverseService;
    @Mock private OrderExecutionEngine orderExecutionEngine;
    @Mock private TelegramNotificationService telegramService;
    @Mock private RulesetRegistry rulesetRegistry;
    @Mock private DynamicSessionBalanceUpdater balanceUpdater;
    @Mock private PositionStateTransition positionStateTransition;
    @Mock private StrategyLogRepository strategyLogRepository;
    @Mock private WsSubscriptionManager wsSubscriptionManager;
    @Mock private StrategyLiveStatusRegistry strategyLiveStatusRegistry;
    @Mock private StrategyEnablementGate strategyEnablementGate;
    @Mock private RiskManagementService riskManagementService;
    @Mock private WalkForwardValidationGate walkForwardValidationGate;
    @Mock private ApplicationEventPublisher eventPublisher;
    @Mock private MarketDataSyncService marketDataSyncService;
    @Mock private PositionCleanupRegistrar positionCleanupRegistrar;

    private DynamicTradingService service;

    @BeforeEach
    void setUp() {
        service = new DynamicTradingService(
                dynamicSessionRepo,
                positionRepository,
                orderRepository,
                watchlistFilterService,
                sharedUniverseService,
                orderExecutionEngine,
                telegramService,
                rulesetRegistry,
                new ObjectMapper(),
                balanceUpdater,
                positionStateTransition,
                strategyLogRepository,
                wsSubscriptionManager,
                strategyLiveStatusRegistry,
                strategyEnablementGate,
                riskManagementService,
                walkForwardValidationGate,
                eventPublisher,
                marketDataSyncService
        );
        ReflectionTestUtils.setField(service, "positionCleanupRegistrar", positionCleanupRegistrar);
        lenient().when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of());
    }

    private DynamicSessionEntity session(Long id, String tradingMode, String status) {
        DynamicSessionEntity s = new DynamicSessionEntity();
        ReflectionTestUtils.setField(s, "id", id);
        s.setTradingMode(tradingMode);
        s.setStatus(status);
        s.setStrategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2");
        s.setTimeframe("H1");
        s.setInitialCapital(new BigDecimal("10000"));
        s.setAvailableKrw(new BigDecimal("10000"));
        return s;
    }

    private PositionEntity openPosition(Long posId, Long sessionId, String coinPair) {
        PositionEntity p = new PositionEntity();
        ReflectionTestUtils.setField(p, "id", posId);
        p.setSessionId(sessionId);
        p.setSessionKind("DYNAMIC");
        p.setCoinPair(coinPair);
        p.setStatus("OPEN");
        p.setSize(new BigDecimal("0.01"));
        p.setAvgPrice(new BigDecimal("100000"));
        return p;
    }

    @Test
    @DisplayName("EXCHANGE_DOWN 시 RUNNING REAL 동적 세션만 EMERGENCY_STOPPED로 전환하고 PAPER는 제외한다")
    void onExchangeDown_stopsRunningRealSessionsOnly_andSkipsPaper() {
        DynamicSessionEntity realSession = session(95L, "REAL", "RUNNING");
        DynamicSessionEntity paperSession = session(96L, "PAPER", "RUNNING");

        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(realSession, paperSession));
        when(dynamicSessionRepo.findById(95L)).thenReturn(Optional.of(realSession));
        when(positionRepository.findBySessionKindAndSessionIdAndStatus(any(), eq(95L), eq("OPEN")))
                .thenReturn(List.of());
        when(positionRepository.findBySessionKindAndSessionIdAndStatusIn(any(), eq(95L), eq(List.of("OPEN", "CLOSING"))))
                .thenReturn(List.of());
        when(balanceUpdater.apply(eq(95L), any())).thenAnswer(inv -> {
            @SuppressWarnings("unchecked")
            Consumer<DynamicSessionEntity> mutator = inv.getArgument(1);
            mutator.accept(realSession);
            return realSession;
        });

        service.onExchangeDown(new ExchangeDownEvent(this, "Upbit 시세 API(market/all) 연속 3회 무응답"));

        assertThat(realSession.getStatus()).isEqualTo("EMERGENCY_STOPPED");
        assertThat(realSession.getStoppedAt()).isNotNull();
        assertThat(paperSession.getStatus()).isEqualTo("RUNNING");
        verify(balanceUpdater, never()).apply(eq(96L), any());
        verify(telegramService).notifyDynamicEmergency(contains("#95"));
    }

    @Test
    @DisplayName("청산 경로가 예외를 던져도 안전망이 잔존 포지션을 정리 대기에 등록한 뒤 EMERGENCY_STOPPED로 전환한다")
    void onExchangeDown_registersCleanupAndStops_whenCloseFailsButFallbackSucceeds() {
        DynamicSessionEntity realSession = session(95L, "REAL", "RUNNING");
        PositionEntity remaining = openPosition(501L, 95L, "KRW-ETH");

        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(realSession));
        when(dynamicSessionRepo.findById(95L)).thenReturn(Optional.of(realSession));
        when(positionRepository.findBySessionKindAndSessionIdAndStatus(any(), eq(95L), eq("OPEN")))
                .thenThrow(new RuntimeException("Upbit API down"));
        when(positionRepository.findBySessionKindAndSessionIdAndStatusIn(any(), eq(95L), eq(List.of("OPEN", "CLOSING"))))
                .thenReturn(List.of(remaining));
        when(balanceUpdater.apply(eq(95L), any())).thenAnswer(inv -> {
            @SuppressWarnings("unchecked")
            Consumer<DynamicSessionEntity> mutator = inv.getArgument(1);
            mutator.accept(realSession);
            return realSession;
        });

        service.onExchangeDown(new ExchangeDownEvent(this, "Upbit API down"));

        verify(positionCleanupRegistrar).register(
                501L, "DYNAMIC", 95L, PositionCleanupEntity.REASON_STOPPED_OPEN);
        assertThat(realSession.getStatus()).isEqualTo("EMERGENCY_STOPPED");
        assertThat(realSession.getStoppedAt()).isNotNull();
        verify(telegramService).notifyDynamicEmergency(contains("#95"));
    }

    @Test
    @DisplayName("청산 경로와 정리 대기 등록 안전망이 모두 실패하면 고아 포지션 방지를 위해 RUNNING을 유지하고 실패를 알린다")
    void onExchangeDown_keepsRunningAndReportsFailure_whenCleanupFallbackAlsoFails() {
        DynamicSessionEntity realSession = session(95L, "REAL", "RUNNING");

        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(realSession));
        when(dynamicSessionRepo.findById(95L)).thenReturn(Optional.of(realSession));
        when(positionRepository.findBySessionKindAndSessionIdAndStatus(any(), eq(95L), eq("OPEN")))
                .thenThrow(new RuntimeException("DB connection lost"));
        when(positionRepository.findBySessionKindAndSessionIdAndStatusIn(any(), eq(95L), eq(List.of("OPEN", "CLOSING"))))
                .thenThrow(new RuntimeException("DB connection still lost"));

        service.onExchangeDown(new ExchangeDownEvent(this, "Upbit API down"));

        assertThat(realSession.getStatus()).isEqualTo("RUNNING");
        verify(balanceUpdater, never()).apply(eq(95L), any());
        verify(telegramService).notifyDynamicEmergency(contains("실패(수동 확인 필요)"));
    }

    @Test
    @DisplayName("실행 중인 REAL 동적 세션이 없으면 비상 정지 및 알림을 수행하지 않는다")
    void onExchangeDown_doesNothing_whenNoRunningRealSessions() {
        DynamicSessionEntity paperSession = session(96L, "PAPER", "RUNNING");
        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(paperSession));

        service.onExchangeDown(new ExchangeDownEvent(this, "Upbit API down"));

        verify(balanceUpdater, never()).apply(anyLong(), any());
        verify(telegramService, never()).notifyDynamicEmergency(any());
    }

    @Test
    @DisplayName("EXCHANGE_DOWN 리스너는 LIVE가 DYNAMIC보다 먼저 실행되도록 @Order가 지정되어 있다")
    void onExchangeDown_orderEnsuresLiveRunsBeforeDynamic() throws NoSuchMethodException {
        Order liveOrder = LiveTradingService.class
                .getMethod("onExchangeDown", ExchangeDownEvent.class)
                .getAnnotation(Order.class);
        Order dynamicOrder = DynamicTradingService.class
                .getMethod("onExchangeDown", ExchangeDownEvent.class)
                .getAnnotation(Order.class);

        assertThat(liveOrder).isNotNull();
        assertThat(dynamicOrder).isNotNull();
        assertThat(liveOrder.value()).isLessThan(dynamicOrder.value());
    }
    @Test
    void flatRealAndPaperStayRunningAndPaperDoesNotQueryExposure() {
        ExchangeExposureService exposure = org.mockito.Mockito.mock(ExchangeExposureService.class);
        ReflectionTestUtils.setField(service, "exchangeExposureService", exposure);
        DynamicSessionEntity real = session(95L, "REAL", "RUNNING");
        DynamicSessionEntity paper = session(96L, "PAPER", "RUNNING");
        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(real, paper));
        service.onExchangeDown(new ExchangeDownEvent(this, "시세 API 무응답"));
        assertThat(real.getStatus()).isEqualTo("RUNNING");
        assertThat(paper.getStatus()).isEqualTo("RUNNING");
        verify(exposure).hasExposure("DYNAMIC", 95L);
        verify(exposure, never()).hasExposure("DYNAMIC", 96L);
        verify(balanceUpdater, never()).apply(anyLong(), any());
    }

    @Test
    void paperBuyDoesNotConsultOutageHold() {
        ExchangeOutageEntryHold hold = org.mockito.Mockito.spy(new ExchangeOutageEntryHold());
        hold.hold();
        ReflectionTestUtils.setField(service, "exchangeOutageEntryHold", hold);
        DynamicSessionEntity paper = session(96L, "PAPER", "RUNNING");
        paper.setAvailableKrw(new BigDecimal("1000"));
        paper.setInvestRatio(new BigDecimal("0.8"));
        var candle = com.cryptoautotrader.strategy.Candle.builder().close(new BigDecimal("100000")).build();
        String result = service.executeBuy(paper, "KRW-BTC", List.of(candle), null, BigDecimal.ONE, null);
        assertThat(result).contains("최소");
        verify(hold, never()).preCheckBlockReason();
        verify(hold, never()).checkForEntry();
    }

    @Test
    void realBuyConsultsOutageHoldAfterExistingRiskAndFd01() {
        ExchangeOutageEntryHold hold = new ExchangeOutageEntryHold(); hold.hold();
        ReflectionTestUtils.setField(service, "exchangeOutageEntryHold", hold);
        EntryPauseService fd01 = org.mockito.Mockito.mock(EntryPauseService.class);
        ReflectionTestUtils.setField(service, "entryPauseService", fd01);
        DynamicSessionEntity real = session(95L, "REAL", "RUNNING");
        when(riskManagementService.checkRealLossGuard()).thenReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve());
        var candle = com.cryptoautotrader.strategy.Candle.builder().close(new BigDecimal("100000")).build();
        assertThat(service.executeBuy(real, "KRW-BTC", List.of(candle), null, BigDecimal.ONE, null)).contains("시세 API");
    }

    @Test
    void realSessionWithOnlyPendingOrderStops() {
        DynamicSessionEntity real = session(95L, "REAL", "RUNNING");
        ReflectionTestUtils.setField(service, "exchangeExposureService", new ExchangeExposureService(positionRepository, orderRepository));
        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(real));
        when(dynamicSessionRepo.findById(95L)).thenReturn(Optional.of(real));
        var pending = new com.cryptoautotrader.api.entity.OrderEntity(); pending.setState("SUBMITTED");
        when(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", 95L)).thenReturn(List.of(pending));
        when(balanceUpdater.apply(eq(95L), any())).thenAnswer(inv -> {
            Consumer<DynamicSessionEntity> mutation = inv.getArgument(1); mutation.accept(real); return real;
        });
        service.onExchangeDown(new ExchangeDownEvent(this, "시세 API 무응답"));
        assertThat(real.getStatus()).isEqualTo("EMERGENCY_STOPPED");
    }

}
