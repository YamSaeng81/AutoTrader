package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.paper.VirtualBalanceEntity;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.core.backtest.BacktestConfig;
import com.cryptoautotrader.core.backtest.BacktestEngine;
import com.cryptoautotrader.core.backtest.BacktestResult;
import com.cryptoautotrader.core.risk.EntryFilterGate;
import com.cryptoautotrader.core.risk.EntryFilterProfile;
import com.cryptoautotrader.core.risk.ExitRuleChecker;
import com.cryptoautotrader.core.risk.ExitRuleConfig;
import com.cryptoautotrader.core.risk.SignalExitGate;
import com.cryptoautotrader.core.risk.VolTargetProfile;
import com.cryptoautotrader.core.risk.VolTargetSizing;
import com.cryptoautotrader.strategy.Candle;
import com.cryptoautotrader.strategy.Strategy;
import com.cryptoautotrader.strategy.StrategySignal;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.CALLS_REAL_METHODS;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.mockito.Mockito.withSettings;

/**
 * FD12 — 4엔진(Backtest · Paper · Live · Dynamic) 공통 핵심 의사결정·사이징·청산 규칙의
 * 실제 행위(Behavior) 동등성 검증.
 *
 * <p>기존 {@link EngineParityTest}가 소스 연결을 고정한다면, 본 테스트는 동일 입력에서
 * 진입 필터 경계 시각(1분 59초 vs 2분 01초), 역변동성 스케일링, 신호 청산 게이트, 손절/익절/트레일링
 * 판정이 결정론적으로 동일하게 동작함을 행위로 고정한다.</p>
 */
@DisplayName("FD12 — 4엔진 공통 규칙 행위 동등성 검증")
class EngineBehaviorParityTest {

    private static List<Candle> buildHourlyCandles(Instant lastBarStart, int count, double startPrice, double stepPct) {
        List<Candle> out = new ArrayList<>(count);
        double price = startPrice;
        for (int i = 0; i < count; i++) {
            Instant barTime = lastBarStart.minus(count - 1 - i, ChronoUnit.HOURS);
            double open = price;
            double close = price * (1.0 + stepPct);
            BigDecimal o = BigDecimal.valueOf(open).setScale(2, RoundingMode.HALF_UP);
            BigDecimal c = BigDecimal.valueOf(close).setScale(2, RoundingMode.HALF_UP);
            out.add(Candle.builder()
                    .time(barTime)
                    .open(o)
                    .high(o.max(c).add(BigDecimal.TEN))
                    .low(o.min(c).subtract(BigDecimal.TEN))
                    .close(c)
                    .volume(new BigDecimal("100"))
                    .build());
            price = close;
        }
        return out;
    }

    @Test
    @DisplayName("EntryFilterGate F1 최신성 경계: 마감 후 1분 59초는 통과, 2분 01초는 1시간 지연 판정 불가로 fail-closed 차단한다")
    void entryFilterF1FreshnessBoundaryAtTwoMinutes() {
        // 마지막 닫힌 BTC H1 봉 = 10:00Z (11:00Z 마감) → 다음 봉(11:00Z)은 12:00Z 마감
        Instant lastClosedStart = Instant.parse("2026-12-16T10:00:00Z");
        List<Candle> bullBtc = buildHourlyCandles(lastClosedStart, 480, 100_000_000.0, 0.0005);
        List<Candle> coinCandles = buildHourlyCandles(lastClosedStart, 60, 1_000_000.0, 0.002);
        EntryFilterProfile f1f2 = EntryFilterProfile.fromMap(Map.of(
                EntryFilterProfile.KEY_BLOCK_BTC_BEAR_MACRO, true,
                EntryFilterProfile.KEY_MIN_COIN_RET_24H_PCT, 3.0
        ));
        assertThat(f1f2).isNotNull();

        // 12:01:59Z (마감 후 1분 59초 — 2분 유예 안): latestClosedStart = 10:00Z → 허용
        Instant withinGrace = Instant.parse("2026-12-16T12:01:59Z");
        EntryFilterGate.Result passRes = EntryFilterGate.check(f1f2, coinCandles, bullBtc, withinGrace);
        assertThat(passRes.allowed()).as("1분 59초 유예 내 통과").isTrue();

        // 12:02:01Z (마감 후 2분 01초 — 2분 유예 초과): latestClosedStart = 11:00Z > 10:00Z → fail-closed 차단
        Instant afterGrace = Instant.parse("2026-12-16T12:02:01Z");
        EntryFilterGate.Result blockRes = EntryFilterGate.check(f1f2, coinCandles, bullBtc, afterGrace);
        assertThat(blockRes.allowed()).as("2분 01초 지연 시 차단").isFalse();
        assertThat(blockRes.reason()).contains("ENTRY_FILTER_F1").contains("지연");
    }

