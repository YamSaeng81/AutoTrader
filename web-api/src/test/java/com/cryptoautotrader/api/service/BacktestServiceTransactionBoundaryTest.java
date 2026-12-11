package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.BacktestMetricsEntity;
import com.cryptoautotrader.api.entity.BacktestRunEntity;
import com.cryptoautotrader.api.entity.CandleDataEntity;
import com.cryptoautotrader.api.repository.BacktestMetricsRepository;
import com.cryptoautotrader.api.repository.BacktestRunRepository;
import com.cryptoautotrader.api.repository.BacktestTradeRepository;
import com.cryptoautotrader.api.repository.CandleDataRepository;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.ExitRuleFormula;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategyRegistry;
import com.cryptoautotrader.strategy.StrategySignal;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.TransactionException;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.AbstractPlatformTransactionManager;
import org.springframework.transaction.support.DefaultTransactionStatus;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.lang.reflect.Method;
import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * {@link BacktestService}의 트랜잭션 경계 단위 테스트.
 *
 * <p>M15 2년 등 장시간 백테스트·Walk-Forward CPU 연산 중 HikariCP 커넥션을 점유해
 * {@code Apparent connection leak detected} 경고가 발생하는 회귀를 막기 위해,
 * 캔들 조회·전략 평가 구간에는 트랜잭션이 열리지 않고 DB 저장 시점에만 짧은 단일 트랜잭션이
 * 열리고 커밋/롤백됨을 검증한다.</p>
 */
@DisplayName("BacktestService — CPU 연산과 DB 저장 트랜잭션 경계 분리")
class BacktestServiceTransactionBoundaryTest {

    private static final String PROBE_STRATEGY = "TX_BOUNDARY_PROBE_STRATEGY";
    private static final String FAIL_STRATEGY  = "TX_BOUNDARY_FAIL_STRATEGY";
    private static final Instant BASE_TIME     = Instant.parse("2025-01-01T00:00:00Z");

    private CandleDataRepository candleDataRepository;
    private BacktestRunRepository backtestRunRepository;
    private BacktestMetricsRepository backtestMetricsRepository;
    private BacktestTradeRepository backtestTradeRepository;
    private RiskManagementService riskManagementService;
    private RecordingTransactionManager txManager;
    private BacktestService backtestService;

    @BeforeEach
    void setUp() {
        candleDataRepository      = Mockito.mock(CandleDataRepository.class);
        backtestRunRepository     = Mockito.mock(BacktestRunRepository.class);
        backtestMetricsRepository = Mockito.mock(BacktestMetricsRepository.class);
        backtestTradeRepository   = Mockito.mock(BacktestTradeRepository.class);
        riskManagementService     = Mockito.mock(RiskManagementService.class);
        txManager                 = new RecordingTransactionManager();

        when(riskManagementService.getExitRuleConfig()).thenReturn(ExitRuleConfig.defaults());

        backtestService = new BacktestService(
                candleDataRepository,
                backtestRunRepository,
                backtestMetricsRepository,
                backtestTradeRepository,
                txManager,
                riskManagementService
        );
    }

    @AfterEach
    void tearDown() {
        StrategyRegistry.unregister(PROBE_STRATEGY);
        StrategyRegistry.unregister(FAIL_STRATEGY);
    }

    @Test
    @DisplayName("CPU 연산 진입 메서드와 클래스에는 전체 @Transactional 이 붙어 있지 않다")
    void cpuComputeMethodsMustNotCarryWholeMethodTransactional() {
        assertThat(BacktestService.class.isAnnotationPresent(Transactional.class))
                .as("BacktestService 클래스 전체에 @Transactional 이 붙으면 CPU 연산 중 커넥션을 점유한다")
                .isFalse();

        Set<String> computeMethods = Set.of(
                "runBacktest",
                "runWalkForward",
                "runMultiStrategyBacktest",
                "runBulkBacktest",
                "runBatchBacktest",
                "runMacdGridSearch"
        );

        int checked = 0;
        for (Method m : BacktestService.class.getDeclaredMethods()) {
            if (computeMethods.contains(m.getName())) {
                checked++;
                assertThat(m.isAnnotationPresent(Transactional.class))
                        .as("메서드 %s(%d params)는 CPU 연산 중 DB 커넥션을 점유하므로 @Transactional 금지",
                                m.getName(), m.getParameterCount())
                        .isFalse();
            }
        }
        assertThat(checked).as("검사 대상 CPU 연산 메서드가 6개 이상 존재해야 한다").isGreaterThanOrEqualTo(6);
    }

