package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.report.BlockedReasonNormalizer;
import com.cryptoautotrader.api.report.FilterTagClassifier;
import com.cryptoautotrader.api.entity.RegimeChangeLogEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.RegimeChangeLogRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.service.StrategyWeightOptimizer;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.web.bind.annotation.*;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.*;
import java.util.stream.Collectors;

@RestController
@RequestMapping("/api/v1/logs")
@RequiredArgsConstructor
public class LogController {

    private final StrategyLogRepository strategyLogRepo;
    private final RegimeChangeLogRepository regimeChangeLogRepo;
    private final StrategyWeightOptimizer strategyWeightOptimizer;
    private final com.cryptoautotrader.api.service.SessionLlmAnalysisService sessionLlmAnalysisService;

    @GetMapping("/strategy")
    public ApiResponse<Map<String, Object>> getStrategyLogs(
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "50") int size,
            @RequestParam(required = false) String sessionType,
            @RequestParam(required = false) Long sessionId) {
        boolean hasType = sessionType != null && !sessionType.isBlank() && !"ALL".equalsIgnoreCase(sessionType);
        PageRequest pageReq = PageRequest.of(page, size);
        Page<StrategyLogEntity> logs;
        if (sessionId != null && hasType) {
            logs = strategyLogRepo.findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc(sessionType.toUpperCase(), sessionId, pageReq);
        } else if (sessionId != null) {
            logs = strategyLogRepo.findAllBySessionIdOrderByCreatedAtDesc(sessionId, pageReq);
        } else if (hasType) {
            logs = strategyLogRepo.findAllBySessionTypeOrderByCreatedAtDesc(sessionType.toUpperCase(), pageReq);
        } else {
            logs = strategyLogRepo.findAllByOrderByCreatedAtDesc(pageReq);
        }
        List<Map<String, Object>> content = logs.getContent().stream().map(log -> {
            Map<String, Object> m = new HashMap<>();
            m.put("id", log.getId());
            m.put("strategyName", log.getStrategyName());
            m.put("coinPair", log.getCoinPair());
            m.put("signal", log.getSignal());
            m.put("reason", log.getReason());
            m.put("indicatorsJson", log.getIndicatorsJson());
            m.put("marketRegime", log.getMarketRegime());
            m.put("timeframe", log.getTimeframe());
            m.put("confidenceScore", log.getConfidenceScore());
            m.put("rulesetHash", log.getRulesetHash());
            m.put("sessionType", log.getSessionType());
            m.put("sessionId", log.getSessionId());
            m.put("createdAt", log.getCreatedAt() != null ? log.getCreatedAt().toString() : null);
            // 신호 품질 지표
            m.put("signalPrice", log.getSignalPrice());
            m.put("wasExecuted", log.isWasExecuted());
            m.put("blockedReason", log.getBlockedReason());
            m.put("priceAfter4h", log.getPriceAfter4h());
            m.put("priceAfter24h", log.getPriceAfter24h());
            m.put("return4hPct", log.getReturn4hPct());
            m.put("return24hPct", log.getReturn24hPct());
            return m;
        }).toList();
        return ApiResponse.ok(Map.of(
                "content", content,
                "totalElements", logs.getTotalElements(),
                "totalPages", logs.getTotalPages(),
                "number", logs.getNumber()
        ));
    }

    /**
     * 신호 품질 통계 집계
     * - 전략별, 레짐별 4h/24h 적중률 및 평균 수익률
     *
     * @param days        최근 N일 데이터 (기본 30)
     * @param sessionType LIVE / PAPER / ALL (기본 ALL)
     */
    /**
     * 세션 하나의 누적 로그를 LLM 에 보내 전략 분석을 받고, 결과를 텔레그램으로 보낸다
     * (2026-09-01 신규).
     *
     * <p>응답은 <b>즉시</b> 돌아온다 — LLM 호출은 뒤에서 돌고 결과는 텔레그램으로 간다.
     * 분석 원문과 응답은 {@code llm_call_log} 에도 남으므로 {@code /logs/llm} 에서 다시 볼 수 있다.</p>
     *
     * @param sessionType LIVE / PAPER / DYNAMIC / DYN_PAPER — {@code strategy_log.session_type} 과
     *                    {@code position.session_kind} 가 공유하는 어휘다.
     *                    모의 동적 세션은 {@code DYN_PAPER} 이다 — {@code DYNAMIC} 으로 보내면 빈 통계가 나온다.
     * @param hours       집계할 구간 (기본 24시간). 포지션은 세션 전체 기간을 본다.
     */
    @PostMapping("/llm-analysis")
    public ApiResponse<Map<String, Object>> requestLlmAnalysis(
            @RequestParam String sessionType,
            @RequestParam Long sessionId,
            @RequestParam(defaultValue = "24") int hours) {
        if (sessionType.isBlank() || "ALL".equalsIgnoreCase(sessionType)) {
            return ApiResponse.error("INVALID_REQUEST", "분석할 세션을 하나 선택하세요.");
        }
        int window = Math.max(1, Math.min(hours, 24 * 30));   // 1시간 ~ 30일
        var accepted = sessionLlmAnalysisService.request(sessionType.toUpperCase(), sessionId, window);
        Map<String, Object> body = new HashMap<>();
        body.put("accepted",      accepted.accepted());
        body.put("message",       accepted.message());
        body.put("logCount",      accepted.logCount());
        body.put("positionCount", accepted.positionCount());
        return ApiResponse.ok(body);
    }

    @GetMapping("/signal-stats")
    public ApiResponse<Map<String, Object>> getSignalStats(
            @RequestParam(defaultValue = "30") int days,
            @RequestParam(required = false) String sessionType) {

        Instant from = Instant.now().minus(days, ChronoUnit.DAYS);
        boolean hasType = sessionType != null && !sessionType.isBlank() && !"ALL".equalsIgnoreCase(sessionType);

        List<StrategyLogEntity> signals = hasType
                ? strategyLogRepo.findEvaluatedSignalsBySessionType(sessionType.toUpperCase(), from)
                : strategyLogRepo.findEvaluatedSignals(from);

        // 필터 차단(HOLD) 건수 집계용 — forward return 없음(반사실), 건수만 사용
        List<StrategyLogEntity> holdLogs = hasType
                ? strategyLogRepo.findHoldLogsSinceBySessionType(sessionType.toUpperCase(), from)
                : strategyLogRepo.findHoldLogsSince(from);

        return ApiResponse.ok(Map.of(
                "overall",           buildOverallStats(signals),
                "byStrategy",        buildByStrategy(signals),
                "byRegime",          buildByRegime(signals),
                "byFilter",          buildByFilter(signals, holdLogs),
                "blockedVsExecuted", buildBlockedVsExecuted(signals),
                "byHour",            buildByHour(signals)
        ));
    }

    /**
     * 필터별 성과 집계 (CODEX 권고 — 레짐/필터별 성과 로그).
     *
     * <ul>
     *   <li><b>passThrough</b> — 필터를 통과한 BUY/SELL 신호를 통과 태그별로 묶어 승률·평균수익을 집계.
     *       forward return이 있으므로 "이 필터를 통과한 신호가 실제로 맞았는가"를 측정한다.
     *       예: {@code H4_중립통과} / {@code H1_중립통과} = MTF에서 상위봉 중립(HOLD)이라 그대로 통과시킨 신호의 손익.</li>
     *   <li><b>blocks</b> — 필터가 진입을 막아 HOLD가 된 이벤트를 사유별로 <b>건수만</b> 집계.
     *       HOLD 로그는 forward return이 없어(반사실) 승률 측정은 불가하다.
     *       예: {@code RANGE차단}/{@code EMA200차단}/{@code RSI_Veto차단}/{@code MTF불일치차단} 빈도.</li>
     * </ul>
     */
    private Map<String, Object> buildByFilter(List<StrategyLogEntity> signals, List<StrategyLogEntity> holdLogs) {
        // 1) 통과 신호 — 통과 태그별 승률/수익 (return 보유)
        Map<String, List<StrategyLogEntity>> byPass = signals.stream()
                .filter(l -> FilterTagClassifier.passTag(l.getReason()) != null)
                .collect(Collectors.groupingBy(l -> FilterTagClassifier.passTag(l.getReason())));

        List<Map<String, Object>> passThrough = byPass.entrySet().stream()
                .map(e -> {
                    List<StrategyLogEntity> group  = e.getValue();
                    List<StrategyLogEntity> eval4h  = group.stream().filter(l -> l.getReturn4hPct()  != null).toList();
                    List<StrategyLogEntity> eval24h = group.stream().filter(l -> l.getReturn24hPct() != null).toList();
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("filter",       e.getKey());
                    m.put("totalSignals", group.size());
                    m.put("evaluated4h",  eval4h.size());
                    m.put("winRate4h",    winRate(eval4h,  true));
                    m.put("avgReturn4h",  avgReturn(eval4h, true));
                    m.put("evaluated24h", eval24h.size());
                    m.put("winRate24h",   winRate(eval24h,  false));
                    m.put("avgReturn24h", avgReturn(eval24h, false));
                    return m;
                })
                .sorted(Comparator.comparingInt((Map<String, Object> m) -> (int) m.get("totalSignals")).reversed())
                .collect(Collectors.toList());

        // 2) 차단 이벤트 — 필터 사유별 HOLD 건수 (return 없음)
        Map<String, Long> byBlock = holdLogs.stream()
                .map(l -> FilterTagClassifier.blockTag(l.getReason()))
                .filter(Objects::nonNull)
                .collect(Collectors.groupingBy(t -> t, Collectors.counting()));

        List<Map<String, Object>> blocks = byBlock.entrySet().stream()
                .map(e -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("filter",       e.getKey());
                    m.put("blockedCount", e.getValue());
                    return m;
                })
                .sorted(Comparator.comparingLong((Map<String, Object> m) -> (long) m.get("blockedCount")).reversed())
                .collect(Collectors.toList());

        return Map.of(
                "passThrough", passThrough,
                "blocks",      blocks,
                "note",        "passThrough는 통과 신호의 실측 손익; blocks는 HOLD 차단 건수만(반사실이라 손익 측정 불가)"
        );
    }

    private Map<String, Object> buildOverallStats(List<StrategyLogEntity> signals) {
        List<StrategyLogEntity> eval4h  = signals.stream().filter(l -> l.getReturn4hPct()  != null).toList();
        List<StrategyLogEntity> eval24h = signals.stream().filter(l -> l.getReturn24hPct() != null).toList();
        return Map.of(
                "totalSignals",    signals.size(),
                "evaluated4h",     eval4h.size(),
                "winRate4h",       winRate(eval4h, true),
                "avgReturn4h",     avgReturn(eval4h, true),
                "evaluated24h",    eval24h.size(),
                "winRate24h",      winRate(eval24h, false),
                "avgReturn24h",    avgReturn(eval24h, false)
        );
    }

    /**
     * 전략 × 코인 × <b>타임프레임</b> 으로 그룹핑한다 (2026-09-08 타임프레임 추가).
     *
     * <p>그전까지 (전략, 코인) 으로만 묶어 H1 과 M15 를 한 통계로 합쳤다. 운영은 두 타임프레임을
     * 동시에 돌리고 M15 가 3~5배 많아 사실상 M15 통계였다. 합치면 결론이 뒤집힌다 —
     * {@code COMPOSITE_MTF_BTC} 의 BUY 사후 4h 수익률은 H1 −1.428% / M15 +0.046% 로 방향이
     * 반대인데 합산은 −0.319% 하나로 보였다(V76 마이그레이션 주석 참조).</p>
     *
     * <p>{@code timeframe} 이 NULL 인 행은 V76 이전 로그다 — "?" 로 묶여 별도 행으로 표시된다.</p>
     */
    private List<Map<String, Object>> buildByStrategy(List<StrategyLogEntity> signals) {
        Map<String, List<StrategyLogEntity>> grouped = signals.stream()
                .collect(Collectors.groupingBy(
                        l -> l.getStrategyName() + "|" + l.getCoinPair()
                                + "|" + (l.getTimeframe() != null ? l.getTimeframe() : "?")
                ));

        return grouped.entrySet().stream()
                .map(e -> {
                    String[] parts = e.getKey().split("\\|", 3);
                    List<StrategyLogEntity> group = e.getValue();
                    List<StrategyLogEntity> eval4h  = group.stream().filter(l -> l.getReturn4hPct()  != null).toList();
                    List<StrategyLogEntity> eval24h = group.stream().filter(l -> l.getReturn24hPct() != null).toList();
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("strategyName",  parts[0]);
                    m.put("coinPair",      parts.length > 1 ? parts[1] : "");
                    m.put("timeframe",     parts.length > 2 ? parts[2] : "?");
                    m.put("totalSignals",  group.size());
                    m.put("evaluated4h",   eval4h.size());
                    m.put("winRate4h",     winRate(eval4h, true));
                    m.put("avgReturn4h",   avgReturn(eval4h, true));
                    m.put("evaluated24h",  eval24h.size());
                    m.put("winRate24h",    winRate(eval24h, false));
                    m.put("avgReturn24h",  avgReturn(eval24h, false));
                    return m;
                })
                .sorted(Comparator.comparingInt((Map<String, Object> m) -> (int) m.get("totalSignals")).reversed())
                .collect(Collectors.toList());
    }

    private List<Map<String, Object>> buildByRegime(List<StrategyLogEntity> signals) {
        Map<String, List<StrategyLogEntity>> grouped = signals.stream()
                .collect(Collectors.groupingBy(
                        l -> l.getMarketRegime() != null ? l.getMarketRegime() : "UNKNOWN"
                ));

        return grouped.entrySet().stream()
                .map(e -> {
                    List<StrategyLogEntity> group = e.getValue();
                    List<StrategyLogEntity> eval4h  = group.stream().filter(l -> l.getReturn4hPct()  != null).toList();
                    List<StrategyLogEntity> eval24h = group.stream().filter(l -> l.getReturn24hPct() != null).toList();
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("regime",       e.getKey());
                    m.put("totalSignals", group.size());
                    m.put("evaluated4h",  eval4h.size());
                    m.put("winRate4h",    winRate(eval4h, true));
                    m.put("avgReturn4h",  avgReturn(eval4h, true));
                    m.put("evaluated24h", eval24h.size());
                    m.put("winRate24h",   winRate(eval24h, false));
                    m.put("avgReturn24h", avgReturn(eval24h, false));
                    return m;
                })
                .sorted(Comparator.comparingInt((Map<String, Object> m) -> (int) m.get("totalSignals")).reversed())
                .collect(Collectors.toList());
    }

    // ── 시간대별 신호 품질 ────────────────────────────────────────────────────

    /**
     * 신호 발생 시각(KST 기준 시간)별 적중률·평균수익을 집계한다.
     * 데이터가 없는 시간대(hour)도 빈 슬롯으로 반환해 프론트 히트맵이 24칸을 채울 수 있게 한다.
     */
    private List<Map<String, Object>> buildByHour(List<StrategyLogEntity> signals) {
        ZoneId kst = ZoneId.of("Asia/Seoul");

        Map<Integer, List<StrategyLogEntity>> grouped = signals.stream()
                .filter(l -> l.getCreatedAt() != null)
                .collect(Collectors.groupingBy(
                        l -> l.getCreatedAt().atZone(kst).getHour()
                ));

        List<Map<String, Object>> result = new ArrayList<>();
        for (int hour = 0; hour < 24; hour++) {
            List<StrategyLogEntity> group  = grouped.getOrDefault(hour, List.of());
            List<StrategyLogEntity> eval4h  = group.stream().filter(l -> l.getReturn4hPct()  != null).toList();
            List<StrategyLogEntity> eval24h = group.stream().filter(l -> l.getReturn24hPct() != null).toList();
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("hour",         hour);
            m.put("totalSignals", group.size());
            m.put("evaluated4h",  eval4h.size());
            m.put("winRate4h",    winRate(eval4h,  true));
            m.put("avgReturn4h",  avgReturn(eval4h, true));
            m.put("evaluated24h", eval24h.size());
            m.put("winRate24h",   winRate(eval24h,  false));
            m.put("avgReturn24h", avgReturn(eval24h, false));
            result.add(m);
        }
        return result;
    }

    // ── 차단 신호 사후 성과 ────────────────────────────────────────────────────

    /**
     * 실행 신호 vs 차단 신호의 사후 적중률을 비교한다.
     * 차단 신호도 SignalQualityService가 4h/24h 가격을 채우므로 동일 기준으로 평가 가능하다.
     */
    private Map<String, Object> buildBlockedVsExecuted(List<StrategyLogEntity> signals) {
        List<StrategyLogEntity> executed = signals.stream()
                .filter(StrategyLogEntity::isWasExecuted).toList();
        List<StrategyLogEntity> blocked  = signals.stream()
                .filter(l -> !l.isWasExecuted() && l.getBlockedReason() != null).toList();

        // 차단 사유별 집계 — BlockedReasonNormalizer로 정규화 (콜론 앞 키 + 괄호/수치 제거).
        // "BLACK_SWAN_GUARD 발동 — 1시간 내 급락 -6.80%(현재 6.72)"처럼 가변 수치가 본문에
        // 섞인 사유를 정규화 없이 그대로 그룹핑하면 매 건이 별도 그룹으로 쪼개진다 (2026-07-20 발견).
        Map<String, List<StrategyLogEntity>> byReason = blocked.stream()
                .collect(Collectors.groupingBy(
                        l -> BlockedReasonNormalizer.normalize(l.getBlockedReason())
                ));

        double execWinRate4h = winRate(
                executed.stream().filter(l -> l.getReturn4hPct() != null).toList(), true);

        List<Map<String, Object>> byReasonList = byReason.entrySet().stream()
                .map(e -> {
                    List<StrategyLogEntity> group  = e.getValue();
                    List<StrategyLogEntity> eval4h  = group.stream().filter(l -> l.getReturn4hPct()  != null).toList();
                    List<StrategyLogEntity> eval24h = group.stream().filter(l -> l.getReturn24hPct() != null).toList();
                    double wr4h  = winRate(eval4h,  true);
                    double avg4h = avgReturn(eval4h, true);
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("reason",       e.getKey());
                    m.put("totalBlocked", group.size());
                    m.put("evaluated4h",  eval4h.size());
                    m.put("winRate4h",    wr4h);
                    m.put("avgReturn4h",  avg4h);
                    m.put("evaluated24h", eval24h.size());
                    m.put("winRate24h",   winRate(eval24h,  false));
                    m.put("avgReturn24h", avgReturn(eval24h, false));
                    m.put("verdict",      calcVerdict(wr4h, avg4h, eval4h.size(), execWinRate4h));
                    return m;
                })
                .sorted(Comparator.comparingInt((Map<String, Object> m) -> (int) m.get("totalBlocked")).reversed())
                .collect(Collectors.toList());

        return Map.of(
                "executed",      buildSignalBucket(executed),
                "blocked",       buildSignalBucket(blocked),
                "byBlockReason", byReasonList
        );
    }

    private Map<String, Object> buildSignalBucket(List<StrategyLogEntity> signals) {
        List<StrategyLogEntity> eval4h  = signals.stream().filter(l -> l.getReturn4hPct()  != null).toList();
        List<StrategyLogEntity> eval24h = signals.stream().filter(l -> l.getReturn24hPct() != null).toList();
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("totalSignals",  signals.size());
        m.put("evaluated4h",   eval4h.size());
        m.put("winRate4h",     winRate(eval4h,  true));
        m.put("avgReturn4h",   avgReturn(eval4h, true));
        m.put("evaluated24h",  eval24h.size());
        m.put("winRate24h",    winRate(eval24h,  false));
        m.put("avgReturn24h",  avgReturn(eval24h, false));
        return m;
    }

    /**
     * 차단 사유별 필터 효과 판정.
     * <ul>
     *   <li>FILTER_HURTING  — 차단 신호 적중률이 실행 신호보다 높음 → 좋은 신호를 막고 있을 가능성</li>
     *   <li>FILTER_HELPING  — 차단 신호 적중률이 낮음 → 나쁜 신호를 제대로 막고 있음</li>
     *   <li>NEUTRAL         — 차이가 미미하거나 판단 불가</li>
     *   <li>INSUFFICIENT    — 샘플 부족 (5건 미만)</li>
     * </ul>
     */
    private String calcVerdict(double blockedWr4h, double blockedAvg4h, int sampleSize, double execWr4h) {
        if (sampleSize < 5)              return "INSUFFICIENT";
        if (blockedWr4h > execWr4h + 0.05 && blockedAvg4h > 0.10) return "FILTER_HURTING";
        if (blockedWr4h < 0.40 || blockedAvg4h < 0)               return "FILTER_HELPING";
        return "NEUTRAL";
    }

    /** return > 0 이면 적중 */
    private double winRate(List<StrategyLogEntity> list, boolean use4h) {
        if (list.isEmpty()) return 0.0;
        long wins = 0;
        for (StrategyLogEntity l : list) {
            BigDecimal v = use4h ? l.getReturn4hPct() : l.getReturn24hPct();
            if (v != null && v.compareTo(BigDecimal.ZERO) > 0) wins++;
        }
        return BigDecimal.valueOf(wins)
                .divide(BigDecimal.valueOf(list.size()), 4, RoundingMode.HALF_UP)
                .doubleValue();
    }

    private double avgReturn(List<StrategyLogEntity> list, boolean use4h) {
        if (list.isEmpty()) return 0.0;
        double sum = 0.0;
        int count = 0;
        for (StrategyLogEntity l : list) {
            BigDecimal v = use4h ? l.getReturn4hPct() : l.getReturn24hPct();
            if (v != null) { sum += v.doubleValue(); count++; }
        }
        return count == 0 ? 0.0 : sum / count;
    }

    /** 레짐 전환 이력 조회 (최신순, 기본 100건) */
    @GetMapping("/regime-history")
    public ApiResponse<List<Map<String, Object>>> getRegimeHistory(
            @RequestParam(defaultValue = "100") int size) {
        List<RegimeChangeLogEntity> history = regimeChangeLogRepo.findRecent(PageRequest.of(0, size));
        List<Map<String, Object>> content = history.stream().map(r -> {
            Map<String, Object> m = new HashMap<>();
            m.put("id", r.getId());
            m.put("coinPair", r.getCoinPair());
            m.put("timeframe", r.getTimeframe());
            m.put("fromRegime", r.getFromRegime());
            m.put("toRegime", r.getToRegime());
            m.put("strategyChangesJson", r.getStrategyChangesJson());
            m.put("detectedAt", r.getDetectedAt() != null ? r.getDetectedAt().toString() : null);
            return m;
        }).toList();
        return ApiResponse.ok(content);
    }

    /**
     * 현재 적용 중인 전략 가중치 조회.
     * WeightOverrideStore에 오버라이드가 없으면 기본값을 표시한다.
     */
    @GetMapping("/strategy-weights")
    public ApiResponse<Map<String, Object>> getStrategyWeights() {
        return ApiResponse.ok(strategyWeightOptimizer.getCurrentWeights());
    }

    /**
     * 가중치 즉시 재최적화 (수동 트리거).
     */
    @PostMapping("/strategy-weights/optimize")
    public ApiResponse<Map<String, Object>> triggerOptimize() {
        strategyWeightOptimizer.optimize();
        return ApiResponse.ok(strategyWeightOptimizer.getCurrentWeights());
    }
}
