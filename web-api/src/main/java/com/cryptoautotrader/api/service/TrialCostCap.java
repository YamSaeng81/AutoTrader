package com.cryptoautotrader.api.service;

import jakarta.annotation.PostConstruct;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * <b>등록 시험 누적 매수 원가 한도</b> — 계좌 예약 잠금 안에서 판정한다 (시험 누적 한도 후보, 2026-11-29).
 *
 * <h3>무엇을 막는가</h3>
 * <p>등록한 시험의 <b>수명 전체</b> 매수대금 + 매수수수료(외부 선행 원가 포함)가 상한을 넘게 하는 새 매수 예약. 매도대금은 한도를 복원하지 않는다.
 * 판정은 {@link CapitalReservationService#reserveForBuy} 의 계좌 잠금({@code account_capital_lock}) 뒤·차감과 의도 저장 전에 하고,
 * 모든 실자금 매수(LIVE·DYNAMIC)는 그 잠금을 지나므로 동시 승인은 직렬화된다. 앞선 예약의 의도 행은 같은 트랜잭션에서 커밋된 뒤에 잠금이
 * 풀리므로, 다음 판정은 그 행을 본다.</p>
 *
 * <pre>
 * 누적 상한 = 선행 원가(prior-krw) + Σ 회원 세션의 모든 BUY 행 {@link TrialCostLedger#cost} 상한
 * 승인 조건 = 누적 상한 + 새 매수액 × (1 + fee-rate) ≤ cap-krw
 * </pre>
 *
 * <h3>설정 — 제품에 운영 ID 를 넣지 않는다</h3>
 * <table>
 *   <tr><th>키 ({@code trading.trial-cost-cap.})</th><th>뜻</th></tr>
 *   <tr><td>{@code trial-id}</td><td>시험 식별자(기록용, {@code [A-Za-z0-9._-]{1,64}})</td></tr>
 *   <tr><td>{@code cap-krw}</td><td>누적 매수대금 + 수수료 상한(양수)</td></tr>
 *   <tr><td>{@code prior-krw}</td><td>앱 DB 밖 선행 원가(0 이상, 상한 미만)</td></tr>
 *   <tr><td>{@code epoch}</td><td>기준 시각(ISO-8601 오프셋 포함). 회원 세션은 이 시각 이후에 생성된 것이어야 한다</td></tr>
 *   <tr><td>{@code fee-rate}</td><td>매수 1건 수수료 상한율 [0.0005, 0.05]</td></tr>
 *   <tr><td>{@code members}</td><td>{@code LIVE:<id>,DYNAMIC:<id>,...} — 등록 시험 세션(하나 이상, 중복 금지)</td></tr>
 *   <tr><td>{@code non-members}</td><td>{@code ALLOW}(회원 밖 실자금 매수는 이 판정을 지나지 않음) 또는 {@code REJECT}(거절). 기본값 없음</td></tr>
 * </table>
 *
 * <ul>
 *   <li>🟢 <b>전부 비어 있으면 비활성</b> — 기존 동작 그대로. 세션 {@code strategy_params}·규칙 지문은 이 기능과 무관하다.</li>
 *   <li>🔴 <b>하나라도 있으면 전부 필요</b> — 누락·형식 오류는 모든 실자금 매수를 거절한다(회원을 판정할 수 없다). 기동은 막지 않는다
 *       (정지·청산·매도는 계속 돼야 한다). 값은 기동 때 한 번 읽는다 — 바꾸려면 재기동한다.</li>
 *   <li>🔴 회원 세션이 없거나, 실자금이 아니거나, 기준 시각 전에 생성됐으면 모든 실자금 매수를 거절한다(잘못된 등록).</li>
 *   <li>🔴 조회 실패는 예외 그대로 올린다 — 호출자 트랜잭션이 롤백되어 예약·의도가 생기지 않는다.</li>
 * </ul>
 */
@Slf4j
@Component
public class TrialCostCap {

    public static final String INVALID = "TRIAL_COST_CAP_INVALID";
    public static final String MEMBER_INVALID = "TRIAL_COST_CAP_MEMBER_INVALID";
    public static final String NON_MEMBER = "TRIAL_COST_CAP_NON_MEMBER";
    public static final String ROW_INVALID = "TRIAL_COST_CAP_ROW_INVALID";
    public static final String REACHED = "TRIAL_COST_CAP_REACHED";

    static final BigDecimal MIN_FEE_RATE = new BigDecimal("0.0005");
    static final BigDecimal MAX_FEE_RATE = new BigDecimal("0.05");
    private static final Pattern TRIAL_ID = Pattern.compile("^[A-Za-z0-9._-]{1,64}$");
    private static final Pattern MEMBER = Pattern.compile("^(LIVE|DYNAMIC):([1-9][0-9]{0,18})$");
    private static final Long NO_ID = -1L;

    /** 해석된 설정. {@code problem} 이 있으면 무효, {@code enabled=false} 이면 비활성. */
    record Config(boolean enabled, String problem, String trialId, BigDecimal capKrw, BigDecimal priorKrw,
                  Instant epoch, BigDecimal feeRate, List<Long> liveIds, List<Long> dynamicIds, boolean rejectNonMembers) {
        static Config disabled() {
            return new Config(false, null, null, null, null, null, null, List.of(), List.of(), false);
        }

        static Config invalid(String problem) {
            return new Config(true, problem, null, null, null, null, null, List.of(), List.of(), true);
        }

        boolean member(String kind, Long id) {
            return "LIVE".equals(kind) ? liveIds.contains(id) : "DYNAMIC".equals(kind) && dynamicIds.contains(id);
        }
    }

    @Value("${trading.trial-cost-cap.trial-id:}")
    private String trialId;
    @Value("${trading.trial-cost-cap.cap-krw:}")
    private String capKrw;
    @Value("${trading.trial-cost-cap.prior-krw:}")
    private String priorKrw;
    @Value("${trading.trial-cost-cap.epoch:}")
    private String epoch;
    @Value("${trading.trial-cost-cap.fee-rate:}")
    private String feeRate;
    @Value("${trading.trial-cost-cap.members:}")
    private String members;
    @Value("${trading.trial-cost-cap.non-members:}")
    private String nonMembers;

    @PersistenceContext
    private EntityManager em;

    private volatile Config config;

    /** 시험용 — 운영은 설정으로만 정한다. 모두 {@code null}/빈 값이면 비활성. */
    public void configure(String trialId, String capKrw, String priorKrw, String epoch, String feeRate,
                          String members, String nonMembers) {
        this.trialId = trialId;
        this.capKrw = capKrw;
        this.priorKrw = priorKrw;
        this.epoch = epoch;
        this.feeRate = feeRate;
        this.members = members;
        this.nonMembers = nonMembers;
        this.config = parse(trialId, capKrw, priorKrw, epoch, feeRate, members, nonMembers);
    }

    Config config() {
        Config c = config;
        if (c == null) {
            c = parse(trialId, capKrw, priorKrw, epoch, feeRate, members, nonMembers);
            config = c;
        }
        return c;
    }

    @PostConstruct
    void reportAtStartup() {
        Config c = config();
        if (!c.enabled()) {
            log.info("시험 누적 매수 원가 한도: 비활성 (trading.trial-cost-cap.* 미설정 — 기존 동작)");
        } else if (c.problem() != null) {
            log.error("🔴 시험 누적 매수 원가 한도 설정이 무효다 — 모든 실자금 매수 예약을 거절한다: {}", c.problem());
        } else {
            log.info("시험 누적 매수 원가 한도: trial={} cap={} prior={} epoch={} feeRate={} LIVE={} DYNAMIC={} nonMembers={}",
                    c.trialId(), c.capKrw().toPlainString(), c.priorKrw().toPlainString(), c.epoch(),
                    c.feeRate().toPlainString(), c.liveIds(), c.dynamicIds(), c.rejectNonMembers() ? "REJECT" : "ALLOW");
        }
    }

    // ── 설정 해석 ──────────────────────────────────────────────────────────────

    static Config parse(String trialId, String capKrw, String priorKrw, String epoch, String feeRate,
                        String members, String nonMembers) {
        String[] all = {trialId, capKrw, priorKrw, epoch, feeRate, members, nonMembers};
        boolean any = false;
        for (String v : all) {
            any |= v != null && !v.isBlank();
        }
        if (!any) {
            return Config.disabled();
        }
        List<String> missing = new ArrayList<>();
        String[] names = {"trial-id", "cap-krw", "prior-krw", "epoch", "fee-rate", "members", "non-members"};
        for (int i = 0; i < all.length; i++) {
            if (all[i] == null || all[i].isBlank()) missing.add(names[i]);
        }
        if (!missing.isEmpty()) {
            return Config.invalid("설정 누락 " + missing);
        }
        String id = trialId.trim();
        if (!TRIAL_ID.matcher(id).matches()) {
            return Config.invalid("trial-id 형식");
        }
        BigDecimal cap = number(capKrw);
        BigDecimal prior = number(priorKrw);
        BigDecimal rate = number(feeRate);
        if (cap == null || cap.signum() <= 0) return Config.invalid("cap-krw 는 양수");
        if (prior == null || prior.signum() < 0 || prior.compareTo(cap) >= 0) return Config.invalid("prior-krw 는 0 이상 cap-krw 미만");
        if (rate == null || rate.compareTo(MIN_FEE_RATE) < 0 || rate.compareTo(MAX_FEE_RATE) > 0) {
            return Config.invalid("fee-rate 는 " + MIN_FEE_RATE + "~" + MAX_FEE_RATE);
        }
        Instant at;
        try {
            at = OffsetDateTime.parse(epoch.trim()).toInstant();
        } catch (RuntimeException e) {
            return Config.invalid("epoch 형식(ISO-8601 오프셋 포함)");
        }
        String policy = nonMembers.trim();
        if (!"ALLOW".equals(policy) && !"REJECT".equals(policy)) {
            return Config.invalid("non-members 는 ALLOW 또는 REJECT");
        }
        Set<Long> live = new LinkedHashSet<>();
        Set<Long> dyn = new LinkedHashSet<>();
        for (String raw : members.split(",", -1)) {
            Matcher m = MEMBER.matcher(raw.trim());
            if (!m.matches()) {
                return Config.invalid("members 항목 형식 '" + raw.trim() + "' (LIVE:<id> 또는 DYNAMIC:<id>)");
            }
            long sid;
            try {
                sid = Long.parseLong(m.group(2));
            } catch (NumberFormatException e) {
                return Config.invalid("members id 범위");
            }
            boolean added = "LIVE".equals(m.group(1)) ? live.add(sid) : dyn.add(sid);
            if (!added) {
                return Config.invalid("members 중복 " + raw.trim());
            }
        }
        return new Config(true, null, id, cap, prior, at, rate,
                Collections.unmodifiableList(new ArrayList<>(live)), Collections.unmodifiableList(new ArrayList<>(dyn)),
                "REJECT".equals(policy));
    }

    private static BigDecimal number(String v) {
        try {
            return new BigDecimal(v.trim());
        } catch (RuntimeException e) {
            return null;
        }
    }

    // ── 판정 (계좌 잠금 안) ─────────────────────────────────────────────────────

    /**
     * 새 실자금 매수 예약의 시험 누적 한도 판정 — {@link CapitalReservationService#reserveForBuy} 가 계좌 잠금을 쥔 뒤 부른다.
     *
     * @return 판정 없음(비활성·회원 밖 허용·한도 안)이면 {@code null}, 거절이면 사유
     */
    CapitalReservationService.Decision check(String kind, Long sessionId, BigDecimal amount) {
        Config c = config();
        if (!c.enabled()) {
            return null;
        }
        if (c.problem() != null) {
            return CapitalReservationService.Decision.reject(INVALID,
                    "시험 누적 원가 한도 설정 무효(" + c.problem() + ") — 새 실자금 예약·매수 의도 없음");
        }
        boolean member = c.member(kind, sessionId);
        if (!member && !c.rejectNonMembers()) {
            return null;
        }
        if (!member) {
            return CapitalReservationService.Decision.reject(NON_MEMBER, String.format(
                    "시험 %s 회원이 아닌 실자금 세션(%s#%d) — non-members=REJECT, 새 예약·매수 의도 없음", c.trialId(), kind, sessionId));
        }
        String memberProblem = memberProblem(c);
        if (memberProblem != null) {
            return CapitalReservationService.Decision.reject(MEMBER_INVALID,
                    "시험 " + c.trialId() + " 회원 등록 불일치: " + memberProblem + " — 새 예약·매수 의도 없음");
        }
        Usage u = usage(c);
        if (u.rowProblem() != null) {
            return CapitalReservationService.Decision.reject(ROW_INVALID,
                    "시험 " + c.trialId() + " 매수 행 원가 판단 불가: " + u.rowProblem() + " — 새 예약·매수 의도 없음");
        }
        BigDecimal bound = u.bound();
        BigDecimal next = amount.multiply(BigDecimal.ONE.add(c.feeRate()));
        String detail = String.format("시험 %s: 선행 %s + 회원 매수 %d행 상한 = %s (확정 %s, 미확정 %d행) + 신규 상한 %s ≤ %s",
                c.trialId(), c.priorKrw().toPlainString(), u.rows(), bound.toPlainString(), u.confirmed().toPlainString(),
                u.unconfirmed(), next.toPlainString(), c.capKrw().toPlainString());
        if (bound.add(next).compareTo(c.capKrw()) > 0) {
            return CapitalReservationService.Decision.reject(REACHED, detail.replace(" ≤ ", " > ") + " — 새 예약·매수 의도 없음");
        }
        log.info("[시험 누적 한도] 통과 ({}#{}): {}", kind, sessionId, detail);
        return null;
    }

    private String memberProblem(Config c) {
        List<String> problems = new ArrayList<>();
        memberStatuses(c, problems);
        return problems.isEmpty() ? null : String.join("; ", problems);
    }

    /**
     * 회원 세션 유효성 — 판정 문구({@code problems}, {@link #check} 가 쓴다)와 회원별 사유 코드(조회 API 가 쓴다)를 <b>같은 질의</b>로 만든다.
     * 질의·문구·순서는 종전과 같다. 결과 목록은 설정의 회원 순서(LIVE 다음 DYNAMIC).
     */
    List<MemberStatus> memberStatuses(Config c, List<String> problems) {
        Map<String, List<String>> codes = new LinkedHashMap<>();
        checkMembers(problems, codes, "LIVE", c.liveIds(), c.epoch(),
                "SELECT id, session_type, created_at FROM live_trading_session WHERE id IN (:ids)");
        checkMembers(problems, codes, "DYNAMIC", c.dynamicIds(), c.epoch(),
                "SELECT id, trading_mode, created_at FROM dynamic_session WHERE id IN (:ids)");
        List<MemberStatus> out = new ArrayList<>();
        for (Long id : c.liveIds()) out.add(MemberStatus.of("LIVE", id, codes.get("LIVE:" + id)));
        for (Long id : c.dynamicIds()) out.add(MemberStatus.of("DYNAMIC", id, codes.get("DYNAMIC:" + id)));
        return out;
    }

    @SuppressWarnings("unchecked")
    private void checkMembers(List<String> problems, Map<String, List<String>> codes, String kind, List<Long> ids,
                              Instant epochAt, String sql) {
        if (ids.isEmpty()) {
            return;
        }
        List<Object[]> found = em.createNativeQuery(sql).setParameter("ids", ids).getResultList();
        Set<Long> seen = new LinkedHashSet<>();
        for (Object[] row : found) {
            Long id = ((Number) row[0]).longValue();
            seen.add(id);
            if (!"REAL".equals(row[1])) {
                problems.add(kind + "#" + id + " 실자금 아님(" + row[1] + ")");
                codes.computeIfAbsent(kind + ":" + id, k -> new ArrayList<>()).add(MemberStatus.NOT_REAL);
            }
            Instant created = instant(row[2]);
            if (created == null || created.isBefore(epochAt)) {
                problems.add(kind + "#" + id + " 기준 시각 전 생성(" + created + ")");
                codes.computeIfAbsent(kind + ":" + id, k -> new ArrayList<>()).add(MemberStatus.BEFORE_EPOCH);
            }
        }
        for (Long id : ids) {
            if (!seen.contains(id)) {
                problems.add(kind + "#" + id + " 없음");
                codes.computeIfAbsent(kind + ":" + id, k -> new ArrayList<>()).add(MemberStatus.NOT_FOUND);
            }
        }
    }

    /** 회원 1개의 유효성 — 사유 코드만 담는다(세션 원문·생성 시각 미포함). */
    record MemberStatus(String kind, Long id, boolean valid, List<String> problems) {
        static final String NOT_FOUND = "NOT_FOUND";
        static final String NOT_REAL = "NOT_REAL";
        static final String BEFORE_EPOCH = "BEFORE_EPOCH";

        static MemberStatus of(String kind, Long id, List<String> codes) {
            List<String> p = codes == null ? List.of() : List.copyOf(codes);
            return new MemberStatus(kind, id, p.isEmpty(), p);
        }
    }

    /**
     * 회원 BUY 행 누적 — {@link #check} 와 조회 API 의 <b>단일 정의</b> (종전 {@code check} 안의 반복문을 그대로 옮겼다).
     *
     * <ul>
     *   <li>{@code bound}·{@code confirmed} 는 <b>선행 원가(prior-krw)를 포함</b>한다. {@code confirmed} = 선행 + 확정 원가가 있는 행의 합
     *       (미확정 행은 더하지 않는다 — 실제 지출의 하한이 아니라 "확정된 것만의 합"이다).</li>
     *   <li>{@code rows} = 판정한 BUY 행 수, {@code unconfirmed} = 확정도 무체결 입증도 아닌 행(상한으로 셈),
     *       {@code provenZero} = 무체결 입증 행(0원), {@code confirmedRows} = 확정 원가가 있는 행(입증 0 제외).</li>
     *   <li>판정 불가 행이 있으면 첫 사유가 {@code rowProblem} 에 있고 금액은 {@code null} 이다(호출자는 승인·표시하지 않는다).</li>
     * </ul>
     */
    record Usage(BigDecimal bound, BigDecimal confirmed, int rows, int confirmedRows, int unconfirmed, int provenZero,
                 String rowProblem) {
    }

    Usage usage(Config c) {
        BigDecimal bound = c.priorKrw();
        BigDecimal confirmed = c.priorKrw();
        int rows = 0;
        int confirmedRows = 0;
        int unconfirmed = 0;
        int provenZero = 0;
        for (TrialCostLedger.Row r : buyRows(c)) {
            TrialCostLedger.Cost cost;
            try {
                cost = TrialCostLedger.cost(r, c.feeRate());
            } catch (IllegalArgumentException bad) {
                return new Usage(null, null, rows, confirmedRows, unconfirmed, provenZero, bad.getMessage());
            }
            rows++;
            bound = bound.add(cost.bound());
            if (cost.provenZero()) {
                provenZero++;
            }
            if (cost.confirmed() != null) {
                confirmed = confirmed.add(cost.confirmed());
                if (!cost.provenZero()) confirmedRows++;
            } else if (!cost.provenZero()) {
                unconfirmed++;
            }
        }
        return new Usage(bound, confirmed, rows, confirmedRows, unconfirmed, provenZero, null);
    }

    // ── 읽기 전용 스냅숏 (조회 API) ──────────────────────────────────────────────

    /**
     * 조회 API 용 상태 — {@link #check} 를 부르지 않고 같은 설정·회원 판정·BUY 행 질의·{@link TrialCostLedger#cost} 로 만든다.
     * 승인 로그를 남기지 않고 메모리 상태를 바꾸지 않는다.
     *
     * <p>🔴 호출자가 <b>한 읽기 스냅숏 트랜잭션</b>(PG REPEATABLE READ) 안에서 불러야 회원 판정과 행 합계가 같은 시점 값이다
     * ({@link TrialCostCapReadService}). 조회 실패는 예외 그대로 올린다 — 0 으로 바꾸지 않는다.</p>
     */
    Snapshot snapshot() {
        Config c = config();
        if (!c.enabled() || c.problem() != null) {
            return new Snapshot(c, null, null);
        }
        List<MemberStatus> statuses = memberStatuses(c, new ArrayList<>());
        Usage u = usage(c);
        return new Snapshot(c, statuses, u);
    }

    /** {@link #snapshot} 결과 — 비활성·설정 무효면 {@code members}·{@code usage} 가 {@code null}. */
    record Snapshot(Config config, List<MemberStatus> members, Usage usage) {
    }

    @SuppressWarnings("unchecked")
    private List<TrialCostLedger.Row> buyRows(Config c) {
        List<Long> live = c.liveIds().isEmpty() ? List.of(NO_ID) : c.liveIds();
        List<Long> dyn = c.dynamicIds().isEmpty() ? List.of(NO_ID) : c.dynamicIds();
        List<Object[]> found = em.createNativeQuery(
                        "SELECT id, state, order_type, quantity, price, reserved_krw, applied_executed_funds, applied_paid_fee, "
                                + "fill_accounting_pending, failure_code, reported_executed_volume, cancel_confirmed_at IS NOT NULL "
                                + "FROM \"order\" WHERE upper(side) = 'BUY' AND ((session_kind = 'LIVE' AND session_id IN (:live)) "
                                + "OR (session_kind = 'DYNAMIC' AND session_id IN (:dyn))) ORDER BY id")
                .setParameter("live", live).setParameter("dyn", dyn).getResultList();
        List<TrialCostLedger.Row> rows = new ArrayList<>(found.size());
        for (Object[] o : found) {
            rows.add(new TrialCostLedger.Row(((Number) o[0]).longValue(), (String) o[1], (String) o[2], dec(o[3]), dec(o[4]),
                    dec(o[5]), dec(o[6]), dec(o[7]), (Boolean) o[8], (String) o[9], dec(o[10]), Boolean.TRUE.equals(o[11])));
        }
        return rows;
    }

    private static BigDecimal dec(Object v) {
        if (v == null) return null;
        if (v instanceof BigDecimal b) return b;
        return new BigDecimal(v.toString());
    }

    private static Instant instant(Object v) {
        if (v == null) return null;
        if (v instanceof Instant i) return i;
        if (v instanceof Timestamp t) return t.toInstant();
        if (v instanceof OffsetDateTime o) return o.toInstant();
        throw new IllegalStateException("시각 형식을 알 수 없다: " + v.getClass().getName());
    }
}
