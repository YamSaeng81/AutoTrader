package com.cryptoautotrader.core.risk;

import java.math.BigDecimal;

/**
 * 전략 SELL 신호를 실제로 체결할지 판정하는 <b>단일 출처</b> — LIVE·DYNAMIC·PAPER·BACKTEST 공용.
 *
 * <h3>왜 하나로 모았나 (2026-09-08)</h3>
 * <p>같은 판정이 <b>네 벌</b>로 구현돼 있었다. 상수는 09-08 에 {@code ExitRuleConfig} 위임으로
 * 통일했지만({@code EngineConstantParityTest}) <b>조건식 자체는 여전히 따로</b>였다 —
 * 한쪽 부등호만 바뀌어도 아무도 모르는 상태다. 이 저장소의 반복 결함이 정확히 그 모양이라
 * (규칙을 한 엔진에만 적용하고 나머지를 잊는다) 판정을 여기로 모은다.</p>
 *
 * <h3>규칙</h3>
 * <ol>
 *   <li><b>최소 보유시간</b> 미달 → 차단. 진입 직후 SELL 신호로 동가 청산되는 패턴을 막는다.</li>
 *   <li><b>본전 근처</b>(= {@code lossEscapePct} ≤ pnl &lt; {@code minPnlPct}) → 차단.
 *       수수료·노이즈로 본전에서 왔다 갔다 하는 churn 을 막는다.</li>
 *   <li>손실이 {@code lossEscapePct} 보다 크면 <b>차단하지 않는다</b> — 손실 방치 방지.</li>
 * </ol>
 *
 * <p><b>SL/TP/트레일링/time stop 은 이 게이트와 무관하게 항상 별도 경로로 동작한다.</b>
 * 이 판정은 오직 "전략 신호에 의한" SELL 에만 적용된다.</p>
 *
 * <h3>손실 탈출 하한이 왜 −0.30 인가 (2026-08-18)</h3>
 * <p>이전 값(−1.00)은 데드밴드를 −1.00% ~ +0.30% 로 <b>비대칭</b>하게 만들었다. 전략이 SELL 을
 * 내도 손실이 1% 를 넘기 전에는 나갈 수 없어, <b>본전가드가 작은 손실을 1% 이상 손실로
 * 확정시켰다.</b> 운영 실측(08-07~08-18, 동적 52/53) — 게이트가 막은 첫 SELL 시점 pnl 과
 * 실제 청산 pnl:</p>
 * <pre>
 *   pos 2404  −0.428% → −1.225%     pos 2412  −0.430% → −1.230%
 *   pos 2405  −0.371% → −1.070%     pos 2413  −0.280% → −1.170%
 *   평균      −0.377% → −1.174%  (게이트 비용 0.797%p, 4건 전부 손해)
 * </pre>
 *
 * <p>상태가 없다. 임계값은 호출자가 넘긴다 — 세션별 A/B 오버라이드
 * ({@code ExitRuleOverrides}) 를 이 클래스가 알 필요가 없도록.</p>
 */
public final class SignalExitGate {

    private SignalExitGate() {}

    /**
     * 전략 자체가 SELL 신호를 핵심 청산 규칙으로 사용하는지 판정한다.
     *
     * <p>{@code DAILY_SMA20}은 마감 종가가 일봉 20일 SMA 이하일 때 현금화하는 추세 추종 전략이므로,
     * 전역 스위치({@code trading.strategy-signal-exit.enabled})가 {@code false}인 운영 환경에서도
     * 명시적 세션 오버라이드({@code strategySignalExitEnabled=false})가 없는 한 전략 SELL 청산이
     * 기본 활성화되어야 한다.</p>
     */
    public static boolean requiresStrategySignalExit(String strategyName) {
        return "DAILY_SMA20".equalsIgnoreCase(strategyName);
    }

    /**
     * 전략 SELL 신호 청산 활성화 여부를 결정하는 4엔진 공용 단일 출처.
     *
     * <p>우선순위:
     * <ol>
     *   <li>세션/요청에 명시적 {@code explicitOverride}가 지정된 경우 그 값</li>
     *   <li>{@link #requiresStrategySignalExit(String)} 대상 전략이면 {@code true}</li>
     *   <li>그 외 전략은 전역 설정 {@code globalEnabled}</li>
     * </ol>
     * </p>
     */
    public static boolean resolveEnabled(String strategyName, Boolean explicitOverride, boolean globalEnabled) {
        if (explicitOverride != null) {
            return explicitOverride;
        }
        if (requiresStrategySignalExit(strategyName)) {
            return true;
        }
        return globalEnabled;
    }

    /** 차단 사유 분류 — 로그 문자열이 아니라 이 값으로 분기할 것. */
    public enum Block {
        /** 차단 없음 (체결 허용) */
        NONE,
        /** 최소 보유시간 미달 */
        MIN_HOLD,
        /** 본전 근처 — 수수료·노이즈 churn 방지 */
        BREAKEVEN
    }

