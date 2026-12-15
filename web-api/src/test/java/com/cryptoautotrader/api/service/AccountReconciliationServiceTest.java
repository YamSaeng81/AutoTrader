package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.service.AccountReconciliationService.AccountReconciliationResponse;
import com.cryptoautotrader.api.service.AccountReconciliationService.CoinReconciliation;
import com.cryptoautotrader.api.service.AccountReconciliationService.CoinStatus;
import com.cryptoautotrader.api.service.AccountReconciliationService.KrwStatus;
import com.cryptoautotrader.api.service.AccountReconciliationService.OverallStatus;
import com.cryptoautotrader.api.service.AccountReconciliationService.ReconciliationResult;
import com.cryptoautotrader.api.service.AccountReconciliationService.UnjudgedReason;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.core.portfolio.PortfolioManager;
import com.cryptoautotrader.exchange.upbit.UpbitApiException;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.dto.AccountResponse;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.net.http.HttpTimeoutException;
import java.sql.Timestamp;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * FD06 1차 — 읽기 전용 공유 계좌 ↔ 실자금 세션 자본 대조 통합 검증.
 *
 * <p>검증 항목:</p>
 * <ol>
 *   <li>정상 대조(SURPLUS_UNASSIGNED / MATCH), 정지 세션 참고 분리, PAPER·DYN_PAPER·보호 #522..587 배제,
 *       PortfolioManager 스냅숏 불변</li>
 *   <li>원화 초과 배정(OVER_ALLOCATED → MISMATCH) 및 허용 오차(±100원) 경계</li>
 *   <li>열린 매수 약정(reserved_krw / MARKET / LIMIT) 및 asOf 이후 종결 매수 반영</li>
 *   <li>코인 4상태(MATCH / DUST / UNTRACKED_EXCESS / DB_EXCESS), CLOSING 포함, size=0 예약 슬롯 무잡음</li>
 *   <li>미판정(judged=false, UNJUDGED) 3사유: 진행·불명 주문 / 회계 미반영 체결 / asOf 이후 체결</li>
 *   <li>30초 인메모리 캐시(refresh=false 재사용, refresh=true 우회, TTL 만료 재조회)</li>
 *   <li>거래소 오류(키 미설정·401·429·타임아웃·null 응답) 시 HTTP 503 + data=null(0원 채움 0건) + 실패 미캐시 + 원문 미노출</li>
 *   <li>AccountResponse null 필드(balance/locked/avgBuyPrice=null) NPE 방어 및 MockMvc 엔드포인트 계약</li>
 * </ol>
 */
@DisplayName("FD06 1차 — 읽기 전용 공유 계좌 ↔ 실자금 세션 자본 대조")
class AccountReconciliationServiceTest extends IntegrationTestBase {

    private static final Instant FIXED_T0 = Instant.parse("2026-12-15T06:00:00Z");

    @Autowired
    private AccountReconciliationService reconciliationService;

    @Autowired
    private PortfolioManager portfolioManager;

    @Autowired
    private JdbcTemplate jdbc;

    private UpbitOrderClient originalClient;
    private UpbitOrderClient mockClient;

    @BeforeEach
    void setUp() {
        originalClient = reconciliationService.getUpbitOrderClientForTest();
        mockClient = mock(UpbitOrderClient.class);
        reconciliationService.setUpbitOrderClientForTest(mockClient);
        reconciliationService.setClockForTest(Clock.fixed(FIXED_T0, ZoneOffset.UTC));
        reconciliationService.setIgnoredCurrenciesForTest("");
        reconciliationService.clearCacheForTest();
        cleanFixtures();
    }

    @AfterEach
    void tearDown() {
        cleanFixtures();
        reconciliationService.setUpbitOrderClientForTest(originalClient);
        reconciliationService.setClockForTest(Clock.systemUTC());
        reconciliationService.setIgnoredCurrenciesForTest("");
        reconciliationService.clearCacheForTest();
    }

    private void cleanFixtures() {
        jdbc.update("DELETE FROM \"order\"");
        jdbc.update("DELETE FROM position");
        jdbc.update("DELETE FROM live_trading_session");
        jdbc.update("DELETE FROM dynamic_session");
        jdbc.update("DELETE FROM paper_trading.virtual_balance WHERE id = 550");
    }

