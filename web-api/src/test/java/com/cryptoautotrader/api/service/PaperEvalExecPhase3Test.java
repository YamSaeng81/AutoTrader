package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExitReason;
import com.cryptoautotrader.api.entity.paper.PaperOrderEntity;
import com.cryptoautotrader.api.entity.paper.PaperPositionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.StrategyLogRepository;
import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import com.cryptoautotrader.api.util.TradingConstants;
import com.cryptoautotrader.core.regime.MarketRegime;
import com.cryptoautotrader.core.selector.BlackSwanGuard;
import com.cryptoautotrader.core.selector.BtcMarketGuard;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.StrategySignal;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

/** PaperTradingService Phase 3 — 평가 게이트 체인·체결/기록 컴포넌트 단위 시험 (원문 문자열·수식 동등). */
@DisplayName("Paper Phase 3 — PaperEvaluationGates / PaperExecutionEngine")
class PaperEvalExecPhase3Test {

    private static final Map<String, Object> ALIGNED = Map.of(PaperExecutionMode.KEY, PaperExecutionMode.LIVE_ALIGNED);

    private PaperEvaluationGates gates;
    private PaperExecutionEngine engine;
    private VirtualBalanceRepository balanceRepo;
    private PaperPositionRepository positionRepo;
    private PaperOrderRepository orderRepo;
    private RulesetRegistry rulesetRegistry;

    @BeforeEach
    void setUp() {
        balanceRepo = mock(VirtualBalanceRepository.class);
        positionRepo = mock(PaperPositionRepository.class);
        orderRepo = mock(PaperOrderRepository.class);
        rulesetRegistry = mock(RulesetRegistry.class);
        when(rulesetRegistry.hashFor(any(VirtualBalanceEntity.class))).thenReturn("hash");
        when(positionRepo.save(any())).thenAnswer(inv -> {
            PaperPositionEntity p = inv.getArgument(0);
            if (p.getId() == null) p.setId(77L);
            return p;
        });
        gates = new PaperEvaluationGates(rulesetRegistry, mock(StrategyLogRepository.class), mock(RiskManagementService.class));
        engine = new PaperExecutionEngine(balanceRepo, positionRepo, orderRepo, mock(TelegramNotificationService.class),
                rulesetRegistry, mock(StrategyLogRepository.class), mock(RiskManagementService.class));
    }

    // ── 보조 ─────────────────────────────────────────────

    private static List<Candle> flat(int n, double close, double lastClose) {
        List<Candle> out = new ArrayList<>();
        Instant t0 = Instant.parse("2026-01-01T00:00:00Z");
        for (int i = 0; i < n; i++) {
            double c = i == n - 1 ? lastClose : close + (i % 2 == 0 ? 0.5 : -0.5);
            out.add(new Candle(t0.plus(i * 4L, ChronoUnit.HOURS), bd(c), bd(c + 1), bd(c - 1), bd(c), bd(1000)));
        }
        return out;
    }

    private static BigDecimal bd(double v) {
        return BigDecimal.valueOf(v);
    }

    private static VirtualBalanceEntity session(String strategy, Map<String, Object> params) {
        VirtualBalanceEntity s = VirtualBalanceEntity.builder()
                .totalKrw(new BigDecimal("1000000.00")).availableKrw(new BigDecimal("1000000.00"))
                .initialCapital(new BigDecimal("1000000.00")).totalFee(BigDecimal.ZERO).realizedPnl(BigDecimal.ZERO)
                .strategyName(strategy).coinPair("KRW-ETH").timeframe("H1").status("RUNNING")
                .investRatio(new BigDecimal("0.5")).stopLossPct(new BigDecimal("5.0"))
                .strategyParams(params == null ? null : new HashMap<>(params)).build();
        s.setId(1L);
        return s;
    }

    private PaperEvaluationGates.EntryGateOutcome gate(VirtualBalanceEntity s, boolean aligned, boolean h4, List<Candle> c,
                                                       MarketRegime regime, BlackSwanGuard.Result bs, BtcMarketGuard.Result btc) {
        return gates.applyEntryGates(s, "KRW-ETH", aligned, h4, c, regime, bs, btc,
                StrategySignal.buy(new BigDecimal("80"), "raw buy"), Instant.now(), t -> List.of());
    }

    // ── 진입 게이트 ───────────────────────────────────────

