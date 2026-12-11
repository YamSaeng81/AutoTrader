package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.mockito.ArgumentCaptor;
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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.atLeastOnce;
import static org.mockito.Mockito.clearInvocations;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/**
 * 2026-12-03 최소안A — <b>신규 실자금(LIVE·DYNAMIC REAL) 생성에서 서버가 채우는 입력 키를 거절</b>한다.
 *
 * <p>거절 키: {@code bidVolume}·{@code askVolume}(호가 스냅샷), {@code coinPair}·{@code timeframe}·{@code sessionStartedAt}(세션 문맥).
 * 값이 null·0·문자열이어도 <b>키가 있으면</b> 거절한다. 거절은 계좌 동기화·배정 검사·저장·거래소 호출보다 먼저다.</p>
 *
 * <p>대조군: 키 없는 정상 실자금 요청(사용자 임계·기간·maxEntries)과 DYNAMIC PAPER 의 기존 입력은 그대로 받아진다.
 * 문맥 키 덮어쓰기 경로(이 후보가 고치지 않는 기존 경로)는 평가 입력을 붙잡아 직접 확인한다 — 기존 운용 세션은 건드리지 않는다.
 * 호가 고정값의 결함 재현 시험은 0a6fbedd(OrderbookInputContractTest)에 그대로 둔다.</p>
 */
@DisplayName("신규 실자금 생성 — 서버 입력 키 거절(최소안A)")
class ReservedInputCreateGuardTest extends IntegrationTestBase {

    private static final String OBI = "ORDERBOOK_IMBALANCE";
    private static final String COIN = "KRW-XRP";
    /** 오류 응답에 값 원문이 새지 않는지 보는 표지. */
    private static final String SENTINEL = "SENTINEL-VALUE-7f3a";
    private static final String LIVE_URL = "/api/v1/trading/sessions";
    private static final String DYN_URL = "/api/v1/dynamic-sessions";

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
    @SpyBean private CapitalReservationService capitalReservationService;
    @SpyBean private RiskManagementService riskManagementService;

    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();

    @BeforeEach
    void setUp() {
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRisk();
        doReturn(com.cryptoautotrader.core.risk.RiskCheckResult.approve()).when(riskManagementService).checkRealLossGuard();
        clearInvocations(capitalReservationService, portfolioSyncService, upbitRestClient, upbitOrderClient);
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

    // ── 요청 ──────────────────────────────────────────────────────────

    private Map<String, Object> liveBody(Map<String, Object> params) {
        Map<String, Object> body = new HashMap<>();
        body.put("strategyType", OBI);
        body.put("coinPair", COIN);
        body.put("timeframe", "H1");
        body.put("initialCapital", 10000);
        if (params != null) body.put("strategyParams", params);
        return body;
    }

    private Map<String, Object> dynBody(String mode, Map<String, Object> params) {
        Map<String, Object> body = new HashMap<>();
        body.put("strategyType", OBI);
        body.put("timeframe", "H1");
        body.put("initialCapital", 10000);
        body.put("tradingMode", mode);
        if (params != null) body.put("strategyParams", params);
        return body;
    }

    /** 응답 본문(JSON). 상태 코드는 기존 계약 그대로 둔다 — LIVE 는 전역 처리기 400, DYNAMIC 은 컨트롤러 200+실패. */
    private JsonNode post(String url, Map<String, Object> body) throws Exception {
        String res = mockMvc.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post(url)
                        .contentType(MediaType.APPLICATION_JSON).content(objectMapper.writeValueAsString(body)))
                .andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
        return objectMapper.readTree(res);
    }

    private Long created(JsonNode r, List<Long> ids) {
        assertThat(r.get("success").asBoolean()).as("생성 응답: %s", r).isTrue();
        Long id = r.get("data").get("id").asLong();
        ids.add(id);
        return id;
    }

    /** 거절 공통 단언: 실패 응답·키 이름 포함·값 원문 없음·행 0·계좌/배정/거래소 호출 0. */
    private void assertRejectedWithoutSideEffect(JsonNode r, String expectedCode, long liveBefore, long dynBefore,
                                                 String... keys) {
        System.out.println("[RIG] " + r);
        assertThat(r.get("success").asBoolean()).as("거절되어야 한다: %s", r).isFalse();
        assertThat(r.get("error").get("code").asText()).isEqualTo(expectedCode);
        String msg = r.get("error").get("message").asText();
        for (String k : keys) assertThat(msg).contains(k);
        assertThat(msg).doesNotContain(SENTINEL);
        assertThat(liveRepo.count()).as("LIVE 행 불변").isEqualTo(liveBefore);
        assertThat(dynamicRepo.count()).as("DYNAMIC 행 불변").isEqualTo(dynBefore);
        verifyNoInteractions(portfolioSyncService);
        verifyNoInteractions(capitalReservationService);
        verifyNoInteractions(upbitRestClient);
        verifyNoInteractions(upbitOrderClient);
    }

