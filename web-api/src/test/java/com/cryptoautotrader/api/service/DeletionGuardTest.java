package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.exception.SessionStateException;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 삭제 보호 후보(검토 review-cleanup-prep-20261201 §1·§3) — 실제 서비스·컨트롤러 경로 시험.
 *
 * <ul>
 *   <li>LIVE/DYNAMIC REAL(·자금 모드 미확인) 세션 삭제는 상태·한도 회원 여부와 무관하게 거절, 원장 불변.</li>
 *   <li>삭제가 OPEN 포지션을 장부만 CLOSED 로 바꾸지 않는다(잔여가 있으면 거절).</li>
 *   <li>확인된 PAPER 도 활성 상태·OPEN/CLOSING·활성/UNKNOWN 주문·회계 반영 대기·미해결 정산·정리 대기가 있으면 거절.</li>
 *   <li>DB 초기화 LIVE_TRADING·PAPER_TRADING 은 DELETE 전에 거절.</li>
 *   <li>모의 522~587 단건·다건 삭제 거절, 다건은 하나라도 막히면 한 건도 지우지 않는다.</li>
 *   <li>거래소 주문 클라이언트 호출 0.</li>
 * </ul>
 * 시험 행은 이 클래스가 넣고 지운다(ID 범위 9100~9199, 203·215·94, 모의 521~588·9500~9599).
 */
class DeletionGuardTest extends IntegrationTestBase {

    @Autowired private JdbcTemplate jdbc;
    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private PaperTradingService paperTradingService;
    @Autowired private DbResetService dbResetService;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private PlatformTransactionManager txManager;
    @MockBean private UpbitOrderClient upbitOrderClient;

    private static final List<Long> LIVE_IDS = new ArrayList<>(List.of(203L, 215L));
    private static final List<Long> DYN_IDS = new ArrayList<>(List.of(94L));
    static {
        for (long id = 9100; id < 9200; id++) {
            LIVE_IDS.add(id);
            DYN_IDS.add(id);
        }
    }
    private static final long[] PAPER_IDS = {521, 522, 550, 587, 588};

    @BeforeEach
    @AfterEach
    void wipe() {
        for (String k : List.of("LIVE", "DYNAMIC", "DYN_PAPER")) {
            String ids = String.join(",", (k.equals("LIVE") ? LIVE_IDS : DYN_IDS).stream().map(String::valueOf).toList());
            jdbc.update("DELETE FROM order_settlement_discrepancy WHERE order_id IN (SELECT id FROM \"order\" WHERE session_kind='" + k + "' AND session_id IN (" + ids + "))");
            jdbc.update("DELETE FROM position_cleanup WHERE session_kind='" + k + "' AND session_id IN (" + ids + ")");
            jdbc.update("DELETE FROM \"order\" WHERE session_kind='" + k + "' AND session_id IN (" + ids + ")");
            jdbc.update("DELETE FROM position WHERE session_kind='" + k + "' AND session_id IN (" + ids + ")");
        }
        jdbc.update("DELETE FROM live_trading_session WHERE id IN (" + String.join(",", LIVE_IDS.stream().map(String::valueOf).toList()) + ")");
        jdbc.update("DELETE FROM dynamic_session WHERE id IN (" + String.join(",", DYN_IDS.stream().map(String::valueOf).toList()) + ")");
        String paper = "(id BETWEEN 521 AND 588 OR id BETWEEN 9500 AND 9599)";
        jdbc.update("DELETE FROM paper_trading.\"order\" WHERE session_id IN (SELECT id FROM paper_trading.virtual_balance WHERE " + paper + ")");
        jdbc.update("DELETE FROM paper_trading.position WHERE session_id IN (SELECT id FROM paper_trading.virtual_balance WHERE " + paper + ")");
        jdbc.update("DELETE FROM paper_trading.virtual_balance WHERE " + paper);
    }

    // ── 시험 행 ─────────────────────────────────────────────────────

    private void live(long id, String type, String status) {
        jdbc.update("INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type)"
                + " VALUES (?,'DAILY_SMA20','KRW-BTC','H1',20000,20000,20000,?,?)", id, status, type);
    }

    private void dyn(long id, String mode, String status) {
        jdbc.update("INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode)"
                + " VALUES (?,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,?,?)", id, status, mode);
    }

