package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.exception.ExecutionChangedException;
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
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;

/**
 * 기대 실행 식별자 정지 — <b>격리 로컬 PostgreSQL</b>(새 임시 DB, Flyway)에서 실제 권고 잠금 경합 (12-02 야간 §1, 기점 43e13c76).
 * 환경 변수 {@code EX_PG_URL}(localhost 만)이 있을 때만 돈다.
 *
 * <p>위험한 끼어들기: 자동 정지가 기대 실행 E1 을 확인한 직후, 취소·청산 전에 사람이 정지하고 다시 시작해 새 실행 E2 가 생긴다. 그러면
 * 자동 정지의 취소·청산·상태 전이가 E2 에 적용된다. 계약: 확인과 정지 본체가 같은 세션 실행 잠금 안에 있고, 새 실행을 만드는
 * 시작·복구 재시작도 같은 잠금을 먼저 잡으므로 E2 는 자동 정지 트랜잭션이 끝날 때까지 만들어지지 않는다(PG 대기로 확인).</p>
 *
 * <p>멈춤 지점은 {@link SessionExecutionGuard} 의 실제 확인을 마친 직후(자동 정지)와 실제 잠금을 잡은 직후(시작)에 둔다. 거래소 주문·계좌
 * 동기화·알림은 대역이다. 행은 이 클래스가 만든 합성 행뿐이다.</p>
 */
@EnabledIfEnvironmentVariable(named = "EX_PG_URL", matches = "jdbc:postgresql://(localhost|127\\.0\\.0\\.1):\\d+/.+")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "spring.datasource.url=${EX_PG_URL}",
        "spring.datasource.driver-class-name=org.postgresql.Driver",
        "spring.datasource.username=${EX_PG_USER:trader}",
        "spring.datasource.password=",
        "spring.datasource.hikari.connection-init-sql=SET lock_timeout = '20s'",
        "spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.PostgreSQLDialect",
        "spring.sql.init.mode=never",
        "spring.flyway.enabled=true",
})
@ActiveProfiles("test")
@Import(TestRedisConfig.class)
@DisplayName("기대 실행 식별자 정지 PG — 확인 뒤 끼어든 정지·시작, 시작·복구 재시작 중 자동 정지, 같은/다른 실행")
class ExpectedExecutionStopPgTest {

    @Autowired private JdbcTemplate jdbc;
    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynRepo;
    @Autowired(required = false) private com.cryptoautotrader.core.portfolio.PortfolioManager portfolioManager;
    @SpyBean private SessionExecutionGuard guard;
    @MockBean private UpbitOrderClient upbitOrderClient;
    @MockBean private UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @MockBean private TelegramNotificationService telegramService;

    private static final String IDS = "9500 AND 9599";
    private ExecutorService pool;
    private final AtomicInteger n = new AtomicInteger();

    @BeforeEach
    void setUp() {
        wipe();
        if (portfolioManager != null) portfolioManager.syncTotalCapital(new BigDecimal("1000000000000"));
        pool = Executors.newCachedThreadPool(r -> new Thread(r, "ex-" + n.incrementAndGet()));
    }

    @AfterEach
    void tearDown() {
        pool.shutdownNow();
        Mockito.reset(guard);
        wipe();
    }

    private void wipe() {
        jdbc.update("DELETE FROM \"order\" WHERE session_id BETWEEN " + IDS);
        jdbc.update("DELETE FROM position WHERE session_id BETWEEN " + IDS);
        jdbc.update("DELETE FROM live_trading_session WHERE id BETWEEN " + IDS);
        jdbc.update("DELETE FROM dynamic_session WHERE id BETWEEN " + IDS);
    }

    private void out(String s) { System.out.println("[EXSTOP] " + s); }

    // ── 합성 행 ───────────────────────────────────────────────────

    private static final Timestamp E1_TS = Timestamp.from(Instant.parse("2026-12-02T06:00:00.123456Z"));

    private void live(long id, String status) {
        jdbc.update("INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type,started_at)"
                + " VALUES (?,'COMPOSITE_BREAKOUT','KRW-DOGE','H1',20000,20000,20000,?,'REAL',?)", id, status, E1_TS);
    }

    private void dyn(long id, String status) {
        jdbc.update("INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode,started_at)"
                + " VALUES (?,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,?,'PAPER',?)", id, status, E1_TS);
    }

    private Instant liveE(long id) { return liveRepo.findById(id).orElseThrow().getStartedAt(); }
    private Instant dynE(long id) { return dynRepo.findById(id).orElseThrow().getStartedAt(); }

    private String row(String table, long id) {
        return jdbc.queryForList("SELECT status,started_at,stopped_at,version FROM " + table + " WHERE id = ?", id).toString();
    }

    // ── 대기 확인: 시간이 아니라 PG 상태 ─────────────────────────