    private static AccountResponse acc(String currency, String balance, String locked, String avgBuyPrice) {
        AccountResponse r = new AccountResponse();
        r.setCurrency(currency);
        r.setBalance(balance == null ? null : new BigDecimal(balance));
        r.setLocked(locked == null ? null : new BigDecimal(locked));
        r.setAvgBuyPrice(avgBuyPrice == null ? null : new BigDecimal(avgBuyPrice));
        return r;
    }

    private void insertLiveSession(long id, String sessionType, String status, String availKrw) {
        jdbc.update(
                "INSERT INTO live_trading_session "
                        + "(id, strategy_type, coin_pair, timeframe, initial_capital, available_krw, total_asset_krw, status, session_type) "
                        + "VALUES (?, 'DAILY_SMA20', 'KRW-BTC', 'H1', ?, ?, ?, ?, ?)",
                id, new BigDecimal(availKrw), new BigDecimal(availKrw), new BigDecimal(availKrw), status, sessionType
        );
    }

    private void insertDynamicSession(long id, String tradingMode, String status, String availKrw) {
        jdbc.update(
                "INSERT INTO dynamic_session "
                        + "(id, strategy_type, timeframe, initial_capital, available_krw, total_asset_krw, trading_mode, status) "
                        + "VALUES (?, 'COMPOSITE_MOMENTUM_ICHIMOKU_V2', 'H1', ?, ?, ?, ?, ?)",
                id, new BigDecimal(availKrw), new BigDecimal(availKrw), new BigDecimal(availKrw), tradingMode, status
        );
    }

    private void insertPosition(
            long id, String sessionKind, Long sessionId, String coinPair, String status, String size, String avgPrice
    ) {
        jdbc.update(
                "INSERT INTO position "
                        + "(id, coin_pair, side, entry_price, avg_price, size, session_id, session_kind, status) "
                        + "VALUES (?, ?, 'LONG', ?, ?, ?, ?, ?, ?)",
                id, coinPair, new BigDecimal(avgPrice), new BigDecimal(avgPrice), new BigDecimal(size),
                sessionId, sessionKind, status
        );
    }

    private void insertOrder(
            long id, String sessionKind, Long sessionId, String side, String orderType, String state,
            String price, String quantity, String reservedKrw, Instant filledAt, boolean fillAccountingPending
    ) {
        jdbc.update(
                "INSERT INTO \"order\" "
                        + "(id, session_id, session_kind, coin_pair, side, order_type, price, quantity, state, "
                        + "reserved_krw, filled_at, fill_accounting_pending) "
                        + "VALUES (?, ?, ?, 'KRW-BTC', ?, ?, ?, ?, ?, ?, ?, ?)",
                id, sessionId, sessionKind, side, orderType,
                price == null ? null : new BigDecimal(price),
                new BigDecimal(quantity),
                state,
                reservedKrw == null ? null : new BigDecimal(reservedKrw),
                filledAt == null ? null : Timestamp.from(filledAt),
                fillAccountingPending
        );
    }

