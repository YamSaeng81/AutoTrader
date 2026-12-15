package com.cryptoautotrader.core.risk;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 옵트인 역변동성 포지션 사이징(Volatility Targeting, VT) 프로파일.
 *
 * <p><b>null = 꺼짐</b>을 단일 규약으로 사용하며, 꺼진 경우 기존 v6 백테스트·모의·실전·동적 4엔진의
 * 매매 흐름·BigDecimal 반올림·{@link RulesetFingerprint}에 0% 영향을 보장한다.</p>
 *
 * <ul>
 *   <li><b>{@code targetDailyVolPct}</b>: 목표 일변동성(%, 허용 범위 {@code [0.5, 10.0]}).
 *       실현 일환산 변동성(직전 168개 닫힌 H1 봉 수익률 표준편차 × √24)으로 나누어
 *       매수 비중 배수 {@code clamp(target / realized, minScale, 1.0)}를 산출한다.</li>
 *   <li><b>{@code minScale}</b>: 최소 비중 배수 하한(허용 범위 {@code [0.10, 1.00]}, 생략 시 기본 {@code 0.25}).
 *       소액 세션에서 업비트 최소 주문액(5,000원) 미달로 신규 진입이 상시 차단되는 결함을 방지한다.</li>
 * </ul>
 */
public record VolTargetProfile(
        BigDecimal targetDailyVolPct,
        BigDecimal minScale
) {

    public static final BigDecimal MIN_TARGET_DAILY_VOL_PCT = new BigDecimal("0.5");
    public static final BigDecimal MAX_TARGET_DAILY_VOL_PCT = new BigDecimal("10.0");
    public static final BigDecimal MIN_SCALE_FLOOR = new BigDecimal("0.10");
    public static final BigDecimal MAX_SCALE_CEIL = BigDecimal.ONE;
    public static final BigDecimal DEFAULT_MIN_SCALE = new BigDecimal("0.25");

    public static final String KEY_TARGET_DAILY_VOL_PCT = "volTarget.targetDailyVolPct";
    public static final String KEY_MIN_SCALE = "volTarget.minScale";

    public VolTargetProfile {
        if (targetDailyVolPct != null
                && (targetDailyVolPct.compareTo(MIN_TARGET_DAILY_VOL_PCT) < 0
                || targetDailyVolPct.compareTo(MAX_TARGET_DAILY_VOL_PCT) > 0)) {
            throw new IllegalArgumentException(
                    "volTarget.targetDailyVolPct는 0.5~10.0 범위여야 합니다: " + targetDailyVolPct);
        }
        if (minScale != null
                && (minScale.compareTo(MIN_SCALE_FLOOR) < 0 || minScale.compareTo(MAX_SCALE_CEIL) > 0)) {
            throw new IllegalArgumentException(
                    "volTarget.minScale은 0.10~1.00 범위여야 합니다: " + minScale);
        }
    }

    /** 목표 일변동성이 지정되어 있으면 활성(true). */
    public boolean isActive() {
        return targetDailyVolPct != null;
    }

    /** 유효 최소 배수 하한 — 미지정이면 {@link #DEFAULT_MIN_SCALE}(0.25). */
    public BigDecimal effectiveMinScale() {
        return minScale != null ? minScale : DEFAULT_MIN_SCALE;
    }

    /** 비활성이면 {@code null}로 정규화한다. */
    public static VolTargetProfile normalize(VolTargetProfile profile) {
        return (profile != null && profile.isActive()) ? profile : null;
    }

    /**
     * 백테스트·모의·실전·동적 4엔진이 공통으로 사용하는 단일 파라미터 파서.
     *
     * <p>키가 없으면 {@code null}을 반환한다. 잘못된 값이 저장돼 있어도 예외를 던지지 않고
     * {@code null}을 반환해 런타임 틱 중단을 방지한다(세션 생성 시점 엄격 검증과 분리).</p>
     */
    public static VolTargetProfile fromMap(Map<String, Object> params) {
        if (params == null || params.isEmpty()) {
            return null;
        }
        BigDecimal target = parseDecimal(params.get(KEY_TARGET_DAILY_VOL_PCT));
        if (target == null) {
            return null;
        }
        BigDecimal minScale = parseDecimal(params.get(KEY_MIN_SCALE));
        try {
            return normalize(new VolTargetProfile(target, minScale));
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    /** DB {@code configJson._exitOverrides.volTarget} 저장용 맵 변환. */
    public Map<String, Object> toMap() {
        Map<String, Object> map = new LinkedHashMap<>();
        if (targetDailyVolPct != null) {
            map.put("targetDailyVolPct", targetDailyVolPct.stripTrailingZeros().toPlainString());
        }
        map.put("minScale", effectiveMinScale().stripTrailingZeros().toPlainString());
        return map;
    }

    private static BigDecimal parseDecimal(Object raw) {
        if (raw == null) return null;
        if (raw instanceof BigDecimal bd) return bd;
        if (raw instanceof Number n) return new BigDecimal(n.toString());
        String s = raw.toString().trim();
        if (s.isEmpty()) return null;
        try {
            return new BigDecimal(s);
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
