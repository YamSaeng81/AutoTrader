package com.cryptoautotrader.core.selector;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.strategy.orderbook.OrderbookImbalanceStrategy;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 전략 정리 2차(2026-12-03, claude-postlaunch-20261203 §3) — 시험만 추가한다. 제품 코드·프리셋·준비도는 바꾸지 않는다.
 *
 * <p>합성 입력의 반례다. 시장 표본의 빈도·수익성 근거가 아니며, 소수 사례의 일치를 모든 입력의 동일성으로 주장하지 않는다.</p>
 * <ol>
 *   <li>ORDERBOOK_IMBALANCE: 같은 이름이 params 에 bid/ask 가 있으면 '실호가 임계 규칙', 없으면 '캔들 근사 + 일관성·가속 필터'로 평가한다.
 *       같은 캔들에서 두 경로의 판정이 다르고, 실호가 경로는 캔들 내용을 쓰지 않는다.</li>
 *   <li>COMPOSITE_ETH: 성분이 params 를 그대로 받는다 — 같은 캔들에서 params 에 bid/ask 가 있느냐로 복합 결과가 바뀔 수 있다.
 *       LIVE 의 실호가 주입은 전략명이 ORDERBOOK_IMBALANCE 일 때만이므로(LiveTradingService) COMPOSITE_ETH 는 엔진과 무관하게 근사다.</li>
 *   <li>COMPOSITE_BREAKOUT_ICHIMOKU: BLOCKED 사유('ADX 필터가 먼저 막아 일목이 추가로 막는 신호 없음')의 반례 — ADX 필터를 통과해
 *       COMPOSITE_BREAKOUT 이 BUY/SELL 을 낸 같은 입력에서 일목 필터가 HOLD 로 바꾼다.</li>
 * </ol>
 */
class StrategyReview2CounterexampleTest {

    private static final Instant T0 = Instant.parse("2026-01-01T00:00:00Z");

    private static Candle bar(int i, double o, double h, double l, double c, double v) {
        return Candle.builder().time(T0.plus(i, ChronoUnit.HOURS)).open(BigDecimal.valueOf(o)).high(BigDecimal.valueOf(h))
                .low(BigDecimal.valueOf(l)).close(BigDecimal.valueOf(c)).volume(BigDecimal.valueOf(v)).build();
    }

    /** 종가가 저가에 붙는(매도 압력) 봉 n개 — 캔들 근사로는 매수 우세가 나올 수 없다. */
    private static List<Candle> sellPressure(int n) {
        List<Candle> out = new ArrayList<>();
        double p = 1000;
        for (int i = 0; i < n; i++) {
            out.add(bar(i, p, p + 2, p - 10, p - 9.5, 100 + i));
            p -= 9.5;
        }
        return out;
    }

    /** 시드 고정 랜덤워크(국면 전환 포함) — 결정적. */
    private static List<Candle> walk(long seed, int n) {
        return walk(seed, n, 40, 0.012, 0.008, 0.004);
    }

    /** seg 봉마다 추세(±ds/2)를 다시 뽑는 랜덤워크. vol=봉 수익률 표준편차, wick=꼬리 크기. */
    private static List<Candle> walk(long seed, int n, int seg, double ds, double vol, double wick) {
        Random r = new Random(seed);
        List<Candle> out = new ArrayList<>();
        double p = 1000, drift = 0;
        for (int i = 0; i < n; i++) {
            if (i % seg == 0) drift = (r.nextDouble() - 0.5) * ds;
            double ret = drift + r.nextGaussian() * vol;
            double o = p, c = p * (1 + ret);
            double h = Math.max(o, c) * (1 + Math.abs(r.nextGaussian()) * wick);
            double l = Math.min(o, c) * (1 - Math.abs(r.nextGaussian()) * wick);
            out.add(bar(i, o, h, l, c, 50 + r.nextInt(200)));
            p = c;
        }
        return out;
    }

    private static Strategy preset(String name) {
        return CompositePresets.factories().get(name).get();
    }

    // ── 1. ORDERBOOK_IMBALANCE 단독 ──────────────────────────────────────

