package com.cryptoautotrader.core.risk;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 옵트인 진입 품질 필터 프로파일 (F1 · F2 · F3).
 *
 * <p><b>null = 꺼짐</b>을 단일 규약으로 사용하며, 꺼진 경우 기존 v6 백테스트·모의·실전·동적 4엔진의
 * 매매 흐름과 {@link RulesetFingerprint}에 0% 영향을 보장한다.</p>
 *
 * <ul>
 *   <li><b>F1 ({@code blockBtcBearMacro})</b>: BTC 닫힌 H1 종가가 480H SMA(20일선)와 168H SMA(7일선)
 *       <em>둘 다</em> 미만인 지속 하락장에서만 신규 BUY를 차단한다. H1 세션 전용.</li>
 *   <li><b>F2 ({@code minCoinRet24hPct})</b>: 신호 평가 닫힌 봉 기준 정확히 24시간 전 닫힌 봉 대비
 *       수익률(%)이 하한 미만이면 신규 BUY를 차단한다. 허용 범위 {@code [0.0, 20.0]}.</li>
 *   <li><b>F3 ({@code minVolumeRatio20})</b>: 신호 평가 닫힌 봉의 거래량이 <em>신호 봉을 제외한</em>
 *       직전 20봉 평균 거래량 대비 배수 하한 미만이면 신규 BUY를 차단한다. 허용 범위 {@code [1.0, 10.0]}.</li>
 * </ul>
 */
public record EntryFilterProfile(
        boolean blockBtcBearMacro,
        BigDecimal minCoinRet24hPct,
        BigDecimal minVolumeRatio20
) {

    public static final BigDecimal MIN_RET24H_PCT = BigDecimal.ZERO;
    public static final BigDecimal MAX_RET24H_PCT = new BigDecimal("20.0");
    public static final BigDecimal MIN_VOL_RATIO = new BigDecimal("1.0");
    public static final BigDecimal MAX_VOL_RATIO = new BigDecimal("10.0");

    public static final String KEY_BLOCK_BTC_BEAR_MACRO = "entryFilter.blockBtcBearMacro";
    public static final String KEY_MIN_COIN_RET_24H_PCT = "entryFilter.minCoinRet24hPct";
    public static final String KEY_MIN_VOLUME_RATIO_20 = "entryFilter.minVolumeRatio20";

    public EntryFilterProfile {
        if (minCoinRet24hPct != null
                && (minCoinRet24hPct.compareTo(MIN_RET24H_PCT) < 0 || minCoinRet24hPct.compareTo(MAX_RET24H_PCT) > 0)) {
            throw new IllegalArgumentException(
                    "entryFilter.minCoinRet24hPct는 0.0~20.0 범위여야 합니다: " + minCoinRet24hPct);
        }
        if (minVolumeRatio20 != null
                && (minVolumeRatio20.compareTo(MIN_VOL_RATIO) < 0 || minVolumeRatio20.compareTo(MAX_VOL_RATIO) > 0)) {
            throw new IllegalArgumentException(
                    "entryFilter.minVolumeRatio20는 1.0~10.0 범위여야 합니다: " + minVolumeRatio20);
        }
    }

    /** 하나 이상의 필터 조건이 켜져 있으면 true. */
    public boolean isActive() {
        return blockBtcBearMacro || minCoinRet24hPct != null || minVolumeRatio20 != null;
    }

    /** 모든 조건이 꺼져 있으면 {@code null}로 정규화한다. */
    public static EntryFilterProfile normalize(EntryFilterProfile profile) {
        return (profile != null && profile.isActive()) ? profile : null;
    }

    /**
     * 백테스트·실거래 4엔진이 공통으로 사용하는 단일 파라미터 파서.
     *
     * <p>키가 전혀 없으면 {@code null}을 반환한다. 잘못된 값(범위 이탈 등)이 들어 있으면
     * 예외를 던지지 않고 {@code null}을 반환해 런타임 틱 중단을 방지한다(세션 생성 시점 검증과 분리).</p>
     */
    public static EntryFilterProfile fromMap(Map<String, Object> params) {
        if (params == null || params.isEmpty()) {
            return null;
        }
        boolean f1 = parseBoolean(params.get(KEY_BLOCK_BTC_BEAR_MACRO));
        BigDecimal f2 = parseDecimal(params.get(KEY_MIN_COIN_RET_24H_PCT));
        BigDecimal f3 = parseDecimal(params.get(KEY_MIN_VOLUME_RATIO_20));
        if (!f1 && f2 == null && f3 == null) {
            return null;
        }
        try {
            return normalize(new EntryFilterProfile(f1, f2, f3));
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    /** DB {@code configJson._exitOverrides} 저장 및 직렬화용 맵 변환 (켜진 항목만 기록). */
    public Map<String, Object> toMap() {
        Map<String, Object> map = new LinkedHashMap<>();
        if (blockBtcBearMacro) {
            map.put("blockBtcBearMacro", true);
        }
        if (minCoinRet24hPct != null) {
            map.put("minCoinRet24hPct", minCoinRet24hPct.stripTrailingZeros().toPlainString());
        }
        if (minVolumeRatio20 != null) {
            map.put("minVolumeRatio20", minVolumeRatio20.stripTrailingZeros().toPlainString());
        }
        return map;
    }

    private static boolean parseBoolean(Object raw) {
        if (raw == null) return false;
        if (raw instanceof Boolean b) return b;
        return Boolean.parseBoolean(raw.toString().trim());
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
