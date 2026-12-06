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
        try(var in=getClass().getResourceAsStream("/db/migration/V97__evaluation_attempt.sql")) {
            jdbc.execute(new String(in.readAllBytes(),StandardCharsets.UTF_8));
        }
        ledger=new EvaluationAttemptLedger(jdbc,tm);
    }
    @Test void repeatedAndRecreatedServiceCannotReclaim() {
        assertThat(ledger.tryClaim(key())).isTrue();
        assertThat(ledger.tryClaim(key())).isFalse();
        assertThat(new EvaluationAttemptLedger(jdbc,tm).tryClaim(key())).isFalse();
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
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start.plusSeconds(1),k.rulesetHash(),k.coinPair(),k.timeframe(),candle))).isTrue();
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),"KRW-XRP",k.timeframe(),candle))).isTrue();
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start,k.rulesetHash(),k.coinPair(),k.timeframe(),candle.plusSeconds(3600)))).isTrue();
    }
    @Test void microsecondPrecisionSurvivesJvmTimestampDifferences() {
        var k=key();assertThat(ledger.tryClaim(k)).isTrue();
        assertThat(ledger.tryClaim(new EvaluationAttemptLedger.Key(k.engine(),k.mode(),94,start.plusNanos(99),k.rulesetHash(),k.coinPair(),k.timeframe(),candle.plusNanos(99)))).isFalse();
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
}
