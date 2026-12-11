package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MvcResult;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

/**
 * 기대 실행 식별자 정지 계약 (12-02 야간 §1, 기점 43e13c76) — HTTP 경계의 합성 시험(H2).
 *
 * <p>stop·emergency-stop 은 선택 파라미터 {@code expectedStartedAt}(ISO-8601 Instant)를 받는다. 주면 세션의 현재 실행(started_at)과
 * 마이크로초 단위로 같고 상태가 RUNNING 일 때만 기존 정지를 한다. 다르면 <b>취소·청산·상태 전이 없이</b> 409
 * {@code EXECUTION_CHANGED}. 잘못된 형식은 400 이고 역시 변경이 없다. 파라미터가 없으면 기존 계약 그대로다.</p>
 *
 * <p>잠금 경합(시작·재시작과 정지의 직렬화)은 실제 PostgreSQL 권고 잠금이 필요하므로 {@code ExpectedExecutionStopPgTest} 가 본다.</p>
 */
@DisplayName("기대 실행 식별자 정지 — 같은 실행 정지 / 다른 실행 409 변경0 / 잘못된 값 400 / 기대값 없는 기존 동작 (H2)")
class ExpectedExecutionStopTest extends IntegrationTestBase {

    @Autowired private JdbcTemplate jdbc;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynRepo;
    @MockBean private UpbitOrderClient upbitOrderClient;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private TelegramNotificationService telegramService;

    private static final String IDS = "9400 AND 9499";

    @BeforeEach
    @AfterEach
    void wipe() {
        jdbc.update("DELETE FROM \"order\" WHERE session_id BETWEEN " + IDS);
        jdbc.update("DELETE FROM position WHERE session_id BETWEEN " + IDS);
        jdbc.update("DELETE FROM live_trading_session WHERE id BETWEEN " + IDS);
        jdbc.update("DELETE FROM dynamic_session WHERE id BETWEEN " + IDS);
        Mockito.clearInvocations(upbitOrderClient);
    }

    private static final Instant T0 = Instant.parse("2026-12-02T07:29:27.594155Z");

    private void live(long id, String status) {
        jdbc.update("INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type,started_at)"
                + " VALUES (?,'COMPOSITE_BREAKOUT','KRW-DOGE','H1',20000,20000,20000,?,'REAL',?)", id, status, Timestamp.from(T0));
    }

    private void dyn(long id, String mode, String status) {
        jdbc.update("INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode,started_at)"
                + " VALUES (?,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,?,?,?)", id, status, mode, Timestamp.from(T0));
    }

    /** 취소·청산이 실행되면 바뀌는 행 — 보유 포지션과 거래소에 나간 매수. */
    private void exposure(long sid, String kind) {
        jdbc.update("INSERT INTO position(coin_pair,side,entry_price,avg_price,size,session_id,session_kind,status,invested_krw)"
                + " VALUES ('KRW-DOGE','BUY',100,100,10,?,?,'OPEN',1000)", sid, kind);
        jdbc.update("INSERT INTO \"order\"(session_id,session_kind,coin_pair,side,order_type,price,quantity,state,exchange_order_id)"
                + " VALUES (?,?,'KRW-DOGE','BUY','LIMIT',100,10,'SUBMITTED','ex-uuid-" + sid + "')", sid, kind);
    }

    /** API 가 보여 주는 실행 식별자 — 엔티티로 읽은 started_at(합성 행의 시간대 변환과 무관하게 서버가 보는 값). */
    private Instant liveStartedAt(long id) {
        return liveRepo.findById(id).orElseThrow().getStartedAt();
    }

    private Instant dynStartedAt(long id) {
        return dynRepo.findById(id).orElseThrow().getStartedAt();
    }

    private String snapshot(long id) {
        return String.join("\n",
                jdbc.queryForList("SELECT id,status,started_at,stopped_at,version,available_krw FROM live_trading_session WHERE id = ?", id).toString(),
                jdbc.queryForList("SELECT id,status,started_at,stopped_at,version,available_krw,scan_state FROM dynamic_session WHERE id = ?", id).toString(),
                jdbc.queryForList("SELECT id,status,size,closing_at,closed_at FROM position WHERE session_id = ? ORDER BY id", id).toString(),
                jdbc.queryForList("SELECT id,state,cancelled_at FROM \"order\" WHERE session_id = ? ORDER BY id", id).toString());
    }

    private MvcResult call(String url) throws Exception {
        return mockMvc.perform(post(url)).andReturn();
    }

    /** 이미 인코딩된 URI 를 다시 인코딩하지 않고 보낸다(감시기가 보내는 바이트 그대로). */
    private MvcResult callRaw(String encoded) throws Exception {
        return mockMvc.perform(post(java.net.URI.create(encoded))).andReturn();
    }

    private static String body(MvcResult r) throws Exception {
        return r.getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
    }

    private static String liveUrl(long id, String action, Object expected) {
        return "/api/v1/trading/sessions/" + id + "/" + action + (expected == null ? "" : "?expectedStartedAt=" + expected);
    }

