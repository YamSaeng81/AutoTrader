package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.TestRedisConfig;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.request.MockMvcRequestBuilders;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.Timestamp;
import java.time.Instant;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;

/**
 * 기대 실행 확인의 <b>잠금 대기 실패 경계</b> — 격리 로컬 PostgreSQL(새 임시 DB, Flyway), 실제 권고 잠금·실제 lock_timeout (12-03 §1, 기점 ee972e9d).
 * 환경 변수 {@code EX_PG_URL}(localhost 만)이 있을 때만 돈다.
 *
 * <p>다른 연결(시험의 별도 JDBC 연결, 시작·복구 재시작이 외부 계좌 동기화 중 쥔 것과 같은 잠금)이 세션 실행 권고 잠금을 쥔 동안 기대값이 있는
 * stop·emergency-stop 을 HTTP 로 부른다. 앱 연결은 {@code lock_timeout = 1s} 다. 계약: 제한 안에 503 {@code EXECUTION_CHECK_UNAVAILABLE}로
 * 거절되고(성공·EXECUTION_CHANGED 아님), 응답에 SQL·잠금 원문이 없으며, 거래소 취소/매도 0·DB 변경 0, 쥔 쪽이 끝나면 권고 잠금 잔존 0.</p>
 *
 * <p>제한 값 구분: 운영 {@code application.yml} 기본 10s({@code DB_LOCK_TIMEOUT} 덮어쓰기 없음) / 기존 {@code ExpectedExecutionStopPgTest} 20s /
 * H2 시험 기반의 JVM 잠금 30s. 이 클래스의 1s 는 시험 시간을 줄이려는 값이며 운영값이 아니다 — 경계의 형태(대기 → 거절)만 본다.</p>
 */
@EnabledIfEnvironmentVariable(named = "EX_PG_URL", matches = "jdbc:postgresql://(localhost|127\\.0\\.0\\.1):\\d+/.+")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.MOCK, properties = {
        "spring.datasource.url=${EX_PG_URL}",
        "spring.datasource.driver-class-name=org.postgresql.Driver",
        "spring.datasource.username=${EX_PG_USER:trader}",
        "spring.datasource.password=",
        "spring.datasource.hikari.connection-init-sql=SET lock_timeout = '1s'",
        "spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.PostgreSQLDialect",
        "spring.sql.init.mode=never",
        "spring.flyway.enabled=true",
})
@AutoConfigureMockMvc
@ActiveProfiles("test")
@Import(TestRedisConfig.class)
@DisplayName("기대 실행 확인 PG — 다른 연결이 실행 잠금을 쥔 동안 lock_timeout 1s → 503 확인 불가, 변경·취소·잠금 잔존 0")
class ExpectedExecutionCheckUnavailablePgTest {

    private static final int LIVE_CLASS = 0x45584C56;      // SessionExecutionGuard.Table.LIVE
    private static final int DYNAMIC_CLASS = 0x45584459;   // SessionExecutionGuard.Table.DYNAMIC
    private static final String IDS = "9600 AND 9699";
    private static final Timestamp E1_TS = Timestamp.from(Instant.parse("2026-12-02T06:00:00.123456Z"));

    @Autowired private WebApplicationContext wac;
    @Autowired private JdbcTemplate jdbc;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynRepo;
    @Autowired(required = false) private com.cryptoautotrader.core.portfolio.PortfolioManager portfolioManager;
    @MockBean private UpbitOrderClient upbitOrderClient;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @MockBean private TelegramNotificationService telegramService;

    private MockMvc mockMvc;

    @BeforeEach
    void setUp() {
        wipe();
        if (portfolioManager != null) portfolioManager.syncTotalCapital(new BigDecimal("1000000000000"));
        mockMvc = MockMvcBuilders.webAppContextSetup(wac)
                .defaultRequest(MockMvcRequestBuilders.get("/").header("Authorization", "Bearer test-api-token"))
                .build();
        Mockito.clearInvocations(upbitOrderClient);
    }

    @AfterEach
    void tearDown() {
        wipe();
    }

    private void wipe() {
        jdbc.update("DELETE FROM \"order\" WHERE session_id BETWEEN " + IDS);
        jdbc.update("DELETE FROM position WHERE session_id BETWEEN " + IDS);
        jdbc.update("DELETE FROM live_trading_session WHERE id BETWEEN " + IDS);
        jdbc.update("DELETE FROM dynamic_session WHERE id BETWEEN " + IDS);
    }

    private void out(String s) { System.out.println("[EXCHK] " + s); }

    // ── 합성 행 ───────────────────────────────────────────────────

    private void live(long id, String status) {
        jdbc.update("INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type,started_at)"
                + " VALUES (?,'COMPOSITE_BREAKOUT','KRW-DOGE','H1',20000,20000,20000,?,'REAL',?)", id, status, E1_TS);
    }

    private void dyn(long id, String status) {
        jdbc.update("INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode,started_at)"
                + " VALUES (?,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,?,'REAL',?)", id, status, E1_TS);
    }

