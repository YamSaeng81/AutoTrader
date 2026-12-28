package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExecutionDriftLogEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.OrderEntity;
import com.cryptoautotrader.api.repository.ExecutionDriftLogRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.AopTestUtils;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.atomic.AtomicLong;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * FD13 5차(V104) — {@code execution_drift_log.latency_ms} 계측·저장·집계·구판 호환 통합 회귀 테스트.
 */
class Fd13DriftLatencyTest extends IntegrationTestBase {

    @Autowired private ExecutionDriftTracker driftTracker;
    @Autowired private ExecutionDriftLogRepository driftRepo;
    @Autowired private LiveTradingSessionRepository liveSessionRepo;
    @Autowired private DecisionEvidenceService decisionEvidenceService;
    @Autowired private OrderExecutionEngine orderExecutionEngine;
    @Autowired private JdbcTemplate jdbcTemplate;

    private OrderExecutionEngine targetEngine;
    private Object originalUpbitOrderClient;
    private Object originalDriftTracker;

    @BeforeEach
    void setUp() {
        targetEngine = AopTestUtils.getTargetObject(orderExecutionEngine);
        originalUpbitOrderClient = ReflectionTestUtils.getField(targetEngine, "upbitOrderClient");
        originalDriftTracker = ReflectionTestUtils.getField(targetEngine, "executionDriftTracker");
        driftRepo.deleteAll();
        liveSessionRepo.deleteAll();
    }

    @AfterEach
    void tearDown() {
        ReflectionTestUtils.setField(targetEngine, "upbitOrderClient", originalUpbitOrderClient);
        ReflectionTestUtils.setField(targetEngine, "executionDriftTracker", originalDriftTracker);
        targetEngine.setNanoTimeSupplier(System::nanoTime);
        driftRepo.deleteAll();
        liveSessionRepo.deleteAll();
    }

    @Test
    @DisplayName("(1) ExecutionDriftTracker 단위: latencyMs 명시·자동 매칭 1회 소비·음수/null 안전 처리")
    void trackerUnitLatencyMatchingAndNullSafety() {
        ExecutionDriftLogRepository mockRepo = mock(ExecutionDriftLogRepository.class);
        TelegramNotificationService mockTg = mock(TelegramNotificationService.class);
        ExecutionDriftTracker unitTracker = new ExecutionDriftTracker(mockRepo, mockTg);

        // 1) 주문 제출 지연 버퍼 기록 -> 기존 9-인자 recordInNewTransaction 호출 시 자동 매칭 + 1회 소비
        unitTracker.recordOrderSubmitLatency(1001L, 142L);
        unitTracker.recordInNewTransaction(
                10L, "LIVE", "KRW-BTC", "DAILY_SMA20", "BUY",
                new BigDecimal("100000"), new BigDecimal("100100"), Instant.now(), 1001L);

        ArgumentCaptor<ExecutionDriftLogEntity> cap = ArgumentCaptor.forClass(ExecutionDriftLogEntity.class);
        verify(mockRepo).save(cap.capture());
        assertThat(cap.getValue().getLatencyMs()).isEqualTo(142L);
        assertThat(unitTracker.consumeOrderSubmitLatency(1001L))
                .as("1회 소비 후 버퍼에서 제거되어야 한다")
                .isNull();

        // 2) 음수 지연 무시 + 명시적 null 전달 시 null 저장 (PAPER/재기동 복구 경로)
        unitTracker.recordOrderSubmitLatency(1002L, -10L);
        unitTracker.recordInNewTransaction(
                10L, "PAPER", "KRW-BTC", "DAILY_SMA20", "BUY",
                new BigDecimal("100000"), new BigDecimal("100100"), Instant.now(), 1002L, null);
        verify(mockRepo, org.mockito.Mockito.times(2)).save(cap.capture());
        assertThat(cap.getValue().getLatencyMs()).isNull();
    }

