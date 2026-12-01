package com.cryptoautotrader.core.selector;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;
import com.cryptoautotrader.strategy.grid.GridStrategy;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * R3 (review-claude-overnight-20261202) — GRID 투표 상태가 <b>실제 CMI_V2 복합 경로</b>의 최종 신호를 바꾸는가.
 *
 * <p>대상은 {@code CompositePresets.factories().get("COMPOSITE_MOMENTUM_ICHIMOKU_V2")} 가 만드는 실제 기본 프리셋이다
 * (Ichimoku 필터 → Composite[MACD .5, SUPERTREND .3, GRID .2], EMA 필터 ON). 필터를 끄거나 성분을 대역으로 바꾸지 않는다.
 * 파라미터는 DYNAMIC 엔진이 risk_config 값이 NULL 일 때 넘기는 기본값(weak .20, strong .40, emaFilterDampenFactor .7)과
 * coinPair·timeframe 이다(엔진은 #94 strategy_params 의 maxOrderKrw·excludeCoins 를 지우고 넘긴다). 운영 risk_config 실제 값·
 * 레짐별 가중치(DB)·실제 시세는 이 시험 범위 밖이다.
 *
 * <p>봉 자료는 고정 시드의 작은 합성 H1 계열이다(수익 최적화·대규모 A/B 아님). 엔진처럼 닫힌 봉마다 1회, 최대 500봉 창을 넘긴다.
 * <ul>
 *   <li>지속(continuous): 한 인스턴스가 모든 봉을 순서대로 본다 — 운영 엔진의 (세션, 코인) 인스턴스.</li>
 *   <li>재기동(fresh): 그 봉에서 새 인스턴스가 처음 평가 — backend 재기동, 또는 세션 정지·재시작({@code clearSessionState}) 직후.</li>
 *   <li>이력 재생(replay): 새 인스턴스에 같은 과거 창들을 순서대로 다시 먹인 뒤 평가 — 복원의 상한.</li>
 *   <li>실보유 기준(noHoldRef): 모든 BUY 가 외부 가드에 막혀 보유가 한 번도 생기지 않는 순서에서는 실보유 기반 레벨 상태가 항상 비어 있다.
 *       이 경우에 한해 {@code levelDedupEnabled=false} 결과와 같다(일반 경우의 실보유 dedup 과 같다고 주장하지 않는다).</li>
 * </ul>
 * GRID 성분 투표는 같은 창·같은 순서로 도는 그림자 {@link GridStrategy}(지속)로 본다. CMI_V2 코어는 ADX 필터가 꺼져 있어 조기 반환이 없고,
 * Ichimoku 필터는 위임 평가를 먼저 하므로 매 봉 내부 GRID 가 평가된다 — 그림자 상태는 내부 상태와 같다.
 */
@DisplayName("R3 — GRID 투표 상태의 CMI_V2 최종 신호 영향 (실제 기본 프리셋)")
class CmiV2GridCompositeImpactTest {

    static final String PRESET = "COMPOSITE_MOMENTUM_ICHIMOKU_V2";
    static final long H1 = 3600L;
    static final long BASE = Instant.parse("2026-11-01T00:00:00Z").getEpochSecond();
    static final int BARS = 320;
    static final int FIRST_EVAL = 120;
    static final int WINDOW_MAX = 500;      // TradingConstants.CANDLE_LOOKBACK
    static final int PROBE_SEEDS = 200;

    static Map<String, Object> engineParams() {
        Map<String, Object> p = new HashMap<>();
        p.put("coinPair", "KRW-TEST");
        p.put("timeframe", "H1");
        p.put("weakThreshold", 0.20);
        p.put("strongThreshold", 0.40);
        p.put("emaFilterDampenFactor", 0.7);
        return p;
    }

    static Map<String, Object> dedupOff() {
        Map<String, Object> p = engineParams();
        p.put("levelDedupEnabled", false);
        return p;
    }

    static Strategy preset() {
        return CompositePresets.factories().get(PRESET).get();
    }

    /** 고정 시드 합성 계열 — 40봉마다 하락·반등·횡보 국면을 바꾼다. */
    static List<Candle> series(long seed) {
        Random r = new Random(seed);
        List<Candle> out = new ArrayList<>(BARS);
        double price = 100.0;
        double[] drift = {-0.004, 0.004, 0.0, -0.003, 0.005, 0.0, -0.005, 0.003};
        for (int i = 0; i < BARS; i++) {
            double d = drift[(i / 40) % drift.length];
            double open = price;
            double close = Math.max(1.0, open * (1 + d + r.nextGaussian() * 0.008));
            double high = Math.max(open, close) * (1 + Math.abs(r.nextGaussian()) * 0.003);
            double low = Math.min(open, close) * (1 - Math.abs(r.nextGaussian()) * 0.003);
            out.add(Candle.builder().time(Instant.ofEpochSecond(BASE + i * H1))
                    .open(bd(open)).high(bd(high)).low(bd(low)).close(bd(close)).volume(bd(10 + r.nextDouble() * 5)).build());
            price = close;
        }
        return out;
    }

    static BigDecimal bd(double v) {
        return BigDecimal.valueOf(v).setScale(4, RoundingMode.HALF_UP);
    }

    static List<Candle> window(List<Candle> all, int lastInclusive) {
        int from = Math.max(0, lastInclusive + 1 - WINDOW_MAX);
        return new ArrayList<>(all.subList(from, lastInclusive + 1));
    }

    static double strength(StrategySignal s) {
        return s.getStrength() == null ? 0.0 : s.getStrength().doubleValue();
    }

    record Row(int bar, String cont, String fresh, String noHold, String gridVote, double contStrength, double freshStrength) {}

    static List<Row> run(long seed) {
        List<Candle> all = series(seed);
        Map<String, Object> p = engineParams();
        Map<String, Object> off = dedupOff();
        Strategy continuous = preset();
        Strategy noHold = preset();
        GridStrategy shadow = new GridStrategy();
        List<Row> rows = new ArrayList<>();
        for (int i = FIRST_EVAL; i < BARS; i++) {
            List<Candle> w = window(all, i);
            StrategySignal c = continuous.evaluate(w, p);
            StrategySignal f = preset().evaluate(w, p);
            StrategySignal n = noHold.evaluate(w, off);
            StrategySignal g = shadow.evaluate(w, p);
            String vote = g.getAction().name() + (g.getReason() != null && g.getReason().contains("중복 방지") ? "(DEDUP)" : "");
            rows.add(new Row(i, c.getAction().name(), f.getAction().name(), n.getAction().name(), vote, strength(c), strength(f)));
        }
        return rows;
    }

    /** 같은 이력을 새 인스턴스에 처음부터 다시 먹여 bar 에서의 신호. */
    static StrategySignal replayAt(long seed, int bar) {
        List<Candle> all = series(seed);
        Strategy s = preset();
        StrategySignal last = null;
        for (int j = FIRST_EVAL; j <= bar; j++) {
            last = s.evaluate(window(all, j), engineParams());
        }
        return last;
    }

    /** 지속 인스턴스로 bar 까지 돌되, stopAt 에서 세션 정지·재시작(인스턴스 폐기)했을 때 bar 에서의 신호. */
    static StrategySignal stopRestartAt(long seed, int stopAt, int bar) {
        List<Candle> all = series(seed);
        Strategy s = preset();
        StrategySignal last = null;
        for (int j = FIRST_EVAL; j <= bar; j++) {
            if (j == stopAt) {
                s = preset();       // clearSessionState — strategyInstances 에서 (세션, 코인) 키 제거 후 다음 틱 새로 생성
            }
            last = s.evaluate(window(all, j), engineParams());
        }
        return last;
    }

    // ── 조사 보고(단언 없음) ─────────────────────────────────────────────

    @Test
    @DisplayName("후보 — 시드 1~200: 지속≠재기동 최종 신호·점수 분기 0 (46e78907 동작은 27건, 커밋 1de7de28 보고)")
    void probeReport() throws Exception {
        StringBuilder sb = new StringBuilder(
                "seed\tbar\tcontinuous\tfresh\tnoHoldRef\tgridVote\tcontStrength\tfreshStrength\toccupyingVoteBar\toccupyingVoteFinal\n");
        int evals = 0, actionDiv = 0, strengthOnly = 0, lost = 0, gained = 0, occFinalBuy = 0, occFinalNotBuy = 0, occUnknown = 0;
        for (long seed = 1; seed <= PROBE_SEEDS; seed++) {
            List<Row> rows = run(seed);
            for (int k = 0; k < rows.size(); k++) {
                Row r = rows.get(k);
                evals++;
                boolean act = !r.cont().equals(r.fresh());
                boolean str = !act && r.contStrength() != r.freshStrength();
                if (!act && !str) {
                    continue;
                }
                if (act) {
                    actionDiv++;
                    if ("BUY".equals(r.fresh())) lost++;
                    if ("BUY".equals(r.cont())) gained++;
                } else {
                    strengthOnly++;
                }
                int occ = -1;
                String occFinal = "?";
                for (int j = k - 1; j >= 0; j--) {
                    if ("BUY".equals(rows.get(j).gridVote())) {
                        occ = rows.get(j).bar();
                        occFinal = rows.get(j).cont();
                        break;
                    }
                }
                if (occ < 0) occUnknown++;
                else if ("BUY".equals(occFinal)) occFinalBuy++;
                else occFinalNotBuy++;
                sb.append(seed).append('\t').append(r.bar()).append('\t').append(r.cont()).append('\t').append(r.fresh()).append('\t')
                        .append(r.noHold()).append('\t').append(r.gridVote()).append('\t').append(r.contStrength()).append('\t')
                        .append(r.freshStrength()).append('\t').append(occ).append('\t').append(occFinal).append('\n');
            }
        }
        sb.append("# seeds=").append(PROBE_SEEDS).append(" evaluations=").append(evals).append(" actionDivergent=").append(actionDiv)
                .append(" strengthOnlyDivergent=").append(strengthOnly).append(" freshBuyContinuousNot=").append(lost)
                .append(" continuousBuyFreshNot=").append(gained).append(" occupyingVoteFinalBUY=").append(occFinalBuy)
                .append(" occupyingVoteFinalNotBUY=").append(occFinalNotBuy).append(" occupyingVoteNotFound=").append(occUnknown).append('\n');
        Path out = Path.of("build", "r3-probe.tsv");
        Files.createDirectories(out.getParent());
        Files.writeString(out, sb.toString(), StandardCharsets.UTF_8);
        assertThat(actionDiv).isZero();
        assertThat(strengthOnly).isZero();
    }

    // ── 고정 사례 — 46e78907 에서 분기하던 봉이 후보에서 같아진다 ───────────────────

    static Row row(List<Row> rows, int bar) {
        return rows.stream().filter(r -> r.bar() == bar).findFirst().orElseThrow();
    }

    @Test
    @DisplayName("시드17 봉300·307 — 최종 HOLD 였던 투표가 레벨을 잡지 않는다: 봉307 지속 = 재기동 = 정지·재시작 = 재생 = 보유0 기준 = BUY")
    void seed17SameSignalRegardlessOfLifetime() {
        List<Row> rows = run(17);
        assertThat(row(rows, 300).cont()).isEqualTo("HOLD");
        Row r = row(rows, 307);
        assertThat(r.cont()).isEqualTo("BUY");
        assertThat(r.fresh()).isEqualTo("BUY");
        assertThat(r.noHold()).isEqualTo("BUY");
        assertThat(r.contStrength()).isEqualTo(r.freshStrength());
        assertThat(stopRestartAt(17, 303, 307).getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(replayAt(17, 307).getAction()).isEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("시드152 봉303→304 — 최종 BUY 가 가드에 막힌 뒤 다음 봉도 보유0 기준과 같은 BUY")
    void seed152NextBarAfterGuardRejectionMatchesHoldingReference() {
        List<Row> rows = run(152);
        assertThat(row(rows, 303).cont()).isEqualTo("BUY");
        Row r = row(rows, 304);
        assertThat(r.cont()).isEqualTo(r.noHold()).isEqualTo("BUY");
        assertThat(r.fresh()).isEqualTo("BUY");
    }

    @Test
    @DisplayName("A/B 대조군 — 명시 levelDedupEnabled=true 면 옛 동작(시드17 봉307 지속 HOLD)을 재현한다")
    void explicitDedupReproducesOldBehavior() {
        List<Candle> all = series(17);
        Map<String, Object> on = engineParams();
        on.put("levelDedupEnabled", true);
        Strategy s = preset();
        StrategySignal last = null;
        for (int j = FIRST_EVAL; j <= 307; j++) {
            last = s.evaluate(window(all, j), on);
        }
        assertThat(last.getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(preset().evaluate(window(all, 307), on).getAction()).isEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("다른 GRID 복합 프리셋 5종 — 시드 1~20 지속 = 재기동 (CMI_V1·MOMENTUM·MTF_MOMENTUM·MTF_MOMENTUM_CLOSED·REGIME_ROUTER)")
    void otherGridCompositesRestartIndependent() {
        for (String name : List.of("COMPOSITE_MOMENTUM", "COMPOSITE_MOMENTUM_ICHIMOKU", "COMPOSITE_MTF_MOMENTUM",
                "COMPOSITE_MTF_MOMENTUM_CLOSED", "COMPOSITE_REGIME_ROUTER")) {
            int div = 0;
            for (long seed = 1; seed <= 20; seed++) {
                List<Candle> all = series(seed);
                Strategy c = CompositePresets.factories().get(name).get();
                for (int i = FIRST_EVAL; i < BARS; i++) {
                    List<Candle> w = window(all, i);
                    StrategySignal a = c.evaluate(w, engineParams());
                    StrategySignal b = CompositePresets.factories().get(name).get().evaluate(w, engineParams());
                    if (a.getAction() != b.getAction() || strength(a) != strength(b)) div++;
                }
            }
            assertThat(div).as(name).isZero();
        }
    }

    @Test
    @DisplayName("단독 GRID 는 그대로 — 기본 dedup ON, 투표 성분만 기본 OFF")
    void standaloneGridUnchanged() {
        List<Candle> all = series(17);
        GridStrategy standalone = new GridStrategy();
        GridStrategy component = GridStrategy.voteComponent();
        StrategySignal s = null, c = null;
        String s300 = null;
        for (int j = FIRST_EVAL; j <= 307; j++) {
            s = standalone.evaluate(window(all, j), engineParams());
            c = component.evaluate(window(all, j), engineParams());
            if (j == 300) s300 = s.getAction().name();
        }
        assertThat(s300).isEqualTo("BUY");
        assertThat(s.getReason()).contains("중복 방지");
        assertThat(c.getAction()).isEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("규칙 지문 — composite.gridComponentLevelDedup=false 가 실린다(전후 표본 분리)")
    void fingerprintCarriesComponentDedup() {
        assertThat(CompositeStrategy.behaviorParams()).containsEntry("gridComponentLevelDedup", "false");
    }
}