    @Test
    @DisplayName("① EMA200 — 종가 EMA200 이하면 원문 사유로 HOLD, ema200Pass=false")
    void ema200Blocks() {
        var out = gate(session("EMA_CROSS", null), false, false, flat(210, 100, 50), null,
                BlackSwanGuard.Result.none(), BtcMarketGuard.Result.none());
        assertThat(out.signal().getAction()).isEqualTo(StrategySignal.Action.HOLD);
        assertThat(out.signal().getReason()).isEqualTo("EMA200 레짐 필터 — 현재가 EMA200 이하");
        assertThat(out.ema200Pass()).isFalse();
    }

    @Test
    @DisplayName("② RANGE — 추세 추종 전략 RANGE 레짐 차단 원문")
    void rangeBlocks() {
        var out = gate(session("EMA_CROSS", null), false, false, flat(20, 100, 100), MarketRegime.RANGE,
                BlackSwanGuard.Result.none(), BtcMarketGuard.Result.none());
        assertThat(out.signal().getReason()).isEqualTo("RANGE 레짐 — 추세 추종 전략 횡보장 신규 진입 차단");
        assertThat(out.ema200Pass()).isTrue();
    }

    @Test
    @DisplayName("③ BLACK_SWAN — 발동 사유 접두 원문")
    void blackSwanBlocks() {
        var out = gate(session("EMA_CROSS", null), false, false, flat(20, 100, 100), null,
                BlackSwanGuard.Result.triggered("급락 x"), BtcMarketGuard.Result.none());
        assertThat(out.signal().getReason()).isEqualTo("BLACK_SWAN_GUARD 발동 — 급락 x");
    }

