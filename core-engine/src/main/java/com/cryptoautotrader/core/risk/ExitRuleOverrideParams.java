package com.cryptoautotrader.core.risk;

import java.math.BigDecimal;
import java.util.Map;

/**
 * 전략 파라미터({@code strategy_params})에 실리는 청산 규칙 오버라이드의 단일 파서.
 *
 * <p>LIVE · DYNAMIC · PAPER · BACKTEST 네 엔진이 동일한 키 이름과 허용 범위로
 * 세션/요청별 청산 오버라이드를 해석하도록 {@code core-engine}에 둔다.</p>
 */
public final class ExitRuleOverrideParams {

    public static final ExitRuleOverrideParams NONE =
            new ExitRuleOverrideParams(null, null, null, null, null);

    public static final String KEY_SL_ATR_MULTIPLIER = "slAtrMultiplier";
    public static final String KEY_TP_RR_MULTIPLIER = "tpRrMultiplier";
    public static final String KEY_MIN_PNL_PCT_FOR_SIGNAL_EXIT = "minPnlPctForSignalExit";
    public static final String KEY_LOSS_ESCAPE_THRESHOLD_PCT = "lossEscapeThresholdPct";
    public static final String KEY_STRATEGY_SIGNAL_EXIT_ENABLED = "strategySignalExitEnabled";

    private static final BigDecimal SL_MULT_MIN = new BigDecimal("0.5");
    private static final BigDecimal SL_MULT_MAX = new BigDecimal("6.0");
    private static final BigDecimal TP_RR_MIN = BigDecimal.ONE;
    private static final BigDecimal TP_RR_MAX = new BigDecimal("5.0");
    private static final BigDecimal MIN_PNL_MIN = BigDecimal.ZERO;
    private static final BigDecimal MIN_PNL_MAX = new BigDecimal("5.0");
    private static final BigDecimal LOSS_ESCAPE_MIN = new BigDecimal("-100.0");
    private static final BigDecimal LOSS_ESCAPE_MAX = BigDecimal.ZERO;

    private final BigDecimal slAtrMultiplier;
    private final BigDecimal tpRrMultiplier;
    private final BigDecimal minPnlPctForSignalExit;
    private final BigDecimal lossEscapeThresholdPct;
    private final Boolean strategySignalExitEnabled;

    private ExitRuleOverrideParams(BigDecimal slAtrMultiplier,
                                   BigDecimal tpRrMultiplier,
                                   BigDecimal minPnlPctForSignalExit,
                                   BigDecimal lossEscapeThresholdPct,
                                   Boolean strategySignalExitEnabled) {
        this.slAtrMultiplier = slAtrMultiplier;
        this.tpRrMultiplier = tpRrMultiplier;
        this.minPnlPctForSignalExit = minPnlPctForSignalExit;
        this.lossEscapeThresholdPct = lossEscapeThresholdPct;
        this.strategySignalExitEnabled = strategySignalExitEnabled;
    }

    /**
     * {@code strategy_params} 맵에서 청산 규칙 오버라이드를 파싱한다.
     *
     * <p>값이 없거나 파싱 실패·허용 범위 초과인 항목은 무시(null)하여 기본값을 유지한다.</p>
     *
     * @param strategyParams 전략 파라미터 맵 (null 허용)
     * @return 파싱된 오버라이드 객체
     */
    public static ExitRuleOverrideParams from(Map<String, Object> strategyParams) {
        if (strategyParams == null || strategyParams.isEmpty()) {
            return NONE;
        }
        BigDecimal sl = readDecimal(strategyParams, KEY_SL_ATR_MULTIPLIER, SL_MULT_MIN, SL_MULT_MAX);
        BigDecimal tp = readDecimal(strategyParams, KEY_TP_RR_MULTIPLIER, TP_RR_MIN, TP_RR_MAX);
        BigDecimal minPnl = readDecimal(strategyParams, KEY_MIN_PNL_PCT_FOR_SIGNAL_EXIT, MIN_PNL_MIN, MIN_PNL_MAX);
        BigDecimal lossEscape = readDecimal(strategyParams, KEY_LOSS_ESCAPE_THRESHOLD_PCT, LOSS_ESCAPE_MIN, LOSS_ESCAPE_MAX);
        Boolean signalExit = readBoolean(strategyParams, KEY_STRATEGY_SIGNAL_EXIT_ENABLED);

        if (sl == null && tp == null && minPnl == null && lossEscape == null && signalExit == null) {
            return NONE;
        }
        return new ExitRuleOverrideParams(sl, tp, minPnl, lossEscape, signalExit);
    }

    private static BigDecimal readDecimal(Map<String, Object> params, String key,
                                          BigDecimal min, BigDecimal max) {
        Object raw = params.get(key);
        if (raw == null) {
            return null;
        }
        BigDecimal v;
        try {
            v = new BigDecimal(raw.toString().trim());
        } catch (NumberFormatException e) {
            return null;
        }
        if (v.compareTo(min) < 0 || v.compareTo(max) > 0) {
            return null;
        }
        return v;
    }

    private static Boolean readBoolean(Map<String, Object> params, String key) {
        Object raw = params.get(key);
        if (raw == null) {
            return null;
        }
        if (raw instanceof Boolean b) {
            return b;
        }
        String text = raw.toString().trim().toLowerCase(java.util.Locale.ROOT);
        if ("true".equals(text)) {
            return Boolean.TRUE;
        }
        if ("false".equals(text)) {
            return Boolean.FALSE;
        }
        return null;
    }

    public BigDecimal slAtrMultiplierOr(BigDecimal fallback) {
        return slAtrMultiplier != null ? slAtrMultiplier : fallback;
    }

    public BigDecimal tpRrMultiplierOr(BigDecimal fallback) {
        return tpRrMultiplier != null ? tpRrMultiplier : fallback;
    }

    public BigDecimal minPnlPctForSignalExitOr(BigDecimal fallback) {
        return minPnlPctForSignalExit != null ? minPnlPctForSignalExit : fallback;
    }

    public BigDecimal lossEscapeThresholdPctOr(BigDecimal fallback) {
        return lossEscapeThresholdPct != null ? lossEscapeThresholdPct : fallback;
    }

    /** 명시적 전략 SELL 스위치 오버라이드 값 (미지정 시 null). */
    public Boolean strategySignalExitEnabled() {
        return strategySignalExitEnabled;
    }

    public boolean strategySignalExitEnabledOr(boolean fallback) {
        return strategySignalExitEnabled != null ? strategySignalExitEnabled : fallback;
    }

    /** 전략별 기본 규칙과 전역 스위치를 합산해 전략 SELL 청산 활성화 여부를 판정한다. */
    public boolean resolveStrategySignalExitEnabled(String strategyName, boolean globalEnabled) {
        return SignalExitGate.resolveEnabled(strategyName, strategySignalExitEnabled, globalEnabled);
    }

    /** SL/TP 배수 오버라이드가 지정되었는지 여부 (전략 제안 SL min() 우회 판정용). */
    public boolean hasSlTpOverride() {
        return slAtrMultiplier != null || tpRrMultiplier != null;
    }

    /** 전략 SELL 게이트 임계 오버라이드가 지정되었는지 여부. */
    public boolean hasSignalExitOverride() {
        return minPnlPctForSignalExit != null || lossEscapeThresholdPct != null;
    }

    /** 전략 SELL 청산 스위치 오버라이드가 지정되었는지 여부. */
    public boolean hasStrategySignalExitToggle() {
        return strategySignalExitEnabled != null;
    }
}
