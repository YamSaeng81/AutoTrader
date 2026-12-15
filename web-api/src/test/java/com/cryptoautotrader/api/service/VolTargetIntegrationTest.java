package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.VolTargetRequest;
import com.cryptoautotrader.api.entity.BacktestRunEntity;
import com.cryptoautotrader.api.repository.BacktestRunRepository;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import com.cryptoautotrader.core.risk.VolTargetProfile;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * {@link VolTargetRequest} / {@link VolTargetValidation} 제약 검증(H1 전용, DAILY_SMA20 거부,
 * strategyParams 엄격 검증) 및 {@link WalkForwardValidationGate}의 {@code _exitOverrides.volTarget}
 * 분리 계약 테스트.
 */
class VolTargetIntegrationTest {

    @Test
    @DisplayName("VolTargetRequest: 미지정이면 null, H1 일반 전략 통과, 비-H1 및 DAILY_SMA20은 즉시 거부")
    void requestValidationRejectsNonH1AndDailySma20() {
        assertThat(VolTargetRequest.toProfileOrNull(null)).isNull();
        assertThat(VolTargetRequest.toProfileOrNull(new VolTargetRequest())).isNull();

        VolTargetRequest req = new VolTargetRequest();
        req.setTargetDailyVolPct(new BigDecimal("2.5"));
        VolTargetProfile profile = VolTargetRequest.toProfileOrNull(req);
        assertThat(profile).isNotNull();
        assertThat(profile.targetDailyVolPct()).isEqualByComparingTo("2.5");
        assertThat(profile.effectiveMinScale()).isEqualByComparingTo("0.25");

        // H1 + 일반 전략 -> 허용
        VolTargetValidation.validateForRequest(profile, "H1", List.of("COMPOSITE_MTF_BTC"));

        // M15 -> 거부
        assertThatThrownBy(() -> VolTargetValidation.validateForRequest(profile, "M15", List.of("COMPOSITE_MTF_BTC")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("H1");

        // DAILY_SMA20 -> 거부
        assertThatThrownBy(() -> VolTargetValidation.validateForRequest(profile, "H1", List.of("DAILY_SMA20")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("DAILY_SMA20");
    }

    @Test
    @DisplayName("WalkForwardValidationGate: _exitOverrides.volTarget 실험 행은 기본 PASS를 가리지 않고 단독으로는 승격 차단")
    void gateExcludesVolTargetOverrideRuns() {
        BacktestRunRepository repo = mock(BacktestRunRepository.class);
        WalkForwardValidationGate gate = new WalkForwardValidationGate(repo, true);

        Map<String, Object> passWf = Map.of(
                "verdict", "ACCEPTABLE",
                "aggregatedOutSample", Map.of("expectancyPct", new BigDecimal("1.10"), "totalTrades", 22));
        Map<String, Object> failWf = Map.of(
                "verdict", "OVERFITTING",
                "aggregatedOutSample", Map.of("expectancyPct", new BigDecimal("-1.20"), "totalTrades", 20));

        BacktestRunEntity newerVtFail = BacktestRunEntity.builder()
                .strategyName("COMPOSITE_MTF_BTC")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of(
                        BacktestService.CONFIG_EXIT_OVERRIDES_KEY,
                        Map.of("volTarget", Map.of("targetDailyVolPct", "2.5", "minScale", "0.25"))))
                .wfResultJson(failWf)
                .createdAt(Instant.now())
                .build();

        BacktestRunEntity olderDefaultPass = BacktestRunEntity.builder()
                .strategyName("COMPOSITE_MTF_BTC")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of())
                .wfResultJson(passWf)
                .createdAt(Instant.now().minusSeconds(3600))
                .build();

        when(repo.findByStrategyNameAndCoinPairAndTimeframeAndIsWalkForwardTrueOrderByCreatedAtDesc(
                "COMPOSITE_MTF_BTC", "KRW-BTC", "H1"))
                .thenReturn(List.of(newerVtFail, olderDefaultPass));

        assertThat(gate.evaluate("COMPOSITE_MTF_BTC", "KRW-BTC", "H1").passed()).isTrue();

        // VT PASS 행만 단독 존재하면 기본 v6 근거가 없으므로 차단
        BacktestRunEntity onlyVtPass = BacktestRunEntity.builder()
                .strategyName("COMPOSITE_MTF_MOMENTUM")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of(
                        BacktestService.CONFIG_EXIT_OVERRIDES_KEY,
                        Map.of("volTarget", Map.of("targetDailyVolPct", "3.0", "minScale", "0.25"))))
                .wfResultJson(passWf)
                .createdAt(Instant.now())
                .build();

        when(repo.findByStrategyNameAndCoinPairAndTimeframeAndIsWalkForwardTrueOrderByCreatedAtDesc(
                "COMPOSITE_MTF_MOMENTUM", "KRW-BTC", "H1"))
                .thenReturn(List.of(onlyVtPass));

        assertThat(gate.evaluate("COMPOSITE_MTF_MOMENTUM", "KRW-BTC", "H1").passed()).isFalse();
    }

    @Test
    @DisplayName("validateStrategyParams: 키 없음 통과, 오타·null·단독 minScale·비H1·DAILY_SMA20 거부")
    void validateStrategyParamsStrictContract() {
        VolTargetValidation.validateStrategyParams(null, "M15", "DAILY_SMA20");
        VolTargetValidation.validateStrategyParams(Map.of("paperExecutionMode", "LIVE_ALIGNED"), "M15", "DAILY_SMA20");

        VolTargetValidation.validateStrategyParams(Map.of(
                VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, 2.5,
                VolTargetProfile.KEY_MIN_SCALE, 0.25
        ), "H1", "COMPOSITE_MTF_BTC");

        // 오타 키 거부
        assertThatThrownBy(() -> VolTargetValidation.validateStrategyParams(
                Map.of("volTarget.targetVol", 2.5), "H1", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("알 수 없는");

        // null 값 거부
        Map<String, Object> nullVal = new HashMap<>();
        nullVal.put(VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, null);
        assertThatThrownBy(() -> VolTargetValidation.validateStrategyParams(nullVal, "H1", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class);

        // minScale 단독 지정 거부
        assertThatThrownBy(() -> VolTargetValidation.validateStrategyParams(
                Map.of(VolTargetProfile.KEY_MIN_SCALE, 0.25), "H1", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class);

        // 비-H1 거부
        assertThatThrownBy(() -> VolTargetValidation.validateStrategyParams(
                Map.of(VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, 2.5), "M15", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("H1");

        // DAILY_SMA20 거부
        assertThatThrownBy(() -> VolTargetValidation.validateStrategyParams(
                Map.of(VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, 2.5), "H1", "DAILY_SMA20"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("DAILY_SMA20");
    }
}
