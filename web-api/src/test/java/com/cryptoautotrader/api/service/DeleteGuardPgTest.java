package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.exception.SessionStateException;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.TestRedisConfig;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.clearInvocations;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

/**
 * 삭제 보호 최종 후보 — <b>격리 로컬 PostgreSQL</b>(새 임시 DB, Flyway V1~V96)에서 실제 Java 서비스 경로로 잠금·다건 원자성 확인
 * (review-delete-guard-20261201 "Claude 다음 작업" §3). 환경 변수 {@code DG_PG_URL}(localhost 만) 이 있을 때만 돈다.
 *
 * <ul>
 *   <li>(a) 다른 트랜잭션이 세션 행을 잠근 채 RUNNING 으로 바꾸는 중 삭제 → PG 행 잠금 대기(pg_stat_activity Lock) 뒤 RUNNING 으로 거절.</li>
 *   <li>(b) 다건의 뒤 대상이 거절되면 앞 대상도 불변, 거절 뒤 잠금이 남지 않음.</li>
 *   <li>(c) 보호 522·587 혼합 다건·단건 거절, 경계 521·588 허용.</li>
 *   <li>(d) 깨끗한 종료 PAPER 대조군 — 모의 물리 삭제, LIVE·DYNAMIC PAPER soft-delete.</li>
 *   <li>(e) 다건 잠금 순서 정렬 — 역순 요청도 낮은 ID 부터 잠금(NOWAIT 탐침), 역순 동시 다건 반복에 교착 없음.</li>
 *   <li>(f) 시작·삭제 경합 — 실제 삭제 서비스가 트랜잭션을 쥔 동안 시작은 잠금 대기 뒤 DELETED 로 거절(LIVE·DYNAMIC PAPER·DYNAMIC REAL).</li>
 * </ul>
 * 보호 범위 행은 이 클래스가 만든 합성 행뿐이다(운영 데이터 없음). 거래소 주문·계좌 동기화는 대역이다.
 */
@EnabledIfEnvironmentVariable(named = "DG_PG_URL", matches = "jdbc:postgresql://(localhost|127\\.0\\.0\\.1):\\d+/.+")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "spring.datasource.url=${DG_PG_URL}",
        "spring.datasource.driver-class-name=org.postgresql.Driver",
        "spring.datasource.username=${DG_PG_USER:trader}",
        "spring.datasource.password=",
        "spring.datasource.hikari.connection-init-sql=SET lock_timeout = '20s'",
        "spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.PostgreSQLDialect",
        "spring.sql.init.mode=never",
        "spring.flyway.enabled=true",
})
@ActiveProfiles("test")
@Import(TestRedisConfig.class)
@DisplayName("삭제 보호 PG — 잠금 대기·다건 전체 거절·보호 혼합·대조군·잠금 순서·시작/삭제 경합")
class DeleteGuardPgTest {

    @Autowired private JdbcTemplate jdbc;
    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private PaperTradingService paperTradingService;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynRepo;
    @Autowired private PlatformTransactionManager txManager;
    @Autowired(required = false) private com.cryptoautotrader.core.portfolio.PortfolioManager portfolioManager;
    @MockBean private UpbitOrderClient upbitOrderClient;
    @MockBean private UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @SpyBean private CapitalReservationService capitalReservationService;

    private static final String SESSIONS = "9300 AND 9399";
    private static final String PAPER = "(id BETWEEN 521 AND 588 OR id BETWEEN 9700 AND 9799)";

    @BeforeEach
    @AfterEach
    void wipe() {
        jdbc.update("DELETE FROM \"order\" WHERE session_id BETWEEN " + SESSIONS);
        jdbc.update("DELETE FROM position WHERE session_id BETWEEN " + SESSIONS);
        jdbc.update("DELETE FROM live_trading_session WHERE id BETWEEN " + SESSIONS);
        jdbc.update("DELETE FROM dynamic_session WHERE id BETWEEN " + SESSIONS);
        jdbc.update("DELETE FROM paper_trading.\"order\" WHERE session_id IN (SELECT id FROM paper_trading.virtual_balance WHERE " + PAPER + ")");
        jdbc.update("DELETE FROM paper_trading.position WHERE session_id IN (SELECT id FROM paper_trading.virtual_balance WHERE " + PAPER + ")");
        jdbc.update("DELETE FROM paper_trading.virtual_balance WHERE " + PAPER);
        clearInvocations(portfolioSyncService, capitalReservationService, upbitOrderClient);
        if (portfolioManager != null) {
            portfolioManager.syncTotalCapital(new BigDecimal("1000000000000"));
        }
    }