    private int advisoryWaiters() {
        return jdbc.queryForObject("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                + "AND wait_event_type = 'Lock' AND wait_event = 'advisory'", Integer.class);
    }

    private void awaitAdvisoryWaiters(int k) throws InterruptedException {
        long until = System.currentTimeMillis() + 10_000;
        while (advisoryWaiters() < k) {
            if (System.currentTimeMillis() > until) {
                throw new AssertionError("세션 실행 잠금(권고 잠금) 대기 연결이 " + k + "개가 되지 않음 (현재 " + advisoryWaiters() + ")");
            }
            Thread.sleep(50);
        }
    }

    // ── 멈춤 지점 ────────────────────────────────────────────────

    /** 이 스레드 이름으로 들어온 호출만 실제 처리 뒤 멈춘다. */
    private static final class Pause {
        final CountDownLatch reached = new CountDownLatch(1);
        final CountDownLatch release = new CountDownLatch(1);
        volatile String thread;

        Object hold(org.mockito.invocation.InvocationOnMock inv) throws Throwable {
            Object r = inv.callRealMethod();
            if (Thread.currentThread().getName().equals(thread)) {
                reached.countDown();
                if (!release.await(30, TimeUnit.SECONDS)) throw new AssertionError("멈춤 해제 없음");
            }
            return r;
        }
    }

    private Pause pauseAfterCheck() {
        Pause p = new Pause();
        Mockito.doAnswer(p::hold).when(guard).requireExpectedExecution(any(), anyLong(), any());
        return p;
    }

    private Pause pauseAfterStartLock() {
        Pause p = new Pause();
        Mockito.doAnswer(p::hold).when(guard).lockExecution(any(), anyLong());
        return p;
    }

    /** 이름 있는 스레드에서 실행 — 결과는 "통과" 또는 거절 예외 이름·문구. */
    private CompletableFuture<String> run(String[] nameOut, Supplier<Object> call) {
        CountDownLatch named = new CountDownLatch(1);
        CompletableFuture<String> f = CompletableFuture.supplyAsync(() -> {
            nameOut[0] = Thread.currentThread().getName();
            named.countDown();
            try {
                call.get();
                return "통과";
            } catch (ExecutionChangedException | SessionStateException | IllegalStateException | IllegalArgumentException e) {
                return "거절(" + e.getClass().getSimpleName() + "): " + e.getMessage();
            }
        }, pool);
        try {
            named.await(5, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        return f;
    }

    /** 앞 작업의 스레드 이름을 멈춤 대상으로 정한 뒤 실행 — 이름이 정해지기 전에 멈춤 지점에 닿지 않도록 래치로 늦춘다. */
    private CompletableFuture<String> runPaused(Pause p, Supplier<Object> call) throws InterruptedException {
        CountDownLatch go = new CountDownLatch(1);
        String[] name = new String[1];
        CompletableFuture<String> f = run(name, () -> {
            try {
                go.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
            return call.get();
        });
        p.thread = name[0];
        go.countDown();
        assertThat(p.reached.await(15, TimeUnit.SECONDS)).as("멈춤 지점 도달").isTrue();
        return f;
    }

    // ── ① 확인 뒤 끼어든 사람의 정지·시작 ────────────────────────

    @Test
    @DisplayName("① LIVE stop(E1) 확인 직후 사람이 정지·시작 — 시작은 권고 잠금 대기, 자동 정지는 E2 를 건드리지 않고 끝난 뒤 E2 RUNNING")
    void liveStopCheckedThenHumanStopStart() throws Exception {
        live(9501, "RUNNING");
        Instant e1 = liveE(9501);
        Pause p = pauseAfterCheck();
        CompletableFuture<String> auto = runPaused(p, () -> liveTradingService.stopSession(9501L, e1));

        liveTradingService.stopSession(9501L);   // 사람: 기대값 없는 기존 정지는 잠금을 기다리지 않는다
        assertThat(liveRepo.findById(9501L).orElseThrow().getStatus()).isEqualTo("STOPPED");
        CompletableFuture<String> start = run(new String[1], () -> liveTradingService.startSession(9501L));
        awaitAdvisoryWaiters(1);
        assertThat(start).as("자동 정지 트랜잭션이 끝나기 전에는 새 실행이 생기지 않는다").isNotDone();
        out("① 대기 확인 advisoryWaiters=" + advisoryWaiters() + " 행=" + row("live_trading_session", 9501));

        p.release.countDown();
        String a = auto.get(20, TimeUnit.SECONDS);
        String s = start.get(20, TimeUnit.SECONDS);
        out("① 자동=" + a + " / 시작=" + s + " / 최종=" + row("live_trading_session", 9501));
        assertThat(a).startsWith("거절(SessionStateException)");
        assertThat(s).isEqualTo("통과");
        var fin = liveRepo.findById(9501L).orElseThrow();
        assertThat(fin.getStatus()).isEqualTo("RUNNING");
        assertThat(fin.getStartedAt()).isNotEqualTo(e1);
    }

    @Test
    @DisplayName("① DYNAMIC stop(E1) 확인 직후 사람이 정지·시작 — 같은 계약")
    void dynamicStopCheckedThenHumanStopStart() throws Exception {
        dyn(9502, "RUNNING");
        Instant e1 = dynE(9502);
        Pause p = pauseAfterCheck();
        CompletableFuture<String> auto = runPaused(p, () -> dynamicTradingService.stopSession(9502L, e1));

        dynamicTradingService.stopSession(9502L);
        CompletableFuture<String> start = run(new String[1], () -> dynamicTradingService.startSession(9502L));
        awaitAdvisoryWaiters(1);
        assertThat(start).isNotDone();

        p.release.countDown();
        String a = auto.get(20, TimeUnit.SECONDS);
        String s = start.get(20, TimeUnit.SECONDS);
        out("① DYN 자동=" + a + " / 시작=" + s + " / 최종=" + row("dynamic_session", 9502));
        assertThat(a).startsWith("거절(IllegalStateException)");
        assertThat(s).isEqualTo("통과");
        var fin = dynRepo.findById(9502L).orElseThrow();
        assertThat(fin.getStatus()).isEqualTo("RUNNING");
        assertThat(fin.getStartedAt()).isNotEqualTo(e1);
    }

    @Test
    @DisplayName("① LIVE·DYNAMIC emergency-stop(E1) 확인 직후 사람이 정지·시작 — 비상정지는 E1 에만 적용되고 E2 는 그 뒤 RUNNING")
    void emergencyCheckedThenHumanStopStart() throws Exception {
        live(9503, "RUNNING");
        dyn(9503, "RUNNING");
        Instant le = liveE(9503);
        Instant de = dynE(9503);

        Pause p = pauseAfterCheck();
        CompletableFuture<String> auto = runPaused(p, () -> liveTradingService.emergencyStopSession(9503L, le));
        liveTradingService.stopSession(9503L);
        CompletableFuture<String> start = run(new String[1], () -> liveTradingService.startSession(9503L));
        awaitAdvisoryWaiters(1);
        assertThat(start).isNotDone();
        p.release.countDown();
        String a = auto.get(20, TimeUnit.SECONDS);
        String s = start.get(20, TimeUnit.SECONDS);
        out("① LIVE 비상 자동=" + a + " / 시작=" + s + " / 최종=" + row("live_trading_session", 9503));
        assertThat(s).isEqualTo("통과");
        assertThat(liveRepo.findById(9503L).orElseThrow().getStatus()).isEqualTo("RUNNING");
        assertThat(liveRepo.findById(9503L).orElseThrow().getStartedAt()).isNotEqualTo(le);

        Mockito.reset(guard);
        Pause q = pauseAfterCheck();
        CompletableFuture<String> auto2 = runPaused(q, () -> dynamicTradingService.emergencyStop(9503L, de));
        dynamicTradingService.stopSession(9503L);
        CompletableFuture<String> start2 = run(new String[1], () -> dynamicTradingService.startSession(9503L));
        awaitAdvisoryWaiters(1);
        assertThat(start2).isNotDone();
        q.release.countDown();
        String a2 = auto2.get(20, TimeUnit.SECONDS);
        String s2 = start2.get(20, TimeUnit.SECONDS);
        out("① DYN 비상 자동=" + a2 + " / 시작=" + s2 + " / 최종=" + row("dynamic_session", 9503));
        assertThat(s2).isEqualTo("통과");
        assertThat(dynRepo.findById(9503L).orElseThrow().getStatus()).isEqualTo("RUNNING");
        assertThat(dynRepo.findById(9503L).orElseThrow().getStartedAt()).isNotEqualTo(de);
    }

    // ── ② 시작·복구 재시작이 잠금을 쥔 동안 들어온 자동 정지 ────────

    @Test
    @DisplayName("② LIVE 시작이 잠금을 쥔 동안 stop(E1) — 권고 잠금 대기 뒤 409 EXECUTION_CHANGED, E2 RUNNING 불변")
    void liveStartHoldsLockAutoStopWaitsThenRejected() throws Exception {
        live(9511, "STOPPED");
        Instant e1 = liveE(9511);
        Pause p = pauseAfterStartLock();
        CompletableFuture<String> start = runPaused(p, () -> liveTradingService.startSession(9511L));

        CompletableFuture<String> auto = run(new String[1], () -> liveTradingService.stopSession(9511L, e1));
        awaitAdvisoryWaiters(1);
        assertThat(auto).isNotDone();
        p.release.countDown();
        String s = start.get(20, TimeUnit.SECONDS);
        String a = auto.get(20, TimeUnit.SECONDS);
        String after = row("live_trading_session", 9511);
        out("② LIVE 시작=" + s + " / 자동=" + a + " / 최종=" + after);
        assertThat(s).isEqualTo("통과");
        assertThat(a).startsWith("거절(ExecutionChangedException)");
        var fin = liveRepo.findById(9511L).orElseThrow();
        assertThat(fin.getStatus()).isEqualTo("RUNNING");
        assertThat(fin.getStartedAt()).isNotEqualTo(e1);
        Mockito.verifyNoInteractions(upbitOrderClient);
    }

    @Test
    @DisplayName("② LIVE 거래소 복구 재시작이 잠금을 쥔 동안 emergency-stop(E1) — 대기 뒤 409, 재시작된 E2 RUNNING 불변")
    void liveRestartHoldsLockAutoEmergencyWaitsThenRejected() throws Exception {
        live(9512, "EMERGENCY_STOPPED");
        Instant e1 = liveE(9512);
        Pause p = pauseAfterStartLock();
        CompletableFuture<String> restart = runPaused(p, () -> liveTradingService.restartAfterExchangeRecovery(9512L));

        CompletableFuture<String> auto = run(new String[1], () -> liveTradingService.emergencyStopSession(9512L, e1));
        awaitAdvisoryWaiters(1);
        assertThat(auto).isNotDone();
        p.release.countDown();
        String r = restart.get(20, TimeUnit.SECONDS);
        String a = auto.get(20, TimeUnit.SECONDS);
        out("② LIVE 복구 재시작=" + r + " / 자동 비상=" + a + " / 최종=" + row("live_trading_session", 9512));
        assertThat(r).isEqualTo("통과");
        assertThat(a).startsWith("거절(ExecutionChangedException)");
        var fin = liveRepo.findById(9512L).orElseThrow();
        assertThat(fin.getStatus()).isEqualTo("RUNNING");
        assertThat(fin.getStartedAt()).isNotEqualTo(e1);
    }

    @Test
    @DisplayName("② DYNAMIC 시작이 잠금을 쥔 동안 emergency-stop(E1) — 대기 뒤 409, E2 RUNNING 불변")
    void dynamicStartHoldsLockAutoEmergencyWaitsThenRejected() throws Exception {
        dyn(9513, "STOPPED");
        Instant e1 = dynE(9513);
        Pause p = pauseAfterStartLock();
        CompletableFuture<String> start = runPaused(p, () -> dynamicTradingService.startSession(9513L));

        CompletableFuture<String> auto = run(new String[1], () -> dynamicTradingService.emergencyStop(9513L, e1));
        awaitAdvisoryWaiters(1);
        assertThat(auto).isNotDone();
        p.release.countDown();
        String s = start.get(20, TimeUnit.SECONDS);
        String a = auto.get(20, TimeUnit.SECONDS);
        out("② DYN 시작=" + s + " / 자동 비상=" + a + " / 최종=" + row("dynamic_session", 9513));
        assertThat(s).isEqualTo("통과");
        assertThat(a).startsWith("거절(ExecutionChangedException)");
        assertThat(dynRepo.findById(9513L).orElseThrow().getStatus()).isEqualTo("RUNNING");
    }

    // ── ③ 경합 없는 같은/다른 실행 (PG 시간 정밀도) ─────────────────

    @Test
    @DisplayName("③ PG 마이크로초 started_at — 같은 값은 정지, 1µs 다른 값은 409 변경 0, 잠금이 남지 않는다")
    void exactMatchOnPg() {
        live(9521, "RUNNING");
        dyn(9521, "RUNNING");
        Instant le = liveE(9521);
        Instant de = dynE(9521);
        String beforeL = row("live_trading_session", 9521);
        String beforeD = row("dynamic_session", 9521);
        org.assertj.core.api.Assertions.assertThatThrownBy(() -> liveTradingService.stopSession(9521L, le.plusNanos(1000)))
                .isInstanceOf(ExecutionChangedException.class);
        org.assertj.core.api.Assertions.assertThatThrownBy(() -> dynamicTradingService.emergencyStop(9521L, de.minusNanos(1000)))
                .isInstanceOf(ExecutionChangedException.class);
        assertThat(row("live_trading_session", 9521)).isEqualTo(beforeL);
        assertThat(row("dynamic_session", 9521)).isEqualTo(beforeD);
        assertThat(liveTradingService.stopSession(9521L, le).getStatus()).isEqualTo("STOPPED");
        assertThat(dynamicTradingService.emergencyStop(9521L, de).getStatus()).isEqualTo("EMERGENCY_STOPPED");
        assertThat(jdbc.queryForObject("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'", Integer.class))
                .as("트랜잭션 수명 잠금 — 끝난 뒤 남지 않는다").isZero();
    }
}
