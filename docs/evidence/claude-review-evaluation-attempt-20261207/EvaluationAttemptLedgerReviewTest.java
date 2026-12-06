package com.cryptoautotrader.api.service;

import static org.assertj.core.api.Assertions.*;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.TimeZone;
import java.util.UUID;
import org.h2.jdbcx.JdbcDataSource;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Claude 독립 검토(3830c030) — 기존 7시험과 겹치지 않는 최소 반례. 제품 코드는 바꾸지 않는다. H2 결과이며 PG 로 확대하지 않는다.
 * 각 시험은 "현재 동작"을 단언한다(통과 = 그 동작이 실제로 있음). 결함 여부 판단은 README.
 */
class EvaluationAttemptLedgerReviewTest {
    static final Instant START = Instant.parse("2026-12-02T03:42:47.594155Z");
    static final Instant CANDLE = Instant.parse("2026-12-07T00:00:00Z");
    static final String H12 = "123456abcdef";
    static final String H64 = H12 + "0".repeat(52);

    static JdbcDataSource h2() {
        JdbcDataSource ds = new JdbcDataSource();
        ds.setURL("jdbc:h2:mem:review" + UUID.randomUUID() + ";MODE=PostgreSQL;DB_CLOSE_DELAY=-1;LOCK_TIMEOUT=2000");
        return ds;
    }

    static void migrate(JdbcTemplate jdbc) throws Exception {
        try (var in = EvaluationAttemptLedgerReviewTest.class.getResourceAsStream("/db/migration/V97__evaluation_attempt.sql")) {
            jdbc.execute(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        }
    }

    static EvaluationAttemptLedger.Key key(EvaluationAttemptLedger.Engine e, EvaluationAttemptLedger.Mode m, String hash) {
        return new EvaluationAttemptLedger.Key(e, m, 94, START, hash, "KRW-BTC", "H1", CANDLE);
    }

    @Test
    void R1_sameRuleTwoFingerprintSpellingsBothWin() throws Exception {
        JdbcDataSource ds = h2();
        JdbcTemplate jdbc = new JdbcTemplate(ds);
        migrate(jdbc);
        var ledger = new EvaluationAttemptLedger(jdbc, new DataSourceTransactionManager(ds));
        boolean a = ledger.tryClaim(key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.REAL, H12));
        boolean b = ledger.tryClaim(key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.REAL, H64));
        System.out.println("R1 12자=" + a + " 64자(같은 접두)=" + b);
        assertThat(a).isTrue();
        assertThat(b).isTrue();   // 같은 세션·봉이 지문 표기만 달라 두 번 승리
    }

    @Test
    void R2_modeIsCallerSuppliedSecondNamespace() throws Exception {
        JdbcDataSource ds = h2();
        JdbcTemplate jdbc = new JdbcTemplate(ds);
        migrate(jdbc);
        var ledger = new EvaluationAttemptLedger(jdbc, new DataSourceTransactionManager(ds));
        boolean real = ledger.tryClaim(key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.REAL, H12));
        boolean paper = ledger.tryClaim(key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.PAPER, H12));
        boolean livePaper = ledger.tryClaim(key(EvaluationAttemptLedger.Engine.LIVE, EvaluationAttemptLedger.Mode.PAPER, H12));
        System.out.println("R2 DYNAMIC/REAL=" + real + " DYNAMIC/PAPER(같은 세션94)=" + paper + " LIVE/PAPER 허용=" + livePaper);
        assertThat(real).isTrue();
        assertThat(paper).isTrue();      // 세션 id 는 dynamic_session 하나인데 모드만 달리 주면 두 번째 승리
        assertThat(livePaper).isTrue();  // Key 가 LIVE+PAPER 조합을 거절하지 않는다
    }

    @Test
    void R3_poolExhaustionFailsClosedButOutsideFiveSecondTimeout() throws Exception {
        HikariConfig cfg = new HikariConfig();
        cfg.setDataSource(h2());
        cfg.setMaximumPoolSize(1);
        cfg.setConnectionTimeout(1000);
        try (HikariDataSource ds = new HikariDataSource(cfg)) {
            JdbcTemplate jdbc = new JdbcTemplate(ds);
            migrate(jdbc);
            DataSourceTransactionManager tm = new DataSourceTransactionManager(ds);
            var ledger = new EvaluationAttemptLedger(jdbc, tm);
            long[] took = {0};
            Throwable[] err = {null};
            new TransactionTemplate(tm).executeWithoutResult(tx -> {
                jdbc.queryForObject("SELECT 1", Integer.class);   // 바깥 트랜잭션이 유일한 연결을 쥔다
                long t0 = System.nanoTime();
                try { ledger.tryClaim(key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.REAL, H12)); }
                catch (Throwable t) { err[0] = t; }
                took[0] = (System.nanoTime() - t0) / 1_000_000;
            });
            System.out.println("R3 waitedMs=" + took[0] + " error=" + (err[0] == null ? null : err[0].getClass().getName()));
            assertThat(err[0]).isInstanceOf(org.springframework.transaction.CannotCreateTransactionException.class);
            Integer rows = jdbc.queryForObject("SELECT COUNT(*) FROM evaluation_attempt", Integer.class);
            assertThat(rows).isZero();
        }
    }

    @Test
    void R4_jvmDefaultZoneChangeKeepsSameKey() throws Exception {
        TimeZone saved = TimeZone.getDefault();
        try {
            JdbcDataSource ds = h2();
            JdbcTemplate jdbc = new JdbcTemplate(ds);
            migrate(jdbc);
            DataSourceTransactionManager tm = new DataSourceTransactionManager(ds);
            TimeZone.setDefault(TimeZone.getTimeZone("UTC"));
            boolean first = new EvaluationAttemptLedger(jdbc, tm).tryClaim(key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.REAL, H12));
            TimeZone.setDefault(TimeZone.getTimeZone("Asia/Seoul"));
            boolean second = new EvaluationAttemptLedger(jdbc, tm).tryClaim(key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.REAL, H12));
            System.out.println("R4 UTC=" + first + " Asia/Seoul 재청구=" + second);
            assertThat(first).isTrue();
            assertThat(second).isFalse();   // 반례 없음 확인용(같은 순간이면 같은 키)
        } finally {
            TimeZone.setDefault(saved);
        }
    }
}
