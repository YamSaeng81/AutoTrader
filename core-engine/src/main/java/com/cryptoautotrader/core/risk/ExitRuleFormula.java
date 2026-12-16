package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.IndicatorUtils;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * SL/TP·time stop 공식의 <b>단일 출처</b> — LIVE·DYNAMIC·PAPER·BACKTEST 네 경로가 모두 여기를 쓴다.
 *
 * <h3>왜 core-engine 으로 올렸나 (2026-09-08)</h3>
 * <p>이 공식은 {@code web-api} 의 {@code ExitRuleCalculator} 에 있었다. 그런데
 * {@code BacktestEngine} 은 {@code core-engine} 에 있고 <b>모듈 의존 방향이 web-api → core-engine</b>
 * 이라, 백테스트는 실전 공식을 <b>호출할 수 없었다.</b> 그래서 백테스트만 다른 공식을 쓰게 됐다:</p>
 *
 * <pre>
 *                    BACKTEST(수정 전)          LIVE · DYNAMIC · PAPER
 *   SL 폭            항상 5.0% 고정              clamp(ATR/가격 × 1.5, floor, 8%)
 *   ATR 반영         안 함                       함
 *   TP 폭            SL × 2 = 항상 10%           min(SL × 2, 8%)
 *   시간 초과 청산    없음                        maxHoldHours (운영 24h)
 * </pre>
 *
 * <p>결함은 "누가 잊었다" 가 아니라 <b>패키지 배치가 공유를 물리적으로 막고 있었다</b> 는 것이다.
 * 검사를 추가해도 못 고친다 — 배치를 바꿔야 사라진다. 그래서 옮겼다.</p>
 *
 * <h3>영향 (판정을 양방향으로 왜곡했다)</h3>
 * <ul>
 *   <li>워치리스트는 ATR 하한을 통과한 고변동 알트다. 실전 SL 은 8% 까지 넓어지는데 백테스트는
 *       5% 고정 → <b>백테스트가 실전보다 훨씬 자주 손절됐다.</b></li>
 *   <li>백테스트 TP 10% 는 실전이 결코 설정하지 않는 값이다. {@link #TP_PCT_MAX} 주석 그대로 —
 *       <i>넓은 SL 은 반드시 맞고 넓은 TP 는 사실상 안 맞는다</i> (07-31 개편 후 5일간 익절 0건/손절 3건).</li>
 *   <li>운영 동적 세션 청산 83건 중 <b>TIME_STOP 이 39건(47%)</b> 인데 백테스트에는 그 경로가
 *       아예 없었다 — 거래 모집단 자체가 달랐다.</li>
 * </ul>
 *
 * <h3>이름이 비슷한 셋을 구분할 것</h3>
 * <ul>
 *   <li><b>{@code ExitRuleFormula}</b>(여기) — SL/TP 폭과 time stop 을 정하는 <b>공식</b>. 단일 출처.</li>
 *   <li>{@link ExitRuleChecker} — 정해진 SL/TP 에 <b>도달했는지</b> 판정 + 트레일링 + 사이징.</li>
 *   <li>{@code ExitRuleCalculator}(web-api) — 이제 이 클래스로의 <b>얇은 위임</b>일 뿐이다.
 *       세션 오버라이드({@code ExitRuleOverrides}) 해석만 담당한다.</li>
 * </ul>
 *
 * <p>상태가 없다. 상수를 바꾸면 {@link #BACKTEST_RULESET_VERSION} 을 함께 올릴 것 —
 * 올리지 않으면 <b>다른 규칙의 백테스트가 한 표본에 섞이고</b>, 수정 전 Walk Forward 결과가
 * 그대로 실자본 승인 근거로 쓰인다.</p>
 */
public final class ExitRuleFormula {

    private ExitRuleFormula() {}

    /**
     * 백테스트 규칙 버전 — <b>저장된 백테스트 결과가 현재 코드의 거동을 대표하는가</b>를 가르는 값.
     *
     * <p>{@code backtest_run.exit_rules_version} 에 기록되고 {@code WalkForwardValidationGate} 가
     * 이 값보다 낮은 실행을 <b>근거로 인정하지 않는다.</b> 게이트는 조합별 <b>최신</b> 실행만 보므로,
     * 이 장치가 없으면 <b>재실행되지 않은 조합은 수정 전 판정을 영구히 유지한다</b> —
     * 조용히 낡은 근거로 실자본이 승인된다.</p>
     *
     * <h3>언제 올리는가</h3>
     * <p>이름과 DB 컬럼명은 09-08 의 흔적이라 청산 규칙만 가리키는 것처럼 보이지만, 실제 기준은
     * 그보다 넓다: <b>같은 입력에 대해 백테스트가 다른 결과를 내게 만드는 변경이면 전부</b> 올린다.
     * 청산 공식뿐 아니라 전략 구성·신호 평가 입력·손익 회계·look-ahead 수정이 모두 해당한다.
     * 09-18 에 실제로 그 함정을 밟았다 — 청산 규칙이 아니라는 이유로 올리지 않을 뻔했고,
     * 그랬다면 다른 전략 구성으로 돌린 v2 결과가 계속 실자본을 승인했을 것이다.</p>
     *
     * <p>이력:</p>
     * <ul>
     *   <li>1 — 2026-09-08 이전. 백테스트가 SL 5% 고정 · TP 10% · time stop 없음으로 돌던 시기.
     *       그리고 {@code updateTrailingStops} 의 손실 구간 SL 조임(= 실질 0.3% 손절)이 살아 있던 시기.</li>
     *   <li>2 — 2026-09-08. 네 경로가 이 공식을 공유. 백테스트에 ATR 기반 SL·TP 상한·time stop 적용.</li>
     *   <li>3 — 2026-09-18. 청산 규칙은 그대로지만 <b>백테스트가 재는 대상이 달라졌다</b>:
     *       COMPOSITE 계열이 운영과 같은 구성으로 통일(이전엔 정의가 셋이었다) ·
     *       COMPOSITE 가 국면 적응형으로 전환 · 평가 입력에 timeframe 주입 ·
     *       BTC_MARKET_GUARD 가 종료된 봉만 참조(look-ahead 제거) ·
     *       기간 종료 미청산 포지션을 강제청산해 성과 지표에 반영 ·
     *       SELL 순손익에서 진입 수수료 차감(운영 realizedPnl 과 정의 일치).
     *       v2 결과는 <b>다른 전략을, 미래를 보면서, 다른 손익 정의로</b> 잰 값이다.</li>
     *   <li>4 — 2026-09-21. <b>MTF 상위봉 경계가 바뀌었다</b>(Wave 3-L). {@code CandleDownsampler}
     *       가 리스트 0번 인덱스부터 묶어, 창이 매 캔들 1칸씩 미끄러지는 탓에 상위봉 구성이
     *       <b>조회 시점마다 달라졌다</b>(창이 500 에 차기 전까지는 고정이라 워밍업 구간과 본
     *       구간의 거동까지 달랐다). 이제 캔들 시각을 epoch 기준으로 정렬해 묶고 선두의 잘린
     *       봉을 버린다. MTF_CONFIRMED · COMPOSITE_PULLBACK_MTF 의 HTF 판정이 전부 달라지므로
     *       v3 이하 결과는 이 두 계열에 대해 근거가 되지 못한다.
     *       <br>같은 날 <b>GRID 레벨 해제</b>도 함께 고쳤다(Wave 3-I) — 매수는 하위 30%,
     *       해제는 상위 30% 에서만 시도돼 두 집합이 구조적으로 겹치지 않았고, 한 번 잡은
     *       레벨이 사실상 영구히 잠겼다. GRID 는 COMPOSITE 계열의 0.2 가중 성분이므로
     *       COMPOSITE 결과도 달라진다.</li>
     *   <li>5 — 2026-12-02. Composite GRID votes no longer reserve price levels before a fill.
     *       Momentum/CMI/MTF momentum and RegimeRouter (including MTF_CONFIRMED) signals change;
     *       standalone GRID and DAILY_SMA20 signal behaviour is unchanged. Version 4 backtests
     *       remain historical records and cannot authorize current live creation.</li>
     *   <li>6 — 2026-12-11. <b>4엔진 정합성 교정 및 M15 기본화(Phase 0 Wave 1~2)</b>:
     *       트레일링 TP의 다음 봉 고가 미래 참조(look-ahead) 제거 ·
     *       청산 평가 순서 교정(TIME_STOP → 봉 i 전략 SELL → 봉 i+1 장중 SL/TP) ·
     *       진입 봉 장중 SL/TP 판정 포함 ·
     *       RANGE 레짐 판정을 운영 3엔진과 같은 {@code detectRaw()}로 통일 ·
     *       {@code BlackSwanGuard} 백테스트 반영 ·
     *       {@code strategySignalExitEnabled} 및 세션 SL/TP 오버라이드({@code strategyParams}) 반영 ·
     *       전략 SELL 최소 보유시간 타임프레임 비례 3봉 환산({@code M15=45분}, {@code H1=180분}).</li>
     * </ul>
     */
    public static final int BACKTEST_RULESET_VERSION = 6;

    // ── 손절폭 (2026-07-31 전면 개편 → 08-05 재조정, 원래 DynamicTradingService 소재) ──────
    //
    // 개편 전: 세션 고정 stopLossPct(5%) 또는 전략 제안값을 그대로 사용. 07-29~31 실측에서
    //   청산 6건이 전부 SL 강제청산(전략 SELL 청산 0건)이었고, 실현률이 SL 폭보다 정확히
    //   수수료(0.07~0.24%p)만큼만 나빴다. 즉 손실은 전략 판단이 아니라 **청산 규칙**이 만들었다.
    //   같은 신호들의 사후 4h 수익률은 평균 −0.17%(KAITO +1.23%)로 거의 중립 = 교과서적 휩쏘.
    //   워치리스트는 ATR 하한을 통과한 고변동 알트인데 SL 3~5%는 1 ATR 에도 못 미친다.
    //
    // 개편 후: SL 폭 = clamp(ATR(14)/가격 × SL_ATR_MULTIPLIER, floorPct, SL_PCT_MAX).
    //   floorPct(세션 설정값)는 이제 상한이 아니라 **하한**이다.
    //
    // 재조정(2026-08-05): 방향은 옳았으나 **폭이 과했다**. META2 는 ATR 3.48% → SL 폭 6.96%,
    //   실현 −7.05%/−7.08% 로 초과분이 체결 오버슛 0.22% + 수수료 0.09% 뿐이었다
    //   = 손실의 거의 전부가 SL 폭 자체. 배수 2.0 → 1.5, 상한 12% → 8%.
    private static final int SL_ATR_PERIOD = 14;

    /** ATR 배수 — 1.5 ATR 밖에 SL 을 두어 정상 등락(1 ATR 내외)에 털리지 않게 한다. */
    private static final BigDecimal SL_ATR_MULTIPLIER = new BigDecimal("1.5");

    /** SL 폭 상한 % — 초저유동 종목의 비정상 ATR 로 손실이 무한정 커지는 것을 막는 안전판. */
    private static final BigDecimal SL_PCT_MAX = new BigDecimal("8.0");

    /** 익절 = 손절폭 × 이 배수 (손익비 2:1 유지) */
    private static final BigDecimal TP_RR_MULTIPLIER = new BigDecimal("2.0");

    /**
     * TP 폭 상한 % — <b>손익비보다 도달 가능성이 우선</b>이다.
     *
     * <p>2026-08-05 실측: TP 를 SL 폭의 2배로 따라 키우다 보니 KRW-META2 는 TP 가 <b>+14.10%</b>
     * 로 잡혔다. 넓은 SL 은 반드시 맞고 넓은 TP 는 사실상 안 맞는다 — 07-31 개편 이후 5일간
     * <b>익절 0건 / 손절 3건</b>이 그 결과다. SL 상한(8%)과 짝을 맞춰 TP 도 8% 로 자른다.
     * 이 구간에서는 손익비가 2:1 아래로 내려가지만, 도달하지 않는 TP 의 명목 손익비보다
     * 실현되는 TP 가 낫다.</p>
     */
    private static final BigDecimal TP_PCT_MAX = new BigDecimal("8.0");

    /**
     * 이 클래스가 매매 거동에 쓰는 상수 전체 — 규칙 지문({@code RulesetRegistry})에 담긴다.
     *
     * <p>지문의 {@code exit.*} 키는 {@code ExitRuleConfig}(DB 설정)에서 나오는데,
     * <b>SL/TP 를 실제로 계산하는 곳은 여기다.</b> 이 상수들이 지문 밖에 있으면
     * {@code SL_ATR_MULTIPLIER} 를 1.5 → 2.0 으로 바꿔 손절폭이 33% 넓어져도 지문이 그대로다
     * — <b>서로 다른 규칙의 거래가 한 표본에 섞인다.</b></p>
     *
     * <p>새 상수를 추가하면 여기에도 넣을 것. 빠뜨리면
     * {@code RulesetFingerprintTest.everyExitCalculatorConstantIsFingerprinted} 가 깨진다.</p>
     */
    public static Map<String, String> behaviorParams() {
        Map<String, String> m = new LinkedHashMap<>();
        m.put("slAtrPeriod", Integer.toString(SL_ATR_PERIOD));
        m.put("slAtrMultiplier", plain(SL_ATR_MULTIPLIER));
        m.put("slPctMax", plain(SL_PCT_MAX));
        m.put("tpRrMultiplier", plain(TP_RR_MULTIPLIER));
        m.put("tpPctMax", plain(TP_PCT_MAX));
        return m;
    }

    private static String plain(BigDecimal v) {
        return v.stripTrailingZeros().toPlainString();
    }

    /** 기본 배수 — 호출부가 오버라이드를 갖고 있지 않을 때 쓴다. */
    public static BigDecimal defaultSlAtrMultiplier() {
        return SL_ATR_MULTIPLIER;
    }

    /** 기본 배수 — 호출부가 오버라이드를 갖고 있지 않을 때 쓴다. */
    public static BigDecimal defaultTpRrMultiplier() {
        return TP_RR_MULTIPLIER;
    }

    /**
     * 손절폭(%) 결정 — {@code clamp(ATR(14)/가격 × 배수, floorPct, SL_PCT_MAX)}.
     *
     * <p>{@code floorPct}(세션 설정값)는 <b>하한</b>이다. 변동성이 큰 종목일수록 SL 이 넓어져,
     * 정상 등락(1 ATR 내외)에 강제청산되는 휩쏘를 막는다. ATR 계산이 불가능하면(캔들 부족 등)
     * floorPct 그대로 폴백한다.</p>
     *
     * @param slAtrMultiplier null 이면 {@link #SL_ATR_MULTIPLIER} 기본값
     */
    public static BigDecimal resolveStopLossPct(BigDecimal floorPct, List<Candle> candles,
                                                 BigDecimal currentPrice, BigDecimal slAtrMultiplier) {
        if (floorPct == null) {
            floorPct = BigDecimal.ZERO;
        }
        if (candles == null || currentPrice == null || currentPrice.compareTo(BigDecimal.ZERO) <= 0) {
            return floorPct;
        }
        try {
            BigDecimal atr = IndicatorUtils.atr(candles, SL_ATR_PERIOD);
            if (atr == null || atr.compareTo(BigDecimal.ZERO) <= 0) {
                return floorPct;
            }
            BigDecimal atrPct = atr.divide(currentPrice, 8, RoundingMode.HALF_UP)
                    .multiply(BigDecimal.valueOf(100));
            return atrPct.multiply(slAtrMultiplier != null ? slAtrMultiplier : SL_ATR_MULTIPLIER)
                    .max(floorPct).min(SL_PCT_MAX);
        } catch (Exception e) {
            // ATR 계산 데이터 부족 등 — 진입을 막을 사유는 아니므로 floorPct 로 진행
            return floorPct;
        }
    }

    /**
     * 익절가 결정 — {@code min(진입가 × (1 + SL폭 × 2), 진입가 × (1 + TP_PCT_MAX))}.
     *
     * <p>기본은 실제 채택된 SL 폭의 {@link #TP_RR_MULTIPLIER}배(손익비 2:1)지만
     * {@link #TP_PCT_MAX} 로 자른다. SL 만 넓히고 TP 를 그대로 두면 손익비가 무너지고,
     * TP 까지 따라 키우면 영영 도달하지 않는다.</p>
     *
     * @param tpRrMultiplier null 이면 {@link #TP_RR_MULTIPLIER} 기본값
     */
    public static BigDecimal resolveTakeProfitPrice(BigDecimal currentPrice, BigDecimal stopLossPrice,
                                                     BigDecimal suggestedTakeProfit,
                                                     BigDecimal tpRrMultiplier) {
        if (currentPrice == null || currentPrice.compareTo(BigDecimal.ZERO) <= 0) {
            return null; // 현재가가 없거나 0 이하 — 익절가를 정의할 수 없으므로 null 반환
        }
        BigDecimal effectiveSlPct = BigDecimal.ONE
                .subtract(stopLossPrice.divide(currentPrice, 8, RoundingMode.HALF_UP))
                .multiply(BigDecimal.valueOf(100));
        BigDecimal targetTpPct = effectiveSlPct
                .multiply(tpRrMultiplier != null ? tpRrMultiplier : TP_RR_MULTIPLIER)
                .min(TP_PCT_MAX);
        BigDecimal atrTakeProfitPrice = currentPrice.multiply(BigDecimal.ONE.add(
                        targetTpPct.divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP)))
                .setScale(8, RoundingMode.HALF_UP);
        if (suggestedTakeProfit == null) {
            return atrTakeProfitPrice;
        }
        BigDecimal tpCeilingPrice = currentPrice.multiply(BigDecimal.ONE.add(
                        TP_PCT_MAX.divide(BigDecimal.valueOf(100), 6, RoundingMode.HALF_UP)))
                .setScale(8, RoundingMode.HALF_UP);
        return suggestedTakeProfit.max(atrTakeProfitPrice).min(tpCeilingPrice);
    }

    /**
     * 시간 초과 청산(time stop) 판정 — 손익과 무관하게, 보유시간이 {@code maxHoldHours} 를
     * 넘으면 청산 대상이다. {@code maxHoldHours} 가 null 이거나 0 이하면 비활성(항상 false).
     *
     * <p>가격 기반 SL/TP 만 있으면 저변동 종목(스테이블코인 등)은 어느 쪽에도 영원히 도달하지
     * 못해 자본이 무기한 묶인다 — DYNAMIC 세션 38 KRW-RLUSD 42시간 고착(2026-07-31),
     * LIVE 세션 194 BTC 136시간 고착(2026-08-06)이 같은 원인이다.</p>
     */
    public static boolean shouldTimeStop(Integer maxHoldHours, Instant openedAt, Instant now) {
        if (maxHoldHours == null || maxHoldHours <= 0 || openedAt == null) {
            return false;
        }
        return Duration.between(openedAt, now).toHours() >= maxHoldHours;
    }
}