    private long position(String kind, long sid, String status) {
        jdbc.update("INSERT INTO position(coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id) VALUES ('KRW-SOL','BUY',1,1,0.02,?,?,?)",
                status, kind, sid);
        return jdbc.queryForObject("SELECT max(id) FROM position", Long.class);
    }

    private long order(String kind, long sid, String state, boolean fillPending) {
        jdbc.update("INSERT INTO \"order\"(coin_pair,side,order_type,quantity,state,session_kind,session_id,fill_accounting_pending)"
                + " VALUES ('KRW-SOL','BUY','MARKET',5500,?,?,?,?)", state, kind, sid, fillPending);
        return jdbc.queryForObject("SELECT max(id) FROM \"order\"", Long.class);
    }

    private void paper(long id, String status) {
        jdbc.update("INSERT INTO paper_trading.virtual_balance(id,total_krw,available_krw,status) VALUES (?,10000,10000,?)", id, status);
    }

    /** 세션·주문·포지션·정리·정산·모의 행 전체 — 거절 전후 불변 확인용(한도 입력 = 세션 행 + 매수 주문 행). */
    private String snapshot() {
        return String.join("\n",
                jdbc.queryForList("SELECT id,status,session_type,version FROM live_trading_session ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,status,trading_mode,version FROM dynamic_session ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,state,session_kind,session_id,fill_accounting_pending FROM \"order\" ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,status,session_kind,session_id,closed_at FROM position ORDER BY id").toString(),
                jdbc.queryForList("SELECT position_id,done_at FROM position_cleanup ORDER BY position_id").toString(),
                jdbc.queryForList("SELECT id,order_id,resolved_at FROM order_settlement_discrepancy ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,status FROM paper_trading.virtual_balance ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,status FROM paper_trading.position ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,state FROM paper_trading.\"order\" ORDER BY id").toString());
    }

    /** 거래소 주문 생성·취소 호출 0(계좌 조회 등 배경 작업의 읽기 호출은 세지 않는다). */
    private void noTradeCalls() {
        verify(upbitOrderClient, never()).createOrder(any(), any(), any(), any(), any());
        verify(upbitOrderClient, never()).createOrder(any(), any(), any(), any(), any(), any());
        verify(upbitOrderClient, never()).cancelOrder(any());
        verify(upbitOrderClient, never()).cancelOrderByIdentifier(any());
        try {
            verify(upbitOrderClient, never()).createTestOrder(any(), any(), any(), any(), any());
        } catch (Exception e) {
            throw new AssertionError(e);
        }
    }

    private void rejectedUnchanged(Runnable call, String msg) {
        String before = snapshot();
        assertThatThrownBy(call::run).isInstanceOfAny(IllegalStateException.class, SessionStateException.class).hasMessageContaining(msg);
        assertThat(snapshot()).as("거절 전후 원장 불변").isEqualTo(before);
        noTradeCalls();
    }

    // ── 1. REAL 삭제 거절 ───────────────────────────────────────────

    @ParameterizedTest(name = "LIVE REAL {0} — 삭제 거절, OPEN 보유 유지")
    @ValueSource(strings = {"RUNNING", "STOPPED", "EMERGENCY_STOPPED", "CREATED"})
    void liveRealRejected(String st) {
        live(9101, "REAL", st);
        long pos = position("LIVE", 9101, "OPEN");
        rejectedUnchanged(() -> liveTradingService.deleteSession(9101L), "삭제할 수 없습니다");
        assertThat(jdbc.queryForObject("SELECT status FROM position WHERE id=?", String.class, pos)).isEqualTo("OPEN");
    }

    @Test
    @DisplayName("한도 회원 LIVE203(RUNNING)·LIVE215(STOPPED)·DYNAMIC94(RUNNING) — 삭제 거절, 주문 행 불변")
    void capMembersRejected() {
        live(203, "REAL", "RUNNING");
        live(215, "REAL", "STOPPED");
        dyn(94, "REAL", "RUNNING");
        order("LIVE", 203, "FILLED", false);
        order("LIVE", 215, "FILLED", false);
        order("DYNAMIC", 94, "FILLED", false);
        rejectedUnchanged(() -> liveTradingService.deleteSession(203L), "삭제할 수 없습니다");
        rejectedUnchanged(() -> liveTradingService.deleteSession(215L), "삭제할 수 없습니다");
        rejectedUnchanged(() -> dynamicTradingService.deleteSession(94L), "삭제할 수 없습니다");
    }

