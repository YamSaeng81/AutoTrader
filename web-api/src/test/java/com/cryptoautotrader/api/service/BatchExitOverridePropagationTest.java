package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.BacktestRequest;
import com.cryptoautotrader.api.dto.BatchBacktestRequest;
import com.cryptoautotrader.api.dto.VolTargetRequest;
import com.cryptoautotrader.api.dto.WalkForwardBatchRequest;
import com.cryptoautotrader.api.entity.BacktestJobEntity;
import com.cryptoautotrader.api.repository.BacktestJobRepository;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.cryptoautotrader.core.risk.VolTargetProfile;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.data.domain.Page;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 배치 백테스트({@link BatchBacktestRequest}) 및 Walk-Forward 배치({@link WalkForwardBatchRequest})의
 * 선택적 청산 오버라이드({@code maxHoldHours}, {@code stopLossPct}, {@code signalExitEnabled})가
 * {@link BacktestJobService} → {@link BacktestService} 로 손실 없이 전달되는지 검증한다.
 */
@DisplayName("배치 백테스트·WF — 선택적 청산 오버라이드(maxHoldHours/stopLossPct/signalExitEnabled) 전달")
class BatchExitOverridePropagationTest {

    @Test
    @DisplayName("BatchBacktestRequest 에 maxHoldHours=0, stopLossPct=2.0, signalExitEnabled=true 지정 시 그대로 전달")
    void batchBacktestPropagatesExplicitOverrides() {
        BacktestJobRepository jobRepo = Mockito.mock(BacktestJobRepository.class);
        BacktestService backtestService = Mockito.mock(BacktestService.class);
        TelegramNotificationService telegram = Mockito.mock(TelegramNotificationService.class);
        CandleDataRepository candleRepo = Mockito.mock(CandleDataRepository.class);
        BacktestJobService jobService = new BacktestJobService(
                jobRepo, backtestService, telegram, candleRepo, new ObjectMapper());

        BacktestJobEntity job = BacktestJobEntity.builder().id(101L).status("PENDING").totalChunks(1).build();
        when(jobRepo.findById(101L)).thenReturn(Optional.of(job));
        when(backtestService.runBatchBacktest(
                any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any()))
                .thenReturn(List.of(Map.of("coinPair", "KRW-BTC", "strategy", "DAILY_SMA20", "totalReturn", BigDecimal.ZERO)));

        BatchBacktestRequest req = new BatchBacktestRequest();
        req.setCoinPairs(List.of("KRW-BTC"));
        req.setStrategyTypes(List.of("DAILY_SMA20"));
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 6, 1));
        req.setMaxHoldHours(0);
        req.setStopLossPct(new BigDecimal("2.0"));
        req.setSignalExitEnabled(Boolean.TRUE);

        jobService.executeBatchAsync(101L, req);

        verify(backtestService).runBatchBacktest(
                eq(List.of("KRW-BTC")),
                eq(List.of("DAILY_SMA20")),
                eq("H1"),
                eq(LocalDate.of(2025, 1, 1)),
                eq(LocalDate.of(2025, 6, 1)),
                isNull(), isNull(), isNull(),
                eq(0),
                eq(new BigDecimal("2.0")),
                eq(Boolean.TRUE),
                isNull(),
                isNull()
        );
    }

    @Test
    @DisplayName("BatchBacktestRequest 에서 오버라이드 생략(null) 시 기존 v6 기본 경로(null) 유지")
    void batchBacktestDefaultsToNullWhenOmitted() {
        BacktestJobRepository jobRepo = Mockito.mock(BacktestJobRepository.class);
        BacktestService backtestService = Mockito.mock(BacktestService.class);
        TelegramNotificationService telegram = Mockito.mock(TelegramNotificationService.class);
        CandleDataRepository candleRepo = Mockito.mock(CandleDataRepository.class);
        BacktestJobService jobService = new BacktestJobService(
                jobRepo, backtestService, telegram, candleRepo, new ObjectMapper());

        BacktestJobEntity job = BacktestJobEntity.builder().id(102L).status("PENDING").totalChunks(1).build();
        when(jobRepo.findById(102L)).thenReturn(Optional.of(job));
        when(backtestService.runBatchBacktest(
                any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any(), any()))
                .thenReturn(List.of(Map.of("coinPair", "KRW-BTC", "strategy", "COMPOSITE_BREAKOUT", "totalReturn", BigDecimal.ZERO)));

        BatchBacktestRequest req = new BatchBacktestRequest();
        req.setCoinPairs(List.of("KRW-BTC"));
        req.setStrategyTypes(List.of("COMPOSITE_BREAKOUT"));
        req.setTimeframe("M15");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 6, 1));

        jobService.executeBatchAsync(102L, req);

        verify(backtestService).runBatchBacktest(
                eq(List.of("KRW-BTC")),
                eq(List.of("COMPOSITE_BREAKOUT")),
                eq("M15"),
                eq(LocalDate.of(2025, 1, 1)),
                eq(LocalDate.of(2025, 6, 1)),
                isNull(), isNull(), isNull(),
                isNull(), isNull(), isNull(), isNull(), isNull()
        );
    }

    @Test
    @DisplayName("WalkForwardBatchRequest 에 maxHoldHours=0, stopLossPct=2.0, signalExitEnabled=true 지정 시 그대로 전달")
    void walkForwardBatchPropagatesExplicitOverrides() {
        BacktestJobRepository jobRepo = Mockito.mock(BacktestJobRepository.class);
        BacktestService backtestService = Mockito.mock(BacktestService.class);
        TelegramNotificationService telegram = Mockito.mock(TelegramNotificationService.class);
        CandleDataRepository candleRepo = Mockito.mock(CandleDataRepository.class);
        BacktestJobService jobService = new BacktestJobService(
                jobRepo, backtestService, telegram, candleRepo, new ObjectMapper());

        BacktestJobEntity job = BacktestJobEntity.builder().id(103L).status("PENDING").totalChunks(1).build();
        when(jobRepo.findById(103L)).thenReturn(Optional.of(job));
        Map<String, Object> wfResp = new HashMap<>();
        wfResp.put("verdict", "ACCEPTABLE");
        wfResp.put("promotionEligible", true);
        when(backtestService.runWalkForward(
                any(), any(), any(), any(), any(), eq(0.7), eq(5),
                any(), any(), any(), any(), any(), any(), any(), any(), any(), any()))
                .thenReturn(wfResp);

        WalkForwardBatchRequest req = new WalkForwardBatchRequest();
        req.setCoinPairs(List.of("KRW-BTC"));
        req.setStrategyTypes(List.of("DAILY_SMA20"));
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 6, 1));
        req.setInSampleRatio(0.7);
        req.setWindowCount(5);
        req.setMaxHoldHours(0);
        req.setStopLossPct(new BigDecimal("2.0"));
        req.setSignalExitEnabled(Boolean.TRUE);

        jobService.executeWalkForwardBatchAsync(103L, req);

        verify(backtestService).runWalkForward(
                eq("DAILY_SMA20"),
                eq("KRW-BTC"),
                eq("H1"),
                eq(LocalDate.of(2025, 1, 1)),
                eq(LocalDate.of(2025, 6, 1)),
                eq(0.7),
                eq(5),
                isNull(), isNull(), isNull(),
                isNull(),
                eq(0),
                eq(new BigDecimal("2.0")),
                eq(Boolean.TRUE),
                isNull(),
                isNull(),
                isNull()
        );
    }

    @Test
    @DisplayName("단건 비동기 BacktestRequest 에 volTarget 지정 시 BacktestService.runBacktest 로 손실 없이 전달된다")
    void singleAsyncPropagatesVolTargetProfile() {
        BacktestJobRepository jobRepo = Mockito.mock(BacktestJobRepository.class);
        BacktestService backtestService = Mockito.mock(BacktestService.class);
        TelegramNotificationService telegram = Mockito.mock(TelegramNotificationService.class);
        CandleDataRepository candleRepo = Mockito.mock(CandleDataRepository.class);
        BacktestJobService jobService = new BacktestJobService(
                jobRepo, backtestService, telegram, candleRepo, new ObjectMapper());

        BacktestJobEntity job = BacktestJobEntity.builder().id(104L).status("PENDING").totalChunks(1).build();
        when(jobRepo.findById(104L)).thenReturn(Optional.of(job));
        when(candleRepo.findCandlesPage(any(), any(), any(), any(), any())).thenReturn(Page.empty());
        when(backtestService.runBacktest(
                any(), any(), any(), any(), any(), any(), any(), any(), any(),
                anyBoolean(), any(), any(), any(), any(), any(), any(), any(), any(), any()))
                .thenReturn(Map.of("id", 999L));

        BacktestRequest req = new BacktestRequest();
        req.setStrategyType("COMPOSITE_MTF_BTC");
        req.setCoinPair("KRW-BTC");
        req.setTimeframe("H1");
        req.setStartDate(LocalDate.of(2025, 1, 1));
        req.setEndDate(LocalDate.of(2025, 6, 1));
        VolTargetRequest vt = new VolTargetRequest();
        vt.setTargetDailyVolPct(new BigDecimal("2.5"));
        vt.setMinScale(new BigDecimal("0.25"));
        req.setVolTarget(vt);

        jobService.executeSingleAsync(104L, req);

        verify(backtestService).runBacktest(
                eq("COMPOSITE_MTF_BTC"),
                eq("KRW-BTC"),
                eq("H1"),
                eq(LocalDate.of(2025, 1, 1)),
                eq(LocalDate.of(2025, 6, 1)),
                isNull(), isNull(), isNull(), isNull(),
                eq(false), isNull(), isNull(),
                isNull(), isNull(), isNull(), isNull(),
                isNull(), isNull(),
                eq(new VolTargetProfile(new BigDecimal("2.5"), new BigDecimal("0.25")))
        );
    }
}
