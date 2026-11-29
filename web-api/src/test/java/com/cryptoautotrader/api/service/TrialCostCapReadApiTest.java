package com.cryptoautotrader.api.service;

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
import org.springframework.test.web.servlet.MvcResult;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.sql.Timestamp;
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
 * 읽기 API 1단계 — 등록 시험 누적 한도 GET 직접 경계 시험 (H2). 스냅숏 일관성·조회 실패·동시성은 {@code TrialCostCapReadPgTest}(격리 PG).
 *
 * <p>모든 값은 합성 데이터다. 같은 상태에서 승인 판정 {@code check} 를 직접 불러 GET 값과 판정이 같은 정의인지 대조한다
 * (GET 은 {@code check} 를 부르지 않는다).</p>
 */
@DisplayName("시험 누적 한도 GET — 비활성·부분 설정·회원 무효·무체결0·부분체결·미확정·정정 초과 음수·매도 비복원·행 판정 불가·check 일치·키 고정")
class TrialCostCapReadApiTest extends IntegrationTestBase {

    private static final String URL = "/api/v1/trading/trial-cost-cap";
    private static final String CAP = "30000";
    private static final String PRIOR = "1000";
    private static final String FEE = "0.0025";

    private static final Set<String> VIEW_KEYS = new TreeSet<>(List.of(
            "asOf", "enabled", "configProblem", "configProblemDetail", "trialId", "capKrw", "priorKrw", "epoch", "feeRate",
            "nonMembers", "members", "blockingProblem", "usage", "rowProblem", "lastDecision", "lastDecisionSource", "snapshot"));
    private static final Set<String> USAGE_KEYS = new TreeSet<>(List.of(
            "includesPriorKrw", "boundKrw", "confirmedKrw", "memberRowsBoundKrw", "rows", "confirmedRows", "unconfirmedRows",
            "provenZeroRows", "remainingBoundKrw", "exceeded"));

    @Autowired private TrialCostCap cap;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private OrderRepository orderRepository;
    @Autowired private JdbcTemplate jdbc;

    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();
    private final Instant epoch = Instant.now().minus(1, ChronoUnit.DAYS).truncatedTo(ChronoUnit.SECONDS);

    @BeforeEach
    void start() {
        cap.configure(null, null, null, null, null, null, null);
    }

    @AfterEach
    void cleanup() {
        cap.configure(null, null, null, null, null, null, null);
        for (Long id : liveIds) {
            jdbc.update("DELETE FROM \"order\" WHERE session_kind = 'LIVE' AND session_id = ?", id);
            jdbc.update("DELETE FROM live_trading_session WHERE id = ?", id);
        }
        for (Long id : dynIds) {
            jdbc.update("DELETE FROM \"order\" WHERE session_kind IN ('DYNAMIC','DYN_PAPER') AND session_id = ?", id);
            jdbc.update("DELETE FROM dynamic_session WHERE id = ?", id);
        }
    }

    // ── 도우미 ────────────────────────────────────────────────────────────────

    private Long live() {
        LiveTradingSessionEntity s = liveRepo.saveAndFlush(LiveTradingSessionEntity.builder()
                .sessionType("REAL").strategyType("DAILY_SMA20").coinPair("KRW-BTC").timeframe("H1")
                .initialCapital(new BigDecimal("100000")).availableKrw(new BigDecimal("100000"))
                .totalAssetKrw(new BigDecimal("100000")).investRatio(new BigDecimal("0.1000")).status("RUNNING")
                .stopLossPct(new BigDecimal("3.0")).maxHoldHours(LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS).build());
        liveIds.add(s.getId());
        created("live_trading_session", s.getId(), Instant.now());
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
        created("dynamic_session", id, Instant.now());
        return id;
    }

    private void created(String table, Long id, Instant at) {
        jdbc.update("UPDATE " + table + " SET created_at = ? WHERE id = ?", Timestamp.from(at), id);
    }

    private void enable(String members) {
        cap.configure("tc-read", CAP, PRIOR, epoch.toString().replace("Z", "+00:00"), FEE, members, "REJECT");
    }

