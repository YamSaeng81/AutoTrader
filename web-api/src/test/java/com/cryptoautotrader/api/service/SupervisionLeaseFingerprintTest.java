package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.DynamicSessionEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.RulesetSnapshotRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 감시 임대 진입 규칙의 지문 — 회원만 안정 키(REQUIRED), 회원 밖·비활성은 지문 불변, 수시 값(임대·기동 ID) 미포함 (H2, 실제 RulesetRegistry).
 */
@DisplayName("감시 임대 지문 — 회원 REQUIRED·회원 밖/비활성 불변·설정 무효 CONFIG_INVALID·임대 부여/holder/기동 ID 무관·PAPER 무관")
class SupervisionLeaseFingerprintTest extends IntegrationTestBase {

    private static final String PIN = "d".repeat(64);
    private static final String KEY = "entry.supervisionLease=";

    @Autowired private RulesetRegistry registry;
    @Autowired private RulesetSnapshotRepository snapshotRepo;
    @Autowired private SupervisionLease lease;
    @Autowired private DynamicSessionRepository dynamicRepo;
    @Autowired private LiveTradingSessionRepository liveRepo;
    @Autowired private JdbcTemplate jdbc;

    private final List<Long> dynIds = new ArrayList<>();
    private final List<Long> liveIds = new ArrayList<>();

    @BeforeEach
    void start() {
        lease.configure(null, null, null, null);
    }

    @AfterEach
    void end() {
        lease.configure(null, null, null, null);
        for (Long id : dynIds) jdbc.update("DELETE FROM dynamic_session WHERE id = ?", id);
        for (Long id : liveIds) jdbc.update("DELETE FROM live_trading_session WHERE id = ?", id);
    }

    private DynamicSessionEntity dyn(String mode) {
        BigDecimal k = new BigDecimal("100000");
        DynamicSessionEntity s = dynamicRepo.saveAndFlush(DynamicSessionEntity.builder()
                .strategyType("COMPOSITE_MOMENTUM_ICHIMOKU_V2").timeframe("H1")
                .initialCapital(k).availableKrw(k).totalAssetKrw(k)
                .investRatio(new BigDecimal("0.8000")).stopLossPct(new BigDecimal("5.00"))
                .status("RUNNING").scanState("SCANNING").tradingMode(mode)
                .maxCandidateSize(30).targetWatchSize(10)
                .minAtrPct(new BigDecimal("0.5000")).maxSpreadPct(new BigDecimal("0.1000"))
                .watchlistRefreshMin(60).build());
        dynIds.add(s.getId());
        return s;
    }

    private LiveTradingSessionEntity live() {
        BigDecimal k = new BigDecimal("20000");
        LiveTradingSessionEntity s = liveRepo.save(LiveTradingSessionEntity.builder()
                .sessionType("REAL").strategyType("DAILY_SMA20").coinPair("KRW-BTC").timeframe("D1")
                .initialCapital(k).availableKrw(k).totalAssetKrw(k)
                .investRatio(new BigDecimal("0.1000")).status("RUNNING")
                .strategyParams(new HashMap<>(Map.of("timeframe", "D1"))).stopLossPct(new BigDecimal("3.0"))
                .maxHoldHours(LiveTradingSessionEntity.DEFAULT_MAX_HOLD_HOURS).build());
        liveIds.add(s.getId());
        return s;
    }

    private String params(String hash) {
        return snapshotRepo.findById(hash).orElseThrow().getParamsText();
    }

    @Test
    @DisplayName("회원만 REQUIRED — 비활성·회원 밖은 키 없음·해시 불변, 임대 부여·실패는 해시 불변, 설정 무효는 CONFIG_INVALID, PAPER 는 키 없음")
    void composition() {
        DynamicSessionEntity member = dyn("REAL");
        DynamicSessionEntity paper = dyn("PAPER");
        LiveTradingSessionEntity other = live();

        String memberOff = registry.hashFor(member);
        String otherOff = registry.hashFor(other);
        String paperOff = registry.hashFor(paper);
        assertThat(params(memberOff)).doesNotContain(KEY);

        lease.configure("DYNAMIC:" + member.getId() + ",DYNAMIC:" + paper.getId(), "fp-holder", PIN, "900");
        String memberOn = registry.hashFor(member);
        String otherOn = registry.hashFor(other);
        String paperOn = registry.hashFor(paper);
        lease.renew(new SupervisionLease.RenewRequest("DYNAMIC:" + member.getId(), "fp-holder", lease.productBootId(), PIN, 90));
        String memberLeased = registry.hashFor(member);
        lease.renew(new SupervisionLease.RenewRequest("DYNAMIC:" + member.getId(), "intruder", lease.productBootId(), PIN, 90));
        String memberAfterFail = registry.hashFor(member);

        lease.configure("DYNAMIC:" + member.getId(), null, null, null);
        String memberInvalid = registry.hashFor(member);
        String otherInvalid = registry.hashFor(other);

        System.out.println("[SLFP] memberOff=" + memberOff + " memberOn=" + memberOn + " leased=" + memberLeased + " afterFail=" + memberAfterFail
                + " otherOff=" + otherOff + " otherOn=" + otherOn + " paper=" + paperOff + "/" + paperOn
                + " invalid=" + memberInvalid + "/" + otherInvalid);
        assertThat(params(memberOn)).contains(KEY + "REQUIRED\n").doesNotContain("fp-holder").doesNotContain(PIN)
                .doesNotContain(lease.productBootId());
        assertThat(memberOn).isNotEqualTo(memberOff);
        assertThat(memberLeased).isEqualTo(memberOn);
        assertThat(memberAfterFail).isEqualTo(memberOn);
        assertThat(otherOn).as("회원 밖(#203 대역) 지문 불변").isEqualTo(otherOff);
        assertThat(paperOn).as("PAPER 는 실자금 예약 경로가 아니다 — 키 없음").isEqualTo(paperOff);
        assertThat(params(memberInvalid)).contains(KEY + "CONFIG_INVALID\n");
        assertThat(params(otherInvalid)).contains(KEY + "CONFIG_INVALID\n");
    }
}
