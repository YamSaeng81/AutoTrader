package com.cryptoautotrader.core.backtest;

import com.cryptoautotrader.core.metrics.MetricsCalculator;
import com.cryptoautotrader.core.metrics.PerformanceReport;
import com.cryptoautotrader.core.model.TradeRecord;
import com.cryptoautotrader.strategy.Candle;
import lombok.Builder;
import lombok.Getter;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

/**
 * Walk Forward Test: Overfitting 방지를 위한 In-Sample / Out-of-Sample 분할 테스트.
 *
 * <h3>2026-04-15 구조 개선 (20260415_analy.md Tier 1 §2)</h3>
 * <ul>
 *   <li>기존 {@code step = (totalSize - windowSize) / (windowCount - 1)} 공식은 정수 나눗셈
 *       truncation 영향으로 윈도우 간 gap 또는 overlap 이 발생할 수 있어, OOS 독립성
 *       보장이 깨질 여지가 있었다. 이를 {@code step = windowSize} 로 고정하여 contiguous
 *       non-overlapping rolling 을 강제한다.</li>
 *   <li>{@link Mode#ANCHORED} 모드를 추가해 train 셋이 누적 확장되는 전통적 anchored
 *       walk-forward 를 지원한다.</li>
 *   <li>per-window 결과를 단순 합산하던 overfitting score 와 별도로, 모든 윈도우의
 *       OOS 거래를 시간순으로 병합한 {@code aggregatedOutSampleMetrics} 를 계산한다.
 *       이는 "OOS 합계 수익률" 대체재로 통계적으로 더 견고하다.</li>
 * </ul>
 */
public class WalkForwardTestRunner {

    private final BacktestEngine backtestEngine = new BacktestEngine();

    public enum Mode {
        /** 고정 크기 train/test 윈도우를 시간축을 따라 비겹침(non-overlapping) 이동. */
        ROLLING,
        /** train 셋이 누적 확장(0 → k*testSize)되고 test 는 고정 크기 연속 구간. */
        ANCHORED
    }

    /**
     * 과적합 점수 계산식 — 2026-10-28 리뷰 12차 (docs/WF_PERIOD_BIAS_FIX.md (가)).
     *
     * <p>윈도우마다 IS·OOS 수익률을 <b>평가 봉 1개당 로그 성장률</b> {@code g = ln(1+R/100) / 평가봉수}
     * 로 바꿔 {@code max(0, (g_IS − g_OOS) / g_IS)} 를 낸다. 이전 식은 누적 수익률을 그대로 비교해
     * 학습 비율 0.7 에서 성과 저하가 없어도 0.571 → OVERFITTING 이었다.
     * 바꾼 것은 비교 단위 하나다 — 대상(IS > 0 윈도우)·0 하한·평균·임계값 0.5/0.3·표본 하한은 같다.
     */
    public static final String SCORE_METHOD = "PER_BAR_LOG_V1";

    @Getter
    @Builder
    public static class WalkForwardResult {
        private final Mode mode;
        private final List<WindowResult> windows;
        /**
         * {@link #SCORE_METHOD} 로 낸 점수. 판정({@link #verdict})은 이 값으로 낸다.
         * 평가 봉 수가 0 이거나 로그가 정의되지 않는 윈도우가 있으면 <b>null</b> 이고 판정은
         * {@link #VERDICT_INSUFFICIENT_DATA} 다 — 비유한 값을 담지 않는다.
         */
        private final BigDecimal overfittingScore;
        /**
         * 이전 식(누적 수익률 그대로 비교)으로 같은 윈도우를 잰 점수 — 비교·감사용, 판정에 쓰지 않는다.
         * 윈도우 수익률 자체가 예열로 바뀌었으므로 2026-10-28 이전 결과(B WF 등)의 점수와 같지 않다.
         */
        private final BigDecimal rawOverfittingScore;
        /** {@link #overfittingScore} 의 계산식. */
        private final String scoreMethod;
        /** ACCEPTABLE, CAUTION, OVERFITTING, INSUFFICIENT_DATA, HOLD_OUT_FAILED */
        private final String verdict;
        /**
         * <b>튜닝 구간</b>의 모든 OOS 윈도우 거래를 병합해 계산한 단일 성과 지표.
         *
         * <p>홀드아웃 거래는 여기에 섞지 않는다. 튜닝 구간 OOS 는 파라미터 선택에 쓰인 기간의
         * 밖이라는 뜻일 뿐이고, 홀드아웃은 그 선택 과정 전체를 보지 못한 독립 표본이다.
         * 둘을 합치면 독립 표본이 다수의 튜닝 표본에 묻혀 최종 판정에서 사라진다.
         */
        private final PerformanceReport aggregatedOutSampleMetrics;
        /** 홀드아웃 구간 단독 성과. holdOutCutoff 를 주지 않았으면 null. */
        private final PerformanceReport holdOutMetrics;
        /**
         * 홀드아웃이 최종 게이트를 통과했는지. holdOutCutoff 를 주지 않았으면 null.
         *
         * <p>false 면 {@link #verdict} 도 {@link #VERDICT_HOLD_OUT_FAILED} 가 된다 —
         * 화면·리포트·승격 게이트가 verdict 만 보는 경로가 있어서, 여기서만 실패로 남기면
         * 아무도 보지 않는다.
         */
        private final Boolean holdOutPassed;
        /** 과적합 하락률을 실제로 계산한 IS 양수 윈도우 수. */
        private final int dropRateSamples;
        /** 병합 OOS 기대값(expectancyPct)이 0 초과인지 여부. */
        private final boolean oosProfitable;
        /**
         * 승격 적격 여부 (과적합 판정 + OOS 표본 + OOS 양수 기대값 단일 기준).
         * {@link WalkForwardTestRunner#evaluateEligibility(String, PerformanceReport)} 로 계산한다.
         */
        private final boolean promotionEligible;
        /** 승격 적격/부적격 판정 사유. */
        private final String eligibilityReason;
    }

