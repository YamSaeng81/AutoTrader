package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.OrderRequest;
import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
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
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.context.ApplicationContext;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.io.PrintWriter;
import java.io.StringWriter;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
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

import static org.assertj.core.api.Assertions.assertThat;

/**
 * <b>등록 시험 누적 매수 원가 한도 — 계좌 예약 잠금 안</b> (시험 누적 한도 후보, 격리 PostgreSQL 1묶음).
 *
 * <p>제품 매수 경계와 같은 순서로 직접 부른다: 한 트랜잭션에서 슬롯(포지션) 저장 → {@link OrderExecutionEngine#reserveAndPrepareIntent}
 * (계좌 잠금 → ①-4 시험 한도 → 등록 풀 → 계좌 여력 → 차감 → 의도). LIVE 와 DYNAMIC 모두 같은 진입점이다(DYNAMIC 틱의 executeBuy 도 이것을 부른다).</p>
 *
 * <p>🔴 <b>기점(1b719645)과 후보에서 같은 시험</b>을 돌린다 — 후보에만 있는 기호를 참조하지 않는다. 시험 한도 빈은 이름으로 찾고 설정은 반사로 넣으며,
 * 거절 코드는 문자열로 본다. 기점에서는 빈이 없어 설정이 들어가지 않고 상한 초과 승인이 그대로 드러난다(직접 실패 먼저).
 * 환경 변수 {@code TC_PG_URL} 이 있을 때만 돈다. 대상은 격리 DB 여야 한다.</p>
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
@DisplayName("시험 누적 매수 원가 한도 — 비활성 불변·LIVE/DYNAMIC 누적·매도 비복원·미확정 상한·무체결 입증·정정·동시·조회 실패·설정 누락/변경·재기동")
class TrialCostCapPgTest {

    private static final BigDecimal CAP = new BigDecimal("50000");
    private static final String PRIOR = "9954.18210375";
    private static final String FEE = "0.0025";
    private static final BigDecimal BUY = new BigDecimal("10000");     // 상한 10025
    private static final BigDecimal SESSION_KRW = new BigDecimal("100000");
    /** 제품 판정 클래스의 스택 프레임. "service.TrialCostCapPgTest" 와 겹치지 않도록 점까지 본다. */
    private static final String TRIAL_CAP_FRAME = "com.cryptoautotrader.api.service.TrialCostCap.";

    @Autowired private ApplicationContext ctx;
    @Autowired private CapitalPoolLimits limits;
    @Autowired private OrderExecutionEngine orderExecutionEngine;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private PositionRepository positionRepository;
    @Autowired private com.cryptoautotrader.api.repository.OrderRepository orderRepository;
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

    private String savedStage;
    private BigDecimal savedTotal;
    private BigDecimal savedPer;
    private Integer savedSlots;
    private final List<Long> liveIds = new ArrayList<>();
    private final List<Long> dynIds = new ArrayList<>();
    private Instant epoch;

    @BeforeEach
    void setUp() {
        if (portfolioManager != null) portfolioManager.syncTotalCapital(new BigDecimal("1000000000000"));
        assertThat(jdbc.queryForObject("SELECT version()", String.class)).as("실제 PostgreSQL").startsWith("PostgreSQL");
        com.cryptoautotrader.api.support.OpenBuyLedger.quiesce(jdbc);
        savedStage = limits.getStage();
        savedTotal = limits.getTotalCapKrw();
        savedPer = limits.getPerPositionCapKrw();
        savedSlots = limits.getMaxConcurrentPositions();
        limits.setStage("TCPG_" + UUID.randomUUID().toString().substring(0, 8));
        limits.setMaxConcurrentPositions((int) positionRepository.countPoolSlots(-1L) + 50);
        limits.setPerPositionCapKrw(new BigDecimal("50000"));
        limits.setTotalCapKrw(positionRepository.sumPoolExposureKrw(-1L).add(new BigDecimal("100000000")));
        poolLossGuard.setEnabledSetting(false);   // 손실 한도는 이 시험의 대상이 아니다
        epoch = Instant.now().minusSeconds(60).truncatedTo(ChronoUnit.SECONDS);
        configure(null, null, null, null, null, null, null);   // 시작은 비활성
    }

    @AfterEach
    void tearDown() {
        configure(null, null, null, null, null, null, null);
        for (Long id : liveIds) cleanup("LIVE", id, "live_trading_session");
        for (Long id : dynIds) cleanup("DYNAMIC", id, "dynamic_session");
        jdbc.update("DELETE FROM capital_stage_baseline WHERE stage = ?", limits.getStage());
        limits.setStage(savedStage);
        limits.setTotalCapKrw(savedTotal);
        limits.setPerPositionCapKrw(savedPer);
        limits.setMaxConcurrentPositions(savedSlots);
    }

    private void cleanup(String kind, Long id, String table) {
        jdbc.update("DELETE FROM trade_log WHERE order_id IN (SELECT id FROM \"order\" WHERE session_kind = ? AND session_id = ?)", kind, id);
        jdbc.update("DELETE FROM \"order\" WHERE session_kind = ? AND session_id = ?", kind, id);
        jdbc.update("DELETE FROM position WHERE session_kind = ? AND session_id = ?", kind, id);
        jdbc.update("DELETE FROM " + table + " WHERE id = ?", id);
    }

    // ── 도우미 ────────────────────────────────────────────────────────────────

    /** 후보의 시험 한도 빈 — 기점에는 없다. */
    private Object capBean() {
        return ctx.containsBean("trialCostCap") ? ctx.getBean("trialCostCap") : null;
    }

    private boolean candidate() {
        return capBean() != null;
    }

    private void configure(String id, String cap, String prior, String ep, String fee, String members, String nonMembers) {
        Object bean = capBean();
        if (bean == null) return;   // 기점 — 설정할 대상이 없다
        try {
            bean.getClass().getMethod("configure", String.class, String.class, String.class, String.class, String.class,
                    String.class, String.class).invoke(bean, id, cap, prior, ep, fee, members, nonMembers);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
    }

    private void enable(String members, String nonMembers) {
        configure("tc-pg", CAP.toPlainString(), PRIOR, epoch.toString().replace("Z", "+00:00"), FEE, members, nonMembers);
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

    private Long newDynamic(String mode) {
        Long id = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2").timeframe("H1")
                .initialCapital(SESSION_KRW).availableKrw(SESSION_KRW).totalAssetKrw(SESSION_KRW)
                .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING").scanState("SCANNING").tradingMode(mode)
                .maxCandidateSize(30).targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60).build()).getId();
        dynIds.add(id);
        return id;
    }

    record R(Long orderId, String code) {
        boolean approved() { return orderId != null; }
    }

    private Long slotAndReserve(String kind, Long sid, String coin, BigDecimal amount) {
        PositionEntity.PositionEntityBuilder b = PositionEntity.builder().rulesetHash("tc-pg")
                .coinPair(coin).side("BUY").entryPrice(new BigDecimal("100")).avgPrice(new BigDecimal("100"))
                .size(BigDecimal.ZERO).investedKrw(amount).entryAllocationKrw(amount).status("OPEN").sessionId(sid);
        if ("DYNAMIC".equals(kind)) b.sessionKind("DYNAMIC");
        PositionEntity saved = positionRepository.save(b.build());
        OrderRequest o = new OrderRequest();
        o.setCoinPair(coin); o.setSide("BUY"); o.setOrderType("MARKET"); o.setQuantity(amount);
        o.setReason("시험 누적 한도 PG"); o.setSignalPrice(new BigDecimal("100"));
        o.setSessionId(sid); o.setSessionKind(kind); o.setPositionId(saved.getId());
        return orderExecutionEngine.reserveAndPrepareIntent(o);
    }

    private R reserve(String kind, Long sid, String coin) {
        return reserve(kind, sid, coin, BUY);
    }

    private R reserve(String kind, Long sid, String coin, BigDecimal amount) {
        TransactionTemplate tx = new TransactionTemplate(txManager);
        tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        try {
            return new R(tx.execute(st -> slotAndReserve(kind, sid, coin, amount)), null);
        } catch (OrderExecutionEngine.ReservationRejected rej) {
            return new R(null, rej.getCode());
        }
    }

    /** 매수 체결(반영값·수수료) → 포지션 종료 → 매도 체결. 매도대금은 크게 둔다 — 한도 복원이 없음을 보인다. */
    private void settleBuyThenSell(String kind, Long sid, Long buyOrderId, String funds, String fee) {
        Long posId = jdbc.queryForObject("SELECT position_id FROM \"order\" WHERE id = ?", Long.class, buyOrderId);
        jdbc.update("UPDATE \"order\" SET state = 'FILLED', filled_quantity = 100, executed_funds = ?::numeric, "
                + "applied_executed_funds = ?::numeric, applied_paid_fee = ?::numeric, fill_accounting_pending = false, filled_at = now() WHERE id = ?",
                funds, funds, fee, buyOrderId);
        jdbc.update("UPDATE position SET size = 0, status = 'CLOSED', closed_at = now(), exit_reason = 'SIGNAL' WHERE id = ?", posId);
        String coin = jdbc.queryForObject("SELECT coin_pair FROM \"order\" WHERE id = ?", String.class, buyOrderId);
        com.cryptoautotrader.api.entity.OrderEntity sell = new com.cryptoautotrader.api.entity.OrderEntity();
        sell.setCoinPair(coin); sell.setSide("SELL"); sell.setOrderType("MARKET"); sell.setQuantity(new BigDecimal("100"));
        sell.setState("FILLED"); sell.setSessionKind(kind); sell.setSessionId(sid); sell.setPositionId(posId);
        sell.setExecutedFunds(new BigDecimal("99999")); sell.setAppliedExecutedFunds(new BigDecimal("99999"));
        sell.setAppliedPaidFee(BigDecimal.ZERO);
        orderRepository.save(sell);
        restoreFunds(kind, sid);
    }

    /** 체결 없는 종결 — 슬롯을 고아 정리처럼 닫고 세션 자금을 돌린다(한도 판정과 무관). */
    private void closeSlot(Long orderId) {
        jdbc.update("UPDATE position SET status = 'CLOSED', closed_at = now() WHERE id = (SELECT position_id FROM \"order\" WHERE id = ?)", orderId);
    }

    private void restoreFunds(String kind, Long sid) {
        jdbc.update("UPDATE " + ("LIVE".equals(kind) ? "live_trading_session" : "dynamic_session") + " SET available_krw = ? WHERE id = ?",
                SESSION_KRW, sid);
    }

    private long buyRows(String kind, Long sid) {
        return jdbc.queryForObject("SELECT count(*) FROM \"order\" WHERE session_kind = ? AND session_id = ? AND side = 'BUY'",
                Long.class, kind, sid);
    }

    private BigDecimal available(String kind, Long sid) {
        return jdbc.queryForObject("SELECT available_krw FROM " + ("LIVE".equals(kind) ? "live_trading_session" : "dynamic_session")
                + " WHERE id = ?", BigDecimal.class, sid);
    }

    private static String stack(Throwable t) {
        StringWriter w = new StringWriter(); t.printStackTrace(new PrintWriter(w)); return w.toString();
    }

    private void mark(String key, Object value) {
        System.out.println("[TCPG] " + (candidate() ? "candidate " : "base ") + key + " " + value);
    }

    // ── 사례 ──────────────────────────────────────────────────────────────────

    @Test
    @DisplayName("① 비활성(설정 없음) — 기존 동작 그대로: 같은 세션 6회 매수·정산 반복 승인(상한 개념 없음), strategy_params 불변")
    void c1_disabledUnchanged() {
        LiveTradingSessionEntity s = newLive();
        Map<String, Object> paramsBefore = new HashMap<>(liveRepo.findById(s.getId()).orElseThrow().getStrategyParams());
        List<String> got = new ArrayList<>();
        for (int i = 0; i < 6; i++) {
            R r = reserve("LIVE", s.getId(), "KRW-BTC");
            got.add(r.approved() ? "ok" : r.code());
            if (r.approved()) settleBuyThenSell("LIVE", s.getId(), r.orderId(), "10000", "5");
        }
        mark("c1", got);
        assertThat(got).as("비활성은 기존 판정만").containsOnly("ok");
        assertThat(buyRows("LIVE", s.getId())).isEqualTo(6);
        assertThat(liveRepo.findById(s.getId()).orElseThrow().getStrategyParams()).isEqualTo(paramsBefore);
    }

    @Test
    @DisplayName("② LIVE+DYNAMIC 회원 누적 — 선행9,954.18+매수 상한 10,025×3 통과, 4번째(50,054.18>50,000) 거절. 매도대금 비복원·재기동(재설정) 뒤 같은 판정")
    void c2_accumulateAcrossKindsNoRestore() {
        LiveTradingSessionEntity l = newLive();
        Long d = newDynamic("REAL");
        enable("LIVE:" + l.getId() + ",DYNAMIC:" + d, "ALLOW");
        List<String> got = new ArrayList<>();
        R a = reserve("LIVE", l.getId(), "KRW-BTC");
        got.add(a.approved() ? "L1 ok" : "L1 " + a.code());
        if (a.approved()) settleBuyThenSell("LIVE", l.getId(), a.orderId(), "9999.5", "4.99");
        R b = reserve("DYNAMIC", d, "KRW-XRP");
        got.add(b.approved() ? "D1 ok" : "D1 " + b.code());
        if (b.approved()) settleBuyThenSell("DYNAMIC", d, b.orderId(), "10000", "5");
        R c = reserve("DYNAMIC", d, "KRW-ADA");
        got.add(c.approved() ? "D2 ok" : "D2 " + c.code());
        if (c.approved()) settleBuyThenSell("DYNAMIC", d, c.orderId(), "10000", "5");
        // 재기동 대역: 같은 설정을 새로 해석한다(메모리 상태 없음) — 판정은 DB 행에서 다시 계산된다
        enable("LIVE:" + l.getId() + ",DYNAMIC:" + d, "ALLOW");
        R e = reserve("LIVE", l.getId(), "KRW-BTC");
        got.add(e.approved() ? "L2 ok" : "L2 " + e.code());
        R f = reserve("DYNAMIC", d, "KRW-SOL", new BigDecimal("5000"));   // 상한 5,012.5 → 40,029.18+5,012.5 = 45,041.68 ≤ 50,000
        got.add(f.approved() ? "D3small ok" : "D3small " + f.code());
        mark("c2", got);
        assertThat(got).containsExactly("L1 ok", "D1 ok", "D2 ok", "L2 TRIAL_COST_CAP_REACHED", "D3small ok");
        assertThat(buyRows("LIVE", l.getId())).as("거절은 의도 0").isEqualTo(1);
        assertThat(available("LIVE", l.getId())).as("거절은 차감 0").isEqualByComparingTo(SESSION_KRW);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM position WHERE session_kind='LIVE' AND session_id = ? AND status = 'OPEN'",
                Long.class, l.getId())).as("거절 슬롯 롤백").isZero();
    }

    @Test
    @DisplayName("③ 미확정·무체결 입증 — UNKNOWN·진행·회계대기·입증 없는 FAILED·부분체결 취소는 상한 유지, 철회·확인된 0체결 취소만 0")
    void c3_unresolvedBoundAndProvenZero() {
        Map<String, String> got = new LinkedHashMap<>();
        // 각 사례: 회원 1개 세션에 선행 매수 1건을 상태 X 로 만든 뒤, 남은 여유가 정확히 그 1건의 상한에 달려 있게 큰 매수를 시도한다.
        // 선행 9,954.18 + X(상한 10,025 또는 0) + 신규 30,000(상한 30,075) → X 를 세면 50,054.18 > 50,000 거절, 0 이면 40,029.18 통과.
        String[][] cases = {
                {"UNKNOWN", "UPDATE \"order\" SET state='UNKNOWN' WHERE id=?", "REJ"},
                {"SUBMITTED", "UPDATE \"order\" SET state='SUBMITTED' WHERE id=?", "REJ"},
                {"FILLED_PENDING", "UPDATE \"order\" SET state='FILLED', fill_accounting_pending=true WHERE id=?", "REJ"},
                {"FAILED_NOPROOF", "UPDATE \"order\" SET state='FAILED', failure_code=NULL WHERE id=?", "REJ"},
                {"CANCELLED_PARTIAL", "UPDATE \"order\" SET state='CANCELLED', cancel_confirmed_at=now(), reported_executed_volume=0.5, "
                        + "applied_executed_funds=4000, applied_paid_fee=2, fill_accounting_pending=false WHERE id=?", "REJ"},
                {"CANCELLED_VOL_NULL", "UPDATE \"order\" SET state='CANCELLED', cancel_confirmed_at=now(), fill_accounting_pending=false WHERE id=?", "REJ"},
                {"CANCELLED_ZERO", "UPDATE \"order\" SET state='CANCELLED', cancel_confirmed_at=now(), reported_executed_volume=0, "
                        + "fill_accounting_pending=false WHERE id=?", "OK"},
                {"WITHDRAWN", null, "OK"},
        };
        for (String[] k : cases) {
            LiveTradingSessionEntity s = newLive();
            enable("LIVE:" + s.getId(), "ALLOW");
            R a = reserve("LIVE", s.getId(), "KRW-BTC");
            assertThat(a.approved()).as(k[0] + " 선행 " + a).isTrue();
            if (k[1] == null) {
                assertThat(orderExecutionEngine.withdrawUndispatchedIntent(a.orderId(), "PG 시험 철회")).as("제품 철회 경로").isTrue();
            } else {
                jdbc.update(k[1], a.orderId());
            }
            closeSlot(a.orderId());
            restoreFunds("LIVE", s.getId());
            R b = reserve("LIVE", s.getId(), "KRW-ETH", new BigDecimal("30000"));
            got.put(k[0], b.approved() ? "OK" : b.code());
        }
        mark("c3", got);
        for (String[] k : cases) {
            assertThat(got.get(k[0])).as(k[0]).isEqualTo("OK".equals(k[2]) ? "OK" : "TRIAL_COST_CAP_REACHED");
        }
    }

    @Test
    @DisplayName("④ 정정 — FILLED 반영값이 약정 상한을 넘게 정정되면 큰 값을 센다(반영 20,000+10 → 9,954.18+20,010+20,050>50,000 거절)")
    void c4_correctionAboveBound() {
        LiveTradingSessionEntity s = newLive();
        enable("LIVE:" + s.getId(), "ALLOW");
        R a = reserve("LIVE", s.getId(), "KRW-BTC");
        assertThat(a.approved()).isTrue();
        settleBuyThenSell("LIVE", s.getId(), a.orderId(), "10000", "5");
        R ok = reserve("LIVE", s.getId(), "KRW-BTC", new BigDecimal("20000"));   // 9,954.18+10,025+20,050 = 40,029.18
        mark("c4 before-correction", ok);
        assertThat(ok.approved()).isTrue();
        Long okPos = jdbc.queryForObject("SELECT position_id FROM \"order\" WHERE id = ?", Long.class, ok.orderId());
        jdbc.update("DELETE FROM trade_log WHERE order_id = ?", ok.orderId());
        jdbc.update("DELETE FROM \"order\" WHERE id = ?", ok.orderId());   // 측정용으로 둘째를 지우고 정정만 본다
        jdbc.update("DELETE FROM position WHERE id = ?", okPos);
        restoreFunds("LIVE", s.getId());
        jdbc.update("UPDATE \"order\" SET applied_executed_funds = 20000, applied_paid_fee = 10 WHERE id = ?", a.orderId());
        R b = reserve("LIVE", s.getId(), "KRW-BTC", new BigDecimal("20000"));
        mark("c4 after-correction", b);
        assertThat(b.code()).isEqualTo("TRIAL_COST_CAP_REACHED");
    }

    @Test
    @DisplayName("⑤ 동시 승인 — 서로 다른 회원(LIVE·DYNAMIC) 두 예약이 마지막 1건 여유를 다툼: 둘째가 실제 계좌 잠금을 기다린 뒤 거절, 의도 합 1")
    void c5_concurrentAcrossSessions() throws Exception {
        LiveTradingSessionEntity l = newLive();
        Long d = newDynamic("REAL");
        enable("LIVE:" + l.getId() + ",DYNAMIC:" + d, "ALLOW");
        // 여유: 50,000 − 9,954.18 = 40,045.82 → 20,000 매수 상한 20,050 두 건은 40,100 > 40,045.82 → 한 건만
        BigDecimal amt = new BigDecimal("20000");
        CountDownLatch aReserved = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        ExecutorService ex = Executors.newFixedThreadPool(2);
        try {
            Future<R> fa = ex.submit(() -> {
                TransactionTemplate tx = new TransactionTemplate(txManager);
                try {
                    Long id = tx.execute(st -> {
                        Long r = slotAndReserve("LIVE", l.getId(), "KRW-BTC", amt);
                        aReserved.countDown();
                        try { release.await(30, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
                        return r;
                    });
                    return new R(id, null);
                } catch (OrderExecutionEngine.ReservationRejected rej) {
                    aReserved.countDown();
                    return new R(null, rej.getCode());
                }
            });
            assertThat(aReserved.await(20, TimeUnit.SECONDS)).isTrue();
            Future<R> fb = ex.submit(() -> reserve("DYNAMIC", d, "KRW-XRP", amt));
            long waiting = 0;
            for (int i = 0; i < 100 && waiting == 0; i++) {
                Thread.sleep(100);
                waiting = jdbc.queryForObject("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                        + "AND datname = current_database() AND query ILIKE '%account_capital_lock%'", Long.class);
            }
            release.countDown();
            R a = fa.get(30, TimeUnit.SECONDS);
            R b = fb.get(30, TimeUnit.SECONDS);
            mark("c5", "waiting=" + waiting + " a=" + a + " b=" + b);
            assertThat(waiting).as("둘째 예약이 계좌 잠금을 기다림").isEqualTo(1);
            assertThat(a.approved()).as("첫째 " + a).isTrue();
            assertThat(b.code()).as("둘째 " + b).isEqualTo("TRIAL_COST_CAP_REACHED");
            assertThat(buyRows("LIVE", l.getId()) + buyRows("DYNAMIC", d)).isEqualTo(1);
            assertThat(available("DYNAMIC", d)).isEqualByComparingTo(SESSION_KRW);
        } finally {
            release.countDown();
            ex.shutdownNow();
        }
    }

    @Test
    @DisplayName("⑥ 조회 실패는 허용이 아니다 — order 표 잠금으로 시험 한도 조회가 시간 초과하면 승인·의도·차감 없음")
    void c6_queryFailureIsNotApproval() throws Exception {
        LiveTradingSessionEntity s = newLive();
        enable("LIVE:" + s.getId(), "ALLOW");
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        ExecutorService ex = Executors.newSingleThreadExecutor();
        try {
            Future<?> holder = ex.submit(() -> new TransactionTemplate(txManager).executeWithoutResult(st -> {
                jdbc.execute("LOCK TABLE \"order\" IN ACCESS EXCLUSIVE MODE");
                locked.countDown();
                try { release.await(30, TimeUnit.SECONDS); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
            }));
            assertThat(locked.await(20, TimeUnit.SECONDS)).isTrue();
            Throwable thrown = null;
            R r = null;
            try {
                Long id = new TransactionTemplate(txManager).execute(st -> {
                    jdbc.execute("SET LOCAL lock_timeout = '1500ms'");
                    return slotAndReserve("LIVE", s.getId(), "KRW-BTC", BUY);
                });
                r = new R(id, null);
            } catch (OrderExecutionEngine.ReservationRejected rej) {
                r = new R(null, rej.getCode());
            } catch (Throwable t) {
                thrown = t;
            }
            release.countDown();
            holder.get(30, TimeUnit.SECONDS);
            String st = thrown == null ? "" : stack(thrown);
            mark("c6", "r=" + r + " thrown=" + (thrown == null ? null : thrown.getClass().getName())
                    + " inTrialCap=" + st.contains(TRIAL_CAP_FRAME) + " lockTimeout=" + st.contains("lock timeout"));
            assertThat(r == null || !r.approved()).as("조회 실패가 승인으로 바뀌지 않음 " + r).isTrue();
            assertThat(thrown).as("조회 실패는 예외로 올라가 트랜잭션을 되돌린다").isNotNull();
            assertThat(st).as("실패 위치 = 시험 한도 조회(제품 클래스 프레임 — 시험 클래스 이름과 구분)").contains(TRIAL_CAP_FRAME);
            assertThat(buyRows("LIVE", s.getId())).isZero();
            assertThat(available("LIVE", s.getId())).isEqualByComparingTo(SESSION_KRW);
        } finally {
            release.countDown();
            ex.shutdownNow();
        }
    }

    @Test
    @DisplayName("⑦ 설정 누락·형식·회원 불일치는 모든 실자금 매수 거절, 회원 밖은 ALLOW 통과/REJECT 거절, 판단 불가 행 거절")
    void c7_configAndMembership() {
        LiveTradingSessionEntity m = newLive();
        LiveTradingSessionEntity other = newLive();
        Long paperDyn = newDynamic("PAPER");
        Map<String, String> got = new LinkedHashMap<>();
        String ep = epoch.toString().replace("Z", "+00:00");
        String mem = "LIVE:" + m.getId();

        configure("tc-pg", CAP.toPlainString(), PRIOR, ep, FEE, mem, null);                 // non-members 누락
        got.put("missing-member", code(reserve("LIVE", m.getId(), "KRW-BTC")));
        got.put("missing-other", code(reserve("LIVE", other.getId(), "KRW-BTC")));
        configure("tc-pg", "abc", PRIOR, ep, FEE, mem, "ALLOW");
        got.put("bad-cap", code(reserve("LIVE", m.getId(), "KRW-BTC")));
        configure("tc-pg", CAP.toPlainString(), PRIOR, ep, "0.0001", mem, "ALLOW");
        got.put("fee-too-low", code(reserve("LIVE", m.getId(), "KRW-BTC")));
        configure("tc-pg", CAP.toPlainString(), PRIOR, ep, FEE, mem + "," + mem, "ALLOW");
        got.put("dup-member", code(reserve("LIVE", m.getId(), "KRW-BTC")));
        configure("tc-pg", CAP.toPlainString(), PRIOR, ep, FEE, mem + ",LIVE:999999999", "ALLOW");
        got.put("member-missing", code(reserve("LIVE", m.getId(), "KRW-BTC")));
        configure("tc-pg", CAP.toPlainString(), PRIOR, ep, FEE, mem + ",DYNAMIC:" + paperDyn, "ALLOW");
        got.put("member-paper", code(reserve("LIVE", m.getId(), "KRW-BTC")));
        configure("tc-pg", CAP.toPlainString(), PRIOR, Instant.now().plusSeconds(3600).toString(), FEE, mem, "ALLOW");
        got.put("member-before-epoch", code(reserve("LIVE", m.getId(), "KRW-BTC")));
        enable(mem, "ALLOW");
        got.put("nonmember-allow", code(reserve("LIVE", other.getId(), "KRW-BTC")));
        enable(mem, "REJECT");
        got.put("nonmember-reject", code(reserve("LIVE", other.getId(), "KRW-ETH")));
        R ok = reserve("LIVE", m.getId(), "KRW-BTC");
        got.put("member-ok", code(ok));
        if (ok.approved()) {
            jdbc.update("UPDATE \"order\" SET quantity = 0, state = 'UNKNOWN' WHERE id = ?", ok.orderId());
            closeSlot(ok.orderId());
            restoreFunds("LIVE", m.getId());
        }
        got.put("row-invalid", code(reserve("LIVE", m.getId(), "KRW-XRP")));
        mark("c7", got);
        assertThat(got).containsExactly(
                Map.entry("missing-member", "TRIAL_COST_CAP_INVALID"),
                Map.entry("missing-other", "TRIAL_COST_CAP_INVALID"),
                Map.entry("bad-cap", "TRIAL_COST_CAP_INVALID"),
                Map.entry("fee-too-low", "TRIAL_COST_CAP_INVALID"),
                Map.entry("dup-member", "TRIAL_COST_CAP_INVALID"),
                Map.entry("member-missing", "TRIAL_COST_CAP_MEMBER_INVALID"),
                Map.entry("member-paper", "TRIAL_COST_CAP_MEMBER_INVALID"),
                Map.entry("member-before-epoch", "TRIAL_COST_CAP_MEMBER_INVALID"),
                Map.entry("nonmember-allow", "ok"),
                Map.entry("nonmember-reject", "TRIAL_COST_CAP_NON_MEMBER"),
                Map.entry("member-ok", "ok"),
                Map.entry("row-invalid", "TRIAL_COST_CAP_ROW_INVALID"));
    }

    private static String code(R r) {
        return r.approved() ? "ok" : r.code();
    }
}