    @ParameterizedTest(name = "DYNAMIC REAL {0} — 삭제 거절")
    @ValueSource(strings = {"RUNNING", "STOPPED", "EMERGENCY_STOPPED", "CREATED"})
    void dynamicRealRejected(String st) {
        dyn(9102, "REAL", st);
        long pos = position("DYNAMIC", 9102, "OPEN");
        rejectedUnchanged(() -> dynamicTradingService.deleteSession(9102L), "삭제할 수 없습니다");
        assertThat(jdbc.queryForObject("SELECT status FROM position WHERE id=?", String.class, pos)).isEqualTo("OPEN");
    }

    @Test
    @DisplayName("자금 모드 미확인(XYZ) LIVE·DYNAMIC — PAPER 로 바꾸지 않고 거절")
    void unknownModeRejected() {
        live(9103, "XYZ", "STOPPED");
        dyn(9103, "XYZ", "STOPPED");
        rejectedUnchanged(() -> liveTradingService.deleteSession(9103L), "삭제할 수 없습니다");
        rejectedUnchanged(() -> dynamicTradingService.deleteSession(9103L), "삭제할 수 없습니다");
    }

    // ── 2. PAPER 삭제 — 잔여 있으면 거절(장부만 CLOSED 제거), 깨끗하면 허용 ──

    @Test
    @DisplayName("LIVE PAPER STOPPED + OPEN 포지션 — 거절, 포지션 OPEN 유지(장부만 CLOSED 제거)")
    void livePaperOpenRejected() {
        live(9104, "PAPER", "STOPPED");
        long pos = position("LIVE", 9104, "OPEN");
        rejectedUnchanged(() -> liveTradingService.deleteSession(9104L), "OPEN/CLOSING");
        assertThat(jdbc.queryForObject("SELECT status FROM position WHERE id=?", String.class, pos)).isEqualTo("OPEN");
    }

    @ParameterizedTest(name = "DYNAMIC PAPER STOPPED + {0} — 거절")
    @ValueSource(strings = {"OPEN_POS", "CLOSING_POS", "ODD_POS", "SUBMITTED", "UNKNOWN", "PENDING", "ODD_ORDER", "FILL_PENDING", "DISCREPANCY", "CLEANUP"})
    void dynPaperResidueRejected(String residue) {
        dyn(9105, "PAPER", "STOPPED");
        switch (residue) {
            case "OPEN_POS" -> position("DYN_PAPER", 9105, "OPEN");
            case "CLOSING_POS" -> position("DYN_PAPER", 9105, "CLOSING");
            case "ODD_POS" -> position("DYN_PAPER", 9105, "HALTED");
            case "SUBMITTED", "UNKNOWN", "PENDING" -> order("DYN_PAPER", 9105, residue, false);
            case "ODD_ORDER" -> order("DYN_PAPER", 9105, "WEIRD", false);
            case "FILL_PENDING" -> order("DYN_PAPER", 9105, "FILLED", true);
            case "DISCREPANCY" -> jdbc.update("INSERT INTO order_settlement_discrepancy(order_id,kind) VALUES (?,'VOLUME')",
                    order("DYN_PAPER", 9105, "FILLED", false));
            case "CLEANUP" -> jdbc.update("INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at) VALUES (?,?,?,'t',now())",
                    position("DYN_PAPER", 9105, "CLOSED"), "DYN_PAPER", 9105L);
            default -> throw new IllegalArgumentException(residue);
        }
        rejectedUnchanged(() -> dynamicTradingService.deleteSession(9105L), "삭제할 수 없습니다");
    }

    @ParameterizedTest(name = "PAPER 상태 {0} — 거절")
    @ValueSource(strings = {"RUNNING", "PAUSED", "CLOSING", "HALTED"})
    void paperActiveOrUnknownStatusRejected(String st) {
        live(9106, "PAPER", st);
        dyn(9106, "PAPER", st);
        rejectedUnchanged(() -> liveTradingService.deleteSession(9106L), "삭제할 수 없습니다");
        rejectedUnchanged(() -> dynamicTradingService.deleteSession(9106L), "삭제할 수 없습니다");
    }

