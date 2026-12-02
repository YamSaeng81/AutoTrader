package com.cryptoautotrader.strategy.grid;

import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategySignal;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 전략 검토(strategy-review-order-20261201 §4) — GRID 레벨 중복 방지 상태의 <b>재기동 의존</b> 특성 시험.
 *
 * <p>🔵 12-02 통합 후보에서 성공하는 특성 시험으로 바꿨다(REVIEW §2). 원래는 "같아야 한다" 를 단언해 <b>의도적으로 실패</b>했고,
 * 그 실패 증거는 커밋 7ec8ec6c 와 docs/evidence/claude-followup-20261202/r3-grid-composite/runs/ 의 46e78907 결과에 보존돼 있다.
 * 결정: <b>단독 GRID 는 레벨 dedup 을 유지</b>한다(지속 HOLD / 새 인스턴스 BUY 가 계약). 복합 투표 성분 GRID 는
 * {@link GridStrategy#voteComponent()}(레벨 상태 없음)로 바뀌어 재기동 전후가 같다 — 복합 최종 신호 동일성은
 * {@code CmiV2GridCompositeImpactTest} 가 따로 단언한다.</p>
 *
 * <p>GRID 는 BUY 를 <b>낸 것만으로</b>(실제 매수 여부와 무관) 레벨을 잡아 둔다({@code activeLevels}, 메모리). 이 상태는
 * 엔진이 (세션, 코인)별로 들고 있다가 재기동하면 사라진다. 그래서 <b>같은 닫힌 봉 창</b>에 대해
 * 계속 돈 인스턴스는 HOLD, 재기동 직후 새 인스턴스는 BUY 를 낸다 — 신호가 입력이 아니라 프로세스 수명에 달린다.
 * COMPOSITE_MOMENTUM_ICHIMOKU_V2(DYNAMIC94)는 GRID 를 가중 0.2 성분으로 쓴다(levelDedupEnabled 기본 true).
 *
 * <p>기존 {@code GridStrategyLevelReleaseTest} 는 단일 인스턴스의 중복 차단을 '의도된 동작'으로 고정한다. 이 시험은 그 동작을
 * 바꾸라는 것이 아니라, 그 결과가 재기동 전후로 재현되지 않는다는 사실을 남긴다. 보완 방향(실보유 기반 dedup, 또는 성분 사용 시
 * dedup 끄기)은 별도 후보에서 정한다.
 */
@DisplayName("GRID 투표 상태 — 단독 GRID 재기동 의존 특성(지속 HOLD/새 BUY)·성분 GRID 재기동 무관·dedup 끔 대조")
class GridVoteStateRestartReproTest {

    private static final long H1 = 3600L;
    private static final long BASE = Instant.parse("2026-12-01T00:00:00Z").getEpochSecond();

    /** 범위 고정(high=200·low=100) 100봉 창. offset 만큼 한 시간씩 민 창 — 마지막 봉 종가만 레벨 1(110) 근처. */
    private static List<Candle> window(int offset, double lastClose) {
        List<Candle> l = new ArrayList<>(100);
        l.add(bar(offset, 150, 200, 100, 150));
        for (int i = 1; i < 99; i++) l.add(bar(offset + i, 150, 151, 149, 150));
        l.add(bar(offset + 99, lastClose, lastClose, lastClose, lastClose));
        return l;
    }

    private static Candle bar(int i, double o, double h, double lo, double c) {
        return Candle.builder().time(Instant.ofEpochSecond(BASE + i * H1))
                .open(BigDecimal.valueOf(o)).high(BigDecimal.valueOf(h)).low(BigDecimal.valueOf(lo)).close(BigDecimal.valueOf(c))
                .volume(BigDecimal.TEN).build();
    }

    @Test
    @DisplayName("단독 GRID 특성 — 다음 시간 같은 레벨 창에서 계속 돈 인스턴스는 HOLD(레벨 점유), 재기동 직후 새 인스턴스는 BUY (의도된 계약)")
    void standalone_sameWindow_continuousHold_restartedBuy() {
        GridStrategy continuous = new GridStrategy();
        StrategySignal first = continuous.evaluate(window(0, 110), Map.of());
        assertThat(first.getAction()).as("전제: 첫 창은 레벨 1 BUY 투표").isEqualTo(StrategySignal.Action.BUY);

        List<Candle> next = window(1, 110);    // 한 시간 뒤 닫힌 봉 창, 같은 레벨
        StrategySignal afterRun = continuous.evaluate(next, Map.of());
        StrategySignal afterRestart = new GridStrategy().evaluate(next, Map.of());

        assertThat(afterRun.getAction()).as("계속 돈 인스턴스 — 레벨 dedup 으로 HOLD: %s", afterRun.getReason())
                .isEqualTo(StrategySignal.Action.HOLD);
        assertThat(afterRestart.getAction()).as("재기동 직후 새 인스턴스 — 레벨 상태 없음으로 BUY: %s", afterRestart.getReason())
                .isEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("복합 투표 성분 GRID(voteComponent) — 같은 창에서 계속/재기동 신호가 같다")
    void voteComponent_isRestartIndependent() {
        GridStrategy continuous = GridStrategy.voteComponent();
        assertThat(continuous.evaluate(window(0, 110), Map.of()).getAction()).isEqualTo(StrategySignal.Action.BUY);
        List<Candle> next = window(1, 110);
        StrategySignal afterRun = continuous.evaluate(next, Map.of());
        StrategySignal afterRestart = GridStrategy.voteComponent().evaluate(next, Map.of());
        assertThat(afterRun.getAction()).isEqualTo(afterRestart.getAction()).isEqualTo(StrategySignal.Action.BUY);
    }

    @Test
    @DisplayName("대조 — 중복 방지를 끄면(levelDedupEnabled=false) 재기동 전후 신호가 같다")
    void dedupOff_isRestartIndependent() {
        Map<String, Object> off = Map.of("levelDedupEnabled", false);
        GridStrategy continuous = new GridStrategy();
        continuous.evaluate(window(0, 110), off);
        List<Candle> next = window(1, 110);
        assertThat(continuous.evaluate(next, off).getAction()).isEqualTo(new GridStrategy().evaluate(next, off).getAction());
    }
}
