package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.dto.StrategyConfigCreateRequest;
import com.cryptoautotrader.api.dto.StrategyConfigUpdateRequest;
import com.cryptoautotrader.api.entity.StrategyConfigEntity;
import com.cryptoautotrader.api.entity.StrategyTypeEnabledEntity;
import com.cryptoautotrader.api.repository.StrategyConfigRepository;
import com.cryptoautotrader.api.repository.StrategyTypeEnabledRepository;
import com.cryptoautotrader.api.service.StrategyCatalog;
import com.cryptoautotrader.api.service.StrategyLiveStatusRegistry;
import com.cryptoautotrader.api.service.WalkForwardValidationGate;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import jakarta.validation.Valid;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

@RestController
@RequestMapping("/api/v1/strategies")
@RequiredArgsConstructor
public class StrategyController {

    private final StrategyConfigRepository configRepo;
    private final StrategyTypeEnabledRepository enabledRepo;
    private final StrategyLiveStatusRegistry liveStatusRegistry;
    private final WalkForwardValidationGate walkForwardValidationGate;

    /**
     * 전략 목록 + 상태 조회
     * GET /api/v1/strategies
     */
    @GetMapping
    public ApiResponse<List<Map<String, Object>>> getStrategies() {
        Map<String, Boolean> activeMap = enabledRepo.findAll().stream()
                .collect(Collectors.toMap(
                        StrategyTypeEnabledEntity::getStrategyName,
                        e -> Boolean.TRUE.equals(e.getIsActive())
                ));
        List<Map<String, Object>> strategies = StrategyRegistry.getAll().entrySet().stream()
                .map(e -> buildStrategyInfo(e.getKey(), e.getValue(), activeMap.getOrDefault(e.getKey(), true)))
                .toList();
        return ApiResponse.ok(strategies);
    }

    /**
     * 전략 단건 상세 조회
     * GET /api/v1/strategies/{name}
     */
    @GetMapping("/{name}")
    public ApiResponse<Map<String, Object>> getStrategy(@PathVariable String name) {
        try {
            Strategy strategy = StrategyRegistry.get(name);
            boolean isActive = enabledRepo.findById(name)
                    .map(e -> Boolean.TRUE.equals(e.getIsActive()))
                    .orElse(true);
            return ApiResponse.ok(buildStrategyInfo(name, strategy, isActive));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error("NOT_FOUND", "전략을 찾을 수 없습니다: " + name);
        }
    }

    /**
     * 전략 타입 활성/비활성 토글
     * PATCH /api/v1/strategies/{name}/active
     */
    @PatchMapping("/{name}/active")
    public ApiResponse<Map<String, Object>> toggleActive(@PathVariable String name) {
        try {
            Strategy strategy = StrategyRegistry.get(name);
            StrategyTypeEnabledEntity entity = enabledRepo.findById(name)
                    .orElseGet(() -> {
                        StrategyTypeEnabledEntity e = new StrategyTypeEnabledEntity();
                        e.setStrategyName(name);
                        e.setIsActive(true);
                        return e;
                    });
            entity.setIsActive(!Boolean.TRUE.equals(entity.getIsActive()));
            enabledRepo.save(entity);
            return ApiResponse.ok(buildStrategyInfo(name, strategy, entity.getIsActive()));
        } catch (IllegalArgumentException e) {
            return ApiResponse.error("NOT_FOUND", "전략을 찾을 수 없습니다: " + name);
        }
    }

    /**
     * 전략 설정 생성
     * POST /api/v1/strategies
     */
    @PostMapping
    public ApiResponse<Map<String, Object>> createConfig(@Valid @RequestBody StrategyConfigCreateRequest req) {
        StrategyConfigEntity entity = StrategyConfigEntity.builder()
                .name(req.getName())
                .strategyType(req.getStrategyType())
                .coinPair(req.getCoinPair())
                .timeframe(req.getTimeframe())
                .configJson(req.getConfigJson() != null ? req.getConfigJson() : Map.of())
                .maxInvestment(req.getMaxInvestment())
                .stopLossPct(req.getStopLossPct())
                .reinvestPct(req.getReinvestPct())
                .isActive(true)
                .build();
        StrategyConfigEntity saved = configRepo.save(entity);
        return ApiResponse.ok(toConfigMap(saved));
    }