    @Test
    @DisplayName("VolTargetSizing.scale: 동일 H1 169봉 입력에 대해 목표 변동성 축소·하한(minScale)·워밍업 부족(1.0)이 일관 동작한다")
    void volTargetSizingDeterministicScalingAndWarmup() {
        Instant lastBar = Instant.parse("2026-12-16T10:00:00Z");
        // 교대 ±2% 변동 캔들 (일간 실현변동성 ≈ 2% * sqrt(24) ≈ 9.8%) → target 2.5% 시 scale ≈ 0.255 → minScale 0.30 클램프
        List<Candle> highVol = new ArrayList<>(170);
        double price = 10_000_000.0;
        for (int i = 0; i < 170; i++) {
            double next = price * (i % 2 == 0 ? 1.02 : 0.98);
            BigDecimal o = BigDecimal.valueOf(price).setScale(2, RoundingMode.HALF_UP);
            BigDecimal c = BigDecimal.valueOf(next).setScale(2, RoundingMode.HALF_UP);
            highVol.add(Candle.builder()
                    .time(lastBar.minus(169 - i, ChronoUnit.HOURS))
                    .open(o).high(o.max(c)).low(o.min(c)).close(c).volume(BigDecimal.TEN).build());
            price = next;
        }
        VolTargetProfile vt = VolTargetProfile.fromMap(Map.of(
                VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, 2.5,
                VolTargetProfile.KEY_MIN_SCALE, 0.30
        ));
        assertThat(vt).isNotNull();

        BigDecimal clamped = VolTargetSizing.scale(vt, highVol);
        assertThat(clamped).isEqualByComparingTo("0.3000");

        // 워밍업 부족(168봉 < 169봉) 시 1.0 폴백
        BigDecimal warmupFallback = VolTargetSizing.scale(vt, highVol.subList(0, 168));
        assertThat(warmupFallback).isEqualByComparingTo("1");

        // LIVE/PAPER 최소주문 미달 생략 계약: 가용 10,000 × 비율 0.8 × VT 0.30 = 2,400 < 5,000
        BigDecimal livePaperInvest = new BigDecimal("10000")
                .multiply(new BigDecimal("0.8"))
                .multiply(clamped)
                .setScale(2, RoundingMode.DOWN);
        assertThat(livePaperInvest).isLessThan(BigDecimal.valueOf(5000));
    }