    // ── 1. 거절: 두 실자금 생성 경로 × 다섯 키 ──────────────────────────

    @ParameterizedTest(name = "LIVE {0}")
    @ValueSource(strings = {"bidVolume", "askVolume", "coinPair", "timeframe", "sessionStartedAt"})
    @DisplayName("LIVE 생성 — 서버 입력 키 하나가 있으면 저장·동기화·배정 전에 거절")
    void liveRejectsEachReservedKey(String key) throws Exception {
        long l0 = liveRepo.count(), d0 = dynamicRepo.count();
        Map<String, Object> p = new HashMap<>();
        p.put(key, SENTINEL);
        assertRejectedWithoutSideEffect(post(LIVE_URL, liveBody(p)), "BAD_REQUEST", l0, d0, key);
    }

    @ParameterizedTest(name = "DYNAMIC REAL {0}")
    @ValueSource(strings = {"bidVolume", "askVolume", "coinPair", "timeframe", "sessionStartedAt"})
    @DisplayName("DYNAMIC REAL 생성 — 서버 입력 키 하나가 있으면 저장·동기화·배정 전에 거절")
    void dynamicRealRejectsEachReservedKey(String key) throws Exception {
        long l0 = liveRepo.count(), d0 = dynamicRepo.count();
        Map<String, Object> p = new HashMap<>();
        p.put(key, SENTINEL);
        assertRejectedWithoutSideEffect(post(DYN_URL, dynBody("REAL", p)), "INVALID_REQUEST", l0, d0, key);
    }

    @Test
    @DisplayName("값이 null·0 이어도 키가 있으면 거절 — 두 경로")
    void rejectsNullAndZeroValues() throws Exception {
        long l0 = liveRepo.count(), d0 = dynamicRepo.count();
        Map<String, Object> nul = new HashMap<>();
        nul.put("bidVolume", null);
        assertRejectedWithoutSideEffect(post(LIVE_URL, liveBody(nul)), "BAD_REQUEST", l0, d0, "bidVolume");
        assertRejectedWithoutSideEffect(post(DYN_URL, dynBody("REAL", nul)), "INVALID_REQUEST", l0, d0, "bidVolume");
        Map<String, Object> zero = Map.of("askVolume", 0, "sessionStartedAt", 0);
        assertRejectedWithoutSideEffect(post(LIVE_URL, liveBody(zero)), "BAD_REQUEST", l0, d0, "askVolume", "sessionStartedAt");
        assertRejectedWithoutSideEffect(post(DYN_URL, dynBody("REAL", zero)), "INVALID_REQUEST", l0, d0, "askVolume", "sessionStartedAt");
    }

    @Test
    @DisplayName("키 여러 개 + 정상 전략 옵션이 섞여도 거절하고, 오류에는 거절 키 이름을 고정 순서로 모두 적는다")
    void rejectsMultipleKeysListingAllInFixedOrder() throws Exception {
        long l0 = liveRepo.count(), d0 = dynamicRepo.count();
        Map<String, Object> p = new LinkedHashMap<>();
        p.put("sessionStartedAt", SENTINEL);
        p.put("imbalanceThreshold", 0.6);
        p.put("coinPair", "KRW-BTC");
        p.put("askVolume", 1);
        p.put("bidVolume", 2);
        p.put("timeframe", "M1");
        Map<String, JsonNode> byCode = new LinkedHashMap<>();
        byCode.put("BAD_REQUEST", post(LIVE_URL, liveBody(p)));
        byCode.put("INVALID_REQUEST", post(DYN_URL, dynBody("REAL", p)));
        for (Map.Entry<String, JsonNode> e : byCode.entrySet()) {
            JsonNode r = e.getValue();
            assertRejectedWithoutSideEffect(r, e.getKey(), l0, d0);
            assertThat(r.get("error").get("message").asText())
                    .contains("[bidVolume, askVolume, coinPair, timeframe, sessionStartedAt]")
                    .doesNotContain("imbalanceThreshold").doesNotContain("KRW-BTC");
        }
    }

