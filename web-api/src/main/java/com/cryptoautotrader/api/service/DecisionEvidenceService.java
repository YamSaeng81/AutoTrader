package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.ExecutionDriftLogEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.RiskConfigEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.exception.SessionNotFoundException;
import com.cryptoautotrader.api.report.BlockedReasonNormalizer;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.ExecutionDriftLogRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.RiskConfigRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.function.Function;

/**
 * FD13 3차 — 세션 단위 판단 근거·설정 출처·국면/차단/실행비용 통합 요약(읽기 전용).
 *
 * <ul>
 *   <li>보호 66세션({@code PAPER #522..587})은 어떤 저장소 조회보다 먼저 HTTP 403 으로 거절한다.</li>
 *   <li>설정 출처는 {@code SESSION_OVERRIDE}/{@code GLOBAL_DB}/{@code CODE_DEFAULT}/{@code UNSET} 중 하나이며,
 *       미설정 값을 0 으로 채우지 않는다.</li>
 *   <li>{@code marketRegime} 공란은 {@code UNSPECIFIED}, {@code rulesetHash} 공란은 {@code UNKNOWN} 으로만 표기한다(재분류 없음).</li>
 *   <li>드리프트 표본 0건은 수치 {@code null} + {@code NO_SAMPLES}. 지연({@code latency_ms}, V104)은 유효 표본 평균이며 표본 0건은 {@code null}.</li>
 * </ul>
 * 매매 판단·실행 로직과 DB 쓰기는 0건이다.
 */
@Service
@RequiredArgsConstructor
public class DecisionEvidenceService {

    public static final int DEFAULT_DAYS = 30;
    public static final int MAX_DAYS = 90;
    public static final int TOP_BLOCKED_REASONS = 10;
    /** {@code VolTargetProfile} 문서상 minScale 생략 시 기본값. */
    static final BigDecimal VOL_TARGET_MIN_SCALE_DEFAULT = new BigDecimal("0.25");

    public enum Source { SESSION_OVERRIDE, GLOBAL_DB, CODE_DEFAULT, UNSET }

    private static final Set<String> TYPES = Set.of("LIVE", "DYNAMIC", "DYN_PAPER", "PAPER");
    private static final List<String> ENTRY_FILTER_KEYS = List.of(
            "entryFilter.blockBtcBearMacro", "entryFilter.minCoinRet24hPct", "entryFilter.minVolumeRatio20");
    private static final String VT_TARGET = "volTarget.targetDailyVolPct";
    private static final String VT_MIN_SCALE = "volTarget.minScale";

    private final LiveTradingSessionRepository liveRepo;
    private final DynamicSessionRepository dynamicRepo;
    private final VirtualBalanceRepository paperRepo;
    private final RiskConfigRepository riskConfigRepo;
    private final StrategyLogRepository strategyLogRepo;
    private final ExecutionDriftLogRepository driftRepo;
    private Clock clock = Clock.systemUTC();

    /** 시험용 시계 주입. */
    void setClock(Clock clock) { this.clock = clock; }

    // ── 응답 구조 ─────────────────────────────────────────────────────────────
    public record Evidence(SessionMeta session, List<Setting> effectiveSettings,
                           DecisionSummary decisions, DriftSummary executionDrift) {}

    public record SessionMeta(String sessionType, Long sessionId, String strategyName, String coinPair,
                              String timeframe, String status, int windowDays, Instant fromUtc, Instant toUtc) {}

    public record Setting(String key, Object value, Source source) {}

    public record DecisionSummary(long totalEvaluations, Map<String, Long> signalCounts, long executedCount,
                                  long blockedCount, List<Count> blockedReasons,
                                  Map<String, Long> regimeDistribution, Map<String, Long> rulesetHashes) {}

    public record Count(String key, long count) {}

    public record DriftSummary(String status, long sampleCount, BigDecimal avgSlippageBps,
                               BigDecimal maxAbsSlippageBps, BigDecimal avgLatencyMs) {}

    private record Session(String strategy, String coin, String timeframe, String status,
                           Map<String, Object> params, BigDecimal stopLossPct, Integer maxHoldHours,
                           BigDecimal investRatio, DynamicSessionEntity dynamic) {}

