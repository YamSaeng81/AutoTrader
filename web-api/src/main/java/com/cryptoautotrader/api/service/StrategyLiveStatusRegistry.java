package com.cryptoautotrader.api.service;

import org.springframework.stereotype.Component;

import java.util.Map;
import java.util.stream.Collectors;

/**
 * 전략별 실전 투입 가능 여부(4단계) 레지스트리.
 *
 * <p>2026-12-11 Phase 1: 별도 하드코딩 매트릭스를 제거하고 단일 진실 원천인
 * {@link StrategyCatalog}에서 파생하도록 통합했다.</p>
 *
 * <ul>
 *   <li>{@code ENABLED}      — 백테스트·운영 근거가 충분해 실전 투입 가능</li>
 *   <li>{@code EXPERIMENTAL} — 구현은 됐지만 충분한 백테스트·모의 근거가 없어 기본 실전 비허용</li>
 *   <li>{@code BLOCKED}      — 구조적 손실 확인 → 실전·동적 세션 생성 차단</li>
 *   <li>{@code DEPRECATED}   — 구버전·보존·테스트 전략 → 신규 실전·동적 세션 생성 차단</li>
 * </ul>
 */
@Component
public class StrategyLiveStatusRegistry {

    public enum LiveReadiness {
        ENABLED,
        EXPERIMENTAL,
        BLOCKED,
        DEPRECATED
    }

    public record StatusEntry(LiveReadiness readiness, String reason) {}

    /** {@link StrategyCatalog}에서 파생된 전략명 → 운영 가능 여부 매트릭스 */
    private static final Map<String, StatusEntry> MATRIX = StrategyCatalog.all().entrySet().stream()
            .collect(Collectors.toUnmodifiableMap(
                    Map.Entry::getKey,
                    e -> new StatusEntry(e.getValue().readiness(), e.getValue().readinessReason())
            ));

    // ── 공개 API ──────────────────────────────────────────────────────────────

    /** 전략의 실전 운영 단계를 반환한다. 카탈로그 미등록 전략은 EXPERIMENTAL 로 간주. */
    public LiveReadiness getReadiness(String strategyName) {
        return getStatus(strategyName).readiness();
    }

    /** 전략의 차단 이유를 포함한 전체 항목을 반환한다. */
    public StatusEntry getStatus(String strategyName) {
        if (strategyName == null) {
            return new StatusEntry(LiveReadiness.EXPERIMENTAL, "매트릭스 미등록");
        }
        return MATRIX.getOrDefault(strategyName,
                new StatusEntry(LiveReadiness.EXPERIMENTAL, "매트릭스 미등록 — 기본 EXPERIMENTAL"));
    }

    /** 실전 세션 생성이 무조건 차단되는 전략인지 여부 (BLOCKED · DEPRECATED) */
    public boolean isBlocked(String strategyName) {
        LiveReadiness r = getReadiness(strategyName);
        return r == LiveReadiness.BLOCKED || r == LiveReadiness.DEPRECATED;
    }

    /** 실험(EXPERIMENTAL) 단계 전략인지 여부 — 명시 옵션 없이는 실전 세션 생성 비허용 */
    public boolean isExperimental(String strategyName) {
        return getReadiness(strategyName) == LiveReadiness.EXPERIMENTAL;
    }

    /** 전체 매트릭스 반환 (API 노출용) */
    public Map<String, StatusEntry> getAll() {
        return MATRIX;
    }
}