    @Test
    @DisplayName("같은 캔들·같은 이름 — 실호가 params 가 있으면 BUY, 없으면(캔들 근사) BUY 가 아니다")
    void orderbook_sameCandles_differentDecisionSource() {
        OrderbookImbalanceStrategy s = new OrderbookImbalanceStrategy();
        List<Candle> candles = sellPressure(30);
        StrategySignal approx = s.evaluate(candles, new HashMap<>());
        Map<String, Object> live = new HashMap<>();
        live.put("bidVolume", 900.0);
        live.put("askVolume", 100.0);
        StrategySignal real = s.evaluate(candles, live);

        assertThat(real.getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(real.getReason()).startsWith("호가 매수 우세");
        assertThat(approx.getAction()).as("근사 경로: %s", approx.getReason()).isNotEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("실호가 경로는 캔들 내용을 쓰지 않는다 — 서로 다른 캔들에서 같은 결과, 근사 경로는 캔들에 따라 달라진다")
    void orderbook_realtimeIgnoresCandles() {
        OrderbookImbalanceStrategy s = new OrderbookImbalanceStrategy();
        Map<String, Object> live = Map.of("bidVolume", 900.0, "askVolume", 100.0);
        List<Candle> a = sellPressure(30), b = walk(7, 30);
        assertThat(s.evaluate(a, live).getReason()).isEqualTo(s.evaluate(b, live).getReason());
        assertThat(s.evaluate(a, Map.of()).getReason()).isNotEqualTo(s.evaluate(b, Map.of()).getReason());
    }

    // ── 2. COMPOSITE_ETH ────────────────────────────────────────────────

    @Test
    @DisplayName("COMPOSITE_ETH — params 의 bid/ask 유무만으로 같은 캔들의 복합 결과가 바뀌는 입력이 있다(성분이 params 를 그대로 받는다)")
    void compositeEth_componentInputDecidedByParams() {
        Strategy eth = preset("COMPOSITE_ETH");
        Map<String, Object> buyBook = Map.of("bidVolume", 900.0, "askVolume", 100.0);
        Map<String, Object> sellBook = Map.of("bidVolume", 100.0, "askVolume", 900.0);
        int differ = 0, checked = 0;
        String example = null;
        for (long seed = 1; seed <= 20; seed++) {
            List<Candle> all = walk(seed, 260);
            for (int end = 120; end <= all.size(); end += 5) {
                List<Candle> c = all.subList(0, end);
                StrategySignal none = eth.evaluate(c, new HashMap<>());
                StrategySignal buy = eth.evaluate(c, buyBook);
                StrategySignal sell = eth.evaluate(c, sellBook);
                checked++;
                if (none.getAction() != buy.getAction() || none.getAction() != sell.getAction()) {
                    differ++;
                    if (example == null) {
                        example = "seed=" + seed + " end=" + end + " 근사=" + none.getAction() + " 매수호가=" + buy.getAction()
                                + " 매도호가=" + sell.getAction();
                    }
                }
            }
        }
        System.out.println("[review2] COMPOSITE_ETH params 경로 차이 " + differ + "/" + checked + " 첫 사례: " + example);
        assertThat(differ).as("반례 하나 이상").isPositive();
    }

    // ── 3. COMPOSITE_BREAKOUT_ICHIMOKU 중복 주장 ────────────────────────

    @Test
    @DisplayName("BREAKOUT_ICHIMOKU 중복 주장 고정 반례 — seed16·짧은 국면·140봉: BREAKOUT=SELL, ICHIMOKU=HOLD(일목 차단)")
    void breakoutIchimoku_fixedCounterexample() {
        List<Candle> c = walk(16, 260, 8, 0.01, 0.004, 0.002).subList(0, 140);
        StrategySignal a = preset("COMPOSITE_BREAKOUT").evaluate(c, new HashMap<>());
        StrategySignal b = preset("COMPOSITE_BREAKOUT_ICHIMOKU").evaluate(c, new HashMap<>());
        System.out.println("[review2] 고정 반례 BREAKOUT=" + a.getAction() + " (" + a.getReason() + ") / ICHIMOKU=" + b.getAction() + " (" + b.getReason() + ")");
        assertThat(a.getAction()).as("ADX 필터를 통과했다(HOLD 아님)").isEqualTo(StrategySignal.Action.SELL);
        assertThat(b.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(b.getReason()).startsWith("Ichimoku[");
    }

    @Test
    @DisplayName("넓은 합성 격자 — 일목이 BREAKOUT 의 비HOLD 신호를 HOLD 로 바꾸는 사례 수(서술용, 빈도는 시장 근거 아님)")
    void breakoutIchimoku_gridScan() {
        Strategy plain = preset("COMPOSITE_BREAKOUT");
        Strategy ichi = preset("COMPOSITE_BREAKOUT_ICHIMOKU");
        int evals = 0, active = 0, blocked = 0, otherDiff = 0;
        Map<String, Integer> why = new java.util.TreeMap<>();
        for (int seg : new int[]{8, 15, 25, 60}) for (double ds : new double[]{0.01, 0.03, 0.06})
            for (double vol : new double[]{0.004, 0.01, 0.02}) for (long seed = 1; seed <= 25; seed++) {
                List<Candle> all = walk(seed, 260, seg, ds, vol, vol / 2);
                for (int end = 100; end <= all.size(); end += 2) {
                    List<Candle> c = all.subList(0, end);
                    evals++;
                    StrategySignal a = plain.evaluate(c, new HashMap<>());
                    StrategySignal b = ichi.evaluate(c, new HashMap<>());
                    if (a.getAction() == StrategySignal.Action.HOLD) {
                        if (b.getAction() != StrategySignal.Action.HOLD) otherDiff++;
                        continue;
                    }
                    active++;
                    if (b.getAction() == StrategySignal.Action.HOLD) {
                        blocked++;
                        why.merge(b.getReason().substring(0, b.getReason().indexOf(']') + 1), 1, Integer::sum);
                    } else if (b.getAction() != a.getAction()) {
                        otherDiff++;
                    }
                }
            }
        System.out.println("[review2] 격자 평가 " + evals + " · BREAKOUT 비HOLD " + active + " · 일목 차단 " + blocked + " " + why
                + " · 그 밖의 차이 " + otherDiff);
        assertThat(blocked).isPositive();
        assertThat(otherDiff).as("일목은 HOLD 로만 바꾼다").isZero();
    }

    @Test
    @DisplayName("완만한 국면 격자(40봉 국면)에서는 차이가 관측되지 않았다 — 일치는 이 표본의 서술일 뿐 동일성 증명이 아니다")
    void breakoutIchimoku_notIdentical() {
        Strategy plain = preset("COMPOSITE_BREAKOUT");
        Strategy ichi = preset("COMPOSITE_BREAKOUT_ICHIMOKU");
        int checked = 0, plainActive = 0, blockedByIchimoku = 0, otherDiff = 0;
        String example = null;
        for (long seed = 1; seed <= 30; seed++) {
            List<Candle> all = walk(seed, 300);
            for (int end = 120; end <= all.size(); end++) {
                List<Candle> c = all.subList(0, end);
                StrategySignal a = plain.evaluate(c, new HashMap<>());
                StrategySignal b = ichi.evaluate(c, new HashMap<>());
                checked++;
                if (a.getAction() != StrategySignal.Action.HOLD) {
                    plainActive++;
                    if (b.getAction() == StrategySignal.Action.HOLD) {
                        blockedByIchimoku++;
                        if (example == null) example = "seed=" + seed + " end=" + end + " BREAKOUT=" + a.getAction() + " → " + b.getReason();
                    } else if (b.getAction() != a.getAction()) {
                        otherDiff++;
                    }
                } else if (b.getAction() != StrategySignal.Action.HOLD) {
                    otherDiff++;
                }
            }
        }
        System.out.println("[review2] BREAKOUT vs BREAKOUT_ICHIMOKU 평가 " + checked + " · BREAKOUT 비HOLD " + plainActive
                + " · 일목 차단 " + blockedByIchimoku + " · 그 밖의 차이 " + otherDiff + " · 첫 사례: " + example);
        assertThat(plainActive).isPositive();
        assertThat(otherDiff).as("일목은 HOLD 로만 바꾼다(그 밖의 차이 0)").isZero();
        // blockedByIchimoku 는 단정하지 않는다(1회차 실측 0/91) — 아래 고정 반례·넓은 격자가 비동일성을 보인다.
    }

    @Test
    @DisplayName("최소 봉 수가 다르다 — 엔진의 '캔들부족' 건너뛰기 경계가 두 전략에서 다르다")
    void breakoutIchimoku_minimumCandlesDiffer() {
        int plain = preset("COMPOSITE_BREAKOUT").getMinimumCandleCount();
        int ichi = preset("COMPOSITE_BREAKOUT_ICHIMOKU").getMinimumCandleCount();
        System.out.println("[review2] 최소 봉 수 BREAKOUT=" + plain + " BREAKOUT_ICHIMOKU=" + ichi);
        assertThat(ichi).isGreaterThanOrEqualTo(78);
        assertThat(ichi).isNotEqualTo(plain);
    }
}
