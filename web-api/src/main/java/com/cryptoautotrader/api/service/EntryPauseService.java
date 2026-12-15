package com.cryptoautotrader.api.service;

import com.fasterxml.jackson.annotation.JsonInclude;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.sql.Timestamp;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.List;

/**
 * <b>FD01 실자금 신규 진입 일시중지 상태 관리</b> (2026-12-15, Flyway V99 {@code entry_pause_state}).
 *
 * <h3>설계 원칙</h3>
 * <ul>
 *   <li><b>신규 매수만 차단</b>: 실자금({@code LIVE}·{@code DYNAMIC})의 신규 매수 경로({@link CapitalReservationService#reserveForBuy}
 *       및 신호 사전 확인)만 막는다. 기존 보유 포지션의 손절·트레일링·시간초과 청산·수동 정지·주문 추적과
 *       모의투자({@code PAPER}) 세션은 일절 막지 않는다.</li>
 *   <li><b>JPA 엔티티 미사용(네이티브 JDBC 직접 조회)</b>: 운영 {@code ddl-auto: validate} 충돌과 같은 트랜잭션 내
 *       JPA 1차 캐시(낡은 {@code paused=false} 재사용)를 원천 차단한다. 조회 시 {@code FOR UPDATE}를 걸지 않아
 *       {@code REQUIRES_NEW} 자동 일시중지 쓰기와 교착이 발생하지 않는다.</li>
 *   <li><b>Fail-Closed</b>: 단일 상태 행({@code id=1})이 없거나 조회 실패 시 신규 진입을 승인하지 않는다.</li>
 *   <li><b>순환 참조 금지</b>: 이 빈은 {@link PoolLossGuard}나 {@link CapitalReservationService}에 의존하지 않는다.</li>
 * </ul>
 */
@Slf4j
@Service
public class EntryPauseService {

    public static final String CODE_ENTRY_PAUSED = "ENTRY_PAUSED";
    public static final String SOURCE_MANUAL = "MANUAL";
    public static final String SOURCE_CALENDAR_MONTH_LOSS = "CALENDAR_MONTH_LOSS";
    public static final int MAX_REASON_LENGTH = 500;
    public static final int MAX_ACTOR_LENGTH = 100;
    public static final ZoneId KST = ZoneId.of("Asia/Seoul");

    private static final DateTimeFormatter YEAR_MONTH_FMT = DateTimeFormatter.ofPattern("yyyy-MM");
    private static final String DEFAULT_OPERATOR = "operator";
    private static final String SYSTEM_CALENDAR_ACTOR = "SYSTEM_CALENDAR_MONTH_LOSS";

    /**
     * 외부 API 및 상태 표시용 응답 모델 — 프런트엔드 {@code EntryPauseStatus} 계약과 1:1 일치한다.
     * null 필드 생략 설정 변경에도 계약이 깨지지 않도록 {@code ALWAYS}를 명시한다.
     */
    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record Status(
            boolean paused,
            String reason,
            String source,
            String updatedBy,
            Instant updatedAt
    ) {}

    /** 내부 저장 행 표현({@code suppressedMonthKst} 포함). */
    private record StateRow(
            boolean paused,
            String reason,
            String source,
            String updatedBy,
            Instant updatedAt,
            String suppressedMonthKst
    ) {
        Status toStatus() {
            return new Status(paused, reason, source, updatedBy, updatedAt);
        }
    }

    private final JdbcTemplate jdbcTemplate;

    @Autowired(required = false)
    private TelegramNotificationService telegramService;