    /**
     * Walk-Forward 결과의 승격 적격성 판정 결과 (단일 진실 원천).
     *
     * <p>{@code verdict} 는 과적합 정도(IS→OOS 하락률)의 의미를 유지하고,
     * 실제 수익성·표본 적격 여부는 이 레코드로 분리해 게이트·API·화면·텔레그램이
     * 동일한 기준으로 판정하도록 한다.</p>
     *
     * @param oosProfitable     OOS 기대값이 0 초과인지 여부
     * @param promotionEligible 승격 게이트 통과 적격 여부
     * @param reason            적격/부적격 사유
     */
    public record PromotionEligibility(boolean oosProfitable, boolean promotionEligible, String reason) { }

    @Getter
    @Builder
    public static class WindowResult {
        private final int windowIndex;
        private final PerformanceReport inSampleMetrics;
        private final PerformanceReport outSampleMetrics;
        private final Instant inSampleStart;
        private final Instant inSampleEnd;
        private final Instant outSampleStart;
        private final Instant outSampleEnd;
        /** 엔진이 센 평가 대상 봉 수 ({@link BacktestResult#getEvaluatedBars()}). */
        private final int inSampleEvaluatedBars;
        private final int outSampleEvaluatedBars;
        /** 지표 이력으로만 받은 구간 직전 봉 수 ({@link BacktestResult#getWarmupBars()}). */
        private final int inSampleWarmupBars;
        private final int outSampleWarmupBars;
        /** 평가 봉 1개당 로그 성장률. 평가 봉이 0 이거나 수익률 ≤ −100% 면 null(정의 안 됨). */
        private final BigDecimal inSamplePerBarLogGrowth;
        private final BigDecimal outSamplePerBarLogGrowth;
    }

    /** 레거시 시그니처 — ROLLING 모드로 동작. */
    public WalkForwardResult run(BacktestConfig config, List<Candle> candles,
                                  double inSampleRatio, int windowCount) {
        return run(config, candles, inSampleRatio, windowCount, Mode.ROLLING, null);
    }

    public WalkForwardResult run(BacktestConfig config, List<Candle> candles,
                                  double inSampleRatio, int windowCount, Mode mode) {
        return run(config, candles, inSampleRatio, windowCount, mode, null);
    }

