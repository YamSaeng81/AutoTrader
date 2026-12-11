package com.cryptoautotrader.api.service;

import jakarta.annotation.PostConstruct;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.LongSupplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * <b>감시 임대(lease) 관문</b> — 설정한 회원 세션의 <b>신규 매수 예약</b>만 살아 있는 감시 임대가 있을 때 승인한다 (12-02 감시 보호 최소 구현).
 *
 * <h3>무엇을 막는가</h3>
 * <p>재부팅·backend 재기동 직후, 그리고 외부 감시가 사라진 뒤 TTL 이 지난 때의 회원 세션 신규 매수. 판정은
 * {@link CapitalReservationService#reserveForBuy} 의 계좌 잠금 안, 기존 시험 누적 한도(①-4) <b>뒤</b>·차감과 의도 저장 <b>전</b>(①-5)에 하고,
 * 차감 바로 앞(④-0)에서 한 번 더 본다. 매도·보호 청산·정지·정리는 이 판정을 지나지 않는다.</p>
 *
 * <h3>임대 — 단일 backend 메모리, 기동 간 보존 없음</h3>
 * <ul>
 *   <li>기동마다 새 {@code productBootId}(UUID). 임대는 메모리에만 있으므로 <b>재기동하면 임대 없음</b>으로 시작한다. 옛 임대·옛 boot 를 복원하지 않는다.</li>
 *   <li>기한은 단조 시계({@code System.nanoTime})로 잰다 — 벽시계 변경과 무관하다. 시험은 시계를 주입한다.</li>
 *   <li>단일 인스턴스는 {@code SingleInstanceGuard}(DB advisory lock)가 강제한다. 다중 backend 는 지원하지 않는다.</li>
 * </ul>
 *
 * <h3>설정 ({@code trading.supervision-lease.}) — 제품에 운영 ID 를 넣지 않는다</h3>
 * <table>
 *   <tr><th>키</th><th>뜻</th></tr>
 *   <tr><td>{@code members}</td><td>{@code DYNAMIC:<id>,LIVE:<id>} — 임대가 필요한 회원(하나 이상, 중복 금지)</td></tr>
 *   <tr><td>{@code holder}</td><td>임대를 받을 수 있는 유일한 감시자 이름({@code [A-Za-z0-9._-]{1,64}})</td></tr>
 *   <tr><td>{@code review-pin}</td><td>운영자가 검토·수용한 배포 핀(소문자 16진 64자). 갱신 요청의 핀이 이것과 같아야 한다 — 요청 값을 기대값으로 쓰지 않는다</td></tr>
 *   <tr><td>{@code settle-grace-seconds}</td><td>갱신 때 허용하는 진행 중 주문·정산 대기의 나이 상한(60~3600초)</td></tr>
 * </table>
 * <ul>
 *   <li>🟢 <b>전부 비어 있으면 비활성</b> — 기존 동작 그대로.</li>
 *   <li>🔴 <b>하나라도 있으면 전부 필요</b> — 누락·형식 오류는 회원을 판정할 수 없으므로 모든 실자금 신규 매수를 거절한다(정지·청산·매도는 그대로).
 *       값은 기동 때 한 번 읽는다.</li>
 * </ul>
 *
 * <h3>부여·갱신 ({@link #renew})</h3>
 * <ul>
 *   <li>대상·holder·productBootId·검토 핀·TTL(정수 1~{@value #TTL_MAX_SECONDS}초)을 모두 검사한다. 하나라도 틀리면 기존 임대를 바꾸지 않는다(연장 0).</li>
 *   <li>최초 부여(살아 있는 임대 없음): 대상 세션이 실자금이고 <b>조용해야</b> 한다 — 종결 아닌 주문(NULL·목록 밖 포함)·회계 대기·정리 대기·OPEN/CLOSED 밖
 *       포지션 0. 감시기의 핀·heartbeat·장부/계좌 일치는 감시기가 확인한 뒤에만 부른다(제품은 그것을 대신하지 않는다).</li>
 *   <li>갱신(같은 holder·boot 의 살아 있는 임대): 정상 진행 중 주문·체결은 허용하되 {@code settle-grace-seconds} 보다 오래된 미종결·회계 대기·정리 대기·CLOSING,
 *       그리고 상태 NULL/목록 밖 포지션이 있으면 거절한다.</li>
 *   <li>다른 holder 의 살아 있는 임대는 탈취하지 않는다. 성공 응답은 DB 검사가 끝나고 메모리 임대를 바꾼 뒤에만 돌려준다.</li>
 *   <li>실패는 대상별로 기록한다(연속 실패 수·마지막 코드). 실패는 기존 기한을 늘리지도 지우지도 않는다.</li>
 * </ul>
 *
 * <h3>잠금 순서</h3>
 * <p>예약은 계좌 DB 잠금을 쥔 채 이 객체의 모니터를 잠깐 잡는다(DB → 메모리). 갱신은 DB 조회를 모니터 <b>밖</b>에서 끝낸 뒤 모니터 안에서만 메모리를 바꾸고,
 * 모니터를 쥔 채 DB 를 기다리지 않는다 — 교착이 없다. 예약 트랜잭션이 롤백돼도 메모리 임대는 예약이 바꾸지 않으므로 되돌릴 것이 없다.</p>
 */
@Slf4j
@Component
public class SupervisionLease {

    public static final String DISABLED = "SUPERVISION_LEASE_DISABLED";
    public static final String CONFIG_INVALID = "SUPERVISION_LEASE_CONFIG_INVALID";
    public static final String ABSENT = "SUPERVISION_LEASE_ABSENT";
    public static final String EXPIRED = "SUPERVISION_LEASE_EXPIRED";
    public static final String BAD_REQUEST = "SUPERVISION_LEASE_BAD_REQUEST";
    public static final String TTL_INVALID = "SUPERVISION_LEASE_TTL_INVALID";
    public static final String NOT_MEMBER = "SUPERVISION_LEASE_NOT_MEMBER";
    public static final String HOLDER_MISMATCH = "SUPERVISION_LEASE_HOLDER_MISMATCH";
    public static final String HELD_BY_OTHER = "SUPERVISION_LEASE_HELD_BY_OTHER";
    public static final String BOOT_MISMATCH = "SUPERVISION_LEASE_BOOT_MISMATCH";
    public static final String PIN_MISMATCH = "SUPERVISION_LEASE_PIN_MISMATCH";
    public static final String TARGET_INVALID = "SUPERVISION_LEASE_TARGET_INVALID";
    public static final String NOT_QUIET = "SUPERVISION_LEASE_NOT_QUIET";
    public static final String SETTLEMENT_STALE = "SUPERVISION_LEASE_SETTLEMENT_STALE";

    public static final int TTL_MAX_SECONDS = 90;
    static final int GRACE_MIN = 60;
    static final int GRACE_MAX = 3600;
    private static final Pattern MEMBER = Pattern.compile("^(LIVE|DYNAMIC):([1-9][0-9]{0,18})$");
    private static final Pattern HOLDER = Pattern.compile("^[A-Za-z0-9._-]{1,64}$");
    private static final Pattern PIN = Pattern.compile("^[0-9a-f]{64}$");
    private static final Pattern BOOT = Pattern.compile("^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$");

    /** 해석된 설정. {@code problem} 이 있으면 무효, {@code enabled=false} 이면 비활성. 핀은 비교용으로만 들고 밖에 내지 않는다. */
    record Config(boolean enabled, String problem, List<String> members, String holder, String reviewPin, int graceSeconds) {
        static Config disabled() {
            return new Config(false, null, List.of(), null, null, 0);
        }

        static Config invalid(String problem) {
            return new Config(true, problem, List.of(), null, null, 0);
        }
    }

    /** 메모리 임대 1건 — 기한은 단조 시계 값. */
    record Lease(String holder, String bootId, long grantedNanos, long expiresNanos, long lastRenewNanos, long renewCount) { }

    /** 갱신 요청 — 형식 검사는 컨트롤러가 JSON 원형에서 먼저 한다(boolean·실수·문자열 TTL 거절). */
    public record RenewRequest(String target, String holder, String productBootId, String pin, int ttlSeconds) { }

    /** 갱신 결과. 성공이면 {@code code=null}. */
    public record RenewResult(boolean ok, String code, String message, String target, boolean firstGrant, long remainingMillis) {
        static RenewResult fail(String target, String code, String message) {
            return new RenewResult(false, code, message, target, false, 0);
        }
    }

    @Value("${trading.supervision-lease.members:}")
    private String members;
    @Value("${trading.supervision-lease.holder:}")
    private String holder;
    @Value("${trading.supervision-lease.review-pin:}")
    private String reviewPin;
    @Value("${trading.supervision-lease.settle-grace-seconds:}")
    private String graceSeconds;

    @Autowired(required = false)
    private JdbcTemplate jdbc;

    private final String productBootId = UUID.randomUUID().toString();
    private volatile LongSupplier clock = System::nanoTime;
    private volatile Config config;

    private final Map<String, Lease> leases = new HashMap<>();
    private final Map<String, Integer> consecutiveFailures = new HashMap<>();
    private final Map<String, String> lastFailureCode = new HashMap<>();

    // ── 설정·시계 ──────────────────────────────────────────────────────────────

    /** 시험용 — 운영은 설정으로만 정한다. 모두 {@code null}/빈 값이면 비활성. 바꾸면 임대·실패 기록도 비운다(재기동 대역). */
    public synchronized void configure(String members, String holder, String reviewPin, String graceSeconds) {
        this.members = members;
        this.holder = holder;
        this.reviewPin = reviewPin;
        this.graceSeconds = graceSeconds;
        this.config = parse(members, holder, reviewPin, graceSeconds);
        leases.clear();
        consecutiveFailures.clear();
        lastFailureCode.clear();
    }

    /** 시험용 단조 시계 주입. */
    public void useClock(LongSupplier nanoClock) {
        this.clock = nanoClock != null ? nanoClock : System::nanoTime;
    }

    Config config() {
        Config c = config;
        if (c == null) {
            c = parse(members, holder, reviewPin, graceSeconds);
            config = c;
        }
        return c;
    }

    public String productBootId() {
        return productBootId;
    }

    @PostConstruct
    void reportAtStartup() {
        Config c = config();
        if (!c.enabled()) {
            log.info("감시 임대 관문: 비활성 (trading.supervision-lease.* 미설정 — 기존 동작). productBootId={}", productBootId);
        } else if (c.problem() != null) {
            log.error("🔴 감시 임대 설정이 무효다 — 모든 실자금 신규 매수 예약을 거절한다: {} (productBootId={})", c.problem(), productBootId);
        } else {
            log.info("감시 임대 관문: 회원={} holder={} graceSeconds={} TTL상한={}s productBootId={} — 기동 직후 임대 없음(회원 신규 매수 0)",
                    c.members(), c.holder(), c.graceSeconds(), TTL_MAX_SECONDS, productBootId);
        }
    }

    static Config parse(String members, String holder, String reviewPin, String graceSeconds) {
        String[] all = {members, holder, reviewPin, graceSeconds};
        boolean any = false;
        boolean every = true;
        for (String v : all) {
            boolean set = v != null && !v.isBlank();
            any |= set;
            every &= set;
        }
        if (!any) {
            return Config.disabled();
        }
        if (!every) {
            return Config.invalid("부분 설정 — members·holder·review-pin·settle-grace-seconds 모두 필요");
        }
        Set<String> list = new LinkedHashSet<>();
        for (String raw : members.split(",", -1)) {
            String m = raw.trim();
            Matcher mm = MEMBER.matcher(m);
            if (!mm.matches()) {
                return Config.invalid("회원 형식 오류(KIND:id)");
            }
            long id;
            try {
                id = Long.parseLong(mm.group(2));
            } catch (NumberFormatException e) {      // 정규식은 19자리까지 허용 — Long 범위 초과는 초기화 예외가 아니라 무효 설정
                return Config.invalid("회원 ID 범위 초과(Long)");
            }
            if (!list.add(mm.group(1) + ":" + id)) {
                return Config.invalid("회원 중복");
            }
        }
        String h = holder.trim();
        if (!HOLDER.matcher(h).matches()) {
            return Config.invalid("holder 형식 오류");
        }
        String pin = reviewPin.trim();
        if (!PIN.matcher(pin).matches()) {
            return Config.invalid("review-pin 형식 오류(소문자 16진 64자)");   // 값은 싣지 않는다
        }
        int grace;
        try {
            grace = Integer.parseInt(graceSeconds.trim());
        } catch (NumberFormatException e) {
            return Config.invalid("settle-grace-seconds 정수 아님");
        }
        if (grace < GRACE_MIN || grace > GRACE_MAX) {
            return Config.invalid("settle-grace-seconds 범위 밖(" + GRACE_MIN + "~" + GRACE_MAX + ")");
        }
        return new Config(true, null, List.copyOf(list), h, pin, grace);
    }

    // ── 예약 판정 (계좌 잠금 안) ───────────────────────────────────────────────

    /**
     * 신규 매수 예약 판정. 승인(대상 아님·비활성 포함)이면 {@code null}, 거절이면 사유.
     *
     * @param stage 기록용 — "①-5" 또는 "④-0"
     */
    public CapitalReservationService.Decision check(String kind, Long sessionId, String stage) {
        Config c = config();
        if (!c.enabled()) {
            return null;
        }
        if (c.problem() != null) {
            return CapitalReservationService.Decision.reject(CONFIG_INVALID, "감시 임대 설정 무효 — 회원을 판정할 수 없어 신규 매수 거절: " + c.problem());
        }
        String target = kind + ":" + sessionId;
        if (!c.members().contains(target)) {
            return null;
        }
        long now = clock.getAsLong();
        synchronized (this) {
            Lease l = leases.get(target);
            if (l == null) {
                return CapitalReservationService.Decision.reject(ABSENT, "감시 임대 없음(" + stage + ") — " + target + " 신규 매수 거절");
            }
            if (!l.bootId().equals(productBootId) || !l.holder().equals(c.holder()) || now - l.expiresNanos() >= 0) {
                return CapitalReservationService.Decision.reject(EXPIRED, "감시 임대 만료·무효(" + stage + ") — " + target + " 신규 매수 거절");
            }
        }
        return null;
    }

    /**
     * 규칙 지문용 안정 값 — 회원이면 {@code "REQUIRED"}, 설정 무효면 {@code "CONFIG_INVALID"}, 비활성·회원 밖은 {@code null}(키 없음).
     * 임대 상태·holder·기동 ID 는 넣지 않는다.
     */
    public String fingerprintRule(String kind, Long sessionId) {
        Config c = config();
        if (!c.enabled()) return null;
        if (c.problem() != null) return "CONFIG_INVALID";
        return c.members().contains(kind + ":" + sessionId) ? "REQUIRED" : null;
    }

    // ── 부여·갱신 ─────────────────────────────────────────────────────────────

    public RenewResult renew(RenewRequest r) {
        Config c = config();
        String target = r.target();
        if (!c.enabled()) {
            return RenewResult.fail(target, DISABLED, "감시 임대 비활성");
        }
        if (c.problem() != null) {
            return failed(target, CONFIG_INVALID, "감시 임대 설정 무효");
        }
        if (target == null || !c.members().contains(target)) {
            return RenewResult.fail(target, NOT_MEMBER, "회원이 아닌 대상");   // 회원 밖 대상은 실패 기록을 만들지 않는다
        }
        if (r.ttlSeconds() < 1 || r.ttlSeconds() > TTL_MAX_SECONDS) {
            return failed(target, TTL_INVALID, "TTL 은 1~" + TTL_MAX_SECONDS + "초 정수");
        }
        if (r.holder() == null || !r.holder().equals(c.holder())) {
            return failed(target, HOLDER_MISMATCH, "holder 불일치");
        }
        if (r.productBootId() == null || !BOOT.matcher(r.productBootId()).matches() || !r.productBootId().equals(productBootId)) {
            return failed(target, BOOT_MISMATCH, "productBootId 불일치 — 현재 기동이 아님");
        }
        if (r.pin() == null || !MessageDigest.isEqual(r.pin().getBytes(StandardCharsets.UTF_8), c.reviewPin().getBytes(StandardCharsets.UTF_8))) {
            return failed(target, PIN_MISMATCH, "검토 핀 불일치");
        }
        boolean live;
        synchronized (this) {
            Lease l = leases.get(target);
            live = l != null && now() - l.expiresNanos() < 0;
            if (live && !l.holder().equals(r.holder())) {
                return failedLocked(target, HELD_BY_OTHER, "다른 holder 의 살아 있는 임대");
            }
        }
        // DB 검사 — 모니터 밖. 실패·예외는 임대를 바꾸지 않는다.
        String dbProblem;
        try {
            dbProblem = live ? renewProblem(target, c.graceSeconds()) : grantProblem(target);
        } catch (RuntimeException e) {
            log.error("🔴 감시 임대 DB 검사 실패 — 부여·연장 없음 ({}): {}", target, e.toString());
            return failed(target, live ? SETTLEMENT_STALE : NOT_QUIET, "DB 검사 실패 — 부여·연장 없음");
        }
        if (dbProblem != null) {
            String code = dbProblem.startsWith("TARGET") ? TARGET_INVALID : live ? SETTLEMENT_STALE : NOT_QUIET;
            return failed(target, code, dbProblem);
        }
        synchronized (this) {
            long now = now();
            Lease cur = leases.get(target);
            boolean curLive = cur != null && now - cur.expiresNanos() < 0;
            if (curLive && !cur.holder().equals(r.holder())) {
                return failedLocked(target, HELD_BY_OTHER, "다른 holder 의 살아 있는 임대");
            }
            if (!curLive && live) {
                // 검사 사이에 기한이 지났다 — 최초 부여 조건(조용함)을 보지 않았으므로 되살리지 않는다.
                return failedLocked(target, EXPIRED, "검사 중 임대 만료 — 최초 부여 조건으로 다시 요청");
            }
            long expires = now + r.ttlSeconds() * 1_000_000_000L;
            Lease next = curLive
                    ? new Lease(cur.holder(), cur.bootId(), cur.grantedNanos(), expires, now, cur.renewCount() + 1)
                    : new Lease(r.holder(), productBootId, now, expires, now, 0);
            leases.put(target, next);
            consecutiveFailures.remove(target);
            lastFailureCode.remove(target);
            if (!curLive) {
                log.info("감시 임대 최초 부여: {} holder={} ttl={}s productBootId={}", target, r.holder(), r.ttlSeconds(), productBootId);
            }
            return new RenewResult(true, null, curLive ? "갱신" : "최초 부여", target, !curLive, r.ttlSeconds() * 1000L);
        }
    }

    private long now() {
        return clock.getAsLong();
    }

    private RenewResult failed(String target, String code, String message) {
        synchronized (this) {
            return failedLocked(target, code, message);
        }
    }

    private RenewResult failedLocked(String target, String code, String message) {
        int n = consecutiveFailures.merge(target, 1, Integer::sum);
        lastFailureCode.put(target, code);
        log.warn("🟠 감시 임대 부여·갱신 거절 {}회 연속 ({}): {} — {} (기존 기한 유지·연장 없음)", n, target, code, message);
        return RenewResult.fail(target, code, message);
    }

    private static final String NOT_TERMINAL_ORDER = "(state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE";

    /** 최초 부여 — 대상이 실자금 세션이고 조용한가. 문제 없으면 {@code null}. */
    String grantProblem(String target) {
        String[] kv = target.split(":");
        String kind = kv[0];
        long id = Long.parseLong(kv[1]);
        String t = targetProblem(kind, id);
        if (t != null) return t;
        Long active = jdbc.queryForObject("SELECT count(*) FROM \"order\" WHERE session_kind = ? AND session_id = ? AND ("
                + NOT_TERMINAL_ORDER + " OR fill_accounting_pending)", Long.class, kind, id);
        Long cleanup = jdbc.queryForObject("SELECT count(*) FROM position_cleanup WHERE session_kind = ? AND session_id = ? AND done_at IS NULL",
                Long.class, kind, id);
        Long positions = jdbc.queryForObject("SELECT count(*) FROM position WHERE session_kind = ? AND session_id = ? AND "
                + "(status IN ('OPEN','CLOSED')) IS NOT TRUE", Long.class, kind, id);
        if (nz(active) + nz(cleanup) + nz(positions) != 0) {
            return "조용하지 않음 — 미종결/회계 대기 주문 " + nz(active) + ", 정리 대기 " + nz(cleanup) + ", OPEN/CLOSED 밖 포지션 " + nz(positions);
        }
        return null;
    }

    /** 갱신 — 정상 진행은 허용, 유예를 넘긴 미종결·정산 대기와 판정 불가 포지션은 거절. 문제 없으면 {@code null}. */
    String renewProblem(String target, int grace) {
        String[] kv = target.split(":");
        String kind = kv[0];
        long id = Long.parseLong(kv[1]);
        String t = targetProblem(kind, id);
        if (t != null) return t;
        // 기준 시각은 DB 시계(행 시각과 같은 시계)에서 읽는다 — 앱 벽시계와 섞지 않는다.
        java.sql.Timestamp dbNow = jdbc.queryForObject("SELECT CURRENT_TIMESTAMP", java.sql.Timestamp.class);
        java.sql.Timestamp cutoff = java.sql.Timestamp.from(dbNow.toInstant().minusSeconds(grace));
        Long staleOrders = jdbc.queryForObject("SELECT count(*) FROM \"order\" WHERE session_kind = ? AND session_id = ? AND ("
                + NOT_TERMINAL_ORDER + " OR fill_accounting_pending) AND (created_at IS NULL OR created_at < ?)",
                Long.class, kind, id, cutoff);
        Long staleCleanup = jdbc.queryForObject("SELECT count(*) FROM position_cleanup WHERE session_kind = ? AND session_id = ? AND done_at IS NULL"
                + " AND (pending_at IS NULL OR pending_at < ?)", Long.class, kind, id, cutoff);
        Long badPositions = jdbc.queryForObject("SELECT count(*) FROM position WHERE session_kind = ? AND session_id = ? AND ("
                + "(status IN ('OPEN','CLOSING','CLOSED')) IS NOT TRUE OR (status = 'CLOSING' AND (closing_at IS NULL OR closing_at < ?)))",
                Long.class, kind, id, cutoff);
        if (nz(staleOrders) + nz(staleCleanup) + nz(badPositions) != 0) {
            return "정산 유예 초과 — 미종결/회계 대기 주문 " + nz(staleOrders) + ", 정리 대기 " + nz(staleCleanup) + ", 판정 불가/오래된 CLOSING 포지션 " + nz(badPositions);
        }
        return null;
    }

    private String targetProblem(String kind, long id) {
        List<String> mode = "DYNAMIC".equals(kind)
                ? jdbc.queryForList("SELECT trading_mode FROM dynamic_session WHERE id = ?", String.class, id)
                : jdbc.queryForList("SELECT session_type FROM live_trading_session WHERE id = ?", String.class, id);
        if (mode.size() != 1 || !"REAL".equals(mode.get(0))) {
            return "TARGET 세션 없음 또는 실자금 아님";
        }
        return null;
    }

    private static long nz(Long v) {
        return v == null ? 0 : v;
    }

    // ── 조회 (비밀값 없음, 임대를 만들지 않음) ─────────────────────────────────

    public Map<String, Object> view() {
        Config c = config();
        Map<String, Object> v = new LinkedHashMap<>();
        v.put("enabled", c.enabled());
        v.put("configValid", c.enabled() && c.problem() == null);
        v.put("configProblem", c.problem());
        v.put("productBootId", productBootId);
        v.put("ttlMaxSeconds", TTL_MAX_SECONDS);
        v.put("holder", c.holder());
        v.put("settleGraceSeconds", c.problem() == null && c.enabled() ? c.graceSeconds() : null);
        List<Map<String, Object>> targets = new ArrayList<>();
        long now = now();
        synchronized (this) {
            for (String m : c.members()) {
                Map<String, Object> t = new LinkedHashMap<>();
                Lease l = leases.get(m);
                boolean valid = l != null && l.bootId().equals(productBootId) && now - l.expiresNanos() < 0;
                t.put("target", m);
                t.put("valid", valid);
                t.put("leaseHolder", l != null ? l.holder() : null);
                t.put("remainingMillis", valid ? (l.expiresNanos() - now) / 1_000_000L : 0L);
                t.put("renewCount", l != null ? l.renewCount() : null);
                t.put("consecutiveFailures", consecutiveFailures.getOrDefault(m, 0));
                t.put("lastFailureCode", lastFailureCode.get(m));
                targets.add(t);
            }
        }
        v.put("targets", Collections.unmodifiableList(targets));
        return v;
    }
}