    @Test
    @DisplayName("서비스 직접 호출도 같은 검증 — IllegalArgumentException, 행·호출 0")
    void serviceLevelRejects() {
        long l0 = liveRepo.count(), d0 = dynamicRepo.count();
        var live = new com.cryptoautotrader.api.dto.LiveTradingStartRequest();
        live.setStrategyType(OBI);
        live.setCoinPair(COIN);
        live.setTimeframe("H1");
        live.setInitialCapital(new BigDecimal("10000"));
        live.setStrategyParams(Map.of("bidVolume", 1));
        org.assertj.core.api.Assertions.assertThatThrownBy(() -> liveTradingService.createSession(live))
                .isInstanceOf(IllegalArgumentException.class).hasMessageContaining("bidVolume");
        var dyn = new com.cryptoautotrader.api.dto.DynamicSessionRequest();
        dyn.setStrategyType(OBI);
        dyn.setTimeframe("H1");
        dyn.setInitialCapital(new BigDecimal("10000"));
        dyn.setTradingMode("REAL");
        dyn.setStrategyParams(Map.of("coinPair", "KRW-BTC"));
        org.assertj.core.api.Assertions.assertThatThrownBy(() -> dynamicTradingService.createSession(dyn))
                .isInstanceOf(IllegalArgumentException.class).hasMessageContaining("coinPair");
        assertThat(liveRepo.count()).isEqualTo(l0);
        assertThat(dynamicRepo.count()).isEqualTo(d0);
        verifyNoInteractions(portfolioSyncService, capitalReservationService, upbitRestClient, upbitOrderClient);
    }

    // ── 2. 대조군: 바뀌지 않아야 하는 것 ───────────────────────────────

    /** Phase 1 승격 관문: ORDERBOOK_IMBALANCE(EXPERIMENTAL) 실자금 대조군 생성 시 명시적 동의 플래그를 붙인다. */
    private static Map<String, Object> allowExperimental(Map<String, Object> body) {
        body.put("allowExperimentalLive", true);
        return body;
    }

    @Test
    @DisplayName("대조 — 키 없는 정상 실자금 요청(임계·기간·maxEntries)은 기존대로 생성되고 배정 검사를 지난다")
    void normalRealRequestsStillCreate() throws Exception {
        Map<String, Object> liveOpts = Map.of("imbalanceThreshold", 0.6, "lookback", 5, "maxEntries", 1);
        Long live = created(post(LIVE_URL, allowExperimental(liveBody(liveOpts))), liveIds);
        assertThat(liveRepo.findById(live).orElseThrow().getStrategyParams()).containsAllEntriesOf(liveOpts);
        Map<String, Object> dynOpts = Map.of("imbalanceThreshold", 0.6, "lookback", 5);
        Long dyn = created(post(DYN_URL, allowExperimental(dynBody("REAL", dynOpts))), dynIds);
        assertThat(dynamicRepo.findById(dyn).orElseThrow().getStrategyParams()).containsAllEntriesOf(dynOpts);
        Long none = created(post(DYN_URL, allowExperimental(dynBody("REAL", null))), dynIds);
        assertThat(dynamicRepo.findById(none).orElseThrow().getTradingMode()).isEqualTo("REAL");
        verify(capitalReservationService, atLeastOnce()).checkSessionAllocation(any(), any(), any(), any());
    }

    @Test
    @DisplayName("대조 — 최상위가 아닌 중첩 키는 검사하지 않는다(범위: 최상위 strategyParams)")
    void nestedKeyIsOutOfScope() throws Exception {
        Map<String, Object> p = Map.of("note", Map.of("bidVolume", 1));
        created(post(DYN_URL, allowExperimental(dynBody("REAL", p))), dynIds);
    }

    @Test
    @DisplayName("대조 — DYNAMIC PAPER 는 기존 입력(bid/ask·문맥 키)을 그대로 받아 저장한다(이번 범위 밖)")
    void paperKeepsExistingInputs() throws Exception {
        Map<String, Object> p = Map.of("bidVolume", 100, "askVolume", 900.5, "coinPair", "KRW-BTC",
                "timeframe", "M1", "sessionStartedAt", 1);
        Long id = created(post(DYN_URL, dynBody("PAPER", p)), dynIds);
        assertThat(dynamicRepo.findById(id).orElseThrow().getStrategyParams()).containsKeys(p.keySet().toArray(String[]::new));
        verifyNoInteractions(capitalReservationService);
    }

    // ── 3. 문맥 키 덮어쓰기 경로 직접 확인(기존 경로 — 이 후보가 고치지 않는다) ──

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