    @Test
    @DisplayName("1. 정상 대조(미배정 여유 원화 포함) · 정지/PAPER/DYN_PAPER/보호#550 배제 · PortfolioManager 불변")
    void normalReconciliationExcludesStoppedAndPaperAndKeepsPortfolioSnapshotUnchanged() {
        // LIVE REAL 활성 20,200 + 정지(제외) 50,000 + LIVE PAPER(제외) 999,999
        insertLiveSession(216L, "REAL", "RUNNING", "20200.00");
        insertLiveSession(203L, "REAL", "EMERGENCY_STOPPED", "50000.00");
        insertLiveSession(299L, "PAPER", "RUNNING", "999999.00");
        // DYNAMIC REAL 활성 10,000 + 정지(제외) 30,000 + DYN_PAPER(제외) 888,888
        insertDynamicSession(95L, "REAL", "RUNNING", "10000.00");
        insertDynamicSession(94L, "REAL", "STOPPED", "30000.00");
        insertDynamicSession(199L, "PAPER", "RUNNING", "888888.00");
        // 보호 모의 #550 (paper_trading 스키마 — 완전 무접근 대상)
        jdbc.update(
                "INSERT INTO paper_trading.virtual_balance (id, strategy_name, coin_pair, timeframe, initial_capital, available_krw, total_krw, status) "
                        + "VALUES (550, 'DAILY_SMA20', 'KRW-BTC', 'H1', 1000000, 1000000, 1000000, 'RUNNING')"
        );

        // 거래소 잔고: KRW 가용 95,000 + 묶임 5,000 = 100,000 (미배정 여유금 69,800)
        when(mockClient.getAccounts()).thenReturn(List.of(
                acc("KRW", "95000.00", "5000.00", "0")
        ));

        PortfolioManager.CapitalSnapshot beforeSnap = portfolioManager.getCapitalSnapshot();
        ReconciliationResult result = reconciliationService.reconcile(true);
        PortfolioManager.CapitalSnapshot afterSnap = portfolioManager.getCapitalSnapshot();

        assertThat(result.available()).isTrue();
        AccountReconciliationResponse res = result.response();
        assertThat(res.status()).isEqualTo(OverallStatus.MATCH);
        assertThat(res.judged()).isTrue();
        assertThat(res.unjudgedReasons()).isEmpty();
        assertThat(res.asOf()).isEqualTo(FIXED_T0);

        // KRW 합계 검증 (정지/PAPER/DYN_PAPER 제외)
        assertThat(res.krw().status()).isEqualTo(KrwStatus.SURPLUS_UNASSIGNED);
        assertThat(res.krw().exchangeTotalKrw()).isEqualByComparingTo("100000.00");
        assertThat(res.krw().liveActiveSessionCount()).isEqualTo(1);
        assertThat(res.krw().liveActiveAvailableKrw()).isEqualByComparingTo("20200.00");
        assertThat(res.krw().dynamicActiveSessionCount()).isEqualTo(1);
        assertThat(res.krw().dynamicActiveAvailableKrw()).isEqualByComparingTo("10000.00");
        assertThat(res.krw().allocatedSessionKrw()).isEqualByComparingTo("30200.00");
        assertThat(res.krw().unassignedKrw()).isEqualByComparingTo("69800.00");

        // 정지 세션은 참고용으로만 분리 표기
        assertThat(res.krw().stoppedReference().liveStoppedCount()).isEqualTo(1);
        assertThat(res.krw().stoppedReference().liveStoppedAvailableKrw()).isEqualByComparingTo("50000.00");
        assertThat(res.krw().stoppedReference().dynamicStoppedCount()).isEqualTo(1);
        assertThat(res.krw().stoppedReference().dynamicStoppedAvailableKrw()).isEqualByComparingTo("30000.00");

        // PortfolioManager 스냅숏 불변 확인
        assertThat(afterSnap).isEqualTo(beforeSnap);
    }

    @Test
    @DisplayName("2. 원화 초과 배정(OVER_ALLOCATED → MISMATCH)과 허용 오차(±100원 → MATCH) 경계")
    void krwOverAllocatedAndToleranceBoundary() {
        insertLiveSession(1L, "REAL", "RUNNING", "50000.00");
        insertDynamicSession(2L, "REAL", "PAUSED", "30000.00");

        // ① 80원 부족 (허용 오차 100원 이내) → MATCH
        when(mockClient.getAccounts()).thenReturn(List.of(acc("KRW", "79920.00", "0", "0")));
        AccountReconciliationResponse withinTol = reconciliationService.reconcile(true).response();
        assertThat(withinTol.status()).isEqualTo(OverallStatus.MATCH);
        assertThat(withinTol.krw().status()).isEqualTo(KrwStatus.MATCH);
        assertThat(withinTol.krw().unassignedKrw()).isEqualByComparingTo("-80.00");

        // ② 150원 부족 (허용 오차 초과) → OVER_ALLOCATED + MISMATCH
        when(mockClient.getAccounts()).thenReturn(List.of(acc("KRW", "79850.00", "0", "0")));
        AccountReconciliationResponse over = reconciliationService.reconcile(true).response();
        assertThat(over.status()).isEqualTo(OverallStatus.MISMATCH);
        assertThat(over.krw().status()).isEqualTo(KrwStatus.OVER_ALLOCATED);
        assertThat(over.krw().unassignedKrw()).isEqualByComparingTo("-150.00");
    }

