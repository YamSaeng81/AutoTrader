package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.BacktestMetricsEntity;
import com.cryptoautotrader.api.entity.BacktestRunEntity;
import com.cryptoautotrader.api.entity.BacktestTradeEntity;
import com.cryptoautotrader.api.entity.CandleDataEntity;
import com.cryptoautotrader.api.repository.BacktestMetricsRepository;
import com.cryptoautotrader.api.repository.BacktestRunRepository;
import com.cryptoautotrader.api.repository.BacktestTradeRepository;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.cryptoautotrader.core.backtest.BacktestConfig;
import com.cryptoautotrader.core.backtest.BacktestEngine;
import com.cryptoautotrader.core.backtest.BacktestResult;
import com.cryptoautotrader.core.backtest.WalkForwardTestRunner;
import com.cryptoautotrader.core.metrics.PerformanceReport;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import com.cryptoautotrader.core.risk.EntryFilterProfile;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import com.cryptoautotrader.core.risk.ProfitTrailingProfile;
import com.cryptoautotrader.core.risk.VolTargetProfile;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;

@Service
@RequiredArgsConstructor
@Slf4j
public class BacktestService {

    private final CandleDataRepository candleDataRepository;
    private final BacktestRunRepository backtestRunRepository;
    private final BacktestMetricsRepository backtestMetricsRepository;
    private final BacktestTradeRepository backtestTradeRepository;
    private final PlatformTransactionManager transactionManager;
    private final RiskManagementService riskManagementService;

    private final BacktestEngine backtestEngine = new BacktestEngine();
    private final WalkForwardTestRunner walkForwardRunner = new WalkForwardTestRunner();

    /**
     * 전략 SELL 청산 전역 기본값 — LIVE · DYNAMIC · PAPER 와 동일한 프로퍼티를 공유한다 (Phase 0 Wave 1).
     * 요청/전략 파라미터에 개별 오버라이드가 없으면 이 값을 BacktestConfig 에 주입한다.
     */
    @org.springframework.beans.factory.annotation.Value("${trading.strategy-signal-exit.enabled:false}")
    private boolean strategySignalExitEnabled = false;

    void setStrategySignalExitEnabled(boolean enabled) {
        this.strategySignalExitEnabled = enabled;
    }

    private static final BigDecimal DEFAULT_CAPITAL  = new BigDecimal("10000000");
    private static final BigDecimal DEFAULT_SLIPPAGE = new BigDecimal("0.1");
    private static final BigDecimal DEFAULT_FEE      = new BigDecimal("0.05");

    /**
     * 백테스트의 time stop 기준 — 운영 세션 기본값을 그대로 따른다 (2026-09-08).
     *
     * <p>백테스트에는 time stop 경로가 아예 없었다. 그런데 운영 동적 세션 청산 83건 중
     * <b>TIME_STOP 이 39건(47%)</b> 이다 — 실전 거래의 절반 가까이가 백테스트에서는 발생할 수
     * 없는 경로로 끝났고, <b>거래 모집단 자체가 달랐다.</b></p>
     *
     * <p>{@link DynamicSessionEntity#DEFAULT_MAX_HOLD_HOURS} 를 참조하므로, 세션 기본값을
     * 바꾸면 백테스트도 자동으로 따라간다 — 상수를 복제하면 그 순간 다시 갈린다.</p>
     */
    private static final int BACKTEST_MAX_HOLD_HOURS = DynamicSessionEntity.DEFAULT_MAX_HOLD_HOURS;

    private static final Comparator<Map<String, Object>> BY_TOTAL_RETURN = (a, b) -> {
        BigDecimal ra = (BigDecimal) a.getOrDefault("totalReturn", null);
        BigDecimal rb = (BigDecimal) b.getOrDefault("totalReturn", null);
        if (ra == null && rb == null) return 0;
        if (ra == null) return 1;
        if (rb == null) return -1;
        return rb.compareTo(ra);
    };

    /**
     * 단일 백테스트 실행.
     *
     * <p>CPU 연산 중 HikariCP 커넥션을 점유하지 않도록 메서드 전체 {@code @Transactional}을 두지 않고,
     * 계산 완료 후 DB 저장 구간만 {@link #persistBacktestResult}의 짧은 트랜잭션으로 처리한다.</p>
     */
    public Map<String, Object> runBacktest(String strategyType, String coinPair, String timeframe,
                                            LocalDate startDate, LocalDate endDate,
                                            BigDecimal initialCapital, BigDecimal slippagePct,
                                            BigDecimal feePct, Map<String, Object> strategyParams,
                                            boolean fillSimEnabled, BigDecimal impactFactor, BigDecimal fillRatio) {
        return runBacktest(strategyType, coinPair, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct, strategyParams,
                fillSimEnabled, impactFactor, fillRatio, null, null, null, null);
    }

    /**
     * 단일 백테스트 실행 (청산 오버라이드·동적 프로필 포함).
     *
     * <p>캔들 조회와 엔진 연산은 트랜잭션 밖에서 실행하고, 결과 저장만 짧은 단일 트랜잭션으로 커밋한다.</p>
     */
    public Map<String, Object> runBacktest(String strategyType, String coinPair, String timeframe,
                                            LocalDate startDate, LocalDate endDate,
                                            BigDecimal initialCapital, BigDecimal slippagePct,
                                            BigDecimal feePct, Map<String, Object> strategyParams,
                                            boolean fillSimEnabled, BigDecimal impactFactor, BigDecimal fillRatio,
                                            Integer maxHoldHours, BigDecimal stopLossPct,
                                            Boolean signalExitEnabled, Boolean dynamicEntryProfile) {
        return runBacktest(strategyType, coinPair, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct, strategyParams,
                fillSimEnabled, impactFactor, fillRatio,
                maxHoldHours, stopLossPct, signalExitEnabled, dynamicEntryProfile, null);
    }

    /**
     * 단일 백테스트 실행 (청산 오버라이드·동적 프로필·옵트인 이익 트레일링 포함).
     */
    public Map<String, Object> runBacktest(String strategyType, String coinPair, String timeframe,
                                            LocalDate startDate, LocalDate endDate,
                                            BigDecimal initialCapital, BigDecimal slippagePct,
                                            BigDecimal feePct, Map<String, Object> strategyParams,
                                            boolean fillSimEnabled, BigDecimal impactFactor, BigDecimal fillRatio,
                                            Integer maxHoldHours, BigDecimal stopLossPct,
                                            Boolean signalExitEnabled, Boolean dynamicEntryProfile,
                                            ProfitTrailingProfile profitTrailingProfile) {
        return runBacktest(strategyType, coinPair, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct, strategyParams,
                fillSimEnabled, impactFactor, fillRatio,
                maxHoldHours, stopLossPct, signalExitEnabled, dynamicEntryProfile,
                profitTrailingProfile, null);
    }

    /**
     * 단일 백테스트 실행 (청산 오버라이드·동적 프로필·옵트인 이익 트레일링·옵트인 진입 품질 필터 포함).
     */
    public Map<String, Object> runBacktest(String strategyType, String coinPair, String timeframe,
                                            LocalDate startDate, LocalDate endDate,
                                            BigDecimal initialCapital, BigDecimal slippagePct,
                                            BigDecimal feePct, Map<String, Object> strategyParams,
                                            boolean fillSimEnabled, BigDecimal impactFactor, BigDecimal fillRatio,
                                            Integer maxHoldHours, BigDecimal stopLossPct,
                                            Boolean signalExitEnabled, Boolean dynamicEntryProfile,
                                            ProfitTrailingProfile profitTrailingProfile,
                                            EntryFilterProfile entryFilterProfile) {
        return runBacktest(strategyType, coinPair, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct, strategyParams,
                fillSimEnabled, impactFactor, fillRatio,
                maxHoldHours, stopLossPct, signalExitEnabled, dynamicEntryProfile,
                profitTrailingProfile, entryFilterProfile, null);
    }

