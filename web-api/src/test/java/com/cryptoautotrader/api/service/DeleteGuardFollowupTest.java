package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.exception.SessionStateException;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.UpbitWebSocketClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.boot.test.mock.mockito.SpyBean;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.clearInvocations;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 삭제 보호 후속(review-delete-guard-20261201 "Claude 다음 작업" §1·§2) — 실제 서비스·컨트롤러 경로, H2.
 *
 * <ul>
 *   <li>모의 단건 삭제 HTTP 계약: 보호·상태 충돌 409, 잘못된 입력 400, 없는 ID 404, 정상 204. 오류 원문·스택 비노출, 거절 전후 행 불변.</li>
 *   <li>LIVE·DYNAMIC DELETED 세션 시작 거절 — 계좌 동기화·계좌 잠금·배정 검사·상태 변경 전. 직접 API 우회 포함.</li>
 *   <li>시작·삭제 경합: 삭제가 세션 행을 잠근 채 DELETED 로 바꾸는 중이면 시작은 기다렸다가 거절한다.</li>
 *   <li>기존 시작 동작 대조: STOPPED·CREATED 모의 LIVE(일반 전략)·DYNAMIC 은 그대로 시작된다(제한시험 DAILY_SMA20 최초 시작 규칙은 기존 시험).</li>
 * </ul>
 * 시험 행은 이 클래스가 넣고 지운다(LIVE·DYNAMIC 9200~9299, 모의 521~588·9600~9699).
 */
class DeleteGuardFollowupTest extends IntegrationTestBase {

    @Autowired private JdbcTemplate jdbc;
    @Autowired private LiveTradingService liveTradingService;
    @Autowired private DynamicTradingService dynamicTradingService;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private DynamicSessionRepository dynRepo;
    @Autowired private PlatformTransactionManager txManager;
    @MockBean private UpbitOrderClient upbitOrderClient;
    @MockBean private UpbitWebSocketClient upbitWebSocketClient;
    @MockBean private PortfolioSyncService portfolioSyncService;
    @SpyBean private CapitalReservationService capitalReservationService;

