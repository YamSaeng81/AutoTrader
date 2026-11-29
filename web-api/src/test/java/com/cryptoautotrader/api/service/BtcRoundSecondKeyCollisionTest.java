package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.support.TestRoundKeys;
import org.junit.jupiter.api.Test;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

/** Reproduce the second, unregistered key colliding with another test's closed round. */
class BtcRoundSecondKeyCollisionTest {
    @Test
    void secondRoundMustAlsoClaimAUniqueKey() {
        Instant first = Instant.parse("2030-01-01T00:00:00Z");
        Instant occupied = TestRoundKeys.claim(first.minusSeconds(5));
        EntryClock clock = new EntryClock();
        clock.setForTest(Clock.fixed(first.plusSeconds(64 * 60), ZoneOffset.UTC));
        EntryPriorityRounds rounds = new EntryPriorityRounds(mock(CapitalPoolLimits.class), clock);
        var prior = new EntryPriorityRounds.RoundKey("H1", occupied);
        assertThat(rounds.submit(new EntryPriorityRounds.Candidate("LIVE", 1L, "KRW-CRO", prior, () -> null), clock.now())).isNull();
        assertThat(rounds.processDue(EntryPriorityRounds.deadline(prior))).hasSize(1);
        Instant firstClaimed = TestRoundKeys.claim(first);
        var oldSecond = new EntryPriorityRounds.RoundKey("H1", firstClaimed.minusSeconds(5));
        assertThat(oldSecond).isEqualTo(prior);
        assertThat(rounds.submit(new EntryPriorityRounds.Candidate("LIVE", 2L, "KRW-CRO", oldSecond, () -> null), clock.now())).isNotNull();
        assertThat(rounds.processDue(EntryPriorityRounds.deadline(oldSecond))).isEmpty();
        var fixedSecond = new EntryPriorityRounds.RoundKey("H1", TestRoundKeys.claim(firstClaimed.minusSeconds(5)));
        assertThat(fixedSecond).isNotEqualTo(prior);
        assertThat(rounds.submit(new EntryPriorityRounds.Candidate("LIVE", 3L, "KRW-CRO", fixedSecond, () -> null), clock.now())).isNull();
        assertThat(rounds.processDue(EntryPriorityRounds.deadline(fixedSecond))).hasSize(1).allSatisfy(x -> assertThat(x.reason()).isNull());
    }
}
