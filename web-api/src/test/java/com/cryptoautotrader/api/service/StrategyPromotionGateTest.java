package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.DynamicSessionRequest;
import com.cryptoautotrader.api.dto.LiveTradingStartRequest;
import com.cryptoautotrader.api.dto.MultiStrategyLiveTradingRequest;
import com.cryptoautotrader.api.exception.SessionStateException;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;

import java.math.BigDecimal;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * Phase 1-B 승격 게이트 검증:
 * - EXPERIMENTAL 전략은 allowExperimentalLive=false(기본)일 때 LIVE(단일·다중) 및 DYNAMIC REAL 생성이 차단된다.
 * - allowExperimentalLive=true 명시 시 LIVE 생성이 허용된다.
 * - PAPER 모드는 검증 도구이므로 allowExperimentalLive=false여도 생성이 허용된다.
 * - LEGACY_HIDDEN(DEPRECATED) 전략은 allowExperimentalLive=true여도 실자본 생성이 무조건 차단된다.
 */
@DisplayName("Phase 1-B 승격 게이트 — LIVE·DYNAMIC EXPERIMENTAL/DEPRECATED 차단 및 PAPER 허용")
class StrategyPromotionGateTest extends IntegrationTestBase {

    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicSessionRepository dynamicSessionRepository;
    @Autowired private LiveTradingSessionRepository liveSessionRepository;

    @MockBean private CapitalReservationService capitalReservationService;
    @MockBean private PortfolioSyncService portfolioSyncService;

    @BeforeEach
    void setUp() {
        when(capitalReservationService.checkSessionAllocation(any(), any(), any(), any()))
                .thenReturn(CapitalReservationService.Decision.approve("test"));
    }

    @AfterEach
    void tearDown() {
        liveSessionRepository.deleteAll();
        dynamicSessionRepository.deleteAll();
    }

    private DynamicSessionRequest dynamicRequest(String strategy, String tradingMode, boolean allowExperimental) {
        DynamicSessionRequest req = new DynamicSessionRequest();
        req.setStrategyType(strategy);
        req.setTimeframe("M15");
        req.setInitialCapital(new BigDecimal("10000"));
        req.setTradingMode(tradingMode);
        req.setAllowExperimentalLive(allowExperimental);
        return req;
    }

    private LiveTradingStartRequest liveRequest(String strategy, boolean allowExperimental) {
        LiveTradingStartRequest req = new LiveTradingStartRequest();
        req.setStrategyType(strategy);
        req.setCoinPair("KRW-BTC");
        req.setTimeframe("M15");
        req.setInitialCapital(new BigDecimal("10000"));
        req.setAllowExperimentalLive(allowExperimental);
        return req;
    }

    @Test
    @DisplayName("EXPERIMENTAL 전략은 allowExperimentalLive=false이면 DYNAMIC REAL 생성이 차단된다")
    void experimentalStrategyBlockedWithoutConsentInRealDynamic() {
        assertThatThrownBy(() -> dynamicTradingService.createSession(
                dynamicRequest("COMPOSITE_MEANREV_BB", "REAL", false)))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("EXPERIMENTAL")
                .hasMessageContaining("allowExperimentalLive=true");
    }

    @Test
    @DisplayName("EXPERIMENTAL 전략도 PAPER 모드는 검증을 위해 allowExperimentalLive 없이 생성 가능하다")
    void experimentalStrategyAllowedInPaperDynamic() {
        var session = dynamicTradingService.createSession(
                dynamicRequest("COMPOSITE_MEANREV_BB", "PAPER", false));
        assertThat(session.getId()).isNotNull();
        assertThat(session.getStrategyType()).isEqualTo("COMPOSITE_MEANREV_BB");
    }

    @Test
    @DisplayName("DEPRECATED 보존·숨김 전략은 allowExperimentalLive=true여도 DYNAMIC REAL 생성이 차단된다")
    void deprecatedStrategyAlwaysBlockedInRealDynamic() {
        assertThatThrownBy(() -> dynamicTradingService.createSession(
                dynamicRequest("COMPOSITE_MOMENTUM_ICHIMOKU", "REAL", true)))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("DEPRECATED");
    }

    @Test
    @DisplayName("LIVE 단일: EXPERIMENTAL 전략은 allowExperimentalLive=false 차단, true 허용")
    void liveSingleExperimentalConsentGate() {
        assertThatThrownBy(() -> liveTradingService.createSession(
                liveRequest("COMPOSITE_MEANREV_BB", false)))
                .isInstanceOf(SessionStateException.class)
                .hasMessageContaining("EXPERIMENTAL")
                .hasMessageContaining("allowExperimentalLive=true");

        var created = liveTradingService.createSession(liveRequest("COMPOSITE_MEANREV_BB", true));
        assertThat(created.getId()).isNotNull();
        assertThat(created.getStrategyType()).isEqualTo("COMPOSITE_MEANREV_BB");
    }

    @Test
    @DisplayName("LIVE 다중: EXPERIMENTAL 전략이 포함되면 allowExperimentalLive=false 시 전체 거부, true 시 생성")
    void liveMultiExperimentalConsentGate() {
        MultiStrategyLiveTradingRequest blockedReq = new MultiStrategyLiveTradingRequest();
        blockedReq.setStrategyTypes(List.of("COMPOSITE_BREAKOUT", "COMPOSITE_MEANREV_BB"));
        blockedReq.setCoinPair("KRW-BTC");
        blockedReq.setTimeframe("M15");
        blockedReq.setInitialCapital(new BigDecimal("10000"));
        blockedReq.setAllowExperimentalLive(false);

        assertThatThrownBy(() -> liveTradingService.createMultipleSessions(blockedReq))
                .isInstanceOf(SessionStateException.class)
                .hasMessageContaining("EXPERIMENTAL");

        blockedReq.setAllowExperimentalLive(true);
        var created = liveTradingService.createMultipleSessions(blockedReq);
        assertThat(created).hasSize(2);
    }
}