    @Test
    @DisplayName("SignalExitGate와 ExitRuleChecker: 4엔진 공용 손절·익절·본전 차단·손실 탈출 경계가 동일하게 판정된다")
    void signalExitGateAndExitRuleCheckerBoundaries() {
        // 최소 보유시간(60분) 미달 차단
        SignalExitGate.Decision tooEarly = SignalExitGate.decide(30L, new BigDecimal("2.0"), 60L,
                new BigDecimal("0.30"), new BigDecimal("-0.30"));
        assertThat(tooEarly.allowed()).isFalse();

        // 본전 구간(-0.30% ~ +0.30%) 차단
        SignalExitGate.Decision breakeven = SignalExitGate.decide(120L, new BigDecimal("0.10"), 60L,
                new BigDecimal("0.30"), new BigDecimal("-0.30"));
        assertThat(breakeven.allowed()).isFalse();
        assertThat(breakeven.reason()).contains("본전 청산 차단");

        // 손실 탈출(-0.31% <= -0.30%) 허용
        SignalExitGate.Decision lossEscape = SignalExitGate.decide(120L, new BigDecimal("-0.31"), 60L,
                new BigDecimal("0.30"), new BigDecimal("-0.30"));
        assertThat(lossEscape.allowed()).isTrue();

        // ExitRuleChecker: 5% 손절선(stopLossPct=5.0) · 2배 익절선 산출 및 가격 청산 경계 판정
        ExitRuleChecker checker = new ExitRuleChecker(ExitRuleConfig.builder()
                .stopLossPct(new BigDecimal("5.0"))
                .takeProfitMultiplier(new BigDecimal("2.0"))
                .build());
        BigDecimal entry = new BigDecimal("100000");
        ExitRuleChecker.StopLevels levels = checker.calculateStopLevels(entry, null);
        assertThat(levels.getStopLossPrice()).isEqualByComparingTo("95000");
        assertThat(levels.getTakeProfitPrice()).isEqualByComparingTo("110000");
        assertThat(checker.checkPriceExit(new BigDecimal("94999"), levels.getStopLossPrice(), levels.getTakeProfitPrice()).getType())
                .isEqualTo(ExitRuleChecker.ExitType.STOP_LOSS);
        assertThat(checker.checkPriceExit(new BigDecimal("95001"), levels.getStopLossPrice(), levels.getTakeProfitPrice()).isShouldExit())
                .isFalse();
        assertThat(checker.checkPriceExit(new BigDecimal("110001"), levels.getStopLossPrice(), levels.getTakeProfitPrice()).getType())
                .isEqualTo(ExitRuleChecker.ExitType.TAKE_PROFIT);
    }