    /**
     * §12 look-ahead bias 방지 오버로드.
     *
     * <p>{@code holdOutCutoff} 가 non-null 이면, 캔들 목록을 시간 기준으로 두 구간으로 분리한다.
     * <ul>
     *   <li><b>튜닝 구간</b> — cutoff 이전: IS + OOS 윈도우에 모두 사용 가능.</li>
     *   <li><b>홀드아웃 검증 구간</b> — cutoff 이후: OOS 전용. IS 윈도우에 포함되면 즉시 예외.</li>
     * </ul>
     * 이를 통해 "파라미터 선택 시 사용한 데이터와 최종 검증 데이터의 겹침"을 원천 차단한다.</p>
     *
     * @param holdOutCutoff 홀드아웃 검증 시작 시각. null 이면 기존 동작과 동일.
     * @throws IllegalArgumentException IS 윈도우가 holdOutCutoff 이후 캔들을 포함할 경우.
     */
    public WalkForwardResult run(BacktestConfig config, List<Candle> candles,
                                  double inSampleRatio, int windowCount, Mode mode,
                                  Instant holdOutCutoff) {
        if (candles == null || candles.isEmpty() || windowCount <= 0) {
            return empty(mode);
        }

        // §12 look-ahead 가드: holdOutCutoff 가 지정된 경우 캔들을 튜닝/홀드아웃 구간으로 분리.
        // IS 윈도우는 cutoff 이전 캔들만 사용해야 한다.
        if (holdOutCutoff != null) {
            validateHoldOut(candles, holdOutCutoff);
            // cutoff 이전 캔들만 WF 대상으로 사용 — cutoff 이후 캔들은 OOS 전용
            List<Candle> tuningCandles = candles.stream()
                    .filter(c -> !c.getTime().isAfter(holdOutCutoff))
                    .toList();
            if (tuningCandles.isEmpty()) {
                throw new IllegalArgumentException(
                        "holdOutCutoff(" + holdOutCutoff + ") 이전 캔들이 없습니다. "
                        + "튜닝 기간에 데이터가 충분한지 확인하세요.");
            }
            // 홀드아웃 구간을 OOS로 추가하는 특수 윈도우 포함한 결과 반환
            return runWithHoldOut(config, tuningCandles, candles, inSampleRatio, windowCount, mode, holdOutCutoff);
        }

        // 윈도우 OOS 거래를 그대로 모은다. 이전에는 병합 지표를 위해 OOS 구간을 한 번 더 돌렸다 —
        // 개별 윈도우와 병합 OOS 가 같은 경로(같은 예열·같은 실행)를 쓴다는 것을 구조로 보장한다.
        List<TradeRecord> oosTrades = new ArrayList<>();
        List<WindowResult> windows = (mode == Mode.ANCHORED)
                ? runAnchored(config, candles, inSampleRatio, windowCount, oosTrades)
                : runRolling(config, candles, inSampleRatio, windowCount, oosTrades);

        Score score = score(windows);

        // ── 모든 OOS 거래를 시간순으로 병합해 단일 성과 지표 계산 ──
        // 판정보다 **먼저** 계산한다 — 표본 수를 봐야 판정이 의미를 갖는지 알 수 있다.
        // 정렬 키가 같은 거래는 윈도우 순서를 유지한다(안정 정렬).
        oosTrades.sort(Comparator.comparing(TradeRecord::getExecutedAt));
        PerformanceReport aggregated = MetricsCalculator.calculate(oosTrades, config.getInitialCapital(), "OOS_AGGREGATED");

        // 점수를 정의할 수 없는 윈도우가 있으면 판정하지 않는다 — 그 윈도우를 빼면
        // 원금 전액 손실 같은 최악의 구간이 점수에서 사라진다.
        String verdict = score.value() == null ? VERDICT_INSUFFICIENT_DATA
                : resolveVerdict(score.value(), score.samples(), aggregated);
        PromotionEligibility eligibility = evaluateEligibility(verdict, aggregated);

        return WalkForwardResult.builder()
                .mode(mode)
                .windows(windows)
                .overfittingScore(score.value())
                .rawOverfittingScore(score.raw())
                .scoreMethod(SCORE_METHOD)
                .verdict(verdict)
                .aggregatedOutSampleMetrics(aggregated)
                .dropRateSamples(score.samples())
                .oosProfitable(eligibility.oosProfitable())
                .promotionEligible(eligibility.promotionEligible())
                .eligibilityReason(eligibility.reason())
                .build();
    }

    // ── 점수 ──────────────────────────────────────────────────

    /** value 가 null 이면 정의되지 않는 윈도우가 있었다는 뜻이다. */
    record Score(BigDecimal value, BigDecimal raw, int samples) { }

