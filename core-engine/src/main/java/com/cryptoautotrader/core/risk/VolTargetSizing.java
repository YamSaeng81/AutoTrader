package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.strategy.Candle;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.List;

/**
 * 4엔진(Backtest · LIVE · DYNAMIC · PAPER) 공통 역변동성 포지션 사이징 계산기.
 *
 * <p>진입 시점 기준 완전히 마감된 H1 캔들 169개(직전 168시간 = 7일 수익률)로
 * 일환산 실현변동성({@code std(H1_ret) × √24 × 100%})을 Look-ahead Zero로 계산하고,
 * {@code clamp(targetDailyVolPct / realizedDailyVolPct, minScale, 1.0)} 배수를 반환한다.</p>
 *
 * <p>프로파일이 {@code null}이거나 닫힌 봉이 169개 미만(워밍업 부족)이거나 실현변동성이 0에 가까우면
 * {@link BigDecimal#ONE}을 반환해 기존 사이징을 유지한다.</p>
 */
public final class VolTargetSizing {

    /** 7일 H1 수익률 표본 수 (168시간). */
    public static final int LOOKBACK_RETURN_BARS = 168;

    /** 168개 수익률 계산에 필요한 최소 닫힌 H1 봉 수 (169봉). */
    public static final int REQUIRED_CLOSED_CANDLES = LOOKBACK_RETURN_BARS + 1;

    private static final double SQRT_24 = Math.sqrt(24.0);
    private static final double MIN_VOL_EPSILON = 1e-6;
    private static final int SCALE_PRECISION = 4;

    private VolTargetSizing() {}

    /**
     * 역변동성 비중 배수 {@code [minScale, 1.0000]}를 계산한다.
     *
     * @param profile       옵트인 VT 프로파일 ({@code null}이면 1 반환)
     * @param closedCandles 시간 오름차순으로 정렬된 닫힌 H1 캔들 목록 (진행 중 봉 제외)
     * @return 매수 투자 비중({@code investRatio})에 곱할 스케일 배수
     */
    public static BigDecimal scale(VolTargetProfile profile, List<Candle> closedCandles) {
        if (profile == null || !profile.isActive()) {
            return BigDecimal.ONE;
        }
        Double realizedDailyVolPct = realizedDailyVolPct(closedCandles);
        if (realizedDailyVolPct == null || realizedDailyVolPct <= MIN_VOL_EPSILON) {
            return BigDecimal.ONE;
        }
        double target = profile.targetDailyVolPct().doubleValue();
        double minScale = profile.effectiveMinScale().doubleValue();
        double raw = target / realizedDailyVolPct;
        double clamped = Math.max(minScale, Math.min(1.0, raw));
        return BigDecimal.valueOf(clamped).setScale(SCALE_PRECISION, RoundingMode.HALF_UP);
    }

    /**
     * 직전 168개 닫힌 H1 수익률의 표본 표준편차를 일환산 백분율(%)로 반환한다.
     * 닫힌 봉이 169개 미만이거나 종가가 비정상이면 {@code null}을 반환한다.
     */
    public static Double realizedDailyVolPct(List<Candle> closedCandles) {
        if (closedCandles == null || closedCandles.size() < REQUIRED_CLOSED_CANDLES) {
            return null;
        }
        int end = closedCandles.size();
        int start = end - REQUIRED_CLOSED_CANDLES;
        double[] rets = new double[LOOKBACK_RETURN_BARS];
        double sum = 0.0;
        for (int i = 0; i < LOOKBACK_RETURN_BARS; i++) {
            BigDecimal prevClose = closedCandles.get(start + i).getClose();
            BigDecimal curClose = closedCandles.get(start + i + 1).getClose();
            if (prevClose == null || curClose == null || prevClose.signum() <= 0 || curClose.signum() <= 0) {
                return null;
            }
            double r = curClose.doubleValue() / prevClose.doubleValue() - 1.0;
            rets[i] = r;
            sum += r;
        }
        double mean = sum / LOOKBACK_RETURN_BARS;
        double sumSq = 0.0;
        for (double r : rets) {
            double diff = r - mean;
            sumSq += diff * diff;
        }
        double variance = sumSq / (LOOKBACK_RETURN_BARS - 1);
        double stdH1 = Math.sqrt(Math.max(0.0, variance));
        return stdH1 * SQRT_24 * 100.0;
    }
}
