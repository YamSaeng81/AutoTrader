package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.controller.DecisionEvidenceController;
import com.cryptoautotrader.api.controller.GlobalExceptionHandler;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.ExecutionDriftLogEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.RiskConfigEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.ExecutionDriftLogRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.RiskConfigRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.service.DecisionEvidenceService.Evidence;
import com.cryptoautotrader.api.service.DecisionEvidenceService.Setting;
import com.cryptoautotrader.api.service.DecisionEvidenceService.Source;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.http.HttpStatus;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.server.ResponseStatusException;

import java.math.BigDecimal;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** FD13 3차 — 판단 근거·설정 출처·드리프트 통합 요약 API (저장소 모의, DB 미사용). */
class Fd13DecisionEvidenceTest {

    private static final Instant NOW = Instant.parse("2026-12-21T00:00:00Z");

    private LiveTradingSessionRepository liveRepo;
    private DynamicSessionRepository dynamicRepo;
    private VirtualBalanceRepository paperRepo;
    private RiskConfigRepository riskRepo;
    private StrategyLogRepository logRepo;
    private ExecutionDriftLogRepository driftRepo;
    private DecisionEvidenceService service;
    private MockMvc mvc;

    @BeforeEach
    void setUp() {
        liveRepo = mock(LiveTradingSessionRepository.class);
        dynamicRepo = mock(DynamicSessionRepository.class);
        paperRepo = mock(VirtualBalanceRepository.class);
        riskRepo = mock(RiskConfigRepository.class);
        logRepo = mock(StrategyLogRepository.class);
        driftRepo = mock(ExecutionDriftLogRepository.class);
        service = new DecisionEvidenceService(liveRepo, dynamicRepo, paperRepo, riskRepo, logRepo, driftRepo);
        service.setClock(Clock.fixed(NOW, ZoneOffset.UTC));
        when(riskRepo.findTopByOrderByIdDesc()).thenReturn(Optional.empty());
        when(logRepo.findAllBySessionTypeAndSessionIdAndCreatedAtGreaterThanEqual(anyString(), anyLong(), any())).thenReturn(List.of());
        when(driftRepo.findAllBySessionKindAndSessionIdAndExecutedAtGreaterThanEqual(anyString(), anyLong(), any())).thenReturn(List.of());
        mvc = MockMvcBuilders.standaloneSetup(new DecisionEvidenceController(service))
                .setControllerAdvice(new GlobalExceptionHandler()).build();
    }

    private static VirtualBalanceEntity paper() {
        return VirtualBalanceEntity.builder().strategyName("EMA").coinPair("KRW-BTC").timeframe("H1").status("RUNNING").build();
    }

    // ── 1. 보호 66세션 경계 ──────────────────────────────────────────────────
    @ParameterizedTest
    @ValueSource(longs = {522L, 587L})
    void protectedPaperBoundaryIsForbiddenWithZeroRepositoryAccess(long id) {
        assertThatThrownBy(() -> service.summarize("PAPER", id, 30))
                .isInstanceOfSatisfying(ResponseStatusException.class,
                        e -> assertThat(e.getStatusCode()).isEqualTo(HttpStatus.FORBIDDEN));
        verifyNoInteractions(paperRepo, liveRepo, dynamicRepo, logRepo, driftRepo);
        org.mockito.Mockito.verify(riskRepo, org.mockito.Mockito.never()).findTopByOrderByIdDesc();
    }

    @ParameterizedTest
    @ValueSource(longs = {521L, 588L})
    void adjacentPaperSessionsAreAllowed(long id) {
        when(paperRepo.findById(id)).thenReturn(Optional.of(paper()));
        Evidence ev = service.summarize("PAPER", id, 30);
        assertThat(ev.session().sessionId()).isEqualTo(id);
        assertThat(ev.session().fromUtc()).isEqualTo(Instant.parse("2026-11-21T00:00:00Z"));
        verify(paperRepo).findById(id);
        verify(logRepo).findAllBySessionTypeAndSessionIdAndCreatedAtGreaterThanEqual(eq("PAPER"), eq(id), any());
    }

    @Test
    void protectedRangeAppliesOnlyToPaper() {
        when(dynamicRepo.findById(522L)).thenReturn(Optional.empty());
        assertThatThrownBy(() -> service.summarize("DYN_PAPER", 522L, 30))
                .isInstanceOf(com.cryptoautotrader.api.exception.SessionNotFoundException.class);
    }

