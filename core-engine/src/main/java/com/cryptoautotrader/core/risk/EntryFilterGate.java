package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.strategy.Candle;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;

/**
 * 4엔진(Backtest · Paper · Live · Dynamic) 공통 옵트인 진입 품질 게이트 (F1 · F2 · F3).
 *
 * <p>입력 캔들은 <b>반드시 닫힌 봉만</b> 전달해야 한다(Look-ahead Zero).
 * 데이터 부족·결측으로 판정이 불가능한 경우 4엔진 모두 일관되게 <b>차단(fail-closed)</b>한다.</p>
 */
public final class EntryFilterGate {

    public static final int BTC_LONG_SMA_BARS = 480;   // H1 기준 20일
    public static final int BTC_SHORT_SMA_BARS = 168;  // H1 기준 7일
    public static final int VOLUME_AVG_LOOKBACK = 20;  // 신호 봉 제외 직전 20봉
    /** 최신 완료 봉 여유 시간 — {@code CandleFreshnessGuard.GRACE}와 동일(2분). */
    public static final Duration FRESHNESS_GRACE = Duration.ofMinutes(2);
    private static final long H1_SECONDS = 3600L;
    private static final BigDecimal HUNDRED = new BigDecimal("100");

    private EntryFilterGate() {}

    /** 진입 필터 판정 결과. */
    public record Result(boolean allowed, String reason) {
        public static Result allow() {
            return new Result(true, null);
        }

        public static Result block(String reason) {
            return new Result(false, reason);
        }
    }