    /**
     * 단건 백테스트 실행 (옵트인 역변동성 포지션 사이징 포함).
     */
    public Map<String, Object> runBacktest(String strategyType, String coinPair, String timeframe,
                                            LocalDate startDate, LocalDate endDate,
                                            BigDecimal initialCapital, BigDecimal slippagePct,
                                            BigDecimal feePct, Map<String, Object> strategyParams,
                                            boolean fillSimEnabled, BigDecimal impactFactor, BigDecimal fillRatio,
                                            Integer maxHoldHours, BigDecimal stopLossPct,
                                            Boolean signalExitEnabled, Boolean dynamicEntryProfile,
                                            ProfitTrailingProfile profitTrailingProfile,
                                            EntryFilterProfile entryFilterProfile,
                                            VolTargetProfile volTargetProfile) {

        StrategyEnablementGate.assertAllowedTimeframe(strategyType, timeframe);
        EntryFilterProfile effectiveEntryFilter = resolveEffectiveEntryFilter(entryFilterProfile, strategyParams);
        VolTargetProfile effectiveVolTarget = resolveEffectiveVolTarget(volTargetProfile, strategyParams);

        Instant start = startDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
        Instant end = endDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();

        // DB에서 캔들 조회
        List<CandleDataEntity> entities = candleDataRepository.findCandles(coinPair, timeframe, start, end);
        if (entities.size() < 30) {
            throw new IllegalArgumentException("데이터 부족: " + entities.size() + "건 (최소 30건 필요)");
        }

        List<Candle> candles = toCandles(entities);
        List<Candle> btcCandles = fetchBtcCandles(coinPair, timeframe, start, end, candles);
        List<Candle> btcH1MacroCandles = (effectiveEntryFilter != null && effectiveEntryFilter.blockBtcBearMacro())
                ? fetchBtcH1MacroCandles(start, end)
                : null;

        BacktestConfig config = BacktestConfig.builder()
                .strategyName(strategyType)
                .coinPair(coinPair)
                .timeframe(timeframe)
                .startDate(start)
                .endDate(end)
                .initialCapital(initialCapital != null ? initialCapital : DEFAULT_CAPITAL)
                .slippagePct(slippagePct != null ? slippagePct : DEFAULT_SLIPPAGE)
                .feePct(feePct != null ? feePct : DEFAULT_FEE)
                .strategyParams(strategyParams != null ? strategyParams : Map.of())
                .fillSimulationEnabled(fillSimEnabled)
                .impactFactor(impactFactor != null ? impactFactor : new BigDecimal("0.1"))
                .fillRatio(fillRatio != null ? fillRatio : new BigDecimal("0.3"))
                .exitRuleConfig(riskManagementService.getExitRuleConfig())
                .maxHoldHours(maxHoldHours != null ? maxHoldHours : BACKTEST_MAX_HOLD_HOURS)
                .stopLossPct(stopLossPct)
                .strategySignalExitEnabled(SignalExitGate.resolveEnabled(
                        strategyType, signalExitEnabled, strategySignalExitEnabled))
                .dynamicEntryProfile(Boolean.TRUE.equals(dynamicEntryProfile))
                .profitTrailingProfile(profitTrailingProfile)
                .entryFilterProfile(effectiveEntryFilter)
                .entryFilterBtcH1Candles(btcH1MacroCandles)
                .volTargetProfile(effectiveVolTarget)
                .btcCandles(btcCandles)
                .build();

        BacktestResult result = runStrategy(config, candles);

        // DB 저장 (연산 완료 후 짧은 단일 트랜잭션)
        Long savedId = persistBacktestResult(config, result);

        return buildResponse(savedId, result);
    }

    /**
     * Walk-Forward 검증 실행.
     *
     * <p>M15 2년 등 장시간 Walk-Forward 연산 중 HikariCP 커넥션을 점유하지 않도록 메서드 전체
     * {@code @Transactional}을 두지 않고, 연산 완료 후 {@link #persistWalkForwardResult}에서만
     * 짧은 트랜잭션을 열어 저장한다.</p>
     */
    public Map<String, Object> runWalkForward(String strategyType, String coinPair, String timeframe,
                                               LocalDate startDate, LocalDate endDate,
                                               double inSampleRatio, int windowCount,
                                               BigDecimal initialCapital, BigDecimal slippagePct,
                                               BigDecimal feePct, Map<String, Object> strategyParams) {
        return runWalkForward(strategyType, coinPair, timeframe, startDate, endDate,
                inSampleRatio, windowCount, initialCapital, slippagePct, feePct, strategyParams,
                null, null, null, null);
    }

    /**
     * Walk-Forward 검증 실행 (청산 오버라이드·동적 프로필 포함).
     *
     * <p>캔들 조회와 Walk-Forward CPU 연산은 트랜잭션 밖에서 수행하고, 결과 JSONB 저장만
     * 짧은 단일 트랜잭션으로 커밋한다.</p>
     */
    public Map<String, Object> runWalkForward(String strategyType, String coinPair, String timeframe,
                                               LocalDate startDate, LocalDate endDate,
                                               double inSampleRatio, int windowCount,
                                               BigDecimal initialCapital, BigDecimal slippagePct,
                                               BigDecimal feePct, Map<String, Object> strategyParams,
                                               Integer maxHoldHours, BigDecimal stopLossPct,
                                               Boolean signalExitEnabled, Boolean dynamicEntryProfile) {
        return runWalkForward(strategyType, coinPair, timeframe, startDate, endDate,
                inSampleRatio, windowCount, initialCapital, slippagePct, feePct, strategyParams,
                maxHoldHours, stopLossPct, signalExitEnabled, dynamicEntryProfile, null);
    }

    /**
     * Walk-Forward 검증 실행 (청산 오버라이드·동적 프로필·옵트인 이익 트레일링 포함).
     */
    public Map<String, Object> runWalkForward(String strategyType, String coinPair, String timeframe,
                                               LocalDate startDate, LocalDate endDate,
                                               double inSampleRatio, int windowCount,
                                               BigDecimal initialCapital, BigDecimal slippagePct,
                                               BigDecimal feePct, Map<String, Object> strategyParams,
                                               Integer maxHoldHours, BigDecimal stopLossPct,
                                               Boolean signalExitEnabled, Boolean dynamicEntryProfile,
                                               ProfitTrailingProfile profitTrailingProfile) {
        return runWalkForward(strategyType, coinPair, timeframe, startDate, endDate,
                inSampleRatio, windowCount, initialCapital, slippagePct, feePct, strategyParams,
                maxHoldHours, stopLossPct, signalExitEnabled, dynamicEntryProfile,
                profitTrailingProfile, null);
    }

    /**
     * Walk-Forward 검증 실행 (청산 오버라이드·동적 프로필·옵트인 이익 트레일링·옵트인 진입 품질 필터 포함).
     */
    public Map<String, Object> runWalkForward(String strategyType, String coinPair, String timeframe,
                                               LocalDate startDate, LocalDate endDate,
                                               double inSampleRatio, int windowCount,
                                               BigDecimal initialCapital, BigDecimal slippagePct,
                                               BigDecimal feePct, Map<String, Object> strategyParams,
                                               Integer maxHoldHours, BigDecimal stopLossPct,
                                               Boolean signalExitEnabled, Boolean dynamicEntryProfile,
                                               ProfitTrailingProfile profitTrailingProfile,
                                               EntryFilterProfile entryFilterProfile) {
        return runWalkForward(strategyType, coinPair, timeframe, startDate, endDate,
                inSampleRatio, windowCount, initialCapital, slippagePct, feePct, strategyParams,
                maxHoldHours, stopLossPct, signalExitEnabled, dynamicEntryProfile,
                profitTrailingProfile, entryFilterProfile, null);
    }

