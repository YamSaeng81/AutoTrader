package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.EntryFilterRequest;
import com.cryptoautotrader.api.entity.BacktestRunEntity;
import com.cryptoautotrader.api.repository.BacktestRunRepository;
import com.cryptoautotrader.core.risk.EntryFilterGate;
import com.cryptoautotrader.core.risk.EntryFilterProfile;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * {@link EntryFilterRequest} 제약 검증(H1 전용 F1, DAILY_SMA20 거부) 및
 * {@link WalkForwardValidationGate}의 {@code _exitOverrides.entryFilter} 분리 계약 테스트.
 */
class EntryFilterIntegrationTest {

    @Test
    @DisplayName("EntryFilterRequest: 미지정/전부 OFF면 null, F1 비-H1 및 DAILY_SMA20은 즉시 거부")
    void requestValidationRejectsNonH1F1AndDailySma20() {
        assertThat(EntryFilterRequest.toProfileOrNull(null)).isNull();
        EntryFilterRequest empty = new EntryFilterRequest();
        assertThat(EntryFilterRequest.toProfileOrNull(empty)).isNull();

        EntryFilterRequest f1Req = new EntryFilterRequest();
        f1Req.setBlockBtcBearMacro(true);
        EntryFilterProfile f1 = EntryFilterRequest.toProfileOrNull(f1Req);
        assertThat(f1).isNotNull();
        assertThat(f1.blockBtcBearMacro()).isTrue();

        // F1 + H1 + 일반 전략 -> 허용
        EntryFilterValidation.validateForRequest(f1, "H1", List.of("COMPOSITE_MTF_BTC"));

        // F1 + M15 -> 거부
        assertThatThrownBy(() -> EntryFilterValidation.validateForRequest(f1, "M15", List.of("COMPOSITE_MTF_BTC")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("H1");

        // DAILY_SMA20 -> 거부
        EntryFilterRequest f2Req = new EntryFilterRequest();
        f2Req.setMinCoinRet24hPct(new BigDecimal("3.0"));
        EntryFilterProfile f2 = EntryFilterRequest.toProfileOrNull(f2Req);
        assertThatThrownBy(() -> EntryFilterValidation.validateForRequest(f2, "H1", List.of("DAILY_SMA20")))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("DAILY_SMA20");
    }

    @Test
    @DisplayName("WalkForwardValidationGate: _exitOverrides.entryFilter 실험 행은 기본 PASS를 가리지 않고 제외된다")
    void gateExcludesEntryFilterOverrideRunsWithoutMaskingDefaultPass() {
        BacktestRunRepository repo = mock(BacktestRunRepository.class);
        WalkForwardValidationGate gate = new WalkForwardValidationGate(repo, true);

        Map<String, Object> failWf = Map.of(
                "verdict", "OVERFITTING",
                "aggregatedOutSample", Map.of("expectancyPct", new BigDecimal("-1.20"), "totalTrades", 20));
        Map<String, Object> passWf = Map.of(
                "verdict", "ACCEPTABLE",
                "aggregatedOutSample", Map.of("expectancyPct", new BigDecimal("1.10"), "totalTrades", 22));

        BacktestRunEntity newerFilterRun = BacktestRunEntity.builder()
                .strategyName("COMPOSITE_MTF_BTC")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .isWalkForward(true)
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .configJson(Map.of(
                        BacktestService.CONFIG_EXIT_OVERRIDES_KEY,
                        Map.of("entryFilter", Map.of("blockBtcBearMacro", true))))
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
                .thenReturn(List.of(newerFilterRun, olderDefaultPass));

        assertThat(gate.evaluate("COMPOSITE_MTF_BTC", "KRW-BTC", "H1").passed()).isTrue();
    }

    @Test
    @DisplayName("validateStrategyParams: 키 없음/정상 F1+F2 통과, 오타·형식오류·범위이탈·비H1 F1·DAILY_SMA20은 거부")
    void validateStrategyParamsStrictContract() {
        // 키가 없으면 통과 (기존 세션 0% 영향)
        EntryFilterValidation.validateStrategyParams(null, "M15", "DAILY_SMA20");
        EntryFilterValidation.validateStrategyParams(Map.of("paperExecutionMode", "LIVE_ALIGNED"), "M15", "DAILY_SMA20");

        // 정상 F1+F2 통과
        EntryFilterValidation.validateStrategyParams(Map.of(
                EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true,
                EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 3.0
        ), "H1", "COMPOSITE_MTF_BTC");

        // 오타 키 거부
        assertThatThrownBy(() -> EntryFilterValidation.validateStrategyParams(
                Map.of("entryFilter.minCoinRet24Pct", 3.0), "H1", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("알 수 없는");

        // 숫자 아닌 값 거부
        assertThatThrownBy(() -> EntryFilterValidation.validateStrategyParams(
                Map.of(EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, "abc"), "H1", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class);

        // 범위 이탈 거부 (25 > 20, 0.5 < 1.0)
        assertThatThrownBy(() -> EntryFilterValidation.validateStrategyParams(
                Map.of(EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 25), "H1", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> EntryFilterValidation.validateStrategyParams(
                Map.of(EntryFilterProfile.KEY_MIN_VOLUME_RATIO_20, 0.5), "H1", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class);

        // F1 + M15 거부
        assertThatThrownBy(() -> EntryFilterValidation.validateStrategyParams(
                Map.of(EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true), "M15", "COMPOSITE_MTF_BTC"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("H1");

        // DAILY_SMA20 거부
        assertThatThrownBy(() -> EntryFilterValidation.validateStrategyParams(
                Map.of(EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 3.0), "H1", "DAILY_SMA20"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("DAILY_SMA20");

        // core EntryFilterGate.FRESHNESS_GRACE가 CandleFreshnessGuard.GRACE와 동일함을 고정
        assertThat(EntryFilterGate.FRESHNESS_GRACE).isEqualTo(CandleFreshnessGuard.GRACE);
    }
}
