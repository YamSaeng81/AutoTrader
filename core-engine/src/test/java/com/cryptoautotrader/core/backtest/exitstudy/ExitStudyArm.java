package com.cryptoautotrader.core.backtest.exitstudy;

import java.math.BigDecimal;
import java.util.List;

/**
 * 사전 등록 문서({@code docs/EXIT_EXPERIMENT_PREREG_20261208.md} §2·§4)에 고정된
 * 트랙별 비교 팔(Arms) 및 비용 2축 사양.
 */
public final class ExitStudyArm {

    private ExitStudyArm() {}

    /** 실험 트랙 구분. */
    public enum Track {
        /** DYNAMIC 대표 전략 ({@code COMPOSITE_MOMENTUM_ICHIMOKU_V2}, H1) — 공식 판정 트랙. */
        TRACK_A,
        /** LIVE 대표 전략 ({@code DAILY_SMA20}, {@code KRW-BTC}) — 기술 보고 전용. */
        TRACK_B
    }

    /** 동일 봉 내 SL·TP 동시 터치 시 체결 우선순위 모드. */
    public enum SimultaneousTouchMode {
        /** 보수적 SL 우선 체결. */
        SL_FIRST,
        /** 기준선(B0)에 가장 유리한 TP 우선 체결. */
        TP_FIRST
    }

    /** 왕복 거래 비용 2축 정의. */
    public enum CostAxis {
        /** 주 비용: 왕복 0.30% (편도 수수료 0.05% + 편도 슬리피지 0.10%). */
        MAIN("MAIN", new BigDecimal("0.05"), new BigDecimal("0.10")),
        /** 스트레스 비용: 왕복 0.50% (편도 수수료 0.05% + 편도 슬리피지 0.20%). */
        STRESS("STRESS", new BigDecimal("0.05"), new BigDecimal("0.20"));

        private final String label;
        private final BigDecimal feePct;
        private final BigDecimal slippagePct;

        CostAxis(String label, BigDecimal feePct, BigDecimal slippagePct) {
            this.label = label;
            this.feePct = feePct;
            this.slippagePct = slippagePct;
        }

        public String label() {
            return label;
        }

        public BigDecimal feePct() {
            return feePct;
        }

        public BigDecimal slippagePct() {
            return slippagePct;
        }
    }

    /**
     * 개별 실험 팔 사양 레코드.
     *
     * @param armId                  팔 식별자 (예: {@code B0_TP_FIRST}, {@code A1})
     * @param track                  소속 트랙
     * @param strategyName           {@code StrategyRegistry} 전략명
     * @param fixedTpEnabled         고정 8% TP 상한 활성 여부
     * @param maxHoldHours           TIME_STOP 시간(시간 단위, 0이면 비활성)
     * @param chandelierEnabled      ATR 샹들리에 트레일링 스탑 활성 여부
     * @param chandelierMultiplier   샹들리에 ATR 배수 ({@code A1}은 {@code 3.0})
     * @param strategySellEnabled    전략 SELL 신호 청산 활성 여부
     * @param signalExitGateEnabled  {@code SignalExitGate} 적용 여부
     * @param fixedStopLossPct       고정 SL 비율(%, null이면 {@code ExitRuleFormula} ATR SL 사용)
     * @param simultaneousTouchMode  동시 터치 시 우선 체결 모드
     */
    public record ArmSpec(
            String armId,
            Track track,
            String strategyName,
            boolean fixedTpEnabled,
            int maxHoldHours,
            boolean chandelierEnabled,
            BigDecimal chandelierMultiplier,
            boolean strategySellEnabled,
            boolean signalExitGateEnabled,
            BigDecimal fixedStopLossPct,
            SimultaneousTouchMode simultaneousTouchMode
    ) {}

    /** 트랙 A(CMI_V2) 고정 팔 목록. */
    public static final List<ArmSpec> TRACK_A_ARMS = List.of(
            new ArmSpec(
                    "B0_SL_FIRST", Track.TRACK_A, "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
                    true, 24, false, BigDecimal.ZERO, false, false, null,
                    SimultaneousTouchMode.SL_FIRST),
            new ArmSpec(
                    "B0_TP_FIRST", Track.TRACK_A, "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
                    true, 24, false, BigDecimal.ZERO, false, false, null,
                    SimultaneousTouchMode.TP_FIRST),
            new ArmSpec(
                    "A1", Track.TRACK_A, "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
                    false, 0, true, new BigDecimal("3.0"), false, false, null,
                    SimultaneousTouchMode.SL_FIRST),
            new ArmSpec(
                    "A2", Track.TRACK_A, "COMPOSITE_MOMENTUM_ICHIMOKU_V2",
                    false, 0, false, BigDecimal.ZERO, true, true, null,
                    SimultaneousTouchMode.SL_FIRST)
    );

    /** 트랙 B(DAILY_SMA20 × KRW-BTC) 고정 팔 목록. */
    public static final List<ArmSpec> TRACK_B_ARMS = List.of(
            new ArmSpec(
                    "B0_L_SL_FIRST", Track.TRACK_B, "DAILY_SMA20",
                    true, 0, false, BigDecimal.ZERO, true, true, null,
                    SimultaneousTouchMode.SL_FIRST),
            new ArmSpec(
                    "B0_L_TP_FIRST", Track.TRACK_B, "DAILY_SMA20",
                    true, 0, false, BigDecimal.ZERO, true, true, null,
                    SimultaneousTouchMode.TP_FIRST),
            new ArmSpec(
                    "A1_L", Track.TRACK_B, "DAILY_SMA20",
                    false, 0, false, BigDecimal.ZERO, true, false, new BigDecimal("5.0"),
                    SimultaneousTouchMode.SL_FIRST)
    );

    /**
     * DAILY_SMA20 다중 코인 확장 및 3요소 단계적 인과 분리 팔 목록
     * ({@code docs/DAILY_SMA20_EXPANSION_PREREG_20261208.md} §2).
     */
    public static final List<ArmSpec> DAILY_EXPANSION_ARMS = List.of(
            new ArmSpec(
                    "B0_L_SL_FIRST", Track.TRACK_B, "DAILY_SMA20",
                    true, 0, false, BigDecimal.ZERO, true, true, null,
                    SimultaneousTouchMode.SL_FIRST),
            new ArmSpec(
                    "B0_L_TP_FIRST", Track.TRACK_B, "DAILY_SMA20",
                    true, 0, false, BigDecimal.ZERO, true, true, null,
                    SimultaneousTouchMode.TP_FIRST),
            new ArmSpec(
                    "A1_D", Track.TRACK_B, "DAILY_SMA20",
                    false, 0, false, BigDecimal.ZERO, true, true, null,
                    SimultaneousTouchMode.SL_FIRST),
            new ArmSpec(
                    "A3_D", Track.TRACK_B, "DAILY_SMA20",
                    false, 0, false, BigDecimal.ZERO, true, true, new BigDecimal("5.0"),
                    SimultaneousTouchMode.SL_FIRST),
            new ArmSpec(
                    "A2_D", Track.TRACK_B, "DAILY_SMA20",
                    false, 0, false, BigDecimal.ZERO, true, false, new BigDecimal("5.0"),
                    SimultaneousTouchMode.SL_FIRST)
    );
}