    @Test
    @DisplayName("④ BTC_MARKET_GUARD — aligned 판정 불가 차단, 기존 PAPER 는 판정 불가 통과·발동만 차단")
    void btcGuard() {
        var unknown = BtcMarketGuard.Result.unknown("BTC 봉 없음");
        assertThat(gate(session("EMA_CROSS", ALIGNED), true, false, flat(20, 100, 100), null,
                BlackSwanGuard.Result.none(), unknown).signal().getReason())
                .isEqualTo("BTC_MARKET_GUARD 판정 불가 — BTC 봉 없음");
        assertThat(gate(session("EMA_CROSS", ALIGNED), true, false, flat(20, 100, 100), null,
                BlackSwanGuard.Result.none(), BtcMarketGuard.Result.triggered("BTC -5%")).signal().getReason())
                .isEqualTo("BTC_MARKET_GUARD 발동 — BTC -5%");
        assertThat(gate(session("EMA_CROSS", null), false, false, flat(20, 100, 100), null,
                BlackSwanGuard.Result.none(), unknown).signal().getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(gate(session("EMA_CROSS", null), false, false, flat(20, 100, 100), null,
                BlackSwanGuard.Result.none(), BtcMarketGuard.Result.triggered("BTC -5%")).signal().getReason())
                .isEqualTo("BTC_MARKET_GUARD 발동 — BTC -5%");
    }

    @Test
    @DisplayName("⑤ ENTRY_FILTER_GATE — F1 BTC 봉 부족 사유를 그대로 HOLD 로")
    void entryFilterBlocks() {
        var s = session("EMA_CROSS", Map.of("entryFilter.blockBtcBearMacro", true));
        var out = gate(s, false, false, flat(20, 100, 100), null, BlackSwanGuard.Result.none(), BtcMarketGuard.Result.none());
        assertThat(out.signal().getReason()).isEqualTo("ENTRY_FILTER_F1 판정 불가 — BTC H1 닫힌 봉 부족 (0/480)");
    }

    @Test
    @DisplayName("h4Trend — 5단계 전부 우회, BUY 유지·ema200Pass=true")
    void h4TrendBypassesAll() {
        var s = session("EMA_CROSS", Map.of("entryFilter.blockBtcBearMacro", true));
        var out = gate(s, true, true, flat(210, 100, 50), MarketRegime.RANGE,
                BlackSwanGuard.Result.triggered("x"), BtcMarketGuard.Result.unknown("y"));
        assertThat(out.signal().getAction()).isEqualTo(StrategySignal.Action.BUY);
        assertThat(out.ema200Pass()).isTrue();
    }

    // ── 전략 SELL ─────────────────────────────────────────

    private static PaperPositionEntity pos(String avg, Instant openedAt) {
        return PaperPositionEntity.builder().sessionId(1L).coinPair("KRW-ETH").side("BUY")
                .entryPrice(new BigDecimal(avg)).avgPrice(new BigDecimal(avg)).size(new BigDecimal("10"))
                .investedKrw(new BigDecimal("1005")).status("OPEN").openedAt(openedAt).build();
    }

    @Test
    @DisplayName("SELL — h4Trend 는 본전·최소보유 무시하고 즉시 청산 사유")
    void sellH4Immediate() {
        var d = gates.evaluateSellSignal(session("H4_TREND_EXPANSION", null), pos("100", Instant.now()),
                new BigDecimal("100.05"), StrategySignal.sell(new BigDecimal("50"), "LL24"), false, true, true, Instant.now());
        assertThat(d.shouldClose()).isTrue();
        assertThat(d.closeReason()).isEqualTo("전략 신호: H4_TREND_EXPANSION -- LL24 (pnl=0.050%)");
    }

    @Test
    @DisplayName("SELL — aligned 전략 SELL 비활성화 원문 차단")
    void sellAlignedDisabled() {
        var d = gates.evaluateSellSignal(session("EMA_CROSS", ALIGNED), pos("100", Instant.now().minus(10, ChronoUnit.DAYS)),
                new BigDecimal("102"), StrategySignal.sell(new BigDecimal("50"), "x"), true, false, false, Instant.now());
        assertThat(d.shouldClose()).isFalse();
        assertThat(d.blockedReason()).isEqualTo("전략 SELL 청산 비활성화 (pnl=2.000%) — TP/SL/TIME_STOP 만 사용");
    }

    @Test
    @DisplayName("SELL — 기존 PAPER 본전 차단, 손실 탈출은 허용")
    void sellBreakevenAndLossEscape() {
        var s = session("EMA_CROSS", null);
        Instant opened = Instant.now().minus(10, ChronoUnit.DAYS);
        var blocked = gates.evaluateSellSignal(s, pos("100", opened), new BigDecimal("100.1"),
                StrategySignal.sell(new BigDecimal("50"), "x"), false, false, true, Instant.now());
        assertThat(blocked.shouldClose()).isFalse();
        assertThat(blocked.blockedReason()).startsWith("본전 청산 차단: pnl=0.1");
        var escape = gates.evaluateSellSignal(s, pos("100", opened), new BigDecimal("98"),
                StrategySignal.sell(new BigDecimal("50"), "x"), false, false, true, Instant.now());
        assertThat(escape.shouldClose()).isTrue();
        assertThat(escape.closeReason()).isEqualTo("전략 신호: EMA_CROSS -- x (pnl=-2.000%)");
    }

    // ── 체결 ─────────────────────────────────────────────

    @Test
    @DisplayName("executeBuy — 최소 주문 5,000원 미만이면 아무것도 쓰지 않고 false")
    void buyMinOrder() {
        var s = session("EMA_CROSS", null);
        s.setAvailableKrw(new BigDecimal("9000"));   // × 0.5 = 4,500
        boolean ok = engine.executeBuy(1L, "KRW-ETH", new BigDecimal("100"), s,
                StrategySignal.buy(new BigDecimal("80"), "b"), null, null, null, null, null, Runnable::run);
        assertThat(ok).isFalse();
        verifyNoInteractions(orderRepo, balanceRepo);
        verify(positionRepo, never()).save(any());
    }

    @Test
    @DisplayName("executeBuy — 슬리피지·수수료, aligned avgPrice=체결가 / 기존 PAPER avgPrice=수수료 포함")
    void buyAvgPriceAlignedVsLegacy() {
        BigDecimal price = new BigDecimal("310").multiply(new BigDecimal("1.001")).setScale(8, RoundingMode.HALF_UP);
        BigDecimal invest = new BigDecimal("500000.00");
        BigDecimal fee = invest.multiply(TradingConstants.FEE_RATE);
        BigDecimal qty = invest.subtract(fee).divide(price, 8, RoundingMode.DOWN);
        for (boolean aligned : new boolean[]{false, true}) {
            reset(positionRepo, orderRepo);
            when(positionRepo.save(any())).thenAnswer(inv -> inv.getArgument(0));
            var s = session("EMA_CROSS", aligned ? ALIGNED : null);
            List<Runnable> afterCommit = new ArrayList<>();
            assertThat(engine.executeBuy(1L, "KRW-ETH", new BigDecimal("310"), s,
                    StrategySignal.buy(new BigDecimal("80"), "b"), null, "TREND", null, null, null, afterCommit::add)).isTrue();
            var cap = ArgumentCaptor.forClass(PaperPositionEntity.class);
            verify(positionRepo).save(cap.capture());
            PaperPositionEntity p = cap.getValue();
            assertThat(p.getEntryPrice()).isEqualTo(price);
            assertThat(p.getSize()).isEqualTo(qty);
            assertThat(p.getInvestedKrw()).isEqualByComparingTo(invest);
            assertThat(p.getAvgPrice()).isEqualTo(aligned ? price : invest.divide(qty, 8, RoundingMode.HALF_UP));
            assertThat(s.getAvailableKrw()).isEqualByComparingTo("500000.00");
            assertThat(afterCommit).hasSize(aligned ? 1 : 0);
            var ocap = ArgumentCaptor.forClass(PaperOrderEntity.class);
            verify(orderRepo).save(ocap.capture());
            assertThat(ocap.getValue().getExchangeOrderId()).startsWith("PAPER-");
        }
    }

    @Test
    @DisplayName("executeBuy — 쓰기 직전 만료면 AlignedEntryExpired, 아무것도 쓰지 않는다")
    void buyExpired() {
        var s = session("EMA_CROSS", ALIGNED);
        EntryClock clock = new EntryClock();
        Instant now = Instant.parse("2026-12-28T00:00:00Z");
        clock.setForTest(Clock.fixed(now, ZoneOffset.UTC));
        assertThatThrownBy(() -> engine.executeBuy(1L, "KRW-ETH", new BigDecimal("310"), s,
                StrategySignal.buy(new BigDecimal("80"), "b"), null, null, now.minusSeconds(1), clock, null, Runnable::run))
                .isInstanceOf(PaperTradingService.AlignedEntryExpired.class)
                .hasMessageContaining("모의 매수 없음");
        verify(positionRepo, never()).save(any());
        verifyNoInteractions(orderRepo);
    }

    @Test
    @DisplayName("executeBuy — H4_TREND 변동성 비중, SL/TP null, posRepoOverride 사용")
    void buyH4Trend() {
        PaperPositionRepository override = mock(PaperPositionRepository.class);
        when(override.save(any())).thenAnswer(inv -> inv.getArgument(0));
        var s = session("H4_TREND_EXPANSION", null);
        List<Candle> c = flat(200, 100, 100);
        assertThat(engine.executeBuy(1L, "KRW-ETH", new BigDecimal("100"), s,
                StrategySignal.buy(new BigDecimal("80"), "b"), c, null, null, null, override, Runnable::run)).isTrue();
        var cap = ArgumentCaptor.forClass(PaperPositionEntity.class);
        verify(override).save(cap.capture());
        verify(positionRepo, never()).save(any());
        assertThat(cap.getValue().getStopLossPrice()).isNull();
        assertThat(cap.getValue().getTakeProfitPrice()).isNull();
        var ind = com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy.calculateLatestIndicators(c).orElseThrow();
        BigDecimal ratio = BigDecimal.valueOf(com.cryptoautotrader.strategy.h4trend.H4TrendExpansionStrategy
                .computeTargetWeight(100.0, ind.atr24()));
        assertThat(cap.getValue().getInvestedKrw())
                .isEqualByComparingTo(new BigDecimal("1000000.00").multiply(ratio).setScale(2, RoundingMode.DOWN));
    }

    @Test
    @DisplayName("closePosition — aligned 원가 investedKrw, 기존 PAPER 원가 size×avgPrice")
    void closeCostBasis() {
        for (boolean aligned : new boolean[]{false, true}) {
            var s = session("EMA_CROSS", aligned ? ALIGNED : null);
            PaperPositionEntity p = pos("100", Instant.now());
            p.setId(5L);
            engine.closePosition(p, new BigDecimal("110"), s, "r", ExitReason.STRATEGY_SIGNAL, null, Runnable::run);
            BigDecimal sell = new BigDecimal("110").multiply(new BigDecimal("0.999")).setScale(8, RoundingMode.HALF_DOWN);
            BigDecimal proceeds = new BigDecimal("10").multiply(sell);
            BigDecimal net = proceeds.subtract(proceeds.multiply(TradingConstants.FEE_RATE));
            BigDecimal cost = aligned ? new BigDecimal("1005") : new BigDecimal("1000");
            assertThat(p.getRealizedPnl()).isEqualByComparingTo(net.subtract(cost));
            assertThat(p.getStatus()).isEqualTo("CLOSED");
            assertThat(p.getExitReason()).isEqualTo(ExitReason.STRATEGY_SIGNAL);
            assertThat(s.getTotalKrw()).isEqualByComparingTo(s.getAvailableKrw());
        }
        var ocap = ArgumentCaptor.forClass(PaperOrderEntity.class);
        verify(orderRepo, times(2)).save(ocap.capture());
        assertThat(ocap.getValue().getExchangeOrderId()).isEqualTo("PAPER-SELL-5");
    }
}
