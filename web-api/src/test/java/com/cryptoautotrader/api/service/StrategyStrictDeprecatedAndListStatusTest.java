package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.DynamicSessionRequest;
import com.cryptoautotrader.api.dto.LiveTradingStartRequest;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.exception.SessionStateException;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.RiskConfigRepository;
import com.cryptoautotrader.api.repository.TradeLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 후순위 (review-claude-overnight-20261202) — COMPOSITE_MTF_BTC_STRICT 실자금 신규 생성 거절과 목록 상태 메타데이터.
 *
 * <ul>
 *   <li>STRICT: 준비도 DEPRECATED → LIVE·DYNAMIC(REAL) 신규 생성 거절. DYNAMIC PAPER 생성·기존 세션 조회는 그대로.</li>
 *   <li>DAILY_SMA20: 구현됨(implemented=true)이지만 목록 상태 LIMITED_TEST — 일반 생성 화면(status==='AVAILABLE')에 나오지 않는다.</li>
 *   <li>TEST_TIMED: implemented=true, 목록 상태 TEST_TOOL — 수익 전략과 구분.</li>
 * </ul>
 */
class StrategyStrictDeprecatedAndListStatusTest extends IntegrationTestBase {

    private static final String STRICT = "COMPOSITE_MTF_BTC_STRICT";

    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicSessionRepository dynamicSessionRepository;
    @Autowired private LiveTradingSessionRepository liveSessionRepository;
    @Autowired private PositionRepository positionRepository;
    @Autowired private OrderRepository orderRepository;
    @Autowired private RiskConfigRepository riskConfigRepository;
    @Autowired private StrategyLiveStatusRegistry registry;

    @MockBean private TradeLogRepository tradeLogRepository;

    @BeforeEach
    void setUp() {
        when(tradeLogRepository.sumRealizedPnlSince(any())).thenReturn(BigDecimal.ZERO);
        when(tradeLogRepository.sumRealizedLossSince(any())).thenReturn(BigDecimal.ZERO);
        cleanup();
    }

    @AfterEach
    void tearDown() { cleanup(); }

    private void cleanup() {
        orderRepository.deleteAll();
        positionRepository.deleteAll();
        dynamicSessionRepository.deleteAll();
        liveSessionRepository.deleteAll();
        riskConfigRepository.deleteAll();
        riskConfigRepository.save(com.cryptoautotrader.api.entity.RiskConfigEntity.builder().build());
    }

    private DynamicSessionRequest dyn(String mode) {
        DynamicSessionRequest req = new DynamicSessionRequest();
        req.setStrategyType(STRICT);
        req.setTimeframe("H1");
        req.setInitialCapital(new BigDecimal("10000"));
        req.setTradingMode(mode);
        return req;
    }

    @Test
    @DisplayName("준비도 — STRICT DEPRECATED(isBlocked), MTF_BTC 는 ENABLED 그대로")
    void registryStrictDeprecated() {
        assertThat(registry.getReadiness(STRICT)).isEqualTo(StrategyLiveStatusRegistry.LiveReadiness.DEPRECATED);
        assertThat(registry.isBlocked(STRICT)).isTrue();
        assertThat(registry.getReadiness("COMPOSITE_MTF_BTC")).isEqualTo(StrategyLiveStatusRegistry.LiveReadiness.ENABLED);
    }