    // ── 2. 설정 출처 ─────────────────────────────────────────────────────────
    @Test
    void settingSourcesAreClassifiedWithoutFakeZeros() {
        Map<String, Object> params = new LinkedHashMap<>();
        params.put("fastPeriod", 12);
        params.put("entryFilter.minCoinRet24hPct", new BigDecimal("1.5"));
        params.put("volTarget.targetDailyVolPct", new BigDecimal("3.0"));
        LiveTradingSessionEntity live = LiveTradingSessionEntity.builder()
                .strategyType("EMA").coinPair("KRW-ETH").timeframe("H1").status("RUNNING")
                .strategyParams(params).stopLossPct(new BigDecimal("2.5")).build();
        when(liveRepo.findById(7L)).thenReturn(Optional.of(live));
        when(riskRepo.findTopByOrderByIdDesc()).thenReturn(Optional.of(
                RiskConfigEntity.builder().investRatioPct(new BigDecimal("80")).maxPositions(3).build()));

        Map<String, Setting> m = byKey(service.summarize("LIVE", 7L, 30));
        assertThat(m.get("strategyParams.fastPeriod").source()).isEqualTo(Source.SESSION_OVERRIDE);
        assertThat(m.get("stopLossPct")).isEqualTo(new Setting("stopLossPct", new BigDecimal("2.5"), Source.SESSION_OVERRIDE));
        assertThat(m.get("investRatio")).isEqualTo(new Setting("investRatio", new BigDecimal("80"), Source.GLOBAL_DB));
        assertThat(m.get("global.maxPositions").source()).isEqualTo(Source.GLOBAL_DB);
        assertThat(m.get("global.maxDailyLossPct")).isEqualTo(new Setting("global.maxDailyLossPct", null, Source.UNSET));
        assertThat(m.get("maxHoldHours")).isEqualTo(new Setting("maxHoldHours", 24, Source.CODE_DEFAULT));
        assertThat(m.get("entryFilter.minCoinRet24hPct").source()).isEqualTo(Source.SESSION_OVERRIDE);
        assertThat(m.get("entryFilter.blockBtcBearMacro")).isEqualTo(new Setting("entryFilter.blockBtcBearMacro", null, Source.UNSET));
        assertThat(m.get("volTarget.minScale")).isEqualTo(new Setting("volTarget.minScale", new BigDecimal("0.25"), Source.CODE_DEFAULT));
        assertThat(m).doesNotContainKey("dynamic.minAtrPct");
    }

    @Test
    void dynamicSessionExposesScanFilterSources() {
        DynamicSessionEntity d = new DynamicSessionEntity();
        d.setTradingMode("PAPER");
        d.setStrategyType("MTF");
        d.setStatus("RUNNING");
        d.setMinAtrPct(new BigDecimal("0.8"));
        when(dynamicRepo.findById(9L)).thenReturn(Optional.of(d));
        when(riskRepo.findTopByOrderByIdDesc()).thenReturn(Optional.of(
                RiskConfigEntity.builder().scanMaxSpreadPct(new BigDecimal("0.3")).build()));

        Map<String, Setting> m = byKey(service.summarize("DYN_PAPER", 9L, 30));
        assertThat(m.get("dynamic.minAtrPct").source()).isEqualTo(Source.SESSION_OVERRIDE);
        assertThat(m.get("dynamic.maxSpreadPct")).isEqualTo(new Setting("dynamic.maxSpreadPct", new BigDecimal("0.3"), Source.GLOBAL_DB));
        assertThat(m.get("strategyParams").source()).isEqualTo(Source.UNSET);
        assertThat(m.get("volTarget.minScale").source()).isEqualTo(Source.UNSET);
        // 모드가 어긋나면 404
        assertThatThrownBy(() -> service.summarize("DYNAMIC", 9L, 30))
                .isInstanceOf(com.cryptoautotrader.api.exception.SessionNotFoundException.class);
    }

    // ── 3. 판단 흐름 집계 ────────────────────────────────────────────────────
    @Test
    void decisionFlowAggregation() {
        List<StrategyLogEntity> logs = List.of(
                log("BUY", true, null, "TREND", "h1"),
                log("BUY", false, "BLACK_SWAN_GUARD 발동", null, null),
                log("SELL", true, null, " ", "h1"),
                log("HOLD", false, "BLACK_SWAN_GUARD 발동", "RANGE", ""),
                log("WAIT", false, null, "RANGE", "h2"));
        var d = DecisionEvidenceService.summarizeDecisions(logs);
        assertThat(d.totalEvaluations()).isEqualTo(5);
        assertThat(d.signalCounts()).containsEntry("BUY", 2L).containsEntry("SELL", 1L)
                .containsEntry("HOLD", 1L).containsEntry("OTHER", 1L);
        assertThat(d.executedCount()).isEqualTo(2);
        assertThat(d.blockedCount()).isEqualTo(2);
        assertThat(d.blockedReasons()).hasSize(1);
        assertThat(d.blockedReasons().get(0).count()).isEqualTo(2);
        assertThat(d.regimeDistribution()).containsEntry("UNSPECIFIED", 2L).containsEntry("RANGE", 2L).containsEntry("TREND", 1L);
        assertThat(d.rulesetHashes()).containsEntry("UNKNOWN", 2L).containsEntry("h1", 2L).containsEntry("h2", 1L);
    }