    @Test
    @DisplayName("실제 BacktestEngine 실행: F1 BTC 약세장 차단(거래 0건) vs 상승장 허용 및 VolTarget ON 시 매수 수량 축소 일치")
    void backtestEngineAppliesEntryFilterAndVolTargetEndToEnd() {
        Instant lastBar = Instant.parse("2026-12-16T10:00:00Z");
        // 500봉: BTC 상승장 vs BTC 지속 하락장
        List<Candle> coinCandles = buildHourlyCandles(lastBar, 500, 1_000_000.0, 0.002);
        List<Candle> bullBtc = buildHourlyCandles(lastBar, 500, 100_000_000.0, 0.001);
        List<Candle> bearBtc = buildHourlyCandles(lastBar, 500, 100_000_000.0, -0.001);

        // 485번째 봉에서만 BUY 1회 발생시키는 결정론적 테스트 전략
        Strategy onceBuyStrategy = new Strategy() {
            @Override
            public String getName() {
                return "PARITY_ONCE_BUY";
            }

            @Override
            public int getMinimumCandleCount() {
                return 200;
            }

            @Override
            public StrategySignal evaluate(List<Candle> candles, Map<String, Object> params) {
                if (candles.size() == 486) {
                    return StrategySignal.buy(new BigDecimal("0.9"), "테스트 매수");
                }
                return StrategySignal.hold("대기");
            }
        };

        EntryFilterProfile f1Only = new EntryFilterProfile(true, null, null);
        BacktestEngine engine = new BacktestEngine();

        // 1) F1 BTC 약세장 vs 동일 코인 캔들 BTC 상승장 대조군 → 약세장 0건 차단이 F1 귀속임을 증명
        BacktestConfig bearCfg = BacktestConfig.builder()
                .coinPair("KRW-ETH").timeframe("H1").strategyName("PARITY_ONCE_BUY")
                .initialCapital(new BigDecimal("1000000"))
                .slippagePct(BigDecimal.ZERO).feePct(BigDecimal.ZERO)
                .entryFilterProfile(f1Only)
                .entryFilterBtcH1Candles(bearBtc)
                .build();
        BacktestConfig bullControlCfg = BacktestConfig.builder()
                .coinPair("KRW-ETH").timeframe("H1").strategyName("PARITY_ONCE_BUY")
                .initialCapital(new BigDecimal("1000000"))
                .slippagePct(BigDecimal.ZERO).feePct(BigDecimal.ZERO)
                .entryFilterProfile(f1Only)
                .entryFilterBtcH1Candles(bullBtc)
                .build();
        BacktestResult bearResult = engine.run(bearCfg, coinCandles, onceBuyStrategy);
        BacktestResult bullControlResult = engine.run(bullControlCfg, coinCandles, onceBuyStrategy);
        assertThat(bearResult.getTrades()).as("F1 약세장 실제 백테스트 차단").isEmpty();
        assertThat(bullControlResult.getTrades()).as("동일 코인 캔들·BTC 상승장 대조군은 F1 통과 후 진입 체결").isNotEmpty();

        // 2) F1 BTC 상승장 → 실제 BacktestEngine 매수 1건 체결 (VT OFF vs VT ON 수량 비교)
        List<Candle> highVolCoin = new ArrayList<>(500);
        double p = 1_000_000.0;
        for (int i = 0; i < 500; i++) {
            double next = p * (i % 2 == 0 ? 1.03 : 0.972);
            BigDecimal o = BigDecimal.valueOf(p).setScale(2, RoundingMode.HALF_UP);
            BigDecimal c = BigDecimal.valueOf(next).setScale(2, RoundingMode.HALF_UP);
            highVolCoin.add(Candle.builder()
                    .time(lastBar.minus(499 - i, ChronoUnit.HOURS))
                    .open(o).high(o.max(c)).low(o.min(c)).close(c).volume(new BigDecimal("100")).build());
            p = next;
        }

        BacktestConfig vtOffCfg = BacktestConfig.builder()
                .coinPair("KRW-ETH").timeframe("H1").strategyName("PARITY_ONCE_BUY")
                .initialCapital(new BigDecimal("1000000"))
                .slippagePct(BigDecimal.ZERO).feePct(BigDecimal.ZERO)
                .entryFilterProfile(f1Only)
                .entryFilterBtcH1Candles(bullBtc)
                .build();
        BacktestConfig vtOnCfg = BacktestConfig.builder()
                .coinPair("KRW-ETH").timeframe("H1").strategyName("PARITY_ONCE_BUY")
                .initialCapital(new BigDecimal("1000000"))
                .slippagePct(BigDecimal.ZERO).feePct(BigDecimal.ZERO)
                .entryFilterProfile(f1Only)
                .entryFilterBtcH1Candles(bullBtc)
                .volTargetProfile(new VolTargetProfile(new BigDecimal("2.0"), new BigDecimal("0.30")))
                .build();

        BacktestResult offRes = engine.run(vtOffCfg, highVolCoin, onceBuyStrategy);
        BacktestResult onRes = engine.run(vtOnCfg, highVolCoin, onceBuyStrategy);
        assertThat(offRes.getTrades()).isNotEmpty();
        assertThat(onRes.getTrades()).isNotEmpty();

        BigDecimal offQty = offRes.getTrades().get(0).getQuantity();
        BigDecimal onQty = onRes.getTrades().get(0).getQuantity();
        assertThat(onQty).as("고변동성 VT ON 매수 수량은 VT OFF 대비 확실히 축소되어야 한다").isLessThan(offQty);
    }