    @Test
    @DisplayName("runBacktest 는 전략 평가 중 트랜잭션을 열지 않고 저장 시점에만 단일 트랜잭션으로 커밋한다")
    void runBacktestOpensTransactionOnlyForPersistence() {
        AtomicInteger evalCount = new AtomicInteger();
        AtomicBoolean txActiveDuringEval = new AtomicBoolean(false);
        AtomicBoolean txActiveDuringRead = new AtomicBoolean(false);
        AtomicBoolean txActiveDuringRunSave = new AtomicBoolean(false);
        AtomicBoolean txActiveDuringMetricsSave = new AtomicBoolean(false);
        AtomicBoolean txActiveDuringTradesSave = new AtomicBoolean(false);

        StrategyRegistry.register(new Strategy() {
            @Override public String getName() { return PROBE_STRATEGY; }
            @Override public int getMinimumCandleCount() { return 20; }
            @Override public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
                evalCount.incrementAndGet();
                if (txManager.isActive() || TransactionSynchronizationManager.isActualTransactionActive()) {
                    txActiveDuringEval.set(true);
                }
                int idx = candles.size();
                if (idx == 30) return StrategySignal.buy(new BigDecimal("80"), "탐침 매수");
                if (idx == 55) return StrategySignal.sell(new BigDecimal("80"), "탐침 매도");
                return StrategySignal.hold("대기");
            }
        });

        List<CandleDataEntity> candles = buildCandles(120, Duration.ofMinutes(15));
        when(candleDataRepository.findCandles(anyString(), anyString(), any(), any())).thenAnswer(inv -> {
            if (txManager.isActive() || TransactionSynchronizationManager.isActualTransactionActive()) {
                txActiveDuringRead.set(true);
            }
            return candles;
        });
        when(backtestRunRepository.save(any(BacktestRunEntity.class))).thenAnswer(inv -> {
            txActiveDuringRunSave.set(txManager.isActive() && TransactionSynchronizationManager.isActualTransactionActive());
            BacktestRunEntity entity = inv.getArgument(0);
            entity.setId(101L);
            entity.setCreatedAt(BASE_TIME);
            return entity;
        });
        when(backtestMetricsRepository.save(any(BacktestMetricsEntity.class))).thenAnswer(inv -> {
            txActiveDuringMetricsSave.set(txManager.isActive() && TransactionSynchronizationManager.isActualTransactionActive());
            return inv.getArgument(0);
        });
        when(backtestTradeRepository.saveAll(any())).thenAnswer(inv -> {
            txActiveDuringTradesSave.set(txManager.isActive() && TransactionSynchronizationManager.isActualTransactionActive());
            return List.of();
        });

        Map<String, Object> response = backtestService.runBacktest(
                PROBE_STRATEGY, "KRW-BTC", "M15",
                LocalDate.of(2025, 1, 1), LocalDate.of(2025, 1, 5),
                new BigDecimal("10000000"), new BigDecimal("0.1"), new BigDecimal("0.05"),
                Map.of(), false, null, null
        );

