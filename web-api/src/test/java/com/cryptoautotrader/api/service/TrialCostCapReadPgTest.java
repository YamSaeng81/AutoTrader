package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.controller.TrialCostCapController;
import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.dto.TrialCostCapView;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.TestRedisConfig;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

/**
 * 시험 누적 한도 GET — <b>격리 PostgreSQL</b> 직접 사례 1묶음 (읽기 API 1단계, 2026-11-29). 합성 데이터만 쓴다.
 *
 * <ol>
 *   <li>동시 수정 중 GET 이 섞인 값을 내지 않는다: 다른 트랜잭션이 회원 행(기준 시각 전으로)과 BUY 행(추가)을 함께 바꾸고, GET 이 회원 질의를 끝낸 뒤
 *       {@code "order"} 질의에서 잠금 대기하는 동안 커밋한다. 제품 경로(REPEATABLE READ)는 앞 상태 하나만, 대조군(READ COMMITTED 로 같은 계산)은
 *       "회원 유효 + 새 행 포함"의 섞인 값을 낸다 — 시험이 섞임을 잡는다는 직접 근거.</li>
 *   <li>조회 실패(잠금 시간 초과) → 읽기 서비스는 예외, 컨트롤러는 503 {@code TRIAL_COST_CAP_READ_FAILED} 이고 값이 없다.</li>
 *   <li>GET 은 계좌 잠금({@code account_capital_lock})을 잡지 않는다 — 다른 트랜잭션이 잠금을 쥐고 있어도 즉시 끝나고, 같은 값을 낸다.</li>
 * </ol>
 *
 * <p>환경 변수 {@code TC_PG_URL} 이 있을 때만 돈다. 대상은 격리 DB 여야 한다.</p>
 */
@EnabledIfEnvironmentVariable(named = "TC_PG_URL", matches = ".+")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "spring.datasource.url=${TC_PG_URL}",
        "spring.datasource.driver-class-name=org.postgresql.Driver",
        "spring.datasource.username=${TC_PG_USER:trader}",
        "spring.datasource.password=${TC_PG_PASSWORD:}",
        "spring.datasource.hikari.connection-init-sql=SET lock_timeout = '4s'",
        "spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.PostgreSQLDialect",
        "spring.sql.init.mode=never",
        "spring.flyway.enabled=true",
})
@ActiveProfiles("test")
@Import(TestRedisConfig.class)
@DisplayName("시험 누적 한도 GET (PG) — 동시 수정 중 스냅숏 비혼합(대조군 혼합)·조회 실패 503·계좌 잠금 비간섭")
class TrialCostCapReadPgTest {

    private static final BigDecimal SESSION_KRW = new BigDecimal("100000");

    @Autowired private TrialCostCap cap;
    @Autowired private TrialCostCapReadService readService;
    @Autowired private TrialCostCapController controller;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private com.cryptoautotrader.api.repository.OrderRepository orderRepository;
    @Autowired private PlatformTransactionManager txManager;
    @Autowired private JdbcTemplate jdbc;

    @MockBean private MarketDataSyncService marketDataSyncService;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitOrderClient upbitOrderClient;
    @MockBean private TelegramNotificationService telegramService;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient upbitWebSocketClient;

    private final List<Long> liveIds = new ArrayList<>();
    private final ExecutorService pool = Executors.newFixedThreadPool(3);
    private Instant epoch;

    @BeforeEach
    void setUp() {
        assertThat(jdbc.queryForObject("SELECT version()", String.class)).as("실제 PostgreSQL").startsWith("PostgreSQL");
        epoch = Instant.now().minus(1, ChronoUnit.HOURS).truncatedTo(ChronoUnit.SECONDS);
        cap.configure(null, null, null, null, null, null, null);
    }

    @AfterEach
    void tearDown() {
        pool.shutdownNow();
        cap.configure(null, null, null, null, null, null, null);
        for (Long id : liveIds) {
            jdbc.update("DELETE FROM \"order\" WHERE session_kind = 'LIVE' AND session_id = ?", id);
            jdbc.update("DELETE FROM live_trading_session WHERE id = ?", id);
        }
    }

