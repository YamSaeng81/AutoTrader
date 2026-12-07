package com.cryptoautotrader.api.service;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import com.cryptoautotrader.api.entity.*;
import com.cryptoautotrader.api.entity.paper.*;
import com.cryptoautotrader.api.repository.*;
import com.cryptoautotrader.api.repository.paper.*;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.cryptoautotrader.exchange.upbit.*;
import com.cryptoautotrader.exchange.upbit.dto.OrderResponse;
import com.cryptoautotrader.strategy.*;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.test.util.AopTestUtils;
import org.springframework.test.util.ReflectionTestUtils;

class EvaluationAttemptProtectionTest extends IntegrationTestBase {
    @Autowired LiveTradingService live;
    @Autowired DynamicTradingService dynamic;
    @Autowired PaperTradingService paper;
    @Autowired LiveTradingSessionRepository liveRepo;
    @Autowired DynamicSessionRepository dynamicRepo;
    @Autowired PositionRepository positions;
    @Autowired OrderRepository orders;
    @Autowired VirtualBalanceRepository balances;
    @Autowired PaperPositionRepository paperPositions;
    @Autowired PaperOrderRepository paperOrders;
    @Autowired MarketDataCacheRepository cache;
    @Autowired StrategyLogRepository logs;
    @MockBean UpbitOrderClient orderClient;
    @MockBean UpbitRestClient rest;
    @MockBean UpbitWebSocketClient ws;
    @MockBean MarketDataSyncService market;
    @MockBean TelegramNotificationService telegram;
    @MockBean PortfolioSyncService portfolioSync;
    static final String STRATEGY="EVAL_GATE_PROTECTION";
    final AtomicInteger attempts=new AtomicInteger();
    final List<Runnable> cleanup=new ArrayList<>();
    final List<Object[]> oldGates=new ArrayList<>();
    EvaluationAttemptGate broken;
    static BigDecimal d(String s){return new BigDecimal(s);}
    static List<Candle> candles(BigDecimal price) {
        List<Candle> out=new ArrayList<>();
        Instant end=Instant.now().truncatedTo(ChronoUnit.HOURS).minus(1,ChronoUnit.HOURS);
        for(int i=299;i>=0;i--)out.add(Candle.builder().time(end.minus(i,ChronoUnit.HOURS))
            .open(price).high(price.add(BigDecimal.ONE)).low(price.subtract(BigDecimal.ONE)).close(price).volume(d("1000")).build());
        return out;
    }
    @BeforeEach void setup() {
        StrategyRegistry.register(new Strategy(){
            public String getName(){return STRATEGY;}
            public int getMinimumCandleCount(){return 10;}
            public StrategySignal evaluate(List<Candle> c,Map<String,Object> p){throw new AssertionError("DB failure must skip strategy");}
        });
        broken=new EvaluationAttemptGate(k->{attempts.incrementAndGet();throw new IllegalStateException("simulated DB failure");},true,"2020-01-01T00:00:00Z",1000);
        for(Object bean:List.of(live,dynamic,paper)) {
            Object target=AopTestUtils.getUltimateTargetObject(bean);
            oldGates.add(new Object[]{target,ReflectionTestUtils.getField(target,"evaluationAttemptGate")});
            ReflectionTestUtils.setField(target,"evaluationAttemptGate",broken);
        }
        when(orderClient.createOrder(anyString(),anyString(),any(),any(),anyString(),anyString())).thenAnswer(inv->{
            OrderResponse r=new OrderResponse();r.setUuid("eval-"+UUID.randomUUID());r.setSide("ask");r.setOrdType("market");r.setState("wait");r.setMarket(inv.getArgument(0));
            return new UpbitOrderClient.ExchangeResult(r,"{}");
        });
    }
    @AfterEach void finish() {
        for(Object[] pair:oldGates)ReflectionTestUtils.setField(pair[0],"evaluationAttemptGate",pair[1]);
        broken.close();Collections.reverse(cleanup);for(Runnable r:cleanup)r.run();
    }
    void cached(String coin,BigDecimal price) {
        for(Candle c:candles(price))cache.save(MarketDataCacheEntity.builder().coinPair(coin).timeframe("H1").time(c.getTime())
            .open(c.getOpen()).high(c.getHigh()).low(c.getLow()).close(c.getClose()).volume(c.getVolume()).build());
        cleanup.add(()->cache.findAll().stream().filter(c->coin.equals(c.getCoinPair())).forEach(cache::delete));
    }
    PositionEntity position(String kind,Long id,String coin) {
        return positions.saveAndFlush(PositionEntity.builder().sessionKind(kind).sessionId(id).coinPair(coin)
            .side("BUY").entryPrice(d("300")).avgPrice(d("300")).size(d("9.8")).investedKrw(d("2941.47"))
            .entryAllocationKrw(d("3000")).stopLossPrice(d("290")).takeProfitPrice(d("500"))
            .status("OPEN").openedAt(Instant.now().minusSeconds(600)).build());
    }
    void cleanupReal(String kind,Long id,Runnable sessionDelete) {
        cleanup.add(()->{
            orders.findBySessionKindAndSessionIdOrderByCreatedAtDesc(kind,id).forEach(orders::delete);
            positions.findBySessionKindAndSessionId(kind,id).forEach(positions::delete);
            logs.findAll().stream().filter(l->kind.equals(l.getSessionType())&&id.equals(l.getSessionId())).forEach(logs::delete);
            sessionDelete.run();
        });
    }
    @Test void liveDbFailureStillReachesStopLoss() {
        String coin="KRW-EVALL";cached(coin,d("280"));
        var s=liveRepo.saveAndFlush(LiveTradingSessionEntity.builder().sessionType("REAL").strategyType(STRATEGY).coinPair(coin).timeframe("H1")
            .initialCapital(d("10000")).availableKrw(d("7058.53")).totalAssetKrw(d("10000")).mddPeakCapital(d("10000"))
            .stopLossPct(d("5")).maxHoldHours(0).status("RUNNING").startedAt(Instant.now()).build());
        cleanupReal("LIVE",s.getId(),()->liveRepo.deleteById(s.getId()));
        var p=position("LIVE",s.getId(),coin);
        Object target=AopTestUtils.getUltimateTargetObject(live);
        ReflectionTestUtils.invokeMethod(target,"evaluateAndExecuteSession",s);
        assertThat(attempts.get()).isEqualTo(1);
        var ended=positions.findById(p.getId()).orElseThrow();
        assertThat(ended.getStatus()).isEqualTo("CLOSING");assertThat(ended.getExitReason()).isEqualTo(ExitReason.STOP_LOSS);
        assertThat(orders.findBySessionKindAndSessionIdOrderByCreatedAtDesc("LIVE",s.getId())).anyMatch(o->"SELL".equals(o.getSide()));
    }
    @Test void dynamicProtectionPrecedesTheDbGate() {
        String coin="KRW-EVALD";
        var s=dynamicRepo.saveAndFlush(DynamicSessionEntity.builder().strategyType(STRATEGY).timeframe("H1").initialCapital(d("10000"))
            .availableKrw(d("7058.53")).totalAssetKrw(d("10000")).investRatio(d("0.3")).stopLossPct(d("5"))
            .maxHoldHours(0).status("RUNNING").scanState("POSITION_MONITORING").tradingMode("REAL").currentCoinPair(coin)
            .maxCandidateSize(30).targetWatchSize(10).minAtrPct(d("0.5")).maxSpreadPct(d("0.1")).watchlistRefreshMin(60).startedAt(Instant.now()).build());
        Long sid=s.getId();cleanupReal("DYNAMIC",sid,()->dynamicRepo.deleteById(sid));
        var p=position("DYNAMIC",s.getId(),coin);s.setCurrentPositionId(p.getId());s=dynamicRepo.saveAndFlush(s);
        when(market.fetchWithCache(anyString(),anyString(),anyInt())).thenReturn(candles(d("300")));
        dynamic.processMonitoringTick(s);assertThat(attempts.get()).isEqualTo(1);
        when(market.fetchWithCache(anyString(),anyString(),anyInt())).thenReturn(candles(d("280")));
        dynamic.processMonitoringTick(dynamicRepo.findById(s.getId()).orElseThrow());
        assertThat(attempts.get()).isEqualTo(1);
        assertThat(positions.findById(p.getId()).orElseThrow().getExitReason()).isEqualTo(ExitReason.STOP_LOSS);
    }
    @Test void paperDbFailureStillClosesAtStopLoss() {
        String coin="KRW-EVALP";cached(coin,d("280"));
        var s=balances.saveAndFlush(VirtualBalanceEntity.builder().strategyName(STRATEGY).coinPair(coin).timeframe("H1")
            .totalKrw(d("10000")).availableKrw(d("7058.53")).initialCapital(d("10000"))
            .investRatio(d("0.3")).stopLossPct(d("5")).maxHoldHours(0).status("RUNNING").startedAt(Instant.now()).build());
        cleanup.add(()->{paperOrders.findAll().stream().filter(o->s.getId().equals(o.getSessionId())).forEach(paperOrders::delete);
            paperPositions.findAll().stream().filter(p->s.getId().equals(p.getSessionId())).forEach(paperPositions::delete);balances.deleteById(s.getId());});
        var p=paperPositions.saveAndFlush(PaperPositionEntity.builder().sessionId(s.getId()).coinPair(coin).side("BUY")
            .entryPrice(d("300")).avgPrice(d("300")).size(d("9.8")).stopLossPrice(d("290")).takeProfitPrice(d("500"))
            .positionFee(BigDecimal.ZERO).status("OPEN").openedAt(Instant.now().minusSeconds(600)).build());
        Object target=AopTestUtils.getUltimateTargetObject(paper);
        ReflectionTestUtils.invokeMethod(target,"runSessionStrategy",s);
        assertThat(attempts.get()).isEqualTo(1);
        var ended=paperPositions.findById(p.getId()).orElseThrow();
        assertThat(ended.getStatus()).isEqualTo("CLOSED");assertThat(ended.getExitReason()).isEqualTo(ExitReason.STOP_LOSS);
    }
}