    @Test
    @DisplayName("3. 열린 매수 약정액(reserved_krw / LIMIT SUBMITTED / MARKET PENDING) 반영 및 DYN_PAPER 주문 제외")
    void openBuyCommitmentsAccountedCorrectlyAndExcludesDynPaper() {
        insertLiveSession(10L, "REAL", "RUNNING", "10000.00");
        // LIVE LIMIT SUBMITTED(reserved_krw 우선 12,000 — 지정가 대기는 보류 아님)
        // + DYNAMIC PENDING(MARKET quantity=8,000) + LIVE PENDING(LIMIT 5,000*2=10,000)
        insertOrder(101L, "LIVE", 10L, "BUY", "LIMIT", "SUBMITTED", "15000", "1", "12000", null, false);
        insertOrder(102L, "DYNAMIC", 95L, "BUY", "MARKET", "PENDING", null, "8000", null, null, false);
        insertOrder(103L, "LIVE", 10L, "BUY", "LIMIT", "PENDING", "5000", "2", null, null, false);
        // DYN_PAPER 열린 매수(제외 대상)
        insertOrder(104L, "DYN_PAPER", 199L, "BUY", "MARKET", "SUBMITTED", null, "99999", "99999", null, false);

        // 거래소 원화 40,000 = 세션 10,000 + 열린 매수 30,000 → 완전 일치
        when(mockClient.getAccounts()).thenReturn(List.of(acc("KRW", "10000.00", "30000.00", "0")));
        AccountReconciliationResponse res = reconciliationService.reconcile(true).response();

        assertThat(res.status()).isEqualTo(OverallStatus.MATCH);
        assertThat(res.judged()).isTrue();
        assertThat(res.krw().openBuyCommitmentKrw()).isEqualByComparingTo("30000.00");
        assertThat(res.krw().expectedTrackedKrw()).isEqualByComparingTo("40000.00");
        assertThat(res.krw().unassignedKrw()).isEqualByComparingTo("0.00");
    }

    @Test
    @DisplayName("4. 코인 대조 4상태(MATCH / DUST / UNTRACKED_EXCESS / DB_EXCESS) · CLOSING 포함 · PAPER/size=0 제외")
    void coinReconciliationCoversAllFourStatusesAndExcludesPaperAndZeroSlots() {
        insertLiveSession(1L, "REAL", "RUNNING", "10000.00");
        insertLiveSession(2L, "PAPER", "RUNNING", "10000.00");
        insertDynamicSession(10L, "REAL", "RUNNING", "10000.00");
        insertDynamicSession(11L, "PAPER", "RUNNING", "10000.00");

        // BTC: LIVE OPEN(0.001) + DYNAMIC CLOSING(0.002) = 0.003 → 거래소(0.001 + locked 0.002)와 MATCH
        insertPosition(1L, "LIVE", 1L, "KRW-BTC", "OPEN", "0.00100000", "100000000");
        insertPosition(2L, "DYNAMIC", 10L, "KRW-BTC", "CLOSING", "0.00200000", "100000000");
        // XRP: DYN_PAPER(제외) + LIVE PAPER(제외) → 거래소에도 없음 → 목록에 나타나지 않아야 함
        insertPosition(3L, "DYN_PAPER", 11L, "KRW-XRP", "OPEN", "500.00000000", "1000");
        insertPosition(4L, "LIVE", 2L, "KRW-XRP", "OPEN", "500.00000000", "1000");
        // ADA: size=0 예약 슬롯만 존재 → 허위 DB_EXCESS가 생기면 안 됨
        insertPosition(5L, "DYNAMIC", 10L, "KRW-ADA", "OPEN", "0.00000000", "1000");
        // SOL: DB에 0.01개(약 2,000원 상당이어도 DB 초과는 먼지 축소 없이 DB_EXCESS!)
        insertPosition(6L, "LIVE", 1L, "KRW-SOL", "OPEN", "0.01000000", "200000");

        when(mockClient.getAccounts()).thenReturn(List.of(
                acc("KRW", "30000.00", "0", "0"),
                acc("BTC", "0.00100000", "0.00200000", "100000000"),
                // ETH: 거래소 0.0005 * 4,000,000 = 2,000원 (< 5,000원) → DUST
                acc("ETH", "0.00050000", "0", "4000000"),
                // DOGE: 거래소 100 * 300 = 30,000원 (≥ 5,000원) → UNTRACKED_EXCESS
                acc("DOGE", "100.00000000", "0", "300"),
                // LINK: 거래소 1개인데 avg_buy_price=0(단가 미확인) → 보수적으로 UNTRACKED_EXCESS
                acc("LINK", "1.00000000", "0", "0")
        ));

        AccountReconciliationResponse res = reconciliationService.reconcile(true).response();
        assertThat(res.status()).isEqualTo(OverallStatus.MISMATCH);
        assertThat(res.coinSummary().totalCoins()).isEqualTo(5);
        assertThat(res.coinSummary().matchCount()).isEqualTo(1);
        assertThat(res.coinSummary().dustCount()).isEqualTo(1);
        assertThat(res.coinSummary().untrackedExcessCount()).isEqualTo(2);
        assertThat(res.coinSummary().dbExcessCount()).isEqualTo(1);

        // 심각도 우선 정렬 확인: DB_EXCESS(SOL) → UNTRACKED_EXCESS(DOGE, LINK) → DUST(ETH) → MATCH(BTC)
        assertThat(res.coins().stream().map(CoinReconciliation::currency).toList())
                .containsExactly("SOL", "DOGE", "LINK", "ETH", "BTC");

        Map<String, CoinReconciliation> byCur = res.coins().stream()
                .collect(Collectors.toMap(CoinReconciliation::currency, Function.identity()));

        assertThat(byCur.get("BTC").status()).isEqualTo(CoinStatus.MATCH);
        assertThat(byCur.get("BTC").dbLiveSize()).isEqualByComparingTo("0.00100000");
        assertThat(byCur.get("BTC").dbDynamicSize()).isEqualByComparingTo("0.00200000");
        assertThat(byCur.get("BTC").dbPositionCount()).isEqualTo(2);

        assertThat(byCur.get("ETH").status()).isEqualTo(CoinStatus.DUST);
        assertThat(byCur.get("ETH").estimatedDiffKrw()).isEqualByComparingTo("2000.00");

        assertThat(byCur.get("DOGE").status()).isEqualTo(CoinStatus.UNTRACKED_EXCESS);
        assertThat(byCur.get("DOGE").estimatedDiffKrw()).isEqualByComparingTo("30000.00");

        assertThat(byCur.get("LINK").status()).isEqualTo(CoinStatus.UNTRACKED_EXCESS);
        assertThat(byCur.get("LINK").estimatedDiffKrw()).isNull();
        assertThat(byCur.get("LINK").estimatedValueSource()).isEqualTo("UNKNOWN");

        assertThat(byCur.get("SOL").status()).isEqualTo(CoinStatus.DB_EXCESS);
        assertThat(byCur.get("SOL").diffQty()).isEqualByComparingTo("-0.01000000");
        assertThat(byCur.get("SOL").estimatedDiffKrw()).isEqualByComparingTo("2000.00");
        assertThat(byCur.get("SOL").estimatedValueSource()).isEqualTo("DB_AVG_PRICE");
    }