    /**
     * 판정 결과.
     *
     * @param allowed true 면 SELL 체결 허용
     * @param block   차단 사유 분류 (허용이면 {@link Block#NONE})
     * @param reason  사람이 읽는 사유 — {@code signal_quality.blocked_reason} 에 그대로 저장한다.
     *                허용이면 null
     */
    public record Decision(boolean allowed, Block block, String reason) {
        public static Decision allow() {
            return new Decision(true, Block.NONE, null);
        }
        public static Decision blocked(Block block, String reason) {
            return new Decision(false, block, reason);
        }
    }

    /**
     * 전략 SELL 신호 청산의 기본 최소 보유 봉 수.
     * H1 기준 3봉 = 180분, M15 기준 3봉 = 45분으로 타임프레임에 비례해 환산한다.
     */
    public static final int DEFAULT_MIN_HOLD_BARS = 3;

    /**
     * 타임프레임별 최소 보유 시간(분)을 계산한다.
     *
     * <p>규칙:
     * <ul>
     *   <li>{@code configuredMinutes <= 0} — 호출자가 명시적으로 최소 보유 가드를 끈 경우 0 그대로 유지.</li>
     *   <li>{@code configuredMinutes}가 기본값({@code ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit()} = 180)과
     *       다르면 호출자가 커스텀 분 값을 지정한 것이므로 그대로 유지.</li>
     *   <li>기본값(180)이고 {@code timeframe}이 인식 가능하면 {@code barMinutes × DEFAULT_MIN_HOLD_BARS}로 환산
     *       (예: M15→45분, M30→90분, H1→180분, H4→720분, D1→4320분).</li>
     *   <li>{@code timeframe}이 null·공백·미인식 값이면 {@code configuredMinutes} 반환.</li>
     * </ul>
     *
     * @param timeframe         세션/백테스트 타임프레임 코드 (예: "M15", "H1")
     * @param configuredMinutes 설정된 최소 보유 시간(분)
     * @return 실제 적용할 최소 보유 시간(분)
     */
    public static long resolveMinHoldMinutes(String timeframe, long configuredMinutes) {
        if (configuredMinutes <= 0) {
            return 0L;
        }
        long defaultMinutes = ExitRuleConfig.defaults().getMinHoldMinutesForSignalExit();
        if (configuredMinutes != defaultMinutes) {
            return configuredMinutes;
        }
        long tfMinutes = timeframeToMinutes(timeframe);
        if (tfMinutes <= 0) {
            return configuredMinutes;
        }
        return tfMinutes * DEFAULT_MIN_HOLD_BARS;
    }

    /** 타임프레임 코드를 분 단위로 변환한다. 인식 불가하면 -1을 반환한다. */
    static long timeframeToMinutes(String timeframe) {
        if (timeframe == null || timeframe.isBlank()) {
            return -1L;
        }
        return switch (timeframe.trim().toUpperCase()) {
            case "M1"  -> 1L;
            case "M5"  -> 5L;
            case "M15" -> 15L;
            case "M30" -> 30L;
            case "H1"  -> 60L;
            case "H4"  -> 240L;
            case "D1"  -> 1440L;
            default    -> -1L;
        };
    }

    /**
     * 전략 SELL 신호를 체결해도 되는지 판정한다.
     *
     * @param heldMinutes    진입 후 경과 시간(분)
     * @param pnlPct         현재 손익률(%) — {@code (현재가 − 진입가) / 진입가 × 100}
     * @param minHoldMinutes 최소 보유시간(분)
     * @param minPnlPct      본전 청산 차단 상한(%)
     * @param lossEscapePct  손실 탈출 허용 하한(%, 음수) — 이보다 더 잃고 있으면 본전가드를 푼다
     */
    public static Decision decide(long heldMinutes, BigDecimal pnlPct,
                                   long minHoldMinutes, BigDecimal minPnlPct,
                                   BigDecimal lossEscapePct) {
        if (heldMinutes < minHoldMinutes) {
            return Decision.blocked(Block.MIN_HOLD, String.format(
                    "최소 보유시간 미달: %d분 < %d분 (pnl=%s%%, 전략 SELL 차단, SL/TP는 유효)",
                    heldMinutes, minHoldMinutes, plain(pnlPct)));
        }
        if (pnlPct.compareTo(minPnlPct) < 0 && pnlPct.compareTo(lossEscapePct) >= 0) {
            return Decision.blocked(Block.BREAKEVEN, String.format(
                    "본전 청산 차단: pnl=%s%% < +%s%% (전략 SELL 무시, SL/TP/트레일링은 유효)",
                    plain(pnlPct), plain(minPnlPct)));
        }
        return Decision.allow();
    }

    private static String plain(BigDecimal v) {
        return v == null ? "0" : v.toPlainString();
    }
}
