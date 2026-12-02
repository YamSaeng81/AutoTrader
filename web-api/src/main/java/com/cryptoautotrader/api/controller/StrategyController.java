package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.dto.StrategyConfigCreateRequest;
import com.cryptoautotrader.api.dto.StrategyConfigUpdateRequest;
import com.cryptoautotrader.api.entity.StrategyConfigEntity;
import com.cryptoautotrader.api.entity.StrategyTypeEnabledEntity;
import com.cryptoautotrader.api.repository.StrategyConfigRepository;
import com.cryptoautotrader.api.repository.StrategyTypeEnabledRepository;
import com.cryptoautotrader.api.service.StrategyLiveStatusRegistry;
import com.cryptoautotrader.api.service.WalkForwardValidationGate;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import jakarta.validation.Valid;
import java.math.BigDecimal;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.Arrays;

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
        boolean isImplemented = isStrategyImplemented(name);
        StrategyLiveStatusRegistry.StatusEntry liveStatus = liveStatusRegistry.getStatus(name);
        Map<String, Object> map = new HashMap<>();
        map.put("name", name);
        map.put("minimumCandleCount", strategy.getMinimumCandleCount());
        map.put("status", listStatus(name, isImplemented));
        // 구현 여부와 목록 상태를 분리한다(2026-12-02, 전략 검토 M1) — 제한 시험·시험 도구는 구현됐어도 일반 생성 목록(AVAILABLE)에 넣지 않는다.
        map.put("implemented", !"SKELETON".equals(listStatus(name, isImplemented)));
        map.put("description", getDescription(name));
        map.put("isActive", isActive);
        map.put("isComposite", isCompositeStrategy(name));
        map.put("liveReadiness", liveStatus.readiness().name());
        map.put("liveReadinessReason", liveStatus.reason());
        map.put("recommendedCoins", getRecommendedCoins(name));
        return map;
    }

    /**
     * 복합 전략 여부 판별
     * - CompositeStrategy (가중 투표 기반): COMPOSITE_MOMENTUM, COMPOSITE_ETH 등
     * - 내부 복합 지표 전략: MACD_STOCH_BB 등
     */
    private boolean isCompositeStrategy(String name) {
        return switch (name) {
            case "COMPOSITE", "COMPOSITE_MOMENTUM", "COMPOSITE_ETH", "COMPOSITE_BREAKOUT",
                 "COMPOSITE_MOMENTUM_ICHIMOKU", "COMPOSITE_MOMENTUM_ICHIMOKU_V2", "COMPOSITE_BREAKOUT_ICHIMOKU",
                 "COMPOSITE_REGIME_ROUTER",
                 "COMPOSITE_MTF_CONFIRMED", "COMPOSITE_MTF_BTC", "COMPOSITE_MTF_MOMENTUM",
                 "COMPOSITE_MTF_BTC_STRICT", "COMPOSITE_PULLBACK_MTF", "COMPOSITE_MEANREV_BB",
                 "MACD_STOCH_BB" -> true;
            default -> false;
        };
    }

    /** 목록 상태 — 구현됐지만 일반 생성 목록에 두지 않는 전략. 프런트 생성 화면은 {@code status === 'AVAILABLE'} 만 고른다. */
    static final String LIMITED_TEST = "LIMITED_TEST";
    static final String TEST_TOOL = "TEST_TOOL";

    /**
     * AVAILABLE(일반 생성 목록) / LIMITED_TEST(등록된 제한 시험 전용, 예: DAILY_SMA20 — LIVE 생성 계약은 LiveTradingService 가 정한다) /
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

    /**
     * 구현 완료 전략 여부 판별
     */
    private boolean isStrategyImplemented(String name) {
        return switch (name) {
            // Phase 1: 완전 구현
            case "VWAP", "EMA_CROSS", "BOLLINGER", "GRID" -> true;
            // Phase 3: 로직 구현 완료
            case "RSI", "MACD", "SUPERTREND", "ATR_BREAKOUT", "ORDERBOOK_IMBALANCE", "STOCHASTIC_RSI", "VOLUME_DELTA" -> true;
            case "FAIR_VALUE_GAP" -> true;
            case "HEIKIN_ASHI_STOCH" -> true;
            // 코인별 복합 전략 프리셋 + 국면 적응형 복합 전략
            case "COMPOSITE", "COMPOSITE_MOMENTUM", "COMPOSITE_ETH", "COMPOSITE_BREAKOUT",
                 "COMPOSITE_MOMENTUM_ICHIMOKU", "COMPOSITE_MOMENTUM_ICHIMOKU_V2", "COMPOSITE_BREAKOUT_ICHIMOKU",
                 "COMPOSITE_REGIME_ROUTER",
                 "COMPOSITE_MTF_CONFIRMED", "COMPOSITE_MTF_BTC", "COMPOSITE_MTF_MOMENTUM",
                 "COMPOSITE_MTF_BTC_STRICT", "COMPOSITE_PULLBACK_MTF", "COMPOSITE_MEANREV_BB" -> true;
            // 복합 추세 전략
            case "MACD_STOCH_BB" -> true;
            default -> false;
        };
    }

    /** 2026-04-30 H1 FULL 백테스트 기반 코인별 추천 목록 */
    private List<String> getRecommendedCoins(String name) {
        return switch (name) {
            case "COMPOSITE_BREAKOUT"            -> Arrays.asList("BTC", "ADA", "SOL");
            case "COMPOSITE_REGIME_ROUTER"       -> Arrays.asList("SOL", "ETH");
            case "COMPOSITE_MTF_BTC"             -> Arrays.asList("ETH", "AAVE", "CHZ");
            case "COMPOSITE_MTF_BTC_STRICT"      -> Arrays.asList("BTC");   // MTF_BTC A/B 비교용
            case "COMPOSITE_MTF_MOMENTUM"        -> Arrays.asList("BLUR", "DOGE");
            case "COMPOSITE_MTF_CONFIRMED"       -> Arrays.asList("XRP");
            case "COMPOSITE_MOMENTUM_ICHIMOKU_V2"-> Arrays.asList("DOGE");
            case "COMPOSITE_MOMENTUM_ICHIMOKU"   -> Arrays.asList("XRP");
            case "COMPOSITE"                     -> Arrays.asList("BTC", "ETH", "SOL");
            case "COMPOSITE_MOMENTUM"            -> Arrays.asList("ETH", "SOL");
            case "COMPOSITE_ETH"                 -> Arrays.asList("ETH");
            case "COMPOSITE_PULLBACK_MTF"        -> Arrays.asList("ETH", "SOL");  // EXPERIMENTAL
            case "COMPOSITE_MEANREV_BB"          -> Arrays.asList("BTC", "ETH", "XRP");  // 거래량 상위 — 밴드/VWAP 신뢰도 높은 대형 코인
            default                              -> List.of();
        };
    }

    private String getDescription(String name) {
        return switch (name) {
            case "VWAP"                -> "거래량 가중 평균 가격 기반 역추세 매매";
            case "EMA_CROSS"           -> "단기/장기 EMA 골든·데드크로스 추세 추종";
            case "BOLLINGER"           -> "볼린저 밴드 %B 기반 평균 회귀 매매";
            case "GRID"                -> "가격 그리드 레벨 근접 시 매매";
            case "RSI"                 -> "RSI 과매수/과매도 기반 역추세 매매";
            case "MACD"                -> "MACD/Signal 크로스 기반 추세 추종";
            case "SUPERTREND"          -> "ATR 기반 동적 지지/저항 추세 추종";
            case "ATR_BREAKOUT"        -> "ATR 변동성 돌파 모멘텀 매매";
            case "ORDERBOOK_IMBALANCE" -> "호가 불균형 기반 단기 방향성 매매 (Phase 4 WebSocket 연동 필요)";
            case "VOLUME_DELTA"        -> "누적 볼륨 Delta(매수-매도 압력) + 다이버전스 필터 기반 방향성 매매";
            case "FAIR_VALUE_GAP"      -> "급격한 가격 변동으로 생긴 캔들 사이 유동성 공백(FVG) 감지 → 방향 모멘텀 진입 (EMA 추세 필터 포함). A단계: 모멘텀 방식";
            case "STOCHASTIC_RSI"      -> "RSI 에 Stochastic 적용, RANGE/VOLATILITY 시장 민감 감지";
            case "HEIKIN_ASHI_STOCH"   -> "하이키나시 캔들 + 200 EMA 추세 필터 + Stochastic RSI K/D 크로스 추세추종. " +
                                          "진입 시 고정 손익비 1:2(기본 손절 -1.5%/익절 +3.0%) 제안. 현물 롱 진입에만 실효(SELL=청산).";
            case "COMPOSITE"           -> "시장 국면(TREND/RANGE/VOLATILITY) 자동 감지 기반 동적 전략 선택";
            case "COMPOSITE_MOMENTUM"  -> "[모멘텀 혼합] MACD×0.5 + VWAP×0.3 + GRID×0.2 | " +
                                          "BTC·ETH 등 거래량 많은 대형 코인 최적화. " +
                                          "MACD 모멘텀 추세 + VWAP 공정가치 역추세 + GRID 수익 혼합. " +
                                          "소형 알트 비권장 (VWAP 신뢰도 낮음, 거래량 부족). " +
                                          "백테스트: BTC +58.83% MDD -25.62%";
            case "COMPOSITE_ETH"       -> "[ETH 프리셋] ATR_BREAKOUT × 0.5 + ORDERBOOK_IMBALANCE × 0.3 + EMA_CROSS × 0.2";
            case "COMPOSITE_BREAKOUT"  -> "[변동성 돌파 추세] ATR×0.5 + VolDelta×0.3 + MACD×0.2 | " +
                                          "BTC·ADA·SOL 등 추세성 강한 코인 최적화. " +
                                          "ADX<20 횡보장 자동 차단, EMA(20/50) 추세 역행 신호 억제. " +
                                          "RSI Veto Gate: RSI>75 과매수 구간 BUY 신호 강제 차단 (가중치 방식 대비 수학적으로 확실한 차단). " +
                                          "XRP·소형 알트 비권장 (MDD 과다). " +
                                          "백테스트: BTC +106.71%, ADA/SOL 상위권";
            case "MACD_STOCH_BB"       -> "MACD 추세(>0·히스토그램 확대) + StochRSI 과매도 타이밍(%K<20·골든크로스) + 거래량 필터 복합 전략 (1시간봉 최적화). " +
                                          "v2: 볼린저밴드 %B 조건 제거 — MACD>0(상승추세)와 %B≤0.35(하단근처) 구조적 충돌로 3년 H1 기준 BTC 5건 등 극희소 신호 문제 해소.";
            case "COMPOSITE_MOMENTUM_ICHIMOKU" ->
                    "[모멘텀 혼합 + Ichimoku 필터] 기존 COMPOSITE_MOMENTUM(MACD×0.5 + VWAP×0.3 + GRID×0.2) 위에 " +
                    "Ichimoku 구름(9/26/52) 필터 추가. " +
                    "구름 아래 BUY·구름 위 SELL 억제 → EMA 방향 필터와 이중 추세 역행 차단. " +
                    "BTC·ETH 등 대형 코인 최적화. 소형 알트 비권장.";
            case "COMPOSITE_BREAKOUT_ICHIMOKU" ->
                    "[변동성 돌파 추세 + Ichimoku 필터] COMPOSITE_BREAKOUT(ATR×0.5 + VD×0.3 + MACD×0.2) 위에 " +
                    "Ichimoku 구름(9/26/52) 필터 추가. RSI Veto Gate 유지. " +
                    "⚠️ 백테스트에서 COMPOSITE_BREAKOUT과 거의 동일한 결과 — ADX 필터가 횡보장을 이미 전부 차단해 Ichimoku 추가 효과 미미. " +
                    "ADX 횡보장·EMA 역행·RSI 과열·Ichimoku 사중 필터. 중대형 알트 최적화. BTC·소형 알트 비권장.";
            case "COMPOSITE_MOMENTUM_ICHIMOKU_V2" ->
                    "[모멘텀 순수 추세 + Ichimoku 필터 V2] MACD×0.5 + SUPERTREND×0.3 + GRID×0.2 | " +
                    "V1(COMPOSITE_MOMENTUM_ICHIMOKU)의 MACD(추세)↔VWAP(역추세) 충돌 해소 버전. " +
                    "VWAP를 SUPERTREND로 교체 → 세 전략 모두 추세 추종 방향 일치. " +
                    "EMA(20/50) 방향 역행 억제 + Ichimoku 구름 내부 차단 이중 필터. " +
                    "DOGE 최적 (백테스트 +124.77%) — 단, MDD 가 큰 코인이므로 원금 절반 운용 권장. " +
                    "V1과 동일 코인 병행 운영으로 성능 비교 가능.";
            case "COMPOSITE_MTF_CONFIRMED" ->
                    "[멀티 타임프레임 범용] H1 레짐 라우터(CRR) 신호 + H4 Supertrend 추세 방향 일치 시에만 진입. " +
                    "H4 방향이 H1 신호와 역행하면 HOLD → 역추세 진입 차단. " +
                    "기대 효과: 승률 개선(14%→25%+), 진입 빈도 감소. ETH·SOL 최적.";
            case "COMPOSITE_MTF_BTC" ->
                    "[멀티 타임프레임 BTC 특화] H1 COMPOSITE_BREAKOUT + H4 Supertrend 추세 확인 (lenient 모드). " +
                    "H4 방향 불일치 → 차단, H4 HOLD·데이터부족 → LTF 신호 통과(보수적 허용). " +
                    "ATR×0.5+VD×0.3+MACD×0.2, RSI Veto·EMA·ADX 필터 유지. " +
                    "BTC 백테스트 +106.71% 기반 — ETH/AAVE/CHZ에서도 강한 결과. " +
                    "strict 차단이 필요하면 COMPOSITE_MTF_BTC_STRICT(A/B 비교용) 사용.";
            case "COMPOSITE_MTF_MOMENTUM" ->
                    "[멀티 타임프레임 모멘텀] H1 CMI_V2(MACD+SUPERTREND+GRID) + H4 Supertrend 추세 확인. " +
                    "DOGE 백테스트 CMI_V2 +124.77% 기반. H4 추세 확인으로 횡보 구간 과진입 차단. " +
                    "Ichimoku + EMA 방향 필터 유지. DOGE·ETH 최적.";
            case "COMPOSITE_REGIME_ROUTER" ->
                    "[레짐 라우터 메타 전략] ADX/ATR 기반 시장 레짐을 실시간 감지하여 최적 복합 전략으로 자동 위임. " +
                    "VOLATILITY(ATR급등) → COMPOSITE_BREAKOUT | " +
                    "TREND(ADX>25) → CMI_V2(MACD+SUPERTREND) | " +
                    "TRANSITIONAL(ADX 20~25) → CMI_V1(MACD+VWAP) | " +
                    "RANGE(ADX<20) → HOLD. " +
                    "Hysteresis 3회 연속 감지 시 전환 → 레짐 진동 방지. " +
                    "TRANSITIONAL ADX 임계 완화(25→20): BTC·SOL에만 적용 (3년 H1 백테스트 검증 — XRP는 미적용). " +
                    "레짐 태그([VOLATILITY]/[TREND] 등)·SL/TP 정보가 신호 reason에 보존됨. " +
                    "단일 코인에 여러 전략 장점 자동 조합. SOL·ETH 최적, BTC A/B 비교 권장.";
            case "COMPOSITE_MTF_BTC_STRICT" ->
                    "[멀티 타임프레임 BTC strict 모드 — EXPERIMENTAL] COMPOSITE_MTF_BTC의 A/B 비교 변형. " +
                    "H4 HOLD(중립)·데이터부족 시 LTF 신호를 통과시키는 기존 lenient 모드와 달리, " +
                    "H4가 명시적으로 BUY·SELL 방향을 확인할 때만 진입 허용. " +
                    "운영 초반 과공격 진입(데이터부족 통과)·추세 미확인 진입을 차단. " +
                    "동일 코인(BTC)에 기존 COMPOSITE_MTF_BTC와 병행 운영 후 H4 차단 신호의 실제 손익을 비교해 최적 모드 결정.";
            case "COMPOSITE_PULLBACK_MTF" ->
                    "[강한 추세 중 눌림목 회복 진입 — EXPERIMENTAL] 돌파·모멘텀 일변도 전략군과 직교하는 성격의 관찰 전용 전략. " +
                    "진입: H4 Supertrend 상승 + H1 종가>EMA200 + RSI 40~55(눌림) + EMA20/VWAP 눌림 후 회복 + ADX≥18. " +
                    "청산: H4 Supertrend 하락 전환 또는 H1 EMA20 이탈. " +
                    "최소 200캔들 필요. 실전 근거 충분히 쌓일 때까지 EXPERIMENTAL(관찰 전용) 유지. ETH·SOL 관찰 대상.";
            case "COMPOSITE_MEANREV_BB" ->
                    "[평균회귀 — 하락·횡보장 특화] BOLLINGER×0.55 + RSI×0.30 + VWAP×0.15 | " +
                    "%B 하단 이탈 + RSI 과매도 + VWAP 할인 합의 시 매수, 밴드 상단 복귀 시 청산. " +
                    "추세추종 일색 구성의 직교 보완 (2026-07-20 운영 분석: 하락장 11일 매수 0건). " +
                    "BOLLINGER 자체 ADX 상한 필터(추세장 억제)·Squeeze 대기 내장, VWAP 단독으로는 임계 미달(합의 강제). " +
                    "EMA 방향 필터 OFF + EMA200 게이트 면제(역추세 매수가 전제) — BLACK_SWAN·BTC 급락 가드·SL/TP는 유지. " +
                    "거래량 많은 대형 코인 권장 (밴드/VWAP 신뢰도).";
            default -> "설명 없음";
        };
    }
}
