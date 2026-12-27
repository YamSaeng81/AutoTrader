package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.DynamicSessionRequest;
import com.cryptoautotrader.api.dto.LiveTradingStartRequest;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.RiskConfigRepository;
import com.cryptoautotrader.api.repository.TradeLogRepository;
import com.cryptoautotrader.api.service.StrategyCatalog.Visibility;
import com.cryptoautotrader.api.service.StrategyLiveStatusRegistry.LiveReadiness;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.core.selector.CompositePresets;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD17 1차(2026-12-21 전략 검토·정리 마일스톤) — 분류·차단 일관성 회귀 시험.
 *
 * <p>코드 삭제(2차) 전에 다음 계약이 유지되는지 고정한다(STRATEGY_REVIEW_PLAN §3).</p>
 * <ul>
 *   <li>StrategyCatalog 27키 = TRADABLE 11 / COMPONENT_ONLY 10 / LEGACY_HIDDEN 6</li>
 *   <li>LEGACY_HIDDEN 5종(TEST_TIMED 제외) + H4_TREND_EXPANSION + MACD 는 LIVE·DYNAMIC(REAL) 신규 생성 차단</li>
 *   <li>TEST_TIMED 는 목록 상태 TEST_TOOL 로 분리되고 일반 추천(AVAILABLE) 목록에서 빠진다</li>
 *   <li>과거 DB 전략 키는 StrategyCatalog·StrategyRegistry·CompositePresets 에서 계속 조회된다</li>
 * </ul>
 */
class Fd17StrategyRetirementGuardTest extends IntegrationTestBase {

    private static final Set<String> TRADABLE = Set.of(
            "DAILY_SMA20", "COMPOSITE_MOMENTUM_ICHIMOKU_V2", "COMPOSITE_BREAKOUT", "COMPOSITE_REGIME_ROUTER",
            "COMPOSITE_MTF_BTC", "COMPOSITE_MTF_MOMENTUM", "COMPOSITE_MTF_CONFIRMED", "COMPOSITE_MEANREV_BB",
            "COMPOSITE_PULLBACK_MTF", "HEIKIN_ASHI_STOCH", "H4_TREND_EXPANSION", "SELECTOR_TREND_OR_CASH");
    private static final Set<String> COMPONENT_ONLY = Set.of(
            "VWAP", "EMA_CROSS", "BOLLINGER", "GRID", "RSI", "MACD", "SUPERTREND", "ATR_BREAKOUT",
            "ORDERBOOK_IMBALANCE", "VOLUME_DELTA");
    private static final Set<String> LEGACY_HIDDEN = Set.of(
            "H4_SQUEEZE_BREAKOUT", "COMPOSITE_MOMENTUM", "COMPOSITE_MOMENTUM_ICHIMOKU",
            "COMPOSITE_MTF_MOMENTUM_CLOSED", "COMPOSITE_MTF_BTC_STRICT", "TEST_TIMED");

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

    private static Set<String> keysOf(Visibility v) {
        return StrategyCatalog.all().values().stream()
                .filter(e -> e.visibility() == v)
                .map(StrategyCatalog.Entry::name)
                .collect(Collectors.toSet());
    }

    @Test
    @DisplayName("카탈로그 28키 분류 무결성 — TRADABLE 12 / COMPONENT_ONLY 10 / LEGACY_HIDDEN 6")
    void catalogClassificationIntegrity() {
        assertThat(StrategyCatalog.all()).hasSize(28);
        assertThat(keysOf(Visibility.TRADABLE)).containsExactlyInAnyOrderElementsOf(TRADABLE);
        assertThat(keysOf(Visibility.COMPONENT_ONLY)).containsExactlyInAnyOrderElementsOf(COMPONENT_ONLY);
        assertThat(keysOf(Visibility.LEGACY_HIDDEN)).containsExactlyInAnyOrderElementsOf(LEGACY_HIDDEN);
        // LEGACY_HIDDEN 은 전부 DEPRECATED, 카탈로그 키 이름 = 항목 이름
        LEGACY_HIDDEN.forEach(k -> assertThat(registry.getReadiness(k)).as(k).isEqualTo(LiveReadiness.DEPRECATED));
        StrategyCatalog.all().forEach((k, e) -> assertThat(e.name()).isEqualTo(k));
        assertThat(registry.getReadiness("MACD")).isEqualTo(LiveReadiness.BLOCKED);
        assertThat(registry.getReadiness("H4_TREND_EXPANSION")).isEqualTo(LiveReadiness.BLOCKED);
        assertThat(registry.getReadiness("SELECTOR_TREND_OR_CASH")).isEqualTo(LiveReadiness.BLOCKED);
    }

