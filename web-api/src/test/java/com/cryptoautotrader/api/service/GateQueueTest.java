package com.cryptoautotrader.api.service;

import static org.assertj.core.api.Assertions.*;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

class GateQueueTest {
    EvaluationAttemptLedger.Key key() {
        return new EvaluationAttemptLedger.Key(EvaluationAttemptLedger.Engine.DYNAMIC,
                EvaluationAttemptLedger.Mode.REAL,94,Instant.parse("2026-12-02T03:42:47Z"),
                "123456abcdef","KRW-BTC","H1",Instant.parse("2026-12-07T00:00:00Z"));
    }
    @Test void threeHealthyConcurrentClaimsFitTheSharedBudget() throws Exception {
        CyclicBarrier start=new CyclicBarrier(3);
        ExecutorService callers=Executors.newFixedThreadPool(3);
        try(var gate=new EvaluationAttemptGate(k->{
            try { Thread.sleep(200); } catch(InterruptedException ex) { throw new IllegalStateException(ex); }
            return true;
        },true,"2026-12-07T00:00:00Z",500)) {
            List<Future<EvaluationAttemptGate.Decision>> results=new ArrayList<>();
            for(int i=0;i<3;i++) results.add(callers.submit(()->{start.await();return gate.decide(this::key);}));
            for(var result:results) assertThat(result.get(3,TimeUnit.SECONDS)).isEqualTo(EvaluationAttemptGate.Decision.CLAIMED);
        } finally { callers.shutdownNow(); }
    }
    @Test void cancelledQueuedWorkNeverBuildsAKeyOrCallsTheLedger() throws Exception {
        CountDownLatch release=new CountDownLatch(1);
        AtomicInteger claims=new AtomicInteger(),keys=new AtomicInteger();
        try(var gate=new EvaluationAttemptGate(k->{
            claims.incrementAndGet();
            boolean done=false;while(!done)try { release.await();done=true; } catch(InterruptedException ignored) {}
            return true;
        },true,"2026-12-07T00:00:00Z",40)) {
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
            for(int i=0;i<4;i++) {
                long began=System.nanoTime();
                assertThat(gate.decide(()->{keys.incrementAndGet();return key();})).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
                assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-began)).isLessThan(500);
            }
            release.countDown();
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.CLAIMED);
            assertThat(keys.get()).isZero();
            assertThat(claims.get()).isEqualTo(3);
        } finally { release.countDown(); }
    }
}