    /**
     * 윈도우별 IS→OOS 하락률 평균. IS 수익률이 양수인 윈도우만 센다(이전 식과 같다).
     * {@link #SCORE_METHOD} 값과 이전 식 값을 같은 윈도우로 함께 낸다.
     */
    static Score score(List<WindowResult> windows) {
        BigDecimal rawTotal = BigDecimal.ZERO;
        double total = 0;
        int samples = 0;
        boolean defined = true;
        for (WindowResult w : windows) {
            BigDecimal inPct = w.getInSampleMetrics().getTotalReturnPct();
            BigDecimal outPct = w.getOutSampleMetrics().getTotalReturnPct();
            if (inPct.compareTo(BigDecimal.ZERO) <= 0) continue;
            samples++;
            rawTotal = rawTotal.add(inPct.subtract(outPct)
                    .divide(inPct, 4, RoundingMode.HALF_UP)
                    .max(BigDecimal.ZERO));

            BigDecimal gIn = w.getInSamplePerBarLogGrowth();
            BigDecimal gOut = w.getOutSamplePerBarLogGrowth();
            if (gIn == null || gOut == null || gIn.signum() <= 0) {
                defined = false;
                continue;
            }
            double drop = (gIn.doubleValue() - gOut.doubleValue()) / gIn.doubleValue();
            if (!Double.isFinite(drop)) {
                defined = false;
                continue;
            }
            total += Math.max(0, drop);
        }
        if (samples == 0) {
            return new Score(BigDecimal.ZERO, BigDecimal.ZERO, 0);
        }
        BigDecimal raw = rawTotal.divide(BigDecimal.valueOf(samples), 4, RoundingMode.HALF_UP);
        BigDecimal value = defined
                ? BigDecimal.valueOf(total / samples).setScale(4, RoundingMode.HALF_UP)
                : null;
        return new Score(value, raw, samples);
    }

    /**
     * 평가 봉 1개당 로그 성장률 {@code ln(1 + R/100) / bars}.
     * 평가 봉이 없거나 수익률이 −100% 이하라 로그가 정의되지 않으면 null.
     */
    static BigDecimal perBarLogGrowth(BigDecimal returnPct, int evaluatedBars) {
        if (evaluatedBars <= 0 || returnPct == null) return null;
        double ratio = returnPct.doubleValue() / 100.0;
        if (ratio <= -1.0) return null;
        double g = Math.log1p(ratio) / evaluatedBars;
        return Double.isFinite(g) ? BigDecimal.valueOf(g) : null;
    }

    // ── 판정 ──────────────────────────────────────────────────

    /** 판정을 신뢰할 수 있는 최소 OOS 거래 수. 이 미만이면 {@link #VERDICT_INSUFFICIENT_DATA}. */
    public static final int MIN_OOS_TRADES_FOR_VERDICT = 5;

    /**
     * 표본이 부족해 <b>판정 자체가 불가능</b>함을 뜻한다 — 2026-09-09 신설.
     *
     * <p>"과적합이 아니다"와 구분해야 한다. 이 값은 <b>아무 말도 할 수 없다</b>는 뜻이며,
     * {@code WalkForwardValidationGate} 는 검증 이력이 없는 것과 동일하게 차단한다.</p>
     */
    public static final String VERDICT_INSUFFICIENT_DATA = "INSUFFICIENT_DATA";

    /**
     * 홀드아웃 구간이 최종 게이트를 통과하지 못했음을 뜻한다 — 2026-09-18 신설.
     *
     * <p>이전에는 홀드아웃 백테스트를 돌려 마지막 윈도우로 <b>표시</b>만 하고, 반환값의
     * {@code overfittingScore}·{@code verdict}·{@code aggregatedOutSampleMetrics} 에는
     * 튜닝 구간 값을 그대로 썼다. 홀드아웃 거래를 모으는 코드도 있었으나 실제 집계에
     * 쓰이지 않았다. <b>홀드아웃이 큰 손실이어도 최종 판정이 바뀌지 않는다</b>는 뜻이고,
     * 그렇다면 그것은 독립 최종 게이트가 아니라 표시용 창이다.
     *
     * <p>홀드아웃의 존재 이유는 "파라미터 선택 과정을 보지 못한 표본에서도 성립하는가"이므로,
     * 여기서 실패하면 튜닝 구간 성적이 아무리 좋아도 승격 근거가 될 수 없다.
     */
    public static final String VERDICT_HOLD_OUT_FAILED = "HOLD_OUT_FAILED";