    private Long buy(String kind, Long sid, String state, String qty) {
        return orderRepository.saveAndFlush(OrderEntity.builder().sessionKind(kind).sessionId(sid).coinPair("KRW-BTC")
                .side("BUY").orderType("MARKET").quantity(new BigDecimal(qty)).state(state).build()).getId();
    }

    private void set(Long orderId, String assignments, Object... args) {
        Object[] all = new Object[args.length + 1];
        System.arraycopy(args, 0, all, 0, args.length);
        all[args.length] = orderId;
        jdbc.update("UPDATE \"order\" SET " + assignments + " WHERE id = ?", all);
    }

    private JsonNode read() throws Exception {
        MvcResult r = mockMvc.perform(get(URL)).andReturn();
        assertThat(r.getResponse().getStatus()).isEqualTo(200);
        JsonNode root = objectMapper.readTree(r.getResponse().getContentAsString(StandardCharsets.UTF_8));
        assertThat(root.get("success").asBoolean()).isTrue();
        JsonNode data = root.get("data");
        assertThat(keys(data)).as("응답 키 고정").isEqualTo(VIEW_KEYS);
        assertThat(data.get("lastDecision").isNull()).isTrue();
        assertThat(data.get("lastDecisionSource").asText()).isEqualTo("NOT_COLLECTED");
        return data;
    }

    private String rawBody() throws Exception {
        return mockMvc.perform(get(URL)).andReturn().getResponse().getContentAsString(StandardCharsets.UTF_8);
    }

    private static Set<String> keys(JsonNode n) {
        Set<String> out = new TreeSet<>();
        for (Iterator<String> it = n.fieldNames(); it.hasNext(); ) out.add(it.next());
        return out;
    }

    private static BigDecimal dec(JsonNode n, String f) {
        return n.get(f).decimalValue();
    }

    // ── 시험 ──────────────────────────────────────────────────────────────────

    @Test
    @DisplayName("① 비활성 — enabled=false, 나머지 값은 모두 null(0 아님)")
    void disabled() throws Exception {
        JsonNode d = read();
        assertThat(d.get("enabled").asBoolean()).isFalse();
        for (String k : List.of("configProblem", "trialId", "capKrw", "priorKrw", "epoch", "feeRate", "nonMembers", "members",
                "blockingProblem", "usage", "rowProblem")) {
            assertThat(d.get(k).isNull()).as(k).isTrue();
        }
    }

    @Test
    @DisplayName("② 부분 설정 — configProblem=INVALID, 회원·사용량 null, blockingProblem=INVALID, check 도 INVALID")
    void partialConfig() throws Exception {
        cap.configure(null, CAP, null, null, null, null, null);
        JsonNode d = read();
        assertThat(d.get("enabled").asBoolean()).isTrue();
        assertThat(d.get("configProblem").asText()).isEqualTo(TrialCostCap.INVALID);
        assertThat(d.get("configProblemDetail").asText()).contains("설정 누락");
        assertThat(d.get("blockingProblem").asText()).isEqualTo(TrialCostCap.INVALID);
        assertThat(d.get("usage").isNull()).isTrue();
        assertThat(d.get("members").isNull()).isTrue();
        assertThat(d.get("capKrw").isNull()).as("무효 설정의 값은 내지 않는다").isTrue();
        assertThat(cap.check("LIVE", 1L, BigDecimal.ONE).code()).isEqualTo(TrialCostCap.INVALID);
    }