        assertThat(evalCount.get()).isPositive();
        assertThat(txActiveDuringRead.get()).as("캔들 조회 중 트랜잭션이 열려 있으면 안 된다").isFalse();
        assertThat(txActiveDuringEval.get()).as("백테스트 CPU 연산 중 트랜잭션이 열려 있으면 안 된다").isFalse();
        assertThat(txActiveDuringRunSave.get()).as("backtest_run 저장은 트랜잭션 안이어야 한다").isTrue();
        assertThat(txActiveDuringMetricsSave.get()).as("backtest_metrics 저장은 트랜잭션 안이어야 한다").isTrue();
        assertThat(txActiveDuringTradesSave.get()).as("backtest_trade 저장은 트랜잭션 안이어야 한다").isTrue();
        assertThat(txManager.getBeginCount()).isEqualTo(1);
        assertThat(txManager.getCommitCount()).isEqualTo(1);
        assertThat(txManager.getRollbackCount()).isZero();
        assertThat(txManager.isActive()).isFalse();
        assertThat(response.get("id")).isEqualTo(101L);
        assertThat(response.get("status")).isEqualTo("COMPLETED");
    }

    @Test
    @DisplayName("runWalkForward 는 연산 중 트랜잭션을 열지 않고 단일 INSERT 트랜잭션으로 wfResultJson 을 저장한다")
    void runWalkForwardOpensTransactionOnlyForSingleInsert() {
        AtomicInteger evalCount = new AtomicInteger();
        AtomicBoolean txActiveDuringEval = new AtomicBoolean(false);
        AtomicBoolean txActiveDuringSave = new AtomicBoolean(false);

        StrategyRegistry.register(new Strategy() {
            @Override public String getName() { return PROBE_STRATEGY; }
            @Override public int getMinimumCandleCount() { return 20; }
            @Override public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
                evalCount.incrementAndGet();
                if (txManager.isActive() || TransactionSynchronizationManager.isActualTransactionActive()) {
                    txActiveDuringEval.set(true);
                }
                int idx = candles.size();
                if (idx % 40 == 25) return StrategySignal.buy(new BigDecimal("80"), "WF 탐침 매수");
                if (idx % 40 == 38) return StrategySignal.sell(new BigDecimal("80"), "WF 탐침 매도");
                return StrategySignal.hold("대기");
            }
        });

        List<CandleDataEntity> candles = buildCandles(400, Duration.ofMinutes(15));
        when(candleDataRepository.findCandles(anyString(), anyString(), any(), any())).thenReturn(candles);
        when(backtestRunRepository.save(any(BacktestRunEntity.class))).thenAnswer(inv -> {
            txActiveDuringSave.set(txManager.isActive() && TransactionSynchronizationManager.isActualTransactionActive());
            BacktestRunEntity entity = inv.getArgument(0);
            entity.setId(202L);
            entity.setCreatedAt(BASE_TIME);
            return entity;
        });

        Map<String, Object> response = backtestService.runWalkForward(
                PROBE_STRATEGY, "KRW-BTC", "M15",
                LocalDate.of(2025, 1, 1), LocalDate.of(2025, 1, 10),
                0.7, 2,
                new BigDecimal("10000000"), new BigDecimal("0.1"), new BigDecimal("0.05"),
                Map.of()
        );

        assertThat(evalCount.get()).isPositive();
        assertThat(txActiveDuringEval.get()).as("Walk-Forward 연산 중 트랜잭션이 열려 있으면 안 된다").isFalse();
        assertThat(txActiveDuringSave.get()).as("Walk-Forward 결과 저장은 트랜잭션 안이어야 한다").isTrue();
        assertThat(txManager.getBeginCount()).isEqualTo(1);
        assertThat(txManager.getCommitCount()).isEqualTo(1);
        assertThat(txManager.getRollbackCount()).isZero();
        assertThat(txManager.isActive()).isFalse();

        ArgumentCaptor<BacktestRunEntity> captor = ArgumentCaptor.forClass(BacktestRunEntity.class);
        verify(backtestRunRepository, times(1)).save(captor.capture());
        BacktestRunEntity saved = captor.getValue();
        assertThat(saved.getIsWalkForward()).isTrue();
        assertThat(saved.getExitRulesVersion()).isEqualTo(ExitRuleFormula.BACKTEST_RULESET_VERSION);
        assertThat(saved.getWfResultJson())
                .containsKeys("verdict", "overfittingScore", "windows", "aggregatedOutSample")
                .doesNotContainKeys("id", "createdAt");

        assertThat(response.get("id")).isEqualTo(202L);
        assertThat(response.get("createdAt")).isEqualTo(BASE_TIME.toString());
    }

    @Test
    @DisplayName("전략 연산 중 예외가 발생하면 DB 트랜잭션을 한 번도 열지 않는다")
    void exceptionDuringComputeNeverOpensTransaction() {
        StrategyRegistry.register(new Strategy() {
            @Override public String getName() { return FAIL_STRATEGY; }
            @Override public int getMinimumCandleCount() { return 20; }
            @Override public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
                throw new IllegalStateException("연산 중 시뮬레이션 예외");
            }
        });

        when(candleDataRepository.findCandles(anyString(), anyString(), any(), any()))
                .thenReturn(buildCandles(100, Duration.ofMinutes(15)));

        assertThatThrownBy(() -> backtestService.runBacktest(
                FAIL_STRATEGY, "KRW-BTC", "M15",
                LocalDate.of(2025, 1, 1), LocalDate.of(2025, 1, 5),
                new BigDecimal("10000000"), new BigDecimal("0.1"), new BigDecimal("0.05"),
                Map.of(), false, null, null
        )).isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("연산 중 시뮬레이션 예외");

        assertThat(txManager.getBeginCount()).isZero();
        assertThat(txManager.getCommitCount()).isZero();
        assertThat(txManager.getRollbackCount()).isZero();
    }

    @Test
    @DisplayName("저장 트랜잭션 내부에서 예외가 발생하면 원자적으로 롤백된다")
    void exceptionDuringPersistenceRollsBackShortTransaction() {
        StrategyRegistry.register(new Strategy() {
            @Override public String getName() { return PROBE_STRATEGY; }
            @Override public int getMinimumCandleCount() { return 20; }
            @Override public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
                return StrategySignal.hold("대기");
            }
        });

        when(candleDataRepository.findCandles(anyString(), anyString(), any(), any()))
                .thenReturn(buildCandles(80, Duration.ofMinutes(15)));
        when(backtestRunRepository.save(any(BacktestRunEntity.class))).thenAnswer(inv -> {
            BacktestRunEntity entity = inv.getArgument(0);
            entity.setId(303L);
            return entity;
        });
        when(backtestMetricsRepository.save(any(BacktestMetricsEntity.class)))
                .thenThrow(new RuntimeException("DB 저장 오류 시뮬레이션"));

        assertThatThrownBy(() -> backtestService.runBacktest(
                PROBE_STRATEGY, "KRW-BTC", "M15",
                LocalDate.of(2025, 1, 1), LocalDate.of(2025, 1, 5),
                new BigDecimal("10000000"), new BigDecimal("0.1"), new BigDecimal("0.05"),
                Map.of(), false, null, null
        )).isInstanceOf(RuntimeException.class)
                .hasMessageContaining("DB 저장 오류 시뮬레이션");

        assertThat(txManager.getBeginCount()).isEqualTo(1);
        assertThat(txManager.getCommitCount()).isZero();
        assertThat(txManager.getRollbackCount()).isEqualTo(1);
        assertThat(txManager.isActive()).isFalse();
    }

    private static List<CandleDataEntity> buildCandles(int count, Duration step) {
        List<CandleDataEntity> list = new ArrayList<>(count);
        double price = 100_000_000.0;
        for (int i = 0; i < count; i++) {
            double open = price;
            double close = price * (1.0 + (i % 7 == 0 ? 0.002 : -0.0005));
            double high = Math.max(open, close) * 1.001;
            double low = Math.min(open, close) * 0.999;
            list.add(CandleDataEntity.builder()
                    .time(BASE_TIME.plus(step.multipliedBy(i)))
                    .coinPair("KRW-BTC")
                    .timeframe("M15")
                    .open(BigDecimal.valueOf(open))
                    .high(BigDecimal.valueOf(high))
                    .low(BigDecimal.valueOf(low))
                    .close(BigDecimal.valueOf(close))
                    .volume(new BigDecimal("10.0"))
                    .build());
            price = close;
        }
        return list;
    }

    /**
     * Spring {@link AbstractPlatformTransactionManager} 기반 기록용 트랜잭션 매니저.
     * 실제 {@code TransactionTemplate}과 동일하게 {@link TransactionSynchronizationManager}를 갱신하면서
     * begin/commit/rollback 횟수와 현재 활성 상태를 기록한다.
     */
    private static final class RecordingTransactionManager extends AbstractPlatformTransactionManager {
        private final AtomicInteger beginCount = new AtomicInteger();
        private final AtomicInteger commitCount = new AtomicInteger();
        private final AtomicInteger rollbackCount = new AtomicInteger();
        private final AtomicBoolean active = new AtomicBoolean(false);

        @Override
        protected Object doGetTransaction() throws TransactionException {
            return new Object();
        }

        @Override
        protected void doBegin(Object transaction, TransactionDefinition definition) throws TransactionException {
            beginCount.incrementAndGet();
            active.set(true);
        }

        @Override
        protected void doCommit(DefaultTransactionStatus status) throws TransactionException {
            commitCount.incrementAndGet();
            active.set(false);
        }

        @Override
        protected void doRollback(DefaultTransactionStatus status) throws TransactionException {
            rollbackCount.incrementAndGet();
            active.set(false);
        }

        int getBeginCount() { return beginCount.get(); }
        int getCommitCount() { return commitCount.get(); }
        int getRollbackCount() { return rollbackCount.get(); }
        boolean isActive() { return active.get(); }
    }
}