    /**
     * Walk-Forward 검증 실행 (옵트인 역변동성 포지션 사이징 포함).
     */
    public Map<String, Object> runWalkForward(String strategyType, String coinPair, String timeframe,
                                               LocalDate startDate, LocalDate endDate,
                                               double inSampleRatio, int windowCount,
                                               BigDecimal initialCapital, BigDecimal slippagePct,
                                               BigDecimal feePct, Map<String, Object> strategyParams,
                                               Integer maxHoldHours, BigDecimal stopLossPct,
                                               Boolean signalExitEnabled, Boolean dynamicEntryProfile,
                                               ProfitTrailingProfile profitTrailingProfile,
                                               EntryFilterProfile entryFilterProfile,
                                               VolTargetProfile volTargetProfile) {

        StrategyEnablementGate.assertAllowedTimeframe(strategyType, timeframe);
        EntryFilterProfile effectiveEntryFilter = resolveEffectiveEntryFilter(entryFilterProfile, strategyParams);
        VolTargetProfile effectiveVolTarget = resolveEffectiveVolTarget(volTargetProfile, strategyParams);

        Instant start = startDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
        Instant end = endDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();

        List<CandleDataEntity> entities = candleDataRepository.findCandles(coinPair, timeframe, start, end);
        if (entities.size() < 100) {
            throw new IllegalArgumentException("Walk Forward에 데이터 부족: " + entities.size() + "건");
        }

        List<Candle> candles = toCandles(entities);
        List<Candle> btcCandles = fetchBtcCandles(coinPair, timeframe, start, end, candles);
        List<Candle> btcH1MacroCandles = (effectiveEntryFilter != null && effectiveEntryFilter.blockBtcBearMacro())
                ? fetchBtcH1MacroCandles(start, end)
                : null;

        BacktestConfig config = BacktestConfig.builder()
                .strategyName(strategyType)
                .coinPair(coinPair)
                .timeframe(timeframe)
                .startDate(start)
                .endDate(end)
                .initialCapital(initialCapital != null ? initialCapital : DEFAULT_CAPITAL)
                .slippagePct(slippagePct != null ? slippagePct : DEFAULT_SLIPPAGE)
                .feePct(feePct != null ? feePct : DEFAULT_FEE)
                .strategyParams(strategyParams != null ? strategyParams : Map.of())
                .exitRuleConfig(riskManagementService.getExitRuleConfig())
                .maxHoldHours(maxHoldHours != null ? maxHoldHours : BACKTEST_MAX_HOLD_HOURS)
                .stopLossPct(stopLossPct)
                .strategySignalExitEnabled(SignalExitGate.resolveEnabled(
                        strategyType, signalExitEnabled, strategySignalExitEnabled))
                .dynamicEntryProfile(Boolean.TRUE.equals(dynamicEntryProfile))
                .profitTrailingProfile(profitTrailingProfile)
                .entryFilterProfile(effectiveEntryFilter)
                .entryFilterBtcH1Candles(btcH1MacroCandles)
                .volTargetProfile(effectiveVolTarget)
                .btcCandles(btcCandles)
                .build();

        WalkForwardTestRunner.WalkForwardResult wfResult = walkForwardRunner.run(config, candles, inSampleRatio, windowCount);

        // 응답 구성 (날짜 포함)
        List<Map<String, Object>> windowMaps = wfResult.getWindows().stream()
                .map(BacktestService::windowToMap).toList();

        Map<String, Object> response = new HashMap<>();
        response.put("windows", windowMaps);
        response.put("overfittingScore", wfResult.getOverfittingScore());
        // 판정식 표시 — 이전 식(누적 수익률 비교) 점수도 감사용으로 함께 남긴다 (리뷰 12차)
        response.put("rawOverfittingScore", wfResult.getRawOverfittingScore());
        response.put("scoreMethod", wfResult.getScoreMethod());
        response.put("verdict", wfResult.getVerdict());
        response.put("dropRateSamples", wfResult.getDropRateSamples());
        response.put("oosProfitable", wfResult.isOosProfitable());
        response.put("promotionEligible", wfResult.isPromotionEligible());
        response.put("eligibilityReason", wfResult.getEligibilityReason());
        response.put("mode", wfResult.getMode() != null ? wfResult.getMode().name() : "ROLLING");
        response.put("aggregatedOutSample", wfResult.getAggregatedOutSampleMetrics() != null
                ? metricsToMap(wfResult.getAggregatedOutSampleMetrics()) : null);
        response.put("strategyType", strategyType);
        response.put("coinPair", coinPair);
        response.put("timeframe", timeframe);
        response.put("inSampleRatio", inSampleRatio);
        response.put("windowCount", windowCount);

        // DB 저장 — 연산 완료 후 짧은 단일 트랜잭션으로 결과 JSON 포함 일괄 INSERT
        BacktestRunEntity runEntity = persistWalkForwardResult(config, response);
        response.put("id", runEntity.getId());
        response.put("createdAt", runEntity.getCreatedAt() != null ? runEntity.getCreatedAt().toString() : null);

        return response;
    }

    @Transactional(readOnly = true)
    public Map<String, Object> getBacktestResult(Long id) {
        BacktestRunEntity run = backtestRunRepository.findById(id)
                .orElseThrow(() -> new IllegalArgumentException("백테스트 결과 없음: id=" + id));
        BacktestMetricsEntity metrics = backtestMetricsRepository.findByBacktestRunIdAndSegment(id, "FULL")
                .orElse(null);

        Map<String, Object> result = new HashMap<>();
        result.put("id", run.getId());
        result.put("strategyType", run.getStrategyName());
        result.put("coinPair", run.getCoinPair());
        result.put("timeframe", run.getTimeframe());
        result.put("startDate", run.getStartDate());
        result.put("endDate", run.getEndDate());
        result.put("initialCapital", run.getInitialCapital());
        result.put("status", "COMPLETED");
        result.put("createdAt", run.getCreatedAt());
        result.put("configJson", run.getConfigJson());
        if (metrics != null) {
            result.put("metrics", entityToMetricsMap(metrics));
        }
        return result;
    }

    @Transactional(readOnly = true)
    public List<Map<String, Object>> listBacktests() {
        return backtestRunRepository.findAllByOrderByCreatedAtDesc().stream()
                .filter(run -> !Boolean.TRUE.equals(run.getIsWalkForward()))
                .map(run -> {
                    Map<String, Object> map = new HashMap<>();
                    map.put("id", run.getId());
                    map.put("strategyType", run.getStrategyName());
                    map.put("coinPair", run.getCoinPair());
                    map.put("timeframe", run.getTimeframe());
                    map.put("startDate", run.getStartDate());
                    map.put("endDate", run.getEndDate());
                    map.put("initialCapital", run.getInitialCapital());
                    map.put("status", "COMPLETED");
                    map.put("createdAt", run.getCreatedAt());
                    map.put("configJson", run.getConfigJson());
                    backtestMetricsRepository.findByBacktestRunIdAndSegment(run.getId(), "FULL")
                            .ifPresent(m -> map.put("metrics", entityToMetricsMap(m)));
                    return map;
                })
                .toList();
    }

    @Transactional(readOnly = true)
    public List<Map<String, Object>> listWalkForwardHistory() {
        return backtestRunRepository.findAllByOrderByCreatedAtDesc().stream()
                .filter(run -> Boolean.TRUE.equals(run.getIsWalkForward()))
                .map(run -> {
                    Map<String, Object> map = new HashMap<>();
                    map.put("id", run.getId());
                    map.put("strategyType", run.getStrategyName());
                    map.put("coinPair", run.getCoinPair());
                    map.put("timeframe", run.getTimeframe());
                    map.put("startDate", run.getStartDate());
                    map.put("endDate", run.getEndDate());
                    map.put("createdAt", run.getCreatedAt());
                    map.put("configJson", run.getConfigJson());
                    if (run.getWfResultJson() != null) {
                        Map<String, Object> wfJson = run.getWfResultJson();
                        String verdict = wfJson.get("verdict") != null ? wfJson.get("verdict").toString() : null;
                        Object aggObj = wfJson.get("aggregatedOutSample");
                        map.put("overfittingScore", wfJson.get("overfittingScore"));
                        map.put("verdict", verdict);
                        map.put("windowCount", wfJson.get("windowCount"));
                        map.put("inSampleRatio", wfJson.get("inSampleRatio"));
                        map.put("windows", wfJson.get("windows"));
                        map.put("aggregatedOutSample", aggObj);
                        if (wfJson.containsKey("dropRateSamples")) {
                            map.put("dropRateSamples", wfJson.get("dropRateSamples"));
                        }
                        if (wfJson.containsKey("promotionEligible") && wfJson.containsKey("oosProfitable")) {
                            map.put("oosProfitable", wfJson.get("oosProfitable"));
                            map.put("promotionEligible", wfJson.get("promotionEligible"));
                            map.put("eligibilityReason", wfJson.get("eligibilityReason"));
                        } else {
                            // 과거 저장본은 별도 마이그레이션 없이 verdict + aggregatedOutSample 로 즉석 판정
                            WalkForwardTestRunner.PromotionEligibility eligibility =
                                    evaluateEligibilityFromJson(verdict, aggObj);
                            map.put("oosProfitable", eligibility.oosProfitable());
                            map.put("promotionEligible", eligibility.promotionEligible());
                            map.put("eligibilityReason", eligibility.reason());
                        }
                    }
                    return map;
                })
                .toList();
    }

