package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.ProfitTrailingRequest;
import com.cryptoautotrader.api.entity.BacktestRunEntity;
import com.cryptoautotrader.api.repository.BacktestRunRepository;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import com.cryptoautotrader.core.risk.ProfitTrailingProfile;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * 옵트인 이익 구간 트레일링 SL의 web-api 파싱({@link ExitRuleOverrides}, {@link ProfitTrailingRequest}) 및
 * {@link WalkForwardValidationGate}의 커스텀 청산 오버라이드({@code _exitOverrides}) 분리 계약 테스트.
 */
class ProfitTrailingIntegrationTest {

    @Test
    @DisplayName("ExitRuleOverrides: 키가 없으면 NONE(null), 정상 3키면 프로파일 생성, 범위/불변식 위반 시 null")
    void exitRuleOverridesProfitTrailingParsing() {
        assertThat(ExitRuleOverrides.from(null).profitTrailingProfile()).isNull();
        assertThat(ExitRuleOverrides.from(Map.of()).profitTrailingProfile()).isNull();

        ExitRuleOverrides valid = ExitRuleOverrides.from(Map.of(
                ExitRuleOverrides.KEY_PROFIT_TRAILING_ACTIVATION_PCT, "2.5",
                ExitRuleOverrides.KEY_PROFIT_TRAILING_DISTANCE_PCT, "1.5",
                ExitRuleOverrides.KEY_PROFIT_TRAILING_BREAKEVEN_BUFFER_PCT, "0.5"
        ));
        assertThat(valid.profitTrailingProfile()).isEqualTo(new ProfitTrailingProfile(
                new BigDecimal("2.5"), new BigDecimal("1.5"), new BigDecimal("0.5")));

        // 09-08 재발 폭(0.3%)은 차단 → null
        ExitRuleOverrides invalidDist = ExitRuleOverrides.from(Map.of(
                ExitRuleOverrides.KEY_PROFIT_TRAILING_ACTIVATION_PCT, "2.5",
                ExitRuleOverrides.KEY_PROFIT_TRAILING_DISTANCE_PCT, "0.3",
                ExitRuleOverrides.KEY_PROFIT_TRAILING_BREAKEVEN_BUFFER_PCT, "0.5"
        ));
        assertThat(invalidDist.profitTrailingProfile()).isNull();

        // act < dist + buf 교차 위반 → null
        ExitRuleOverrides invalidCross = ExitRuleOverrides.from(Map.of(
                ExitRuleOverrides.KEY_PROFIT_TRAILING_ACTIVATION_PCT, "1.5",
                ExitRuleOverrides.KEY_PROFIT_TRAILING_DISTANCE_PCT, "1.5",
                ExitRuleOverrides.KEY_PROFIT_TRAILING_BREAKEVEN_BUFFER_PCT, "0.5"
        ));
        assertThat(invalidCross.profitTrailingProfile()).isNull();
    }

    @Test
    @DisplayName("ProfitTrailingRequest: 정상 변환 및 교차 불변식 위반 시 IllegalArgumentException")
    void profitTrailingRequestConversion() {
        assertThat(ProfitTrailingRequest.toProfileOrNull(null)).isNull();

        ProfitTrailingRequest req = new ProfitTrailingRequest();
        req.setActivationPct(new BigDecimal("3.0"));
        req.setDistancePct(new BigDecimal("2.0"));
        req.setBreakevenBufferPct(new BigDecimal("0.5"));
        assertThat(req.toProfile()).isEqualTo(new ProfitTrailingProfile(
                new BigDecimal("3.0"), new BigDecimal("2.0"), new BigDecimal("0.5")));

        req.setActivationPct(new BigDecimal("2.0"));
        assertThatThrownBy(req::toProfile).isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    @DisplayName("WalkForwardValidationGate: _exitOverrides가 기록된 WF 결과는 기본 세션 승격 근거로 차단")
    void walkForwardGateRejectsCustomExitOverrideRun() {
        BacktestRunRepository repo = Mockito.mock(BacktestRunRepository.class);
        WalkForwardValidationGate gate = new WalkForwardValidationGate(repo, true);

        Map<String, Object> passingWf = Map.of(
                "verdict", "ACCEPTABLE",
                "aggregatedOutSample", Map.of(
                        "expectancyPct", new BigDecimal("1.25"),
                        "totalTrades", 20
                )
        );

        BacktestRunEntity overriddenRun = BacktestRunEntity.builder()
                .strategyName("DAILY_SMA20")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of(
                        BacktestService.CONFIG_EXIT_OVERRIDES_KEY, Map.of("maxHoldHours", 0)))
                .wfResultJson(passingWf)
                .createdAt(Instant.now())
                .build();

        when(repo.findByStrategyNameAndCoinPairAndTimeframeAndIsWalkForwardTrueOrderByCreatedAtDesc(
                "DAILY_SMA20", "KRW-BTC", "H1"))
                .thenReturn(List.of(overriddenRun));

        WalkForwardValidationGate.GateDecision blocked = gate.evaluate("DAILY_SMA20", "KRW-BTC", "H1");
        assertThat(blocked.passed()).isFalse();
        assertThat(blocked.reason()).contains("_exitOverrides");

        // 오버라이드 없는 과거/신규 v6 기본 행은 그대로 PASS
        BacktestRunEntity defaultRun = BacktestRunEntity.builder()
                .strategyName("HEIKIN_ASHI_STOCH")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of())
                .wfResultJson(passingWf)
                .createdAt(Instant.now())
                .build();

