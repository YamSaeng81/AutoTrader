package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.OrderRequest;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.support.TestRedisConfig;
import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.exchange.upbit.UpbitRestClient;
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
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.reset;

/**
 * <b>감시 임대 관문 — 실제 예약 경로·격리 PostgreSQL</b> (12-02 감시 보호 최소 구현).
 *
 * <p>제품 매수 경계 그대로 부른다: 한 트랜잭션에서 슬롯(포지션) 저장 → {@link OrderExecutionEngine#reserveAndPrepareIntent}
 * (계좌 잠금 → ①-4 시험 누적 한도 → ①-5 감시 임대 → 등록 풀 → 손실 → 계좌 여력 → ④-0 임대 재확인 → 차감 → 의도).
 * 기한은 주입한 단조 시계로 움직인다(실시간 sleep 없음). 환경 변수 {@code TC_PG_URL} 이 있을 때만 돈다. 대상은 격리 DB 여야 한다.</p>
 */
@EnabledIfEnvironmentVariable(named = "TC_PG_URL", matches = ".+")
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "spring.datasource.url=${TC_PG_URL}",
        "spring.datasource.driver-class-name=org.postgresql.Driver",
        "spring.datasource.username=${TC_PG_USER:trader}",
        "spring.datasource.password=${TC_PG_PASSWORD:}",
        "spring.datasource.hikari.connection-init-sql=SET lock_timeout = '20s'",
        "spring.jpa.properties.hibernate.dialect=org.hibernate.dialect.PostgreSQLDialect",
        "spring.sql.init.mode=never",
        "spring.flyway.enabled=true",
})
@ActiveProfiles("test")
@Import(TestRedisConfig.class)
@DisplayName("감시 임대 — 최초 무임대·기동 교체·TTL 만료·유효 승인·동시 갱신/예약·다른 holder/설정 오류·보호 청산/회원 밖 무영향·한도 우선 (격리 PG)")
class SupervisionLeasePgTest {

    private static final BigDecimal BUY = new BigDecimal("10000");
    private static final BigDecimal SESSION_KRW = new BigDecimal("100000");
    private static final String HOLDER = "pair-cont-test";
    private static final String PIN = "a".repeat(64);
    private static final long SEC = 1_000_000_000L;

    @Autowired private SupervisionLease lease;
    @Autowired private TrialCostCap trialCostCap;
    @Autowired private CapitalPoolLimits limits;
    @Autowired private OrderExecutionEngine orderExecutionEngine;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private PositionRepository positionRepository;
    @Autowired private PlatformTransactionManager txManager;
    @Autowired private JdbcTemplate jdbc;
    @Autowired(required = false) private com.cryptoautotrader.core.portfolio.PortfolioManager portfolioManager;

    @MockBean private MarketDataSyncService marketDataSyncService;
    @MockBean private UpbitRestClient upbitRestClient;
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitOrderClient upbitOrderClient;
    @MockBean private TelegramNotificationService telegramService;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @MockBean private com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient upbitWebSocketClient;
    @SpyBean private PoolLossGuard poolLossGuard;

    private final AtomicLong clock = new AtomicLong(1_000_000L * SEC);
    private String savedStage;
    private BigDecimal savedTotal;
    private BigDecimal savedPer;
    private Integer savedSlots;
    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();

    @BeforeEach
    void setUp() {
        if (portfolioManager != null) portfolioManager.syncTotalCapital(new BigDecimal("1000000000000"));
        assertThat(jdbc.queryForObject("SELECT version()", String.class)).as("실제 PostgreSQL").startsWith("PostgreSQL");
        com.cryptoautotrader.api.support.OpenBuyLedger.quiesce(jdbc);
        savedStage = limits.getStage();
        savedTotal = limits.getTotalCapKrw();
        savedPer = limits.getPerPositionCapKrw();
        savedSlots = limits.getMaxConcurrentPositions();
        limits.setStage("SLPG_" + UUID.randomUUID().toString().substring(0, 8));
        limits.setMaxConcurrentPositions((int) positionRepository.countPoolSlots(-1L) + 50);
        limits.setPerPositionCapKrw(new BigDecimal("50000"));
        limits.setTotalCapKrw(positionRepository.sumPoolExposureKrw(-1L).add(new BigDecimal("100000000")));
        poolLossGuard.setEnabledSetting(false);
        trialCostCap.configure(null, null, null, null, null, null, null);
        lease.useClock(clock::get);
        lease.configure(null, null, null, null);
    }