    /**
     * 백테스트 단건 삭제. 연관된 metrics, trades 함께 삭제.
     * 존재하지 않는 id면 IllegalArgumentException 발생.
     */
    @Transactional
    public void deleteBacktest(Long id) {
        if (!backtestRunRepository.existsById(id)) {
            throw new IllegalArgumentException("백테스트 결과 없음: id=" + id);
        }
        backtestTradeRepository.deleteByBacktestRunId(id);
        backtestMetricsRepository.deleteByBacktestRunId(id);
        backtestRunRepository.deleteById(id);
        log.info("백테스트 삭제 완료: id={}", id);
    }

    /**
     * 백테스트 다건 삭제. 존재하지 않는 id는 무시.
     */
    @Transactional
    public void bulkDeleteBacktests(List<Long> ids) {
        backtestTradeRepository.deleteByBacktestRunIdIn(ids);
        backtestMetricsRepository.deleteByBacktestRunIdIn(ids);
        backtestRunRepository.deleteAllByIdInBatch(ids);
        log.info("백테스트 다건 삭제 완료: ids={}", ids);
    }

    @Transactional(readOnly = true)
    public List<Map<String, Object>> compareBacktests(List<Long> ids) {
        return backtestRunRepository.findByIdIn(ids).stream()
                .map(run -> {
                    Map<String, Object> map = new HashMap<>();
                    map.put("id",           run.getId());
                    map.put("strategyType", run.getStrategyName());
                    map.put("coinPair",     run.getCoinPair());
                    map.put("timeframe",    run.getTimeframe());
                    map.put("startDate",    run.getStartDate());
                    map.put("endDate",      run.getEndDate());
                    map.put("status",       "COMPLETED");
                    backtestMetricsRepository
                            .findByBacktestRunIdAndSegment(run.getId(), "FULL")
                            .ifPresent(m -> map.put("metrics", entityToMetricsMap(m)));
                    return map;
                })
                .toList();
    }

    /**
     * 사용자가 선택한 전략 목록 × 단일 코인 백테스트 비교표를 반환한다.
     * 각 결과는 DB에 저장되며, totalReturn 내림차순으로 정렬된다.
     * 전략별로 독립 트랜잭션 사용 — 한 전략 저장 실패가 다른 전략 결과에 영향을 주지 않는다.
     */
    public List<Map<String, Object>> runMultiStrategyBacktest(
            List<String> strategyTypes, String coinPair, String timeframe,
            LocalDate startDate, LocalDate endDate,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct) {

        Instant start = startDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
        Instant end   = endDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();

        BigDecimal capital  = initialCapital != null ? initialCapital : DEFAULT_CAPITAL;
        BigDecimal slippage = slippagePct    != null ? slippagePct    : DEFAULT_SLIPPAGE;
        BigDecimal fee      = feePct         != null ? feePct         : DEFAULT_FEE;

        List<CandleDataEntity> entities = candleDataRepository.findCandles(coinPair, timeframe, start, end);
        if (entities.size() < 30) {
            throw new IllegalArgumentException("데이터 부족: " + entities.size() + "건 (최소 30건 필요)");
        }

        List<Candle> candles = toCandles(entities);
        List<Candle> btcCandles = fetchBtcCandles(coinPair, timeframe, start, end, candles);

        List<Map<String, Object>> results = new java.util.ArrayList<>();

        for (String strategyName : strategyTypes) {
            try {
                BacktestConfig config = BacktestConfig.builder()
                        .strategyName(strategyName)
                        .coinPair(coinPair)
                        .timeframe(timeframe)
                        .startDate(start)
                        .endDate(end)
                        .initialCapital(capital)
                        .slippagePct(slippage)
                        .feePct(fee)
                        .strategyParams(Map.of())
                        .exitRuleConfig(riskManagementService.getExitRuleConfig())
                        .maxHoldHours(BACKTEST_MAX_HOLD_HOURS)
                        .strategySignalExitEnabled(SignalExitGate.resolveEnabled(
                                strategyName, null, strategySignalExitEnabled))
                        .btcCandles(btcCandles)
                        .build();

                BacktestResult result = runStrategy(config, candles);
                PerformanceReport metrics = result.getMetrics();

                // 전략별 독립 트랜잭션 — 저장 실패가 다른 전략 결과를 오염시키지 않음
                Long savedId = persistBacktestResult(config, result);

                Map<String, Object> row = new java.util.LinkedHashMap<>();
                row.put("id",           savedId);
                row.put("strategy",     strategyName);
                row.put("coinPair",     coinPair);
                row.put("totalReturn",  metrics.getTotalReturnPct());
                row.put("winRate",      metrics.getWinRatePct());
                row.put("maxDrawdown",  metrics.getMddPct());
                row.put("sharpe",       metrics.getSharpeRatio());
                row.put("sortino",      metrics.getSortinoRatio());
                row.put("calmar",       metrics.getCalmarRatio());
                row.put("totalTrades",  metrics.getTotalTrades());
                row.put("winLossRatio", metrics.getWinLossRatio());
                results.add(row);

                log.info("다중전략 백테스트 완료: {} {} → 수익률={}, 승률={}, MDD={}",
                        strategyName, coinPair,
                        metrics.getTotalReturnPct(), metrics.getWinRatePct(), metrics.getMddPct());

            } catch (Exception e) {
                log.error("다중전략 백테스트 실패: {} {} — {}", strategyName, coinPair, e.getMessage());
                Map<String, Object> row = new java.util.LinkedHashMap<>();
                row.put("strategy", strategyName);
                row.put("coinPair", coinPair);
                row.put("error",    e.getMessage());
                results.add(row);
            }
        }

        results.sort(BY_TOTAL_RETURN);

        return results;
    }

    /**
     * 전략 10종 × 지정 코인 목록을 일괄 백테스트하여 성과 비교표를 반환한다.
     * 각 결과는 DB에도 저장된다.
     * 정렬 기준: totalReturn 내림차순
     */
    public List<Map<String, Object>> runBulkBacktest(
            List<String> coins, String timeframe,
            LocalDate startDate, LocalDate endDate,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct) {

        Instant start = startDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
        Instant end   = endDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();

        BigDecimal capital   = initialCapital != null ? initialCapital : DEFAULT_CAPITAL;
        BigDecimal slippage  = slippagePct    != null ? slippagePct    : DEFAULT_SLIPPAGE;
        BigDecimal fee       = feePct         != null ? feePct         : DEFAULT_FEE;

        List<String> strategyNames = new java.util.ArrayList<>(StrategyRegistry.getAll().keySet());
        List<Map<String, Object>> results = new java.util.ArrayList<>();

        for (String coin : coins) {
            List<CandleDataEntity> entities = candleDataRepository.findCandles(coin, timeframe, start, end);
            if (entities.size() < 30) {
                log.warn("벌크 백테스트 건너뜀: {} {} 데이터 부족 ({}건)", coin, timeframe, entities.size());
                continue;
            }

            List<Candle> candles = toCandles(entities);
            List<Candle> btcCandles = fetchBtcCandles(coin, timeframe, start, end, candles);

            for (String strategyName : strategyNames) {
                try {
                    BacktestConfig config = BacktestConfig.builder()
                            .strategyName(strategyName)
                            .coinPair(coin)
                            .timeframe(timeframe)
                            .startDate(start)
                            .endDate(end)
                            .initialCapital(capital)
                            .slippagePct(slippage)
                            .feePct(fee)
                            .strategyParams(Map.of())
                            .exitRuleConfig(riskManagementService.getExitRuleConfig())
                            .maxHoldHours(BACKTEST_MAX_HOLD_HOURS)
                            .strategySignalExitEnabled(SignalExitGate.resolveEnabled(
                                strategyName, null, strategySignalExitEnabled))
                            .btcCandles(btcCandles)
                            .build();

                    BacktestResult result = runStrategy(config, candles);
                    PerformanceReport metrics = result.getMetrics();

                    Long savedId = persistBacktestResult(config, result);

                    Map<String, Object> row = new java.util.LinkedHashMap<>();
                    row.put("id",          savedId);
                    row.put("coin",        coin);
                    row.put("strategy",    strategyName);
                    row.put("totalReturn", metrics.getTotalReturnPct());
                    row.put("winRate",     metrics.getWinRatePct());
                    row.put("maxDrawdown", metrics.getMddPct());
                    row.put("sharpe",      metrics.getSharpeRatio());
                    row.put("sortino",     metrics.getSortinoRatio());
                    row.put("calmar",      metrics.getCalmarRatio());
                    row.put("totalTrades", metrics.getTotalTrades());
                    row.put("winLossRatio",metrics.getWinLossRatio());
                    results.add(row);

                    log.info("벌크 백테스트 완료: {} {} → 수익률={}, 승률={}, MDD={}",
                            coin, strategyName,
                            metrics.getTotalReturnPct(), metrics.getWinRatePct(), metrics.getMddPct());

                } catch (Exception e) {
                    log.error("벌크 백테스트 실패: {} {} — {}", coin, strategyName, e.getMessage());
                    Map<String, Object> row = new java.util.LinkedHashMap<>();
                    row.put("coin",     coin);
                    row.put("strategy", strategyName);
                    row.put("error",    e.getMessage());
                    results.add(row);
                }
            }
        }

        // totalReturn 내림차순 정렬 (에러 행은 맨 뒤)
        results.sort(BY_TOTAL_RETURN);

        return results;
    }

