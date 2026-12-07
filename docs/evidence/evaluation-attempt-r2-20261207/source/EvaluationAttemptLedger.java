package com.cryptoautotrader.api.service;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

/** Durable at-most-once strategy attempt. Does not submit or recover orders. */
@Service
public final class EvaluationAttemptLedger {
    public enum Engine { LIVE, DYNAMIC, PAPER }
    public enum Mode { REAL, PAPER }

    /** DB precision is microseconds; JVM boot identity deliberately is not a key. */
    public record Key(Engine engine, Mode mode, long sessionId, Instant runStartedAt,
                      String rulesetHash, String coinPair, String timeframe, Instant closedCandleTime) {
        public Key {
            Objects.requireNonNull(engine, "engine");
            Objects.requireNonNull(mode, "mode");
            Objects.requireNonNull(runStartedAt, "runStartedAt");
            Objects.requireNonNull(closedCandleTime, "closedCandleTime");
            if (sessionId <= 0 || (engine == Engine.PAPER && mode != Mode.PAPER)
                    || (engine == Engine.LIVE && mode != Mode.REAL))
                throw new IllegalArgumentException("Invalid evaluation owner");
            if (rulesetHash == null || !rulesetHash.matches("[a-f0-9]{12}"))
                throw new IllegalArgumentException("Invalid ruleset fingerprint");
            if (coinPair == null || !coinPair.matches("[A-Z0-9]{2,10}-[A-Z0-9]{1,20}"))
                throw new IllegalArgumentException("Invalid evaluation market");
            if (timeframe == null || !timeframe.matches("[A-Z][A-Z0-9]{0,9}"))
                throw new IllegalArgumentException("Invalid evaluation timeframe");
            runStartedAt = runStartedAt.truncatedTo(ChronoUnit.MICROS);
            closedCandleTime = closedCandleTime.truncatedTo(ChronoUnit.MICROS);
        }
    }

    private final JdbcTemplate jdbc;
    private final TransactionTemplate independent;

    public EvaluationAttemptLedger(JdbcTemplate jdbc, PlatformTransactionManager transactionManager) {
        this.jdbc = jdbc;
        independent = new TransactionTemplate(transactionManager);
        independent.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        independent.setTimeout(5);
    }

    /**
     * True only for the committed winner. A rollback or a crash in the caller does
     * not restore the attempt. Database errors propagate; never become permission.
     * No session/order FK: the inner transaction must not wait on caller-owned rows.
     */
    public boolean tryClaim(Key key) {
        Objects.requireNonNull(key, "key");
        Integer count = independent.execute(status -> {
            verifyOwner(key);
            return jdbc.update("""
            INSERT INTO evaluation_attempt
              (engine, trading_mode, session_id, run_started_at, ruleset_hash,
               coin_pair, timeframe, closed_candle_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
            """, key.engine().name(), key.mode().name(), key.sessionId(),
                Timestamp.from(key.runStartedAt()), key.rulesetHash(), key.coinPair(),
                key.timeframe(), Timestamp.from(key.closedCandleTime()));
        });
        if (count == null || (count != 0 && count != 1))
            throw new IllegalStateException("Evaluation claim outcome unconfirmed");
        return count == 1;
    }

    /** Read committed owner facts without locking caller-owned session rows. */
    private void verifyOwner(Key key) {
        String query = switch (key.engine()) {
            case DYNAMIC -> "SELECT trading_mode, started_at, status FROM dynamic_session WHERE id = ?";
            case LIVE -> "SELECT 'REAL' AS trading_mode, started_at, status FROM live_trading_session WHERE id = ?";
            case PAPER -> "SELECT 'PAPER' AS trading_mode, started_at, status FROM paper_trading.virtual_balance WHERE id = ?";
        };
        var owners = jdbc.query(query, (rs, n) -> {
            Timestamp started = rs.getTimestamp("started_at");
            return key.mode().name().equals(rs.getString("trading_mode"))
                    && "RUNNING".equals(rs.getString("status")) && started != null
                    && key.runStartedAt().equals(started.toInstant().truncatedTo(ChronoUnit.MICROS));
        }, key.sessionId());
        if (owners.size() != 1 || !owners.get(0))
            throw new IllegalStateException("Evaluation owner or execution unconfirmed");
    }
}
