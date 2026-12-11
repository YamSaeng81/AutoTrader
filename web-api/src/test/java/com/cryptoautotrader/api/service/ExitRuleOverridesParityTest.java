package com.cryptoautotrader.api.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Phase 0 Wave 1 — {@link ExitRuleOverrides} 의 전략 SELL 청산 스위치 오버라이드 파싱 검증.
 */
class ExitRuleOverridesParityTest {

    @Test
    @DisplayName("strategySignalExitEnabled 미지정 시 전역 fallback 값을 따른다")
    void defaultsToGlobalFallback() {
        ExitRuleOverrides ov = ExitRuleOverrides.from(Map.of());
        assertThat(ov.strategySignalExitEnabledOr(false)).isFalse();
        assertThat(ov.strategySignalExitEnabledOr(true)).isTrue();
    }

    @Test
    @DisplayName("Boolean 및 문자열 true/false 오버라이드가 정상 파싱되며 SL/TP isPresent()에 영향을 주지 않는다")
    void parsesBooleanAndStringToggleWithoutAffectingSlTpPresence() {
        ExitRuleOverrides enabledBool = ExitRuleOverrides.from(Map.of("strategySignalExitEnabled", true));
        assertThat(enabledBool.strategySignalExitEnabledOr(false)).isTrue();
        assertThat(enabledBool.isPresent()).isFalse();

        ExitRuleOverrides disabledStr = ExitRuleOverrides.from(Map.of("strategySignalExitEnabled", "FALSE"));
        assertThat(disabledStr.strategySignalExitEnabledOr(true)).isFalse();
        assertThat(disabledStr.isPresent()).isFalse();

        ExitRuleOverrides invalid = ExitRuleOverrides.from(Map.of("strategySignalExitEnabled", "maybe"));
        assertThat(invalid.strategySignalExitEnabledOr(false)).isFalse();
        assertThat(invalid.strategySignalExitEnabledOr(true)).isTrue();
    }

    @Test
    @DisplayName("DAILY_SMA20은 전역 false 환경에서도 전략 SELL이 기본 활성화되며, 명시적 false 오버라이드로만 끌 수 있다")
    void dailySma20DefaultsToEnabledEvenWhenGlobalFalse() {
        ExitRuleOverrides none = ExitRuleOverrides.from(Map.of());
        assertThat(none.resolveStrategySignalExitEnabled("DAILY_SMA20", false)).isTrue();
        assertThat(none.resolveStrategySignalExitEnabled("COMPOSITE_MOMENTUM_ICHIMOKU_V2", false)).isFalse();

        ExitRuleOverrides explicitOff = ExitRuleOverrides.from(Map.of("strategySignalExitEnabled", false));
        assertThat(explicitOff.resolveStrategySignalExitEnabled("DAILY_SMA20", true)).isFalse();

        ExitRuleOverrides explicitOn = ExitRuleOverrides.from(Map.of("strategySignalExitEnabled", true));
        assertThat(explicitOn.resolveStrategySignalExitEnabled("COMPOSITE_MOMENTUM_ICHIMOKU_V2", false)).isTrue();
    }
}