    // ── 4. 실행 드리프트 ─────────────────────────────────────────────────────
    @Test
    void driftNoSamplesIsNullNotZero() {
        var s = DecisionEvidenceService.summarizeDrift(List.of());
        assertThat(s.status()).isEqualTo("NO_SAMPLES");
        assertThat(s.sampleCount()).isZero();
        assertThat(s.avgSlippageBps()).isNull();
        assertThat(s.maxAbsSlippageBps()).isNull();
        assertThat(s.avgLatencyMs()).isNull();
    }

    @Test
    void driftAveragesAndMaxAbsInBps() {
        var s = DecisionEvidenceService.summarizeDrift(List.of(
                drift("0.05"), drift("-0.20"), drift("0.03")));
        assertThat(s.status()).isEqualTo("OK");
        assertThat(s.sampleCount()).isEqualTo(3);
        assertThat(s.avgSlippageBps()).isEqualByComparingTo("-4.0"); // (5-20+3)/3
        assertThat(s.maxAbsSlippageBps()).isEqualByComparingTo("20");
        assertThat(s.avgLatencyMs()).isNull();
    }

    @Test
    void driftAggregatesNonNullLatencyMsOnly() {
        var s = DecisionEvidenceService.summarizeDrift(List.of(
                ExecutionDriftLogEntity.builder().slippagePct(new BigDecimal("0.05")).latencyMs(100L).build(),
                ExecutionDriftLogEntity.builder().slippagePct(new BigDecimal("0.10")).latencyMs(null).build(),
                ExecutionDriftLogEntity.builder().slippagePct(new BigDecimal("-0.05")).latencyMs(200L).build(),
                ExecutionDriftLogEntity.builder().slippagePct(new BigDecimal("0.02")).latencyMs(155L).build(),
                ExecutionDriftLogEntity.builder().slippagePct(new BigDecimal("0.01")).latencyMs(-5L).build()));
        assertThat(s.status()).isEqualTo("OK");
        assertThat(s.sampleCount()).isEqualTo(5);
        // 유효 latency 표본 3건: (100 + 200 + 155) / 3 = 151.67
        assertThat(s.avgLatencyMs()).isEqualByComparingTo("151.67");
    }

    // ── 5. HTTP ──────────────────────────────────────────────────────────────
    @Test
    void httpStatusCodes() throws Exception {
        mvc.perform(get("/api/v1/logs/decision-evidence").param("sessionType", "PAPER").param("sessionId", "522"))
                .andExpect(status().isForbidden());
        mvc.perform(get("/api/v1/logs/decision-evidence").param("sessionType", "PAPER").param("sessionId", "587"))
                .andExpect(status().isForbidden());
        mvc.perform(get("/api/v1/logs/decision-evidence").param("sessionType", "FOO").param("sessionId", "1"))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/api/v1/logs/decision-evidence").param("sessionType", "LIVE").param("sessionId", "1").param("days", "91"))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/api/v1/logs/decision-evidence").param("sessionType", "LIVE").param("sessionId", "1").param("days", "0"))
                .andExpect(status().isBadRequest());
        when(liveRepo.findById(404L)).thenReturn(Optional.empty());
        mvc.perform(get("/api/v1/logs/decision-evidence").param("sessionType", "LIVE").param("sessionId", "404"))
                .andExpect(status().isNotFound());
        verifyNoInteractions(paperRepo);

        when(paperRepo.findById(588L)).thenReturn(Optional.of(paper()));
        when(driftRepo.findAllBySessionKindAndSessionIdAndExecutedAtGreaterThanEqual(eq("PAPER"), eq(588L), any()))
                .thenReturn(List.of());
        mvc.perform(get("/api/v1/logs/decision-evidence").param("sessionType", "paper").param("sessionId", "588"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.session.windowDays").value(30))
                .andExpect(jsonPath("$.data.executionDrift.status").value("NO_SAMPLES"))
                .andExpect(jsonPath("$.data.executionDrift.avgSlippageBps").doesNotExist())
                .andExpect(jsonPath("$.data.decisions.signalCounts.BUY").value(0));
    }

    // ── 도우미 ───────────────────────────────────────────────────────────────
    private static Map<String, Setting> byKey(Evidence ev) {
        Map<String, Setting> m = new LinkedHashMap<>();
        ev.effectiveSettings().forEach(s -> m.put(s.key(), s));
        return m;
    }

    private static StrategyLogEntity log(String sig, boolean exec, String blocked, String regime, String hash) {
        return StrategyLogEntity.builder().signal(sig).wasExecuted(exec).blockedReason(blocked)
                .marketRegime(regime).rulesetHash(hash).build();
    }

    private static ExecutionDriftLogEntity drift(String pct) {
        return ExecutionDriftLogEntity.builder().slippagePct(new BigDecimal(pct)).build();
    }
}
