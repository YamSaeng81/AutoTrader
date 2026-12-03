package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.StrategyLogEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.AopTestUtils;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 2026-12-03 Claude 후속 §2 — <b>호가 입력 생성 계약 직접 확인</b>(b2da889c, 시험만·제품 코드 변경 0).
 *
 * <p>질문: LIVE·DYNAMIC 생성 요청의 {@code strategyParams.bidVolume/askVolume}(엔진이 채워야 할 호가 입력)이 저장을 지나
 * 실제 평가까지 도달하는가. 그리고 LIVE 의 호가 조회 실패 때 무엇으로 평가하는가.</p>
 *
 * <p>판별은 strategy_log 사유로 한다. 실호가 규칙의 사유는 '호가 '로 시작하고 사용한 매수량·매도량을 적는다. 캔들 근사 규칙의 사유는
 * '캔들 ' 등으로 시작한다. 거래소는 모두 대역이다(UpbitRestClient·주문 클라이언트·웹소켓 MockBean). 신호를 SELL 쪽으로 고르고 포지션을
 * 두지 않아 주문 경로에 들어가지 않는다.</p>
 */
@DisplayName("호가 입력 생성 계약 — 생성 요청의 bid/ask 가 저장·평가까지 가는지, LIVE 호가 실패 때 입력 출처")
class OrderbookInputContractTest extends IntegrationTestBase {

    private static final String OBI = "ORDERBOOK_IMBALANCE";
    private static final String COIN = "KRW-XRP";
    /** 사용자가 생성 요청에 넣은 고정값 — 매도 우세(10%). 정수와 소수를 섞어 JSON 왕복 뒤 Number 인지 본다. */
    private static final Map<String, Object> USER_BOOK = Map.of("bidVolume", 100, "askVolume", 900.5);
    private static final String USER_REASON = "매수량=100.00, 매도량=900.50";
    /** 대역 호가가 돌려주는 실시간 값 — 역시 매도 우세(20%)이지만 수치가 다르다. */
    private static final String LIVE_BOOK_REASON = "매수량=200.00, 매도량=800.00";

    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private StrategyLogRepository strategyLogRepository;
    @Autowired private PositionRepository positionRepository;
    @Autowired private OrderRepository orderRepository;
    @Autowired private JdbcTemplate jdbc;
    @Autowired private com.cryptoautotrader.api.repository.MarketDataCacheRepository candleDataRepository;

    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private MarketDataSyncService marketDataSyncService;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitOrderClient upbitOrderClient;
    @MockBean private TelegramNotificationService telegramService;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @SpyBean private RiskManagementService riskManagementService;

    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();

    @BeforeEach
    void setUp() {
        // checkRisk 의 손실 집계 질의는 H2 에서 돌지 않는다(EntryPriorityEndToEndTest 와 같은 관례). SELL 경로라 실제로는 쓰이지 않는다.
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRisk();
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRealLossGuard();
    }