    /**
     * 선택 코인 × 선택 전략 배치 백테스트.
     * 모든 (coinPair × strategyType) 조합에 대해 독립 실행 후 totalReturn 내림차순으로 반환한다.
     */
    public List<Map<String, Object>> runBatchBacktest(
            List<String> coinPairs, List<String> strategyTypes, String timeframe,
            LocalDate startDate, LocalDate endDate,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct) {
        return runBatchBacktest(coinPairs, strategyTypes, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct, null, null, null);
    }

    /**
     * 다수 코인 × 다수 전략 배치 백테스트 실행 (청산 오버라이드 지원).
     *
     * <p>{@code maxHoldHours}, {@code stopLossPct}, {@code signalExitEnabled} 가 모두 null이면
     * 기존 v6 기본값(maxHoldHours=24, 기본 SL 하한 5%, 전역/전략 기본 SELL 정책)과 완전히 동일하게 동작한다.</p>
     */
    public List<Map<String, Object>> runBatchBacktest(
            List<String> coinPairs, List<String> strategyTypes, String timeframe,
            LocalDate startDate, LocalDate endDate,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct,
            Integer maxHoldHours, BigDecimal stopLossPct, Boolean signalExitEnabled) {
        return runBatchBacktest(coinPairs, strategyTypes, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct,
                maxHoldHours, stopLossPct, signalExitEnabled, null);
    }

    /**
     * 다수 코인 × 다수 전략 배치 백테스트 실행 (청산 오버라이드·옵트인 이익 트레일링 지원).
     */
    public List<Map<String, Object>> runBatchBacktest(
            List<String> coinPairs, List<String> strategyTypes, String timeframe,
            LocalDate startDate, LocalDate endDate,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct,
            Integer maxHoldHours, BigDecimal stopLossPct, Boolean signalExitEnabled,
            ProfitTrailingProfile profitTrailingProfile) {
        return runBatchBacktest(coinPairs, strategyTypes, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct, maxHoldHours, stopLossPct, signalExitEnabled,
                profitTrailingProfile, null);
    }

    /**
     * 다수 코인 × 다수 전략 배치 백테스트 실행 (청산 오버라이드·옵트인 이익 트레일링·옵트인 진입 품질 필터 지원).
     */
    public List<Map<String, Object>> runBatchBacktest(
            List<String> coinPairs, List<String> strategyTypes, String timeframe,
            LocalDate startDate, LocalDate endDate,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct,
            Integer maxHoldHours, BigDecimal stopLossPct, Boolean signalExitEnabled,
            ProfitTrailingProfile profitTrailingProfile,
            EntryFilterProfile entryFilterProfile) {
        return runBatchBacktest(coinPairs, strategyTypes, timeframe, startDate, endDate,
                initialCapital, slippagePct, feePct, maxHoldHours, stopLossPct, signalExitEnabled,
                profitTrailingProfile, entryFilterProfile, null);
    }

    /**
     * 다수 코인 × 다수 전략 배치 백테스트 실행 (옵트인 역변동성 포지션 사이징 포함).
     */
    public List<Map<String, Object>> runBatchBacktest(
            List<String> coinPairs, List<String> strategyTypes, String timeframe,
            LocalDate startDate, LocalDate endDate,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct,
            Integer maxHoldHours, BigDecimal stopLossPct, Boolean signalExitEnabled,
            ProfitTrailingProfile profitTrailingProfile,
            EntryFilterProfile entryFilterProfile,
            VolTargetProfile volTargetProfile) {

        Instant start = startDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
        Instant end   = endDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();

        BigDecimal capital  = initialCapital != null ? initialCapital : DEFAULT_CAPITAL;
        BigDecimal slippage = slippagePct    != null ? slippagePct    : DEFAULT_SLIPPAGE;
        BigDecimal fee      = feePct         != null ? feePct         : DEFAULT_FEE;
        int effectiveMaxHoldHours = maxHoldHours != null ? maxHoldHours : BACKTEST_MAX_HOLD_HOURS;
        EntryFilterProfile effectiveEntryFilter = EntryFilterProfile.normalize(entryFilterProfile);
        VolTargetProfile effectiveVolTarget = VolTargetProfile.normalize(volTargetProfile);
        List<Candle> btcH1MacroCandles = (effectiveEntryFilter != null && effectiveEntryFilter.blockBtcBearMacro())
                ? fetchBtcH1MacroCandles(start, end)
                : null;

        List<Map<String, Object>> results = new java.util.ArrayList<>();

        for (String coinPair : coinPairs) {
            List<CandleDataEntity> entities = candleDataRepository.findCandles(coinPair, timeframe, start, end);
            if (entities.size() < 30) {
                log.warn("배치 백테스트 건너뜀: {} {} 데이터 부족 ({}건)", coinPair, timeframe, entities.size());
                continue;
            }

            List<Candle> candles = toCandles(entities);
            List<Candle> btcCandles = fetchBtcCandles(coinPair, timeframe, start, end, candles);

            for (String strategyName : strategyTypes) {
                try {
                    BacktestConfig config = BacktestConfig.builder()
                            .strategyName(strategyName)
                            .coinPair(coinPair)
                            .timeframe(timeframe)
                            .startDate(start)
                            .endDate(end)
                            .initialCapital(capital)
                            .slippagePct(slippage)
                            .feePct(fee)
                            .strategyParams(Map.of())
                            .exitRuleConfig(riskManagementService.getExitRuleConfig())
                            .maxHoldHours(effectiveMaxHoldHours)
                            .stopLossPct(stopLossPct)
                            .strategySignalExitEnabled(SignalExitGate.resolveEnabled(
                                strategyName, signalExitEnabled, strategySignalExitEnabled))
                            .profitTrailingProfile(profitTrailingProfile)
                            .entryFilterProfile(effectiveEntryFilter)
                            .entryFilterBtcH1Candles(btcH1MacroCandles)
                            .volTargetProfile(effectiveVolTarget)
                            .btcCandles(btcCandles)
                            .build();

                    BacktestResult result = runStrategy(config, candles);
                    PerformanceReport metrics = result.getMetrics();

                    Long savedId = persistBacktestResult(config, result);

                    Map<String, Object> row = new java.util.LinkedHashMap<>();
                    row.put("id",          savedId);
                    row.put("coinPair",    coinPair);
                    row.put("strategy",    strategyName);
                    row.put("totalReturn", metrics.getTotalReturnPct());
                    row.put("winRate",     metrics.getWinRatePct());
                    row.put("maxDrawdown", metrics.getMddPct());
                    row.put("sharpe",      metrics.getSharpeRatio());
                    row.put("sortino",     metrics.getSortinoRatio());
                    row.put("totalTrades", metrics.getTotalTrades());
                    row.put("winLossRatio",metrics.getWinLossRatio());
                    results.add(row);

                    log.info("배치 백테스트 완료: {} {} → 수익률={}, 승률={}, MDD={}",
                            strategyName, coinPair,
                            metrics.getTotalReturnPct(), metrics.getWinRatePct(), metrics.getMddPct());

                } catch (Exception e) {
                    log.error("배치 백테스트 실패: {} {} — {}", strategyName, coinPair, e.getMessage());
                    Map<String, Object> row = new java.util.LinkedHashMap<>();
                    row.put("coinPair",  coinPair);
                    row.put("strategy",  strategyName);
                    row.put("error",     e.getMessage());
                    results.add(row);
                }
            }
        }

        results.sort(BY_TOTAL_RETURN);

        return results;
    }