    @Test
    @DisplayName("대조군 — 잔여 없는 종료 PAPER(LIVE·DYNAMIC) 는 soft-delete, 종결 주문·CLOSED 포지션·주문 행 보존")
    void cleanPaperAllowed() {
        live(9107, "PAPER", "STOPPED");
        dyn(9107, "PAPER", "EMERGENCY_STOPPED");
        long lo = order("LIVE", 9107, "FILLED", false);
        long dpos = position("DYN_PAPER", 9107, "CLOSED");
        long cleaned = position("DYN_PAPER", 9107, "CLOSED");
        jdbc.update("INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at,done_at) VALUES (?,'DYN_PAPER',9107,'t',now(),now())", cleaned);
        liveTradingService.deleteSession(9107L);
        dynamicTradingService.deleteSession(9107L);
        assertThat(jdbc.queryForObject("SELECT status FROM live_trading_session WHERE id=9107", String.class)).isEqualTo("DELETED");
        assertThat(jdbc.queryForObject("SELECT status FROM dynamic_session WHERE id=9107", String.class)).isEqualTo("DELETED");
        assertThat(jdbc.queryForObject("SELECT count(*) FROM \"order\" WHERE id=?", Integer.class, lo)).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT status FROM position WHERE id=?", String.class, dpos)).isEqualTo("CLOSED");
        noTradeCalls();
    }

