package com.cryptoautotrader.api.service;

import com.cryptoautotrader.core.risk.EntryFilterProfile;

import java.math.BigDecimal;
import java.util.Collection;
import java.util.List;
import java.util.Map;

/**
 * 옵트인 진입 품질 필터(F1·F2·F3) 요청·세션 생성 시점 사전 검증 유틸리티.
 *
 * <p>DTO({@code EntryFilterRequest})가 서비스 상수({@link LiveTradingService#LIMITED_TEST_STRATEGIES})에
 * 역방향 의존하지 않도록 검증 로직을 서비스 계층에 단일 배치한다.</p>
 */
public final class EntryFilterValidation {

    private EntryFilterValidation() {}

    /**
     * 백테스트·WF 요청 및 세션 생성 시점의 공통 제약 검증:
     * <ul>
     *   <li>F1(BTC 480H/168H SMA)은 H1 타임프레임 전용</li>
     *   <li>제한 시험 전략({@link LiveTradingService#LIMITED_TEST_STRATEGIES})은 진입 필터 옵트인 거부</li>
     * </ul>
     */
    public static void validateForRequest(EntryFilterProfile profile, String timeframe, Collection<String> strategies) {
        if (profile == null || !profile.isActive()) {
            return;
        }
        if (profile.blockBtcBearMacro() && !"H1".equalsIgnoreCase(timeframe)) {
            throw new IllegalArgumentException(
                    "F1(BTC 매크로 하락장 차단)은 H1 타임프레임 전용입니다 (요청 timeframe=" + timeframe + ")");
        }
        if (strategies != null) {
            for (String s : strategies) {
                if (s != null && LiveTradingService.LIMITED_TEST_STRATEGIES.contains(s.trim().toUpperCase())) {
                    throw new IllegalArgumentException(
                            "제한 시험 전략 '" + s + "'에는 옵트인 진입 품질 필터를 적용할 수 없습니다.");
                }
            }
        }
    }

    /**
     * 세션 생성·백테스트 {@code strategyParams}의 {@code entryFilter.*} 키를 엄격 검증한다.
     *
     * <p>{@code entryFilter.} 접두어 키가 하나도 없으면 즉시 통과해 기존 세션(운영 #216/#95 등)에
     * 0% 영향을 보장한다. 알 수 없는 키(오타), 형식 오류, 범위 이탈, 비-H1 F1, 제한 시험 전략은
     * {@link IllegalArgumentException}(HTTP 400)으로 즉시 거부한다.</p>
     */
    public static void validateStrategyParams(Map<String, Object> params, String timeframe, String strategyType) {
        if (params == null || params.isEmpty()) {
            return;
        }
        boolean hasAny = false;
        for (String key : params.keySet()) {
            if (key != null && key.startsWith("entryFilter.")) {
                hasAny = true;
                if (!EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO.equals(key)
                        && !EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT.equals(key)
                        && !EntryFilterProfile.KEY_MIN_VOLUME_RATIO_20.equals(key)) {
                    throw new IllegalArgumentException("알 수 없는 진입 필터 파라미터 키입니다: '" + key + "'");
                }
            }
        }
        if (!hasAny) {
            return;
        }

        boolean f1 = false;
        if (params.containsKey(EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO)) {
            Object raw = params.get(EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO);
            if (raw instanceof Boolean b) {
                f1 = b;
            } else if (raw instanceof String s && ("true".equalsIgnoreCase(s.trim()) || "false".equalsIgnoreCase(s.trim()))) {
                f1 = Boolean.parseBoolean(s.trim());
            } else {
                throw new IllegalArgumentException(
                        "entryFilter.blockBtcBearMacro는 boolean(true/false)이어야 합니다: " + raw);
            }
        }

        BigDecimal f2 = parseStrictDecimal(params, EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT);
        BigDecimal f3 = parseStrictDecimal(params, EntryFilterProfile.KEY_MIN_VOLUME_RATIO_20);

        EntryFilterProfile profile = EntryFilterProfile.normalize(new EntryFilterProfile(f1, f2, f3));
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