    @Test
    @DisplayName("구버전 설명 정리 — DAILY_SMA20 근거에 운영 세션 번호 하드코딩 없음, TEST_TIMED 구현 메타 일치")
    void staleMetadataCleaned() {
        assertThat(StrategyCatalog.find("DAILY_SMA20").orElseThrow().readinessReason()).doesNotContain("#216");
        assertThat(StrategyCatalog.find("TEST_TIMED").orElseThrow().implemented()).isTrue();
    }

    @ParameterizedTest(name = "{0}@{1} LIVE·DYNAMIC(REAL) 신규 생성 차단")
    @CsvSource({
            "H4_SQUEEZE_BREAKOUT,H1",
            "COMPOSITE_MOMENTUM,H1",
            "COMPOSITE_MOMENTUM_ICHIMOKU,H1",
            "COMPOSITE_MTF_MOMENTUM_CLOSED,H1",
            "COMPOSITE_MTF_BTC_STRICT,H1",
            "H4_TREND_EXPANSION,H4",
            "SELECTOR_TREND_OR_CASH,H4",
            "MACD,H1"
    })
    void realMoneyCreationBlocked(String strategy, String timeframe) {
        assertThat(registry.isBlocked(strategy)).as(strategy).isTrue();

        LiveTradingStartRequest live = new LiveTradingStartRequest();
        live.setStrategyType(strategy);
        live.setCoinPair("KRW-BTC");
        live.setTimeframe(timeframe);
        live.setInitialCapital(new BigDecimal("10000"));
        live.setAllowExperimentalLive(true);
        assertThatThrownBy(() -> liveTradingService.createSession(live))
                .hasMessageContaining(strategy);
        assertThat(liveSessionRepository.count()).isZero();

        DynamicSessionRequest dyn = new DynamicSessionRequest();
        dyn.setStrategyType(strategy);
        dyn.setTimeframe(timeframe);
        dyn.setInitialCapital(new BigDecimal("10000"));
        dyn.setTradingMode("REAL");
        dyn.setAllowExperimentalLive(true);
        assertThatThrownBy(() -> dynamicTradingService.createSession(dyn))
                .hasMessageContaining(strategy);
        assertThat(dynamicSessionRepository.count()).isZero();
    }

    @Test
    @DisplayName("TEST_TIMED — 목록 TEST_TOOL 분리, 일반 추천(AVAILABLE)·TRADABLE 목록 제외")
    void testTimedSeparatedAsTestTool() throws Exception {
        String body = mockMvc.perform(get("/api/v1/strategies")).andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
        JsonNode data = objectMapper.readTree(body).get("data");
        Map<String, JsonNode> byName = new HashMap<>();
        data.forEach(n -> byName.put(n.get("name").asText(), n));

        JsonNode tt = byName.get("TEST_TIMED");
        assertThat(tt.get("status").asText()).isEqualTo("TEST_TOOL");
        assertThat(tt.get("implemented").asBoolean()).isTrue();
        assertThat(tt.get("tradable").asBoolean()).isFalse();
        assertThat(tt.get("visibility").asText()).isEqualTo("LEGACY_HIDDEN");
        assertThat(StrategyCatalog.isTradable("TEST_TIMED")).isFalse();
        // 일반 추천(TRADABLE + AVAILABLE) 목록에는 LEGACY_HIDDEN·COMPONENT_ONLY 가 나오지 않는다
        data.forEach(n -> {
            if (n.get("tradable").asBoolean() && "AVAILABLE".equals(n.get("status").asText())) {
                assertThat(n.get("name").asText()).isIn(TRADABLE);
            }
        });
    }

    @Test
    @DisplayName("과거 DB 키 호환 및 FD17 2차 퇴역 — 27키 카탈로그 보존, COMPOSITE_MTF_BTC_STRICT 실행 레지스트리 제거")
    void legacyKeysStillResolvable() {
        Set<String> all = new java.util.HashSet<>();
        all.addAll(TRADABLE);
        all.addAll(COMPONENT_ONLY);
        all.addAll(LEGACY_HIDDEN);
        Set<String> retiredFromRegistry = Set.of("COMPOSITE_MTF_BTC_STRICT");
        for (String k : all) {
            assertThat(StrategyCatalog.find(k)).as(k).isPresent();
            if (retiredFromRegistry.contains(k)) {
                assertThat(StrategyCatalog.find(k).orElseThrow().implemented()).as(k).isFalse();
                assertThatThrownBy(() -> StrategyRegistry.get(k))
                        .isInstanceOf(IllegalArgumentException.class);
            } else {
                assertThat(StrategyRegistry.get(k)).as(k).isNotNull();
            }
        }
        Set<String> presets = CompositePresets.factories().keySet();
        assertThat(presets).contains("COMPOSITE_MOMENTUM", "COMPOSITE_MOMENTUM_ICHIMOKU",
                "COMPOSITE_MTF_MOMENTUM_CLOSED", "H4_SQUEEZE_BREAKOUT");
        assertThat(presets).doesNotContain("COMPOSITE_MTF_BTC_STRICT");
    }
}