    /**
     * 전략 설정 수정
     * PUT /api/v1/strategies/{id}
     */
    @PutMapping("/{id}")
    public ApiResponse<Map<String, Object>> updateConfig(
            @PathVariable Long id, @Valid @RequestBody StrategyConfigUpdateRequest req) {
        return configRepo.findById(id)
                .map(entity -> {
                    if (req.getName() != null) entity.setName(req.getName());
                    if (req.getStrategyType() != null) entity.setStrategyType(req.getStrategyType());
                    if (req.getCoinPair() != null) entity.setCoinPair(req.getCoinPair());
                    if (req.getTimeframe() != null) entity.setTimeframe(req.getTimeframe());
                    if (req.getConfigJson() != null) entity.setConfigJson(req.getConfigJson());
                    if (req.getMaxInvestment() != null) entity.setMaxInvestment(req.getMaxInvestment());
                    if (req.getStopLossPct() != null) entity.setStopLossPct(req.getStopLossPct());
                    if (req.getReinvestPct() != null) entity.setReinvestPct(req.getReinvestPct());
                    StrategyConfigEntity saved = configRepo.save(entity);
                    return ApiResponse.ok(toConfigMap(saved));
                })
                .orElse(ApiResponse.error("NOT_FOUND", "전략 설정을 찾을 수 없습니다: " + id));
    }

    /**
     * 전략 활성/비활성 토글 (수동 오버라이드 설정)
     * PATCH /api/v1/strategies/{id}/toggle
     *
     * 사용자가 직접 호출한 경우이므로 manualOverride=true 로 설정한다.
     * 이후 MarketRegimeAwareScheduler 의 자동 스위칭 대상에서 제외된다.
     */
    @PatchMapping("/{id}/toggle")
    public ApiResponse<Map<String, Object>> toggleConfig(@PathVariable Long id) {
        return configRepo.findById(id)
                .map(entity -> {
                    entity.setIsActive(!Boolean.TRUE.equals(entity.getIsActive()));
                    entity.setManualOverride(Boolean.TRUE); // 수동 조작 → 자동 스위칭 제외
                    StrategyConfigEntity saved = configRepo.save(entity);
                    return ApiResponse.ok(toConfigMap(saved));
                })
                .orElse(ApiResponse.error("NOT_FOUND", "전략 설정을 찾을 수 없습니다: " + id));
    }

    /**
     * 수동 오버라이드 해제 — 이후 MarketRegimeAwareScheduler 가 자동 관리
     * PATCH /api/v1/strategies/{id}/toggle-override
     */
    @PatchMapping("/{id}/toggle-override")
    public ApiResponse<Map<String, Object>> toggleOverride(@PathVariable Long id) {
        return configRepo.findById(id)
                .map(entity -> {
                    boolean current = Boolean.TRUE.equals(entity.getManualOverride());
                    entity.setManualOverride(!current);
                    StrategyConfigEntity saved = configRepo.save(entity);
                    return ApiResponse.ok(toConfigMap(saved));
                })
                .orElse(ApiResponse.error("NOT_FOUND", "전략 설정을 찾을 수 없습니다: " + id));
    }

    private Map<String, Object> toConfigMap(StrategyConfigEntity e) {
        Map<String, Object> map = new HashMap<>();
        map.put("id", e.getId());
        map.put("name", e.getName());
        map.put("strategyType", e.getStrategyType());
        map.put("coinPair", e.getCoinPair());
        map.put("timeframe", e.getTimeframe());
        map.put("configJson", e.getConfigJson());
        map.put("isActive", e.getIsActive());
        map.put("manualOverride", e.getManualOverride());
        map.put("maxInvestment", e.getMaxInvestment());
        map.put("stopLossPct", e.getStopLossPct());
        map.put("reinvestPct", e.getReinvestPct());
        map.put("createdAt", e.getCreatedAt() != null ? e.getCreatedAt().toString() : null);
        map.put("updatedAt", e.getUpdatedAt() != null ? e.getUpdatedAt().toString() : null);
        return map;
    }

    // ── 전략 타입(레지스트리) 조회 ──────────────────────────────

