package com.cryptoautotrader.strategy.h4trend;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/**
 * Next Alpha #6 — H4 변동성 확장 추세 돌파 전략 (1단계 {@code strategy-lib} 순수 구현).
 *
 * <p>사전 등록 원문({@code docs/ALPHA6_H4_TREND_EXPANSION_PREREG_20261216.md}, FREEZE) 및
 * 오프라인 Python 평가기({@code scripts/alpha6_h4_trend/evaluate_alpha6_h4.py})와
 * 수식·경계 조건이 1:1로 일치한다. 개발 구간(2021~2024, 7/7) 및 봉인 홀드아웃(2025~2026, 6/6)을
 * 파라미터 사후 조정 없이 1회 개방으로 모두 통과({@code PASS_HOLDOUT})했다.</p>
 *
 * <h3>규칙 요약 (룩어헤드 0건)</h3>
 * <ul>
 *   <li>타임프레임: UTC 4시간봉({@code H4}), 최소 닫힌 관측 봉 185개({@code index >= 184}).</li>
 *   <li>BTC 레짐 필터: {@code KRW-BTC} 동일 봉 종가 &gt; {@code EMA180} (첫 180봉 SMA 시드 후 표준 재귀 {@code 2/181}).</li>
 *   <li>진입 조건: BTC 상승 레짐 AND {@code close > EMA180} AND {@code close > HH48_prev}
 *       AND {@code ATR12 > 1.15 * ATR72} AND {@code ATR24 > 0}.</li>
 *   <li>목표 비중: {@code min(0.008 / max((ATR24 / close) * sqrt(6), 0.01), 0.25)}.</li>
 *   <li>청산 조건(진입 당봉 금지): {@code close < LL24_prev} ({@code LL24}) OR
 *       {@code close < highest_close - 3.5 * ATR24} ({@code CHANDELIER}).</li>
 * </ul>
 *
 * <p><b>상태 영속화 원칙:</b> 포지션 최고 종가({@code highest_close})는 별도 DB 컬럼 없이
 * {@link #reconstructHighestClose(List, Instant)}로 진입 봉 이후 닫힌 H4 종가 최댓값을
 * 결정론적으로 재계산할 수 있어 서버 재기동 시에도 상태 유실이 발생하지 않는다.</p>
 */
public class H4TrendExpansionStrategy implements Strategy {

    public static final String NAME = "H4_TREND_EXPANSION";
    public static final int MIN_CANDLE_COUNT = 185;
    /**
     * 장기 누적 EMA180 대비 시드 잔존 가중치를 0.05% 미만으로 수렴시키기 위한 권장 조회 창(약 150일 = 900봉).
     * {@code (1 - 2/181)^(900 - 180) ≈ 0.00033}. 2단계 PAPER/LIVE 이식 시 조회 창으로 사용한다.
     */
    public static final int RECOMMENDED_EMA_WARMUP_BARS = 900;
    public static final int EMA_PERIOD = 180;
    public static final int HH_PERIOD = 48;
    public static final int LL_PERIOD = 24;
    public static final int ATR_SHORT = 12;
    public static final int ATR_MID = 24;
    public static final int ATR_LONG = 72;
    public static final double ATR_EXPANSION_MULTIPLIER = 1.15;
    public static final double CHANDELIER_ATR_MULTIPLIER = 3.5;
    public static final double TARGET_DAILY_RISK = 0.008;
    public static final double DAILY_VOL_FLOOR = 0.01;
    public static final double MAX_POSITION_WEIGHT = 0.25;

    /** params 키: BTC H4 닫힌 캔들 시퀀스 ({@code List<Candle>}). */
    public static final String PARAM_BTC_CANDLES = "btcCandles";
    /** params 키: 현재 포지션 보유 여부 ({@code Boolean}). */
    public static final String PARAM_IN_POSITION = "inPosition";
    /** params 키: 포지션 진입 <b>체결</b> H4 봉 시작 시각 ({@code Instant}, 신호 봉이 아닌 체결 봉 = 신호 봉 + 4h). */
    public static final String PARAM_ENTRY_BAR_TIME = "entryBarTime";
    /** params 키: 명시적 포지션 최고 종가 ({@code Number}, 미지정 시 {@code entryBarTime} 기준 재계산). */
    public static final String PARAM_HIGHEST_CLOSE = "highestClose";

    /** 현재 닫힌 관측 봉 마감 시점까지 확정된 지표 묶음. */
    public record Indicators(
            double ema180,
            double hh48Prev,
            double ll24Prev,
            double atr12,
            double atr24,
            double atr72
    ) {
    }

    @Override
    public String getName() {
        return NAME;
    }

    @Override
    public int getMinimumCandleCount() {
        return MIN_CANDLE_COUNT;
    }

