package com.cryptoautotrader.api.entity;

import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import jakarta.persistence.EntityManager;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import static org.assertj.core.api.Assertions.assertThat;

@Transactional
class Fd07ExitReasonCompatibilityTest extends IntegrationTestBase {
    @Autowired PositionRepository positions;
    @Autowired PaperPositionRepository paperPositions;
    @Autowired JdbcTemplate jdbc;
    @Autowired EntityManager em;

    @Test
    void converterContract() {
        var converter = new ExitReasonAttributeConverter();
        assertThat(ExitReason.values()).hasSize(9);
        for (ExitReason reason : ExitReason.values()) {
            assertThat(converter.convertToDatabaseColumn(reason)).isEqualTo(reason.name());
            assertThat(converter.convertToEntityAttribute(reason.name())).isEqualTo(reason);
            assertThat(converter.convertToEntityAttribute(" " + reason.name() + " ")).isEqualTo(reason);
        }
        assertThat(converter.convertToDatabaseColumn(null)).isNull();
        assertThat(converter.convertToEntityAttribute(null)).isNull();
        assertThat(converter.convertToEntityAttribute(" \t\n")).isNull();
        assertThat(converter.convertToEntityAttribute("FUTURE_REASON_V999")).isEqualTo(ExitReason.UNKNOWN);
    }

    @Test
    void futureValuesLoadThroughRepositoriesAndJpqlWithoutChangingDatabase() {
        long session = 990007L;
        for (String table : new String[]{"position", "paper_trading.position"}) {
            for (String reason : new String[]{"FUTURE_REASON_V999", "ENTRY_REJECTED", "STOP_LOSS"}) {
                jdbc.update("INSERT INTO " + table + " (coin_pair,side,entry_price,avg_price,size,position_fee,"
                        + "status,session_id,session_kind,invested_krw,exit_reason) VALUES "
                        + "('KRW-FD07','BUY',1,1,1,0,'CLOSED',?,'LIVE',1,?)", session, reason);
            }
        }
        em.clear();
        assertThat(positions.findBySessionKindAndSessionId("LIVE", session))
                .extracting(PositionEntity::getExitReason)
                .containsExactlyInAnyOrder(ExitReason.UNKNOWN, ExitReason.ENTRY_REJECTED, ExitReason.STOP_LOSS);
        assertThat(paperPositions.findBySessionId(session))
                .extracting(com.cryptoautotrader.api.entity.paper.PaperPositionEntity::getExitReason)
                .containsExactlyInAnyOrder(ExitReason.UNKNOWN, ExitReason.ENTRY_REJECTED, ExitReason.STOP_LOSS);
        assertThat(positions.aggregateClosedTradesPerSession()).anySatisfy(row -> {
            assertThat(row[1]).isEqualTo(session);
            assertThat(row[2]).isEqualTo(2L);
        });
        // Exercise literal enum comparison for both converted mappings under Hibernate 6.
        for (String entity : new String[]{"PositionEntity", "PaperPositionEntity"}) {
            assertThat(em.createQuery("select count(p) from " + entity + " p where p.sessionId = :session "
                    + "and p.exitReason <> com.cryptoautotrader.api.entity.ExitReason.ENTRY_REJECTED", Long.class)
                    .setParameter("session", session).getSingleResult()).isEqualTo(2L);
        }
        em.flush();
        em.clear();
        for (String table : new String[]{"position", "paper_trading.position"}) {
            assertThat(jdbc.queryForObject("SELECT count(*) FROM " + table
                    + " WHERE session_id=? AND exit_reason='FUTURE_REASON_V999'", Integer.class, session)).isEqualTo(1);
        }
    }
}
