package com.cryptoautotrader.api.service;

import static org.assertj.core.api.Assertions.*;
import java.time.Instant;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

class EvaluationAttemptGateTest {
    static final String FROM="2026-12-07T00:00:00Z";
    EvaluationAttemptLedger.Key key() {
        return new EvaluationAttemptLedger.Key(EvaluationAttemptLedger.Engine.DYNAMIC,
                EvaluationAttemptLedger.Mode.REAL,94,Instant.parse("2026-12-02T03:42:47.594155Z"),
                "123456abcdef","KRW-BTC","H1",Instant.parse(FROM));
    }
    @Test void disabledNeverBuildsKeyOrTouchesDb() {
        try(var gate=new EvaluationAttemptGate(k->{throw new AssertionError();},false,"",50)) {
            assertThat(gate.decide(()->{throw new AssertionError();})).isEqualTo(EvaluationAttemptGate.Decision.LEGACY);
            assertThat(gate.fingerprintRule()).isNull();
        }
    }
    @Test void enabledRequiresExplicitActivation() {
        assertThatThrownBy(()->new EvaluationAttemptGate(k->true,true,"",50)).isInstanceOf(RuntimeException.class);
        assertThatThrownBy(()->new EvaluationAttemptGate(k->true,true,"not-a-time",50)).isInstanceOf(RuntimeException.class);
    }
    @Test void activationBoundarySkipsEarlierBarsWithoutClaiming() {
        AtomicInteger claims=new AtomicInteger();
        try(var gate=new EvaluationAttemptGate(k->{claims.incrementAndGet();return true;},true,"2026-12-07T01:00:00Z",100)) {
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.BEFORE_ACTIVATION);
            assertThat(claims.get()).isZero();
        }
    }
    @Test void firstActivationBarCanBeClaimed() {
        try(var gate=new EvaluationAttemptGate(k->true,true,FROM,100)) {
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.CLAIMED);
            assertThat(gate.fingerprintRule()).contains("DURABLE_MONOTONIC_V1",FROM);
        }
    }
    @Test void duplicateAndDbFailureNeverPermit() {
        try(var gate=new EvaluationAttemptGate(k->false,true,FROM,100)) {
            assertThat(gate.decide(this::key).permits()).isFalse();
        }
        try(var gate=new EvaluationAttemptGate(k->{throw new IllegalStateException("private SQL");},true,FROM,100)) {
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
        }
    }
    @Test void malformedKeySourceNeverPermits() {
        try(var gate=new EvaluationAttemptGate(k->true,true,FROM,100)) {
            assertThat(gate.decide(()->{throw new IllegalArgumentException();})).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
        }
    }
    @Test void slowConnectionDoesNotWaitForDatabaseTimeout() throws Exception {
        CountDownLatch entered=new CountDownLatch(1),release=new CountDownLatch(1);
        try(var gate=new EvaluationAttemptGate(k->{
            entered.countDown();
            boolean done=false;while(!done)try{release.await();done=true;}catch(InterruptedException ignored){}
            return true;
        },true,FROM,40)) {
            long start=System.nanoTime();
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
            assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)).isLessThan(1000);
            assertThat(entered.await(1,TimeUnit.SECONDS)).isTrue();
        } finally {release.countDown();}
    }
    @Test void saturatedWorkersRejectWithoutQueuing() throws Exception {
        CountDownLatch release=new CountDownLatch(1);
        try(var gate=new EvaluationAttemptGate(k->{
            boolean done=false;while(!done)try{release.await();done=true;}catch(InterruptedException ignored){}
            return true;
        },true,FROM,30)) {
            assertThat(gate.decide(this::key).permits()).isFalse();
            assertThat(gate.decide(this::key).permits()).isFalse();
            long start=System.nanoTime();
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
            assertThat(TimeUnit.NANOSECONDS.toMillis(System.nanoTime()-start)).isLessThan(1000);
        } finally {release.countDown();}
    }
    @Test void nullResultIsUnconfirmedRatherThanAnInventedDuplicate() {
        try(var gate=new EvaluationAttemptGate(k->null,true,FROM,100)) {
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.UNCONFIRMED);
        }
    }
    @Test void firstNewCloseAfterStopDoesNotWaitAnAdditionalPeriod() {
        try(var gate=new EvaluationAttemptGate(k->true,true,"2026-12-07T00:30:12.123456Z",100)) {
            // The 00:00-open H1 bar closes at 01:00, after the 00:30 stop cutoff.
            assertThat(gate.decide(this::key)).isEqualTo(EvaluationAttemptGate.Decision.CLAIMED);
        }
    }
}