    @Test
    @DisplayName("③ 회원 무효 — 기준 시각 전 생성·PAPER·없음 → 회원별 코드, blockingProblem=MEMBER_INVALID, 사용량은 그대로 계산, check 도 MEMBER_INVALID")
    void memberInvalid() throws Exception {
        Long l = live();
        Long old = dynamic("REAL");
        created("dynamic_session", old, Instant.parse("2000-01-01T00:00:00Z"));
        Long paper = dynamic("PAPER");
        long missing = l + 900000;
        enable("LIVE:" + l + ",DYNAMIC:" + old + ",DYNAMIC:" + paper + ",LIVE:" + missing);
        buy("LIVE", l, "UNKNOWN", "10000");

        JsonNode d = read();
        JsonNode m = d.get("members");
        assertThat(m.size()).isEqualTo(4);
        assertThat(m.get(0).get("kind").asText()).isEqualTo("LIVE");
        assertThat(m.get(0).get("id").asLong()).isEqualTo(l);
        assertThat(m.get(0).get("memberValid").asBoolean()).isTrue();
        assertThat(m.get(1).get("id").asLong()).isEqualTo(missing);
        assertThat(m.get(1).get("problems").get(0).asText()).isEqualTo("NOT_FOUND");
        assertThat(m.get(2).get("id").asLong()).isEqualTo(old);
        assertThat(m.get(2).get("problems").get(0).asText()).isEqualTo("BEFORE_EPOCH");
        assertThat(m.get(3).get("id").asLong()).isEqualTo(paper);
        assertThat(m.get(3).get("problems").get(0).asText()).isEqualTo("NOT_REAL");
        assertThat(d.get("blockingProblem").asText()).isEqualTo(TrialCostCap.MEMBER_INVALID);
        assertThat(dec(d.get("usage"), "boundKrw")).isEqualByComparingTo("11025");
        assertThat(cap.check("LIVE", l, BigDecimal.ONE).code()).isEqualTo(TrialCostCap.MEMBER_INVALID);
    }

    @Test
    @DisplayName("④ 사용량 — UNKNOWN·반영 대기·부분 체결 취소는 상한, 무체결 입증 0, FILLED 는 확정, 매도·비회원 미포함, 남은 한도와 check 경계 일치")
    void usageAndCheckAgree() throws Exception {
        Long l = live();
        Long d = dynamic("REAL");
        Long other = live();   // 비회원
        enable("LIVE:" + l + ",DYNAMIC:" + d);

        buy("LIVE", l, "UNKNOWN", "10000");                                   // 상한 10025, 미확정
        Long proven = buy("LIVE", l, "FAILED", "10000");                      // 무체결 입증 0
        set(proven, "failure_code = ?", OrderExecutionEngine.EXCHANGE_REJECTED);
        Long filled = buy("LIVE", l, "FILLED", "10000");                      // 상한 10025, 확정 9994.995
        set(filled, "applied_executed_funds = 9990, applied_paid_fee = 4.995, fill_accounting_pending = FALSE");
        Long partial = buy("LIVE", l, "CANCELLED", "4000");                   // 부분 체결 취소 — 상한 4010
        set(partial, "applied_executed_funds = 1500, applied_paid_fee = 0.75, cancel_confirmed_at = CURRENT_TIMESTAMP, "
                + "reported_executed_volume = 0.00002");
        Long pending = buy("DYNAMIC", d, "FILLED", "2000");                   // 반영 대기 — 상한 2005, 미확정
        set(pending, "fill_accounting_pending = TRUE");
        Long sell = orderRepository.saveAndFlush(OrderEntity.builder().sessionKind("LIVE").sessionId(l).coinPair("KRW-BTC")
                .side("SELL").orderType("MARKET").quantity(new BigDecimal("1")).state("FILLED").build()).getId();
        set(sell, "applied_executed_funds = 99999, applied_paid_fee = 50");   // 매도대금 — 한도 복원 없음
        buy("LIVE", other, "FILLED", "10000");                                // 비회원 행 — 미포함

        JsonNode v = read();
        assertThat(v.get("blockingProblem").isNull()).isTrue();
        assertThat(v.get("rowProblem").isNull()).isTrue();
        assertThat(v.get("nonMembers").asText()).isEqualTo("REJECT");
        JsonNode u = v.get("usage");
        assertThat(keys(u)).isEqualTo(USAGE_KEYS);
        assertThat(u.get("includesPriorKrw").asBoolean()).isTrue();
        assertThat(dec(u, "boundKrw")).isEqualByComparingTo("27065");          // 1000 + 10025 + 0 + 10025 + 4010 + 2005
        assertThat(dec(u, "memberRowsBoundKrw")).isEqualByComparingTo("26065");
        assertThat(dec(u, "confirmedKrw")).isEqualByComparingTo("10994.995");  // 1000 + 9994.995
        assertThat(u.get("rows").asInt()).isEqualTo(5);
        assertThat(u.get("confirmedRows").asInt()).isEqualTo(1);
        assertThat(u.get("unconfirmedRows").asInt()).isEqualTo(3);
        assertThat(u.get("provenZeroRows").asInt()).isEqualTo(1);
        assertThat(dec(u, "remainingBoundKrw")).isEqualByComparingTo("2935");
        assertThat(u.get("exceeded").asBoolean()).isFalse();

        // 같은 정의: 남은 한도 2935 — 2927.68 × 1.0025 = 2934.999… 통과, 2928 × 1.0025 = 2935.32 거절
        assertThat(cap.check("LIVE", l, new BigDecimal("2927.68"))).isNull();
        assertThat(cap.check("LIVE", l, new BigDecimal("2928")).code()).isEqualTo(TrialCostCap.REACHED);
        // GET 은 판정을 바꾸지 않는다 — 다시 읽어도 같은 값, 같은 판정
        assertThat(dec(read().get("usage"), "boundKrw")).isEqualByComparingTo("27065");
        assertThat(cap.check("LIVE", l, new BigDecimal("2927.68"))).isNull();
    }