    @Test
    @DisplayName("5. 미판정(judged=false, UNJUDGED) 3가지 사유 각각 검증: 진행·불명 주문 / 회계 미반영 / asOf 이후 체결")
    void unjudgedTriggeredByInFlightPendingAccountingOrPostAsOfFill() {
        when(mockClient.getAccounts()).thenReturn(List.of(acc("KRW", "50000.00", "0", "0")));

        // ① 진행·불명 주문(UNKNOWN)
        insertOrder(201L, "LIVE", 1L, "BUY", "MARKET", "UNKNOWN", null, "10000", "10000", null, false);
        AccountReconciliationResponse r1 = reconciliationService.reconcile(true).response();
        assertThat(r1.judged()).isFalse();
        assertThat(r1.status()).isEqualTo(OverallStatus.UNJUDGED);
        assertThat(r1.krw().status()).isEqualTo(KrwStatus.UNJUDGED);
        assertThat(r1.unjudgedReasons()).containsExactly(UnjudgedReason.IN_FLIGHT_ORDERS);
        assertThat(r1.diagnostics().inFlightOrderCount()).isEqualTo(1L);

        // ② 회계 미반영 체결 대기(fill_accounting_pending = TRUE)
        cleanFixtures();
        insertOrder(202L, "DYNAMIC", 10L, "BUY", "MARKET", "FILLED", null, "10000", "10000", FIXED_T0.minusSeconds(60), true);
        AccountReconciliationResponse r2 = reconciliationService.reconcile(true).response();
        assertThat(r2.judged()).isFalse();
        assertThat(r2.status()).isEqualTo(OverallStatus.UNJUDGED);
        assertThat(r2.unjudgedReasons()).containsExactly(UnjudgedReason.PENDING_FILL_ACCOUNTING);
        assertThat(r2.diagnostics().pendingFillAccountingCount()).isEqualTo(1L);

        // ③ asOf 이후(경계 포함) 체결 반영(filled_at >= FIXED_T0)
        cleanFixtures();
        insertOrder(203L, "LIVE", 1L, "BUY", "MARKET", "FILLED", null, "10000", "10000", FIXED_T0, false);
        AccountReconciliationResponse r3 = reconciliationService.reconcile(true).response();
        assertThat(r3.judged()).isFalse();
        assertThat(r3.status()).isEqualTo(OverallStatus.UNJUDGED);
        assertThat(r3.unjudgedReasons()).containsExactly(UnjudgedReason.POST_AS_OF_FILLS);
        assertThat(r3.diagnostics().postAsOfFillCount()).isEqualTo(1L);
        assertThat(r3.krw().filledSinceAsOfBuyKrw()).isEqualByComparingTo("10000.00");

        // ④ 시장가(MARKET) SUBMITTED 주문은 보류(IN_FLIGHT_ORDERS)에 포함되고,
        //    동시에 존재하는 코인 DB_EXCESS 불일치는 코인 목록·집계에서 가려지지 않는다.
        cleanFixtures();
        insertLiveSession(1L, "REAL", "RUNNING", "20000.00");
        insertOrder(204L, "LIVE", 1L, "BUY", "MARKET", "SUBMITTED", null, "10000", "10000", null, false);
        insertPosition(70L, "LIVE", 1L, "KRW-SOL", "OPEN", "0.50000000", "200000");
        AccountReconciliationResponse r4 = reconciliationService.reconcile(true).response();
        assertThat(r4.judged()).isFalse();
        assertThat(r4.status()).isEqualTo(OverallStatus.UNJUDGED);
        assertThat(r4.unjudgedReasons()).containsExactly(UnjudgedReason.IN_FLIGHT_ORDERS);
        assertThat(r4.diagnostics().inFlightOrderCount()).isEqualTo(1L);
        assertThat(r4.coinSummary().dbExcessCount()).isEqualTo(1);
        assertThat(r4.coins()).hasSize(1);
        assertThat(r4.coins().get(0).status()).isEqualTo(CoinStatus.DB_EXCESS);
    }