    /**
     * MACD 파라미터 그리드 서치 (고속 O(n) 버전).
     * fastPeriod × slowPeriod 조합을 전수 탐색하여 성과 비교표를 반환한다.
     * BacktestEngine(O(n²)) 대신 MACD 시리즈를 한 번만 계산하는 경량 루프를 사용한다.
     * 결과는 DB에 저장하지 않고 메모리에서 Sharpe Ratio 내림차순으로 반환한다.
     */
    public List<Map<String, Object>> runMacdGridSearch(
            List<String> coins, String timeframe,
            LocalDate startDate, LocalDate endDate,
            int fastMin, int fastMax, int slowMin, int slowMax, int signalPeriod,
            BigDecimal initialCapital, BigDecimal slippagePct, BigDecimal feePct) {

        Instant start = startDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();
        Instant end   = endDate.atStartOfDay(ZoneId.of("Asia/Seoul")).toInstant();

        double capital  = (initialCapital != null ? initialCapital : new BigDecimal("10000000")).doubleValue();
        double slippage = (slippagePct    != null ? slippagePct    : new BigDecimal("0.1")).doubleValue() / 100.0;
        double fee      = (feePct         != null ? feePct         : new BigDecimal("0.05")).doubleValue() / 100.0;

        List<Map<String, Object>> results = new java.util.ArrayList<>();

        for (String coin : coins) {
            List<CandleDataEntity> entities = candleDataRepository.findCandles(coin, timeframe, start, end);
            if (entities.size() < 50) {
                log.warn("MACD 그리드 서치 건너뜀: {} {} 데이터 부족 ({}건)", coin, timeframe, entities.size());
                continue;
            }

            // close, open 배열로 변환 (primitive double = BigDecimal보다 수십 배 빠름)
            int n = entities.size();
            double[] closes = new double[n];
            double[] opens  = new double[n];
            for (int i = 0; i < n; i++) {
                closes[i] = entities.get(i).getClose().doubleValue();
                opens[i]  = entities.get(i).getOpen().doubleValue();
            }

            int comboCnt = 0;
            for (int fast = fastMin; fast <= fastMax; fast++) {
                for (int slow = slowMin; slow <= slowMax; slow++) {
                    if (fast >= slow) continue;

                    // ── MACD 시리즈 한 번만 계산 (O(n)) ──────────────────────────
                    int warmup = slow + signalPeriod + 1;
                    if (n < warmup) continue;

                    double[] macdLine   = new double[n];
                    double[] signalLine = new double[n];

                    double kFast = 2.0 / (fast + 1);
                    double kSlow = 2.0 / (slow + 1);
                    double kSig  = 2.0 / (signalPeriod + 1);

                    // 초기 EMA = SMA(첫 period개)
                    double emaFast = 0, emaSlow = 0;
                    for (int i = 0; i < fast; i++) emaFast += closes[i];
                    emaFast /= fast;
                    for (int i = 0; i < slow; i++) emaSlow += closes[i];
                    emaSlow /= slow;
                    for (int i = fast; i < slow; i++) emaFast = closes[i] * kFast + emaFast * (1 - kFast);
                    macdLine[slow - 1] = emaFast - emaSlow;

                    for (int i = slow; i < n; i++) {
                        emaFast = closes[i] * kFast + emaFast * (1 - kFast);
                        emaSlow = closes[i] * kSlow + emaSlow * (1 - kSlow);
                        macdLine[i] = emaFast - emaSlow;
                    }

                    // Signal EMA (slow-1 ~ n-1 구간의 macdLine으로 계산)
                    double sigEma = 0;
                    for (int i = slow - 1; i < slow - 1 + signalPeriod; i++) sigEma += macdLine[i];
                    sigEma /= signalPeriod;
                    signalLine[slow - 1 + signalPeriod - 1] = sigEma;
                    for (int i = slow - 1 + signalPeriod; i < n; i++) {
                        sigEma = macdLine[i] * kSig + sigEma * (1 - kSig);
                        signalLine[i] = sigEma;
                    }

                    // ── 경량 백테스트 루프 (O(n)) ──────────────────────────────────
                    double cash = capital;
                    double qty  = 0.0;
                    double entryPrice = 0.0;
                    int wins = 0, losses = 0, trades = 0;
                    double peakCapital = capital;
                    double maxDd = 0.0;
                    List<Double> dailyReturns = new java.util.ArrayList<>();
                    double prevPortfolio = capital;

                    for (int i = warmup; i < n - 1; i++) {
                        boolean prevAbove = macdLine[i - 1] > signalLine[i - 1];
                        boolean currAbove = macdLine[i]     > signalLine[i];

                        // 골든크로스: BUY
                        if (currAbove && !prevAbove && macdLine[i] > 0 && qty == 0.0) {
                            double execPrice = opens[i + 1] * (1 + slippage);
                            qty = cash / execPrice * (1 - fee);
                            entryPrice = execPrice;
                            cash = 0.0;
                            trades++;
                        }
                        // 데드크로스: SELL
                        else if (!currAbove && prevAbove && macdLine[i] < 0 && qty > 0.0) {
                            double execPrice = opens[i + 1] * (1 - slippage);
                            double proceeds = qty * execPrice * (1 - fee);
                            if (proceeds > entryPrice * (qty / (1 - fee))) wins++; else losses++;
                            cash = proceeds;
                            qty = 0.0;
                        }

                        double portfolio = cash + qty * closes[i];
                        double ret = prevPortfolio > 0 ? (portfolio - prevPortfolio) / prevPortfolio : 0;
                        dailyReturns.add(ret);
                        prevPortfolio = portfolio;
                        if (portfolio > peakCapital) peakCapital = portfolio;
                        double dd = peakCapital > 0 ? (peakCapital - portfolio) / peakCapital : 0;
                        if (dd > maxDd) maxDd = dd;
                    }

                    // 미청산 포지션 강제 청산
                    if (qty > 0.0) {
                        cash = qty * closes[n - 1] * (1 - fee);
                        qty = 0.0;
                    }

                    double finalCapital = cash;
                    double totalReturn  = (finalCapital - capital) / capital * 100.0;
                    int winRate = trades > 0 ? (int) Math.round((double) wins / trades * 100) : 0;

                    // Sharpe (연율화: H1 기준 × √8760)
                    double meanRet = dailyReturns.stream().mapToDouble(d -> d).average().orElse(0);
                    double stdRet  = Math.sqrt(dailyReturns.stream()
                            .mapToDouble(d -> (d - meanRet) * (d - meanRet)).average().orElse(0));
                    double sharpe = stdRet > 0 ? meanRet / stdRet * Math.sqrt(8760) : 0;

                    Map<String, Object> row = new java.util.LinkedHashMap<>();
                    row.put("coin",         coin);
                    row.put("fastPeriod",   fast);
                    row.put("slowPeriod",   slow);
                    row.put("signalPeriod", signalPeriod);
                    row.put("totalReturn",  Math.round(totalReturn * 100.0) / 100.0);
                    row.put("winRate",      winRate);
                    row.put("maxDrawdown",  Math.round(maxDd * 10000.0) / 100.0);
                    row.put("sharpe",       Math.round(sharpe * 100.0) / 100.0);
                    row.put("totalTrades",  trades);
                    row.put("wins",         wins);
                    row.put("losses",       losses);
                    results.add(row);
                    comboCnt++;
                }
            }
            log.info("MACD 그리드 서치 완료: {} — {}건 조합 처리", coin, comboCnt);
        }

        // Sharpe 내림차순 정렬
        results.sort((a, b) -> {
            Double sa = (Double) a.getOrDefault("sharpe", null);
            Double sb = (Double) b.getOrDefault("sharpe", null);
            if (sa == null && sb == null) return 0;
            if (sa == null) return 1;
            if (sb == null) return -1;
            return Double.compare(sb, sa);
        });

        return results;
    }