    private static String dynUrl(long id, String action, Object expected) {
        return "/api/v1/dynamic-sessions/" + id + "/" + action + (expected == null ? "" : "?expectedStartedAt=" + expected);
    }

    // ── 같은 실행 ────────────────────────────────────────────────

    @Test
    @DisplayName("같은 실행 — LIVE stop·emergency-stop, DYNAMIC stop·emergency-stop 이 기존대로 정지한다")
    void sameExecutionStops() throws Exception {
        live(9401, "RUNNING");
        live(9402, "RUNNING");
        dyn(9401, "PAPER", "RUNNING");
        dyn(9402, "PAPER", "RUNNING");

        MvcResult a = call(liveUrl(9401, "stop", liveStartedAt(9401)));
        MvcResult b = call(liveUrl(9402, "emergency-stop", liveStartedAt(9402)));
        MvcResult c = call(dynUrl(9401, "stop", dynStartedAt(9401)));
        MvcResult d = call(dynUrl(9402, "emergency-stop", dynStartedAt(9402)));

        assertThat(a.getResponse().getStatus()).as(body(a)).isEqualTo(200);
        assertThat(b.getResponse().getStatus()).as(body(b)).isEqualTo(200);
        assertThat(c.getResponse().getStatus()).as(body(c)).isEqualTo(200);
        assertThat(d.getResponse().getStatus()).as(body(d)).isEqualTo(200);
        assertThat(body(c)).contains("\"success\":true");
        assertThat(body(d)).contains("\"success\":true");
        assertThat(liveRepo.findById(9401L).orElseThrow().getStatus()).isEqualTo("STOPPED");
        assertThat(liveRepo.findById(9402L).orElseThrow().getStatus()).isEqualTo("EMERGENCY_STOPPED");
        assertThat(dynRepo.findById(9401L).orElseThrow().getStatus()).isEqualTo("STOPPED");
        assertThat(dynRepo.findById(9402L).orElseThrow().getStatus()).isEqualTo("EMERGENCY_STOPPED");
    }

    // ── 다른 실행 ────────────────────────────────────────────────

    @Test
    @DisplayName("다른 실행 — 409 EXECUTION_CHANGED, 보유·주문·세션 행 변경 0, 거래소 호출 0 (LIVE·DYNAMIC × stop·emergency-stop)")
    void differentExecutionRejectedWithoutChange() throws Exception {
        live(9411, "RUNNING");
        exposure(9411, "LIVE");
        dyn(9411, "REAL", "RUNNING");
        exposure(9411, "DYNAMIC");
        Instant liveOther = liveStartedAt(9411).minusSeconds(3600);
        Instant dynOther = dynStartedAt(9411).plus(1, ChronoUnit.MICROS);   // 1µs 차이도 다른 실행이다
        String before = snapshot(9411);

        for (String url : new String[]{
                liveUrl(9411, "stop", liveOther), liveUrl(9411, "emergency-stop", liveOther),
                dynUrl(9411, "stop", dynOther), dynUrl(9411, "emergency-stop", dynOther)}) {
            MvcResult r = call(url);
            assertThat(r.getResponse().getStatus()).as(url + " " + body(r)).isEqualTo(409);
            assertThat(body(r)).as(url).contains("EXECUTION_CHANGED");
            assertThat(snapshot(9411)).as(url + " 뒤 변경 없음").isEqualTo(before);
        }
        Mockito.verifyNoInteractions(upbitOrderClient);
    }

    @Test
    @DisplayName("같은 started_at 이지만 이미 끝난 실행(STOPPED) — 기대값이 있으면 stop·emergency-stop 모두 409, 변경 0")
    void endedExecutionRejected() throws Exception {
        live(9421, "STOPPED");
        exposure(9421, "LIVE");
        dyn(9421, "REAL", "EMERGENCY_STOPPED");
        Instant le = liveStartedAt(9421);
        Instant de = dynStartedAt(9421);
        String before = snapshot(9421);

        for (String url : new String[]{
                liveUrl(9421, "stop", le), liveUrl(9421, "emergency-stop", le),
                dynUrl(9421, "stop", de), dynUrl(9421, "emergency-stop", de)}) {
            MvcResult r = call(url);
            assertThat(r.getResponse().getStatus()).as(url + " " + body(r)).isEqualTo(409);
            assertThat(body(r)).as(url).contains("EXECUTION_CHANGED");
            assertThat(snapshot(9421)).as(url).isEqualTo(before);
        }
        Mockito.verifyNoInteractions(upbitOrderClient);
    }

    // ── 잘못된 기대값 ────────────────────────────────────────────

