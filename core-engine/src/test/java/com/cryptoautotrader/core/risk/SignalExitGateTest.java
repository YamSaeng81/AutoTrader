package com.cryptoautotrader.core.risk;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * {@link SignalExitGate} 타임프레임 비례 최소 보유시간 및 전략 SELL 게이트 테스트.
 */
@DisplayName("SignalExitGate — 타임프레임 비례 최소 보유시간(3봉) 및 SELL 게이트")
class SignalExitGateTest {

    @Test
    @DisplayName("기본 180분 설정은 타임프레임 × 3봉으로 환산한다 (M15=45분, H1=180분, M30=90분, H4=720분)")
    void resolvesMinHoldMinutesByTimeframe() {
        long def = ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit();
        assertThat(def).isEqualTo(180L);

        assertThat(SignalExitGate.resolveMinHoldMinutes("M1", def)).isEqualTo(3L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("M5", def)).isEqualTo(15L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("M15", def)).isEqualTo(45L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("M30", def)).isEqualTo(90L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("H1", def)).isEqualTo(180L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("H4", def)).isEqualTo(720L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("D1", def)).isEqualTo(4320L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("m15", def)).isEqualTo(45L);
    }

    @Test
    @DisplayName("명시적 0 또는 커스텀 분 설정·알 수 없는 타임프레임은 설정값을 보존한다")
    void preservesExplicitOverridesAndUnknownTimeframe() {
        assertThat(SignalExitGate.resolveMinHoldMinutes("M15", 0L)).isEqualTo(0L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("M15", 60L)).isEqualTo(60L);
        assertThat(SignalExitGate.resolveMinHoldMinutes(null, 180L)).isEqualTo(180L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("", 180L)).isEqualTo(180L);
        assertThat(SignalExitGate.resolveMinHoldMinutes("UNKNOWN", 180L)).isEqualTo(180L);
    }

    @Test
    @DisplayName("M15 45분 보유 시 통과하고 44분은 MIN_HOLD로 차단된다")
    void m15MinHoldBoundaryInDecide() {
        long m15MinHold = SignalExitGate.resolveMinHoldMinutes("M15", 180L);
        BigDecimal minPnl = new BigDecimal("0.30");
        BigDecimal lossEscape = new BigDecimal("-0.30");

        SignalExitGate.Decision blocked = SignalExitGate.decide(44L, new BigDecimal("1.00"), m15MinHold, minPnl, lossEscape);
        assertThat(blocked.allowed()).isFalse();
        assertThat(blocked.block()).isEqualTo(SignalExitGate.Block.MIN_HOLD);
        assertThat(blocked.reason()).contains("44분 < 45분");

        SignalExitGate.Decision allowed = SignalExitGate.decide(45L, new BigDecimal("1.00"), m15MinHold, minPnl, lossEscape);
        assertThat(allowed.allowed()).isTrue();
    }

    @Test
    @DisplayName("DAILY_SMA20은 전역 스위치가 꺼져 있어도 전략 SELL 청산이 강제 활성이다")
    void dailySma20RequiresStrategySignalExit() {
        assertThat(SignalExitGate.requiresStrategySignalExit("DAILY_SMA20")).isTrue();
        assertThat(SignalExitGate.resolveEnabled("DAILY_SMA20", null, false)).isTrue();
        assertThat(SignalExitGate.resolveEnabled("COMPOSITE_MOMENTUM_ICHIMOKU_V2", null, false)).isFalse();
    }
}
