package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.DynamicSessionRequest;
import com.cryptoautotrader.api.dto.LiveTradingStartRequest;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.RiskConfigRepository;
import com.cryptoautotrader.api.repository.TradeLogRepository;
import com.cryptoautotrader.api.service.StrategyLiveStatusRegistry.LiveReadiness;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.selector.SelectorTrendOrCashStrategy;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD14 Gate 2 {@code SELECTOR_TREND_OR_CASH} — PAPER 전용 격리·실자금 생성 원천 차단 통합 회귀 테스트.
 *
 * <p>설계서 §2.6·§5 Gate 2 계약({@code readiness=BLOCKED}, {@code H4} 전용,
 * {@code allowExperimentalLive=true} 로도 LIVE/DYNAMIC REAL 생성 우회 불가)을 고정한다.</p>
 */
class Fd14SelectorPaperIsolationTest extends IntegrationTestBase {

    private static final String NAME = SelectorTrendOrCashStrategy.NAME;

    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private LiveTradingSessionRepository liveSessionRepository;
    @Autowired private DynamicSessionRepository dynamicSessionRepository;
    @Autowired private PositionRepository positionRepository;
    @Autowired private OrderRepository orderRepository;
    @Autowired private RiskConfigRepository riskConfigRepository;
    @Autowired private StrategyLiveStatusRegistry statusRegistry;

    @MockBean private TradeLogRepository tradeLogRepository;

    @BeforeEach
    void setUp() {
        when(tradeLogRepository.sumRealizedPnlSince(any())).thenReturn(BigDecimal.ZERO);
        when(tradeLogRepository.sumRealizedLossSince(any())).thenReturn(BigDecimal.ZERO);
        cleanup();
    }

    @AfterEach
    void tearDown() {
        cleanup();
    }

    private void cleanup() {
        orderRepository.deleteAll();
        positionRepository.deleteAll();
        dynamicSessionRepository.deleteAll();
        liveSessionRepository.deleteAll();
        riskConfigRepository.deleteAll();
        riskConfigRepository.save(com.cryptoautotrader.api.entity.RiskConfigEntity.builder().build());
    }

    @Test
    @DisplayName("(1) StrategyCatalog·StrategyLiveStatusRegistry 가 SELECTOR_TREND_OR_CASH 를 BLOCKED·H4 전용으로 고정한다")
    void catalogAndReadinessBlockRealMoney() {
        StrategyCatalog.Entry entry = StrategyCatalog.find(NAME).orElseThrow();
        assertThat(entry.visibility()).isEqualTo(StrategyCatalog.Visibility.TRADABLE);
        assertThat(entry.implemented()).isTrue();
        assertThat(entry.readiness()).isEqualTo(LiveReadiness.BLOCKED);
        assertThat(entry.allowedTimeframes()).containsExactly("H4");
        assertThat(entry.recommendedCoins()).containsExactly("BTC", "ETH", "SOL", "XRP");

        assertThat(statusRegistry.isBlocked(NAME)).isTrue();
        assertThat(statusRegistry.isExperimental(NAME))
                .as("BLOCKED 이므로 allowExperimentalLive=true 우회 대상이 아니다")
                .isFalse();
        assertThat(StrategyRegistry.get(NAME)).isInstanceOf(SelectorTrendOrCashStrategy.class);
    }

    @Test
    @DisplayName("(2) StrategyEnablementGate 는 SELECTOR_TREND_OR_CASH 의 H1/M15 를 거부하고 H4 만 허용한다")
    void timeframeGateAllowsH4Only() {
        assertThatThrownBy(() -> StrategyEnablementGate.assertAllowedTimeframe(NAME, "H1"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> StrategyEnablementGate.assertAllowedTimeframe(NAME, "M15"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatCode(() -> StrategyEnablementGate.assertAllowedTimeframe(NAME, "H4"))
                .doesNotThrowAnyException();
    }

    @Test
    @DisplayName("(3) LIVE·DYNAMIC(REAL) 신규 생성은 allowExperimentalLive=true 여도 100% 차단되고 DB 행 0건")
    void liveAndDynamicRealCreationStrictlyBlocked() {
        LiveTradingStartRequest live = new LiveTradingStartRequest();
        live.setStrategyType(NAME);
        live.setCoinPair("KRW-BTC");
        live.setTimeframe("H4");
        live.setInitialCapital(new BigDecimal("10000"));
        live.setAllowExperimentalLive(true);
        assertThatThrownBy(() -> liveTradingService.createSession(live))
                .hasMessageContaining(NAME);
        assertThat(liveSessionRepository.count()).isZero();

        DynamicSessionRequest dyn = new DynamicSessionRequest();
        dyn.setStrategyType(NAME);
        dyn.setTimeframe("H4");
        dyn.setInitialCapital(new BigDecimal("10000"));
        dyn.setTradingMode("REAL");
        dyn.setAllowExperimentalLive(true);
        assertThatThrownBy(() -> dynamicTradingService.createSession(dyn))
                .hasMessageContaining(NAME);
        assertThat(dynamicSessionRepository.count()).isZero();
    }

    @Test
    @DisplayName("(4) GET /api/v1/strategies 응답에 SELECTOR_TREND_OR_CASH 가 BLOCKED·H4 전용으로 노출된다")
    void strategyApiExposesBlockedPrototypeMetadata() throws Exception {
        String body = mockMvc.perform(get("/api/v1/strategies"))
                .andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
        JsonNode data = objectMapper.readTree(body).get("data");
        JsonNode found = null;
        for (JsonNode n : data) {
            if (NAME.equals(n.get("name").asText())) {
                found = n;
                break;
            }
        }
        assertThat(found).isNotNull();
        assertThat(found.get("implemented").asBoolean()).isTrue();
        assertThat(found.get("tradable").asBoolean()).isTrue();
        assertThat(found.get("visibility").asText()).isEqualTo("TRADABLE");
        assertThat(found.get("liveReadiness").asText()).isEqualTo("BLOCKED");
    }
}