    @Test
    @DisplayName("잘못된 기대값(형식 오류·빈 값·시간대 없는 값) — 400, 변경 0")
    void malformedExpectedRejected() throws Exception {
        live(9431, "RUNNING");
        exposure(9431, "LIVE");
        dyn(9431, "REAL", "RUNNING");
        String before = snapshot(9431);

        for (String bad : new String[]{"abc", "2026-12-02T07:29:27", "1796182967"}) {
            for (String url : new String[]{
                    liveUrl(9431, "stop", bad), liveUrl(9431, "emergency-stop", bad),
                    dynUrl(9431, "stop", bad), dynUrl(9431, "emergency-stop", bad)}) {
                MvcResult r = call(url);
                assertThat(r.getResponse().getStatus()).as(url + " " + body(r)).isEqualTo(400);
                assertThat(snapshot(9431)).as(url).isEqualTo(before);
            }
        }
        // 빈 값은 "기대값 없음" 으로 바뀌어 정지되면 안 된다 — 거절.
        for (String url : new String[]{
                "/api/v1/trading/sessions/9431/stop?expectedStartedAt=",
                "/api/v1/dynamic-sessions/9431/emergency-stop?expectedStartedAt="}) {
            MvcResult r = call(url);
            assertThat(r.getResponse().getStatus()).as(url + " " + body(r)).isEqualTo(400);
            assertThat(snapshot(9431)).as(url).isEqualTo(before);
        }
        Mockito.verifyNoInteractions(upbitOrderClient);
    }

    // ── 감시기가 보내는 등록 원문 형식(12-03 §2) ─────────────────────

    @Test
    @DisplayName("등록 원문 +09:00 시각(%2B 인코딩, 감시기 전송 형식) — 1µs 다른 값은 409 변경 0, 같은 값은 정지")
    void registeredKstOffsetForm() throws Exception {
        dyn(9451, "REAL", "RUNNING");
        exposure(9451, "DYNAMIC");
        dyn(9452, "PAPER", "RUNNING");
        // T0 = 2026-12-02T07:29:27.594155Z = 16:29:27.594155+09:00 — 감시 등록의 started_at_kst 형식 그대로.
        // 인코딩 없는 '+' 는 실제 서블릿 컨테이너에서 공백이 된다(그러면 400). MockMvc 는 그 변환을 흉내 내지 않으므로 여기서 보지 않는다 —
        // 감시기는 %2B 로만 보내고 safe_api 가 그 형식만 허용한다.
        String before = snapshot(9451);

        MvcResult other = callRaw("/api/v1/dynamic-sessions/9451/emergency-stop?expectedStartedAt=2026-12-02T16%3A29%3A27.594156%2B09%3A00");
        assertThat(other.getResponse().getStatus()).as(body(other)).isEqualTo(409);
        assertThat(body(other)).contains("EXECUTION_CHANGED");
        assertThat(snapshot(9451)).isEqualTo(before);
        Mockito.verifyNoInteractions(upbitOrderClient);

        MvcResult ok = callRaw("/api/v1/dynamic-sessions/9452/emergency-stop?expectedStartedAt=2026-12-02T16%3A29%3A27.594155%2B09%3A00");
        assertThat(ok.getResponse().getStatus()).as(body(ok)).isEqualTo(200);
        assertThat(body(ok)).contains("\"success\":true");
        assertThat(dynRepo.findById(9452L).orElseThrow().getStatus()).isEqualTo("EMERGENCY_STOPPED");
    }

    // ── 기대값 없는 기존 수동 동작 ───────────────────────────────

    @Test
    @DisplayName("기대값 없음 — 기존 계약: RUNNING 은 정지, LIVE 비실행 stop 은 409 CONFLICT, DYNAMIC 비실행 stop 은 200+INVALID_REQUEST")
    void withoutExpectedKeepsExistingContract() throws Exception {
        live(9441, "RUNNING");
        live(9442, "STOPPED");
        dyn(9441, "PAPER", "RUNNING");
        dyn(9442, "PAPER", "STOPPED");
        dyn(9443, "PAPER", "RUNNING");

        MvcResult a = call(liveUrl(9441, "stop", null));
        MvcResult b = call(liveUrl(9442, "stop", null));
        MvcResult c = call(dynUrl(9441, "stop", null));
        MvcResult d = call(dynUrl(9442, "stop", null));
        MvcResult e = call(dynUrl(9443, "emergency-stop", null));

        assertThat(a.getResponse().getStatus()).isEqualTo(200);
        assertThat(liveRepo.findById(9441L).orElseThrow().getStatus()).isEqualTo("STOPPED");
        assertThat(b.getResponse().getStatus()).as(body(b)).isEqualTo(409);
        assertThat(body(b)).contains("\"code\":\"CONFLICT\"");
        assertThat(c.getResponse().getStatus()).isEqualTo(200);
        assertThat(dynRepo.findById(9441L).orElseThrow().getStatus()).isEqualTo("STOPPED");
        assertThat(d.getResponse().getStatus()).as(body(d)).isEqualTo(200);
        assertThat(body(d)).contains("INVALID_REQUEST");
        assertThat(e.getResponse().getStatus()).isEqualTo(200);
        assertThat(dynRepo.findById(9443L).orElseThrow().getStatus()).isEqualTo("EMERGENCY_STOPPED");
    }
}