    /**
     * 옵트인 진입 품질 필터를 평가한다.
     *
     * @param profile             옵트인 프로파일 (null 또는 비활성이면 즉시 통과)
     * @param closedCoinCandles   신호 평가 시점의 닫힌 코인 캔들 목록 (시간 오름차순)
     * @param closedBtcH1Candles  신호 평가 시점의 닫힌 BTC H1 캔들 목록 (F1 활성 시 필요, 시간 오름차순)
     * @param decisionTime        판단 시각(백테스트는 체결 시각, 실거래 3엔진은 판단 시계) — F1 최신성 검사에 사용
     * @return 통과 또는 차단 사유
     */
    public static Result check(
            EntryFilterProfile profile,
            List<Candle> closedCoinCandles,
            List<Candle> closedBtcH1Candles,
            Instant decisionTime) {
        if (profile == null || !profile.isActive()) {
            return Result.allow();
        }

        // F1: BTC 매크로 지속 하락장 차단 (종가 < 480H SMA AND 종가 < 168H SMA)
        if (profile.blockBtcBearMacro()) {
            if (closedBtcH1Candles == null || closedBtcH1Candles.size() < BTC_LONG_SMA_BARS) {
                int have = closedBtcH1Candles == null ? 0 : closedBtcH1Candles.size();
                return Result.block(String.format(
                        "ENTRY_FILTER_F1 판정 불가 — BTC H1 닫힌 봉 부족 (%d/%d)", have, BTC_LONG_SMA_BARS));
            }
            int n = closedBtcH1Candles.size();
            Candle lastBtc = closedBtcH1Candles.get(n - 1);
            // BTC H1 최신 완료 봉 지연 검사 (CandleFreshnessGuard ① 공식과 동일)
            if (decisionTime != null) {
                long ref = decisionTime.minus(FRESHNESS_GRACE).getEpochSecond();
                Instant latestClosedStart = Instant.ofEpochSecond(ref - Math.floorMod(ref, H1_SECONDS) - H1_SECONDS);
                if (lastBtc.getTime() == null || lastBtc.getTime().isBefore(latestClosedStart)) {
                    return Result.block(String.format(
                            "ENTRY_FILTER_F1 판정 불가 — BTC H1 최신 완료 봉 지연 (마지막=%s, 필요≥%s)",
                            lastBtc.getTime(), latestClosedStart));
                }
            }
            BigDecimal btcClose = lastBtc.getClose();
            if (btcClose == null || btcClose.signum() <= 0) {
                return Result.block("ENTRY_FILTER_F1 판정 불가 — BTC 종가 유효하지 않음");
            }
            BigDecimal sma480 = averageClose(closedBtcH1Candles, n - BTC_LONG_SMA_BARS, n);
            BigDecimal sma168 = averageClose(closedBtcH1Candles, n - BTC_SHORT_SMA_BARS, n);
            if (btcClose.compareTo(sma480) < 0 && btcClose.compareTo(sma168) < 0) {
                return Result.block(String.format(
                        "ENTRY_FILTER_F1 차단 — BTC 약세 매크로 (종가 %s < 480H SMA %s & < 168H SMA %s)",
                        btcClose.setScale(0, RoundingMode.HALF_UP),
                        sma480.setScale(0, RoundingMode.HALF_UP),
                        sma168.setScale(0, RoundingMode.HALF_UP)));
            }
        }

        // F2: 진입 코인 직전 24시간 수익률 하한 (시각 기준 정확히 24h 전 닫힌 봉 매칭)
        if (profile.minCoinRet24hPct() != null) {
            if (closedCoinCandles == null || closedCoinCandles.size() < 2) {
                return Result.block("ENTRY_FILTER_F2 판정 불가 — 코인 캔들 부족");
            }
            Candle curr = closedCoinCandles.get(closedCoinCandles.size() - 1);
            if (curr.getTime() == null || curr.getClose() == null || curr.getClose().signum() <= 0) {
                return Result.block("ENTRY_FILTER_F2 판정 불가 — 현재 닫힌 봉 시각/종가 없음");
            }
            Instant targetTime = curr.getTime().minus(24, ChronoUnit.HOURS);
            Candle ref24h = findByExactTimeBackward(closedCoinCandles, targetTime);
            if (ref24h == null || ref24h.getClose() == null || ref24h.getClose().signum() <= 0) {
                return Result.block("ENTRY_FILTER_F2 판정 불가 — 24시간 전 닫힌 봉 결측");
            }
            BigDecimal ret24hPct = curr.getClose().subtract(ref24h.getClose())
                    .divide(ref24h.getClose(), 6, RoundingMode.HALF_UP)
                    .multiply(HUNDRED);
            if (ret24hPct.compareTo(profile.minCoinRet24hPct()) < 0) {
                return Result.block(String.format(
                        "ENTRY_FILTER_F2 차단 — 24h 수익률 %.2f%% < 하한 %.2f%%",
                        ret24hPct.doubleValue(), profile.minCoinRet24hPct().doubleValue()));
            }
        }

        // F3: 신호 평가 닫힌 봉 거래량 >= 직전 20봉(신호 봉 제외) 평균 거래량 × 배수
        if (profile.minVolumeRatio20() != null) {
            if (closedCoinCandles == null || closedCoinCandles.size() < VOLUME_AVG_LOOKBACK + 1) {
                int have = closedCoinCandles == null ? 0 : closedCoinCandles.size();
                return Result.block(String.format(
                        "ENTRY_FILTER_F3 판정 불가 — 캔들 부족 (%d/%d)", have, VOLUME_AVG_LOOKBACK + 1));
            }
            int n = closedCoinCandles.size();
            Candle curr = closedCoinCandles.get(n - 1);
            BigDecimal currVol = curr.getVolume();
            if (currVol == null || currVol.signum() < 0) {
                return Result.block("ENTRY_FILTER_F3 판정 불가 — 현재 봉 거래량 없음");
            }
            BigDecimal avgVol20 = averageVolume(closedCoinCandles, n - 1 - VOLUME_AVG_LOOKBACK, n - 1);
            if (avgVol20.signum() <= 0) {
                return Result.block("ENTRY_FILTER_F3 판정 불가 — 직전 20봉 평균 거래량 0");
            }
            BigDecimal ratio = currVol.divide(avgVol20, 6, RoundingMode.HALF_UP);
            if (ratio.compareTo(profile.minVolumeRatio20()) < 0) {
                return Result.block(String.format(
                        "ENTRY_FILTER_F3 차단 — 거래량 배수 %.2fx < 하한 %.2fx",
                        ratio.doubleValue(), profile.minVolumeRatio20().doubleValue()));
            }
        }

        return Result.allow();
    }

    private static BigDecimal averageClose(List<Candle> candles, int fromInclusive, int toExclusive) {
        BigDecimal sum = BigDecimal.ZERO;
        for (int i = fromInclusive; i < toExclusive; i++) {
            sum = sum.add(candles.get(i).getClose());
        }
        return sum.divide(BigDecimal.valueOf(toExclusive - fromInclusive), 8, RoundingMode.HALF_UP);
    }

    private static BigDecimal averageVolume(List<Candle> candles, int fromInclusive, int toExclusive) {
        BigDecimal sum = BigDecimal.ZERO;
        for (int i = fromInclusive; i < toExclusive; i++) {
            BigDecimal v = candles.get(i).getVolume();
            if (v != null) {
                sum = sum.add(v);
            }
        }
        return sum.divide(BigDecimal.valueOf(toExclusive - fromInclusive), 8, RoundingMode.HALF_UP);
    }

    private static Candle findByExactTimeBackward(List<Candle> candles, Instant targetTime) {
        for (int i = candles.size() - 2; i >= 0; i--) {
            Instant t = candles.get(i).getTime();
            if (t == null) continue;
            int cmp = t.compareTo(targetTime);
            if (cmp == 0) return candles.get(i);
            if (cmp < 0) return null; // 오름차순이므로 목표 시각을 지나쳤으면 결측
        }
        return null;
    }
}