    // ── 진입점 ────────────────────────────────────────────────────────────────
    @Transactional(readOnly = true)
    public Evidence summarize(String sessionTypeRaw, Long sessionId, Integer daysRaw) {
        if (sessionTypeRaw == null || sessionTypeRaw.isBlank()) {
            throw new IllegalArgumentException("sessionType은 필수입니다.");
        }
        String type = sessionTypeRaw.trim().toUpperCase(Locale.ROOT);
        if (!TYPES.contains(type)) {
            throw new IllegalArgumentException("지원하지 않는 sessionType 입니다: " + sessionTypeRaw);
        }
        // 보호 66세션 판정을 모든 조회보다 먼저 적용 (CapitalLedgerService 와 동일 규칙)
        if ("PAPER".equals(type) && SessionDeletionGuard.isProtectedPaper(sessionId)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN,
                    "사전 등록 비열람 보호 모의 세션(#522..#587)은 조회할 수 없습니다.");
        }
        if (sessionId == null || sessionId <= 0) {
            throw new IllegalArgumentException("sessionId는 양수여야 합니다: " + sessionId);
        }
        int days = daysRaw == null ? DEFAULT_DAYS : daysRaw;
        if (days < 1 || days > MAX_DAYS) {
            throw new IllegalArgumentException("days는 1 이상 " + MAX_DAYS + " 이하여야 합니다: " + days);
        }

        Session s = loadSession(type, sessionId);
        Instant to = clock.instant();
        Instant from = to.minus(Duration.ofDays(days));

