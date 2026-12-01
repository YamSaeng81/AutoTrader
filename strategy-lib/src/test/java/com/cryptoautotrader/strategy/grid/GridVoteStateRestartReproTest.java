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
 * 전략 검토(strategy-review-order-20261201 §4) — GRID 레벨 중복 방지 상태의 <b>재기동 의존</b> 재현. 실패가 기대값이다.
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
@DisplayName("GRID 투표 상태 — 같은 입력 창, 재기동 전후 신호 불일치 재현")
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
    @DisplayName("다음 시간 같은 레벨 창 — 계속 돈 인스턴스와 재기동 직후 인스턴스의 신호가 같아야 한다 (현재 HOLD ≠ BUY)")
    void sameWindow_continuousVsRestarted_shouldMatch() {
        GridStrategy continuous = new GridStrategy();
        StrategySignal first = continuous.evaluate(window(0, 110), Map.of());
        assertThat(first.getAction()).as("전제: 첫 창은 레벨 1 BUY 투표").isEqualTo(StrategySignal.Action.BUY);

        List<Candle> next = window(1, 110);    // 한 시간 뒤 닫힌 봉 창, 같은 레벨
        StrategySignal afterRun = continuous.evaluate(next, Map.of());
        StrategySignal afterRestart = new GridStrategy().evaluate(next, Map.of());

        assertThat(afterRun.getAction())
                .as("같은 입력 창의 신호가 프로세스 수명에 달리면 안 된다 — 계속: %s / 재기동: %s",
                        afterRun.getReason(), afterRestart.getReason())
                .isEqualTo(afterRestart.getAction());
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