    /**
     * IS→OOS 하락률과 표본 수로 판정을 낸다.
     *
     * <h3>왜 표본 하한이 필요한가 (2026-09-09 운영 실측에서 발견)</h3>
     * <p>하락률은 <b>IS 수익률이 양수인 윈도우</b>에서만 계산된다. 거래가 거의 없으면 그런
     * 윈도우가 하나도 없고, 그러면 {@code avgDropRate} 가 0 으로 남아 <b>가장 좋은 판정인
     * ACCEPTABLE</b> 이 나왔다 — "하락이 없다" 가 아니라 "잴 것이 없다" 인데도.</p>
     *
     * <p>2026-09-09 WF 재검증 80조합 실측에서 실제로 이렇게 나왔다:</p>
     * <pre>
     *   MTF_BTC   / KRW-EUL  / M15  →  ACCEPTABLE,  기대값 −4.160%,  n=2
     *   ICHIMOKU  / KRW-PROM / H1   →  ACCEPTABLE,  기대값  0.000%,  n=0
     * </pre>
     *
     * <p>상장이 최근인 코인(EUL 2026-07-26 · PROM 2026-08-12)이 전부 이 상태였다.
     * 게이트는 자체 표본 하한으로 걸러 실피해는 없었지만, <b>화면·텔레그램·리포트는 verdict 만
     * 보므로 "양호"로 읽혔다.</b> 판정을 내는 쪽에서 막는 것이 옳다.</p>
     */
    private static String resolveVerdict(BigDecimal avgDropRate, int dropRateSamples,
                                          PerformanceReport aggregated) {
        int oosTrades = aggregated != null ? aggregated.getTotalTrades() : 0;
        if (oosTrades < MIN_OOS_TRADES_FOR_VERDICT) {
            return VERDICT_INSUFFICIENT_DATA;
        }
        // IS 수익률이 양수인 윈도우가 하나도 없으면 하락률을 잰 적이 없다는 뜻이다.
        // 이때 avgDropRate 는 0 이지만 그것은 "하락 없음" 이 아니라 "미측정" 이다.
        if (dropRateSamples == 0) {
            return VERDICT_INSUFFICIENT_DATA;
        }
        if (avgDropRate.compareTo(BigDecimal.valueOf(0.5)) > 0) return "OVERFITTING";
        if (avgDropRate.compareTo(BigDecimal.valueOf(0.3)) > 0) return "CAUTION";
        return "ACCEPTABLE";
    }

    /**
     * Walk-Forward 판정과 병합 OOS 지표로 승격 적격성을 평가한다.
     *
     * <p>{@code verdict == ACCEPTABLE} 이더라도 OOS 기대값이 0 이하이면(IS 양수 윈도우 소수에서만
     * 하락률이 0으로 계산된 오탐 포함) {@code promotionEligible = false} 를 반환한다.</p>
     *
     * @param verdict    Walk-Forward 판정값
     * @param aggregated 병합 OOS 성과 지표 (null 가능)
     * @return 승격 적격성 판정 결과
     */
    public static PromotionEligibility evaluateEligibility(String verdict, PerformanceReport aggregated) {
        BigDecimal expectancyPct = aggregated != null ? aggregated.getExpectancyPct() : null;
        Integer totalTrades = aggregated != null ? aggregated.getTotalTrades() : null;
        return evaluateEligibility(verdict, expectancyPct, totalTrades);
    }

    /**
     * 원시 필드(판정값·OOS 기대값·OOS 거래 수)로 승격 적격성을 평가한다.
     * {@code WalkForwardValidationGate} 및 저장된 과거 JSON 이력 조회에서 동일하게 사용한다.
     *
     * @param verdict       Walk-Forward 판정값 (null 가능)
     * @param expectancyPct OOS 기대값(%) (null 가능)
     * @param totalTrades   OOS 거래 수 (null 가능)
     * @return 승격 적격성 판정 결과
     */
    public static PromotionEligibility evaluateEligibility(String verdict, BigDecimal expectancyPct,
                                                           Integer totalTrades) {
        boolean oosProfitable = expectancyPct != null && expectancyPct.signum() > 0;
        if (verdict == null) {
            return new PromotionEligibility(oosProfitable, false,
                    "Walk Forward 검증 이력 없음 — 아직 out-of-sample 기대값이 증명되지 않았습니다.");
        }
        if (VERDICT_INSUFFICIENT_DATA.equals(verdict)) {
            return new PromotionEligibility(oosProfitable, false, String.format(
                    "Walk Forward 판정 불가 — Out-of-Sample 거래가 %d건 미만이라 과적합 여부를 "
                            + "잴 수 없습니다. 상장이 최근이거나 신호가 거의 없는 조합입니다.",
                    MIN_OOS_TRADES_FOR_VERDICT));
        }
        if ("OVERFITTING".equals(verdict)) {
            return new PromotionEligibility(oosProfitable, false,
                    "최근 Walk Forward 판정이 OVERFITTING — In-Sample 대비 Out-of-Sample 성과 하락폭이 커서 "
                            + "기대값을 신뢰할 수 없습니다.");
        }
        if (VERDICT_HOLD_OUT_FAILED.equals(verdict)) {
            return new PromotionEligibility(oosProfitable, false,
                    "홀드아웃 구간 검증 실패 — 파라미터 선택에 쓰이지 않은 독립 기간에서 "
                            + "기대값이 양수가 아니거나 표본이 부족합니다.");
        }
        if (totalTrades == null || totalTrades < MIN_OOS_TRADES_FOR_VERDICT) {
            return new PromotionEligibility(oosProfitable, false, String.format(
                    "Out-of-Sample 거래 표본 부족(n=%s < %d).",
                    totalTrades == null ? "0" : totalTrades, MIN_OOS_TRADES_FOR_VERDICT));
        }
        if (!oosProfitable) {
            return new PromotionEligibility(false, false, String.format(
                    "Out-of-Sample 기대값이 0 이하(expectancyPct=%s%%).",
                    expectancyPct == null ? "N/A" : expectancyPct.toPlainString()));
        }
        return new PromotionEligibility(true, true, String.format(
                "verdict=%s, OOS expectancyPct=%s%%, n=%d",
                verdict, expectancyPct.toPlainString(), totalTrades));
    }

