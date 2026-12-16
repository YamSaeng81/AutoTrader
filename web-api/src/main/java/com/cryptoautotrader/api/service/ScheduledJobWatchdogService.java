package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.DailyHealthSnapshotRepository;
import com.cryptoautotrader.api.repository.TelegramNotificationLogRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.time.temporal.ChronoUnit;

/**
 * FD05 1차 — 일일 핵심 스케줄 작업의 무응답/누락 워치독.
 *
 * <p>감시 대상(모두 DB 영속 완료 근거 기반 — 메모리 오류 카운터에 의존하지 않는다):</p>
 * <ul>
 *   <li><b>05:00 KST 아침 텔레그램 브리핑</b> (유예 45분 → 05:45 KST 이후 판정):
 *       당일 {@code telegram_notification_log}에 {@code type='BRIEFING_DAILY'} 및 {@code success=true} 존재 여부</li>
 *   <li><b>08:30 KST 일일 운영 건전성 점검</b> (유예 30분 → 09:00 KST 이후 판정):
 *       당일 {@code daily_health_snapshot}에 {@code status='OK'} 존재 여부</li>
 * </ul>
 *
 * <p>운영 안전장치:</p>
 * <ul>
 *   <li>기본값은 비활성({@code app.watchdog.enabled=false})이며 운영 이력 누적 확인 후 환경변수로 단계 활성화한다.</li>
 *   <li>{@link ApplicationReadyEvent} 이후 {@code startupGraceMinutes}(기본 10분) 동안은 오탐 방지를 위해 판정을 보류한다.</li>
 *   <li>앱 기동 시각이 예정 시각 이후라면 🟡 재기동 경유 누락으로, 예정 시각 이전부터 기동 중이었다면 🔴 무응답 누락으로,
 *       당일 실패 흔적이 DB에 있으면 🔴 실패 미복구로 구분한다.</li>
 *   <li>중복 경보 억제는 {@code telegram_notification_log}의 날짜별 키({@code WD:BRIEFING:yyyy-MM-dd}, {@code WD:HEALTH:yyyy-MM-dd})로
 *       영속 판정해 재기동 간에도 중복 발송하지 않으며, 텔레그램 장애로 계속 실패하더라도 일 최대 {@value #MAX_DAILY_ATTEMPTS_PER_KEY}회로 제한한다.</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class ScheduledJobWatchdogService {

    static final ZoneId KST = ZoneId.of("Asia/Seoul");
    static final long BRIEFING_GRACE_MINUTES = 45L;
    static final long HEALTH_CHECK_GRACE_MINUTES = 30L;
    static final long MAX_DAILY_ATTEMPTS_PER_KEY = 3L;

    private static final DateTimeFormatter KST_DATETIME_FMT =
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss").withZone(KST);
    private static final DateTimeFormatter KST_TIME_FMT =
            DateTimeFormatter.ofPattern("HH:mm").withZone(KST);

    private final DailyHealthSnapshotRepository snapshotRepository;
    private final TelegramNotificationLogRepository telegramLogRepository;
    private final TelegramNotificationService telegramNotificationService;

    @Value("${app.watchdog.enabled:false}")
    private boolean enabled;

    @Value("${app.watchdog.startup-grace-minutes:10}")
    private long startupGraceMinutes;

    private volatile Clock clock = Clock.system(KST);
    private volatile Instant readyAt = Instant.now();

    @EventListener(ApplicationReadyEvent.class)
    void onApplicationReady() {
        this.readyAt = Instant.now(clock);
        log.info("[Watchdog] 앱 기동 완료 시각 기록: {} KST (enabled={}, startupGraceMin={})",
                KST_DATETIME_FMT.format(readyAt), enabled, startupGraceMinutes);
    }

    /** 10분 간격 점검 (최초 기동 후 10분 대기 + 내부 startupGraceMinutes 이중 유예) */
    @Scheduled(fixedDelay = 600_000L, initialDelay = 600_000L)
    public void checkScheduledJobs() {
        checkScheduledJobsAt(Instant.now(clock));
    }

    /**
     * 지정 시각 기준으로 당일 핵심 스케줄 작업 2종의 완료 근거를 점검하고 누락·미복구 시 경보를 발송한다.
     *
     * @param now 평가 기준 시각(UTC Instant, 내부에서 Asia/Seoul 일자로 환산)
     */
    void checkScheduledJobsAt(Instant now) {
        if (!enabled) {
            return;
        }
        if (Duration.between(readyAt, now).compareTo(Duration.ofMinutes(startupGraceMinutes)) < 0) {
            log.debug("[Watchdog] 기동 유예({}분) 중 — 점검 보류", startupGraceMinutes);
            return;
        }

        LocalDate todayKst = now.atZone(KST).toLocalDate();
        Instant dayStartUtc = todayKst.atStartOfDay(KST).toInstant();

        checkMorningBriefing(now, todayKst, dayStartUtc);
        checkDailyHealthCheck(now, todayKst, dayStartUtc);
    }

    private void checkMorningBriefing(Instant now, LocalDate todayKst, Instant dayStartUtc) {
        Instant scheduledAt = todayKst.atTime(5, 0).atZone(KST).toInstant();
        Instant deadline = scheduledAt.plus(BRIEFING_GRACE_MINUTES, ChronoUnit.MINUTES);
        if (now.isBefore(deadline)) {
            return;
        }

        boolean completed = telegramLogRepository.existsByTypeAndSuccessAndSentAtGreaterThanEqual(
                TelegramNotificationService.BRIEFING_DAILY, true, dayStartUtc);
        if (completed) {
            return;
        }

        String dedupeKey = "WD:BRIEFING:" + todayKst;
        if (isAlreadyAlertedOrExhausted(dayStartUtc, dedupeKey)) {
            return;
        }

        boolean hasFailedAttempt = telegramLogRepository.existsByTypeAndSuccessAndSentAtGreaterThanEqual(
                TelegramNotificationService.BRIEFING_DAILY, false, dayStartUtc);
        MissCause cause = classifyCause(hasFailedAttempt, scheduledAt);
        String msg = buildAlertMessage(
                "05:00 아침 텔레그램 브리핑",
                "05:00 KST",
                "05:45 KST",
                cause,
                dedupeKey,
                now);
        log.warn("[Watchdog] 아침 브리핑 누락/미복구 감지 (cause={}, key={})", cause, dedupeKey);
        telegramNotificationService.notifyWatchdogAlert(msg);
    }

    private void checkDailyHealthCheck(Instant now, LocalDate todayKst, Instant dayStartUtc) {
        Instant scheduledAt = todayKst.atTime(8, 30).atZone(KST).toInstant();
        Instant deadline = scheduledAt.plus(HEALTH_CHECK_GRACE_MINUTES, ChronoUnit.MINUTES);
        if (now.isBefore(deadline)) {
            return;
        }

        boolean completedOk = snapshotRepository.existsByStatusAndTriggerSourceAndCheckedAtGreaterThanEqual(
                OperationalHealthCheckService.STATUS_OK,
                OperationalHealthCheckService.TRIGGER_SCHEDULED,
                dayStartUtc);
        if (completedOk) {
            return;
        }

        String dedupeKey = "WD:HEALTH:" + todayKst;
        if (isAlreadyAlertedOrExhausted(dayStartUtc, dedupeKey)) {
            return;
        }

        boolean hasFailedSnapshot = snapshotRepository.existsByTriggerSourceAndCheckedAtGreaterThanEqual(
                OperationalHealthCheckService.TRIGGER_SCHEDULED, dayStartUtc);
        MissCause cause = classifyCause(hasFailedSnapshot, scheduledAt);
        String msg = buildAlertMessage(
                "08:30 일일 운영 건전성 점검",
                "08:30 KST",
                "09:00 KST",
                cause,
                dedupeKey,
                now);
        log.warn("[Watchdog] 일일 건전성 점검 누락/미복구 감지 (cause={}, key={})", cause, dedupeKey);
        telegramNotificationService.notifyWatchdogAlert(msg);
    }

    private boolean isAlreadyAlertedOrExhausted(Instant dayStartUtc, String dedupeKey) {
        if (telegramLogRepository.existsByTypeAndSuccessAndSentAtGreaterThanEqualAndMessageTextContaining(
                TelegramNotificationService.WATCHDOG_ALERT, true, dayStartUtc, dedupeKey)) {
            return true;
        }
        long attempts = telegramLogRepository.countByTypeAndSentAtGreaterThanEqualAndMessageTextContaining(
                TelegramNotificationService.WATCHDOG_ALERT, dayStartUtc, dedupeKey);
        if (attempts >= MAX_DAILY_ATTEMPTS_PER_KEY) {
            log.warn("[Watchdog] 당일 경보 시도 상한({}회) 도달 — 추가 발송 억제 (key={})",
                    MAX_DAILY_ATTEMPTS_PER_KEY, dedupeKey);
            return true;
        }
        return false;
    }

    private MissCause classifyCause(boolean hasFailedRecord, Instant scheduledAt) {
        if (hasFailedRecord) {
            return MissCause.FAILED_UNRECOVERED;
        }
        if (readyAt.isAfter(scheduledAt)) {
            return MissCause.RESTART_SKIPPED;
        }
        return MissCause.SILENT_MISS;
    }

    private String buildAlertMessage(String jobName, String scheduledLabel, String deadlineLabel,
                                     MissCause cause, String dedupeKey, Instant now) {
        String header = switch (cause) {
            case FAILED_UNRECOVERED -> "🔴 *스케줄 작업 실패 미복구*";
            case RESTART_SKIPPED    -> "🟡 *스케줄 작업 재기동 경유 누락*";
            case SILENT_MISS        -> "🔴 *스케줄 작업 무응답 누락*";
        };
        String detail = switch (cause) {
            case FAILED_UNRECOVERED -> "실행 실패 기록이 있으나 이후 정상 완료 이력이 없습니다";
            case RESTART_SKIPPED    -> String.format("앱 기동 시각(%s KST)이 예정 시각(%s) 이후라 자동 실행을 건너뛰었습니다",
                    KST_TIME_FMT.format(readyAt), scheduledLabel);
            case SILENT_MISS        -> String.format("앱이 예정 시각 이전(%s KST)부터 실행 중이었으나 유예 마감(%s)까지 완료 이력이 없습니다",
                    KST_TIME_FMT.format(readyAt), deadlineLabel);
        };
        return String.format(
                "%s\n\n" +
                "• 대상: `%s`\n" +
                "• 예정/마감: `%s` / `%s`\n" +
                "• 사유: %s\n" +
                "• 식별키: `%s`\n" +
                "• 확인 시각: `%s`",
                header, jobName, scheduledLabel, deadlineLabel, detail, dedupeKey, KST_DATETIME_FMT.format(now));
    }

    boolean isEnabled() {
        return enabled;
    }

    void setEnabledForTest(boolean enabled) {
        this.enabled = enabled;
    }

    void setStartupGraceMinutesForTest(long startupGraceMinutes) {
        this.startupGraceMinutes = startupGraceMinutes;
    }

    void setReadyAtForTest(Instant readyAt) {
        this.readyAt = readyAt;
    }

    void setClockForTest(Clock clock) {
        this.clock = clock;
    }

    enum MissCause {
        FAILED_UNRECOVERED,
        RESTART_SKIPPED,
        SILENT_MISS
    }
}