    @Test
    @DisplayName("DYNAMIC REAL 신규 생성 — 퇴역 STRICT 거절, 세션 행 0")
    void dynamicRealCreateRejected() {
        assertThatThrownBy(() -> dynamicTradingService.createSession(dyn("REAL")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining(STRICT);
        assertThat(dynamicSessionRepository.count()).isZero();
    }

    @Test
    @DisplayName("LIVE 신규 생성 — 퇴역 STRICT 거절, 세션 행 0")
    void liveCreateRejected() {
        LiveTradingStartRequest req = new LiveTradingStartRequest();
        req.setStrategyType(STRICT);
        req.setCoinPair("KRW-BTC");
        req.setTimeframe("H1");
        req.setInitialCapital(new BigDecimal("10000"));
        assertThatThrownBy(() -> liveTradingService.createSession(req))
                .hasMessageContaining(STRICT);
        assertThat(liveSessionRepository.count()).isZero();
    }

    @Test
    @DisplayName("FD17 2차 — 퇴역 STRICT 는 DYNAMIC PAPER 신규 생성도 차단")
    void dynamicPaperCreateRejectedAfterRetirement() {
        assertThatThrownBy(() -> dynamicTradingService.createSession(dyn("PAPER")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining(STRICT);
        assertThat(dynamicSessionRepository.count()).isZero();
    }

    @Test
    @DisplayName("기존 STRICT DB 세션 조회 — 실행 구현 퇴역 후에도 과거 행 읽기 계약 유지")
    void existingStrictSessionReadable() {
        DynamicSessionEntity legacyRow = dynamicSessionRepository.save(DynamicSessionEntity.builder()
                .strategyType(STRICT)
                .timeframe("H1")
                .initialCapital(new BigDecimal("10000"))
                .availableKrw(new BigDecimal("10000"))
                .totalAssetKrw(new BigDecimal("10000"))
                .investRatio(new BigDecimal("0.8000"))
                .stopLossPct(new BigDecimal("5.00"))
                .tradingMode("PAPER")
                .status("STOPPED")
                .scanState("SCANNING")
                .maxCandidateSize(20)
                .targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.0050"))
                .maxSpreadPct(new BigDecimal("0.0030"))
                .watchlistRefreshMin(30)
                .circuitBreakerTripCount(0)
                .build());
        assertThat(dynamicTradingService.getSession(legacyRow.getId()).getStrategyType()).isEqualTo(STRICT);
        assertThat(StrategyCatalog.find(STRICT)).isPresent();
        assertThat(StrategyCatalog.find(STRICT).orElseThrow().implemented()).isFalse();
    }

    @Test
    @DisplayName("목록 API — DAILY_SMA20 LIMITED_TEST·TEST_TIMED TEST_TOOL(구현됨), 퇴역 STRICT 미노출, 일반 전략 AVAILABLE")
    void listStatusSeparatesImplementationFromGeneralCreation() throws Exception {
        String body = mockMvc.perform(get("/api/v1/strategies")).andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
        JsonNode data = objectMapper.readTree(body).get("data");
        Map<String, JsonNode> byName = new HashMap<>();
        data.forEach(n -> byName.put(n.get("name").asText(), n));

        assertThat(byName.get("DAILY_SMA20").get("status").asText()).isEqualTo("LIMITED_TEST");
        assertThat(byName.get("DAILY_SMA20").get("implemented").asBoolean()).isTrue();
        assertThat(byName.get("TEST_TIMED").get("status").asText()).isEqualTo("TEST_TOOL");
        assertThat(byName.get("TEST_TIMED").get("implemented").asBoolean()).isTrue();
        assertThat(byName).doesNotContainKey(STRICT);
        assertThat(byName.get("COMPOSITE_MOMENTUM_ICHIMOKU_V2").get("status").asText()).isEqualTo("AVAILABLE");
        assertThat(byName.get("COMPOSITE_MOMENTUM_ICHIMOKU_V2").get("implemented").asBoolean()).isTrue();
        // 일반 생성 화면은 status==='AVAILABLE' 만 고른다 — 제한 시험·시험 도구는 거기에 나오지 않는다
        long generalCreatable = data.findValuesAsText("status").stream().filter("AVAILABLE"::equals).count();
        assertThat(generalCreatable).isPositive();
        data.forEach(n -> {
            if ("AVAILABLE".equals(n.get("status").asText())) {
                assertThat(n.get("name").asText()).isNotIn("DAILY_SMA20", "TEST_TIMED");
            }
        });
    }

    @Test
    @DisplayName("FD17 — 기각 전략 H4_SQUEEZE_BREAKOUT은 LIVE·DYNAMIC REAL 신규 생성 거절, 레지스트리 과거 키 복원은 유지")
    void h4SqueezeDeprecatedBlockedOnRealEnginesButReadableInRegistry() {
        String h4 = "H4_SQUEEZE_BREAKOUT";
        assertThat(registry.isBlocked(h4)).isTrue();

        LiveTradingStartRequest liveReq = new LiveTradingStartRequest();
        liveReq.setStrategyType(h4);
        liveReq.setCoinPair("KRW-BTC");
        liveReq.setTimeframe("H1");
        liveReq.setInitialCapital(new BigDecimal("10000"));
        assertThatThrownBy(() -> liveTradingService.createSession(liveReq))
                .isInstanceOf(SessionStateException.class)
                .hasMessageContaining(h4);

        var dynReq = dyn("REAL");
        dynReq.setStrategyType(h4);
        dynReq.setTimeframe("H1");
        assertThatThrownBy(() -> dynamicTradingService.createSession(dynReq))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining(h4);

        // 과거 DB 세션 키 호환성: 레지스트리 조회는 계속 가능해야 한다
        assertThat(com.cryptoautotrader.strategy.StrategyRegistry.get(h4)).isNotNull();
    }
}