    /**
     * 닫힌 H4 캔들 시퀀스의 마지막 봉 시점 지표를 계산한다 (Python {@code calculate_indicators}와 동일 수식).
     *
     * @param candles 시간 오름차순 닫힌 H4 캔들 목록
     * @return 185봉 이상이면 마지막 봉의 확정 지표, 미만이면 {@link Optional#empty()}
     */
    public static Optional<Indicators> calculateLatestIndicators(List<Candle> candles) {
        if (candles == null || candles.size() < MIN_CANDLE_COUNT) {
            return Optional.empty();
        }
        int n = candles.size();
        double[] closes = new double[n];
        for (int i = 0; i < n; i++) {
            closes[i] = candles.get(i).getClose().doubleValue();
        }

        double ema = computeLastEma180(closes);
        int last = n - 1;

        double hh48Prev = Double.NEGATIVE_INFINITY;
        for (int i = last - HH_PERIOD; i < last; i++) {
            if (closes[i] > hh48Prev) {
                hh48Prev = closes[i];
            }
        }

        double ll24Prev = Double.POSITIVE_INFINITY;
        for (int i = last - LL_PERIOD; i < last; i++) {
            if (closes[i] < ll24Prev) {
                ll24Prev = closes[i];
            }
        }

        double[] tr = new double[n - 1];
        for (int i = 1; i < n; i++) {
            Candle prev = candles.get(i - 1);
            Candle cur = candles.get(i);
            double high = cur.getHigh().doubleValue();
            double low = cur.getLow().doubleValue();
            double prevClose = prev.getClose().doubleValue();
            tr[i - 1] = Math.max(high - low, Math.max(Math.abs(high - prevClose), Math.abs(low - prevClose)));
        }

        double atr12 = meanSlice(tr, last - ATR_SHORT, last);
        double atr24 = meanSlice(tr, last - ATR_MID, last);
        double atr72 = meanSlice(tr, last - ATR_LONG, last);

        return Optional.of(new Indicators(ema, hh48Prev, ll24Prev, atr12, atr24, atr72));
    }

    /** 첫 180봉 단순평균으로 시드한 뒤 표준 EMA180 재귀 계산 결과를 반환한다. */
    static double computeLastEma180(double[] closes) {
        double sum = 0.0;
        for (int i = 0; i < EMA_PERIOD; i++) {
            sum += closes[i];
        }
        double current = sum / EMA_PERIOD;
        double alpha = 2.0 / (EMA_PERIOD + 1.0);
        for (int i = EMA_PERIOD; i < closes.length; i++) {
            current += alpha * (closes[i] - current);
        }
        return current;
    }

    private static double meanSlice(double[] values, int fromInclusive, int toExclusive) {
        double sum = 0.0;
        for (int i = fromInclusive; i < toExclusive; i++) {
            sum += values[i];
        }
        return sum / (toExclusive - fromInclusive);
    }

    /**
     * BTC·개별 추세, 직전 48봉 돌파, ATR 확장을 동시에 판정한다.
     */
    public static boolean isEntrySignal(double close, Indicators indicators, boolean btcBull) {
        return btcBull
                && close > indicators.ema180()
                && close > indicators.hh48Prev()
                && indicators.atr72() > 0.0
                && indicators.atr12() > ATR_EXPANSION_MULTIPLIER * indicators.atr72()
                && indicators.atr24() > 0.0;
    }

    /**
     * H4 ATR24를 일환산(×√6)해 변동성 하한(1%) 및 종목 상한(25%)을 적용한 목표 비중을 계산한다.
     */
    public static double computeTargetWeight(double close, double atr24) {
        double dailyVol = Math.max((atr24 / close) * Math.sqrt(6.0), DAILY_VOL_FLOOR);
        return Math.min(TARGET_DAILY_RISK / dailyVol, MAX_POSITION_WEIGHT);
    }

    /**
     * 직전 24봉 최저 종가(LL24)와 현재 ATR24의 3.5배 Chandelier 청산 조건을 판정한다.
     *
     * @return {@code "LL24+CHANDELIER"}, {@code "LL24"}, {@code "CHANDELIER"} 또는 미충족 시 {@code null}
     */
    public static String evaluateExitReason(double close, double highestClose, Indicators indicators) {
        boolean low = close < indicators.ll24Prev();
        boolean chandelier = close < highestClose - CHANDELIER_ATR_MULTIPLIER * indicators.atr24();
        if (low && chandelier) {
            return "LL24+CHANDELIER";
        }
        if (low) {
            return "LL24";
        }
        if (chandelier) {
            return "CHANDELIER";
        }
        return null;
    }