    @Test
    @DisplayName("6. 30초 인메모리 캐시: refresh=false 재사용, refresh=true 우회, TTL 경과 후 재조회")
    void cacheReusesWithinTtlAndRefreshesOnForceOrExpiry() {
        when(mockClient.getAccounts()).thenReturn(List.of(acc("KRW", "50000.00", "0", "0")));

        // t=0: 최초 조회 → 거래소 1회
        AccountReconciliationResponse first = reconciliationService.reconcile(false).response();
        assertThat(first.fromCache()).isFalse();
        assertThat(first.cacheAgeSeconds()).isEqualTo(0L);

        // t=+12초: refresh=false → 캐시 반환, 거래소 여전히 1회
        reconciliationService.setClockForTest(Clock.fixed(FIXED_T0.plusSeconds(12), ZoneOffset.UTC));
        AccountReconciliationResponse cached = reconciliationService.reconcile(false).response();
        assertThat(cached.fromCache()).isTrue();
        assertThat(cached.cacheAgeSeconds()).isEqualTo(12L);
        verify(mockClient, times(1)).getAccounts();

        // t=+12초: refresh=true → 캐시 우회, 거래소 2회
        AccountReconciliationResponse forced = reconciliationService.reconcile(true).response();
        assertThat(forced.fromCache()).isFalse();
        verify(mockClient, times(2)).getAccounts();

        // t=+43초 (마지막 캐시 시점 +12초로부터 31초 경과): TTL 만료 → 거래소 3회
        reconciliationService.setClockForTest(Clock.fixed(FIXED_T0.plusSeconds(43), ZoneOffset.UTC));
        AccountReconciliationResponse expired = reconciliationService.reconcile(false).response();
        assertThat(expired.fromCache()).isFalse();
        verify(mockClient, times(3)).getAccounts();
    }