    @Test
    @DisplayName("⑤ 수수료 정정으로 반영값이 상한을 넘으면 큰 쪽 — 남은 한도 음수 그대로·exceeded=true, check 는 REACHED")
    void correctionExceeds() throws Exception {
        Long l = live();
        enable("LIVE:" + l);
        Long filled = buy("LIVE", l, "FILLED", "10000");
        set(filled, "applied_executed_funds = 28990, applied_paid_fee = 20, fill_accounting_pending = FALSE");
        JsonNode u = read().get("usage");
        assertThat(dec(u, "boundKrw")).isEqualByComparingTo("30010");          // 1000 + max(10025, 29010)
        assertThat(dec(u, "remainingBoundKrw")).isEqualByComparingTo("-10");
        assertThat(u.get("exceeded").asBoolean()).isTrue();
        assertThat(cap.check("LIVE", l, BigDecimal.ONE).code()).isEqualTo(TrialCostCap.REACHED);
    }

    @Test
    @DisplayName("⑥ 판정 불가 행 — usage=null·rowProblem=ROW_INVALID, 주문 ID·사유 원문 미포함, check 도 ROW_INVALID")
    void rowInvalid() throws Exception {
        Long l = live();
        enable("LIVE:" + l);
        buy("LIVE", l, "UNKNOWN", "10000");
        Long bad = buy("LIVE", l, "SUBMITTED", "3");
        set(bad, "order_type = 'LIMIT', price = NULL");
        JsonNode v = read();
        assertThat(v.get("usage").isNull()).as("판정 불가를 0 이나 부분 합으로 내지 않는다").isTrue();
        assertThat(v.get("rowProblem").asText()).isEqualTo(TrialCostCap.ROW_INVALID);
        assertThat(v.get("blockingProblem").asText()).isEqualTo(TrialCostCap.ROW_INVALID);
        String body = rawBody();
        assertThat(body).doesNotContain("orderId").doesNotContain("지정가");
        assertThat(cap.check("LIVE", l, BigDecimal.ONE).code()).isEqualTo(TrialCostCap.ROW_INVALID);
    }

    @Test
    @DisplayName("⑦ 응답에 계좌·세션 금액·주문 원문 키 없음")
    void noAccountOrRowLeak() throws Exception {
        Long l = live();
        enable("LIVE:" + l);
        Long o = buy("LIVE", l, "FILLED", "10000");
        set(o, "response_json = '{\"token\":\"FAKE-TOKEN-FIXTURE\"}', client_order_id = 'cli-FIXTURE-TC', intent_owner = 'owner-FIXTURE-TC'");
        String body = rawBody();
        for (String s : List.of("availableKrw", "totalAssetKrw", "initialCapital", "balance", "responseJson", "FAKE-TOKEN-FIXTURE",
                "cli-FIXTURE-TC", "owner-FIXTURE-TC", "test-api-token")) {
            assertThat(body).as(s).doesNotContain(s);
        }
    }
}
