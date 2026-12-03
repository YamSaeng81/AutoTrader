package com.cryptoautotrader.api.service;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategyRegistry;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * 2026-12-03 독립 후보(claude-postlaunch-20261203 §2) — <b>캔들부족 칸이 섞던 원인을 같은 회차 값만으로 나눈다</b>.
 *
 * <p>원래 코드: 이력 부족(봉 수 미달)·입력 최신성 차단(검사기가 빈 목록)·조회 결과 없음이 모두 {@code 캔들부족=1} 한 칸이다.
 * 아래 혼동 사례 시험은 세 경우의 SCANNING 완료 로그가 id 를 빼면 <b>글자까지 같다</b>는 것을 보인다. 보완 뒤에는 별도 한 줄
 * '캔들부족 내역' 이 원인을 구분한다. 신호 기록·포지션·캔들 조회 횟수·기존 로그 줄은 바뀌지 않는다.</p>
 */
class DynamicInsufficientCandleBreakdownTest extends IntegrationTestBase {

    private static final String COIN = "KRW-XRP";
    private static final String STRATEGY = "COMPOSITE_PULLBACK_MTF";

    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private DynamicSessionRepository dynamicSessionRepository;
    @Autowired private PositionRepository positionRepository;
    @Autowired private StrategyLogRepository strategyLogRepository;

    @MockBean private MarketDataSyncService marketDataSyncService;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private TelegramNotificationService telegramService;

    private final ListAppender<ILoggingEvent> logs = new ListAppender<>();
    private final Logger logger = (Logger) LoggerFactory.getLogger(DynamicTradingService.class);
    private Level previousLevel;

    @BeforeEach
    void setUp() {
        cleanup();
        previousLevel = logger.getLevel();
        logger.setLevel(Level.INFO);   // 시험 프로필은 com.cryptoautotrader 를 WARN 으로 둔다 — 이 클래스에서만 INFO 를 본다
        logs.start();
        logger.addAppender(logs);
    }

    @AfterEach
    void tearDown() {
        logger.detachAppender(logs);
        logger.setLevel(previousLevel);
        cleanup();
    }

    private void cleanup() {
        strategyLogRepository.deleteAll();
        positionRepository.deleteAll();
        dynamicSessionRepository.deleteAll();
    }

    /** 닫힌 H1 캔들 n개, 마지막 봉 시작 = end. */
    private static List<Candle> candles(int n, Instant end) {
        List<Candle> list = new ArrayList<>(n);
        for (int i = n - 1; i >= 0; i--) {
            BigDecimal price = BigDecimal.valueOf(1000 + (i % 7));
            list.add(Candle.builder().time(end.minus(i, ChronoUnit.HOURS)).open(price).high(price.add(BigDecimal.TEN))
                    .low(price.subtract(BigDecimal.TEN)).close(price).volume(BigDecimal.valueOf(1000)).build());
        }
        return list;
    }

    private static Instant freshEnd() {
        return Instant.now().truncatedTo(ChronoUnit.HOURS).minus(1, ChronoUnit.HOURS);
    }

    private DynamicSessionEntity scanningSession() {
        return dynamicSessionRepository.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType(STRATEGY).timeframe("H1")
                .initialCapital(new BigDecimal("10000.00")).availableKrw(new BigDecimal("10000.00"))
                .totalAssetKrw(new BigDecimal("10000.00"))
                .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING").scanState("SCANNING").tradingMode("PAPER")
                .maxCandidateSize(30).targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60).watchlistJson("[\"" + COIN + "\"]").watchlistRefreshedAt(Instant.now())
                .build());
    }

    /** 한 회차 결과 — 기존 SCANNING 완료 줄(id 제거), 새 내역 줄, 평가 행 수, 포지션 수, 이 코인 캔들 조회 횟수. */
    private record Tick(String scanLine, String breakdown, long evaluated, long positions) { }

    private Tick tick(List<Candle> feed) {
        Mockito.clearInvocations(marketDataSyncService);
        when(marketDataSyncService.fetchWithCache(anyString(), anyString(), anyInt())).thenReturn(feed);
        logs.list.clear();
        DynamicSessionEntity s = scanningSession();
        dynamicTradingService.processScanningTick(s);
        verify(marketDataSyncService, times(1)).fetchWithCache(eq(COIN), eq("H1"), anyInt());   // 조회 횟수 불변(추가 조회 0)
        String scan = line("SCANNING 완료");
        Tick t = new Tick(scan == null ? null : scan.replace("id=" + s.getId(), "id=?"), line("캔들부족 내역"),
                strategyLogRepository.findAll().stream().filter(l -> COIN.equals(l.getCoinPair())).count(),
                positionRepository.count());
        cleanup();
        return t;
    }

    private String line(String needle) {
        return logs.list.stream().map(ILoggingEvent::getFormattedMessage).filter(m -> m.contains(needle)).findFirst().orElse(null);
    }

    @Test
    @DisplayName("혼동 사례 — 이력 부족·입력 최신성 차단·조회 없음의 기존 SCANNING 완료 줄은 글자까지 같다, 새 내역 줄은 셋을 구분한다")
    void sameOldLine_distinctBreakdown() {
        int need = StrategyRegistry.get(STRATEGY).getMinimumCandleCount();
        assertThat(need).isGreaterThan(100).isLessThan(250);
        Tick history = tick(candles(100, freshEnd()));                                   // 신선하지만 100 < 요구
        Tick blocked = tick(candles(250, freshEnd().minus(10, ChronoUnit.HOURS)));       // 250봉이지만 마지막 봉이 10시간 낡음
        Tick none = tick(List.of());                                                     // 조회 결과 없음

        assertThat(history.scanLine()).as("기존 줄 — 캔들부족=1").contains("캔들부족=1").contains("HOLD=0");
        assertThat(blocked.scanLine()).as("원래 코드로는 구분 불가").isEqualTo(history.scanLine());
        assertThat(none.scanLine()).as("원래 코드로는 구분 불가").isEqualTo(history.scanLine());

        assertThat(history.breakdown()).contains("이력부족=1 입력차단=0 원인미확인=0 (합 1 = 캔들부족)")
                .contains(COIN + "=이력부족(조회100/사용100/요구" + need + ")").contains("kind=").contains("timeframe=H1").contains("평가시각=");
        assertThat(blocked.breakdown()).contains("이력부족=0 입력차단=1 원인미확인=0 (합 1 = 캔들부족)")
                .contains(COIN + "=입력차단(조회250/사용0/요구" + need + ", 판정불가 시작기록: ").contains("최신 완료 봉 없음");
        assertThat(none.breakdown()).contains("이력부족=0 입력차단=0 원인미확인=1 (합 1 = 캔들부족)")
                .contains(COIN + "=원인미확인(조회0/사용0/요구" + need + ")");

        for (Tick t : List.of(history, blocked, none)) {
            assertThat(t.evaluated()).as("평가(strategy_log) 0 — 기존과 같다").isZero();
            assertThat(t.positions()).as("포지션·예약 0").isZero();
        }
    }

    @Test
    @DisplayName("대조 — 평가가 정상인 회차는 내역 줄이 없고 기존 줄·평가 행이 그대로다")
    void normalTick_unchanged() {
        Tick ok = tick(candles(250, freshEnd()));
        assertThat(ok.breakdown()).isNull();
        assertThat(ok.evaluated()).as("요구량 충족 — 평가 1행").isEqualTo(1);
        if (ok.scanLine() != null) {
            assertThat(ok.scanLine()).contains("캔들부족=0");
        }
    }
}