    /** §11 전략 운영 가능 여부 매트릭스 — GET /api/v1/strategies/live-matrix */
    @GetMapping("/live-matrix")
    public ApiResponse<List<Map<String, Object>>> getLiveMatrix() {
        List<Map<String, Object>> matrix = StrategyRegistry.getAll().keySet().stream()
                .sorted()
                .map(name -> {
                    StrategyLiveStatusRegistry.StatusEntry entry = liveStatusRegistry.getStatus(name);
                    Map<String, Object> m = new HashMap<>();
                    m.put("name", name);
                    m.put("liveReadiness", entry.readiness().name());
                    m.put("reason", entry.reason());
                    return m;
                })
                .toList();
        return ApiResponse.ok(matrix);
    }

    /**
     * 신호 기대값 검증 게이트 미리보기 — GET /api/v1/strategies/walk-forward-gate-status
     *
     * <p>{@code strategy-validation.require-walk-forward-gate}를 켜기 전에, 현재 등록된
     * 전략 중 어떤 것이 통과/차단될지 실제로 강제하지 않고 확인할 수 있다.</p>
     */
    @GetMapping("/walk-forward-gate-status")
    public ApiResponse<Map<String, Object>> getWalkForwardGateStatus() {
        List<Map<String, Object>> perStrategy = StrategyRegistry.getAll().keySet().stream()
                .sorted()
                .map(name -> {
                    WalkForwardValidationGate.GateDecision d = walkForwardValidationGate.evaluate(name);
                    Map<String, Object> m = new HashMap<>();
                    m.put("name", name);
                    m.put("passed", d.passed());
                    m.put("reason", d.reason());
                    m.put("lastValidatedAt", d.lastValidatedAt());
                    return m;
                })
                .toList();
        Map<String, Object> result = new HashMap<>();
        result.put("gateEnabled", walkForwardValidationGate.isEnabled());
        result.put("strategies", perStrategy);
        return ApiResponse.ok(result);
    }

    private Map<String, Object> buildStrategyInfo(String name, Strategy strategy, boolean isActive) {
        StrategyCatalog.Entry meta = StrategyCatalog.find(name).orElse(null);
        boolean isImplemented = meta != null && meta.implemented();
        StrategyLiveStatusRegistry.StatusEntry liveStatus = liveStatusRegistry.getStatus(name);
        StrategyCatalog.Visibility visibility = meta != null
                ? meta.visibility() : StrategyCatalog.Visibility.LEGACY_HIDDEN;

        Map<String, Object> map = new HashMap<>();
        map.put("name", name);
        map.put("minimumCandleCount", strategy.getMinimumCandleCount());
        String status = listStatus(name, isImplemented);
        map.put("status", status);
        // 구현 여부와 목록 상태를 분리한다(2026-12-02, 전략 검토 M1) — 제한 시험·시험 도구는 status로 구분하되
        // StrategyCatalog의 tradable/allowedTimeframes와 함께 API 계약을 유지한다.
        map.put("implemented", !"SKELETON".equals(status));
        map.put("description", meta != null ? meta.description() : "설명 없음");
        map.put("isActive", isActive);
        map.put("isComposite", meta != null && meta.composite());
        map.put("visibility", visibility.name());
        map.put("tradable", visibility == StrategyCatalog.Visibility.TRADABLE);
        map.put("allowedTimeframes", meta != null ? meta.allowedTimeframes() : List.of());
        map.put("liveReadiness", liveStatus.readiness().name());
        map.put("liveReadinessReason", liveStatus.reason());
        map.put("recommendedCoins", meta != null ? meta.recommendedCoins() : List.of());
        return map;
    }
    /** 목록 상태 — 제한 시험·시험 도구는 일반 AVAILABLE과 구분해 내려준다(API 계약 유지). */
    static final String LIMITED_TEST = "LIMITED_TEST";
    static final String TEST_TOOL = "TEST_TOOL";

    /**
     * AVAILABLE(일반 전략) / LIMITED_TEST(등록된 제한 시험 전략, 예: DAILY_SMA20 — H1 전용·기존 세션 재시작 차단은 LiveTradingService가 강제) /
     * TEST_TOOL(실전매매 동작 확인용, 수익 전략 아님) / SKELETON(구현 예정).
     */
    static String listStatus(String name, boolean implemented) {
        if (com.cryptoautotrader.api.service.LiveTradingService.LIMITED_TEST_STRATEGIES.contains(name)) {
            return LIMITED_TEST;
        }
        if ("TEST_TIMED".equals(name)) {
            return TEST_TOOL;
        }
        return implemented ? "AVAILABLE" : "SKELETON";
    }
}