        SessionMeta meta = new SessionMeta(type, sessionId, s.strategy(), s.coin(), s.timeframe(), s.status(),
                days, from, to);
        List<Setting> settings = buildSettings(s, riskConfigRepo.findTopByOrderByIdDesc().orElse(null));
        DecisionSummary decisions = summarizeDecisions(
                strategyLogRepo.findAllBySessionTypeAndSessionIdAndCreatedAtGreaterThanEqual(type, sessionId, from));
        DriftSummary drift = summarizeDrift(
                driftRepo.findAllBySessionKindAndSessionIdAndExecutedAtGreaterThanEqual(type, sessionId, from));
        return new Evidence(meta, settings, decisions, drift);
    }

    private Session loadSession(String type, Long id) {
        switch (type) {
            case "LIVE" -> {
                LiveTradingSessionEntity e = liveRepo.findById(id).orElseThrow(() -> new SessionNotFoundException(id));
                return new Session(e.getStrategyType(), e.getCoinPair(), e.getTimeframe(), e.getStatus(),
                        e.getStrategyParams(), e.getStopLossPct(), e.getMaxHoldHours(), e.getInvestRatio(), null);
            }
            case "PAPER" -> {
                VirtualBalanceEntity e = paperRepo.findById(id).orElseThrow(() -> new SessionNotFoundException(id));
                return new Session(e.getStrategyName(), e.getCoinPair(), e.getTimeframe(), e.getStatus(),
                        e.getStrategyParams(), e.getStopLossPct(), e.getMaxHoldHours(), e.getInvestRatio(), null);
            }
            default -> {
                DynamicSessionEntity e = dynamicRepo.findById(id).orElseThrow(() -> new SessionNotFoundException(id));
                // DYNAMIC = 실거래 모드, DYN_PAPER = 모의 모드. 종류가 어긋나면 그 종류의 세션은 없는 것으로 본다.
                if (e.isPaper() != "DYN_PAPER".equals(type)) {
                    throw new SessionNotFoundException(id);
                }
                return new Session(e.getStrategyType(), e.getCurrentCoinPair(), e.getTimeframe(), e.getStatus(),
                        e.getStrategyParams(), e.getStopLossPct(), e.getMaxHoldHours(), e.getInvestRatio(), e);
            }
        }
    }

    // ── 설정 출처 ─────────────────────────────────────────────────────────────
    private List<Setting> buildSettings(Session s, RiskConfigEntity rc) {
        List<Setting> out = new ArrayList<>();
        Map<String, Object> params = s.params() == null ? Map.of() : s.params();

        // 전략 파라미터 (필터·VT 키 제외) — 세션에만 저장된다
        Map<String, Object> strategyOnly = new TreeMap<>();
        params.forEach((k, v) -> {
            if (k != null && !k.startsWith("entryFilter.") && !k.startsWith("volTarget.")) strategyOnly.put(k, v);
        });
        if (strategyOnly.isEmpty()) {
            out.add(new Setting("strategyParams", null, Source.UNSET));
        } else {
            strategyOnly.forEach((k, v) -> out.add(new Setting("strategyParams." + k, v, v == null ? Source.UNSET : Source.SESSION_OVERRIDE)));
        }

        out.add(sessionOrGlobal("stopLossPct", s.stopLossPct(), rc, RiskConfigEntity::getStopLossPct));
        out.add(sessionOrGlobal("investRatio", s.investRatio(), rc, RiskConfigEntity::getInvestRatioPct));
        out.add(s.maxHoldHours() != null
                ? new Setting("maxHoldHours", s.maxHoldHours(), Source.SESSION_OVERRIDE)
                : new Setting("maxHoldHours", LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS, Source.CODE_DEFAULT));

        // 진입 필터: null = 꺼짐 (EntryFilterProfile 규약) → UNSET
        for (String k : ENTRY_FILTER_KEYS) out.add(sessionOnly(k, params.get(k)));
        Object vt = params.get(VT_TARGET);
        out.add(sessionOnly(VT_TARGET, vt));
        Object minScale = params.get(VT_MIN_SCALE);
        if (minScale != null) {
            out.add(new Setting(VT_MIN_SCALE, minScale, Source.SESSION_OVERRIDE));
        } else if (vt != null) {
            out.add(new Setting(VT_MIN_SCALE, VOL_TARGET_MIN_SCALE_DEFAULT, Source.CODE_DEFAULT));
        } else {
            out.add(new Setting(VT_MIN_SCALE, null, Source.UNSET));
        }

        // 동적 세션 스캔 필터
        DynamicSessionEntity d = s.dynamic();
        if (d != null) {
            out.add(sessionOrGlobal("dynamic.minAtrPct", d.getMinAtrPct(), rc, RiskConfigEntity::getScanMinAtrPct));
            out.add(sessionOrGlobal("dynamic.maxSpreadPct", d.getMaxSpreadPct(), rc, RiskConfigEntity::getScanMaxSpreadPct));
            out.add(sessionOrGlobal("dynamic.maxCandidateSize", d.getMaxCandidateSize(), rc, RiskConfigEntity::getScanMaxCandidateSize));
            out.add(sessionOnly("dynamic.targetWatchSize", d.getTargetWatchSize()));
            out.add(sessionOnly("dynamic.watchlistRefreshMin", d.getWatchlistRefreshMin()));
            out.add(global("global.scanMinTradeValueKrw", rc, RiskConfigEntity::getScanMinTradeValueKrw));
            out.add(global("global.scanMaxAtrPct", rc, RiskConfigEntity::getScanMaxAtrPct));
            out.add(global("global.scanRequireUptrend", rc, RiskConfigEntity::getScanRequireUptrend));
            out.add(global("global.scanExcludeCrashing", rc, RiskConfigEntity::getScanExcludeCrashing));
        }

        // 전역 위험 설정 (risk_config 최신 행)
        out.add(global("global.maxDailyLossPct", rc, RiskConfigEntity::getMaxDailyLossPct));
        out.add(global("global.maxWeeklyLossPct", rc, RiskConfigEntity::getMaxWeeklyLossPct));
        out.add(global("global.maxMonthlyLossPct", rc, RiskConfigEntity::getMaxMonthlyLossPct));
        out.add(global("global.maxPositions", rc, RiskConfigEntity::getMaxPositions));
        out.add(global("global.cooldownMinutes", rc, RiskConfigEntity::getCooldownMinutes));
        out.add(global("global.maxCapitalUtilizationPct", rc, RiskConfigEntity::getMaxCapitalUtilizationPct));
        out.add(global("global.maxPortfolioDrawdownPct", rc, RiskConfigEntity::getMaxPortfolioDrawdownPct));
        out.add(global("global.circuitBreakerEnabled", rc, RiskConfigEntity::getCircuitBreakerEnabled));
        out.add(global("global.consecutiveLossLimit", rc, RiskConfigEntity::getConsecutiveLossLimit));
        return out;
    }

    private static Setting sessionOnly(String key, Object v) {
        return new Setting(key, v, v == null ? Source.UNSET : Source.SESSION_OVERRIDE);
    }

    private static Setting global(String key, RiskConfigEntity rc, Function<RiskConfigEntity, Object> getter) {
        Object v = rc == null ? null : getter.apply(rc);
        return new Setting(key, v, v == null ? Source.UNSET : Source.GLOBAL_DB);
    }

    private static Setting sessionOrGlobal(String key, Object sessionValue, RiskConfigEntity rc,
                                           Function<RiskConfigEntity, Object> getter) {
        if (sessionValue != null) return new Setting(key, sessionValue, Source.SESSION_OVERRIDE);
        return global(key, rc, getter);
    }

    // ── 판단 흐름 ─────────────────────────────────────────────────────────────
    static DecisionSummary summarizeDecisions(List<StrategyLogEntity> logs) {
        Map<String, Long> signals = new LinkedHashMap<>();
        for (String k : List.of("BUY", "SELL", "HOLD", "OTHER")) signals.put(k, 0L);
        Map<String, Long> blocked = new LinkedHashMap<>();
        Map<String, Long> regimes = new TreeMap<>();
        Map<String, Long> hashes = new TreeMap<>();
        long executed = 0, blockedCount = 0;
        for (StrategyLogEntity l : logs) {
            String sig = l.getSignal() == null ? "" : l.getSignal().trim().toUpperCase(Locale.ROOT);
            signals.merge(signals.containsKey(sig) && !"OTHER".equals(sig) ? sig : "OTHER", 1L, Long::sum);
            if (l.isWasExecuted()) executed++;
            if (!isBlank(l.getBlockedReason())) {
                blockedCount++;
                blocked.merge(BlockedReasonNormalizer.normalize(l.getBlockedReason()), 1L, Long::sum);
            }
            regimes.merge(isBlank(l.getMarketRegime()) ? "UNSPECIFIED" : l.getMarketRegime(), 1L, Long::sum);
            hashes.merge(isBlank(l.getRulesetHash()) ? "UNKNOWN" : l.getRulesetHash(), 1L, Long::sum);
        }
        List<Count> top = blocked.entrySet().stream()
                .sorted(Map.Entry.<String, Long>comparingByValue().reversed().thenComparing(Map.Entry.comparingByKey()))
                .limit(TOP_BLOCKED_REASONS)
                .map(e -> new Count(e.getKey(), e.getValue()))
                .toList();
        return new DecisionSummary(logs.size(), signals, executed, blockedCount, top, regimes, hashes);
    }

    // ── 실행 드리프트 ─────────────────────────────────────────────────────────
    static DriftSummary summarizeDrift(List<ExecutionDriftLogEntity> rows) {
        List<BigDecimal> bps = rows.stream()
                .map(ExecutionDriftLogEntity::getSlippagePct)
                .filter(java.util.Objects::nonNull)
                .map(p -> p.multiply(BigDecimal.valueOf(100))) // % → bps
                .toList();
        if (bps.isEmpty()) {
            return new DriftSummary("NO_SAMPLES", 0, null, null, null);
        }
        BigDecimal sum = bps.stream().reduce(BigDecimal.ZERO, BigDecimal::add);
        BigDecimal avg = sum.divide(BigDecimal.valueOf(bps.size()), 4, RoundingMode.HALF_UP);
        BigDecimal maxAbs = bps.stream().map(BigDecimal::abs).max(Comparator.naturalOrder()).orElseThrow()
                .setScale(4, RoundingMode.HALF_UP);
        List<Long> latencies = rows.stream()
                .map(ExecutionDriftLogEntity::getLatencyMs)
                .filter(v -> v != null && v >= 0L)
                .toList();
        BigDecimal avgLatencyMs = null;
        if (!latencies.isEmpty()) {
            long latSum = 0L;
            for (Long v : latencies) {
                latSum += v;
            }
            avgLatencyMs = BigDecimal.valueOf(latSum)
                    .divide(BigDecimal.valueOf(latencies.size()), 2, RoundingMode.HALF_UP);
        }
        return new DriftSummary("OK", bps.size(), avg, maxAbs, avgLatencyMs);
    }

    private static boolean isBlank(String s) { return s == null || s.isBlank(); }
}
