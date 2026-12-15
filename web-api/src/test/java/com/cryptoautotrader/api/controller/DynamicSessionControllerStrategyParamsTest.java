package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.service.DynamicTradingService;
import com.cryptoautotrader.api.service.SessionOrderPages;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * 동적 멀티코인 세션 목록·상세 API 응답에 {@code strategyParams}가 안전하게 포함되는지 검증한다.
 */
class DynamicSessionControllerStrategyParamsTest {

    private DynamicTradingService dynamicTradingService;
    private PositionRepository positionRepository;
    private DynamicSessionController controller;

    @BeforeEach
    void setUp() {
        dynamicTradingService = mock(DynamicTradingService.class);
        positionRepository = mock(PositionRepository.class);
        controller = new DynamicSessionController(
                dynamicTradingService,
                positionRepository,
                mock(OrderRepository.class),
                mock(SessionOrderPages.class)
        );
    }

    private DynamicSessionEntity sampleSession(Long id, Map<String, Object> strategyParams) {
        return DynamicSessionEntity.builder()
                .id(id)
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2")
                .timeframe("H1")
                .status("RUNNING")
                .tradingMode("REAL")
                .scanState("SCANNING")
                .initialCapital(new BigDecimal("100000"))
                .availableKrw(new BigDecimal("100000"))
                .totalAssetKrw(new BigDecimal("100000"))
                .investRatio(new BigDecimal("0.8000"))
                .stopLossPct(new BigDecimal("5.00"))
                .maxCandidateSize(30)
                .targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000"))
                .maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60)
                .strategyParams(strategyParams)
                .build();
    }

    @Test
    @DisplayName("목록 응답은 strategyParams(설정값 및 null)를 누락 없이 포함한다")
    void listExposesStrategyParamsAndHandlesNull() {
        Map<String, Object> params = Map.of(
                "entryFilter.blockBtcBearMacro", true,
                "entryFilter.minCoinRet24hPct", 3.0,
                "volTarget.targetDailyVolPct", 2.5
        );
        when(dynamicTradingService.listSessions()).thenReturn(List.of(
                sampleSession(95L, params),
                sampleSession(96L, null)
        ));

        ApiResponse<List<Map<String, Object>>> response = controller.list();

        assertThat(response.isSuccess()).isTrue();
        assertThat(response.getData()).hasSize(2);
        assertThat(response.getData().get(0)).containsEntry("strategyParams", params);
        assertThat(response.getData().get(1)).containsKey("strategyParams");
        assertThat(response.getData().get(1).get("strategyParams")).isNull();
    }

    @Test
    @DisplayName("상세 응답은 strategyParams를 그대로 노출한다")
    void getDetailExposesStrategyParams() {
        Map<String, Object> params = Map.of("volTarget.targetDailyVolPct", 3.0, "volTarget.minScale", 0.25);
        DynamicSessionEntity session = sampleSession(95L, params);
        when(dynamicTradingService.getSession(95L)).thenReturn(session);
        when(positionRepository.findBySessionKindAndSessionIdOrderByOpenedAtDesc("DYNAMIC", 95L))
                .thenReturn(List.of());

        ApiResponse<Map<String, Object>> response = controller.get(95L);

        assertThat(response.isSuccess()).isTrue();
        assertThat(response.getData()).containsEntry("id", 95L);
        assertThat(response.getData()).containsEntry("strategyParams", params);
    }
}