    // ── ROLLING: 고정 크기, contiguous non-overlapping ─────────
    private List<WindowResult> runRolling(BacktestConfig config, List<Candle> candles,
                                           double inSampleRatio, int windowCount,
                                           List<TradeRecord> oosSink) {
        int totalSize = candles.size();
        int windowSize = totalSize / windowCount;
        if (windowSize < 2) return List.of();

        int inSampleSize = Math.max(1, (int) (windowSize * inSampleRatio));
        if (inSampleSize >= windowSize) inSampleSize = windowSize - 1;

        List<WindowResult> windows = new ArrayList<>();
        for (int w = 0; w < windowCount; w++) {
            int start = w * windowSize;                   // step == windowSize 고정
            int isEnd = start + inSampleSize;
            int osEnd = Math.min(start + windowSize, totalSize);
            if (isEnd >= totalSize || osEnd <= isEnd) break;

            windows.add(evaluateWindow(config, candles, w, start, isEnd, osEnd, oosSink));
        }
        return windows;
    }

    // ── ANCHORED: train 누적 확장, test 는 연속 고정 크기 ──────
    private List<WindowResult> runAnchored(BacktestConfig config, List<Candle> candles,
                                            double inSampleRatio, int windowCount,
                                            List<TradeRecord> oosSink) {
        int totalSize = candles.size();
        // 전체 기간의 초기 train = inSampleRatio × totalSize,
        // 이후 test = 나머지를 windowCount 로 분할한 고정 크기.
        int initialTrainSize = Math.max(2, (int) (totalSize * inSampleRatio));
        if (initialTrainSize >= totalSize) return List.of();

        int remaining = totalSize - initialTrainSize;
        int testSize = Math.max(1, remaining / windowCount);

        List<WindowResult> windows = new ArrayList<>();
        for (int w = 0; w < windowCount; w++) {
            int isStart = 0;
            int isEnd = initialTrainSize + w * testSize;
            int osStart = isEnd;
            int osEnd = Math.min(osStart + testSize, totalSize);
            if (isEnd >= totalSize || osEnd <= osStart) break;

            windows.add(evaluateWindow(config, candles, w, isStart, isEnd, osEnd, oosSink));
        }
        return windows;
    }

    private WindowResult evaluateWindow(BacktestConfig config, List<Candle> candles,
                                         int index, int isStart, int isEnd, int osEnd,
                                         List<TradeRecord> oosSink) {
        BacktestResult inResult = runWithWarmup(config, candles, isStart, isEnd);
        BacktestResult outResult = runWithWarmup(config, candles, isEnd, osEnd);
        oosSink.addAll(outResult.getTrades());

        PerformanceReport inMetrics = MetricsCalculator.calculate(
                inResult.getTrades(), config.getInitialCapital(), "IN_SAMPLE");
        PerformanceReport outMetrics = MetricsCalculator.calculate(
                outResult.getTrades(), config.getInitialCapital(), "OUT_SAMPLE");

        return WindowResult.builder()
                .windowIndex(index)
                .inSampleMetrics(inMetrics)
                .outSampleMetrics(outMetrics)
                .inSampleStart(candles.get(isStart).getTime())
                .inSampleEnd(candles.get(isEnd - 1).getTime())
                .outSampleStart(candles.get(isEnd).getTime())
                .outSampleEnd(candles.get(osEnd - 1).getTime())
                .inSampleEvaluatedBars(inResult.getEvaluatedBars())
                .outSampleEvaluatedBars(outResult.getEvaluatedBars())
                .inSampleWarmupBars(inResult.getWarmupBars())
                .outSampleWarmupBars(outResult.getWarmupBars())
                .inSamplePerBarLogGrowth(perBarLogGrowth(inMetrics.getTotalReturnPct(), inResult.getEvaluatedBars()))
                .outSamplePerBarLogGrowth(perBarLogGrowth(outMetrics.getTotalReturnPct(), outResult.getEvaluatedBars()))
                .build();
    }

