package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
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
 * 실자금({@code REAL}) 동적 세션 비상 정지 동작을 검증한다.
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
        lenient().when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of());
    }

    private DynamicSessionEntity session(Long id, String tradingMode, String status) {
        DynamicSessionEntity s = new DynamicSessionEntity();
        s.setId(id);
        s.setTradingMode(tradingMode);
        s.setStatus(status);
        s.setStrategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2");
        s.setTimeframe("H1");
        s.setInitialCapital(new BigDecimal("10000"));
        s.setAvailableKrw(new BigDecimal("10000"));
        return s;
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
        when(balanceUpdater.apply(eq(95L), any())).thenAnswer(inv -> {
            @SuppressWarnings("unchecked")
            Consumer<DynamicSessionEntity> mutator = inv.getArgument(1);
            mutator.accept(realSession);
            return realSession;
        });

        service.onExchangeDown(new ExchangeDownEvent(this, "Upbit API 연속 3회 연결 실패"));

        assertThat(realSession.getStatus()).isEqualTo("EMERGENCY_STOPPED");
        assertThat(realSession.getStoppedAt()).isNotNull();
        assertThat(paperSession.getStatus()).isEqualTo("RUNNING");
        verify(balanceUpdater, never()).apply(eq(96L), any());
        verify(telegramService).sendCustomNotification(contains("#95"));
    }

    @Test
    @DisplayName("거래소 DOWN으로 청산 경로가 예외를 던져도 세션 상태는 반드시 EMERGENCY_STOPPED로 전환된다")
    void onExchangeDown_stillTransitionsToEmergencyStopped_whenExchangeApiFails() {
        DynamicSessionEntity realSession = session(95L, "REAL", "RUNNING");

        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(realSession));
        when(dynamicSessionRepo.findById(95L)).thenReturn(Optional.of(realSession));
        when(positionRepository.findBySessionKindAndSessionIdAndStatus(any(), eq(95L), eq("OPEN")))
                .thenThrow(new RuntimeException("Upbit API down"));
        when(balanceUpdater.apply(eq(95L), any())).thenAnswer(inv -> {
            @SuppressWarnings("unchecked")
            Consumer<DynamicSessionEntity> mutator = inv.getArgument(1);
            mutator.accept(realSession);
            return realSession;
        });

        service.onExchangeDown(new ExchangeDownEvent(this, "Upbit API down"));

        assertThat(realSession.getStatus()).isEqualTo("EMERGENCY_STOPPED");
        assertThat(realSession.getStoppedAt()).isNotNull();
        verify(telegramService).sendCustomNotification(contains("#95"));
    }

    @Test
    @DisplayName("실행 중인 REAL 동적 세션이 없으면 비상 정지 및 알림을 수행하지 않는다")
    void onExchangeDown_doesNothing_whenNoRunningRealSessions() {
        DynamicSessionEntity paperSession = session(96L, "PAPER", "RUNNING");
        when(dynamicSessionRepo.findByStatus("RUNNING")).thenReturn(List.of(paperSession));

        service.onExchangeDown(new ExchangeDownEvent(this, "Upbit API down"));

        verify(balanceUpdater, never()).apply(anyLong(), any());
        verify(telegramService, never()).sendCustomNotification(any());
    }
}