        when(repo.findByStrategyNameAndCoinPairAndTimeframeAndIsWalkForwardTrueOrderByCreatedAtDesc(
                "HEIKIN_ASHI_STOCH", "KRW-BTC", "H1"))
                .thenReturn(List.of(defaultRun));

        WalkForwardValidationGate.GateDecision allowed = gate.evaluate("HEIKIN_ASHI_STOCH", "KRW-BTC", "H1");
        assertThat(allowed.passed()).isTrue();
    }

    @Test
    @DisplayName("WF 게이트 B-5/B-8: 최신 오버라이드 FAIL이 있어도 과거 기본 v6 PASS를 가리지 않고 PASS한다")
    void gate_newerOverrideFailDoesNotMaskOlderDefaultPass() {
        BacktestRunRepository repo = mock(BacktestRunRepository.class);
        WalkForwardValidationGate gate = new WalkForwardValidationGate(repo, true);

        Map<String, Object> failingWf = Map.of(
                "verdict", "OVERFITTING",
                "aggregatedOutSample", Map.of(
                        "expectancyPct", new BigDecimal("-1.50"),
                        "totalTrades", 20
                )
        );
        Map<String, Object> passingWf = Map.of(
                "verdict", "ACCEPTABLE",
                "aggregatedOutSample", Map.of(
                        "expectancyPct", new BigDecimal("1.10"),
                        "totalTrades", 22
                )
        );

        BacktestRunEntity newerOverrideFail = BacktestRunEntity.builder()
                .strategyName("HEIKIN_ASHI_STOCH")
                .coinPair("KRW-ETH")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of(
                        BacktestService.CONFIG_EXIT_OVERRIDES_KEY, Map.of(
                                "profitTrailing", Map.of("activationPct", "2.5", "distancePct", "1.5", "breakevenBufferPct", "0.5"))))
                .wfResultJson(failingWf)
                .createdAt(Instant.now())
                .build();

        BacktestRunEntity olderDefaultPass = BacktestRunEntity.builder()
                .strategyName("HEIKIN_ASHI_STOCH")
                .coinPair("KRW-ETH")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(null) // 과거 행(configJson=null)도 NPE 없이 기본 설정으로 취급
                .wfResultJson(passingWf)
                .createdAt(Instant.now().minusSeconds(3600))
                .build();

        when(repo.findByStrategyNameAndCoinPairAndTimeframeAndIsWalkForwardTrueOrderByCreatedAtDesc(
                "HEIKIN_ASHI_STOCH", "KRW-ETH", "H1"))
                .thenReturn(List.of(newerOverrideFail, olderDefaultPass));

        WalkForwardValidationGate.GateDecision decision = gate.evaluate("HEIKIN_ASHI_STOCH", "KRW-ETH", "H1");
        assertThat(decision.passed()).isTrue();
    }

    @Test
    @DisplayName("WF 게이트 B-8: 전략 자체 strategyParams에 stopLossPct가 있어도 _exitOverrides가 없으면 기본 설정으로 판정한다")
    void gate_strategyParamStopLossPctIsNotTreatedAsExitOverride() {
        BacktestRunRepository repo = mock(BacktestRunRepository.class);
        WalkForwardValidationGate gate = new WalkForwardValidationGate(repo, true);

        Map<String, Object> passingWf = Map.of(
                "verdict", "ACCEPTABLE",
                "aggregatedOutSample", Map.of(
                        "expectancyPct", new BigDecimal("0.95"),
                        "totalTrades", 18
                )
        );

        BacktestRunEntity runWithStrategyParamSl = BacktestRunEntity.builder()
                .strategyName("HEIKIN_ASHI_STOCH")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of("stopLossPct", 0.02))
                .wfResultJson(passingWf)
                .createdAt(Instant.now())
                .build();

        when(repo.findByStrategyNameAndCoinPairAndTimeframeAndIsWalkForwardTrueOrderByCreatedAtDesc(
                "HEIKIN_ASHI_STOCH", "KRW-BTC", "H1"))
                .thenReturn(List.of(runWithStrategyParamSl));

        assertThat(gate.evaluate("HEIKIN_ASHI_STOCH", "KRW-BTC", "H1").passed()).isTrue();
    }

    @Test
    @DisplayName("ExitReasonClassifier A-2: 트레일링 익절 문구는 STOP_LOSS가 아닌 TRAILING_STOP으로 분류된다")
    void exitReasonClassifier_classifiesTrailingStopSeparatelyFromStopLoss() {
        assertThat(ExitReasonClassifier.classifyReason("트레일링 익절 발동 -- 손익률 1.45%"))
                .isEqualTo(ExitReasonClassifier.Category.TRAILING_STOP);
        assertThat(ExitReasonClassifier.classifyReason("실시간 트레일링 익절 — pnl 2.10%"))
                .isEqualTo(ExitReasonClassifier.Category.TRAILING_STOP);
        assertThat(ExitReasonClassifier.classifyReason("손절 발동 -- 손익률 -3.20%"))
                .isEqualTo(ExitReasonClassifier.Category.STOP_LOSS);
    }
}
