package com.cryptoautotrader.core.risk;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 옵트인 이익 구간 전용 트레일링 손절(SL) 프로파일.
 *
 * <p>2026-09-08 손실 구간 SL 조임 사고의 재발을 구조적으로 차단하기 위해,
 * 수익 구간에 충분히 진입한 뒤에만 SL을 본전(왕복 수수료+슬리피지 포함) 이상으로
 * 단방향 상향(래칫)하는 파라미터와 허용 범위 불변식(I4)을 캡슐화한다.</p>
 *
 * <ul>
 *   <li>{@code activationPct}: 트레일링 SL 활성화를 시작하는 수익률(%) — 범위 [{@value #MIN_ACTIVATION_STR}, {@value #MAX_ACTIVATION_STR}]</li>
 *   <li>{@code distancePct}: 관측 최고가 대비 SL 추격 간격(%) — 범위 [{@value #MIN_DISTANCE_STR}, {@value #MAX_DISTANCE_STR}]</li>
 *   <li>{@code breakevenBufferPct}: 기준가 대비 SL 최소 하한 버퍼(%) — 범위 [{@value #MIN_BUFFER_STR}, {@value #MAX_BUFFER_STR}]</li>
 *   <li>교차 불변식: {@code activationPct >= distancePct + breakevenBufferPct}</li>
 * </ul>
 *
 * <p>프로파일이 {@code null}이면 비활성(기본 v6 경로)이며 기존 청산 동작에 영향을 주지 않는다.</p>
 */
public record ProfitTrailingProfile(
        BigDecimal activationPct,
        BigDecimal distancePct,
        BigDecimal breakevenBufferPct
) {
    private static final String MIN_ACTIVATION_STR = "1.0";
    private static final String MAX_ACTIVATION_STR = "20.0";
    private static final String MIN_DISTANCE_STR   = "1.0";
    private static final String MAX_DISTANCE_STR   = "5.0";
    private static final String MIN_BUFFER_STR     = "0.3";
    private static final String MAX_BUFFER_STR     = "5.0";

    public static final BigDecimal MIN_ACTIVATION_PCT       = new BigDecimal(MIN_ACTIVATION_STR);
    public static final BigDecimal MAX_ACTIVATION_PCT       = new BigDecimal(MAX_ACTIVATION_STR);
    public static final BigDecimal MIN_DISTANCE_PCT         = new BigDecimal(MIN_DISTANCE_STR);
    public static final BigDecimal MAX_DISTANCE_PCT         = new BigDecimal(MAX_DISTANCE_STR);
    public static final BigDecimal MIN_BREAKEVEN_BUFFER_PCT = new BigDecimal(MIN_BUFFER_STR);
    public static final BigDecimal MAX_BREAKEVEN_BUFFER_PCT = new BigDecimal(MAX_BUFFER_STR);

    public ProfitTrailingProfile {
        if (!isValid(activationPct, distancePct, breakevenBufferPct)) {
            throw new IllegalArgumentException(String.format(
                    "유효하지 않은 이익 트레일링 설정: activationPct=%s, distancePct=%s, breakevenBufferPct=%s "
                            + "(허용: act∈[1.0,20.0], dist∈[1.0,5.0], buf∈[0.3,5.0], act ≥ dist + buf)",
                    activationPct, distancePct, breakevenBufferPct));
        }
    }

    /**
     * 세 파라미터가 허용 범위 및 교차 불변식(I4)을 만족하는지 검증한다.
     */
    public static boolean isValid(BigDecimal activationPct,
                                  BigDecimal distancePct,
                                  BigDecimal breakevenBufferPct) {
        if (activationPct == null || distancePct == null || breakevenBufferPct == null) {
            return false;
        }
        if (activationPct.compareTo(MIN_ACTIVATION_PCT) < 0 || activationPct.compareTo(MAX_ACTIVATION_PCT) > 0) {
            return false;
        }
        if (distancePct.compareTo(MIN_DISTANCE_PCT) < 0 || distancePct.compareTo(MAX_DISTANCE_PCT) > 0) {
            return false;
        }
        if (breakevenBufferPct.compareTo(MIN_BREAKEVEN_BUFFER_PCT) < 0
                || breakevenBufferPct.compareTo(MAX_BREAKEVEN_BUFFER_PCT) > 0) {
            return false;
        }
        return activationPct.compareTo(distancePct.add(breakevenBufferPct)) >= 0;
    }

    /**
     * 범위 검증을 통과하면 프로파일을 생성하고, 하나라도 누락되거나 범위를 벗어나면 {@code null}(비활성)을 반환한다.
     */
    public static ProfitTrailingProfile tryCreate(BigDecimal activationPct,
                                                  BigDecimal distancePct,
                                                  BigDecimal breakevenBufferPct) {
        if (!isValid(activationPct, distancePct, breakevenBufferPct)) {
            return null;
        }
        return new ProfitTrailingProfile(activationPct, distancePct, breakevenBufferPct);
    }

    /**
     * JSONB({@code configJson}) 저장용 정규화 맵으로 변환한다.
     */
    public Map<String, Object> toMap() {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("activationPct", activationPct.stripTrailingZeros().toPlainString());
        map.put("distancePct", distancePct.stripTrailingZeros().toPlainString());
        map.put("breakevenBufferPct", breakevenBufferPct.stripTrailingZeros().toPlainString());
        return map;
    }

    /**
     * 맵({@code configJson} 내 중첩 맵 등)에서 프로파일을 복원한다. 유효하지 않으면 {@code null}.
     */
    public static ProfitTrailingProfile fromMap(Map<?, ?> map) {
        if (map == null || map.isEmpty()) {
            return null;
        }
        BigDecimal act = parseBigDecimal(map.get("activationPct"));
        BigDecimal dist = parseBigDecimal(map.get("distancePct"));
        BigDecimal buf = parseBigDecimal(map.get("breakevenBufferPct"));
        return tryCreate(act, dist, buf);
    }

    private static BigDecimal parseBigDecimal(Object raw) {
        if (raw == null) return null;
        if (raw instanceof BigDecimal bd) return bd;
        if (raw instanceof Number n) return new BigDecimal(n.toString());
        try {
            return new BigDecimal(raw.toString().trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
