package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.BacktestRunEntity;
import com.cryptoautotrader.api.repository.BacktestMetricsRepository;
import com.cryptoautotrader.api.repository.BacktestRunRepository;
import com.cryptoautotrader.api.repository.BacktestTradeRepository;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.transaction.PlatformTransactionManager;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * 백테스트 단건·목록·Walk-Forward 이력 조회 API가 {@code configJson}을 누락 없이 반환하는지 검증한다.
 */
class BacktestConfigJsonExposureTest {

    private BacktestRunRepository backtestRunRepository;
    private BacktestMetricsRepository backtestMetricsRepository;
    private BacktestService backtestService;

    @BeforeEach
    void setUp() {
        backtestRunRepository = mock(BacktestRunRepository.class);
        backtestMetricsRepository = mock(BacktestMetricsRepository.class);
        backtestService = new BacktestService(
                mock(CandleDataRepository.class),
                backtestRunRepository,
                backtestMetricsRepository,
                mock(BacktestTradeRepository.class),
                mock(PlatformTransactionManager.class),
                mock(RiskManagementService.class)
        );
    }

    private BacktestRunEntity sampleRun(Long id, boolean isWalkForward, Map<String, Object> configJson) {
        return BacktestRunEntity.builder()
                .id(id)
                .strategyName("COMPOSITE_MTF_BTC")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .startDate(Instant.parse("2024-12-01T00:00:00Z"))
                .endDate(Instant.parse("2026-12-09T00:00:00Z"))
                .initialCapital(new BigDecimal("10000000"))
                .configJson(configJson)
                .isWalkForward(isWalkForward)
                .createdAt(Instant.parse("2026-12-15T01:00:00Z"))
                .build();
    }

    @Test
    @DisplayName("getBacktestResult는 _exitOverrides 포함 configJson과 null configJson을 안전하게 노출한다")
    void getBacktestResultExposesConfigJson() {
        Map<String, Object> config = Map.of(
                BacktestService.CONFIG_EXIT_OVERRIDES_KEY, Map.of(
                        "entryFilter", Map.of("blockBtcBearMacro", true, "minCoinRet24hPct", 3.0),
                        "volTarget", Map.of("targetDailyVolPct", 2.5, "minScale", 0.25)
                )
        );
        when(backtestRunRepository.findById(101L)).thenReturn(Optional.of(sampleRun(101L, false, config)));
        when(backtestRunRepository.findById(102L)).thenReturn(Optional.of(sampleRun(102L, false, null)));
        when(backtestMetricsRepository.findByBacktestRunIdAndSegment(101L, "FULL")).thenReturn(Optional.empty());
        when(backtestMetricsRepository.findByBacktestRunIdAndSegment(102L, "FULL")).thenReturn(Optional.empty());

        Map<String, Object> withOverrides = backtestService.getBacktestResult(101L);
        Map<String, Object> withNull = backtestService.getBacktestResult(102L);

        assertThat(withOverrides).containsEntry("configJson", config);
        assertThat(withNull).containsKey("configJson");
        assertThat(withNull.get("configJson")).isNull();
    }

    @Test
    @DisplayName("listBacktests는 일반 백테스트 목록 각 행에 configJson을 포함한다")
    void listBacktestsExposesConfigJson() {
        Map<String, Object> config = Map.of(
                BacktestService.CONFIG_EXIT_OVERRIDES_KEY, Map.of("maxHoldHours", 0)
        );
        BacktestRunEntity btRun = sampleRun(201L, false, config);
        BacktestRunEntity wfRun = sampleRun(202L, true, Map.of("ignored", true));
        when(backtestRunRepository.findAllByOrderByCreatedAtDesc()).thenReturn(List.of(btRun, wfRun));
        when(backtestMetricsRepository.findByBacktestRunIdAndSegment(201L, "FULL")).thenReturn(Optional.empty());

        List<Map<String, Object>> list = backtestService.listBacktests();

        assertThat(list).hasSize(1);
        assertThat(list.get(0)).containsEntry("id", 201L);
        assertThat(list.get(0)).containsEntry("configJson", config);
    }

    @Test
    @DisplayName("listWalkForwardHistory는 Walk-Forward 이력 각 행에 configJson을 포함한다")
    void listWalkForwardHistoryExposesConfigJson() {
        Map<String, Object> config = Map.of(
                BacktestService.CONFIG_EXIT_OVERRIDES_KEY, Map.of(
                        "volTarget", Map.of("targetDailyVolPct", 3.0, "minScale", 0.25)
                )
        );
        BacktestRunEntity wfRun = sampleRun(301L, true, config);
        BacktestRunEntity btRun = sampleRun(302L, false, Map.of("ignored", true));
        when(backtestRunRepository.findAllByOrderByCreatedAtDesc()).thenReturn(List.of(wfRun, btRun));

        List<Map<String, Object>> history = backtestService.listWalkForwardHistory();

        assertThat(history).hasSize(1);
        assertThat(history.get(0)).containsEntry("id", 301L);
        assertThat(history.get(0)).containsEntry("configJson", config);
    }
}
