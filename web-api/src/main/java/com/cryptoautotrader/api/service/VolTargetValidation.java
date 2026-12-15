package com.cryptoautotrader.api.service;

import com.cryptoautotrader.core.risk.VolTargetProfile;

import java.math.BigDecimal;
import java.util.Collection;
import java.util.List;
import java.util.Map;

/**
 * 옵트인 역변동성 포지션 사이징(VT) 요청·세션 생성 시점 사전 검증 유틸리티.
 *
 * <p>1차 범위는 <b>H1 세션 전용</b>이며, 제한 시험 전략({@link LiveTradingService#LIMITED_TEST_STRATEGIES})에는
 * 적용을 금지한다.</p>
 */
public final class VolTargetValidation {

    private VolTargetValidation() {}

    /** 백테스트·WF 요청 및 세션 생성 시점의 공통 제약 검증. */
    public static void validateForRequest(VolTargetProfile profile, String timeframe, Collection<String> strategies) {
        if (profile == null || !profile.isActive()) {
            return;
        }
        if (!"H1".equalsIgnoreCase(timeframe)) {
            throw new IllegalArgumentException(
                    "역변동성 포지션 사이징(volTarget)은 H1 타임프레임 전용입니다 (요청 timeframe=" + timeframe + ")");
        }
        if (strategies != null) {
            for (String s : strategies) {
                if (s != null && LiveTradingService.LIMITED_TEST_STRATEGIES.contains(s.trim().toUpperCase())) {
                    throw new IllegalArgumentException(
                            "제한 시험 전략 '" + s + "'에는 옵트인 역변동성 포지션 사이징을 적용할 수 없습니다.");
                }
            }
        }
    }

    /**
     * 세션 생성·백테스트 {@code strategyParams}의 {@code volTarget.*} 키를 엄격 검증한다.
     *
     * <p>{@code volTarget.} 접두어 키가 없으면 즉시 통과해 기존 세션(운영 #216/#95 등)에
     * 0% 영향을 보장한다.</p>
     */
    public static void validateStrategyParams(Map<String, Object> params, String timeframe, String strategyType) {
        if (params == null || params.isEmpty()) {
            return;
        }
        boolean hasAny = false;
        for (String key : params.keySet()) {
            if (key != null && key.startsWith("volTarget.")) {
                hasAny = true;
                if (!VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT.equals(key)
                        && !VolTargetProfile.KEY_MIN_SCALE.equals(key)) {
                    throw new IllegalArgumentException("알 수 없는 역변동성 사이징 파라미터 키입니다: '" + key + "'");
                }
            }
        }
        if (!hasAny) {
            return;
        }

        BigDecimal target = parseStrictDecimal(params, VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT);
        if (target == null) {
            throw new IllegalArgumentException(
                    VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT + " 없이 " + VolTargetProfile.KEY_MIN_SCALE + "만 단독 지정할 수 없습니다.");
        }
        BigDecimal minScale = parseStrictDecimal(params, VolTargetProfile.KEY_MIN_SCALE);
        VolTargetProfile profile = VolTargetProfile.normalize(new VolTargetProfile(target, minScale));
        validateForRequest(profile, timeframe, strategyType != null ? List.of(strategyType) : List.of());
    }

    private static BigDecimal parseStrictDecimal(Map<String, Object> params, String key) {
        if (!params.containsKey(key)) {
            return null;
        }
        Object raw = params.get(key);
        if (raw == null) {
            throw new IllegalArgumentException(key + " 값이 null입니다. 비활성화하려면 키를 생략하세요.");
        }
        if (raw instanceof BigDecimal bd) {
            return bd;
        }
        if (raw instanceof Number n) {
            return new BigDecimal(n.toString());
        }
        if (raw instanceof String s && !s.trim().isEmpty()) {
            try {
                return new BigDecimal(s.trim());
            } catch (NumberFormatException e) {
                throw new IllegalArgumentException(key + "는 숫자여야 합니다: '" + s + "'");
            }
        }
        throw new IllegalArgumentException(key + "는 숫자여야 합니다: " + raw);
    }
}
