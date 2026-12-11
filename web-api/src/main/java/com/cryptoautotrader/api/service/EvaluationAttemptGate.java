package com.cryptoautotrader.api.service;

import jakarta.annotation.PreDestroy;
import java.time.Instant;
import java.util.concurrent.*;
import java.util.function.Function;
import java.util.function.Supplier;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

/** Bounded strategy-only admission. Slow or failed DB work never grants evaluation. */
@Service @Slf4j
public final class EvaluationAttemptGate implements AutoCloseable {
    public enum Decision {
        LEGACY, CLAIMED, ALREADY_EVALUATED, BEFORE_ACTIVATION, UNCONFIRMED;
        public boolean permits() { return this == LEGACY || this == CLAIMED; }
    }
    private final Function<EvaluationAttemptLedger.Key,Boolean> claim;
    private final boolean enabled;
    private final Instant activateAfter;
    private final long waitMillis;
    private final ThreadPoolExecutor workers;

    @Autowired
    public EvaluationAttemptGate(EvaluationAttemptLedger ledger,
            @Value("${trading.evaluation-attempt.enabled:false}") boolean enabled,
            @Value("${trading.evaluation-attempt.activate-after:}") String activateAfter) {
        this(ledger::tryClaim, enabled, activateAfter, 500);
    }

    EvaluationAttemptGate(Function<EvaluationAttemptLedger.Key,Boolean> claim,
                          boolean enabled, String activateAfter, long waitMillis) {
        this.claim=claim;this.enabled=enabled;this.waitMillis=waitMillis;
        if (waitMillis < 1 || waitMillis > 1000) throw new IllegalArgumentException("Invalid evaluation budget");
        this.activateAfter=enabled ? Instant.parse(activateAfter) : null;
        workers=new ThreadPoolExecutor(2,2,0,TimeUnit.MILLISECONDS,new ArrayBlockingQueue<>(2),r->{
            Thread t=new Thread(r,"evaluation-attempt-db");t.setDaemon(true);return t;
        },new ThreadPoolExecutor.AbortPolicy());
        log.info("Evaluation attempt guard: enabled={} activateAfter={} waitBudgetMillis={}",enabled,this.activateAfter,waitMillis);
    }

    public String fingerprintRule() {
        return enabled ? "DURABLE_MONOTONIC_V1:AFTER="+activateAfter : null;
    }

    public Decision decide(Supplier<EvaluationAttemptLedger.Key> keySource) {
        if (!enabled) return Decision.LEGACY;
        long deadline=System.nanoTime()+TimeUnit.MILLISECONDS.toNanos(waitMillis);
        Future<Decision> future;
        try {
            future=workers.submit(()->{
                if (System.nanoTime() >= deadline) return Decision.UNCONFIRMED;
                var key=keySource.get();
                Instant closeAt=key.closedCandleTime().plusSeconds(com.cryptoautotrader.api.util.TimeframeUtils.toMinutes(key.timeframe())*60);
                if (!closeAt.isAfter(activateAfter)) return Decision.BEFORE_ACTIVATION;
                if (System.nanoTime() >= deadline) return Decision.UNCONFIRMED;
                Boolean verdict=claim.apply(key);
                return verdict == null ? Decision.UNCONFIRMED : verdict ? Decision.CLAIMED : Decision.ALREADY_EVALUATED;
            });
        } catch (RejectedExecutionException ex) {
            log.warn("Evaluation attempt unconfirmed: WORKERS_BUSY");return Decision.UNCONFIRMED;
        }
        try { return future.get(Math.max(0,deadline-System.nanoTime()),TimeUnit.NANOSECONDS); }
        catch (InterruptedException ex) {
            future.cancel(true);workers.remove((Runnable)future);Thread.currentThread().interrupt();
            log.warn("Evaluation attempt unconfirmed: CALLER_INTERRUPTED");return Decision.UNCONFIRMED;
        } catch (TimeoutException ex) {
            future.cancel(true);workers.remove((Runnable)future);
            log.warn("Evaluation attempt unconfirmed: WAIT_BUDGET_EXCEEDED");return Decision.UNCONFIRMED;
        } catch (ExecutionException ex) {
            // Never print SQL, driver errors, owner values or callback exception text.
            log.warn("Evaluation attempt unconfirmed: CLAIM_FAILED");return Decision.UNCONFIRMED;
        }
    }

    @Override @PreDestroy public void close() { workers.shutdownNow(); }
}
