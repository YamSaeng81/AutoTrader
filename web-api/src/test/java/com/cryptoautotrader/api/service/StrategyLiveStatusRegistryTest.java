package com.cryptoautotrader.api.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 전략 실전 운영 가능 여부 매트릭스({@link StrategyLiveStatusRegistry}) 검증 — Phase 1 개편 기준.
 *
 * <p>{@link StrategyCatalog} 단일 원천 기반의 ENABLED / EXPERIMENTAL / BLOCKED / DEPRECATED
 * 분류가 의도대로 동작하는지 검증한다.</p>
 */
class StrategyLiveStatusRegistryTest {

    private final StrategyLiveStatusRegistry registry = new StrategyLiveStatusRegistry();

    @Test
    @DisplayName("ENABLED 핵심 전략 6종 — isBlocked() false, readiness ENABLED")
    void enabledStrategies_areNotBlocked() {
        for (String name : new String[]{
                "DAILY_SMA20",
                "COMPOSITE_BREAKOUT",
                "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
                "COMPOSITE_REGIME_ROUTER",
                "COMPOSITE_MTF_BTC",
                "COMPOSITE_MTF_MOMENTUM"}) {
            assertThat(registry.isBlocked(name))
                    .as(name + " should not be blocked")
                    .isFalse();
            assertThat(registry.getReadiness(name))
                    .as(name + " readiness should be ENABLED")
                    .isEqualTo(StrategyLiveStatusRegistry.LiveReadiness.ENABLED);
        }
    }

    @Test
    @DisplayName("BLOCKED 전략(MACD) — isBlocked() true, 실전 세션 생성 차단")
    void blockedStrategies_areBlocked() {
        assertThat(registry.isBlocked("MACD")).isTrue();
        assertThat(registry.getReadiness("MACD"))
                .isEqualTo(StrategyLiveStatusRegistry.LiveReadiness.BLOCKED);
    }

    @Test
    @DisplayName("EXPERIMENTAL 전략(관찰 핵심 4종 + 내부 부품 9종) — isExperimental() true")
    void experimentalStrategies_areNotHardBlocked() {
        for (String name : new String[]{
                "COMPOSITE_MTF_CONFIRMED", "COMPOSITE_MEANREV_BB",
                "COMPOSITE_PULLBACK_MTF", "HEIKIN_ASHI_STOCH",
                "VWAP", "EMA_CROSS", "BOLLINGER", "GRID",
                "RSI", "SUPERTREND", "ATR_BREAKOUT", "ORDERBOOK_IMBALANCE", "VOLUME_DELTA"}) {
            assertThat(registry.isBlocked(name))
                    .as(name + " should not be hard-blocked (EXPERIMENTAL)")
                    .isFalse();
            assertThat(registry.isExperimental(name))
                    .as(name + " should be EXPERIMENTAL")
                    .isTrue();
        }
    }

    @Test
    @DisplayName("DEPRECATED 보존·숨김 전략 6종 — isBlocked() true, 신규 실전 세션 차단")
    void deprecatedStrategies_areBlocked() {
        for (String name : new String[]{
                "H4_SQUEEZE_BREAKOUT",
                "COMPOSITE_MOMENTUM",
                "COMPOSITE_MOMENTUM_ICHIMOKU",
                "COMPOSITE_MTF_MOMENTUM_CLOSED",
                "COMPOSITE_MTF_BTC_STRICT",
                "TEST_TIMED"}) {
            assertThat(registry.isBlocked(name))
                    .as(name + " should be blocked (DEPRECATED)")
                    .isTrue();
            assertThat(registry.getReadiness(name))
                    .as(name + " readiness should be DEPRECATED")
                    .isEqualTo(StrategyLiveStatusRegistry.LiveReadiness.DEPRECATED);
        }
    }

    @Test
    @DisplayName("미등록 전략 — EXPERIMENTAL 기본값 반환")
    void unknownStrategy_defaultsToExperimental() {
        assertThat(registry.getReadiness("UNKNOWN_STRATEGY_XYZ"))
                .isEqualTo(StrategyLiveStatusRegistry.LiveReadiness.EXPERIMENTAL);
        assertThat(registry.isBlocked("UNKNOWN_STRATEGY_XYZ")).isFalse();
    }

    @Test
    @DisplayName("getAll() — 카탈로그 전체 28종(H4_TREND_EXPANSION·SELECTOR_TREND_OR_CASH 포함)이 포함되며 BLOCKED/DEPRECATED 9종이 차단 대상")
    void getAll_matchesCatalog() {
        assertThat(registry.getAll()).hasSize(28);
        long blockedOrDeprecated = registry.getAll().values().stream()
                .filter(e -> e.readiness() == StrategyLiveStatusRegistry.LiveReadiness.BLOCKED
                        || e.readiness() == StrategyLiveStatusRegistry.LiveReadiness.DEPRECATED)
                .count();
        assertThat(blockedOrDeprecated).isEqualTo(9);
    }
}
