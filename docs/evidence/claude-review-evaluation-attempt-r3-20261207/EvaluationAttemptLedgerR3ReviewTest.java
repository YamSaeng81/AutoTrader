package com.cryptoautotrader.api.service;

import static org.assertj.core.api.Assertions.*;
import java.nio.charset.StandardCharsets;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.UUID;
import org.h2.jdbcx.JdbcDataSource;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;

/** Claude 독립 검토(a409c32d) — 기존 15시험과 겹치지 않는 최소 경계. 현재 동작을 단언한다. H2 결과이며 PG 로 확대하지 않는다. */
class EvaluationAttemptLedgerR3ReviewTest {
    JdbcTemplate jdbc; EvaluationAttemptLedger ledger;
    final Instant start = Instant.parse("2026-12-02T03:42:47.594155Z");
    final Instant bar = Instant.parse("2026-12-07T00:00:00Z");   // H1 봉 시작

    EvaluationAttemptLedger.Key k(Instant t) {
        return new EvaluationAttemptLedger.Key(EvaluationAttemptLedger.Engine.DYNAMIC, EvaluationAttemptLedger.Mode.REAL,
                94, start, "123456abcdef", "KRW-BTC", "H1", t);
    }
    int cursors() { return jdbc.queryForObject("SELECT COUNT(*) FROM evaluation_cursor", Integer.class); }

    @BeforeEach void setup() throws Exception {
        JdbcDataSource ds = new JdbcDataSource();
        ds.setURL("jdbc:h2:mem:r3review" + UUID.randomUUID() + ";MODE=PostgreSQL;DB_CLOSE_DELAY=-1;LOCK_TIMEOUT=2000");
        jdbc = new JdbcTemplate(ds);
        jdbc.execute("CREATE TABLE dynamic_session(id BIGINT PRIMARY KEY, trading_mode VARCHAR(10), started_at TIMESTAMP WITH TIME ZONE, status VARCHAR(30))");
        jdbc.update("INSERT INTO dynamic_session VALUES (94,'REAL',?,'RUNNING')", Timestamp.from(start));
        try (var in = getClass().getResourceAsStream("/db/migration/V97__evaluation_attempt.sql")) {
            jdbc.execute(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        }
        ledger = new EvaluationAttemptLedger(jdbc, new DataSourceTransactionManager(ds));
    }

    /** 시작/끝 혼용: 봉 끝 시각(=다음 봉 시작)도 정각이라 통과한다. 그 뒤 진짜 다음 봉은 거절 → 중복이 아니라 봉 1개 유실. */
    @Test void C1_endTimeOnceThenRealNextBarIsLost() {
        boolean endAsKey = ledger.tryClaim(k(bar.plusSeconds(3600)));
        boolean realNext = ledger.tryClaim(k(bar.plusSeconds(3600)));
        boolean realThis = ledger.tryClaim(k(bar));
        System.out.println("C1 끝시각청구=" + endAsKey + " 진짜다음봉=" + realNext + " 진짜이번봉=" + realThis);
        assertThat(endAsKey).isTrue(); assertThat(realNext).isFalse(); assertThat(realThis).isFalse();
    }

    /** 상한 없음: 정각이기만 하면 미래 봉도 승리하고, cursor 가 그 시각까지 모든 실제 봉을 막는다. */
    @Test void C2_futureBarAdvancesCursorAndBlocksRealBars() {
        boolean future = ledger.tryClaim(k(bar.plusSeconds(24 * 3600)));
        boolean real1 = ledger.tryClaim(k(bar.plusSeconds(3600)));
        boolean real23 = ledger.tryClaim(k(bar.plusSeconds(23 * 3600)));
        System.out.println("C2 하루뒤봉=" + future + " +1h=" + real1 + " +23h=" + real23);
        assertThat(future).isTrue(); assertThat(real1).isFalse(); assertThat(real23).isFalse();
    }

    /** cursor 없이 attempt 만 있는 불일치(이전 스키마 잔존·수동 삭제 등): 그 봉은 매번 예외(닫힘), cursor 는 생기지 않고, 다음 봉은 정상. */
    @Test void C3_attemptWithoutCursorFailsClosedRepeatedlyThenNextBarProceeds() {
        jdbc.update("INSERT INTO evaluation_attempt(engine,trading_mode,session_id,run_started_at,ruleset_hash,coin_pair,timeframe,closed_candle_time) VALUES ('DYNAMIC','REAL',94,?,'123456abcdef','KRW-BTC','H1',?)",
                Timestamp.from(start), Timestamp.from(bar));
        Throwable e1 = catchThrowable(() -> ledger.tryClaim(k(bar)));
        Throwable e2 = catchThrowable(() -> ledger.tryClaim(k(bar)));
        int afterFail = cursors();
        boolean next = ledger.tryClaim(k(bar.plusSeconds(3600)));
        System.out.println("C3 1회=" + (e1 == null ? null : e1.getMessage()) + " 2회=" + (e2 == null ? null : e2.getMessage())
                + " cursor행=" + afterFail + " 다음봉=" + next);
        assertThat(e1).isInstanceOf(IllegalStateException.class).hasMessageContaining("inconsistent");
        assertThat(e2).isInstanceOf(IllegalStateException.class);
        assertThat(afterFail).isZero(); assertThat(next).isTrue();
    }
}