    /**
     * 구간 [segStart, segEnd) 을 직전 최대 {@code MAX_LOOKBACK − 1} 봉의 이력과 함께 돌린다 (G3 구간 예열).
     *
     * <p>이력은 지표 계산에만 쓰이고 거래는 구간 안에서만 생긴다({@link BacktestEngine#runSegment}).
     * 실행마다 새 전략·초기자본·무보유로 시작하므로 IS 의 거래 상태가 OOS 로 넘어가지 않는다.
     * 데이터 첫머리처럼 이력이 모자라면 있는 만큼만 쓴다.
     */
    private BacktestResult runWithWarmup(BacktestConfig config, List<Candle> candles, int segStart, int segEnd) {
        int from = Math.max(0, segStart - (BacktestEngine.MAX_LOOKBACK - 1));
        return backtestEngine.runSegment(config, candles.subList(from, segEnd), segStart - from);
    }

    // ── §12 look-ahead bias 방지 헬퍼 ────────────────────────────

    /**
     * IS 윈도우에 holdOutCutoff 이후 캔들이 포함되지 않는지 사전 검증.
     * 전체 캔들 범위가 cutoff 이전인지만 확인한다(슬라이딩 중 중간 캔들은 run 로직에서 보장).
     */
    private void validateHoldOut(List<Candle> candles, Instant holdOutCutoff) {
        Candle first = candles.get(0);
        if (!first.getTime().isBefore(holdOutCutoff)) {
            throw new IllegalArgumentException(
                    "전체 캔들이 holdOutCutoff(" + holdOutCutoff + ") 이후에 위치합니다. "
                    + "튜닝 기간을 포함하는 데이터를 제공하세요.");
        }
    }