    // ── 합성 행 ───────────────────────────────────────────────────

    private void live(long id, String type, String status) {
        jdbc.update("INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type)"
                + " VALUES (?,'COMPOSITE_BREAKOUT','KRW-DOGE','H1',20000,20000,20000,?,?)", id, status, type);
    }

    private void dyn(long id, String mode, String status) {
        jdbc.update("INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode)"
                + " VALUES (?,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,?,?)", id, status, mode);
    }

    private void paper(long id, String status) {
        jdbc.update("INSERT INTO paper_trading.virtual_balance(id,total_krw,available_krw,status) VALUES (?,10000,10000,?)", id, status);
    }

    private void paperPos(long sid, String status) {
        jdbc.update("INSERT INTO paper_trading.position(coin_pair,side,entry_price,avg_price,size,session_id,status) VALUES ('KRW-BTC','BUY',1,1,1,?,?)", sid, status);
    }

    private void paperOrder(long sid, String state) {
        jdbc.update("INSERT INTO paper_trading.\"order\"(coin_pair,side,order_type,quantity,state,session_id) VALUES ('KRW-BTC','BUY','MARKET',1,?,?)", state, sid);
    }

    private String snapshot() {
        return String.join("\n",
                jdbc.queryForList("SELECT id,status,session_type,started_at,stopped_at,version FROM live_trading_session WHERE id BETWEEN " + SESSIONS + " ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,status,trading_mode,started_at,stopped_at,version FROM dynamic_session WHERE id BETWEEN " + SESSIONS + " ORDER BY id").toString(),
                jdbc.queryForList("SELECT * FROM paper_trading.virtual_balance WHERE " + PAPER + " ORDER BY id").toString(),
                jdbc.queryForList("SELECT * FROM paper_trading.position ORDER BY id").toString(),
                jdbc.queryForList("SELECT * FROM paper_trading.\"order\" ORDER BY id").toString());
    }

    private int paperCount(String ids) {
        return jdbc.queryForObject("SELECT count(*) FROM paper_trading.virtual_balance WHERE id IN (" + ids + ")", Integer.class);
    }

    /** 이 DB 에서 행 잠금을 기다리는 연결 수 — 대기를 시간이 아니라 PG 상태로 확인한다. */
    private int lockWaiters() {
        return jdbc.queryForObject("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'",
                Integer.class);
    }

    private void awaitLockWaiters(int n) throws InterruptedException {
        long until = System.currentTimeMillis() + 10_000;
        while (lockWaiters() < n) {
            if (System.currentTimeMillis() > until) {
                throw new AssertionError("PG 잠금 대기 연결이 " + n + "개가 되지 않음 (현재 " + lockWaiters() + ")");
            }
            Thread.sleep(50);
        }
    }

    /** 잠금을 쥔 트랜잭션 — {@code body} 를 실행하고 release 까지 커밋하지 않는다. */
    private final class Holder {
        final CountDownLatch ready = new CountDownLatch(1);
        final CountDownLatch release = new CountDownLatch(1);
        final CompletableFuture<Void> done;