    @Test
    @DisplayName("경합 — 다른 트랜잭션이 세션 행을 잠근 채 RUNNING 으로 바꾸면, 삭제는 잠금을 기다린 뒤 최신 상태(RUNNING)로 거절")
    void deleteWaitsForRowLockAndSeesLatestStatus() throws Exception {
        live(9108, "PAPER", "STOPPED");
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        TransactionTemplate tx = new TransactionTemplate(txManager);
        CompletableFuture<Void> holder = CompletableFuture.runAsync(() -> tx.executeWithoutResult(s -> {
            liveRepo.lockAndReadStatus(9108L);
            jdbc.update("UPDATE live_trading_session SET status='RUNNING' WHERE id=9108");
            locked.countDown();
            try {
                release.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }));
        assertThat(locked.await(5, TimeUnit.SECONDS)).isTrue();
        CompletableFuture<String> del = CompletableFuture.supplyAsync(() -> {
            try {
                liveTradingService.deleteSession(9108L);
                return "삭제됨";
            } catch (IllegalStateException | SessionStateException e) {
                return "거절: " + e.getMessage();
            }
        });
        Thread.sleep(300);
        assertThat(del).as("잠금 해제 전에는 끝나지 않음").isNotDone();
        release.countDown();
        holder.get(10, TimeUnit.SECONDS);
        assertThat(del.get(10, TimeUnit.SECONDS)).startsWith("거절").contains("RUNNING");
        assertThat(jdbc.queryForObject("SELECT status FROM live_trading_session WHERE id=9108", String.class)).isEqualTo("RUNNING");
    }

    // ── 3. DB 초기화 거절 ───────────────────────────────────────────

    @Test
    @DisplayName("DB 초기화 LIVE_TRADING·PAPER_TRADING — DELETE 전에 거절, 운용 중·회원·모의 보존")
    void resetsRejected() {
        live(203, "REAL", "RUNNING");
        order("LIVE", 203, "FILLED", false);
        position("LIVE", 203, "OPEN");
        paper(550, "STOPPED");
        rejectedUnchanged(dbResetService::resetLiveTrading, "비활성");
        rejectedUnchanged(dbResetService::resetPaperTrading, "비활성");
    }

    // ── 4. 모의 522~587 보호와 다건 원자성 ─────────────────────────

    @Test
    @DisplayName("모의 522·550·587 단건 삭제 거절, 경계 521·588 은 허용")
    void protectedPaperSingle() {
        for (long id : PAPER_IDS) paper(id, "STOPPED");
        for (long id : new long[]{522, 550, 587}) {
            rejectedUnchanged(() -> paperTradingService.deleteSession(id), "보존 대상");
        }
        paperTradingService.deleteSession(521L);
        paperTradingService.deleteSession(588L);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM paper_trading.virtual_balance WHERE id IN (521,588)", Integer.class)).isZero();
    }

    @Test
    @DisplayName("모의 다건 — 보호 ID·RUNNING·OPEN·PENDING·없는 ID·NULL 이 섞이면 전체 거절(한 건도 안 지움), 중복은 한 번으로")
    void paperBulkAtomic() {
        paper(9501, "STOPPED");
        paper(9502, "STOPPED");
        paper(9503, "RUNNING");
        paper(9504, "STOPPED");
        jdbc.update("INSERT INTO paper_trading.position(coin_pair,side,entry_price,avg_price,size,session_id,status) VALUES ('KRW-BTC','BUY',1,1,1,9504,'OPEN')");
        paper(9505, "STOPPED");
        jdbc.update("INSERT INTO paper_trading.\"order\"(coin_pair,side,order_type,quantity,state,session_id) VALUES ('KRW-BTC','BUY','MARKET',1,'PENDING',9505)");
        paper(587, "STOPPED");
        rejectedUnchanged(() -> paperTradingService.bulkDeleteSessions(List.of(9501L, 587L)), "보존 대상");
        rejectedUnchanged(() -> paperTradingService.bulkDeleteSessions(List.of(9501L, 9503L)), "삭제할 수 없습니다");
        rejectedUnchanged(() -> paperTradingService.bulkDeleteSessions(List.of(9501L, 9504L)), "삭제할 수 없습니다");
        rejectedUnchanged(() -> paperTradingService.bulkDeleteSessions(List.of(9501L, 9505L)), "삭제할 수 없습니다");
        String before = snapshot();
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(List.of(9501L, 9599L))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(Arrays.asList(9501L, null))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(List.of())).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> paperTradingService.bulkDeleteSessions(null)).isInstanceOf(IllegalArgumentException.class);
        assertThat(snapshot()).isEqualTo(before);
        paperTradingService.bulkDeleteSessions(List.of(9501L, 9502L, 9501L));
        assertThat(jdbc.queryForObject("SELECT count(*) FROM paper_trading.virtual_balance WHERE id IN (9501,9502)", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM paper_trading.virtual_balance WHERE id IN (9503,9504,9505,587)", Integer.class)).isEqualTo(4);
    }

    // ── 5. 컨트롤러 경로(화면 우회 직접 호출) ──────────────────────

    @Test
    @DisplayName("직접 API — REAL LIVE 409, REAL DYNAMIC INVALID_STATE, 모의 587 단건 거절(기존 매핑 500)·다건 409, 초기화 LIVE·PAPER 는 비밀번호 확인 전에 409")
    void controllerPaths() throws Exception {
        live(9109, "REAL", "STOPPED");
        dyn(9109, "REAL", "STOPPED");
        paper(587, "STOPPED");
        paper(9506, "STOPPED");
        String before = snapshot();
        mockMvc.perform(delete("/api/v1/trading/sessions/9109")).andExpect(status().isConflict());
        mockMvc.perform(delete("/api/v1/dynamic-sessions/9109")).andExpect(jsonPath("$.error.code").value("INVALID_STATE"));
        // 단건 삭제 컨트롤러는 종전대로 ResponseStatusException(400) 을 던지지만 전역 처리기(Exception)가 500 으로 바꾼다 — 기존 결함, 이번 범위에서 바꾸지 않음.
        mockMvc.perform(delete("/api/v1/paper-trading/history/587")).andExpect(status().isInternalServerError());
        mockMvc.perform(delete("/api/v1/paper-trading/history/bulk").contentType(MediaType.APPLICATION_JSON).content("{\"ids\":[9506,587]}"))
                .andExpect(status().isConflict());
        mockMvc.perform(post("/api/v1/settings/db/reset").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"target\":\"LIVE_TRADING\",\"password\":\"x\"}"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.message").value(org.hamcrest.Matchers.containsString("비활성")));
        mockMvc.perform(post("/api/v1/settings/db/reset").contentType(MediaType.APPLICATION_JSON)
                        .content("{\"target\":\"PAPER_TRADING\"}"))
                .andExpect(status().isConflict());
        assertThat(snapshot()).isEqualTo(before);
        noTradeCalls();
    }
}
