package com.cryptoautotrader.api.service;

import java.nio.charset.StandardCharsets;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

/** The identical 15 ledger boundaries on a disposable loopback PostgreSQL DB. */
@EnabledIfEnvironmentVariable(named="EVAL_LEDGER_PG_URL",matches="jdbc:postgresql://127\\.0\\.0\\.1:[0-9]+/postgres")
class EvaluationAttemptLedgerPgTest extends EvaluationAttemptLedgerTest {
    @Override @BeforeEach void setup() throws Exception {
        String url=System.getenv("EVAL_LEDGER_PG_URL");
        var admin=new JdbcTemplate(new DriverManagerDataSource(url,"postgres",""));
        String schema="attempt_"+UUID.randomUUID().toString().replace("-","");
        admin.execute("CREATE SCHEMA "+schema);
        var ds=new DriverManagerDataSource(url+"?currentSchema="+schema+"&options=-c%20statement_timeout%3D5000%20-c%20lock_timeout%3D2000","postgres","");
        jdbc=new JdbcTemplate(ds);tm=new DataSourceTransactionManager(ds);
        jdbc.execute("CREATE TABLE dynamic_session(id BIGINT PRIMARY KEY,trading_mode VARCHAR(10),started_at TIMESTAMP WITH TIME ZONE,status VARCHAR(30))");
        jdbc.update("INSERT INTO dynamic_session VALUES (94,'REAL',?,'RUNNING')",java.sql.Timestamp.from(start));
        try(var in=getClass().getResourceAsStream("/db/migration/V97__evaluation_attempt.sql")) {
            jdbc.execute(new String(in.readAllBytes(),StandardCharsets.UTF_8));
        }
        testClock=new EntryClock();testClock.setForTest(java.time.Clock.fixed(candle.plusSeconds(7200),java.time.ZoneOffset.UTC));
        ledger=new EvaluationAttemptLedger(jdbc,tm,testClock);
    }
}