    // ── 도우미 ────────────────────────────────────────────────────────────────

    private Long live() {
        LiveTradingSessionEntity s = liveRepo.save(LiveTradingSessionEntity.builder()
                .sessionType("REAL").strategyType("DAILY_SMA20").coinPair("KRW-BTC").timeframe("H1")
                .initialCapital(SESSION_KRW).availableKrw(SESSION_KRW).totalAssetKrw(SESSION_KRW)
                .investRatio(new BigDecimal("0.1000")).status("RUNNING")
                .strategyParams(new HashMap<>(Map.of("timeframe", "H1"))).stopLossPct(new BigDecimal("3.0"))
                .maxHoldHours(LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS).build());
        liveIds.add(s.getId());
        return s.getId();
    }

    private void enable(Long liveId) {
        cap.configure("tc-read-pg", "50000", "1000", epoch.toString().replace("Z", "+00:00"), "0.0025", "LIVE:" + liveId, "REJECT");
    }

    /** UNKNOWN 시장가 BUY 1행 — 같은 스레드의 트랜잭션이 있으면 그 안에서 저장된다. */
    private void insertBuy(Long sid, String qty) {
        orderRepository.saveAndFlush(com.cryptoautotrader.api.entity.OrderEntity.builder().sessionKind("LIVE").sessionId(sid)
                .coinPair("KRW-BTC").side("BUY").orderType("MARKET").quantity(new BigDecimal(qty)).state("UNKNOWN").build());
    }

