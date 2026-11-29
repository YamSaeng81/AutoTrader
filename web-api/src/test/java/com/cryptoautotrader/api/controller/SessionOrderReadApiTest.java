package com.cryptoautotrader.api.controller;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.fasterxml.jackson.databind.JsonNode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

/**
 * 읽기 API 1단계 — 세션 주문 응답의 허용 필드 DTO, LIVE/DYNAMIC 종류 격리, 페이지 경계, 원값 전달 (H2, 직접 경계 시험).
 *
 * <ul>
 *   <li>금지 필드는 <b>키 이름과 내용</b>을 모두 본다. 원문에는 토큰 비슷한 가짜 값(실제 인증값·실제 거래소 원문 아님)을 넣는다.</li>
 *   <li>같은 숫자 ID 의 LIVE 세션과 DYNAMIC 세션을 실제로 만든다(DYNAMIC 행 ID 를 LIVE ID 로 바꾼다).</li>
 *   <li>LIVE 는 기존 {@code ApiResponse<Page<…>>} 모양을 유지한다 — {@code data} 의 키 집합을 Spring PageImpl 의 것과 대조한다.</li>
 * </ul>
 */
@DisplayName("읽기 API 1단계 — 주문 DTO 누출 0·종류 격리·페이지 경계·세션 없음·NULL/UNKNOWN/정정 원값·결정적 정렬·인증")
class SessionOrderReadApiTest extends IntegrationTestBase {

    /** 가짜 원문 — 응답 어디에도 나오면 안 된다. */
    private static final String FAKE_RESPONSE_JSON =
            "{\"uuid\":\"FIXTURE-RESP-UUID-7f3a\",\"access_key\":\"FAKE-ACCESS-KEY-FIXTURE\","
                    + "\"token\":\"eyJhbGciOiJIUzI1NiJ9.FIXTUREPAYLOAD.FIXTURESIG\"}";
    private static final String FAKE_CLIENT_ID = "cli-FIXTURE-SECRET-0001";
    private static final String FAKE_OWNER = "owner-FIXTURE-SECRET-host-4242";
    private static final String FAKE_FAILED = "upbit 400 {\"error\":{\"name\":\"FIXTURE_RAW_ERROR\",\"message\":\"raw-exchange-text\"}}";
    private static final String FAKE_EXCHANGE_ID = "FIXTURE-EXCH-0000-9b1c2d3e4f5a";
    private static final List<String> SECRET_CONTENTS = List.of(
            "FIXTURE-RESP-UUID", "FAKE-ACCESS-KEY", "eyJhbGciOiJIUzI1NiJ9", "FIXTUREPAYLOAD", "FIXTURESIG",
            FAKE_CLIENT_ID, FAKE_OWNER, "FIXTURE_RAW_ERROR", "raw-exchange-text", "FIXTURE-EXCH-0000-9b1c2d");

    /** 허용 필드 — 이 집합과 정확히 같아야 한다(추가·누락 모두 실패). */
    private static final Set<String> ALLOWED = new TreeSet<>(List.of(
            "id", "sessionKind", "sessionId", "positionId", "coinPair", "side", "orderType", "state",
            "price", "quantity", "filledQuantity", "reservedKrw", "executedFunds",
            "appliedExecutedFunds", "appliedPaidFee", "reportedExecutedFunds", "reportedPaidFee",
            "reportedExecutedVolume", "reportedState", "feeSource", "fillPriceSource",
            "fillAccountingPending", "settlementFinal", "failureCode", "hasFailedReason", "unknownReason",
            "signalReason", "hasExchangeOrderId", "exchangeOrderIdTail",
            "createdAt", "intentCommittedAt", "claimedAt", "submittedAt", "filledAt", "cancelledAt",
            "cancelRequestedAt", "cancelConfirmedAt", "sellAppliedAt", "reportedObservedAt"));
    private static final Set<String> FORBIDDEN_KEYS = Set.of(
            "responseJson", "clientOrderId", "intentOwner", "failedReason", "exchangeOrderId",
            "settlementNextCheckAt", "settlementAttempts", "settlementVersion", "unknownProbeCount", "unknownProbedAt",
            "cancelCheckedAt", "signalPrice");
    /** Spring Data PageImpl 직렬화 키 — 기존 LIVE 응답 모양. */
    private static final Set<String> PAGE_KEYS = new TreeSet<>(List.of(
            "content", "pageable", "last", "totalPages", "totalElements", "first", "size", "number", "sort",
            "numberOfElements", "empty"));

    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private OrderRepository orderRepository;
    @Autowired private JdbcTemplate jdbc;
    /** 보안 필터가 걸린 MockMvc — 인증 확인용(부모의 mockMvc 는 토큰 헤더를 자동으로 붙이고 필터 없이 만든다). */
    @Autowired private MockMvc securedMvc;

    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();
    private final List<Long> orderIds = new ArrayList<>();
    private final Instant t0 = Instant.now().minus(2, ChronoUnit.HOURS).truncatedTo(ChronoUnit.SECONDS);

