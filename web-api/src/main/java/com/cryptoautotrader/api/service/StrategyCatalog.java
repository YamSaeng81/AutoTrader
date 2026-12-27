package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.service.StrategyLiveStatusRegistry.LiveReadiness;

import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * 등록 전략 메타데이터의 <b>단일 진실 원천(Single Source of Truth)</b> — 2026-12-11 Phase 1 신설.
 *
 * <p>기존에 {@link com.cryptoautotrader.api.controller.StrategyController}(4개 switch),
 * {@link StrategyLiveStatusRegistry}(실전 등급 매트릭스), {@link StrategyEnablementGate}(타임프레임 제약)에
 * 흩어져 있던 전략 분류·가시성·실전 등급·허용 타임프레임·설명·추천 코인을 한 곳에 모은다.</p>
 *
 * <h3>가시성 티어({@link Visibility})</h3>
 * <ul>
 *   <li>{@link Visibility#TRADABLE} — 백테스트·모의투자·실전/동적 UI 전면 노출 핵심 전략 (12종)</li>
 *   <li>{@link Visibility#COMPONENT_ONLY} — 복합 전략 조합 내부 부품 전용 (10종, 매매 UI 비노출)</li>
 *   <li>{@link Visibility#LEGACY_HIDDEN} — 운영 DB RUNNING/과거 이력/V41 호환 보존 (6종, UI 비노출·신규 실전 차단)</li>
 * </ul>
 */
public final class StrategyCatalog {

    /** UI 노출 및 운용 역할 티어 */
    public enum Visibility {
        TRADABLE,
        COMPONENT_ONLY,
        LEGACY_HIDDEN
    }

    /**
     * 전략 메타데이터 항목.
     *
     * @param name              전략 식별자 ({@code StrategyRegistry} 등록명)
     * @param visibility        노출·역할 티어
     * @param composite         복합 전략 여부
     * @param implemented       구현 완료 여부 ({@code true} → AVAILABLE, {@code false} → SKELETON)
     * @param readiness         실전 투입 등급
     * @param readinessReason   실전 등급 근거·차단 사유
     * @param allowedTimeframes 허용 타임프레임 목록 (비어 있으면 모든 타임프레임 허용)
     * @param recommendedCoins  추천 코인 요약 목록
     * @param description       전략 설명 (한국어)
     */
    public record Entry(
            String name,
            Visibility visibility,
            boolean composite,
            boolean implemented,
            LiveReadiness readiness,
            String readinessReason,
            List<String> allowedTimeframes,
            List<String> recommendedCoins,
            String description
    ) {
        /** 매매·백테스트 UI 선택 목록 노출 대상인지 여부 */
        public boolean isTradable() {
            return visibility == Visibility.TRADABLE;
        }
    }

    private static final List<String> ANY_TF = List.of();
    private static final List<String> H1_ONLY = List.of("H1");
    private static final List<String> H4_ONLY = List.of("H4");

    private static final Map<String, Entry> CATALOG = Map.ofEntries(

            // ══════════════════════════════════════════════════════════════════════
            // ① TRADABLE — 핵심 운용·검증 후보 (12종, UI 전면 노출)
            // ══════════════════════════════════════════════════════════════════════
            e("DAILY_SMA20", Visibility.TRADABLE, false, true,
                    LiveReadiness.ENABLED,
                    "일봉 20일 SMA 추세 추종 (H1 전용). 제한 실거래(LIMITED_TEST) 운용 전략 — 세션 번호는 운영 문서 기준.",
                    H1_ONLY, List.of("BTC"),
                    "[일봉 20일 SMA 추세 추종 — H1 전용] H1 23:00 마감 봉으로 일봉 종가를 집계해 "
                            + "종가 > 20일 SMA이면 보유(BUY), 종가 ≤ 20일 SMA이면 현금화(SELL). H1 타임프레임에서만 동작."),

            e("COMPOSITE_MOMENTUM_ICHIMOKU_V2", Visibility.TRADABLE, true, true,
                    LiveReadiness.ENABLED,
                    "SOL +131.1% MDD -12%, DOGE +134.4%, XRP +49.9%. VWAP→SUPERTREND 교체로 방향 일치성 개선.",
                    ANY_TF, List.of("DOGE", "SOL", "XRP"),
                    "[모멘텀 순수 추세 + Ichimoku 필터 V2] MACD×0.5 + SUPERTREND×0.3 + GRID×0.2 | "
                            + "V1의 MACD(추세)↔VWAP(역추세) 충돌 해소 버전. "
                            + "EMA(20/50) 방향 역행 억제 + Ichimoku 구름 내부 차단 이중 필터. "
                            + "M15 기본화 이후 재검증 대상."),

            e("COMPOSITE_BREAKOUT", Visibility.TRADABLE, true, true,
                    LiveReadiness.ENABLED,
                    "BTC +104.2% MDD -15%, ETH +38.9%. ADX·EMA 이중 필터 + RSI Veto Gate. 3년 H1 검증.",
                    ANY_TF, List.of("BTC", "ADA", "SOL"),
                    "[변동성 돌파 추세] ATR×0.5 + VolDelta×0.3 + MACD×0.2 | "
                            + "BTC·ADA·SOL 등 추세성 강한 코인 최적화. "
                            + "ADX<20 횡보장 자동 차단, EMA(20/50) 추세 역행 신호 억제, RSI>75 과매수 BUY 강제 차단."),

            e("COMPOSITE_REGIME_ROUTER", Visibility.TRADABLE, true, true,
                    LiveReadiness.ENABLED,
                    "레짐 자동 적응 메타 전략. VOLATILITY→BREAKOUT, TREND·TRANSITIONAL·RANGE→CMI_V1 위임.",
                    ANY_TF, List.of("SOL", "ETH"),
                    "[레짐 라우터 메타 전략] ADX/ATR 기반 시장 레짐을 실시간 감지해 자동 위임. "
                            + "VOLATILITY(ATR 급등) → COMPOSITE_BREAKOUT | "
                            + "TREND·TRANSITIONAL·RANGE → CMI_V1(MACD+VWAP+GRID+Ichimoku). "
                            + "Hysteresis 3회 연속 감지로 레짐 진동 방지, TRANSITIONAL 구간 BTC·SOL MACD ADX 임계 완화(25→20)."),

            e("COMPOSITE_MTF_BTC", Visibility.TRADABLE, true, true,
                    LiveReadiness.ENABLED,
                    "MTF 돌파 전략 (LTF COMPOSITE_BREAKOUT + 4배 상위봉 Supertrend 확인). H1+H4 검증, M15→H1 재검증 대상.",
                    ANY_TF, List.of("ETH", "AAVE", "CHZ", "BTC"),
                    "[멀티 타임프레임 돌파] COMPOSITE_BREAKOUT + 4배 상위봉 Supertrend 추세 확인(lenient 모드). "
                            + "상위봉 방향 불일치 시 차단, 중립·데이터부족 시 LTF 신호 통과. "
                            + "M15 실행 시 상위 확인봉은 H1, H1 실행 시 H4로 자동 연동."),

            e("COMPOSITE_MTF_MOMENTUM", Visibility.TRADABLE, true, true,
                    LiveReadiness.ENABLED,
                    "MTF 모멘텀 전략 (LTF CMI_V2 + 4배 상위봉 Supertrend 확인). H1+H4 검증, M15→H1 재검증 대상.",
                    ANY_TF, List.of("DOGE", "ETH", "BLUR"),
                    "[멀티 타임프레임 모멘텀] CMI_V2(MACD+SUPERTREND+GRID+Ichimoku) + 4배 상위봉 Supertrend 추세 확인. "
                            + "상위 추세 확인으로 횡보 구간 과진입 차단. M15 실행 시 상위 확인봉은 H1."),

            e("COMPOSITE_MTF_CONFIRMED", Visibility.TRADABLE, true, true,
                    LiveReadiness.EXPERIMENTAL,
                    "범용 CRR + 4배 상위봉 Supertrend 확인. 소액 관찰 단계(ENABLED 근거 부족).",
                    ANY_TF, List.of("XRP", "ETH", "SOL"),
                    "[멀티 타임프레임 범용] 레짐 라우터(CRR) 신호 + 4배 상위봉 Supertrend 추세 방향 일치 시에만 진입. "
                            + "상위봉 방향이 역행하면 HOLD → 역추세 진입 차단."),

            e("COMPOSITE_MEANREV_BB", Visibility.TRADABLE, true, true,
                    LiveReadiness.EXPERIMENTAL,
                    "하락·횡보장 직교 평균회귀 전략. 추세추종 일색 보완용 — M15 워크포워드·장기 모의 검증 대상.",
                    ANY_TF, List.of("BTC", "ETH", "XRP"),
                    "[평균회귀 — 하락·횡보장 특화] BOLLINGER×0.55 + RSI×0.30 + VWAP×0.15 | "
                            + "%B 하단 이탈 + RSI 과매도 + VWAP 할인 합의 시 매수, 밴드 상단 복귀 시 청산. "
                            + "EMA 방향 필터 OFF + EMA200 게이트 면제(역추세 매수 전제), BLACK_SWAN·BTC 급락 가드·SL/TP 유지."),

            e("COMPOSITE_PULLBACK_MTF", Visibility.TRADABLE, true, true,
                    LiveReadiness.EXPERIMENTAL,
                    "추세 중 눌림목 회복 직교 전략 — 백테스트 통과(거래수≥20·PF≥1.2) 및 장기 모의 검증 전까지 관찰 전용.",
                    ANY_TF, List.of("ETH", "SOL"),
                    "[강한 추세 중 눌림목 회복 진입 — EXPERIMENTAL] "
                            + "진입: 4배 상위봉 Supertrend 상승 + LTF 종가>EMA200 + RSI 40~55(눌림) + EMA20/VWAP 회복 + ADX≥18. "
                            + "청산: 상위봉 Supertrend 하락 전환 또는 EMA20 이탈. 최소 201봉 필요."),

            e("HEIKIN_ASHI_STOCH", Visibility.TRADABLE, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "하이키나시+200EMA+StochRSI (손익비 1:2). 단일 구간 소표본 검증 → M15 추가 구간 검증 후 승격 대상.",
                    ANY_TF, List.of("SOL", "XRP"),
                    "하이키나시 캔들 + 200 EMA 추세 필터 + Stochastic RSI K/D 크로스 추세추종. "
                            + "진입 시 고정 손익비 1:2(기본 손절 -1.5%/익절 +3.0%) 제안. 현물 롱 진입에만 실효(SELL=청산)."),

            e("H4_TREND_EXPANSION", Visibility.TRADABLE, false, true,
                    LiveReadiness.BLOCKED,
                    "Next Alpha #6 사전 등록 Dev 7/7·Holdout 6/6 통과(PASS_HOLDOUT). 2단계 PAPER 전향 모의 전용 — "
                            + "실자금 LIVE/DYNAMIC 생성 차단(3단계 별도 승인 전까지).",
                    H4_ONLY, List.of("BTC", "ETH", "SOL", "XRP"),
                    "[H4 추세 확장 — H4 전용, PAPER 전용] BTC H4 EMA180 상승 레짐에서 종가 > EMA180, HH48 돌파, "
                            + "ATR12/ATR72 > 1.15 변동성 확장 시 진입. 변동성 목표 비중(최대 25%), "
                            + "LL24 이탈 또는 Chandelier(최고 종가 − 3.5×ATR24) 청산, 진입 당봉 청산 금지."),

            e("SELECTOR_TREND_OR_CASH", Visibility.TRADABLE, false, true,
                    LiveReadiness.BLOCKED,
                    "FD14 Gate 1 봉인 Holdout(2025~2026) 통과(PASS_HOLDOUT, 10bps +15.84%·Sharpe 0.426 / 20bps +9.62%·Sharpe 0.323). "
                            + "Gate 2 PAPER 전용 격리 프로토타입 — 실자금 LIVE/DYNAMIC 생성 차단(전향 대조·별도 승인 전까지).",
                    H4_ONLY, List.of("BTC", "ETH", "SOL", "XRP"),
                    "[FD14 전략 선택형 국면 게이트 — H4 전용, PAPER 전용] EMA20/60/180·ATR20% 인과 국면 분류로 "
                            + "TREND_UP 에서만 추세 진입하고 RANGE_CALM·HIGH_VOL_BEAR·UNSPECIFIED 는 현금 방어(CASH). "
                            + "기존 보유는 강제 교체(FORCE_ROTATE) 없이 추세 이탈(EMA20<EMA60 또는 종가<EMA180)로만 청산."),

            // ══════════════════════════════════════════════════════════════════════
            // ② COMPONENT_ONLY — 복합 전략 내부 부품 전용 (10종, 매매 UI 비노출)
            // ══════════════════════════════════════════════════════════════════════
            e("VWAP", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용(역추세 단독). 장기 추세 구간 지속 역행 위험.",
                    ANY_TF, List.of(),
                    "[내부 부품] 거래량 가중 평균 가격 기반 역추세 지표 (복합 전략 조합용)"),

            e("EMA_CROSS", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용. 단독 실전 백테스트 부재.",
                    ANY_TF, List.of(),
                    "[내부 부품] 단기/장기 EMA 골든·데드크로스 추세 지표 (복합 전략 조합용)"),

            e("BOLLINGER", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용(%B 평균회귀). 강세장 과도 SELL 위험.",
                    ANY_TF, List.of(),
                    "[내부 부품] 볼린저 밴드 %B 기반 평균 회귀 지표 (복합 전략 조합용)"),

            e("GRID", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용(횡보 특화). 단독 추세 구간 대손실 위험.",
                    ANY_TF, List.of(),
                    "[내부 부품] 가격 그리드 레벨 근접 매매 컴포넌트 (복합 전략 조합용)"),

            e("RSI", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용. 단독 실전 미검증.",
                    ANY_TF, List.of(),
                    "[내부 부품] RSI 과매수/과매도 역추세 지표 (복합 전략 조합용)"),

            e("MACD", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.BLOCKED,
                    "BTC 3년 H1 -58.8%/-57.6%. 단독 크로스 신호는 잡음 과다; COMPOSITE 컴포넌트로만 허용.",
                    ANY_TF, List.of(),
                    "[내부 부품] MACD/Signal 크로스 추세 지표 (단독 실전 차단, 복합 전략 조합용)"),

            e("SUPERTREND", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용(ATR 기반 동적 지지/저항). 단독 실전 미검증.",
                    ANY_TF, List.of(),
                    "[내부 부품] ATR 기반 동적 지지/저항 추세 지표 (MTF·복합 전략 조합용)"),

            e("ATR_BREAKOUT", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용(변동성 돌파). 단독 실전 미검증.",
                    ANY_TF, List.of(),
                    "[내부 부품] ATR 변동성 돌파 모멘텀 지표 (복합 전략 조합용)"),

            e("ORDERBOOK_IMBALANCE", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용(호가 불균형). 단독 실전 미검증.",
                    ANY_TF, List.of(),
                    "[내부 부품] 호가 불균형 기반 단기 방향성 지표 (WebSocket 연동 필요)"),

            e("VOLUME_DELTA", Visibility.COMPONENT_ONLY, false, true,
                    LiveReadiness.EXPERIMENTAL,
                    "복합 전략 내부 부품 전용(매수/매도 압력 다이버전스). 단독 실전 미검증.",
                    ANY_TF, List.of(),
                    "[내부 부품] 누적 볼륨 Delta + 다이버전스 필터 지표 (복합 전략 조합용)"),

            // ══════════════════════════════════════════════════════════════════════
            // ③ LEGACY_HIDDEN — 운영 DB RUNNING·이력·V41 호환 보존 (6종, UI 숨김·신규 실전/동적 차단)
            // ══════════════════════════════════════════════════════════════════════
            e("H4_SQUEEZE_BREAKOUT", Visibility.LEGACY_HIDDEN, true, true,
                    LiveReadiness.DEPRECATED,
                    "2026-12-14 8코인 H1 검증 FAIL 기각(BT -16.62%, PF 0.63, WF 0/8). "
                            + "근거: docs/evidence/h4-squeeze-validation-20261214.txt. 실자금 생성 차단 및 재현용 보존.",
                    H1_ONLY, List.of("BTC", "ETH", "SOL"),
                    "[기각·보존] H4 변동성 수축 후 돌파 (H1 전용) — 2026-12-14 8코인 H1 검증에서 FAIL 기각되어 "
                            + "신규 실전·동적 세션 생성이 차단되었습니다(재현용 보존)."),

            e("COMPOSITE_MOMENTUM", Visibility.LEGACY_HIDDEN, true, true,
                    LiveReadiness.DEPRECATED,
                    "V1 무필터 구버전. V41 스케줄러·StrategySelector 호환 위해 등록 유지, 신규 실전/동적 차단 (V2 사용 권장).",
                    ANY_TF, List.of(),
                    "[보존·숨김] 구버전 모멘텀 혼합 (MACD+VWAP+GRID). COMPOSITE_MOMENTUM_ICHIMOKU_V2로 대체됨."),

            e("COMPOSITE_MOMENTUM_ICHIMOKU", Visibility.LEGACY_HIDDEN, true, true,
                    LiveReadiness.DEPRECATED,
                    "V1 Ichimoku 구버전. 운영 PAPER RUNNING 세션 보존 위해 등록 유지, 신규 실전/동적 차단 (V2 사용 권장).",
                    ANY_TF, List.of(),
                    "[보존·숨김] 구버전 모멘텀+Ichimoku V1. 실행 중인 기존 모의세션 호환용(V2로 대체됨)."),

            e("COMPOSITE_MTF_MOMENTUM_CLOSED", Visibility.LEGACY_HIDDEN, true, true,
                    LiveReadiness.DEPRECATED,
                    "수퍼트렌드 전향 검증 팔 A(완결 상위봉). 운영 PAPER RUNNING 세션 보존 위해 등록 유지, 신규 실전/동적 차단.",
                    ANY_TF, List.of(),
                    "[보존·숨김] MTF 모멘텀 완결 상위봉 검증 팔 A. 실행 중인 기존 모의세션 호환용."),

            e("COMPOSITE_MTF_BTC_STRICT", Visibility.LEGACY_HIDDEN, true, false,
                    LiveReadiness.DEPRECATED,
                    "2026-12-21 FD17 2차 실행 구현 퇴역 완료(COMPOSITE_MTF_BTC와 No-op 중복, 운영 DB RUNNING 0·4개월 정지 확인). 과거 DB 키 조회 호환용 보존.",
                    ANY_TF, List.of(),
                    "[퇴역·호환 보존] COMPOSITE_MTF_BTC와 동일하여 실행 등록이 제거된 구버전 키(과거 이력 조회 호환용)."),

            e("TEST_TIMED", Visibility.LEGACY_HIDDEN, false, true,
                    LiveReadiness.DEPRECATED,
                    "실전매매 동작 검증용 시험 도구(TEST_TOOL). 실제 시장 신호 없음 — 수익 전략 아님, 신규 실전/동적 차단.",
                    ANY_TF, List.of(),
                    "[보존·숨김] 실전매매 주문 경로 동작 검증용 테스트 전략 (M1·KRW-ETH 고정).")
    );

    private StrategyCatalog() {}

    private static Map.Entry<String, Entry> e(
            String name, Visibility visibility, boolean composite, boolean implemented,
            LiveReadiness readiness, String readinessReason,
            List<String> allowedTimeframes, List<String> recommendedCoins, String description) {
        return Map.entry(name, new Entry(
                name, visibility, composite, implemented, readiness,
                readinessReason, allowedTimeframes, recommendedCoins, description));
    }

    /** 전략명으로 카탈로그 항목을 조회한다. */
    public static Optional<Entry> find(String name) {
        if (name == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(CATALOG.get(name));
    }

    /** 전체 카탈로그 불변 맵을 반환한다. */
    public static Map<String, Entry> all() {
        return CATALOG;
    }

    /** 전략의 허용 타임프레임 목록을 반환한다. 비어 있으면 전체 타임프레임 허용. */
    public static List<String> allowedTimeframes(String name) {
        return find(name).map(Entry::allowedTimeframes).orElse(ANY_TF);
    }

    /** 전략의 노출 티어를 반환한다. 미등록 전략은 {@link Visibility#LEGACY_HIDDEN}으로 보수 처리. */
    public static Visibility visibility(String name) {
        return find(name).map(Entry::visibility).orElse(Visibility.LEGACY_HIDDEN);
    }

    /** 매매·백테스트 UI 노출 대상(핵심 전략)인지 반환한다. */
    public static boolean isTradable(String name) {
        return find(name).map(Entry::isTradable).orElse(false);
    }
}