    @Test
    @DisplayName("7. 거래소 오류(키 미설정·401·429·타임아웃·null 응답) 시 503 불가 + 0원 채움 0건 + 미캐시 + 원문 미노출")
    void exchangeErrorsReturnUnavailableWithoutZeroFillingOrCachingOrLeakingRawMessage() {
        // ① 키 미설정 (client == null)
        reconciliationService.setUpbitOrderClientForTest(null);
        ReconciliationResult noKey = reconciliationService.reconcile(false);
        assertThat(noKey.available()).isFalse();
        assertThat(noKey.response()).isNull();
        assertThat(noKey.errorCode()).isEqualTo(AccountReconciliationService.ERR_API_KEY_NOT_CONFIGURED);

        // ② HTTP 401 (UpbitApiException 감쌈, 민감 문자열 미노출)
        reconciliationService.setUpbitOrderClientForTest(mockClient);
        doThrow(new RuntimeException(
                "계좌 조회 실패",
                new UpbitApiException("계좌 조회", 401, "{\"error\":{\"name\":\"jwt_verification\",\"message\":\"SECRET_TOKEN_LEAK\"}}")
        )).when(mockClient).getAccounts();
        ReconciliationResult auth = reconciliationService.reconcile(false);
        assertThat(auth.available()).isFalse();
        assertThat(auth.errorCode()).isEqualTo(AccountReconciliationService.ERR_EXCHANGE_AUTH_FAILED);
        assertThat(auth.errorMessage()).doesNotContain("SECRET_TOKEN_LEAK");

        // ③ HTTP 429
        doThrow(new RuntimeException(
                "계좌 조회 실패",
                new UpbitApiException("계좌 조회", 429, "{\"error\":{\"name\":\"too_many_requests\"}}")
        )).when(mockClient).getAccounts();
        assertThat(reconciliationService.reconcile(false).errorCode())
                .isEqualTo(AccountReconciliationService.ERR_EXCHANGE_RATE_LIMITED);

        // ④ 타임아웃
        doThrow(new RuntimeException(
                "계좌 조회 실패",
                new HttpTimeoutException("request timed out")
        )).when(mockClient).getAccounts();
        assertThat(reconciliationService.reconcile(false).errorCode())
                .isEqualTo(AccountReconciliationService.ERR_EXCHANGE_TIMEOUT);

        // ⑤ null 응답 (0원으로 대체하지 않음)
        doReturn(null).when(mockClient).getAccounts();
        assertThat(reconciliationService.reconcile(false).errorCode())
                .isEqualTo(AccountReconciliationService.ERR_EXCHANGE_UNAVAILABLE);

        // ⑥ 실패 직후 복구되면 캐시에 막히지 않고 즉시 정상 반환
        doReturn(List.of(acc("KRW", "10000.00", "0", "0"))).when(mockClient).getAccounts();
        ReconciliationResult recovered = reconciliationService.reconcile(false);
        assertThat(recovered.available()).isTrue();
        assertThat(recovered.response().krw().exchangeTotalKrw()).isEqualByComparingTo("10000.00");
    }

    @Test
    @DisplayName("8. AccountResponse null 필드(balance/locked/avgBuyPrice=null) NPE 방어")
    void handlesNullFieldsInAccountResponseSafely() {
        when(mockClient.getAccounts()).thenReturn(List.of(
                acc("KRW", null, null, null),
                acc("BTC", "0.01", null, null),
                acc(null, "100", "0", "1000")
        ));

        ReconciliationResult result = reconciliationService.reconcile(true);
        assertThat(result.available()).isTrue();
        assertThat(result.response().krw().exchangeTotalKrw()).isEqualByComparingTo("0.00");
        assertThat(result.response().coins()).hasSize(1);
        assertThat(result.response().coins().get(0).currency()).isEqualTo("BTC");
        assertThat(result.response().coins().get(0).status()).isEqualTo(CoinStatus.UNTRACKED_EXCESS);
    }

