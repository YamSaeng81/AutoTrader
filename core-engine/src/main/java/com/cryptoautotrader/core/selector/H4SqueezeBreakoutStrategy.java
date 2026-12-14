package com.cryptoautotrader.core.selector;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;

/**
 * H4 변동성 수축 후 돌파 전략 ({@code H4_SQUEEZE_BREAKOUT}, H1 전용, 무상태).
 *
 * <p>기존 추세 추종 전략(H1)의 높은 거짓 돌파 손절률(63%)을 극복하기 위해,
 * <b>변동성이 극도로 수축된 직후 가격 범위를 상향 이탈하는 순간</b>에만 신규 BUY를 생성한다.</p>
 *
 * <h3>규칙 (4엔진 100% 정합 · Look-ahead Zero)</h3>
 * <ol>
 *   <li>H1 타임프레임 전용(그 외 타임프레임은 항상 HOLD).</li>
 *   <li>마지막 닫힌 H1 봉이 H4 마감 칸({@code UTC 시 % 4 == 3})일 때만 평가해 신호 반복을 방지한다.</li>
 *   <li>{@link CandleDownsampler#downsampleClosedOnly(List, int)}로 닫힌 H4 봉을 집계하고,
 *       최근 {@value #REQUIRED_H4_BARS}개 H4 봉이 정확히 4시간 간격으로 연속되었는지 확인한다.</li>
 *   <li>각 H4 봉의 변동성은 <b>최근 {@value #ATR_PERIOD}개 True Range의 단순 평균(SMA-ATR) / 종가</b>로 계산해
 *       창 시작 위치(499 vs 500봉)에 따른 Wilder 평활 드리프트를 원천 차단한다.</li>
 *   <li>직전 마감 H4 봉({@code k-1})의 정규화 ATR이 그 이전 {@value #PERCENTILE_LOOKBACK}개
 *       ({@code k-61 .. k-2}) 중 하위 25%(자신보다 작은 값 ≤ 15개)이고,</li>
 *   <li>신호 봉({@code k})의 종가가 직전 {@value #BREAKOUT_LOOKBACK}개({@code k-20 .. k-1}, 신호 봉 제외)
 *       H4 고가 최댓값을 상향 돌파하면 {@code BUY}를 반환한다.</li>
 * </ol>
 */
public class H4SqueezeBreakoutStrategy implements Strategy {

    public static final String STRATEGY_NAME = "H4_SQUEEZE_BREAKOUT";
    public static final int ATR_PERIOD = 14;
    public static final int PERCENTILE_LOOKBACK = 60;
    public static final int BREAKOUT_LOOKBACK = 20;
    /** k-75 .. k = 76개 H4 봉 (k-61의 ATR(14)에 TR 14개 + 앞 종가 1개 = k-75까지 필요). */
    public static final int REQUIRED_H4_BARS = 76;
    /** H4 76봉 확보에 필요한 최소 H1 봉 수(76×4 + 앞 경계 정렬 여유 3 = 307). */
    public static final int MIN_H1_CANDLES = REQUIRED_H4_BARS * 4 + 3;
    /** 하위 25% 백분위: 이전 60개 중 현재 값보다 엄격히 작은 개수가 15개 이하 (15/60 = 0.25). */
    private static final int MAX_LOWER_COUNT_FOR_SQUEEZE = 15;
    private static final Duration H4_DURATION = Duration.ofHours(4);

    @Override
    public String getName() {
        return STRATEGY_NAME;
    }

    @Override
    public int getMinimumCandleCount() {
        return MIN_H1_CANDLES;
    }

    @Override
    public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
        String tf = params != null && params.get("timeframe") != null
                ? params.get("timeframe").toString().trim()
                : "";
        if (!"H1".equalsIgnoreCase(tf)) {
            return StrategySignal.hold("H4_SQUEEZE_BREAKOUT은 H1 타임프레임 전용 (현재=" + tf + ")");
        }
        if (candles == null || candles.size() < MIN_H1_CANDLES) {
            return StrategySignal.hold("H1 캔들 부족 (" + (candles == null ? 0 : candles.size()) + "/" + MIN_H1_CANDLES + ")");
        }

        Candle lastH1 = candles.get(candles.size() - 1);
        if (lastH1.getTime() == null) {
            return StrategySignal.hold("마지막 H1 캔들 시각 없음");
        }
        int utcHour = lastH1.getTime().atOffset(ZoneOffset.UTC).getHour();
        if (utcHour % 4 != 3) {
            return StrategySignal.hold("H4 마감 칸(UTC 시%4==3) 대기 중 (현재 UTC " + utcHour + "시)");
        }

        List<Candle> closedH4 = CandleDownsampler.downsampleClosedOnly(candles, 4);
        if (closedH4.size() < REQUIRED_H4_BARS) {
            return StrategySignal.hold("닫힌 H4 봉 부족 (" + closedH4.size() + "/" + REQUIRED_H4_BARS + ")");
        }