    @AfterEach
    void tearDown() {
        reset(poolLossGuard);
        lease.configure(null, null, null, null);
        lease.useClock(null);
        trialCostCap.configure(null, null, null, null, null, null, null);
        for (Long id : liveIds) cleanup("LIVE", id, "live_trading_session");
        for (Long id : dynIds) cleanup("DYNAMIC", id, "dynamic_session");
        jdbc.update("DELETE FROM capital_stage_baseline WHERE stage = ?", limits.getStage());
        limits.setStage(savedStage);
        limits.setTotalCapKrw(savedTotal);
        limits.setPerPositionCapKrw(savedPer);
        limits.setMaxConcurrentPositions(savedSlots);
    }

    private void cleanup(String kind, Long id, String table) {
        // ⑫ 의 매도 의도는 커밋 뒤 실행기로 넘어가 비동기로 trade_log 를 남길 수 있다 — 지우는 사이 새 행이 생기면 다시 지운다(시험 정리만).
        for (int attempt = 0; ; attempt++) {
            try {
                jdbc.update("DELETE FROM trade_log WHERE order_id IN (SELECT id FROM \"order\" WHERE session_kind = ? AND session_id = ?)", kind, id);
                jdbc.update("DELETE FROM \"order\" WHERE session_kind = ? AND session_id = ?", kind, id);
                break;
            } catch (org.springframework.dao.DataIntegrityViolationException e) {
                if (attempt >= 20) throw e;
                try { Thread.sleep(250); } catch (InterruptedException ie) { Thread.currentThread().interrupt(); }
            }
        }
        jdbc.update("DELETE FROM position_cleanup WHERE session_kind = ? AND session_id = ?", kind, id);
        jdbc.update("DELETE FROM position WHERE session_kind = ? AND session_id = ?", kind, id);
        jdbc.update("DELETE FROM " + table + " WHERE id = ?", id);
    }

    // ── 도우미 ────────────────────────────────────────────────────────────────

    private void enable(String members) {
        lease.configure(members, HOLDER, PIN, "900");
    }

    private SupervisionLease.RenewResult renew(String target, int ttl) {
        return lease.renew(new SupervisionLease.RenewRequest(target, HOLDER, lease.productBootId(), PIN, ttl));
    }

    private LiveTradingSessionEntity newLive() {
        LiveTradingSessionEntity s = LiveTradingSessionEntity.builder()
                .sessionType("REAL").strategyType("DAILY_SMA20").coinPair("KRW-BTC").timeframe("H1")
                .initialCapital(SESSION_KRW).availableKrw(SESSION_KRW).totalAssetKrw(SESSION_KRW)
                .investRatio(new BigDecimal("0.1000")).status("RUNNING")
                .strategyParams(new HashMap<>(Map.of("timeframe", "H1"))).stopLossPct(new BigDecimal("3.0"))
                .maxHoldHours(LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS).build();
        s = liveRepo.save(s);
        liveIds.add(s.getId());
        return s;
    }