    @Test
    @DisplayName("(2) OrderExecutionEngine.submitToExchange: 단조 시계 기반 HTTP 왕복 지연(185ms) 측정 및 예외 격리")
    void orderExecutionEngineMeasuresLatencyAndIsolatesErrors() throws Exception {
        UpbitOrderClient mockClient = mock(UpbitOrderClient.class);
        ExecutionDriftTracker mockTracker = mock(ExecutionDriftTracker.class);
        UpbitOrderClient.ExchangeResult okResult = mock(UpbitOrderClient.ExchangeResult.class);
        when(mockClient.createOrder(any(), any(), any(), any(), any(), any())).thenReturn(okResult);

        ReflectionTestUtils.setField(targetEngine, "upbitOrderClient", mockClient);
        ReflectionTestUtils.setField(targetEngine, "executionDriftTracker", mockTracker);

        AtomicLong tick = new AtomicLong(0L);
        long[] nanos = {1_000_000_000L, 1_185_400_000L}; // 185.4ms -> 185ms
        targetEngine.setNanoTimeSupplier(() -> nanos[(int) Math.min(tick.getAndIncrement(), 1)]);

        OrderEntity order = OrderEntity.builder()
                .id(777L)
                .coinPair("KRW-BTC")
                .side("BUY")
                .orderType("MARKET")
                .quantity(new BigDecimal("10000"))
                .clientOrderId("cid-777")
                .build();

        UpbitOrderClient.ExchangeResult result = ReflectionTestUtils.invokeMethod(
                targetEngine, "submitToExchange", order);
        assertThat(result).isSameAs(okResult);
        verify(mockTracker).recordOrderSubmitLatency(777L, 185L);

        // 트래커 예외가 주문 반환을 방해하지 않아야 한다
        tick.set(0L);
        doThrow(new RuntimeException("tracker boom")).when(mockTracker).recordOrderSubmitLatency(778L, 185L);
        OrderEntity order2 = OrderEntity.builder()
                .id(778L).coinPair("KRW-BTC").side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("10000")).clientOrderId("cid-778").build();
        UpbitOrderClient.ExchangeResult result2 = ReflectionTestUtils.invokeMethod(
                targetEngine, "submitToExchange", order2);
        assertThat(result2).isSameAs(okResult);

        // 거래소 네트워크 예외 시에는 지연 기록을 남기지 않고 원래 예외를 전파한다
        tick.set(0L);
        when(mockClient.createOrder(any(), any(), any(), any(), any(), any()))
                .thenThrow(new RuntimeException("network timeout"));
        OrderEntity order3 = OrderEntity.builder()
                .id(779L).coinPair("KRW-BTC").side("BUY").orderType("MARKET")
                .quantity(new BigDecimal("10000")).clientOrderId("cid-779").build();
        assertThatThrownBy(() -> ReflectionTestUtils.invokeMethod(targetEngine, "submitToExchange", order3))
                .hasMessageContaining("network timeout");
        verify(mockTracker, never()).recordOrderSubmitLatency(org.mockito.ArgumentMatchers.eq(779L), org.mockito.ArgumentMatchers.anyLong());
    }

    @Test
    @DisplayName("(3) V103 구판 호환 INSERT(latency_ms 생략) + V104 신판 저장 및 DecisionEvidenceService avgLatencyMs 통합 집계")
    void v103BackwardCompatInsertAndDecisionEvidenceLatencyAggregation() {
        LiveTradingSessionEntity session = liveSessionRepo.save(LiveTradingSessionEntity.builder()
                .strategyType("DAILY_SMA20")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .initialCapital(new BigDecimal("20200"))
                .availableKrw(new BigDecimal("20200"))
                .totalAssetKrw(new BigDecimal("20200"))
                .status("RUNNING")
                .build());
        Long sid = session.getId();

        // 1) V103 구판 jar 시뮬레이션: latency_ms 컬럼 없이 INSERT 성공 (롤백 호환성)
        jdbcTemplate.update(
                "INSERT INTO execution_drift_log "
                        + "(session_kind, session_id, coin_pair, strategy_type, side, signal_price, fill_price, order_id, slippage_pct, executed_at) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                "LIVE", sid, "KRW-BTC", "DAILY_SMA20", "BUY",
                new BigDecimal("100000"), new BigDecimal("100100"), 9001L, new BigDecimal("0.100000"),
                java.sql.Timestamp.from(Instant.now()));

        // 2) V104 신판 저장: orderId 버퍼 매칭(120ms) + 명시적 전달(180ms)
        driftTracker.recordOrderSubmitLatency(9002L, 120L);
        driftTracker.recordInNewTransaction(
                sid, "LIVE", "KRW-BTC", "DAILY_SMA20", "SELL",
                new BigDecimal("100000"), new BigDecimal("99900"), Instant.now(), 9002L);
        driftTracker.recordInNewTransaction(
                sid, "LIVE", "KRW-BTC", "DAILY_SMA20", "BUY",
                new BigDecimal("100000"), new BigDecimal("100050"), Instant.now(), 9003L, 180L);

        List<ExecutionDriftLogEntity> saved = driftRepo.findAll();
        assertThat(saved).hasSize(3);
        assertThat(saved).extracting(ExecutionDriftLogEntity::getLatencyMs)
                .containsExactlyInAnyOrder(null, 120L, 180L);

        // 3) DecisionEvidenceService 에서 null 제외 2건 평균 (120 + 180) / 2 = 150.00ms 집계
        DecisionEvidenceService.Evidence ev = decisionEvidenceService.summarize("LIVE", sid, 30);
        assertThat(ev.executionDrift().status()).isEqualTo("OK");
        assertThat(ev.executionDrift().sampleCount()).isEqualTo(3);
        assertThat(ev.executionDrift().avgLatencyMs()).isEqualByComparingTo("150.00");
    }
}