    /**
     * Flyway 스키마 추가 없이 진입 체결 봉({@code entryBarTime}) 이후 닫힌 H4 종가의 최댓값을 재계산한다.
     * Python {@code evaluate_alpha6_h4.py}와 동일하게 체결 봉의 종가도 포함({@code !time.isBefore(entryBarTime)})한다.
     *
     * @param candles      시간 오름차순 닫힌 H4 캔들 목록 (비어 있으면 예외)
     * @param entryBarTime 포지션 진입 체결 봉 시작 시각 (포함, null 불가)
     * @return 진입 체결 봉 이후 종가 최댓값 (일치하는 봉이 없으면 마지막 봉 종가)
     */
    public static double reconstructHighestClose(List<Candle> candles, Instant entryBarTime) {
        if (candles == null || candles.isEmpty()) {
            throw new IllegalArgumentException("candles는 비어 있을 수 없습니다.");
        }
        if (entryBarTime == null) {
            throw new IllegalArgumentException("entryBarTime은 null일 수 없습니다.");
        }
        double highest = Double.NEGATIVE_INFINITY;
        for (Candle c : candles) {
            if (!c.getTime().isBefore(entryBarTime)) {
                double close = c.getClose().doubleValue();
                if (close > highest) {
                    highest = close;
                }
            }
        }
        if (highest == Double.NEGATIVE_INFINITY) {
            return candles.get(candles.size() - 1).getClose().doubleValue();
        }
        return highest;
    }

    @Override
    @SuppressWarnings("unchecked")
    public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
        Map<String, Object> safeParams = params != null ? params : Map.of();
        Object tf = safeParams.get("timeframe");
        if (tf != null && !"H4".equalsIgnoreCase(String.valueOf(tf))) {
            return StrategySignal.hold("H4 전용 전략: timeframe=" + tf);
        }
        if (candles == null || candles.size() < MIN_CANDLE_COUNT) {
            return StrategySignal.hold("데이터 부족");
        }

        Indicators indicators = calculateLatestIndicators(candles).orElse(null);
        if (indicators == null) {
            return StrategySignal.hold("데이터 부족");
        }

        Candle lastCandle = candles.get(candles.size() - 1);
        double close = lastCandle.getClose().doubleValue();
        boolean inPosition = Boolean.TRUE.equals(safeParams.get(PARAM_IN_POSITION));

        if (inPosition) {
            Instant entryBarTime = safeParams.get(PARAM_ENTRY_BAR_TIME) instanceof Instant t ? t : null;
            if (entryBarTime != null && !lastCandle.getTime().isAfter(entryBarTime)) {
                return StrategySignal.hold("진입 당봉 청산 금지");
            }
            double highestClose;
            if (safeParams.get(PARAM_HIGHEST_CLOSE) instanceof Number num) {
                highestClose = Math.max(num.doubleValue(), close);
            } else if (entryBarTime != null) {
                highestClose = reconstructHighestClose(candles, entryBarTime);
            } else {
                highestClose = close;
            }
            String exit = evaluateExitReason(close, highestClose, indicators);
            if (exit != null) {
                return StrategySignal.sell(
                        BigDecimal.valueOf(100),
                        String.format("H4 추세 청산(%s): close=%.2f, ll24=%.2f, highest=%.2f, atr24=%.2f",
                                exit, close, indicators.ll24Prev(), highestClose, indicators.atr24())
                );
            }
            return StrategySignal.hold("H4 추세 보유 유지");
        }

        // 미보유 진입 판정 — BTC H4 교차 레짐 필수 (빈 params 계약 준수: '데이터 부족' 문구 미사용)
        Object rawBtc = safeParams.get(PARAM_BTC_CANDLES);
        if (!(rawBtc instanceof List<?> btcRawList) || btcRawList.size() < MIN_CANDLE_COUNT
                || !btcRawList.stream().allMatch(Candle.class::isInstance)) {
            return StrategySignal.hold("BTC H4 레짐 캔들 입력 누락(btcCandles)");
        }
        List<Candle> btcCandles = (List<Candle>) btcRawList;
        Candle lastBtc = btcCandles.get(btcCandles.size() - 1);
        if (!lastBtc.getTime().equals(lastCandle.getTime())) {
            return StrategySignal.hold("BTC H4 레짐 캔들 시각 불일치(fail-closed)");
        }
        Indicators btcIndicators = calculateLatestIndicators(btcCandles).orElse(null);
        boolean btcBull = btcIndicators != null && lastBtc.getClose().doubleValue() > btcIndicators.ema180();

        if (!isEntrySignal(close, indicators, btcBull)) {
            return StrategySignal.hold(btcBull ? "H4 돌파·변동성 확장 조건 미충족" : "BTC H4 EMA180 하락 레짐 진입 차단");
        }

        double weight = computeTargetWeight(close, indicators.atr24());
        BigDecimal strength = BigDecimal.valueOf(weight * 100.0).setScale(2, RoundingMode.HALF_UP);
        return StrategySignal.buy(
                strength,
                String.format("H4 변동성 확장 돌파 진입: weight=%.4f, close=%.2f, hh48=%.2f, atr12/atr72=%.2f",
                        weight, close, indicators.hh48Prev(), indicators.atr12() / indicators.atr72())
        );
    }
}