        Holder(Consumer<JdbcTemplate> body) throws InterruptedException {
            TransactionTemplate tx = new TransactionTemplate(txManager);
            done = CompletableFuture.runAsync(() -> tx.executeWithoutResult(s -> {
                body.accept(jdbc);
                ready.countDown();
                try {
                    release.await(20, TimeUnit.SECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            }));
            assertThat(ready.await(10, TimeUnit.SECONDS)).as("잠금 보유 트랜잭션 준비").isTrue();
        }

        void commit() throws Exception {
            release.countDown();
            done.get(20, TimeUnit.SECONDS);
        }
    }

    private static CompletableFuture<String> async(Supplier<Object> call) {
        return CompletableFuture.supplyAsync(() -> {
            try {
                call.get();
                return "통과";
            } catch (IllegalStateException | IllegalArgumentException | SessionStateException e) {
                return "거절(" + e.getClass().getSimpleName() + "): " + e.getMessage();
            }
        });
    }

    // ── (a) RUNNING 전환 중 삭제 ──────────────────────────────────

    @Test
    @DisplayName("(a) 다른 트랜잭션이 행을 잠근 채 RUNNING 으로 전환 중 — LIVE·DYNAMIC·모의 단건 삭제는 PG 잠금 대기 뒤 RUNNING 으로 거절, 행 불변")
    void a_deleteWaitsThenRejectsRunning() throws Exception {
        live(9301, "PAPER", "STOPPED");
        dyn(9301, "PAPER", "STOPPED");
        paper(9701, "STOPPED");
        List<String> results = new ArrayList<>();
        for (String kind : List.of("LIVE", "DYNAMIC", "PAPER")) {
            Holder h = new Holder(j -> {
                switch (kind) {
                    case "LIVE" -> {
                        liveRepo.lockAndReadStatus(9301L);
                        j.update("UPDATE live_trading_session SET status='RUNNING' WHERE id=9301");
                    }
                    case "DYNAMIC" -> {
                        dynRepo.lockAndReadStatus(9301L);
                        j.update("UPDATE dynamic_session SET status='RUNNING' WHERE id=9301");
                    }
                    default -> {
                        j.queryForList("SELECT status FROM paper_trading.virtual_balance WHERE id=9701 FOR UPDATE");
                        j.update("UPDATE paper_trading.virtual_balance SET status='RUNNING' WHERE id=9701");
                    }
                }
            });
            CompletableFuture<String> del = async(() -> {
                switch (kind) {
                    case "LIVE" -> liveTradingService.deleteSession(9301L);
                    case "DYNAMIC" -> dynamicTradingService.deleteSession(9301L);
                    default -> paperTradingService.deleteSession(9701L);
                }
                return null;
            });
            awaitLockWaiters(1);
            assertThat(del).as(kind + " 삭제는 잠금 해제 전 끝나지 않음").isNotDone();
            h.commit();
            String r = del.get(20, TimeUnit.SECONDS);
            results.add(kind + " → " + r);
            assertThat(r).startsWith("거절").containsAnyOf("RUNNING", "실행 중인 세션");   // DYNAMIC 문구는 "실행 중인 세션"
        }
        assertThat(jdbc.queryForObject("SELECT status FROM live_trading_session WHERE id=9301", String.class)).isEqualTo("RUNNING");
        assertThat(jdbc.queryForObject("SELECT status FROM dynamic_session WHERE id=9301", String.class)).isEqualTo("RUNNING");
        assertThat(jdbc.queryForObject("SELECT status FROM paper_trading.virtual_balance WHERE id=9701", String.class)).isEqualTo("RUNNING");
        System.out.println("[DG-PG a] " + results);
    }

    // ── (b) 다건 뒤 대상 거절 → 앞 대상 불변 ─────────────────────

    @Test
    @DisplayName("(b) 다건 — 뒤 대상이 RUNNING·OPEN·CLOSING·PENDING·없는 ID 면 앞의 깨끗한 대상도 지우지 않음, 거절 뒤 잠금 잔존 없음")
    void b_bulkLaterRejectKeepsEarlier() throws Exception {
        paper(9711, "STOPPED");
        paperPos(9711, "CLOSED");
        paperOrder(9711, "FILLED");
        paper(9712, "STOPPED");
        paper(9713, "RUNNING");
        paper(9714, "STOPPED");
        paperPos(9714, "OPEN");
        paper(9715, "STOPPED");
        paperPos(9715, "CLOSING");
        paper(9716, "STOPPED");
        paperOrder(9716, "PENDING");
        String before = snapshot();
        for (long bad : new long[]{9713, 9714, 9715, 9716}) {
            assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(List.of(9711L, 9712L, bad)))
                    .isInstanceOf(IllegalStateException.class);
            assertThat(snapshot()).as("뒤 대상 " + bad + " 거절 — 전체 불변").isEqualTo(before);
        }
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(List.of(9711L, 9712L, 9799L)))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(snapshot()).as("없는 ID — 전체 불변").isEqualTo(before);
        // 거절 트랜잭션이 롤백되며 앞 대상 행 잠금도 풀렸다 — 다른 트랜잭션이 NOWAIT 로 잠글 수 있다
        new TransactionTemplate(txManager).executeWithoutResult(s ->
                assertThat(jdbc.queryForList("SELECT id FROM paper_trading.virtual_balance WHERE id IN (9711,9712) ORDER BY id FOR UPDATE NOWAIT", Long.class))
                        .containsExactly(9711L, 9712L));
        assertThat(paperCount("9711,9712")).isEqualTo(2);
    }

    // ── (c) 보호 522·587 혼합 ────────────────────────────────────