    @Test
    @DisplayName("9. MockMvc GET /api/v1/trading/account-reconciliation 정상 200 및 거래소 오류 503 응답 계약")
    void controllerEndpointReturns200OnSuccessAnd503OnExchangeUnavailable() throws Exception {
        insertLiveSession(216L, "REAL", "RUNNING", "20200.00");
        when(mockClient.getAccounts()).thenReturn(List.of(
                acc("KRW", "50200.00", "0", "0")
        ));

        mockMvc.perform(get("/api/v1/trading/account-reconciliation"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.success").value(true))
                .andExpect(jsonPath("$.data.status").value("MATCH"))
                .andExpect(jsonPath("$.data.judged").value(true))
                .andExpect(jsonPath("$.data.fromCache").value(false))
                .andExpect(jsonPath("$.data.krw.status").value("SURPLUS_UNASSIGNED"))
                .andExpect(jsonPath("$.data.krw.unassignedKrw").value(30000.0));

        // 2차 호출: 캐시 적중
        mockMvc.perform(get("/api/v1/trading/account-reconciliation"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.data.fromCache").value(true));

        // 거래소 키 미설정 → HTTP 503 + success=false + data 없음 + error.code
        reconciliationService.setUpbitOrderClientForTest(null);
        mockMvc.perform(get("/api/v1/trading/account-reconciliation").param("refresh", "true"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(jsonPath("$.success").value(false))
                .andExpect(jsonPath("$.data").doesNotExist())
                .andExpect(jsonPath("$.error.code").value("API_KEY_NOT_CONFIGURED"))
                .andExpect(jsonPath("$.error.message").isString());
    }

    @Test
    @DisplayName("10. 외부·에어드랍 제외(EXCLUDED_EXTERNAL): DB=0일 때만 투명 제외·MATCH 유지, DB 포지션 존재 시 정상 불일치 판정")
    void ignoredCurrenciesClassifiedAsExcludedExternalOnlyWhenDbTrackedIsZero() {
        insertLiveSession(216L, "REAL", "RUNNING", "20200.00");
        insertDynamicSession(95L, "REAL", "RUNNING", "9404.91");
        // KRW 접두어·소문자·원화(KRW) 혼입 입력 정규화 검증 (KRW는 절대 제외 불가)
        reconciliationService.setIgnoredCurrenciesForTest("KRW, krw-apenft , customair ");

        doReturn(List.of(
                acc("KRW", "55376.47", "0", "0"),
                acc("APENFT", "3070.99808821", "0", "0")
        )).when(mockClient).getAccounts();

        // ① DB 추적 0건 → EXCLUDED_EXTERNAL 로 투명 표시, 종합 상태는 MATCH
        AccountReconciliationResponse res = reconciliationService.reconcile(true).response();
        assertThat(res.status()).isEqualTo(OverallStatus.MATCH);
        assertThat(res.excludedExternalCount()).isEqualTo(1);
        assertThat(res.coinSummary().totalCoins()).isEqualTo(1);
        assertThat(res.coinSummary().untrackedExcessCount()).isEqualTo(0);
        assertThat(res.coins()).hasSize(1);
        assertThat(res.coins().get(0).currency()).isEqualTo("APENFT");
        assertThat(res.coins().get(0).status()).isEqualTo(CoinStatus.EXCLUDED_EXTERNAL);
        assertThat(res.coins().get(0).exchangeTotal()).isEqualByComparingTo("3070.99808821");
        assertThat(res.coins().get(0).estimatedDiffKrw()).isNull();
        assertThat(res.coins().get(0).estimatedValueSource()).isEqualTo("UNKNOWN");

        // ② 제외 목록에 있는 통화라도 DB 실자금 포지션이 생기면 절대 EXCLUDED_EXTERNAL로 숨기지 않는다
        //    (차이 2,970.99808821 × 평균가 10원 ≈ 29,710원 >= 5,000원 DUST 임계값 → UNTRACKED_EXCESS / MISMATCH)
        insertPosition(80L, "LIVE", 216L, "KRW-APENFT", "OPEN", "100.00000000", "10");
        AccountReconciliationResponse withPos = reconciliationService.reconcile(true).response();
        assertThat(withPos.status()).isEqualTo(OverallStatus.MISMATCH);
        assertThat(withPos.excludedExternalCount()).isEqualTo(0);
        assertThat(withPos.coinSummary().untrackedExcessCount()).isEqualTo(1);
        assertThat(withPos.coins().get(0).status()).isEqualTo(CoinStatus.UNTRACKED_EXCESS);

        // ③ DB 포지션이 거래소보다 크면(DB 초과) 역시 DB_EXCESS 로 경고한다
        cleanFixtures();
        insertLiveSession(216L, "REAL", "RUNNING", "20200.00");
        insertPosition(81L, "LIVE", 216L, "KRW-APENFT", "OPEN", "5000.00000000", "10");
        AccountReconciliationResponse dbExcess = reconciliationService.reconcile(true).response();
        assertThat(dbExcess.status()).isEqualTo(OverallStatus.MISMATCH);
        assertThat(dbExcess.excludedExternalCount()).isEqualTo(0);
        assertThat(dbExcess.coinSummary().dbExcessCount()).isEqualTo(1);
        assertThat(dbExcess.coins().get(0).status()).isEqualTo(CoinStatus.DB_EXCESS);
    }
}