    @AfterEach
    void tearDown() {
        for (Long id : liveIds) {
            strategyLogRepository.findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc("LIVE", id).forEach(strategyLogRepository::delete);
            orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", id).forEach(orderRepository::delete);
            positionRepository.findBySessionKindAndSessionId("LIVE", id).forEach(positionRepository::delete);
            liveRepo.findById(id).ifPresent(liveRepo::delete);
        }
        for (Long id : dynIds) {
            strategyLogRepository.findAllBySessionIdOrderByCreatedAtDesc(id).stream()
                    .filter(l -> !"LIVE".equals(l.getSessionType())).forEach(strategyLogRepository::delete);
            orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id).forEach(orderRepository::delete);
            positionRepository.findBySessionKindAndSessionId("DYNAMIC", id).forEach(positionRepository::delete);
            dynamicRepo.findById(id).ifPresent(dynamicRepo::delete);
        }
        jdbc.update("DELETE FROM market_data_cache WHERE coin_pair = ? AND timeframe = 'H1'", COIN);
    }

    // ── 고정 입력 ─────────────────────────────────────────────────────

    /** 닫힌 H1 캔들 300개 — 마지막 봉은 61분 전에 열려 1분 전에 닫혔다. 종가가 고가에 붙는 완만한 상승(캔들 근사로는 매수 쪽). */
    private static List<Candle> candles() {
        Instant lastOpen = Instant.now().minus(61, ChronoUnit.MINUTES).truncatedTo(ChronoUnit.SECONDS);
        List<Candle> out = new ArrayList<>();
        for (int i = 299; i >= 0; i--) {
            BigDecimal p = new BigDecimal(1000 + (299 - i));
            out.add(Candle.builder().time(lastOpen.minus(i, ChronoUnit.HOURS))
                    .open(p.subtract(BigDecimal.ONE)).high(p).low(p.subtract(new BigDecimal("2"))).close(p)
                    .volume(new BigDecimal("1000")).build());
        }
        return out;
    }

    private void insertLiveCandles() {
        jdbc.update("DELETE FROM market_data_cache WHERE coin_pair = ? AND timeframe = 'H1'", COIN);
        candleDataRepository.saveAll(candles().stream().map(c -> com.cryptoautotrader.api.entity.MarketDataCacheEntity.builder()
                .time(c.getTime()).coinPair(COIN).timeframe("H1")
                .open(c.getOpen()).high(c.getHigh()).low(c.getLow()).close(c.getClose()).volume(c.getVolume())
                .build()).toList());
    }

    private static Map<String, Object> book(Object bid, Object ask) {
        Map<String, Object> m = new HashMap<>();
        m.put("market", COIN);
        m.put("total_bid_size", bid);
        m.put("total_ask_size", ask);
        return m;
    }

    // ── 생성 요청(HTTP) ───────────────────────────────────────────────

    private JsonNode postJson(String url, Map<String, Object> body) throws Exception {
        String res = mockMvc.perform(post(url).contentType(MediaType.APPLICATION_JSON).content(objectMapper.writeValueAsString(body)))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
        return objectMapper.readTree(res);
    }

    private Long createLive(Map<String, Object> params) throws Exception {
        Map<String, Object> body = new HashMap<>();
        body.put("strategyType", OBI);
        body.put("coinPair", COIN);
        body.put("timeframe", "H1");
        body.put("initialCapital", 10000);
        if (params != null) body.put("strategyParams", params);
        JsonNode r = postJson("/api/v1/trading/sessions", body);
        assertThat(r.get("success").asBoolean()).as("LIVE 생성 응답: %s", r).isTrue();
        Long id = r.get("data").get("id").asLong();
        liveIds.add(id);
        return id;
    }

    private Long createDynamic(String mode, Map<String, Object> params) throws Exception {
        Map<String, Object> body = new HashMap<>();
        body.put("strategyType", OBI);
        body.put("timeframe", "H1");
        body.put("initialCapital", 10000);
        body.put("tradingMode", mode);
        if (params != null) body.put("strategyParams", params);
        JsonNode r = postJson("/api/v1/dynamic-sessions", body);
        assertThat(r.get("success").asBoolean()).as("DYNAMIC 생성 응답: %s", r).isTrue();
        Long id = r.get("data").get("id").asLong();
        dynIds.add(id);
        return id;
    }

    // ── 평가 ──────────────────────────────────────────────────────────

    /** 생성된 세션을 RUNNING 으로 두고 LIVE 평가 한 회차. 반환: 이 세션의 strategy_log 사유(1행이어야 한다). */
    private String evaluateLive(Long id) {
        LiveTradingSessionEntity s = liveRepo.findById(id).orElseThrow();
        s.setStatus("RUNNING");
        s.setStartedAt(Instant.now());
        liveRepo.saveAndFlush(s);
        insertLiveCandles();
        Object target = AopTestUtils.getUltimateTargetObject(liveTradingService);
        ReflectionTestUtils.invokeMethod(target, "evaluateAndExecuteSession", liveRepo.findById(id).orElseThrow());
        List<StrategyLogEntity> logs = strategyLogRepository.findAllBySessionTypeAndSessionIdOrderByCreatedAtDesc("LIVE", id);
        assertThat(logs).as("LIVE 평가 1행").hasSize(1);
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE", id)).as("주문 0").isEmpty();
        System.out.println("[OBK] LIVE params=" + s.getStrategyParams() + " signal=" + logs.get(0).getSignal() + " reason=" + logs.get(0).getReason());
        return logs.get(0).getReason();
    }

    private String evaluateDynamic(Long id) {
        DynamicSessionEntity s = dynamicRepo.findById(id).orElseThrow();
        s.setStatus("RUNNING");
        s.setStartedAt(Instant.now());
        s.setWatchlistJson("[\"" + COIN + "\"]");
        s.setWatchlistRefreshedAt(Instant.now());
        dynamicRepo.saveAndFlush(s);
        when(marketDataSyncService.fetchWithCache(anyString(), anyString(), anyInt())).thenReturn(candles());
        dynamicTradingService.processScanningTick(dynamicRepo.findById(id).orElseThrow());
        List<StrategyLogEntity> logs = strategyLogRepository.findAllBySessionIdOrderByCreatedAtDesc(id).stream()
                .filter(l -> !"LIVE".equals(l.getSessionType()) && COIN.equals(l.getCoinPair())).toList();
        assertThat(logs).as("DYNAMIC 평가 1행").hasSize(1);
        assertThat(orderRepository.findBySessionKindAndSessionIdOrderByCreatedAtDesc("DYNAMIC", id)).as("주문 0").isEmpty();
        System.out.println("[OBK] DYNAMIC params=" + s.getStrategyParams() + " signal=" + logs.get(0).getSignal() + " reason=" + logs.get(0).getReason());
        return logs.get(0).getReason();
    }

    // ── 1. 저장 ───────────────────────────────────────────────────────

    @Test
    @DisplayName("저장 — LIVE·DYNAMIC(REAL·PAPER) 생성 요청의 bid/ask 키가 거절·제거 없이 strategy_params 에 Number 로 남는다")
    void createRequestKeysAreStored() throws Exception {
        Long live = createLive(USER_BOOK);
        Long dynReal = createDynamic("REAL", USER_BOOK);
        Long dynPaper = createDynamic("PAPER", USER_BOOK);
        for (Map<String, Object> p : List.of(liveRepo.findById(live).orElseThrow().getStrategyParams(),
                dynamicRepo.findById(dynReal).orElseThrow().getStrategyParams(),
                dynamicRepo.findById(dynPaper).orElseThrow().getStrategyParams())) {
            assertThat(p.get("bidVolume")).isInstanceOf(Number.class);
            assertThat(p.get("askVolume")).isInstanceOf(Number.class);
            assertThat(((Number) p.get("bidVolume")).doubleValue()).isEqualTo(100.0);
            assertThat(((Number) p.get("askVolume")).doubleValue()).isEqualTo(900.5);
        }
    }

    // ── 2. DYNAMIC 평가 ───────────────────────────────────────────────

    @Test
    @DisplayName("DYNAMIC REAL — 저장된 고정 bid/ask 가 평가에 그대로 쓰여 실호가 규칙 사유가 난다. 호가 조회는 0회")
    void dynamicUsesStoredFixedBook() throws Exception {
        String withKeys = evaluateDynamic(createDynamic("REAL", USER_BOOK));
        assertThat(withKeys).startsWith("호가 매도 우세").contains(USER_REASON);
        String withoutKeys = evaluateDynamic(createDynamic("REAL", null));
        assertThat(withoutKeys).as("키가 없으면 같은 캔들로 근사 규칙").doesNotStartWith("호가");
        verify(upbitRestClient, never()).getOrderbook(anyString());
    }

    // ── 3. LIVE 평가 — 입력 출처가 바뀌는 지점 ───────────────────────────

    @Test
    @DisplayName("LIVE 호가 성공 — 대역 실호가가 저장값을 덮는다")
    void liveOrderbookOkOverridesStored() throws Exception {
        when(upbitRestClient.getOrderbook(COIN)).thenReturn(List.of(book(200.0, 800.0)));
        assertThat(evaluateLive(createLive(USER_BOOK))).startsWith("호가 매도 우세").contains(LIVE_BOOK_REASON);
        assertThat(evaluateLive(createLive(null))).startsWith("호가 매도 우세").contains(LIVE_BOOK_REASON);
    }

    @Test
    @DisplayName("LIVE 호가 예외 — 저장값이 있으면 캔들 근사가 아니라 저장된 고정값, 없으면 캔들 근사")
    void liveOrderbookFailureFallsBackToStoredOrApprox() throws Exception {
        when(upbitRestClient.getOrderbook(COIN)).thenThrow(new RuntimeException("호가 조회 실패(시험)"));
        assertThat(evaluateLive(createLive(USER_BOOK))).as("저장값 사용 — 경고 문구의 '캔들 근사 방식으로 대체'와 다르다")
                .startsWith("호가 매도 우세").contains(USER_REASON);
        assertThat(evaluateLive(createLive(null))).as("키가 없으면 근사").doesNotStartWith("호가");
    }

    @Test
    @DisplayName("LIVE 호가 빈 응답 — 예외와 같다(저장값 또는 근사)")
    void liveOrderbookEmpty() throws Exception {
        when(upbitRestClient.getOrderbook(COIN)).thenReturn(List.of());
        assertThat(evaluateLive(createLive(USER_BOOK))).startsWith("호가 매도 우세").contains(USER_REASON);
        assertThat(evaluateLive(createLive(null))).doesNotStartWith("호가");
    }

    @Test
    @DisplayName("LIVE 호가 응답에 합계 칸 없음 — null 이 저장값을 덮어 근사로 간다(경고 없음)")
    void liveOrderbookNullTotalsOverwriteStored() throws Exception {
        when(upbitRestClient.getOrderbook(COIN)).thenReturn(List.of(book(null, null)));
        assertThat(evaluateLive(createLive(USER_BOOK))).doesNotStartWith("호가");
    }

    @Test
    @DisplayName("LIVE 같은 고정 캔들·대역 호가 — 저장값 유무와 성공/실패 조합이 사유를 가르는 유일한 입력이다")
    void sameCandlesDecisionSourceTable() throws Exception {
        Mockito.reset(upbitRestClient);
        when(upbitRestClient.getOrderbook(COIN)).thenThrow(new RuntimeException("x"));
        String failStored = evaluateLive(createLive(USER_BOOK));
        String failNone = evaluateLive(createLive(null));
        assertThat(failStored).isNotEqualTo(failNone);
        assertThat(failNone).as("근사 사유는 캔들 값에서 나온다").doesNotContain("매수량=");
    }
}