    @Test
    @DisplayName("(c) 보호 522·587 — 단건·혼합 다건 거절·불변, 경계 521·588 은 삭제")
    void c_protectedMixed() {
        for (long id : new long[]{521, 522, 550, 587, 588, 9721}) paper(id, "STOPPED");
        String before = snapshot();
        assertThatThrownBy(() -> paperTradingService.deleteSession(522L)).isInstanceOf(IllegalStateException.class).hasMessageContaining("보존 대상");
        assertThatThrownBy(() -> paperTradingService.deleteSession(587L)).isInstanceOf(IllegalStateException.class).hasMessageContaining("보존 대상");
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(List.of(9721L, 522L))).isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(List.of(587L, 9721L))).isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(List.of(521L, 550L, 588L))).isInstanceOf(IllegalStateException.class);
        assertThat(snapshot()).isEqualTo(before);
        paperTradingService.bulkDeleteSessions(List.of(588L, 521L));
        assertThat(paperCount("521,588")).isZero();
        assertThat(paperCount("522,550,587,9721")).isEqualTo(4);
    }

    // ── (d) 깨끗한 종료 PAPER 대조군 ─────────────────────────────

    @Test
    @DisplayName("(d) 대조군 — 잔여 없는 종료 PAPER: 모의 단건·다건 물리 삭제, LIVE·DYNAMIC PAPER soft-delete(DELETED)")
    void d_cleanControls() {
        paper(9731, "STOPPED");
        paperPos(9731, "CLOSED");
        paperOrder(9731, "FILLED");
        paper(9732, "STOPPED");
        paper(9733, "STOPPED");
        paperOrder(9733, "CANCELLED");
        live(9331, "PAPER", "STOPPED");
        dyn(9331, "PAPER", "EMERGENCY_STOPPED");
        paperTradingService.deleteSession(9731L);
        paperTradingService.bulkDeleteSessions(List.of(9733L, 9732L, 9733L));
        liveTradingService.deleteSession(9331L);
        dynamicTradingService.deleteSession(9331L);
        assertThat(paperCount("9731,9732,9733")).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM paper_trading.position WHERE session_id IN (9731,9732,9733)", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT status FROM live_trading_session WHERE id=9331", String.class)).isEqualTo("DELETED");
        assertThat(jdbc.queryForObject("SELECT status FROM dynamic_session WHERE id=9331", String.class)).isEqualTo("DELETED");
        verify(upbitOrderClient, never()).cancelOrder(any());
    }

    // ── (e) 다건 잠금 순서 ──────────────────────────────────────

    @Test
    @DisplayName("(e) 다건 잠금 순서 — 역순 요청 [9742,9741] 도 9741 부터 잠가 대기 중 9742 는 비어 있음(NOWAIT), 역순 동시 다건 20회 교착 0")
    void e_bulkLockOrderSorted() throws Exception {
        paper(9741, "STOPPED");
        paper(9742, "STOPPED");
        Holder h = new Holder(j -> j.queryForList("SELECT id FROM paper_trading.virtual_balance WHERE id=9741 FOR UPDATE"));
        CompletableFuture<String> bulk = async(() -> {
            paperTradingService.bulkDeleteSessions(List.of(9742L, 9741L));
            return null;
        });
        awaitLockWaiters(1);
        new TransactionTemplate(txManager).executeWithoutResult(s ->
                assertThat(jdbc.queryForList("SELECT id FROM paper_trading.virtual_balance WHERE id=9742 FOR UPDATE NOWAIT", Long.class))
                        .as("다건이 9741 을 기다리는 동안 9742 는 아직 잠그지 않았다").containsExactly(9742L));
        h.commit();
        assertThat(bulk.get(20, TimeUnit.SECONDS)).isEqualTo("통과");
        assertThat(paperCount("9741,9742")).isZero();

        int deadlocks = 0;
        List<String> outcomes = new ArrayList<>();
        for (int i = 0; i < 20; i++) {
            long x = 9750 + i * 2L;
            long y = x + 1;
            paper(x, "STOPPED");
            paper(y, "STOPPED");
            CountDownLatch go = new CountDownLatch(1);
            CompletableFuture<String> p = CompletableFuture.supplyAsync(() -> race(go, List.of(x, y)));
            CompletableFuture<String> q = CompletableFuture.supplyAsync(() -> race(go, List.of(y, x)));
            go.countDown();
            String rp = p.get(30, TimeUnit.SECONDS);
            String rq = q.get(30, TimeUnit.SECONDS);
            if (rp.contains("deadlock") || rq.contains("deadlock")) deadlocks++;
            outcomes.add(rp.substring(0, Math.min(rp.length(), 12)) + "/" + rq.substring(0, Math.min(rq.length(), 12)));
            assertThat(paperCount(x + "," + y)).isZero();
        }
        System.out.println("[DG-PG e] " + outcomes);
        assertThat(deadlocks).as("역순 동시 다건 교착").isZero();
    }

    private String race(CountDownLatch go, List<Long> ids) {
        try {
            go.await();
            paperTradingService.bulkDeleteSessions(ids);
            return "통과";
        } catch (IllegalArgumentException e) {
            return "없음400:" + e.getMessage();
        } catch (Exception e) {
            Throwable t = e;
            while (t.getCause() != null) t = t.getCause();
            return "오류:" + (t.getMessage() == null ? t.toString() : t.getMessage());
        }
    }

    // ── (f) 시작·삭제 경합 ──────────────────────────────────────

    @Test
    @DisplayName("(f) 시작·삭제 경합 — 실제 삭제 서비스가 트랜잭션을 쥔 동안 LIVE·DYNAMIC PAPER·DYNAMIC REAL 시작은 잠금 대기 뒤 DELETED 로 거절, 배정 검사 없음")
    void f_startDeleteRace() throws Exception {
        live(9341, "PAPER", "STOPPED");
        dyn(9342, "PAPER", "STOPPED");
        dyn(9343, "REAL", "STOPPED");
        List<String> results = new ArrayList<>();
        record Case(String name, Runnable delete, Supplier<Object> start, String table, long id) {}
        for (Case c : List.of(
                new Case("LIVE PAPER", () -> liveTradingService.deleteSession(9341L), () -> liveTradingService.startSession(9341L), "live_trading_session", 9341),
                new Case("DYNAMIC PAPER", () -> dynamicTradingService.deleteSession(9342L), () -> dynamicTradingService.startSession(9342L), "dynamic_session", 9342))) {
            clearInvocations(capitalReservationService);
            Holder h = new Holder(j -> c.delete().run());
            CompletableFuture<String> st = async(c.start());
            awaitLockWaiters(1);
            assertThat(st).as(c.name() + " 시작은 삭제 커밋 전 끝나지 않음").isNotDone();
            h.commit();
            String r = st.get(20, TimeUnit.SECONDS);
            results.add(c.name() + " → " + r);
            assertThat(r).startsWith("거절").contains("삭제된 세션");
            assertThat(jdbc.queryForObject("SELECT status FROM " + c.table() + " WHERE id=?", String.class, c.id())).isEqualTo("DELETED");
            verify(capitalReservationService, never()).checkSessionAllocation(any(), any(), any(), any());
        }
        // DYNAMIC REAL: 실자금 삭제는 서비스가 거절하므로, 같은 행 잠금 뒤 DELETED 로 바꾸는 트랜잭션으로 경합을 만든다(계좌 → 세션 잠금 경로).
        clearInvocations(capitalReservationService);
        Holder h = new Holder(j -> {
            dynRepo.lockAndReadStatus(9343L);
            j.update("UPDATE dynamic_session SET status='DELETED', version=version+1 WHERE id=9343");
        });
        CompletableFuture<String> st = async(() -> dynamicTradingService.startSession(9343L));
        awaitLockWaiters(1);
        assertThat(st).isNotDone();
        h.commit();
        String r = st.get(20, TimeUnit.SECONDS);
        results.add("DYNAMIC REAL → " + r);
        assertThat(r).startsWith("거절").contains("삭제된 세션");
        verify(capitalReservationService).lockAccountBeforeSession(any());
        verify(capitalReservationService, never()).checkSessionAllocation(any(), any(), any(), any());
        System.out.println("[DG-PG f] " + results);
    }

    @Test
    @DisplayName("(f2) 대조 — DELETED 아닌 LIVE·DYNAMIC PAPER STOPPED 시작은 PG 에서도 그대로 RUNNING")
    void f2_startStillWorks() {
        live(9351, "PAPER", "STOPPED");
        dyn(9352, "PAPER", "CREATED");
        assertThat(liveTradingService.startSession(9351L).getStatus()).isEqualTo("RUNNING");
        assertThat(dynamicTradingService.startSession(9352L).getStatus()).isEqualTo("RUNNING");
        liveTradingService.stopSession(9351L);
        dynamicTradingService.stopSession(9352L);
    }

    @Test
    @DisplayName("기록 — 대상 DB 의 Flyway 최종 버전(V96)과 서버 버전")
    void schemaVersion() {
        String v = jdbc.queryForObject("SELECT max(version::int)::text FROM flyway_schema_history WHERE success", String.class);
        System.out.println("[DG-PG schema] flyway max=" + v + " server=" + jdbc.queryForObject("SHOW server_version", String.class)
                + " db=" + jdbc.queryForObject("SELECT current_database()", String.class));
        assertThat(v).isEqualTo("96");
    }
}