    /**
     * 백테스트 결과(실행·지표·체결 내역)를 짧은 단일 트랜잭션으로 저장한다.
     *
     * <p>CPU 연산 구간과 DB 쓰기 트랜잭션을 분리해, 장시간 백테스트 중 HikariCP 커넥션 점유와
     * {@code Apparent connection leak detected} 경고를 방지한다.</p>
     */
    private Long persistBacktestResult(BacktestConfig config, BacktestResult result) {
        TransactionTemplate tx = new TransactionTemplate(transactionManager);
        return tx.execute(status -> {
            BacktestRunEntity runEntity = saveRun(config, false, null);
            saveMetrics(runEntity.getId(), result.getMetrics());
            saveTrades(runEntity.getId(), result.getTrades());
            return runEntity.getId();
        });
    }

    /**
     * Walk-Forward 결과를 짧은 단일 트랜잭션으로 저장한다.
     *
     * <p>Walk-Forward CPU 연산 중 DB 커넥션을 점유하지 않도록 연산이 완료된 직후에만 트랜잭션을 열고
     * {@code wfResultJson}을 포함한 단일 INSERT로 저장한다. 호출자가 반환된 응답 맵에 {@code id}·
     * {@code createdAt}을 추가하더라도 저장용 페이로드가 변이되지 않도록 얕은 복사본을 기록한다.</p>
     */
    private BacktestRunEntity persistWalkForwardResult(BacktestConfig config, Map<String, Object> wfResultPayload) {
        TransactionTemplate tx = new TransactionTemplate(transactionManager);
        Map<String, Object> snapshot = new HashMap<>(wfResultPayload);
        return tx.execute(status -> saveRun(config, true, snapshot));
    }

    /** {@code configJson} 내에 커스텀 청산 오버라이드를 기록하는 예약 키 — 게이트가 기본값 실행과 구분하는 데 사용한다. */
    public static final String CONFIG_EXIT_OVERRIDES_KEY = "_exitOverrides";

    private BacktestRunEntity saveRun(BacktestConfig config, boolean isWalkForward, Map<String, Object> wfResultJson) {
        BacktestRunEntity entity = BacktestRunEntity.builder()
                .strategyName(config.getStrategyName())
                .coinPair(config.getCoinPair())
                .timeframe(config.getTimeframe())
                .startDate(config.getStartDate())
                .endDate(config.getEndDate())
                .initialCapital(config.getInitialCapital())
                .slippagePct(config.getSlippagePct())
                .feePct(config.getFeePct())
                .configJson(buildPersistedConfigJson(config))
                .isWalkForward(isWalkForward)
                // 어떤 청산 규칙으로 돌았는지 기록한다 — 게이트가 구버전 근거를 걸러낼 수 있는 유일한 단서.
                // 코드에서 읽으므로 규칙을 바꾸고 상수만 올리면 자동으로 새 값이 남는다.
                .exitRulesVersion(ExitRuleFormula.BACKTEST_RULESET_VERSION)
                .wfResultJson(wfResultJson)
                .build();
        return backtestRunRepository.save(entity);
    }

    /**
     * 기본 v6 청산 규칙에서 벗어난 오버라이드(maxHoldHours ≠ 24, stopLossPct, signalExitEnabled, profitTrailing)가
     * 하나라도 있으면 {@code _exitOverrides} 키에 기록한다.
     * 모두 기본값이면 {@code config.getStrategyParams()}를 그대로 반환해 과거 v6 행과 동일 구조를 유지한다.
     */
    private Map<String, Object> buildPersistedConfigJson(BacktestConfig config) {
        Map<String, Object> overrides = new java.util.LinkedHashMap<>();
        if (config.getMaxHoldHours() != null && !config.getMaxHoldHours().equals(BACKTEST_MAX_HOLD_HOURS)) {
            overrides.put("maxHoldHours", config.getMaxHoldHours());
        }
        if (config.getStopLossPct() != null) {
            overrides.put("stopLossPct", config.getStopLossPct().stripTrailingZeros().toPlainString());
        }
        boolean defaultSignalExit = SignalExitGate.resolveEnabled(
                config.getStrategyName(), null, this.strategySignalExitEnabled);
        if (config.getStrategySignalExitEnabled() != null
                && config.getStrategySignalExitEnabled().booleanValue() != defaultSignalExit) {
            overrides.put("signalExitEnabled", config.getStrategySignalExitEnabled());
        }
        if (config.getProfitTrailingProfile() != null) {
            overrides.put("profitTrailing", config.getProfitTrailingProfile().toMap());
        }
        EntryFilterProfile effectiveEntryFilter = resolveEffectiveEntryFilter(
                config.getEntryFilterProfile(), config.getStrategyParams());
        if (effectiveEntryFilter != null) {
            overrides.put("entryFilter", effectiveEntryFilter.toMap());
        }
        VolTargetProfile effectiveVolTarget = resolveEffectiveVolTarget(
                config.getVolTargetProfile(), config.getStrategyParams());
        if (effectiveVolTarget != null) {
            overrides.put("volTarget", effectiveVolTarget.toMap());
        }
        if (config.isDynamicEntryProfile()) {
            overrides.put("dynamicEntryProfile", true);
        }
        if (overrides.isEmpty()) {
            return config.getStrategyParams();
        }
        Map<String, Object> merged = new java.util.LinkedHashMap<>();
        if (config.getStrategyParams() != null) {
            merged.putAll(config.getStrategyParams());
        }
        merged.put(CONFIG_EXIT_OVERRIDES_KEY, overrides);
        return merged;
    }

    private void saveMetrics(Long runId, PerformanceReport report) {
        BacktestMetricsEntity entity = BacktestMetricsEntity.builder()
                .backtestRunId(runId)
                .totalReturnPct(report.getTotalReturnPct())
                .winRatePct(report.getWinRatePct())
                .mddPct(report.getMddPct())
                .sharpeRatio(report.getSharpeRatio())
                .sortinoRatio(report.getSortinoRatio())
                .calmarRatio(report.getCalmarRatio())
                .winLossRatio(report.getWinLossRatio())
                .recoveryFactor(report.getRecoveryFactor())
                .profitFactor(report.getProfitFactor())
                .expectancyPct(report.getExpectancyPct())
                .totalTrades(report.getTotalTrades())
                .winningTrades(report.getWinningTrades())
                .losingTrades(report.getLosingTrades())
                .avgProfitPct(report.getAvgProfitPct())
                .avgLossPct(report.getAvgLossPct())
                .maxConsecutiveLoss(report.getMaxConsecutiveLoss())
                .monthlyReturnsJson(report.getMonthlyReturns())
                .segment(report.getSegment())
                .build();
        backtestMetricsRepository.save(entity);
    }

    private void saveTrades(Long runId, List<TradeRecord> trades) {
        List<BacktestTradeEntity> entities = trades.stream()
                .map(t -> BacktestTradeEntity.builder()
                        .backtestRunId(runId)
                        .side(t.getSide().name())
                        .price(t.getPrice())
                        .quantity(t.getQuantity())
                        .fee(t.getFee())
                        .slippage(t.getSlippage())
                        .pnl(t.getPnl())
                        .cumulativePnl(t.getCumulativePnl())
                        .signalReason(t.getSignalReason())
                        .marketRegime(t.getMarketRegime())
                        .executedAt(t.getExecutedAt())
                        .build())
                .toList();
        backtestTradeRepository.saveAll(entities);
    }

    private Map<String, Object> buildResponse(Long id, BacktestResult result) {
        Map<String, Object> response = new HashMap<>();
        response.put("id", id);
        response.put("status", "COMPLETED");
        response.put("metrics", metricsToMap(result.getMetrics()));
        // 미청산 포지션 mark-to-market — "청산 성과"와 별개로 "미청산 유지 성과"를 노출
        response.put("unrealizedPnl", result.getUnrealizedPnl());
        response.put("openPositionValue", result.getOpenPositionValue());
        response.put("finalEquity", result.getFinalEquity());
        return response;
    }

