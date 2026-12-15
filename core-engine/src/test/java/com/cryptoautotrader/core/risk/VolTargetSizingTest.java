package com.cryptoautotrader.core.risk;

import com.cryptoautotrader.strategy.Candle;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class VolTargetSizingTest {

    @Test
    void profile_fromMap_null_또는_키없음이면_null을_반환한다() {
        assertThat(VolTargetProfile.fromMap(null)).isNull();
        assertThat(VolTargetProfile.fromMap(Map.of())).isNull();
        assertThat(VolTargetProfile.fromMap(Map.of("otherKey", 123))).isNull();
    }

    @Test
    void profile_파싱과_범위검증을_수행한다() {
        VolTargetProfile p = VolTargetProfile.fromMap(Map.of(
                VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, "3.0",
                VolTargetProfile.KEY_MIN_SCALE, 0.30
        ));
        assertThat(p).isNotNull();
        assertThat(p.targetDailyVolPct()).isEqualByComparingTo("3.0");
        assertThat(p.effectiveMinScale()).isEqualByComparingTo("0.30");

        VolTargetProfile defMin = VolTargetProfile.fromMap(Map.of(
                VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, 2.5
        ));
        assertThat(defMin).isNotNull();
        assertThat(defMin.effectiveMinScale()).isEqualByComparingTo("0.25");

        assertThatThrownBy(() -> new VolTargetProfile(new BigDecimal("0.4"), null))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new VolTargetProfile(new BigDecimal("10.1"), null))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new VolTargetProfile(new BigDecimal("2.5"), new BigDecimal("0.05")))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void 워밍업_169봉_미만이면_스케일_1을_반환한다() {
        VolTargetProfile profile = new VolTargetProfile(new BigDecimal("2.5"), new BigDecimal("0.25"));
        List<Candle> shortCandles = makeAlternatingCandles(168, 0.01);
        assertThat(VolTargetSizing.scale(profile, shortCandles)).isEqualByComparingTo(BigDecimal.ONE);
    }

    @Test
    void 고변동성에서는_비중을_축소하고_minScale_하한을_보장한다() {
        // 매 시간 +1%/-1% 교차 => std(H1) ≈ 0.01, 일환산 ≈ 0.01 * sqrt(24) * 100 ≈ 4.91%
        List<Candle> highVol = makeAlternatingCandles(169, 0.01);
        VolTargetProfile vt25 = new VolTargetProfile(new BigDecimal("2.5"), new BigDecimal("0.25"));
        BigDecimal s = VolTargetSizing.scale(vt25, highVol);
        assertThat(s).isBetween(new BigDecimal("0.45"), new BigDecimal("0.55"));

        // 극단적 고변동성 (+5%/-5% 교차 => 일환산 ≈ 24.5%) => minScale 0.25 하한 적용
        List<Candle> extremeVol = makeAlternatingCandles(169, 0.05);
        assertThat(VolTargetSizing.scale(vt25, extremeVol)).isEqualByComparingTo("0.2500");
    }

    @Test
    void 저변동성에서는_최대_1을_넘지_않는다() {
        // 매 시간 +0.1%/-0.1% 교차 => 일환산 ≈ 0.49% < 목표 2.5% => 1.0000 상한
        List<Candle> lowVol = makeAlternatingCandles(169, 0.001);
        VolTargetProfile vt25 = new VolTargetProfile(new BigDecimal("2.5"), new BigDecimal("0.25"));
        assertThat(VolTargetSizing.scale(vt25, lowVol)).isEqualByComparingTo("1.0000");
    }

    private static List<Candle> makeAlternatingCandles(int count, double stepPct) {
        List<Candle> list = new ArrayList<>(count);
        Instant t0 = Instant.parse("2026-01-01T00:00:00Z");
        double price = 100_000.0;
        for (int i = 0; i < count; i++) {
            if (i > 0) {
                price = price * (1.0 + ((i % 2 == 0) ? stepPct : -stepPct));
            }
            BigDecimal bd = BigDecimal.valueOf(price);
            list.add(Candle.builder()
                    .time(t0.plusSeconds(3600L * i))
                    .open(bd)
                    .high(bd)
                    .low(bd)
                    .close(bd)
                    .volume(BigDecimal.TEN)
                    .build());
        }
        return list;
    }
}