    /** 등록된 호가 전략을 같은 이름의 감시 사본으로 잠시 바꿔 평가 입력 params 를 붙잡는다. 끝나면 원래 인스턴스로 되돌린다. */
    @SuppressWarnings("unchecked")
    private Map<String, Object> captureEvalParams(Runnable evaluation) {
        Strategy original = StrategyRegistry.get(OBI);
        Strategy spy = Mockito.spy(original);
        StrategyRegistry.register(spy);
        try {
            evaluation.run();
            ArgumentCaptor<Map<String, Object>> cap = ArgumentCaptor.forClass(Map.class);
            verify(spy, atLeastOnce()).evaluate(any(), cap.capture());
            return cap.getValue();
        } finally {
            StrategyRegistry.register(original);
        }
    }

    @Test
    @DisplayName("문맥 키 — DYNAMIC(PAPER 생성) 저장값 coinPair·timeframe 이 엔진 값을 이긴다(기존 경로 확인)")
    void dynamicStoredContextKeysWin() throws Exception {
        Long id = created(post(DYN_URL, dynBody("PAPER", Map.of("coinPair", "KRW-BTC", "timeframe", "M1"))), dynIds);
        DynamicSessionEntity s = dynamicRepo.findById(id).orElseThrow();
        s.setStatus("RUNNING");
        s.setStartedAt(Instant.now());
        s.setWatchlistJson("[\"" + COIN + "\"]");
        s.setWatchlistRefreshedAt(Instant.now());
        dynamicRepo.saveAndFlush(s);
        when(marketDataSyncService.fetchWithCache(anyString(), anyString(), anyInt())).thenReturn(candles());
        Map<String, Object> p = captureEvalParams(() -> dynamicTradingService.processScanningTick(dynamicRepo.findById(id).orElseThrow()));
        System.out.println("[RIG] DYNAMIC evalParams coinPair=" + p.get("coinPair") + " timeframe=" + p.get("timeframe"));
        assertThat(p.get("coinPair")).as("스캔 코인 %s 가 아니라 저장값", COIN).isEqualTo("KRW-BTC");
        assertThat(p.get("timeframe")).isEqualTo("M1");
    }

    @Test
    @DisplayName("문맥 키 — 저장값이 있는 기존 LIVE 세션(직접 적재)은 엔진 coinPair·timeframe·sessionStartedAt 이 이긴다")
    void liveEngineContextKeysWin() throws Exception {
        Instant started = Instant.now().truncatedTo(ChronoUnit.SECONDS);
        LiveTradingSessionEntity s = LiveTradingSessionEntity.builder()
                .strategyType(OBI).coinPair(COIN).timeframe("H1")
                .initialCapital(new BigDecimal("10000")).availableKrw(new BigDecimal("10000")).totalAssetKrw(new BigDecimal("10000"))
                .strategyParams(new HashMap<>(Map.of("coinPair", "KRW-BTC", "timeframe", "M1", "sessionStartedAt", 1)))
                .status("RUNNING").startedAt(started).build();
        Long id = liveRepo.saveAndFlush(s).getId();
        liveIds.add(id);
        jdbc.update("DELETE FROM market_data_cache WHERE coin_pair = ? AND timeframe = 'H1'", COIN);
        candleDataRepository.saveAll(candles().stream().map(c -> com.cryptoautotrader.api.entity.MarketDataCacheEntity.builder()
                .time(c.getTime()).coinPair(COIN).timeframe("H1")
                .open(c.getOpen()).high(c.getHigh()).low(c.getLow()).close(c.getClose()).volume(c.getVolume())
                .build()).toList());
        when(upbitRestClient.getOrderbook(COIN)).thenThrow(new RuntimeException("시험 — 호가 조회 안 함"));
        Object target = AopTestUtils.getUltimateTargetObject(liveTradingService);
        Map<String, Object> p = captureEvalParams(() ->
                ReflectionTestUtils.invokeMethod(target, "evaluateAndExecuteSession", liveRepo.findById(id).orElseThrow()));
        System.out.println("[RIG] LIVE evalParams coinPair=" + p.get("coinPair") + " timeframe=" + p.get("timeframe")
                + " sessionStartedAt=" + p.get("sessionStartedAt"));
        assertThat(p.get("coinPair")).isEqualTo(COIN);
        assertThat(p.get("timeframe")).isEqualTo("H1");
        assertThat(p.get("sessionStartedAt")).isEqualTo(started.toEpochMilli());
    }
}