    @BeforeEach
    @AfterEach
    void cleanup() {
        for (Long id : orderIds) jdbc.update("DELETE FROM \"order\" WHERE id = ?", id);
        for (Long id : liveIds) jdbc.update("DELETE FROM live_trading_session WHERE id = ?", id);
        for (Long id : dynIds) jdbc.update("DELETE FROM dynamic_session WHERE id = ?", id);
        orderIds.clear();
        liveIds.clear();
        dynIds.clear();
    }

    // ── 도우미 ────────────────────────────────────────────────────────────────

    private Long live() {
        LiveTradingSessionEntity s = liveRepo.saveAndFlush(LiveTradingSessionEntity.builder()
                .sessionType("REAL").strategyType("DAILY_SMA20").coinPair("KRW-BTC").timeframe("H1")
                .initialCapital(new BigDecimal("100000")).availableKrw(new BigDecimal("100000"))
                .totalAssetKrw(new BigDecimal("100000")).investRatio(new BigDecimal("0.1000")).status("RUNNING")
                .stopLossPct(new BigDecimal("3.0")).maxHoldHours(LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS).build());
        liveIds.add(s.getId());
        return s.getId();
    }

    private Long dynamic(String mode) {
        Long id = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MTF_BTC").timeframe("H1")
                .initialCapital(new BigDecimal("100000.00")).availableKrw(new BigDecimal("100000.00"))
                .totalAssetKrw(new BigDecimal("100000.00")).investRatio(new BigDecimal("0.8000"))
                .stopLossPct(new BigDecimal("5.00")).status("RUNNING").scanState("SCANNING").tradingMode(mode)
                .maxCandidateSize(30).targetWatchSize(10).minAtrPct(new BigDecimal("0.5000"))
                .maxSpreadPct(new BigDecimal("0.1000")).watchlistRefreshMin(60).build()).getId();
        dynIds.add(id);
        return id;
    }

    /** 같은 숫자 ID 의 LIVE·DYNAMIC 세션을 실제로 만든다 — 두 행을 양쪽 표 모두에 없는 같은 ID 로 옮긴다. */
    private Long collidingPair(String dynamicMode) {
        Long l = live();
        Long d = dynamic(dynamicMode);
        Long maxLive = jdbc.queryForObject("SELECT COALESCE(MAX(id), 0) FROM live_trading_session", Long.class);
        Long maxDyn = jdbc.queryForObject("SELECT COALESCE(MAX(id), 0) FROM dynamic_session", Long.class);
        Long same = Math.max(maxLive, maxDyn) + 1000;
        jdbc.update("UPDATE live_trading_session SET id = ? WHERE id = ?", same, l);
        jdbc.update("UPDATE dynamic_session SET id = ? WHERE id = ?", same, d);
        liveIds.remove(l);
        liveIds.add(same);
        dynIds.remove(d);
        dynIds.add(same);
        return same;
    }

    private OrderEntity.OrderEntityBuilder base(String kind, Long sid, String side, String state) {
        return OrderEntity.builder().sessionKind(kind).sessionId(sid).coinPair("KRW-BTC").side(side).orderType("MARKET")
                .quantity(new BigDecimal("10000")).state(state).createdAt(t0).signalReason("시험 사유 " + kind);
    }

    private Long save(OrderEntity.OrderEntityBuilder b) {
        Long id = orderRepository.saveAndFlush(b.build()).getId();
        orderIds.add(id);
        return id;
    }

    /** 가짜 원문을 모두 채운 행 — 누출 검사용. */
    private Long secretRow(String kind, Long sid) {
        return save(base(kind, sid, "BUY", "FAILED").responseJson(FAKE_RESPONSE_JSON).clientOrderId(FAKE_CLIENT_ID + kind + sid)
                .intentOwner(FAKE_OWNER).failedReason(FAKE_FAILED).exchangeOrderId(FAKE_EXCHANGE_ID).failureCode("EXCHANGE_REJECTED"));
    }

    private JsonNode getJson(String url, int expectStatus) throws Exception {
        MvcResult r = mockMvc.perform(get(url)).andReturn();
        assertThat(r.getResponse().getStatus()).as(url).isEqualTo(expectStatus);
        String body = r.getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
        return objectMapper.readTree(body);
    }

    private String body(String url) throws Exception {
        return mockMvc.perform(get(url)).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
    }

    private static Set<String> keys(JsonNode n) {
        Set<String> out = new TreeSet<>();
        for (Iterator<String> it = n.fieldNames(); it.hasNext(); ) out.add(it.next());
        return out;
    }

    private static List<Long> ids(JsonNode content) {
        List<Long> out = new ArrayList<>();
        content.forEach(n -> out.add(n.get("id").asLong()));
        return out;
    }

    private static void assertNoSecrets(String body) {
        for (String s : SECRET_CONTENTS) assertThat(body).as("응답에 원문 조각 '%s'", s).doesNotContain(s);
    }

    private static void assertRowKeys(JsonNode content) {
        assertThat(content.size()).isPositive();
        for (JsonNode row : content) {
            Set<String> k = keys(row);
            assertThat(k).as("허용 필드 정확히 일치").isEqualTo(ALLOWED);
            assertThat(k).doesNotContainAnyElementsOf(FORBIDDEN_KEYS);
        }
    }

    // ── ① DTO 누출 ────────────────────────────────────────────────────────────

    @Test
    @DisplayName("① LIVE·DYNAMIC 응답에 금지 키 0·가짜 원문 내용 0, 거래소 주문번호는 끝 6자리만, 실패 원문은 존재 여부만")
    void noLeak() throws Exception {
        Long l = live();
        Long d = dynamic("REAL");
        secretRow("LIVE", l);
        secretRow("DYNAMIC", d);

        for (String url : List.of("/api/v1/trading/sessions/" + l + "/orders", "/api/v1/dynamic-sessions/" + d + "/orders")) {
            String body = body(url);
            assertNoSecrets(body);
            JsonNode root = objectMapper.readTree(body);
            assertThat(root.get("success").asBoolean()).isTrue();
            JsonNode content = root.get("data").get("content");
            assertRowKeys(content);
            JsonNode row = content.get(0);
            assertThat(row.get("exchangeOrderIdTail").asText()).isEqualTo("…3e4f5a");
            assertThat(row.get("hasExchangeOrderId").asBoolean()).isTrue();
            assertThat(row.get("hasFailedReason").asBoolean()).isTrue();
            assertThat(row.get("failureCode").asText()).isEqualTo("EXCHANGE_REJECTED");
        }
    }

    // ── ② LIVE 모양 보존 ──────────────────────────────────────────────────────

    @Test
    @DisplayName("② LIVE 는 ApiResponse<Page> 모양 그대로(data 키 = PageImpl 키), 기본 size 20·page 0, totalElements 원값")
    void liveShapePreserved() throws Exception {
        Long l = live();
        for (int i = 0; i < 3; i++) save(base("LIVE", l, "BUY", "FILLED"));
        JsonNode root = getJson("/api/v1/trading/sessions/" + l + "/orders", 200);
        assertThat(keys(root)).containsExactlyInAnyOrder("success", "data");
        JsonNode data = root.get("data");
        assertThat(keys(data)).isEqualTo(PAGE_KEYS);
        assertThat(data.get("totalElements").asLong()).isEqualTo(3);
        assertThat(data.get("size").asInt()).isEqualTo(20);
        assertThat(data.get("number").asInt()).isZero();
        assertRowKeys(data.get("content"));
    }

    // ── ③ 같은 숫자 ID 의 종류 격리 ────────────────────────────────────────────

    @Test
    @DisplayName("③ 같은 숫자 ID 의 LIVE·DYNAMIC 세션: 각 GET 은 자기 종류 행만, PAPER 세션은 DYN_PAPER 만")
    void kindIsolation() throws Exception {
        Long l = collidingPair("REAL");                // LIVE#l 과 DYNAMIC#l 이 둘 다 존재
        Long d = l;
        assertThat(liveRepo.existsById(l)).isTrue();
        assertThat(dynamicRepo.existsById(d)).isTrue();
        Long p = dynamic("PAPER");
        Long liveA = save(base("LIVE", l, "BUY", "FILLED"));
        Long liveB = save(base("LIVE", l, "SELL", "FILLED"));
        Long dynA = save(base("DYNAMIC", d, "BUY", "FILLED"));
        Long dynPaperOnL = save(base("DYN_PAPER", l, "BUY", "FILLED"));   // 같은 숫자, 다른 모드 — 어디에도 섞이면 안 됨
        Long paperA = save(base("DYN_PAPER", p, "BUY", "FILLED"));
        Long dynOnP = save(base("DYNAMIC", p, "BUY", "FILLED"));          // PAPER 세션 ID 의 DYNAMIC 행 — PAPER 조회에 섞이면 안 됨

        JsonNode liveData = getJson("/api/v1/trading/sessions/" + l + "/orders", 200).get("data");
        assertThat(ids(liveData.get("content"))).containsExactlyInAnyOrder(liveA, liveB);
        liveData.get("content").forEach(n -> assertThat(n.get("sessionKind").asText()).isEqualTo("LIVE"));

        JsonNode dyn = getJson("/api/v1/dynamic-sessions/" + d + "/orders", 200).get("data");
        assertThat(dyn.get("sessionKind").asText()).isEqualTo("DYNAMIC");
        assertThat(dyn.get("sessionId").asLong()).isEqualTo(l);
        assertThat(dyn.get("tradingMode").asText()).isEqualTo("REAL");
        assertThat(ids(dyn.get("content"))).containsExactly(dynA);
        assertThat(dyn.get("page").get("totalElements").asLong()).isEqualTo(1);

        JsonNode paper = getJson("/api/v1/dynamic-sessions/" + p + "/orders", 200).get("data");
        assertThat(paper.get("sessionKind").asText()).isEqualTo("DYN_PAPER");
        assertThat(paper.get("tradingMode").asText()).isEqualTo("PAPER");
        assertThat(ids(paper.get("content"))).containsExactly(paperA);
        assertThat(ids(paper.get("content"))).doesNotContain(dynOnP, dynPaperOnL);
    }

    // ── ④ 페이지 경계·세션 없음 ────────────────────────────────────────────────

    @Test
    @DisplayName("④ page 음수·size 0/101·허용 밖 정렬은 거절(LIVE 400, DYNAMIC INVALID_REQUEST), 범위 밖 page 는 빈 내용+원래 총계, 세션 없음은 NOT_FOUND")
    void pageBoundsAndMissing() throws Exception {
        Long l = live();
        Long d = dynamic("REAL");
        for (int i = 0; i < 3; i++) {
            save(base("LIVE", l, "BUY", "FILLED"));
            save(base("DYNAMIC", d, "BUY", "FILLED"));
        }
        String lu = "/api/v1/trading/sessions/" + l + "/orders";
        String du = "/api/v1/dynamic-sessions/" + d + "/orders";
        for (String q : List.of("?page=-1", "?size=0", "?size=101", "?sort=price,desc", "?sort=createdAt,up", "?sort=id,asc,x")) {
            JsonNode le = getJson(lu + q, 400);
            assertThat(le.get("success").asBoolean()).as(q).isFalse();
            assertThat(le.has("data")).as(q).isFalse();
            JsonNode de = getJson(du + q, 200);
            assertThat(de.get("success").asBoolean()).as(q).isFalse();
            assertThat(de.get("error").get("code").asText()).as(q).isEqualTo("INVALID_REQUEST");
            assertThat(de.has("data")).as(q).isFalse();
        }
        // 경계 안: size 100 허용, size 1 은 1건 + 총계 3
        assertThat(getJson(lu + "?size=100", 200).get("data").get("content").size()).isEqualTo(3);
        JsonNode one = getJson(du + "?size=1", 200).get("data");
        assertThat(one.get("content").size()).isEqualTo(1);
        assertThat(one.get("page").get("totalElements").asLong()).isEqualTo(3);
        assertThat(one.get("page").get("totalPages").asInt()).isEqualTo(3);
        // 범위 밖 page — 오류가 아니라 빈 내용, 총계는 원값
        JsonNode far = getJson(lu + "?page=50", 200).get("data");
        assertThat(far.get("content").size()).isZero();
        assertThat(far.get("totalElements").asLong()).isEqualTo(3);
        JsonNode farD = getJson(du + "?page=50", 200).get("data");
        assertThat(farD.get("content").size()).isZero();
        assertThat(farD.get("page").get("totalElements").asLong()).isEqualTo(3);

        // 세션 없음 — 빈 목록이 아니다
        long missingLive = l + 100000;
        long missingDyn = d + 100000;
        JsonNode nl = getJson("/api/v1/trading/sessions/" + missingLive + "/orders", 404);
        assertThat(nl.get("success").asBoolean()).isFalse();
        assertThat(nl.has("data")).isFalse();
        JsonNode nd = getJson("/api/v1/dynamic-sessions/" + missingDyn + "/orders", 200);
        assertThat(nd.get("success").asBoolean()).isFalse();
        assertThat(nd.get("error").get("code").asText()).isEqualTo("NOT_FOUND");
        assertThat(nd.has("data")).isFalse();
    }

    // ── ⑤ NULL·UNKNOWN·부분 체결·반영 대기·정정 원값 ───────────────────────────

    @Test
    @DisplayName("⑤ NULL 은 키가 있고 null, UNKNOWN·반영 대기·부분 체결 취소·보고≠반영·settlementFinal=false 가 원값 그대로")
    void rawStates() throws Exception {
        Long d = dynamic("REAL");
        Long unknown = save(base("DYNAMIC", d, "BUY", "UNKNOWN").intentCommittedAt(t0).claimedAt(t0)
                .unknownReason("식별자 조회 3회 실패(시험)"));
        Long pending = save(base("DYNAMIC", d, "BUY", "FILLED").fillAccountingPending(true)
                .reportedExecutedFunds(new BigDecimal("5000")).reportedPaidFee(new BigDecimal("2.5")));
        Long partialCancel = save(base("DYNAMIC", d, "BUY", "CANCELLED").filledQuantity(new BigDecimal("0.00005"))
                .cancelRequestedAt(t0.plusSeconds(5)).cancelConfirmedAt(t0.plusSeconds(9))
                .reportedExecutedVolume(new BigDecimal("0.00005")));
        Long corrected = save(base("DYNAMIC", d, "BUY", "FILLED")
                .appliedExecutedFunds(new BigDecimal("10000")).appliedPaidFee(new BigDecimal("5"))
                .reportedExecutedFunds(new BigDecimal("10010")).reportedPaidFee(new BigDecimal("5.005")).feeSource("REPORTED"));
        Long nulls = save(base("DYNAMIC", d, "BUY", "SUBMITTED").price(null));
        jdbc.update("UPDATE \"order\" SET filled_quantity = NULL WHERE id = ?", nulls);   // @PrePersist 가 0 으로 채우는 값을 NULL 로

        JsonNode content = getJson("/api/v1/dynamic-sessions/" + d + "/orders?sort=id,asc", 200).get("data").get("content");
        assertThat(ids(content)).containsExactly(unknown, pending, partialCancel, corrected, nulls);

        JsonNode u = content.get(0);
        assertThat(u.get("state").asText()).isEqualTo("UNKNOWN");
        assertThat(u.get("unknownReason").asText()).isEqualTo("식별자 조회 3회 실패(시험)");
        assertThat(u.get("submittedAt").isNull()).isTrue();
        assertThat(u.get("intentCommittedAt").isNull()).isFalse();

        JsonNode pd = content.get(1);
        assertThat(pd.get("fillAccountingPending").asBoolean()).isTrue();
        assertThat(pd.get("appliedExecutedFunds").isNull()).as("반영 대기 — 반영값 NULL 을 0 으로 채우지 않음").isTrue();
        assertThat(pd.get("reportedExecutedFunds").decimalValue()).isEqualByComparingTo("5000");

        JsonNode pc = content.get(2);
        assertThat(pc.get("state").asText()).isEqualTo("CANCELLED");
        assertThat(pc.get("filledQuantity").decimalValue()).isEqualByComparingTo("0.00005");
        assertThat(pc.get("cancelConfirmedAt").isNull()).isFalse();

        JsonNode cr = content.get(3);
        assertThat(cr.get("appliedExecutedFunds").decimalValue()).isEqualByComparingTo("10000");
        assertThat(cr.get("reportedExecutedFunds").decimalValue()).isEqualByComparingTo("10010");
        assertThat(cr.get("settlementFinal").isBoolean()).isTrue();
        assertThat(cr.get("settlementFinal").asBoolean()).as("확정 표시 없음 — 원값 false").isFalse();

        JsonNode n = content.get(4);
        assertThat(n.has("price")).isTrue();
        assertThat(n.get("price").isNull()).isTrue();
        assertThat(n.has("filledQuantity")).isTrue();
        assertThat(n.get("filledQuantity").isNull()).as("NULL 체결 수량을 0 으로 바꾸지 않음").isTrue();
        assertThat(n.get("exchangeOrderIdTail").isNull()).isTrue();
        assertThat(n.get("hasExchangeOrderId").asBoolean()).isFalse();
        assertThat(n.get("hasFailedReason").asBoolean()).isFalse();
    }

    // ── ⑥ 결정적 정렬 ─────────────────────────────────────────────────────────

    @Test
    @DisplayName("⑥ 같은 createdAt 은 id 로 끊는다 — 기본 desc, asc, id 키, 페이지를 넘겨도 중복·누락 없음")
    void deterministicOrder() throws Exception {
        Long l = live();
        List<Long> made = new ArrayList<>();
        for (int i = 0; i < 5; i++) made.add(save(base("LIVE", l, "BUY", "FILLED")));   // 모두 같은 createdAt
        Long newer = save(base("LIVE", l, "BUY", "FILLED").createdAt(t0.plusSeconds(60)));
        List<Long> sameAsc = new ArrayList<>(made);
        List<Long> sameDesc = new ArrayList<>(made);
        java.util.Collections.reverse(sameDesc);

        List<Long> expectDesc = new ArrayList<>(List.of(newer));
        expectDesc.addAll(sameDesc);
        String lu = "/api/v1/trading/sessions/" + l + "/orders";
        assertThat(ids(getJson(lu, 200).get("data").get("content"))).containsExactlyElementsOf(expectDesc);

        List<Long> expectAsc = new ArrayList<>(sameAsc);
        expectAsc.add(newer);
        assertThat(ids(getJson(lu + "?sort=createdAt,asc", 200).get("data").get("content"))).containsExactlyElementsOf(expectAsc);
        assertThat(ids(getJson(lu + "?sort=id,desc", 200).get("data").get("content")))
                .containsExactlyElementsOf(List.of(newer, sameDesc.get(0), sameDesc.get(1), sameDesc.get(2), sameDesc.get(3), sameDesc.get(4)));

        List<Long> paged = new ArrayList<>();
        for (int pg = 0; pg < 3; pg++) paged.addAll(ids(getJson(lu + "?size=2&page=" + pg, 200).get("data").get("content")));
        assertThat(paged).containsExactlyElementsOf(expectDesc);
    }

    // ── ⑦ 인증 ────────────────────────────────────────────────────────────────

    @Test
    @DisplayName("⑦ 토큰 없으면 두 주문 GET 과 한도 GET 모두 거절(기존 인증 정책), 토큰 있으면 200")
    void authRequired() throws Exception {
        Long l = live();
        Long d = dynamic("REAL");
        secretRow("LIVE", l);
        for (String url : List.of("/api/v1/trading/sessions/" + l + "/orders", "/api/v1/dynamic-sessions/" + d + "/orders",
                "/api/v1/trading/trial-cost-cap")) {
            MvcResult no = securedMvc.perform(get(url)).andReturn();
            assertThat(no.getResponse().getStatus()).as(url).isIn(401, 403);
            assertNoSecrets(no.getResponse().getContentAsString());
            MvcResult ok = securedMvc.perform(get(url).header("Authorization", "Bearer " + TEST_TOKEN)).andReturn();
            assertThat(ok.getResponse().getStatus()).as(url).isEqualTo(200);
        }
    }
}
