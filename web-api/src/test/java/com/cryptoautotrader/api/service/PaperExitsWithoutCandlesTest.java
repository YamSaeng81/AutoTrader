package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.MarketDataCacheRepository;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * Phase 0 Wave 1 — 모의투자 캔들 판정 불가(결측·지연) 회차의 보유 포지션 안전 청산 검증.
 */
class PaperExitsWithoutCandlesTest {

    private VirtualBalanceRepository balanceRepo;
    private PaperPositionRepository positionRepo;
    private PaperOrderRepository orderRepo;
    private MarketDataCacheRepository marketDataCacheRepo;
    private RiskManagementService riskManagementService;
    private PaperTradingService service;
    private MarkPriceBook markPriceBook;

    @BeforeEach
    void setUp() {
        balanceRepo = mock(VirtualBalanceRepository.class);
        positionRepo = mock(PaperPositionRepository.class);
        orderRepo = mock(PaperOrderRepository.class);
        marketDataCacheRepo = mock(MarketDataCacheRepository.class);
        riskManagementService = mock(RiskManagementService.class);
        when(riskManagementService.getExitRuleChecker())
                .thenReturn(new ExitRuleChecker(ExitRuleConfig.defaults()));
        when(marketDataCacheRepo.findCandles(any(), any(), any(), any())).thenReturn(List.of());

        service = new PaperTradingService(
                balanceRepo,
                positionRepo,
                orderRepo,
                marketDataCacheRepo,
                mock(TelegramNotificationService.class),
                mock(OptimisticRetry.class),
                mock(RulesetRegistry.class),
                mock(StrategyLogRepository.class),
                riskManagementService,
                mock(StrategyEnablementGate.class));

        markPriceBook = new MarkPriceBook();
        ReflectionTestUtils.setField(service, "markPriceBook", markPriceBook);
    }

    @Test
    @DisplayName("캔들 판정 불가 회차에서도 실시간 시세가 익절가에 도달하면 TAKE_PROFIT으로 청산된다")
    void closesOnTakeProfitUsingFreshMarkPrice() {
        VirtualBalanceEntity session = session(24);
        PaperPositionEntity pos = openPosition(1L, "1000", "950", "1080", Instant.now().minus(2, ChronoUnit.HOURS));
        when(positionRepo.findBySessionIdAndCoinPairAndStatus(1L, "KRW-BTC", "OPEN")).thenReturn(Optional.of(pos));

        Instant now = Instant.now();
        markPriceBook.observe("KRW-BTC", new BigDecimal("1085"), now, now, MarkPriceBook.RECORDED);

        boolean exited = service.exitsWithoutCandles(session, "KRW-BTC");

        assertThat(exited).isTrue();
        assertThat(pos.getStatus()).isEqualTo("CLOSED");
        assertThat(pos.getExitReason()).isEqualTo(ExitReason.TAKE_PROFIT);
    }

    @Test
    @DisplayName("캔들 판정 불가 + 실시간 시세 없음 상태에서도 보유 시간이 maxHoldHours 이상이면 TIME_STOP으로 청산된다")
    void closesOnTimeStopWithoutFreshMarkPrice() {
        VirtualBalanceEntity session = session(24);
        PaperPositionEntity pos = openPosition(2L, "1000", "950", "1080", Instant.now().minus(25, ChronoUnit.HOURS));
        when(positionRepo.findBySessionIdAndCoinPairAndStatus(1L, "KRW-BTC", "OPEN")).thenReturn(Optional.of(pos));

        boolean exited = service.exitsWithoutCandles(session, "KRW-BTC");

        assertThat(exited).isTrue();
        assertThat(pos.getStatus()).isEqualTo("CLOSED");
        assertThat(pos.getExitReason()).isEqualTo(ExitReason.TIME_STOP);
    }

    @Test
    @DisplayName("캔들 판정 불가 회차에서도 실시간 시세가 손절가 이하면 STOP_LOSS로 청산된다")
    void closesOnStopLossUsingFreshMarkPrice() {
        VirtualBalanceEntity session = session(24);
        PaperPositionEntity pos = openPosition(3L, "1000", "950", "1080", Instant.now().minus(2, ChronoUnit.HOURS));
        when(positionRepo.findBySessionIdAndCoinPairAndStatus(1L, "KRW-BTC", "OPEN")).thenReturn(Optional.of(pos));

        Instant now = Instant.now();
        markPriceBook.observe("KRW-BTC", new BigDecimal("945"), now, now, MarkPriceBook.RECORDED);

        boolean exited = service.exitsWithoutCandles(session, "KRW-BTC");

        assertThat(exited).isTrue();
        assertThat(pos.getStatus()).isEqualTo("CLOSED");
        assertThat(pos.getExitReason()).isEqualTo(ExitReason.STOP_LOSS);
    }

    private VirtualBalanceEntity session(int maxHoldHours) {
        VirtualBalanceEntity s = VirtualBalanceEntity.builder()
                .id(1L)
                .totalKrw(new BigDecimal("100000"))
                .availableKrw(new BigDecimal("50000"))
                .initialCapital(new BigDecimal("100000"))
                .realizedPnl(BigDecimal.ZERO)
                .totalFee(BigDecimal.ZERO)
                .strategyName("TEST")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .maxHoldHours(maxHoldHours)
                .status("RUNNING")
                .build();
        return s;
    }

    private PaperPositionEntity openPosition(Long posId, String avgPrice, String sl, String tp, Instant openedAt) {
        return PaperPositionEntity.builder()
                .id(posId)
                .sessionId(1L)
                .coinPair("KRW-BTC")
                .side("BUY")
                .entryPrice(new BigDecimal(avgPrice))
                .avgPrice(new BigDecimal(avgPrice))
                .size(new BigDecimal("10"))
                .positionFee(BigDecimal.ZERO)
                .stopLossPrice(new BigDecimal(sl))
                .takeProfitPrice(new BigDecimal(tp))
                .status("OPEN")
                .openedAt(openedAt)
                .build();
    }
}