    public EntryPauseService(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 현재 일시중지 상태를 DB에서 직접 조회한다.
     * 상태 행({@code id=1})이 없으면 {@link IllegalStateException}을 던진다(fail-closed).
     */
    public Status currentStatus() {
        return readRowOrThrow().toStatus();
    }

    /**
     * {@link CapitalReservationService#reserveForBuy} 전용 판정 — 승인 통과면 {@code null}, 차단이면 거절 {@link CapitalReservationService.Decision}.
     *
     * <p>네이티브 JDBC SELECT로 항상 최신 커밋 값을 읽으며, 상태 행이 없거나 DB 오류가 발생하면
     * 예외 또는 거절로 트랜잭션을 되돌린다(fail-closed).</p>
     *
     * @param stage 판정 단계 라벨(예: {@code "잠금 뒤"}, {@code "차감 직전"})
     * @return 차단이면 거절 {@link CapitalReservationService.Decision}, 허용이면 {@code null}
     */
    public CapitalReservationService.Decision checkForEntry(String stage) {
        StateRow row = readRowOrNull();
        if (row == null) {
            String msg = "신규 진입 일시중지 상태 행(entry_pause_state id=1)이 없어 실자금 신규 매수를 거절한다 (" + stage + ")";
            log.error("🔴 [FD01] {}", msg);
            return CapitalReservationService.Decision.reject(CODE_ENTRY_PAUSED, msg);
        }
        if (!row.paused()) {
            return null;
        }
        return CapitalReservationService.Decision.reject(CODE_ENTRY_PAUSED, formatBlockReason(row, stage));
    }

    /**
     * 신호 평가 단계(LIVE·DYNAMIC)의 읽기 전용 사전 확인 — 차단 상태면 사유 문자열, 허용이면 {@code null}.
     *
     * <p>예약 트랜잭션에 들어가 빈 슬롯 포지션을 만들었다 되돌리거나 {@code ENTRY_REJECTED} 포지션 행을
     * 매 틱 누적하지 않도록 앞단에서 조기 차단한다. 상태 행 누락·조회 실패 시도 fail-closed로 차단 사유를 반환한다.</p>
     */
    public String preCheckBlockReason() {
        try {
            StateRow row = readRowOrNull();
            if (row == null) {
                log.error("🔴 [FD01] entry_pause_state(id=1) 행 누락 — 신호 사전 확인에서 신규 진입 차단");
                return "신규 진입 일시중지 상태 확인 불가(행 누락) — 실자금 신규 매수 차단";
            }
            return row.paused() ? formatBlockReason(row, "사전 확인") : null;
        } catch (RuntimeException e) {
            log.error("🔴 [FD01] entry_pause_state 조회 실패 — fail-closed로 신규 진입 차단: {}", e.getMessage());
            return "신규 진입 일시중지 상태 조회 실패 — 실자금 신규 매수 차단";
        }
    }

    /**
     * 운영자 수동 신규 진입 일시중지(ON). 기존 보유의 손절·청산·추적은 유지된다.
     *
     * @param reason    일시중지 사유 (필수, 앞뒤 공백 제거 후 1~500자)
     * @param updatedBy 설정자 (생략 시 {@code "operator"})
     * @return 갱신된 최신 상태
     */
    @Transactional
    public Status pauseManual(String reason, String updatedBy) {
        String normalizedReason = requireReason(reason);
        String actor = normalizeActor(updatedBy, DEFAULT_OPERATOR);
        Instant now = Instant.now();

        // 같은 달에 이미 달력월 손실 자동 중단을 수동 재개해 둔 억제 기록(suppressed_month_kst)은 유지한다.
        // 다음 달(KST)이 되면 suppressed_month_kst <> currentMonthKst 조건으로 자동 재무장된다.
        int updated = jdbcTemplate.update(
                "UPDATE entry_pause_state "
                        + "SET paused = TRUE, reason = ?, source = ?, updated_by = ?, updated_at = ? "
                        + "WHERE id = 1",
                normalizedReason, SOURCE_MANUAL, actor, Timestamp.from(now));
        if (updated != 1) {
            throw new IllegalStateException("entry_pause_state(id=1) 행이 없어 일시중지를 저장할 수 없습니다.");
        }
        log.warn("🛑 [FD01] 운영자 신규 진입 일시중지 활성화: actor={} reason={}", actor, normalizedReason);
        notifyTelegramAfterCommit(String.format(
                "🛑 [실거래 신규 진입 일시중지] 운영자(%s) 수동 활성화 — 사유: %s (LIVE·DYNAMIC 신규 매수만 차단, 기존 보유 손절·청산·추적은 유지)",
                actor, normalizedReason));
        return new Status(true, normalizedReason, SOURCE_MANUAL, actor, now);
    }

    /**
     * 운영자 수동 신규 진입 재개(OFF).
     *
     * <p>달력월 손실 한도({@link #SOURCE_CALENDAR_MONTH_LOSS})로 자동 중단된 상태를 같은 달 안에 수동 재개하면,
     * 현재 KST 연월({@code YYYY-MM})을 {@code suppressed_month_kst}에 기록해 1분 스냅숏·다음 매수 판정이
     * 운영자 의도를 덮어쓰고 즉시 재잠금하지 않도록 한다. 다음 달(KST)이 되면 자동으로 다시 감시한다.</p>
     *
     * @param reason    재개 사유 (선택, 최대 500자)
     * @param updatedBy 재개 주체 (생략 시 {@code "operator"})
     * @param now       현재 시각 (테스트 주입 가능)
     * @return 갱신된 최신 상태
     */
    @Transactional
    public Status resume(String reason, String updatedBy, Instant now) {
        String normalizedReason = optionalReason(reason);
        String actor = normalizeActor(updatedBy, DEFAULT_OPERATOR);
        Instant ts = now != null ? now : Instant.now();
        StateRow prev = readRowOrThrow();

        String nextSuppressedMonth = prev.suppressedMonthKst();
        if (prev.paused() && SOURCE_CALENDAR_MONTH_LOSS.equals(prev.source())) {
            nextSuppressedMonth = yearMonthKst(ts);
        }

        int updated = jdbcTemplate.update(
                "UPDATE entry_pause_state "
                        + "SET paused = FALSE, reason = ?, source = NULL, updated_by = ?, updated_at = ?, suppressed_month_kst = ? "
                        + "WHERE id = 1",
                normalizedReason, actor, Timestamp.from(ts), nextSuppressedMonth);
        if (updated != 1) {
            throw new IllegalStateException("entry_pause_state(id=1) 행이 없어 재개 상태를 저장할 수 없습니다.");
        }
        log.warn("▶️ [FD01] 운영자 신규 진입 재개: actor={} prevSource={} suppressedMonth={} reason={}",
                actor, prev.source(), nextSuppressedMonth, normalizedReason);
        notifyTelegramAfterCommit(String.format(
                "▶️ [실거래 신규 진입 재개] 운영자(%s) 재개 처리%s%s",
                actor,
                normalizedReason != null ? " — 사유: " + normalizedReason : "",
                nextSuppressedMonth != null && SOURCE_CALENDAR_MONTH_LOSS.equals(prev.source())
                        ? " (해당 달력월 " + nextSuppressedMonth + " 자동 재잠금 억제, 다음 달 자동 복구)"
                        : ""));
        return new Status(false, normalizedReason, null, actor, ts);
    }

    /**
     * 달력월(KST) 손실 한도 도달 시 별도 트랜잭션({@code REQUIRES_NEW})으로 영구 일시중지를 활성화한다.
     *
     * <p>조건부 UPDATE({@code WHERE id = 1 AND paused = FALSE AND (suppressed_month_kst IS NULL OR suppressed_month_kst <> ?)})로
     * 이미 수동({@code MANUAL}) 일시중지 중인 상태를 덮어쓰지 않으며, 같은 달에 운영자가 명시적으로 재개한 경우
     * 재잠금하지 않는다. 바깥 예약 트랜잭션이 {@code ReservationRejected}로 롤백돼도 이 기록은 유지된다.</p>
     *
     * @param reason 한도 도달 상세 사유 (500자 초과 시 자동 절삭)
     * @param now    판정 기준 시각
     * @return 이번 호출로 실제로 {@code paused=FALSE -> TRUE} 전환되었으면 {@code true}, 이미 중단/억제 상태였으면 {@code false}
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public boolean activateCalendarMonthPause(String reason, Instant now) {
        Instant ts = now != null ? now : Instant.now();
        String monthKst = yearMonthKst(ts);
        String truncatedReason = truncateReason(reason);

        int updated = jdbcTemplate.update(
                "UPDATE entry_pause_state "
                        + "SET paused = TRUE, reason = ?, source = ?, updated_by = ?, updated_at = ? "
                        + "WHERE id = 1 AND paused = FALSE "
                        + "AND (suppressed_month_kst IS NULL OR suppressed_month_kst <> ?)",
                truncatedReason, SOURCE_CALENDAR_MONTH_LOSS, SYSTEM_CALENDAR_ACTOR, Timestamp.from(ts), monthKst);
        if (updated == 1) {
            log.error("🔴 [FD01] 달력월({}) 손실 한도 도달 — 실자금 신규 진입 영구 일시중지 활성화 (월 경계 유지): {}",
                    monthKst, truncatedReason);
            return true;
        }
        return false;
    }

    /**
     * 운영자가 현재 KST 연월의 달력월 손실 자동 중단을 명시적으로 수동 재개했는지 확인한다.
     */
    public boolean isCalendarMonthSuppressed(Instant now) {
        StateRow row = readRowOrNull();
        if (row == null || row.suppressedMonthKst() == null) {
            return false;
        }
        return yearMonthKst(now != null ? now : Instant.now()).equals(row.suppressedMonthKst());
    }

    /** KST 기준 {@code YYYY-MM} 문자열을 반환한다. */
    public static String yearMonthKst(Instant instant) {
        return YEAR_MONTH_FMT.format(ZonedDateTime.ofInstant(instant, KST));
    }

    /** 테스트 격리용 초기화 — H2 공유 DB에서 시험 간 일시중지 상태 오염을 방지한다. */
    public void resetForTest() {
        jdbcTemplate.update(
                "UPDATE entry_pause_state "
                        + "SET paused = FALSE, reason = NULL, source = NULL, updated_by = NULL, updated_at = NULL, suppressed_month_kst = NULL "
                        + "WHERE id = 1");
    }

    // ── 내부 유틸 ────────────────────────────────────────────────────────────

    private StateRow readRowOrThrow() {
        StateRow row = readRowOrNull();
        if (row == null) {
            throw new IllegalStateException("entry_pause_state(id=1) 행을 찾을 수 없습니다.");
        }
        return row;
    }

    private StateRow readRowOrNull() {
        List<StateRow> rows = jdbcTemplate.query(
                "SELECT paused, reason, source, updated_by, updated_at, suppressed_month_kst "
                        + "FROM entry_pause_state WHERE id = 1",
                (rs, rowNum) -> {
                    Timestamp ts = rs.getTimestamp("updated_at");
                    return new StateRow(
                            rs.getBoolean("paused"),
                            rs.getString("reason"),
                            rs.getString("source"),
                            rs.getString("updated_by"),
                            ts != null ? ts.toInstant() : null,
                            rs.getString("suppressed_month_kst"));
                });
        return rows.isEmpty() ? null : rows.get(0);
    }

    private static String formatBlockReason(StateRow row, String stage) {
        String sourceLabel = SOURCE_CALENDAR_MONTH_LOSS.equals(row.source())
                ? "달력월 손실 한도 자동 일시중지"
                : "운영자 신규 진입 일시중지";
        String detail = (row.reason() != null && !row.reason().isBlank()) ? row.reason() : "사유 미기재";
        return String.format("%s(%s) — %s (신규 매수만 차단, 기존 보유 손절·청산 유지)", sourceLabel, stage, detail);
    }

    private static String requireReason(String raw) {
        if (raw == null || raw.trim().isEmpty()) {
            throw new IllegalArgumentException("일시중지 사유는 필수입니다.");
        }
        String trimmed = raw.trim();
        if (trimmed.length() > MAX_REASON_LENGTH) {
            throw new IllegalArgumentException("사유는 " + MAX_REASON_LENGTH + "자 이하로 입력해야 합니다.");
        }
        return trimmed;
    }

    private static String optionalReason(String raw) {
        if (raw == null || raw.trim().isEmpty()) {
            return null;
        }
        String trimmed = raw.trim();
        if (trimmed.length() > MAX_REASON_LENGTH) {
            throw new IllegalArgumentException("사유는 " + MAX_REASON_LENGTH + "자 이하로 입력해야 합니다.");
        }
        return trimmed;
    }

    private static String truncateReason(String raw) {
        if (raw == null || raw.isBlank()) {
            return "달력월(KST) 손실 한도 도달";
        }
        String trimmed = raw.trim();
        return trimmed.length() <= MAX_REASON_LENGTH ? trimmed : trimmed.substring(0, MAX_REASON_LENGTH);
    }

    private static String normalizeActor(String raw, String fallback) {
        if (raw == null || raw.trim().isEmpty()) {
            return fallback;
        }
        String trimmed = raw.trim();
        return trimmed.length() <= MAX_ACTOR_LENGTH ? trimmed : trimmed.substring(0, MAX_ACTOR_LENGTH);
    }

    /**
     * 활성 트랜잭션이 있으면 커밋 확정 후에만 텔레그램 알림을 발송해 롤백 시 거짓 알림을 막는다.
     */
    private void notifyTelegramAfterCommit(String message) {
        if (telegramService == null) {
            return;
        }
        if (TransactionSynchronizationManager.isActualTransactionActive()
                && TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    sendTelegramQuietly(message);
                }
            });
            return;
        }
        sendTelegramQuietly(message);
    }

    private void sendTelegramQuietly(String message) {
        try {
            telegramService.notifyLiveEmergency(message);
        } catch (Exception e) {
            log.warn("[FD01] 일시중지 상태 변경 텔레그램 알림 실패: {}", e.getMessage());
        }
    }
}
