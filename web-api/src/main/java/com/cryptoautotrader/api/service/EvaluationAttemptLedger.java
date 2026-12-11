package com.cryptoautotrader.api.service;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Objects;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Autowired;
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
            if (timeframe == null || !java.util.Set.of("M1","M5","M15","M30","H1","H4","D1").contains(timeframe))
                throw new IllegalArgumentException("Invalid evaluation timeframe");
            long period = switch (timeframe) {
                case "M1" -> 60; case "M5" -> 300; case "M15" -> 900;
                case "M30" -> 1800; case "H1" -> 3600; case "H4" -> 14400;
                case "D1" -> 86400; default -> throw new IllegalArgumentException("Invalid timeframe");
            };
            if (closedCandleTime.getNano() != 0 || Math.floorMod(closedCandleTime.getEpochSecond(),period) != 0)
                throw new IllegalArgumentException("Candle open time is not on its UTC boundary");
            runStartedAt = runStartedAt.truncatedTo(ChronoUnit.MICROS);
            closedCandleTime = closedCandleTime.truncatedTo(ChronoUnit.MICROS);
        }
    }

    private final JdbcTemplate jdbc;
    private final TransactionTemplate independent;
    private final EntryClock judgmentClock;

    public EvaluationAttemptLedger(JdbcTemplate jdbc, PlatformTransactionManager transactionManager) {
        this(jdbc,transactionManager,new EntryClock());
    }

    @Autowired
    public EvaluationAttemptLedger(JdbcTemplate jdbc, PlatformTransactionManager transactionManager, EntryClock judgmentClock) {
        this.jdbc = jdbc;
        this.judgmentClock = Objects.requireNonNull(judgmentClock,"judgmentClock");
        independent = new TransactionTemplate(transactionManager);
        independent.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        independent.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        independent.setTimeout(5);
    }

    /**
     * True only for the committed winner. A rollback or a crash in the caller does
     * not restore the attempt. Database errors propagate; never become permission.
     * No session/order FK: the inner transaction must not wait on caller-owned rows.
     */
    public boolean tryClaim(Key key) {
        Objects.requireNonNull(key, "key");
        requireClosed(key);
        Integer count = independent.execute(status -> {
            verifyOwner(key);
            jdbc.update("""
                INSERT INTO evaluation_cursor
                  (engine,session_id,run_started_at,coin_pair,timeframe,last_closed_candle_time)
                VALUES (?,?,?,?,?,NULL) ON CONFLICT DO NOTHING
                """,key.engine().name(),key.sessionId(),Timestamp.from(key.runStartedAt()),key.coinPair(),key.timeframe());
            Timestamp last = jdbc.queryForObject("""
                SELECT last_closed_candle_time FROM evaluation_cursor
                WHERE engine=? AND session_id=? AND run_started_at=? AND coin_pair=? AND timeframe=? FOR UPDATE
                """,Timestamp.class,key.engine().name(),key.sessionId(),Timestamp.from(key.runStartedAt()),key.coinPair(),key.timeframe());
            requireClosed(key); // Clock may have moved while acquiring a connection/cursor lock.
            if (last != null && !key.closedCandleTime().isAfter(last.toInstant())) return 0;
            int inserted = jdbc.update("""
            INSERT INTO evaluation_attempt
              (engine, trading_mode, session_id, run_started_at, ruleset_hash,
               coin_pair, timeframe, closed_candle_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
            """, key.engine().name(), key.mode().name(), key.sessionId(),
                Timestamp.from(key.runStartedAt()), key.rulesetHash(), key.coinPair(),
                key.timeframe(), Timestamp.from(key.closedCandleTime()));
            if (inserted != 1) throw new IllegalStateException("Evaluation cursor/history inconsistent");
            int advanced = jdbc.update("""
                UPDATE evaluation_cursor SET last_closed_candle_time=?
                WHERE engine=? AND session_id=? AND run_started_at=? AND coin_pair=? AND timeframe=?
                """,Timestamp.from(key.closedCandleTime()),key.engine().name(),key.sessionId(),
                Timestamp.from(key.runStartedAt()),key.coinPair(),key.timeframe());
            if (advanced != 1) throw new IllegalStateException("Evaluation cursor advance unconfirmed");
            return 1;
        });
        if (count == null || (count != 0 && count != 1))
            throw new IllegalStateException("Evaluation claim outcome unconfirmed");
        return count == 1;
    }

    private void requireClosed(Key key) {
        Instant now=Objects.requireNonNull(judgmentClock.now(),"judgment time");
        Instant closesAt=key.closedCandleTime().plusSeconds(com.cryptoautotrader.api.util.TimeframeUtils.toMinutes(key.timeframe())*60);
        if (closesAt.isAfter(now))
            throw new IllegalArgumentException("Evaluation candle is not closed at judgment time");
    }

    /** Read committed owner facts without locking caller-owned session rows. */
    private void verifyOwner(Key key) {
        String query = switch (key.engine()) {
            case DYNAMIC -> "SELECT trading_mode, started_at, status FROM dynamic_session WHERE id = ?";
            case LIVE -> "SELECT session_type AS trading_mode, started_at, status FROM live_trading_session WHERE id = ?";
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