    private static final String SESSIONS = "9200 AND 9299";
    private static final String PAPER = "(id BETWEEN 521 AND 588 OR id BETWEEN 9600 AND 9699)";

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
    }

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

    private String snapshot() {
        return String.join("\n",
                jdbc.queryForList("SELECT id,status,session_type,started_at,stopped_at,version FROM live_trading_session ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,status,trading_mode,started_at,stopped_at,version FROM dynamic_session ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,state,session_kind,session_id FROM \"order\" ORDER BY id").toString(),
                jdbc.queryForList("SELECT id,status,session_kind,session_id FROM position ORDER BY id").toString(),
                jdbc.queryForList("SELECT * FROM paper_trading.virtual_balance ORDER BY id").toString(),
                jdbc.queryForList("SELECT * FROM paper_trading.position ORDER BY id").toString(),
                jdbc.queryForList("SELECT * FROM paper_trading.\"order\" ORDER BY id").toString());
    }

    /** 시작 거절이 계좌 동기화(거래소 읽기)·계좌 잠금·배정 검사 전에 일어났는지, 주문 호출이 없는지. */
    private void noSyncLockAllocationOrTrade() {
        verify(portfolioSyncService, never()).syncBalance();
        verify(capitalReservationService, never()).lockAccountBeforeSession(anyString());
        verify(capitalReservationService, never()).checkSessionAllocation(any(), any(), any(), any());
        verify(upbitOrderClient, never()).createOrder(any(), any(), any(), any(), any());
        verify(upbitOrderClient, never()).createOrder(any(), any(), any(), any(), any(), any());
        verify(upbitOrderClient, never()).cancelOrder(any());
    }

    /** 오류 본문에 예외 이름·스택이 새로 드러나지 않는다. */
    private void noInternals(MvcResult r) throws Exception {
        String body = r.getResponse().getContentAsString();
        assertThat(body).doesNotContain("Exception").doesNotContain("\tat ").doesNotContain("\"trace\"");
    }

    // ── 1. 모의 단건 삭제 HTTP 계약 ─────────────────────────────────

    @Test
    @DisplayName("모의 단건 HTTP — 보존 522·587, RUNNING, 청산 대기, OPEN 포지션, PENDING 주문은 409(CONFLICT) + 행 불변")
    void paperSingleConflict409() throws Exception {
        paper(522, "STOPPED");
        paper(587, "STOPPED");
        paper(9601, "RUNNING");
        paper(9602, "STOPPED");
        jdbc.update("INSERT INTO paper_trading.position(coin_pair,side,entry_price,avg_price,size,session_id,status) VALUES ('KRW-BTC','BUY',1,1,1,9602,'CLOSING')");
        paper(9603, "STOPPED");
        jdbc.update("INSERT INTO paper_trading.position(coin_pair,side,entry_price,avg_price,size,session_id,status) VALUES ('KRW-BTC','BUY',1,1,1,9603,'OPEN')");
        paper(9604, "STOPPED");
        jdbc.update("INSERT INTO paper_trading.\"order\"(coin_pair,side,order_type,quantity,state,session_id) VALUES ('KRW-BTC','BUY','MARKET',1,'PENDING',9604)");
        String before = snapshot();
        for (long id : new long[]{522, 587, 9601, 9602, 9603, 9604}) {
            MvcResult r = mockMvc.perform(delete("/api/v1/paper-trading/history/" + id))
                    .andExpect(status().isConflict())
                    .andExpect(jsonPath("$.error.code").value("CONFLICT"))
                    .andReturn();
            noInternals(r);
        }
        assertThat(snapshot()).as("409 거절 전후 행 불변").isEqualTo(before);
    }

    @ParameterizedTest(name = "모의 단건 HTTP — 잘못된 ID \"{0}\" 는 400")
    @ValueSource(strings = {"abc", "0", "-1", "1.5", "99999999999999999999"})
    void paperSingleBadInput400(String raw) throws Exception {
        paper(9605, "STOPPED");
        String before = snapshot();
        MvcResult r = mockMvc.perform(delete("/api/v1/paper-trading/history/" + raw))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error.code").value("BAD_REQUEST"))
                .andReturn();
        noInternals(r);
        assertThat(snapshot()).isEqualTo(before);
    }

    @Test
    @DisplayName("모의 단건 HTTP — 없는 ID 404(NOT_FOUND), 정상 STOPPED·잔여 없음 204 로 삭제")
    void paperSingleNotFoundAndNoContent() throws Exception {
        paper(9606, "STOPPED");
        jdbc.update("INSERT INTO paper_trading.position(coin_pair,side,entry_price,avg_price,size,session_id,status) VALUES ('KRW-BTC','BUY',1,1,1,9606,'CLOSED')");
        jdbc.update("INSERT INTO paper_trading.\"order\"(coin_pair,side,order_type,quantity,state,session_id) VALUES ('KRW-BTC','BUY','MARKET',1,'FILLED',9606)");
        String before = snapshot();
        MvcResult r = mockMvc.perform(delete("/api/v1/paper-trading/history/9699"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.error.code").value("NOT_FOUND"))
                .andReturn();
        noInternals(r);
        assertThat(snapshot()).isEqualTo(before);
        mockMvc.perform(delete("/api/v1/paper-trading/history/9606")).andExpect(status().isNoContent());
        assertThat(jdbc.queryForObject("SELECT count(*) FROM paper_trading.virtual_balance WHERE id=9606", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM paper_trading.position WHERE session_id=9606", Integer.class)).isZero();
        // 다건의 없는 ID 는 종전대로 400 (단건만 404 로 구분)
        paper(9607, "STOPPED");
        mockMvc.perform(delete("/api/v1/paper-trading/history/bulk").contentType("application/json").content("{\"ids\":[9607,9698]}"))
                .andExpect(status().isBadRequest());
        assertThat(jdbc.queryForObject("SELECT count(*) FROM paper_trading.virtual_balance WHERE id=9607", Integer.class)).isEqualTo(1);
    }

    // ── 2. DELETED 시작 거절 ────────────────────────────────────────

    @ParameterizedTest(name = "LIVE {0} DELETED 시작 — 서비스·직접 API 409, 동기화·잠금·배정·상태 변경 없음")
    @ValueSource(strings = {"REAL", "PAPER"})
    void liveDeletedStartRejected(String type) throws Exception {
        live(9201, type, "DELETED");
        String before = snapshot();
        assertThatThrownBy(() -> liveTradingService.startSession(9201L))
                .isInstanceOf(SessionStateException.class).hasMessageContaining("삭제된 세션");
        MvcResult r = mockMvc.perform(post("/api/v1/trading/sessions/9201/start"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.error.code").value("CONFLICT"))
                .andReturn();
        noInternals(r);
        assertThat(snapshot()).isEqualTo(before);
        noSyncLockAllocationOrTrade();
    }

    @ParameterizedTest(name = "DYNAMIC {0} DELETED 시작 — 서비스 거절·직접 API INVALID_REQUEST, 동기화·잠금·배정·상태 변경 없음")
    @ValueSource(strings = {"REAL", "PAPER"})
    void dynamicDeletedStartRejected(String mode) throws Exception {
        dyn(9202, mode, "DELETED");
        String before = snapshot();
        assertThatThrownBy(() -> dynamicTradingService.startSession(9202L))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("삭제된 세션");
        mockMvc.perform(post("/api/v1/dynamic-sessions/9202/start"))
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.error.message").value(org.hamcrest.Matchers.containsString("삭제된 세션")));
        assertThat(snapshot()).isEqualTo(before);
        noSyncLockAllocationOrTrade();
    }

    @ParameterizedTest(name = "대조 — DYNAMIC PAPER {0} 시작은 그대로 RUNNING")
    @ValueSource(strings = {"STOPPED", "CREATED"})
    void dynamicPaperStartUnchanged(String st) {
        dyn(9203, "PAPER", st);
        assertThat(dynamicTradingService.startSession(9203L).getStatus()).isEqualTo("RUNNING");
        assertThat(jdbc.queryForObject("SELECT status FROM dynamic_session WHERE id=9203", String.class)).isEqualTo("RUNNING");
        dynamicTradingService.stopSession(9203L);
    }

    @ParameterizedTest(name = "대조 — LIVE PAPER 일반 전략 {0} 시작은 그대로 RUNNING")
    @ValueSource(strings = {"STOPPED", "CREATED"})
    void livePaperStartUnchanged(String st) {
        live(9206, "PAPER", st);
        assertThat(liveTradingService.startSession(9206L).getStatus()).isEqualTo("RUNNING");
        assertThat(jdbc.queryForObject("SELECT status FROM live_trading_session WHERE id=9206", String.class)).isEqualTo("RUNNING");
        verify(capitalReservationService).lockAccountBeforeSession(anyString());
        liveTradingService.stopSession(9206L);
    }

    // ── 3. 시작·삭제 경합 ──────────────────────────────────────────

    /** 다른 트랜잭션이 세션 행을 잠근 채 DELETED 로 바꾸는 동안 시작을 부르면, 시작은 기다렸다가 최신 상태(DELETED)로 거절한다. */
    private void startWaitsForDeleteAndRejects(String table, Runnable lockRow, Supplier<Object> start) throws Exception {
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        TransactionTemplate tx = new TransactionTemplate(txManager);
        CompletableFuture<Void> holder = CompletableFuture.runAsync(() -> tx.executeWithoutResult(s -> {
            lockRow.run();
            jdbc.update("UPDATE " + table + " SET status='DELETED', version=version+1 WHERE id=9204");
            locked.countDown();
            try {
                release.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }));
        assertThat(locked.await(5, TimeUnit.SECONDS)).isTrue();
        CompletableFuture<String> st = CompletableFuture.supplyAsync(() -> {
            try {
                start.get();
                return "시작됨";
            } catch (IllegalStateException | SessionStateException e) {
                return "거절: " + e.getMessage();
            }
        });
        Thread.sleep(300);
        assertThat(st).as("삭제 잠금 해제 전에는 끝나지 않음").isNotDone();
        release.countDown();
        holder.get(10, TimeUnit.SECONDS);
        assertThat(st.get(10, TimeUnit.SECONDS)).startsWith("거절").contains("삭제된 세션");
        assertThat(jdbc.queryForObject("SELECT status FROM " + table + " WHERE id=9204", String.class)).isEqualTo("DELETED");
    }

    @Test
    @DisplayName("경합 — LIVE PAPER STOPPED 를 삭제가 잠근 채 DELETED 로 바꾸는 중 시작: 잠금 대기 뒤 DELETED 로 거절, 배정 검사 없음")
    void liveStartDeleteRace() throws Exception {
        live(9204, "PAPER", "STOPPED");
        startWaitsForDeleteAndRejects("live_trading_session", () -> liveRepo.lockAndReadStatus(9204L),
                () -> liveTradingService.startSession(9204L));
        verify(capitalReservationService, never()).checkSessionAllocation(any(), any(), any(), any());
    }

    @Test
    @DisplayName("경합 — DYNAMIC PAPER STOPPED 를 삭제가 잠근 채 DELETED 로 바꾸는 중 시작: 잠금 대기 뒤 DELETED 로 거절")
    void dynamicPaperStartDeleteRace() throws Exception {
        dyn(9204, "PAPER", "STOPPED");
        startWaitsForDeleteAndRejects("dynamic_session", () -> dynRepo.lockAndReadStatus(9204L),
                () -> dynamicTradingService.startSession(9204L));
    }

    @Test
    @DisplayName("경합 — DYNAMIC REAL STOPPED 를 삭제가 잠근 채 DELETED 로 바꾸는 중 시작: 계좌 → 세션 잠금 뒤 DELETED 로 거절, 배정 검사 없음")
    void dynamicRealStartDeleteRace() throws Exception {
        dyn(9204, "REAL", "STOPPED");
        startWaitsForDeleteAndRejects("dynamic_session", () -> dynRepo.lockAndReadStatus(9204L),
                () -> dynamicTradingService.startSession(9204L));
        verify(capitalReservationService, never()).checkSessionAllocation(any(), any(), any(), any());
    }

    @Test
    @DisplayName("DYNAMIC PAPER 시작 대기 중 다른 트랜잭션이 RUNNING으로 바꾸면 재시작하지 않고 거절")
    void dynamicPaperConcurrentStartRejectedAfterLock() throws Exception {
        dyn(9207, "PAPER", "STOPPED");
        CountDownLatch locked = new CountDownLatch(1);
        CountDownLatch release = new CountDownLatch(1);
        TransactionTemplate tx = new TransactionTemplate(txManager);
        CompletableFuture<Void> holder = CompletableFuture.runAsync(() -> tx.executeWithoutResult(s -> {
            dynRepo.lockAndReadStatus(9207L);
            jdbc.update("UPDATE dynamic_session SET status='RUNNING',version=version+1 WHERE id=9207");
            locked.countDown();
            try { release.await(5, TimeUnit.SECONDS); }
            catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        }));
        assertThat(locked.await(5, TimeUnit.SECONDS)).isTrue();
        CompletableFuture<String> start = CompletableFuture.supplyAsync(() -> {
            try { dynamicTradingService.startSession(9207L); return "STARTED_TWICE"; }
            catch (IllegalStateException e) { return "REJECTED: " + e.getMessage(); }
        });
        try {
            Thread.sleep(300);
            assertThat(start).as("waits on the session lock").isNotDone();
        } finally { release.countDown(); }
        holder.get(10, TimeUnit.SECONDS);
        assertThat(start.get(10, TimeUnit.SECONDS)).startsWith("REJECTED:").contains("이미 실행 중");
        assertThat(jdbc.queryForObject("SELECT status FROM dynamic_session WHERE id=9207", String.class)).isEqualTo("RUNNING");
        verify(upbitOrderClient, never()).createOrder(any(), any(), any(), any(), any());
    }

    @Test
    @DisplayName("직접 API 묶음 — 같은 세션을 삭제한 뒤 시작 요청: LIVE PAPER 는 삭제 204 이후 시작 409")
    void deleteThenStartViaApi() throws Exception {
        live(9205, "PAPER", "STOPPED");
        mockMvc.perform(delete("/api/v1/trading/sessions/9205")).andExpect(status().is2xxSuccessful());
        assertThat(jdbc.queryForObject("SELECT status FROM live_trading_session WHERE id=9205", String.class)).isEqualTo("DELETED");
        String before = snapshot();
        mockMvc.perform(post("/api/v1/trading/sessions/9205/start")).andExpect(status().isConflict());
        assertThat(snapshot()).isEqualTo(before);
        verify(portfolioSyncService, never()).syncBalance();
    }
}