    /** {@code "order"} 를 읽으려다 잠금을 기다리는 다른 백엔드가 생길 때까지 — 최대 3초. */
    private boolean waitForOrderLockWaiter() throws InterruptedException {
        for (int i = 0; i < 150; i++) {
            Integer n = jdbc.queryForObject("SELECT COUNT(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                    + "AND pid <> pg_backend_pid() AND query LIKE '%FROM \"order\" WHERE upper(side)%'", Integer.class);
            if (n != null && n > 0) return true;
            Thread.sleep(20);
        }
        return false;
    }

    /**
     * 다른 트랜잭션: 회원 세션을 기준 시각 전으로 바꾸고 BUY 행 1개를 넣은 뒤 {@code "order"} 를 배타 잠금하고 기다린다.
     * {@code reader} 가 회원 질의를 끝내고 {@code "order"} 질의에서 대기하면 커밋한다.
     */
    private <T> T interleave(Long sid, Callable<T> reader) throws Exception {
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        Future<?> writer = pool.submit(() -> new TransactionTemplate(txManager).executeWithoutResult(st -> {
            jdbc.update("UPDATE live_trading_session SET created_at = ? WHERE id = ?",
                    Timestamp.from(Instant.parse("2000-01-01T00:00:00Z")), sid);
            insertBuy(sid, "5000");
            jdbc.execute("LOCK TABLE \"order\" IN ACCESS EXCLUSIVE MODE");
            locked.countDown();
            try {
                release.await(10, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }));
        assertThat(locked.await(5, TimeUnit.SECONDS)).isTrue();
        Future<T> r = pool.submit(reader);
        boolean waited = waitForOrderLockWaiter();
        release.countDown();
        writer.get(10, TimeUnit.SECONDS);
        T out = r.get(10, TimeUnit.SECONDS);
        assertThat(waited).as("읽기가 회원 질의를 끝내고 \"order\" 질의에서 대기한 상태에서 커밋됨").isTrue();
        return out;
    }

    // ── 시험 ──────────────────────────────────────────────────────────────────

    @Test
    @DisplayName("① 동시 수정 중 GET — 제품(REPEATABLE READ)은 앞 상태 하나만, 대조군(READ COMMITTED)은 섞인 값")
    void snapshotNotMixed() throws Exception {
        // 제품 경로
        Long a = live();
        insertBuy(a, "10000");   // 상한 10025
        enable(a);
        TrialCostCapView v = interleave(a, () -> readService.read());
        assertThat(v.members().get(0).memberValid()).as("앞 상태 — 회원 유효").isTrue();
        assertThat(v.usage().boundKrw()).as("앞 상태 — 새 행 미포함").isEqualByComparingTo("11025");
        assertThat(v.usage().rows()).isEqualTo(1);
        assertThat(v.blockingProblem()).isNull();
        // 커밋 뒤 새 읽기 — 뒤 상태 하나만
        TrialCostCapView after = readService.read();
        assertThat(after.members().get(0).memberValid()).isFalse();
        assertThat(after.members().get(0).problems()).containsExactly("BEFORE_EPOCH");
        assertThat(after.usage().boundKrw()).isEqualByComparingTo("16037.5");
        assertThat(after.blockingProblem()).isEqualTo(TrialCostCap.MEMBER_INVALID);

        // 대조군 — 같은 계산을 READ COMMITTED 로: 시험이 섞임을 잡는지
        Long b = live();
        insertBuy(b, "10000");
        enable(b);
        TransactionTemplate rc = new TransactionTemplate(txManager);
        rc.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        rc.setReadOnly(true);
        TrialCostCap.Snapshot mixed = interleave(b, () -> rc.execute(st -> cap.snapshot()));
        assertThat(mixed.members().get(0).valid()).as("대조군 — 회원은 앞 상태").isTrue();
        assertThat(mixed.usage().bound()).as("대조군 — 행은 뒤 상태(섞임)").isEqualByComparingTo("16037.5");
    }

    @Test
    @DisplayName("② 조회 실패(잠금 시간 초과) — 서비스 예외, 컨트롤러 503·READ_FAILED·data 없음(0 아님)")
    void readFailure() throws Exception {
        Long a = live();
        insertBuy(a, "10000");
        enable(a);
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        Future<?> holder = pool.submit(() -> new TransactionTemplate(txManager).executeWithoutResult(st -> {
            jdbc.execute("LOCK TABLE \"order\" IN ACCESS EXCLUSIVE MODE");
            locked.countDown();
            try {
                release.await(30, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }));
        try {
            assertThat(locked.await(5, TimeUnit.SECONDS)).isTrue();
            assertThatThrownBy(() -> readService.read()).isInstanceOf(RuntimeException.class);
            ResponseEntity<ApiResponse<TrialCostCapView>> resp = controller.get();
            assertThat(resp.getStatusCode().value()).isEqualTo(503);
            assertThat(resp.getBody()).isNotNull();
            assertThat(resp.getBody().isSuccess()).isFalse();
            assertThat(resp.getBody().getData()).isNull();
            assertThat(resp.getBody().getError().getCode()).isEqualTo(TrialCostCapController.READ_FAILED);
        } finally {
            release.countDown();
            holder.get(10, TimeUnit.SECONDS);
        }
        // 잠금이 풀리면 정상 값
        assertThat(readService.read().usage().boundKrw()).isEqualByComparingTo("11025");
    }

    @Test
    @DisplayName("③ 다른 트랜잭션이 계좌 잠금을 쥐고 있어도 GET 은 기다리지 않고 같은 값")
    void doesNotTakeAccountLock() throws Exception {
        Long a = live();
        insertBuy(a, "10000");
        enable(a);
        TrialCostCapView before = readService.read();
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        Future<?> holder = pool.submit(() -> new TransactionTemplate(txManager).executeWithoutResult(st -> {
            jdbc.queryForList("SELECT id FROM account_capital_lock WHERE id = 1 FOR UPDATE");
            locked.countDown();
            try {
                release.await(30, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }));
        try {
            assertThat(locked.await(5, TimeUnit.SECONDS)).isTrue();
            long t = System.nanoTime();
            TrialCostCapView during = pool.submit(() -> readService.read()).get(3, TimeUnit.SECONDS);
            assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - t)).isLessThan(3000);
            assertThat(during.usage()).isEqualTo(before.usage());
            assertThat(during.members()).isEqualTo(before.members());
        } finally {
            release.countDown();
            holder.get(10, TimeUnit.SECONDS);
        }
    }
}