    /** 취소·청산이 실행되면 바뀌는 행 — 보유 포지션과 거래소에 나간 매수. */
    private void exposure(long sid, String kind) {
        jdbc.update("INSERT INTO position(coin_pair,side,entry_price,avg_price,size,session_id,session_kind,status,invested_krw)"
                + " VALUES ('KRW-DOGE','BUY',100,100,10,?,?,'OPEN',1000)", sid, kind);
        jdbc.update("INSERT INTO \"order\"(session_id,session_kind,coin_pair,side,order_type,price,quantity,state,exchange_order_id)"
                + " VALUES (?,?,'KRW-DOGE','BUY','LIMIT',100,10,'SUBMITTED','ex-uuid-" + sid + "-" + kind + "')", sid, kind);
    }

    private String snapshot(long id) {
        return String.join("\n",
                jdbc.queryForList("SELECT id,status,started_at,stopped_at,version,available_krw FROM live_trading_session WHERE id = ?", id).toString(),
                jdbc.queryForList("SELECT id,status,started_at,stopped_at,version,available_krw FROM dynamic_session WHERE id = ?", id).toString(),
                jdbc.queryForList("SELECT id,status,size,closing_at,closed_at FROM position WHERE session_id = ? ORDER BY id", id).toString(),
                jdbc.queryForList("SELECT id,state,cancelled_at FROM \"order\" WHERE session_id = ? ORDER BY id", id).toString());
    }

    private int advisoryLocks() {
        return jdbc.queryForObject("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'", Integer.class);
    }

