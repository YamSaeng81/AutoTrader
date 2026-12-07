package com.cryptoautotrader.api.service;

import static org.assertj.core.api.Assertions.*;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.*;
import org.h2.jdbcx.JdbcDataSource;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

class EvaluationAttemptLedgerTest {
    JdbcTemplate jdbc;
    DataSourceTransactionManager tm;
    EvaluationAttemptLedger ledger;
    EntryClock testClock;
    final Instant start=Instant.parse("2026-12-02T03:42:47.594155Z");
    final Instant candle=Instant.parse("2026-12-07T00:00:00Z");
    EvaluationAttemptLedger.Key key() {
        return new EvaluationAttemptLedger.Key(EvaluationAttemptLedger.Engine.DYNAMIC,
            EvaluationAttemptLedger.Mode.REAL,94,start,"123456abcdef","KRW-BTC","H1",candle);
    }
    @BeforeEach void setup() throws Exception {
        JdbcDataSource ds=new JdbcDataSource();
        ds.setURL("jdbc:h2:mem:attempt"+UUID.randomUUID()+";MODE=PostgreSQL;DB_CLOSE_DELAY=-1;LOCK_TIMEOUT=2000");
        jdbc=new JdbcTemplate(ds);tm=new DataSourceTransactionManager(ds);
        jdbc.execute("CREATE TABLE dynamic_session(id BIGINT PRIMARY KEY, trading_mode VARCHAR(10), started_at TIMESTAMP WITH TIME ZONE, status VARCHAR(30))");
        jdbc.update("INSERT INTO dynamic_session VALUES (94,'REAL',?,'RUNNING')",java.sql.Timestamp.from(start));
        try(var in=getClass().getResourceAsStream("/db/migration/V97__evaluation_attempt.sql")) {
            jdbc.execute(new String(in.readAllBytes(),StandardCharsets.UTF_8));
        }
        testClock=new EntryClock();testClock.setForTest(java.time.Clock.fixed(candle.plusSeconds(7200),java.time.ZoneOffset.UTC));
        ledger=new EvaluationAttemptLedger(jdbc,tm,testClock);
    }
    @Test void repeatedAndRecreatedServiceCannotReclaim() {
        assertThat(ledger.tryClaim(key())).isTrue();
        assertThat(ledger.tryClaim(key())).isFalse();
        assertThat(new EvaluationAttemptLedger(jdbc,tm,testClock).tryClaim(key())).isFalse();
    }
    @Test void callerRollbackDoesNotRestoreClaim() {
        TransactionTemplate outer=new TransactionTemplate(tm);
        outer.executeWithoutResult(tx->{assertThat(ledger.tryClaim(key())).isTrue();tx.setRollbackOnly();});
        assertThat(ledger.tryClaim(key())).isFalse();
    }
    @Test void parallelRequestsHaveOneWinner() throws Exception {
        ExecutorService pool=Executors.newFixedThreadPool(8);
        CountDownLatch go=new CountDownLatch(1);
        try {
            List<Future<Boolean>> tasks=new ArrayList<>();
            for(int i=0;i<8;i++)tasks.add(pool.submit(()->{go.await();return ledger.tryClaim(key());}));
            go.countDown();int winners=0;
            for(var f:tasks)if(f.get(10,TimeUnit.SECONDS))winners++;
            assertThat(winners).isEqualTo(1);
        } finally {pool.shutdownNow();}
    }
    @Test void independentRunsMarketsAndCandlesRemainIndependent() {
        var k=key();assertThat(ledger.tryClaim(k)).isTrue();
        jdbc.update("UPDATE dynamic_session SET started_at=? WHERE id=94",java.sql.Timestamp.from(start.plusSeconds(1)));
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start.plusSeconds(1),k.rulesetHash(),k.coinPair(),k.timeframe(),candle))).isTrue();
        jdbc.update("UPDATE dynamic_session SET started_at=? WHERE id=94",java.sql.Timestamp.from(start));
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),"KRW-XRP",k.timeframe(),candle))).isTrue();
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),k.coinPair(),k.timeframe(),candle.plusSeconds(3600)))).isTrue();
    }
    @Test void microsecondPrecisionSurvivesJvmTimestampDifferences() {
        var k=key();assertThat(ledger.tryClaim(k)).isTrue();
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start.plusNanos(99),k.rulesetHash(),k.coinPair(),k.timeframe(),candle))).isFalse();
    }
    @Test void databaseFailureDoesNotPermitEvaluation() {
        jdbc.execute("DROP TABLE evaluation_attempt");
        assertThatThrownBy(()->ledger.tryClaim(key())).isInstanceOf(org.springframework.dao.DataAccessException.class);
    }
    @Test void invalidIdentityFailsBeforeDatabaseUse() {
        assertThatThrownBy(()->new EvaluationAttemptLedger.Key(EvaluationAttemptLedger.Engine.PAPER,
            EvaluationAttemptLedger.Mode.REAL,94,start,"123456abcdef","KRW-BTC","H1",candle))
            .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(()->new EvaluationAttemptLedger.Key(key().engine(),key().mode(),94,null,
            "123456abcdef","KRW-BTC","H1",candle)).isInstanceOf(NullPointerException.class);
    }
    @Test void onlyCanonicalFingerprintIsAccepted() {
        var k=key();
        assertThatThrownBy(()->new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,
            k.rulesetHash()+"0".repeat(52),k.coinPair(),k.timeframe(),candle)).isInstanceOf(IllegalArgumentException.class);
    }
    @Test void changedFingerprintDoesNotRestoreTheSameRunBar() {
        var k=key();assertThat(ledger.tryClaim(k)).isTrue();
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,
            "abcdef123456",k.coinPair(),k.timeframe(),candle))).isFalse();
        assertThat(jdbc.queryForObject("SELECT ruleset_hash FROM evaluation_attempt",String.class)).isEqualTo(k.rulesetHash());
    }
    @Test void callerModeMustMatchCommittedOwner() {
        var k=key();
        assertThatThrownBy(()->ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),EvaluationAttemptLedger.Mode.PAPER,
            94,start,k.rulesetHash(),k.coinPair(),k.timeframe(),candle))).isInstanceOf(IllegalStateException.class);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_attempt",Integer.class)).isZero();
        assertThatThrownBy(()->new EvaluationAttemptLedger.Key(EvaluationAttemptLedger.Engine.LIVE,EvaluationAttemptLedger.Mode.PAPER,
            94,start,k.rulesetHash(),k.coinPair(),k.timeframe(),candle)).isInstanceOf(IllegalArgumentException.class);
    }
    @Test void evenOwnerModeMutationCannotCreateAnotherClaimNamespace() {
        var k=key();assertThat(ledger.tryClaim(k)).isTrue();
        jdbc.update("UPDATE dynamic_session SET trading_mode='PAPER' WHERE id=94");
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),EvaluationAttemptLedger.Mode.PAPER,
            94,start,k.rulesetHash(),k.coinPair(),k.timeframe(),candle))).isFalse();
    }
    @Test void missingStoppedOrStaleOwnerDoesNotConsume() {
        for(String change:new String[]{"UPDATE dynamic_session SET status='STOPPED' WHERE id=94",
                "UPDATE dynamic_session SET status='RUNNING',started_at=NULL WHERE id=94",
                "DELETE FROM dynamic_session WHERE id=94"}) {
            jdbc.update(change);
            assertThatThrownBy(()->ledger.tryClaim(key())).isInstanceOf(IllegalStateException.class);
            assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_attempt",Integer.class)).isZero();
        }
    }
    @Test void unseenOlderCandleCannotReappearAfterServiceRecreation() {
        var k=key();assertThat(ledger.tryClaim(k)).isTrue();
        var recreated=new EvaluationAttemptLedger(jdbc,tm,testClock);
        assertThat(recreated.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,
            k.rulesetHash(),k.coinPair(),k.timeframe(),candle.minusSeconds(3600)))).isFalse();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_attempt",Integer.class)).isEqualTo(1);
    }
    @Test void nonCanonicalTimeframeAndCandleAreRejected() {
        var k=key();
        assertThatThrownBy(()->new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),
            k.coinPair(),"H01",candle)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(()->new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),
            k.coinPair(),"H1",candle.plusSeconds(1))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(()->new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),
            k.coinPair(),"H1",candle.plusNanos(1))).isInstanceOf(IllegalArgumentException.class);
    }
    @Test void historyFailureRollsBackCursorAdvance() {
        var k=key();assertThat(ledger.tryClaim(k)).isTrue();
        jdbc.execute("ALTER TABLE evaluation_attempt ADD CONSTRAINT fail_future CHECK (closed_candle_time <= TIMESTAMP WITH TIME ZONE '2026-12-07 00:00:00+00')");
        var future=new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),k.coinPair(),k.timeframe(),candle.plusSeconds(3600));
        assertThatThrownBy(()->ledger.tryClaim(future)).isInstanceOf(org.springframework.dao.DataAccessException.class);
        jdbc.execute("ALTER TABLE evaluation_attempt DROP CONSTRAINT fail_future");
        assertThat(ledger.tryClaim(future)).isTrue();
    }
    @Test void futureCandleCannotPoisonCursor() {
        var k=key();
        var future=new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),k.coinPair(),k.timeframe(),candle.plusSeconds(86400));
        assertThatThrownBy(()->ledger.tryClaim(future)).isInstanceOf(IllegalArgumentException.class);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_cursor",Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_attempt",Integer.class)).isZero();
        assertThat(ledger.tryClaim(k)).isTrue();
    }
    @Test void closeBoundaryUsesTheAuthoritativeEntryClock() {
        testClock.setForTest(java.time.Clock.fixed(candle.plusSeconds(3600).minusNanos(1),java.time.ZoneOffset.UTC));
        assertThatThrownBy(()->ledger.tryClaim(key())).isInstanceOf(IllegalArgumentException.class);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_cursor",Integer.class)).isZero();
        testClock.setForTest(java.time.Clock.fixed(candle.plusSeconds(3600),java.time.ZoneOffset.UTC));
        assertThat(ledger.tryClaim(key())).isTrue();
    }
    @Test void clockRollbackDuringAcquisitionDoesNotConsumeCursor() {
        EntryClock moving=new EntryClock(){
            int calls;
            @Override public Instant now(){return ++calls==1 ? candle.plusSeconds(3601) : candle.plusSeconds(3600).minusNanos(1);}
        };
        var guarded=new EvaluationAttemptLedger(jdbc,tm,moving);
        assertThatThrownBy(()->guarded.tryClaim(key())).isInstanceOf(IllegalArgumentException.class);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_cursor",Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_attempt",Integer.class)).isZero();
    }
    void liveOwner(String mode) {
        jdbc.execute("CREATE TABLE IF NOT EXISTS live_trading_session(id BIGINT PRIMARY KEY,session_type VARCHAR(10),started_at TIMESTAMP WITH TIME ZONE,status VARCHAR(30))");
        jdbc.update("DELETE FROM live_trading_session");
        jdbc.update("INSERT INTO live_trading_session VALUES(203,?,?,'RUNNING')",mode,java.sql.Timestamp.from(start));
    }
    EvaluationAttemptLedger.Key liveKey() {
        return new EvaluationAttemptLedger.Key(EvaluationAttemptLedger.Engine.LIVE,EvaluationAttemptLedger.Mode.REAL,
                203,start,"123456abcdef","KRW-BTC","H1",candle);
    }
    @Test void liveRealOwnerCanClaim() {
        liveOwner("REAL");assertThat(ledger.tryClaim(liveKey())).isTrue();
    }
    @Test void livePaperAndUnknownOwnerCannotBeRelabeledReal() {
        for(String mode:new String[]{"PAPER",null,"MYSTERY"}) {
            liveOwner(mode);
            assertThatThrownBy(()->ledger.tryClaim(liveKey())).isInstanceOf(IllegalStateException.class);
            assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_attempt",Integer.class)).isZero();
            assertThat(jdbc.queryForObject("SELECT count(*) FROM evaluation_cursor",Integer.class)).isZero();
        }
    }
}