    @Test
    @DisplayName("실제 LiveTradingService.executeSessionBuy ↔ PaperTradingService.executeBuy: 동일 고변동성 VolTarget 축소로 5,000원 미달 시 양쪽 모두 매수 차단한다")
    void liveAndPaperServicesBothRejectVolTargetBelowMinimumOrder() {
        Instant lastBar = Instant.parse("2026-12-16T10:00:00Z");
        List<Candle> highVol = new ArrayList<>(170);
        double price = 10_000_000.0;
        for (int i = 0; i < 170; i++) {
            double next = price * (i % 2 == 0 ? 1.02 : 0.98);
            BigDecimal o = BigDecimal.valueOf(price).setScale(2, RoundingMode.HALF_UP);
            BigDecimal c = BigDecimal.valueOf(next).setScale(2, RoundingMode.HALF_UP);
            highVol.add(Candle.builder()
                    .time(lastBar.minus(169 - i, ChronoUnit.HOURS))
                    .open(o).high(o.max(c)).low(o.min(c)).close(c).volume(BigDecimal.TEN).build());
            price = next;
        }
        Map<String, Object> vtParams = Map.of(
                VolTargetProfile.KEY_TARGET_DAILY_VOL_PCT, 2.5,
                VolTargetProfile.KEY_MIN_SCALE, 0.30
        );
        StrategySignal buySignal = StrategySignal.buy(new BigDecimal("0.8"), "VT 최소주문 패리티 검증");
        BigDecimal entryPrice = new BigDecimal("10000000");

        // LIVE 실제 executeSessionBuy 호출 (가용 10,000 × 0.80 × VT 0.30 = 2,400 < 5,000 → 차단)
        OrderRepository orderRepo = mock(OrderRepository.class);
        when(orderRepo.existsBySessionIdAndCoinPairAndSideAndStateIn(anyLong(), anyString(), anyString(), anyList()))
                .thenReturn(false);
        RiskManagementService riskSvc = mock(RiskManagementService.class);
        when(riskSvc.costBasisEntryBlock(any(LiveTradingSessionEntity.class))).thenReturn(null);
        when(riskSvc.getExitRuleChecker()).thenReturn(new ExitRuleChecker(ExitRuleConfig.defaults()));
        EntryPauseService pauseSvc = mock(EntryPauseService.class);
        when(pauseSvc.preCheckBlockReason()).thenReturn(null);

        LiveTradingService liveService = mock(LiveTradingService.class, withSettings().defaultAnswer(CALLS_REAL_METHODS));
        ReflectionTestUtils.setField(liveService, "orderRepository", orderRepo);
        ReflectionTestUtils.setField(liveService, "riskManagementService", riskSvc);
        ReflectionTestUtils.setField(liveService, "entryPauseService", pauseSvc);
        ReflectionTestUtils.setField(liveService, "exchangeOutageEntryHold", new ExchangeOutageEntryHold());

        LiveTradingSessionEntity liveSession = LiveTradingSessionEntity.builder()
                .id(9001L)
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .availableKrw(new BigDecimal("10000"))
                .investRatio(new BigDecimal("0.80"))
                .strategyParams(vtParams)
                .build();

        String liveBlockReason = ReflectionTestUtils.invokeMethod(
                liveService, "executeSessionBuy",
                liveSession, "KRW-BTC", entryPrice, "test", buySignal, "TREND", highVol, null
        );
        assertThat(liveBlockReason)
                .as("LIVE는 VolTarget 축소 후 2,400원 < 5,000원이므로 최소주문 미달로 차단해야 한다")
                .contains("최소 주문 5,000 미달");

        // PAPER 실제 executeBuy 호출 (동일 가용 10,000 × 0.80 × VT 0.30 = 2,400 < 5,000 → false 차단)
        PaperTradingService paperService = mock(PaperTradingService.class, withSettings().defaultAnswer(CALLS_REAL_METHODS));
        ReflectionTestUtils.setField(paperService, "riskManagementService", riskSvc);

        VirtualBalanceEntity paperSession = VirtualBalanceEntity.builder()
                .id(9002L)
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .availableKrw(new BigDecimal("10000"))
                .investRatio(new BigDecimal("0.80"))
                .strategyParams(vtParams)
                .build();

        Boolean paperExecuted = ReflectionTestUtils.invokeMethod(
                paperService, "executeBuy",
                9002L, "KRW-BTC", entryPrice, paperSession, buySignal, highVol, "TREND", null
        );
        assertThat(paperExecuted)
                .as("PAPER도 동일 VolTarget 축소 2,400원 < 5,000원에서 LIVE와 동일하게 매수 거절(false)해야 한다")
                .isFalse();
    }
}