        int n = closedH4.size();
        int startIdx = n - REQUIRED_H4_BARS;
        List<Candle> h4 = closedH4.subList(startIdx, n);

        // 최근 76개 H4 봉이 정확히 4시간 간격으로 연속되었는지 검증 (결측 시 HOLD)
        for (int i = 1; i < REQUIRED_H4_BARS; i++) {
            if (h4.get(i - 1).getTime() == null || h4.get(i).getTime() == null
                    || !Duration.between(h4.get(i - 1).getTime(), h4.get(i).getTime()).equals(H4_DURATION)) {
                return StrategySignal.hold("H4 캔들 결측 감지 — 연속 76봉 미충족");
            }
        }

        // True Range(1..75) 사전 계산
        BigDecimal[] tr = new BigDecimal[REQUIRED_H4_BARS];
        for (int i = 1; i < REQUIRED_H4_BARS; i++) {
            Candle curr = h4.get(i);
            Candle prev = h4.get(i - 1);
            if (curr.getClose() == null || curr.getClose().signum() <= 0
                    || curr.getHigh() == null || curr.getLow() == null || prev.getClose() == null) {
                return StrategySignal.hold("H4 캔들 OHLC 유효하지 않음");
            }
            BigDecimal hl = curr.getHigh().subtract(curr.getLow());
            BigDecimal hc = curr.getHigh().subtract(prev.getClose()).abs();
            BigDecimal lc = curr.getLow().subtract(prev.getClose()).abs();
            tr[i] = hl.max(hc).max(lc);
        }

        // k = 75 (신호 봉), k-1 = 74 (수축 판정 봉), 비교 구간 = k-61..k-2 (14..73, 60개)
        int k = REQUIRED_H4_BARS - 1;
        int squeezeIdx = k - 1;
        BigDecimal squeezeAtrRatio = smaAtrRatio(h4, tr, squeezeIdx);
        if (squeezeAtrRatio == null) {
            return StrategySignal.hold("수축 봉(k-1) ATR/종가 계산 불가");
        }

        int lowerCount = 0;
        for (int idx = squeezeIdx - PERCENTILE_LOOKBACK; idx < squeezeIdx; idx++) {
            BigDecimal ratio = smaAtrRatio(h4, tr, idx);
            if (ratio == null) {
                return StrategySignal.hold("비교 구간 ATR/종가 계산 불가");
            }
            if (ratio.compareTo(squeezeAtrRatio) < 0) {
                lowerCount++;
            }
        }

        if (lowerCount > MAX_LOWER_COUNT_FOR_SQUEEZE) {
            return StrategySignal.hold(String.format(
                    "변동성 미수축 — k-1 ATR/종가 백분위 %d/60 (> 25%%)", lowerCount));
        }

        // 돌파 판정: 신호 봉(k) 종가 > 직전 20개 H4(k-20..k-1, 신호 봉 제외) 고가 최댓값
        BigDecimal maxHigh20 = h4.get(k - BREAKOUT_LOOKBACK).getHigh();
        for (int idx = k - BREAKOUT_LOOKBACK + 1; idx < k; idx++) {
            BigDecimal hi = h4.get(idx).getHigh();
            if (hi.compareTo(maxHigh20) > 0) {
                maxHigh20 = hi;
            }
        }

        BigDecimal signalClose = h4.get(k).getClose();
        if (signalClose.compareTo(maxHigh20) > 0) {
            BigDecimal breakoutPct = signalClose.subtract(maxHigh20)
                    .divide(maxHigh20, 6, RoundingMode.HALF_UP)
                    .multiply(new BigDecimal("100"));
            BigDecimal strength = new BigDecimal("75");
            return StrategySignal.buy(strength, String.format(
                    "H4 변동성 수축(백분위 %d/60) 후 20H4 고가(%s) 상향 돌파 (+%.2f%%)",
                    lowerCount, maxHigh20.stripTrailingZeros().toPlainString(), breakoutPct.doubleValue()));
        }

        return StrategySignal.hold(String.format(
                "H4 수축 확인(백분위 %d/60) — 20H4 고가(%s) 미돌파 (종가 %s)",
                lowerCount, maxHigh20.stripTrailingZeros().toPlainString(),
                signalClose.stripTrailingZeros().toPlainString()));
    }

    /** 시점 {@code idx} 기준 최근 {@value #ATR_PERIOD}개 TR 단순 평균 / 종가. */
    private static BigDecimal smaAtrRatio(List<Candle> h4, BigDecimal[] tr, int idx) {
        BigDecimal close = h4.get(idx).getClose();
        if (close == null || close.signum() <= 0) {
            return null;
        }
        BigDecimal sum = BigDecimal.ZERO;
        for (int i = idx - ATR_PERIOD + 1; i <= idx; i++) {
            sum = sum.add(tr[i]);
        }
        BigDecimal smaAtr = sum.divide(BigDecimal.valueOf(ATR_PERIOD), 10, RoundingMode.HALF_UP);
        return smaAtr.divide(close, 10, RoundingMode.HALF_UP);
    }
}