    /**
     * WF 윈도우 하나를 응답·저장 JSON 형태로 바꾼다.
     *
     * <p>IS·OOS 각각에 점수 계산 근거(평가 봉 수·예열 봉 수·봉당 로그 성장률)를 함께 싣는다 —
     * 저장된 결과만으로 {@code PER_BAR_LOG_V1} 점수를 다시 계산·감사할 수 있어야 한다(리뷰 12차).
     * 성장률이 정의되지 않으면(평가 봉 0 · 수익률 −100% 이하) null 로 남는다.
     */
    static Map<String, Object> windowToMap(WalkForwardTestRunner.WindowResult w) {
        Map<String, Object> windowMap = new HashMap<>();
        windowMap.put("windowIndex", w.getWindowIndex());
        Map<String, Object> inMap = metricsToMap(w.getInSampleMetrics());
        inMap.put("start", w.getInSampleStart() != null ? w.getInSampleStart().toString() : null);
        inMap.put("end",   w.getInSampleEnd()   != null ? w.getInSampleEnd().toString()   : null);
        inMap.put("evaluatedBars",   w.getInSampleEvaluatedBars());
        inMap.put("warmupBars",      w.getInSampleWarmupBars());
        inMap.put("perBarLogGrowth", w.getInSamplePerBarLogGrowth());
        Map<String, Object> outMap = metricsToMap(w.getOutSampleMetrics());
        outMap.put("start", w.getOutSampleStart() != null ? w.getOutSampleStart().toString() : null);
        outMap.put("end",   w.getOutSampleEnd()   != null ? w.getOutSampleEnd().toString()   : null);
        outMap.put("evaluatedBars",   w.getOutSampleEvaluatedBars());
        outMap.put("warmupBars",      w.getOutSampleWarmupBars());
        outMap.put("perBarLogGrowth", w.getOutSamplePerBarLogGrowth());
        windowMap.put("inSample",  inMap);
        windowMap.put("outSample", outMap);
        return windowMap;
    }

    private static Map<String, Object> metricsToMap(PerformanceReport report) {
        Map<String, Object> map = new HashMap<>();
        map.put("totalReturn", report.getTotalReturnPct());
        map.put("winRate", report.getWinRatePct());
        map.put("maxDrawdown", report.getMddPct());
        map.put("sharpeRatio", report.getSharpeRatio());
        map.put("sortinoRatio", report.getSortinoRatio());
        map.put("calmarRatio", report.getCalmarRatio());
        map.put("winLossRatio", report.getWinLossRatio());
        map.put("recoveryFactor", report.getRecoveryFactor());
        map.put("profitFactor", report.getProfitFactor());
        map.put("expectancyPct", report.getExpectancyPct());
        map.put("totalTrades", report.getTotalTrades());
        map.put("maxConsecutiveLoss", report.getMaxConsecutiveLoss());
        map.put("monthlyReturns", report.getMonthlyReturns());
        return map; // HashMap — caller may add more fields
    }

    /**
     * 과거 DB에 저장된 {@code wf_result_json} 에서 승격 적격성을 즉석 계산한다.
     *
     * @param verdict Walk-Forward 판정 문자열
     * @param aggObj  {@code aggregatedOutSample} 맵 객체 (null 가능)
     * @return {@link WalkForwardTestRunner#evaluateEligibility(String, BigDecimal, Integer)} 결과
     */
    @SuppressWarnings("unchecked")
    static WalkForwardTestRunner.PromotionEligibility evaluateEligibilityFromJson(String verdict, Object aggObj) {
        BigDecimal expectancyPct = null;
        Integer totalTrades = null;
        if (aggObj instanceof Map<?, ?> aggMap) {
            Object expRaw = aggMap.get("expectancyPct");
            if (expRaw instanceof BigDecimal bd) {
                expectancyPct = bd;
            } else if (expRaw instanceof Number n) {
                expectancyPct = BigDecimal.valueOf(n.doubleValue());
            } else if (expRaw != null) {
                try {
                    expectancyPct = new BigDecimal(expRaw.toString());
                } catch (NumberFormatException ignored) {
                    expectancyPct = null;
                }
            }
            Object tradesRaw = aggMap.get("totalTrades");
            if (tradesRaw instanceof Number n) {
                totalTrades = n.intValue();
            } else if (tradesRaw != null) {
                try {
                    totalTrades = Integer.valueOf(tradesRaw.toString());
                } catch (NumberFormatException ignored) {
                    totalTrades = null;
                }
            }
        }
        return WalkForwardTestRunner.evaluateEligibility(verdict, expectancyPct, totalTrades);
    }

    /**
     * BTC_MARKET_GUARD 판정용 BTC 캔들 조회. 대상 코인이 이미 BTC면 재조회 없이 재사용한다.
     * 데이터가 없으면 null을 반환해 게이트를 비활성화한다(과거 구간에 BTC 캔들 수집이 없었던
     * 경우 백테스트 자체를 막지 않기 위함 — 2026-07-02 codex 분석 §6).
     */
    private List<Candle> fetchBtcCandles(String coinPair, String timeframe, Instant start, Instant end,
                                          List<Candle> candlesForCoin) {
        if ("KRW-BTC".equals(coinPair)) {
            return candlesForCoin;
        }
        List<CandleDataEntity> btcEntities = candleDataRepository.findCandles("KRW-BTC", timeframe, start, end);
        return btcEntities.isEmpty() ? null : toCandles(btcEntities);
    }

    /**
     * F1(BTC 매크로 480H/168H SMA) 판정용 BTC H1 캔들을 조회 시작 전 25일(600h) 워밍업까지 포함해 조회한다.
     * F1이 켜졌을 때만 호출되며, KRW-BTC 자체 거래 시에도 앞 20일 워밍업을 보장한다.
     */
    private List<Candle> fetchBtcH1MacroCandles(Instant start, Instant end) {
        Instant warmupStart = start.minus(java.time.Duration.ofHours(600));
        List<CandleDataEntity> btcEntities = candleDataRepository.findCandles("KRW-BTC", "H1", warmupStart, end);
        return btcEntities.isEmpty() ? null : toCandles(btcEntities);
    }

    private static EntryFilterProfile resolveEffectiveEntryFilter(
            EntryFilterProfile explicit, Map<String, Object> strategyParams) {
        EntryFilterProfile normalized = EntryFilterProfile.normalize(explicit);
        return normalized != null ? normalized : EntryFilterProfile.fromMap(strategyParams);
    }

    private static VolTargetProfile resolveEffectiveVolTarget(
            VolTargetProfile explicit, Map<String, Object> strategyParams) {
        VolTargetProfile normalized = VolTargetProfile.normalize(explicit);
        return normalized != null ? normalized : VolTargetProfile.fromMap(strategyParams);
    }

    private List<Candle> toCandles(List<CandleDataEntity> entities) {
        return entities.stream()
                .map(e -> Candle.builder()
                        .time(e.getTime())
                        .open(e.getOpen()).high(e.getHigh())
                        .low(e.getLow()).close(e.getClose())
                        .volume(e.getVolume())
                        .build())
                .toList();
    }

    /**
     * 백테스트 1회 실행.
     *
     * <p>전략 인스턴스는 이름으로만 지정하고 생성은 {@link BacktestEngine}에 맡긴다. 엔진이
     * {@code StrategyRegistry}의 팩토리로 매 실행마다 새 트리를 뽑으므로, 운영과 같은 구성이
     * 나오면서 실행 간 상태도 격리된다.
     *
     * <p>이전에는 COMPOSITE_ETH·COMPOSITE_BREAKOUT을 여기서 백테스트 전용 구성으로 직접 만들었고,
     * COMPOSITE는 전체 캔들로 레짐을 한 번 감지해 고정 조합으로 굳혔다. 전자는 운영과 다른 전략을
     * 측정하게 했고, 후자는 전체 기간 정보를 초기 전략 선택에 쓰는 미래 참조였다.
     * COMPOSITE의 적응형 재현(시점별 레짐 갱신)은 RegimeAdaptiveStrategy가 담당한다.
     */
    private BacktestResult runStrategy(BacktestConfig config, List<Candle> candles) {
        return backtestEngine.run(config, candles);
    }

    private Map<String, Object> entityToMetricsMap(BacktestMetricsEntity m) {
        Map<String, Object> map = new HashMap<>();
        map.put("totalReturn", m.getTotalReturnPct());
        map.put("winRate", m.getWinRatePct());
        map.put("maxDrawdown", m.getMddPct());
        map.put("sharpeRatio", m.getSharpeRatio());
        map.put("sortinoRatio", m.getSortinoRatio());
        map.put("calmarRatio", m.getCalmarRatio());
        map.put("winLossRatio", m.getWinLossRatio());
        map.put("recoveryFactor", m.getRecoveryFactor());
        map.put("profitFactor", m.getProfitFactor());
        map.put("expectancyPct", m.getExpectancyPct());
        map.put("totalTrades", m.getTotalTrades());
        map.put("maxConsecutiveLoss", m.getMaxConsecutiveLoss());
        map.put("monthlyReturns", m.getMonthlyReturnsJson());
        return map;
    }
}