    private Long newDynamic() {
        Long id = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2").timeframe("H1")
                .initialCapital(SESSION_KRW).availableKrw(SESSION_KRW).totalAssetKrw(SESSION_KRW)
                .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING").scanState("SCANNING").tradingMode("REAL")
                .maxCandidateSize(30).targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60).build()).getId();
        dynIds.add(id);
        return id;
    }

    record R(Long orderId, String code) {
        boolean approved() { return orderId != null; }
        String label() { return approved() ? "ok" : code; }
    }

    private Long slotAndReserve(String kind, Long sid, String coin, BigDecimal amount) {
        PositionEntity.PositionEntityBuilder b = PositionEntity.builder().rulesetHash("sl-pg")
                .coinPair(coin).side("BUY").entryPrice(new BigDecimal("100")).avgPrice(new BigDecimal("100"))
                .size(BigDecimal.ZERO).investedKrw(amount).entryAllocationKrw(amount).status("OPEN").sessionId(sid);
        if ("DYNAMIC".equals(kind)) b.sessionKind("DYNAMIC");
        PositionEntity saved = positionRepository.save(b.build());
        OrderRequest o = new OrderRequest();
        o.setCoinPair(coin); o.setSide("BUY"); o.setOrderType("MARKET"); o.setQuantity(amount);
        o.setReason("감시 임대 PG"); o.setSignalPrice(new BigDecimal("100"));
        o.setSessionId(sid); o.setSessionKind(kind); o.setPositionId(saved.getId());
        return orderExecutionEngine.reserveAndPrepareIntent(o);
    }

    private R reserve(String kind, Long sid, String coin) {
        TransactionTemplate tx = new TransactionTemplate(txManager);
        tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        try {
            return new R(tx.execute(st -> slotAndReserve(kind, sid, coin, BUY)), null);
        } catch (OrderExecutionEngine.ReservationRejected rej) {
            return new R(null, rej.getCode());
        }
    }

    private long buyRows(String kind, Long sid) {
        return jdbc.queryForObject("SELECT count(*) FROM \"order\" WHERE session_kind = ? AND session_id = ? AND side = 'BUY'",
                Long.class, kind, sid);
    }

    private long openSlots(String kind, Long sid) {
        return jdbc.queryForObject("SELECT count(*) FROM position WHERE session_kind = ? AND session_id = ? AND status = 'OPEN'",
                Long.class, kind, sid);
    }

    private BigDecimal available(String kind, Long sid) {
        return jdbc.queryForObject("SELECT available_krw FROM " + ("LIVE".equals(kind) ? "live_trading_session" : "dynamic_session")
                + " WHERE id = ?", BigDecimal.class, sid);
    }

    /** 거절은 차감·의도·슬롯 0. */
    private void assertNothingChanged(String kind, Long sid) {
        assertThat(buyRows(kind, sid)).as("의도 0").isZero();
        assertThat(available(kind, sid)).as("차감 0").isEqualByComparingTo(SESSION_KRW);
        assertThat(openSlots(kind, sid)).as("슬롯 롤백").isZero();
    }

    private void mark(String key, Object value) {
        System.out.println("[SLPG] " + key + " " + value);
    }

    // ── 사례 ──────────────────────────────────────────────────────────────────

    @Test
    @DisplayName("① 비활성(설정 없음) — 기존 동작: 임대 없이 회원 후보 세션 매수 승인·차감 1")
    void c1_disabledUnchanged() {
        Long d = newDynamic();
        R r = reserve("DYNAMIC", d, "KRW-SOL");
        mark("c1", r);
        assertThat(r.approved()).isTrue();
        assertThat(available("DYNAMIC", d)).isEqualByComparingTo(SESSION_KRW.subtract(BUY));
        assertThat((Boolean) lease.view().get("enabled")).isFalse();
    }

    @Test
    @DisplayName("② 최초 무임대 — 기동 직후 회원 신규 매수 거절(ABSENT)·차감/의도/슬롯 0. GET 은 임대를 만들지 않고 핀을 싣지 않는다")
    void c2_freshBootNoLease() {
        Long d = newDynamic();
        enable("DYNAMIC:" + d);
        Map<String, Object> v1 = lease.view();
        R r = reserve("DYNAMIC", d, "KRW-SOL");
        Map<String, Object> v2 = lease.view();
        mark("c2", r + " view=" + v2);
        assertThat(r.code()).isEqualTo(SupervisionLease.ABSENT);
        assertNothingChanged("DYNAMIC", d);
        assertThat(v1.toString()).doesNotContain(PIN);
        assertThat(v2.toString()).doesNotContain(PIN).contains("valid=false");
    }

    @Test
    @DisplayName("③ 기동 교체 — 다른 기동의 bootId 갱신 거절(BOOT_MISMATCH)·임대 0. 재기동 대역(재설정)은 살아 있던 임대를 없앤다")
    void c3_bootReplacement() {
        Long d = newDynamic();
        enable("DYNAMIC:" + d);
        String otherBoot = new SupervisionLease().productBootId();
        assertThat(otherBoot).isNotEqualTo(lease.productBootId());
        SupervisionLease.RenewResult old = lease.renew(new SupervisionLease.RenewRequest("DYNAMIC:" + d, HOLDER, otherBoot, PIN, 90));
        R afterOld = reserve("DYNAMIC", d, "KRW-SOL");
        assertThat(renew("DYNAMIC:" + d, 90).ok()).isTrue();
        R withLease = reserve("DYNAMIC", d, "KRW-SOL");
        enable("DYNAMIC:" + d);   // 재기동 대역 — 메모리 임대 없음으로 시작
        R afterRestart = reserve("DYNAMIC", d, "KRW-XRP");
        mark("c3", old.code() + " " + afterOld.label() + " " + withLease.label() + " " + afterRestart.label());
        assertThat(old.code()).isEqualTo(SupervisionLease.BOOT_MISMATCH);
        assertThat(afterOld.code()).isEqualTo(SupervisionLease.ABSENT);
        assertThat(withLease.approved()).isTrue();
        assertThat(afterRestart.code()).isEqualTo(SupervisionLease.ABSENT);
        assertThat(buyRows("DYNAMIC", d)).isEqualTo(1);
    }

    @Test
    @DisplayName("④ TTL 만료 — 부여 뒤 89.999초 승인, 90초 거절(EXPIRED). 거절은 차감/의도 0")
    void c4_ttlExpiry() {
        Long d = newDynamic();
        enable("DYNAMIC:" + d);
        assertThat(renew("DYNAMIC:" + d, 90).firstGrant()).isTrue();
        clock.addAndGet(90 * SEC - 1_000_000L);
        R before = reserve("DYNAMIC", d, "KRW-SOL");
        clock.addAndGet(1_000_000L);
        BigDecimal availBefore = available("DYNAMIC", d);
        long rowsBefore = buyRows("DYNAMIC", d);
        R at = reserve("DYNAMIC", d, "KRW-XRP");
        mark("c4", before.label() + " " + at.label());
        assertThat(before.approved()).isTrue();
        assertThat(at.code()).isEqualTo(SupervisionLease.EXPIRED);
        assertThat(available("DYNAMIC", d)).isEqualByComparingTo(availBefore);
        assertThat(buyRows("DYNAMIC", d)).isEqualTo(rowsBefore);
    }

    @Test
    @DisplayName("⑤ 유효 임대 승인 + 정상 진행 중 갱신 허용(체결 진행을 인수 실패로 보지 않음) + 유예 초과 갱신 거절은 기존 기한 유지(연장 0)")
    void c5_validLeaseRenewAndStale() {
        Long d = newDynamic();
        enable("DYNAMIC:" + d);
        assertThat(renew("DYNAMIC:" + d, 90).ok()).isTrue();
        R a = reserve("DYNAMIC", d, "KRW-SOL");
        clock.addAndGet(30 * SEC);
        SupervisionLease.RenewResult inProgress = renew("DYNAMIC:" + d, 90);   // INTENT_READY 1건(방금) — 유예 안
        clock.addAndGet(30 * SEC);
        jdbc.update("UPDATE \"order\" SET created_at = now() - interval '901 seconds' WHERE id = ?", a.orderId());
        SupervisionLease.RenewResult stale = renew("DYNAMIC:" + d, 90);
        // 오래된 의도를 종결 처리한다 — 같은 세션 미해결 제출이 있으면 기존 진입 가드(approveNewEntry)가 새 매수를 막으므로, 임대 기한만 보이게 한다.
        jdbc.update("UPDATE \"order\" SET state = 'CANCELLED', cancelled_at = now() WHERE id = ?", a.orderId());
        Map<?, ?> t = (Map<?, ?>) ((List<?>) lease.view().get("targets")).get(0);
        // 마지막 성공(30초 시점 +90 = 120초) 기한 유지: 60초 시점 → 남은 60초
        long remaining = ((Number) t.get("remainingMillis")).longValue();
        clock.addAndGet(60 * SEC - 1_000_000L);
        R stillValid = reserve("DYNAMIC", d, "KRW-XRP");
        clock.addAndGet(1_000_000L);
        R expired = reserve("DYNAMIC", d, "KRW-ADA");
        mark("c5", a.label() + " renewInProgress=" + inProgress.ok() + " stale=" + stale.code() + " remaining=" + remaining
                + " failures=" + t.get("consecutiveFailures") + " " + stillValid.label() + " " + expired.label());
        assertThat(a.approved()).isTrue();
        assertThat(inProgress.ok()).isTrue();
        assertThat(inProgress.firstGrant()).isFalse();
        assertThat(stale.code()).isEqualTo(SupervisionLease.SETTLEMENT_STALE);
        assertThat(remaining).isEqualTo(60_000L);
        assertThat(t.get("consecutiveFailures")).isEqualTo(1);
        assertThat(stillValid.approved()).isTrue();
        assertThat(expired.code()).isEqualTo(SupervisionLease.EXPIRED);
    }

    @Test
    @DisplayName("⑥ 최초 부여는 조용할 때만 — 미종결 의도·NULL/목록 밖 포지션·정리 대기·회계 대기면 NOT_QUIET, 종결·CLOSED 잔량 양수는 부여")
    void c6_firstGrantQuietOnly() {
        Map<String, String> got = new LinkedHashMap<>();
        String[][] cases = {
                {"INTENT_READY", "INSERT INTO \"order\"(coin_pair,side,order_type,quantity,state,session_id,session_kind) VALUES ('KRW-SOL','BUY','MARKET',1,'INTENT_READY',?,'DYNAMIC')"},
                {"UNLISTED_ORDER", "INSERT INTO \"order\"(coin_pair,side,order_type,quantity,state,session_id,session_kind) VALUES ('KRW-SOL','BUY','MARKET',1,'PARTIALLY_FILLED',?,'DYNAMIC')"},
                {"FILL_PENDING", "INSERT INTO \"order\"(coin_pair,side,order_type,quantity,state,session_id,session_kind,fill_accounting_pending) VALUES ('KRW-SOL','BUY','MARKET',1,'FILLED',?,'DYNAMIC',true)"},
                {"NULL_POSITION", "INSERT INTO position(coin_pair,side,entry_price,avg_price,size,status,session_id,session_kind) VALUES ('KRW-SOL','LONG',1,1,1,NULL,?,'DYNAMIC')"},
                {"CLOSING_POSITION", "INSERT INTO position(coin_pair,side,entry_price,avg_price,size,status,session_id,session_kind) VALUES ('KRW-SOL','LONG',1,1,1,'CLOSING',?,'DYNAMIC')"},
                {"TERMINAL_AND_CLOSED_POSITIVE", "INSERT INTO \"order\"(coin_pair,side,order_type,quantity,state,session_id,session_kind) VALUES ('KRW-SOL','BUY','MARKET',1,'CANCELLED',?,'DYNAMIC');"
                        + "INSERT INTO position(coin_pair,side,entry_price,avg_price,size,status,session_id,session_kind) VALUES ('KRW-SOL','LONG',1,1,0.5,'CLOSED',?,'DYNAMIC')"},
                {"OPEN_HOLDING", "INSERT INTO position(coin_pair,side,entry_price,avg_price,size,status,session_id,session_kind) VALUES ('KRW-SOL','LONG',1,1,1,'OPEN',?,'DYNAMIC')"},
        };
        for (String[] c : cases) {
            Long d = newDynamic();
            enable("DYNAMIC:" + d);
            for (String stmt : c[1].split(";")) jdbc.update(stmt, d);
            SupervisionLease.RenewResult r = renew("DYNAMIC:" + d, 90);
            got.put(c[0], r.ok() ? "GRANTED" : r.code());
        }
        Long cl = newDynamic();
        jdbc.update("INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_id,session_kind) VALUES (-77001,'KRW-SOL','LONG',1,1,1,'CLOSED',?,'DYNAMIC')", cl);
        jdbc.update("INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at) VALUES (-77001,'DYNAMIC',?,'STOP',now())", cl);
        enable("DYNAMIC:" + cl);
        SupervisionLease.RenewResult rc = renew("DYNAMIC:" + cl, 90);
        got.put("CLEANUP_PENDING", rc.ok() ? "GRANTED" : rc.code());
        mark("c6", got);
        assertThat(got).containsExactly(
                Map.entry("INTENT_READY", SupervisionLease.NOT_QUIET),
                Map.entry("UNLISTED_ORDER", SupervisionLease.NOT_QUIET),
                Map.entry("FILL_PENDING", SupervisionLease.NOT_QUIET),
                Map.entry("NULL_POSITION", SupervisionLease.NOT_QUIET),
                Map.entry("CLOSING_POSITION", SupervisionLease.NOT_QUIET),
                Map.entry("TERMINAL_AND_CLOSED_POSITIVE", "GRANTED"),
                Map.entry("OPEN_HOLDING", "GRANTED"),
                Map.entry("CLEANUP_PENDING", SupervisionLease.NOT_QUIET));
    }

    @Test
    @DisplayName("⑦ 다른 holder·잘못된 핀·TTL 형/범위·회원 밖 대상 거절 — 살아 있는 임대는 바뀌지 않음(탈취·연장 0)")
    void c7_rejectsKeepLease() {
        Long d = newDynamic();
        enable("DYNAMIC:" + d);
        assertThat(renew("DYNAMIC:" + d, 60).ok()).isTrue();
        String t = "DYNAMIC:" + d;
        String boot = lease.productBootId();
        Map<String, String> got = new LinkedHashMap<>();
        got.put("other-holder", lease.renew(new SupervisionLease.RenewRequest(t, "intruder", boot, PIN, 90)).code());
        got.put("wrong-pin", lease.renew(new SupervisionLease.RenewRequest(t, HOLDER, boot, "b".repeat(64), 90)).code());
        got.put("ttl-0", lease.renew(new SupervisionLease.RenewRequest(t, HOLDER, boot, PIN, 0)).code());
        got.put("ttl-neg", lease.renew(new SupervisionLease.RenewRequest(t, HOLDER, boot, PIN, -5)).code());
        got.put("ttl-91", lease.renew(new SupervisionLease.RenewRequest(t, HOLDER, boot, PIN, 91)).code());
        got.put("not-member", lease.renew(new SupervisionLease.RenewRequest("DYNAMIC:999999999", HOLDER, boot, PIN, 90)).code());
        clock.addAndGet(60 * SEC);   // 처음 60초 임대가 그대로 끝난다(위 거절들이 연장하지 않았다)
        R r = reserve("DYNAMIC", d, "KRW-SOL");
        mark("c7", got + " after60s=" + r.label());
        assertThat(got).containsExactly(
                Map.entry("other-holder", SupervisionLease.HOLDER_MISMATCH),
                Map.entry("wrong-pin", SupervisionLease.PIN_MISMATCH),
                Map.entry("ttl-0", SupervisionLease.TTL_INVALID),
                Map.entry("ttl-neg", SupervisionLease.TTL_INVALID),
                Map.entry("ttl-91", SupervisionLease.TTL_INVALID),
                Map.entry("not-member", SupervisionLease.NOT_MEMBER));
        assertThat(r.code()).isEqualTo(SupervisionLease.EXPIRED);
        assertNothingChanged("DYNAMIC", d);
    }

    @Test
    @DisplayName("⑧ 잘못된 설정(부분·형식) — 회원·회원 밖 모든 실자금 신규 매수 CONFIG_INVALID, 갱신도 거절")
    void c8_invalidConfig() {
        Long d = newDynamic();
        LiveTradingSessionEntity l = newLive();
        Map<String, String> got = new LinkedHashMap<>();
        lease.configure("DYNAMIC:" + d, null, null, null);
        got.put("partial-member", reserve("DYNAMIC", d, "KRW-SOL").label());
        got.put("partial-nonmember-live", reserve("LIVE", l.getId(), "KRW-BTC").label());
        lease.configure("DYNAMIC:" + d, HOLDER, "NOT-HEX", "900");
        got.put("bad-pin-format", reserve("DYNAMIC", d, "KRW-SOL").label());
        lease.configure("DYNAMIC:" + d, HOLDER, PIN, "30");
        got.put("grace-too-small", reserve("DYNAMIC", d, "KRW-SOL").label());
        got.put("renew", renew("DYNAMIC:" + d, 90).code());
        lease.configure("DYNAMIC:" + d + ",DYNAMIC:" + d, HOLDER, PIN, "900");
        got.put("dup-member", reserve("DYNAMIC", d, "KRW-SOL").label());
        mark("c8", got + " view=" + lease.view());
        assertThat(got.values()).containsOnly(SupervisionLease.CONFIG_INVALID);
        assertThat(lease.view().toString()).doesNotContain(PIN);
        assertNothingChanged("DYNAMIC", d);
        assertNothingChanged("LIVE", l.getId());
    }

    @Test
    @DisplayName("⑨ 회원 밖(#203 대역 LIVE)·한도 우선 — 임대 없이 회원 밖 매수 승인, 회원은 시험 누적 한도 거절이 임대 거절보다 먼저")
    void c9_nonMemberAndCapFirst() {
        Long d = newDynamic();
        LiveTradingSessionEntity l = newLive();
        enable("DYNAMIC:" + d);
        R live = reserve("LIVE", l.getId(), "KRW-BTC");
        Instant epoch = Instant.now().minusSeconds(3600);
        trialCostCap.configure("sl-pg", "10000", "9999", epoch.toString().replace("Z", "+00:00"), "0.0025",
                "LIVE:" + l.getId() + ",DYNAMIC:" + d, "ALLOW");
        R capFirst = reserve("DYNAMIC", d, "KRW-SOL");
        mark("c9", live.label() + " " + capFirst.label());
        assertThat(live.approved()).isTrue();
        assertThat(capFirst.code()).isEqualTo(TrialCostCap.REACHED);
        assertNothingChanged("DYNAMIC", d);
    }

    @Test
    @DisplayName("⑩ 판정 사이 만료 — ①-5 통과 뒤 한도 조회 중 기한이 지나면 ④-0 차감 직전에 EXPIRED, 차감/의도/슬롯 0")
    void c10_expiryBetweenChecks() {
        Long d = newDynamic();
        enable("DYNAMIC:" + d);
        assertThat(renew("DYNAMIC:" + d, 90).ok()).isTrue();
        doAnswer(inv -> {
            clock.addAndGet(90 * SEC);
            return inv.callRealMethod();
        }).when(poolLossGuard).checkForEntry(any(), any());
        R r = reserve("DYNAMIC", d, "KRW-SOL");
        mark("c10", r);
        assertThat(r.code()).isEqualTo(SupervisionLease.EXPIRED);
        assertNothingChanged("DYNAMIC", d);
    }

    @Test
    @DisplayName("⑪ 동시성 — 계좌 잠금을 기다리는 동안 만료된 예약은 거절, 동시 갱신 8건은 임대 1개로 일관, 갱신과 동시 예약은 모두 승인")
    void c11_concurrency() throws Exception {
        Long d = newDynamic();
        Long d2 = newDynamic();
        Long d3 = newDynamic();
        Long d4 = newDynamic();
        enable("DYNAMIC:" + d + ",DYNAMIC:" + d2 + ",DYNAMIC:" + d3 + ",DYNAMIC:" + d4);
        assertThat(renew("DYNAMIC:" + d, 90).ok()).isTrue();
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        ExecutorService ex = Executors.newFixedThreadPool(10);
        try {
            Future<?> holder = ex.submit(() -> new TransactionTemplate(txManager).executeWithoutResult(st -> {
                jdbc.queryForList("SELECT id FROM account_capital_lock WHERE id = 1 FOR UPDATE");
                locked.countDown();
                try { release.await(30, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            }));
            assertThat(locked.await(20, TimeUnit.SECONDS)).isTrue();
            Future<R> waiter = ex.submit(() -> reserve("DYNAMIC", d, "KRW-SOL"));
            long waiting = 0;
            for (int i = 0; i < 100 && waiting == 0; i++) {
                Thread.sleep(100);   // DB 잠금 대기 관측용 폴링(기한은 주입 시계로만 움직인다)
                waiting = jdbc.queryForObject("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                        + "AND datname = current_database() AND query ILIKE '%account_capital_lock%'", Long.class);
            }
            clock.addAndGet(90 * SEC);
            release.countDown();
            holder.get(30, TimeUnit.SECONDS);
            R late = waiter.get(30, TimeUnit.SECONDS);

            // 동시 갱신 8건(d2 최초 부여 경쟁) + 같은 시점 예약 1건
            CountDownLatch go = new CountDownLatch(1);
            List<Future<SupervisionLease.RenewResult>> rs = new ArrayList<>();
            for (int i = 0; i < 8; i++) {
                rs.add(ex.submit(() -> { go.await(10, TimeUnit.SECONDS); return renew("DYNAMIC:" + d2, 90); }));
            }
            go.countDown();
            List<String> renewCodes = new ArrayList<>();
            int first = 0;
            for (Future<SupervisionLease.RenewResult> f : rs) {
                SupervisionLease.RenewResult r = f.get(30, TimeUnit.SECONDS);
                renewCodes.add(r.ok() ? "ok" : r.code());
                if (r.ok() && r.firstGrant()) first++;
            }
            assertThat(renew("DYNAMIC:" + d3, 90).ok()).isTrue();
            assertThat(renew("DYNAMIC:" + d4, 90).ok()).isTrue();
            // 세션마다 미해결 매수 1건 규칙(기존 approveNewEntry)이 있으므로 동시 매수는 서로 다른 회원 세션에서 낸다
            List<Future<R>> buys = new ArrayList<>();
            CountDownLatch go2 = new CountDownLatch(1);
            for (Long sid : new Long[]{d2, d3, d4}) {
                buys.add(ex.submit(() -> { go2.await(10, TimeUnit.SECONDS); return reserve("DYNAMIC", sid, "KRW-SOL"); }));
            }
            Future<SupervisionLease.RenewResult> renewDuring = ex.submit(() -> { go2.await(10, TimeUnit.SECONDS); return renew("DYNAMIC:" + d2, 90); });
            go2.countDown();
            List<String> buyCodes = new ArrayList<>();
            for (Future<R> f : buys) buyCodes.add(f.get(30, TimeUnit.SECONDS).label());
            SupervisionLease.RenewResult during = renewDuring.get(30, TimeUnit.SECONDS);
            Map<?, ?> t2 = (Map<?, ?>) ((List<?>) lease.view().get("targets")).get(1);
            mark("c11", "waiting=" + waiting + " late=" + late.label() + " renews=" + renewCodes + " first=" + first
                    + " buys=" + buyCodes + " renewDuring=" + (during.ok() ? "ok" : during.code()) + " t2=" + t2);
            assertThat(waiting).as("예약이 계좌 잠금을 기다림").isEqualTo(1);
            assertThat(late.code()).isEqualTo(SupervisionLease.EXPIRED);
            assertNothingChanged("DYNAMIC", d);
            assertThat(renewCodes).containsOnly("ok");
            assertThat(first).as("최초 부여는 1건").isEqualTo(1);
            assertThat(buyCodes).containsOnly("ok");
            assertThat(during.ok()).as("진행 중 의도는 유예 안 — 갱신 허용").isTrue();
            assertThat(buyRows("DYNAMIC", d2) + buyRows("DYNAMIC", d3) + buyRows("DYNAMIC", d4)).isEqualTo(3);
            assertThat(t2.get("valid")).isEqualTo(true);
        } finally {
            release.countDown();
            ex.shutdownNow();
        }
    }

    @Test
    @DisplayName("⑫ 보호 청산 무영향 — 임대 만료 상태에서도 회원 보유 포지션의 CLOSING 전환 + 매도 의도 저장")
    void c12_protectiveExitUnaffected() {
        Long d = newDynamic();
        enable("DYNAMIC:" + d);
        assertThat(renew("DYNAMIC:" + d, 90).ok()).isTrue();
        R buy = reserve("DYNAMIC", d, "KRW-SOL");
        assertThat(buy.approved()).isTrue();
        Long posId = jdbc.queryForObject("SELECT position_id FROM \"order\" WHERE id = ?", Long.class, buy.orderId());
        jdbc.update("UPDATE \"order\" SET state = 'FILLED', filled_quantity = 100, executed_funds = 10000, applied_executed_funds = 10000, "
                + "applied_paid_fee = 5, fill_accounting_pending = false, filled_at = now() WHERE id = ?", buy.orderId());
        jdbc.update("UPDATE position SET size = 100 WHERE id = ?", posId);
        clock.addAndGet(91 * SEC);
        R blocked = reserve("DYNAMIC", d, "KRW-XRP");
        OrderRequest sell = new OrderRequest();
        sell.setCoinPair("KRW-SOL"); sell.setSide("SELL"); sell.setOrderType("MARKET"); sell.setQuantity(new BigDecimal("100"));
        sell.setReason("보호 청산(SL) 대역"); sell.setSignalPrice(new BigDecimal("95"));
        sell.setSessionId(d); sell.setSessionKind("DYNAMIC"); sell.setPositionId(posId);
        OrderExecutionEngine.ClosingSellIntent ci = orderExecutionEngine.markClosingWithSellIntent(posId, Instant.now(), ExitReason.STOP_LOSS, sell);
        String posStatus = jdbc.queryForObject("SELECT status FROM position WHERE id = ?", String.class, posId);
        long sells = jdbc.queryForObject("SELECT count(*) FROM \"order\" WHERE session_kind='DYNAMIC' AND session_id = ? AND side = 'SELL'", Long.class, d);
        mark("c12", "blocked=" + blocked.label() + " closing=" + ci + " pos=" + posStatus + " sells=" + sells);
        assertThat(blocked.code()).isEqualTo(SupervisionLease.EXPIRED);
        assertThat(ci.marked()).isTrue();
        assertThat(ci.orderId()).isNotNull();
        assertThat(sells).isEqualTo(1);
    }
}