    /**
     * holdOutCutoff 가 지정된 경우의 실행 흐름.
     * <ol>
     *   <li>tuningCandles (cutoff 이전) 로 일반 WF 실행 → IS/OOS 분류.</li>
     *   <li>holdOut 캔들 (cutoff 이후) 을 추가 홀드아웃 윈도우로 백테스트.</li>
     *   <li>홀드아웃 윈도우를 마지막 OOS 윈도우로 포함해 반환.</li>
     * </ol>
     */
    private WalkForwardResult runWithHoldOut(BacktestConfig config,
                                              List<Candle> tuningCandles,
                                              List<Candle> allCandles,
                                              double inSampleRatio, int windowCount,
                                              Mode mode, Instant holdOutCutoff) {
        // 1. 튜닝 구간으로 일반 WF
        WalkForwardResult base = run(config, tuningCandles, inSampleRatio, windowCount, mode, null);

        // 2. 홀드아웃 구간 백테스트
        List<Candle> holdOutCandles = allCandles.stream()
                .filter(c -> c.getTime().isAfter(holdOutCutoff))
                .toList();

        if (holdOutCandles.isEmpty()) {
            return base; // holdOut 캔들 없으면 일반 결과 그대로
        }

        // 홀드아웃도 OOS 윈도우와 같은 예열 경로를 쓴다 — 튜닝 구간 끝의 봉은 지표 이력으로만 들어간다.
        List<Candle> ordered = new ArrayList<>(tuningCandles);
        ordered.addAll(holdOutCandles);
        BacktestResult holdOutResult = runWithWarmup(config, ordered, tuningCandles.size(), ordered.size());
        PerformanceReport holdOutMetrics = MetricsCalculator.calculate(
                holdOutResult.getTrades(), config.getInitialCapital(), "HOLD_OUT");

        WindowResult holdOutWindow = WindowResult.builder()
                .windowIndex(base.getWindows().size()) // 마지막 윈도우 인덱스
                .inSampleMetrics(base.getAggregatedOutSampleMetrics()) // 튜닝 OOS를 IS 대용으로 표시
                .outSampleMetrics(holdOutMetrics)
                .inSampleStart(tuningCandles.get(0).getTime())
                .inSampleEnd(tuningCandles.get(tuningCandles.size() - 1).getTime())
                .outSampleStart(holdOutCandles.get(0).getTime())
                .outSampleEnd(holdOutCandles.get(holdOutCandles.size() - 1).getTime())
                .outSampleEvaluatedBars(holdOutResult.getEvaluatedBars())
                .outSampleWarmupBars(holdOutResult.getWarmupBars())
                .build();

        List<WindowResult> allWindows = new ArrayList<>(base.getWindows());
        allWindows.add(holdOutWindow);

        // 홀드아웃을 최종 필수 게이트로 적용한다.
        // 튜닝 구간 OOS 지표(aggregatedOutSampleMetrics)에는 홀드아웃 거래를 섞지 않는다 —
        // 합치면 독립 표본 하나가 다수의 튜닝 표본에 묻혀 판정에서 사라진다.
        boolean holdOutPassed = isHoldOutPassed(holdOutMetrics);
        String verdict = holdOutPassed ? base.getVerdict() : VERDICT_HOLD_OUT_FAILED;
        PromotionEligibility eligibility = evaluateEligibility(verdict, base.getAggregatedOutSampleMetrics());

        return WalkForwardResult.builder()
                .mode(mode)
                .windows(allWindows)
                .overfittingScore(base.getOverfittingScore())
                .rawOverfittingScore(base.getRawOverfittingScore())
                .scoreMethod(base.getScoreMethod())
                .verdict(verdict)
                .aggregatedOutSampleMetrics(base.getAggregatedOutSampleMetrics())
                .holdOutMetrics(holdOutMetrics)
                .holdOutPassed(holdOutPassed)
                .dropRateSamples(base.getDropRateSamples())
                .oosProfitable(eligibility.oosProfitable())
                .promotionEligible(eligibility.promotionEligible())
                .eligibilityReason(eligibility.reason())
                .build();
    }

    /**
     * 홀드아웃 통과 여부.
     *
     * <p>기준은 {@code WalkForwardValidationGate} 가 튜닝 OOS 에 쓰는 것과 같게 맞춘다 —
     * 표본이 {@value #MIN_OOS_TRADES_FOR_VERDICT} 건 이상이고 기대값이 양수여야 한다.
     * 기준이 갈라지면 "홀드아웃은 통과인데 게이트는 차단" 같은 설명 불가능한 상태가 생긴다.
     *
     * <p>거래가 부족한 경우도 통과가 아니다. 홀드아웃의 존재 이유가 독립 표본에서의 확인인데,
     * 확인할 표본이 없으면 확인되지 않은 것이다 — "손실이 없었다"와 "잴 것이 없었다"를
     * 구분하지 않으면 INSUFFICIENT_DATA 를 신설했던 이유가 사라진다.
     */
    private static boolean isHoldOutPassed(PerformanceReport holdOutMetrics) {
        if (holdOutMetrics == null) return false;
        if (holdOutMetrics.getTotalTrades() < MIN_OOS_TRADES_FOR_VERDICT) return false;
        BigDecimal expectancy = holdOutMetrics.getExpectancyPct();
        return expectancy != null && expectancy.signum() > 0;
    }

    private WalkForwardResult empty(Mode mode) {
        PerformanceReport emptyAgg = MetricsCalculator.calculate(List.of(), BigDecimal.ONE, "OOS_AGGREGATED");
        PromotionEligibility eligibility = evaluateEligibility(VERDICT_INSUFFICIENT_DATA, emptyAgg);
        return WalkForwardResult.builder()
                .mode(mode)
                .windows(List.of())
                .overfittingScore(BigDecimal.ZERO)
                .rawOverfittingScore(BigDecimal.ZERO)
                .scoreMethod(SCORE_METHOD)
                // 캔들이 부족해 윈도우를 하나도 만들지 못한 경우다. 2026-09-09 이전에는 여기서
                // "ACCEPTABLE" 을 돌려줬다 — **데이터가 아예 없는데 양호 판정**이었다.
                .verdict(VERDICT_INSUFFICIENT_DATA)
                .aggregatedOutSampleMetrics(emptyAgg)
                .dropRateSamples(0)
                .oosProfitable(eligibility.oosProfitable())
                .promotionEligible(eligibility.promotionEligible())
                .eligibilityReason(eligibility.reason())
                .build();
    }
}
