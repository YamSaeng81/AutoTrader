package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.StrategyTimeframeEnabledRepository;
import com.cryptoautotrader.api.repository.StrategyTypeEnabledRepository;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;

import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * 전략별 허용 타임프레임 제약({@link StrategyEnablementGate#assertAllowedTimeframe}) 단위 테스트.
 */
@DisplayName("StrategyEnablementGate — 전략별 허용 타임프레임 제약")
class StrategyTimeframeConstraintTest {

    @Test
    @DisplayName("DAILY_SMA20은 H1(대소문자 무시)만 허용하고 M15/M30/H4 등은 거부한다")
    void dailySma20AllowsOnlyH1() {
        assertThatCode(() -> StrategyEnablementGate.assertAllowedTimeframe("DAILY_SMA20", "H1"))
                .doesNotThrowAnyException();
        assertThatCode(() -> StrategyEnablementGate.assertAllowedTimeframe("DAILY_SMA20", "h1"))
                .doesNotThrowAnyException();

        assertThatThrownBy(() -> StrategyEnablementGate.assertAllowedTimeframe("DAILY_SMA20", "M15"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("H1")
                .hasMessageContaining("M15");

        assertThatThrownBy(() -> StrategyEnablementGate.assertAllowedTimeframe("DAILY_SMA20", "H4"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("H1");
    }

    @Test
    @DisplayName("일반 전략은 M15·H1 모두 허용하고 null/빈 타임프레임은 예외 없이 통과한다")
    void otherStrategiesAllowM15AndNullTimeframe() {
        assertThatCode(() -> StrategyEnablementGate.assertAllowedTimeframe("COMPOSITE_MOMENTUM_ICHIMOKU_V2", "M15"))
                .doesNotThrowAnyException();
        assertThatCode(() -> StrategyEnablementGate.assertAllowedTimeframe("DAILY_SMA20", null))
                .doesNotThrowAnyException();
        assertThatCode(() -> StrategyEnablementGate.assertAllowedTimeframe("DAILY_SMA20", "  "))
                .doesNotThrowAnyException();
    }

    @Test
    @DisplayName("assertEnabled 호출 시 DB 조회 전에 DAILY_SMA20의 비-H1 타임프레임을 즉시 차단한다")
    void assertEnabledBlocksDailySma20OnM15() {
        StrategyTypeEnabledRepository typeRepo = Mockito.mock(StrategyTypeEnabledRepository.class);
        StrategyTimeframeEnabledRepository tfRepo = Mockito.mock(StrategyTimeframeEnabledRepository.class);
        when(typeRepo.findById(any())).thenReturn(Optional.empty());
        when(tfRepo.findById(any())).thenReturn(Optional.empty());

        StrategyEnablementGate gate = new StrategyEnablementGate(typeRepo, tfRepo);

        assertThatCode(() -> gate.assertEnabled("DAILY_SMA20", "H1")).doesNotThrowAnyException();
        assertThatThrownBy(() -> gate.assertEnabled("DAILY_SMA20", "M15"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("DAILY_SMA20")
                .hasMessageContaining("H1");
    }
}