    private int advisoryWaiters() {
        return jdbc.queryForObject("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                + "AND wait_event_type = 'Lock' AND wait_event = 'advisory'", Integer.class);
    }

    /** 다른 연결 — 세션 실행 권고 잠금을 트랜잭션 수명으로 쥔다(시작·복구 재시작이 외부 계좌 동기화 동안 쥔 것과 같은 잠금). */
    private Connection holdLock(int lockClass, long sessionId) throws Exception {
        Connection c = DriverManager.getConnection(System.getenv("EX_PG_URL"),
                System.getenv().getOrDefault("EX_PG_USER", "trader"), "");
        c.setAutoCommit(false);
        try (PreparedStatement ps = c.prepareStatement("SELECT pg_advisory_xact_lock(?, ?)")) {
            ps.setInt(1, lockClass);
            ps.setInt(2, (int) (sessionId ^ (sessionId >>> 32)));
            ps.execute();
        }
        return c;
    }

    private record Call(MvcResult r, long millis) {
        int status() { return r.getResponse().getStatus(); }
        String body() throws Exception { return r.getResponse().getContentAsString(StandardCharsets.UTF_8); }
    }

    private Call call(String url) throws Exception {
        long t0 = System.nanoTime();
        MvcResult r = mockMvc.perform(post(url)).andReturn();
        return new Call(r, (System.nanoTime() - t0) / 1_000_000);
    }

    private static String q(Instant e) {
        return "?expectedStartedAt=" + e;
    }

    /** 503 확인 불가 계약 — 성공·EXECUTION_CHANGED 아님, 원문 미반출, 제한(1s) 대기 뒤 거절. */
    private void assertUnavailable(String url, Call c) throws Exception {
        String b = c.body();
        out(url + " → " + c.status() + " " + c.millis() + "ms " + b);
        assertThat(c.status()).as(url + " " + b).isEqualTo(503);
        assertThat(b).contains("\"code\":\"EXECUTION_CHECK_UNAVAILABLE\"").contains("\"success\":false")
                .doesNotContain("EXECUTION_CHANGED");
        for (String raw : new String[]{"pg_advisory", "lock timeout", "canceling statement", "SQL", "ERROR:", "Exception", "55P03", "select"}) {
            assertThat(b).as("응답에 내부 원문 없음: " + raw).doesNotContainIgnoringCase(raw);
        }
        assertThat(c.millis()).as("lock_timeout 1s 만큼 기다린 뒤 거절").isGreaterThanOrEqualTo(900L);
        assertThat(c.millis()).as("제한 안에 거절 — 무기한 대기 아님").isLessThan(5_000L);
    }

    // ── 시험 ─────────────────────────────────────────────────────

    @Test
    @DisplayName("앱 연결의 lock_timeout 은 이 시험의 1s 다(운영 기본 10s·기존 PG 시험 20s 와 구분)")
    void appConnectionLockTimeoutIsOneSecond() {
        String v = jdbc.queryForObject("SHOW lock_timeout", String.class);
        out("앱 연결 lock_timeout=" + v);
        assertThat(v).isEqualTo("1s");
    }

    @Test
    @DisplayName("LIVE stop·emergency-stop — 다른 연결이 실행 잠금을 쥔 동안 503 확인 불가, 거래소 0·DB 변경 0, 해제 뒤 잠금 잔존 0")
    void liveCheckUnavailableWhileLockHeld() throws Exception {
        live(9601, "RUNNING");
        exposure(9601, "LIVE");
        Instant e1 = liveRepo.findById(9601L).orElseThrow().getStartedAt();
        String before = snapshot(9601);

        try (Connection holder = holdLock(LIVE_CLASS, 9601)) {
            assertThat(advisoryLocks()).as("쥔 쪽의 잠금 1개").isEqualTo(1);
            for (String action : new String[]{"stop", "emergency-stop"}) {
                String url = "/api/v1/trading/sessions/9601/" + action + q(e1);
                assertUnavailable(url, call(url));
                assertThat(snapshot(9601)).as(url + " 뒤 변경 없음").isEqualTo(before);
                assertThat(advisoryWaiters()).as("거절 뒤 대기 연결 없음").isZero();
                assertThat(advisoryLocks()).as("거절한 쪽은 잠금을 얻지 못했다 — 쥔 쪽의 1개뿐").isEqualTo(1);
            }
            holder.rollback();
        }
        assertThat(advisoryLocks()).as("해제 뒤 권고 잠금 잔존 0").isZero();
        Mockito.verifyNoInteractions(upbitOrderClient);
        assertThat(snapshot(9601)).isEqualTo(before);
    }

    @Test
    @DisplayName("DYNAMIC stop·emergency-stop — 같은 계약(200+본문 오류로 바뀌지 않고 503)")
    void dynamicCheckUnavailableWhileLockHeld() throws Exception {
        dyn(9602, "RUNNING");
        exposure(9602, "DYNAMIC");
        Instant e1 = dynRepo.findById(9602L).orElseThrow().getStartedAt();
        String before = snapshot(9602);

        try (Connection holder = holdLock(DYNAMIC_CLASS, 9602)) {
            for (String action : new String[]{"stop", "emergency-stop"}) {
                String url = "/api/v1/dynamic-sessions/9602/" + action + q(e1);
                assertUnavailable(url, call(url));
                assertThat(snapshot(9602)).as(url + " 뒤 변경 없음").isEqualTo(before);
                assertThat(advisoryWaiters()).isZero();
                assertThat(advisoryLocks()).isEqualTo(1);
            }
            holder.rollback();
        }
        assertThat(advisoryLocks()).isZero();
        Mockito.verifyNoInteractions(upbitOrderClient);
        assertThat(snapshot(9602)).isEqualTo(before);
    }

    @Test
    @DisplayName("다른 표의 같은 번호 잠금은 막지 않는다 — DYNAMIC #9603 잠금 중 LIVE #9603 기대값 stop 은 정지(잠금 범위 = 세션별)")
    void otherTableLockDoesNotBlock() throws Exception {
        live(9603, "RUNNING");
        Instant e1 = liveRepo.findById(9603L).orElseThrow().getStartedAt();
        try (Connection holder = holdLock(DYNAMIC_CLASS, 9603)) {
            Call c = call("/api/v1/trading/sessions/9603/stop" + q(e1));
            out("다른 표 잠금 중 LIVE stop → " + c.status() + " " + c.millis() + "ms");
            assertThat(c.status()).as(c.body()).isEqualTo(200);
            assertThat(c.millis()).isLessThan(900L);
            holder.rollback();
        }
        assertThat(liveRepo.findById(9603L).orElseThrow().getStatus()).isEqualTo("STOPPED");
        assertThat(advisoryLocks()).isZero();
    }

    @Test
    @DisplayName("잠금 해제 뒤 같은 기대값 — 정지된다(503 은 영구 거절이 아니라 그 시점 확인 불가). 기대값 없는 수동 정지는 잠금을 기다리지 않는다")
    void afterReleaseAndManualPathUnchanged() throws Exception {
        live(9604, "RUNNING");
        dyn(9605, "RUNNING");
        Instant le = liveRepo.findById(9604L).orElseThrow().getStartedAt();

        try (Connection holder = holdLock(LIVE_CLASS, 9604)) {
            assertUnavailable("live 9604 stop", call("/api/v1/trading/sessions/9604/stop" + q(le)));
            holder.rollback();
        }
        Call ok = call("/api/v1/trading/sessions/9604/stop" + q(le));
        out("해제 뒤 같은 기대값 stop → " + ok.status() + " " + ok.body());
        assertThat(ok.status()).isEqualTo(200);
        assertThat(liveRepo.findById(9604L).orElseThrow().getStatus()).isEqualTo("STOPPED");

        try (Connection holder = holdLock(DYNAMIC_CLASS, 9605)) {
            Call m = call("/api/v1/dynamic-sessions/9605/stop");
            out("잠금 중 기대값 없는 DYNAMIC 수동 stop → " + m.status() + " " + m.millis() + "ms");
            assertThat(m.status()).isEqualTo(200);
            assertThat(m.body()).contains("\"success\":true");
            assertThat(m.millis()).isLessThan(900L);
            holder.rollback();
        }
        assertThat(dynRepo.findById(9605L).orElseThrow().getStatus()).isEqualTo("STOPPED");
        assertThat(advisoryLocks()).isZero();
    }
}
