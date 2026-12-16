package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.controller.BriefingController;
import com.cryptoautotrader.api.controller.HealthCheckController;
import com.cryptoautotrader.api.discord.DiscordWebhookClient;
import com.cryptoautotrader.api.dto.ApiResponse;
import com.cryptoautotrader.api.entity.DailyHealthSnapshotEntity;
import com.cryptoautotrader.api.entity.LiveTradingSessionEntity;
import com.cryptoautotrader.api.entity.PositionEntity;
import com.cryptoautotrader.api.entity.TelegramNotificationLogEntity;
import com.cryptoautotrader.api.llm.LlmResponse;
import com.cryptoautotrader.api.llm.LlmTask;
import com.cryptoautotrader.api.llm.LlmTaskRouter;
import com.cryptoautotrader.api.news.NewsAggregatorService;
import com.cryptoautotrader.api.report.AnalysisReport;
import com.cryptoautotrader.api.report.LogAnalyzerService;
import com.cryptoautotrader.api.report.MarketTrendScanner;
import com.cryptoautotrader.api.report.TelegramBriefingComposer;
import com.cryptoautotrader.api.report.TelegramBriefingScheduler;
import com.cryptoautotrader.api.repository.DailyHealthSnapshotRepository;
import com.cryptoautotrader.api.repository.DynamicSessionRepository;
import com.cryptoautotrader.api.repository.LiveTradingSessionRepository;
import com.cryptoautotrader.api.repository.OrderRepository;
import com.cryptoautotrader.api.repository.PositionRepository;
import com.cryptoautotrader.api.repository.TelegramNotificationLogRepository;
import com.cryptoautotrader.api.support.IntegrationTestBase;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.util.AopTestUtils;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.io.OutputStream;
import java.math.BigDecimal;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.Executor;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/**
 * FD05 1차 회귀·통합 테스트:
 * <ul>
 *   <li>운영 건전성 점검의 실행 상태(OK/FAILED)·출처(SCHEDULED/MANUAL)·별도 트랜잭션(REQUIRES_NEW) 실패 스냅샷 및 텔레그램 경보</li>
 *   <li>아침 텔레그램 브리핑의 {@code BRIEFING_DAILY} 이력 기록·재시도·수동 동기 계약·스케줄러 비동기 오프로드</li>
 *   <li>일일 스케줄 작업 무응답/누락 워치독의 기본 OFF·기동 유예·원인 3종 구분·DB 기반 중복 억제</li>
 * </ul>
 */
class Fd05HealthBriefingWatchdogTest extends IntegrationTestBase {

    private static final ZoneId KST = ZoneId.of("Asia/Seoul");

    @Autowired private OperationalHealthCheckService healthCheckService;
    @Autowired private HealthCheckController healthCheckController;
    @Autowired private DailyHealthSnapshotRepository snapshotRepository;
    @Autowired private LiveTradingSessionRepository liveSessionRepository;
    @Autowired private DynamicSessionRepository dynamicSessionRepository;
    @Autowired private PositionRepository positionRepository;
    @Autowired private OrderRepository orderRepository;
    @Autowired private TelegramNotificationService telegramNotificationService;
    @Autowired private TelegramNotificationLogRepository telegramLogRepository;
    @Autowired private ScheduledJobWatchdogService watchdogService;
    @Autowired private PlatformTransactionManager transactionManager;
    @Autowired private JdbcTemplate jdbcTemplate;

    private Object originalTelegramExecutor;
    private boolean originalWatchdogEnabled;
    private long originalWatchdogGrace;
    private Instant originalWatchdogReadyAt;

    @BeforeEach
    void setUp() {
        cleanTables();
        TelegramNotificationService targetTelegram = AopTestUtils.getUltimateTargetObject(telegramNotificationService);
        originalTelegramExecutor = ReflectionTestUtils.getField(targetTelegram, "telegramExecutor");
        ReflectionTestUtils.setField(targetTelegram, "telegramExecutor", (Executor) Runnable::run);

        ScheduledJobWatchdogService targetWatchdog = AopTestUtils.getUltimateTargetObject(watchdogService);
        originalWatchdogEnabled = targetWatchdog.isEnabled();
        originalWatchdogGrace = (long) ReflectionTestUtils.getField(targetWatchdog, "startupGraceMinutes");
        originalWatchdogReadyAt = (Instant) ReflectionTestUtils.getField(targetWatchdog, "readyAt");
    }

    @AfterEach
    void tearDown() {
        TelegramNotificationService targetTelegram = AopTestUtils.getUltimateTargetObject(telegramNotificationService);
        ReflectionTestUtils.setField(targetTelegram, "telegramExecutor", originalTelegramExecutor);

        ScheduledJobWatchdogService targetWatchdog = AopTestUtils.getUltimateTargetObject(watchdogService);
        targetWatchdog.setEnabledForTest(originalWatchdogEnabled);
        targetWatchdog.setStartupGraceMinutesForTest(originalWatchdogGrace);
        targetWatchdog.setReadyAtForTest(originalWatchdogReadyAt);

        cleanTables();
    }

    private void cleanTables() {
        jdbcTemplate.update("DELETE FROM daily_health_snapshot");
        jdbcTemplate.update("DELETE FROM telegram_notification_log");
        orderRepository.deleteAll();
        positionRepository.deleteAll();
        liveSessionRepository.deleteAll();
        dynamicSessionRepository.deleteAll();
    }

    private static Instant kst(int year, int month, int day, int hour, int minute) {
        return LocalDate.of(year, month, day).atTime(hour, minute).atZone(KST).toInstant();
    }

    // ── 1. 신규 알림 유형 계약 ────────────────────────────────────────────────

    @Test
    @DisplayName("신규 3종 알림 유형은 30자 이내·'|' 미포함·RETRY_TYPES 편입 계약을 만족한다")
    void newTelegramAlertTypesContract() {
        for (String type : List.of(
                TelegramNotificationService.HEALTH_CHECK_ALERT,
                TelegramNotificationService.BRIEFING_DAILY,
                TelegramNotificationService.WATCHDOG_ALERT)) {
            assertThat(type.length()).as(type + " 길이").isLessThanOrEqualTo(30);
            assertThat(type).as(type + " 구분자 미포함").doesNotContain("|");
            assertThat(TelegramNotificationService.RETRY_TYPES).as(type + " 재시도 편입").contains(type);
        }
    }

    // ── 2. 건전성 점검: 자동/수동 출처 및 /history API 노출 ──────────────────

    @Test
    @DisplayName("건전성 점검 자동(SCHEDULED)과 수동(MANUAL) 출처가 분리 저장되고 /history에 status·errorType·triggerSource가 노출된다")
    void healthCheckTriggerSourceAndHistoryExposure() {
        healthCheckService.runDailyCheck();
        ApiResponse<Map<String, Object>> manualResp = healthCheckController.trigger();

        assertThat(manualResp.isSuccess()).isTrue();
        assertThat(manualResp.getData()).containsEntry("triggered", true)
                .containsEntry("status", "OK")
                .containsEntry("triggerSource", "MANUAL");

        ApiResponse<List<Map<String, Object>>> historyResp = healthCheckController.history(10);
        assertThat(historyResp.isSuccess()).isTrue();
        assertThat(historyResp.getData()).hasSize(2);
        assertThat(historyResp.getData())
                .extracting(m -> m.get("triggerSource"))
                .containsExactlyInAnyOrder("SCHEDULED", "MANUAL");
        assertThat(historyResp.getData())
                .allSatisfy(m -> {
                    assertThat(m.get("status")).isEqualTo("OK");
                    assertThat(m.get("errorType")).isNull();
                });
    }

    // ── 3. 건전성 점검 실패: REQUIRES_NEW 실패 스냅샷 + 텔레그램 경보 ─────────

    @Test
    @DisplayName("건전성 점검 예외 발생 시 바깥 트랜잭션 롤백과 무관하게 FAILED 스냅샷이 저장되고 HEALTH_CHECK_ALERT 경보가 남는다")
    void healthCheckFailurePersistsFailedSnapshotInNewTxAndAlertsTelegram() {
        DiscordWebhookClient mockDiscord = mock(DiscordWebhookClient.class);
        OperationalHealthCheckService failingService = new OperationalHealthCheckService(
                liveSessionRepository, dynamicSessionRepository, positionRepository, orderRepository,
                snapshotRepository, mockDiscord) {
            @Override
            Result check() {
                throw new IllegalStateException("DB 연결 일시 장애 | 테스트");
            }
        };
        ReflectionTestUtils.setField(failingService, "telegramNotificationService", telegramNotificationService);
        ReflectionTestUtils.setField(failingService, "transactionManager", transactionManager);

        // 바깥 트랜잭션을 강제 롤백해도 FAILED 스냅샷은 REQUIRES_NEW로 보존되어야 한다
        new TransactionTemplate(transactionManager).executeWithoutResult(status -> {
            DailyHealthSnapshotEntity failed = failingService.runManualCheck();
            assertThat(failed).isNotNull();
            assertThat(failed.getStatus()).isEqualTo("FAILED");
            assertThat(failed.getTriggerSource()).isEqualTo("MANUAL");
            assertThat(failed.getErrorType()).contains("IllegalStateException");
            status.setRollbackOnly();
        });

        List<DailyHealthSnapshotEntity> saved = snapshotRepository.findAll();
        assertThat(saved).hasSize(1);
        assertThat(saved.get(0).getStatus()).isEqualTo("FAILED");
        assertThat(saved.get(0).getTriggerSource()).isEqualTo("MANUAL");
        assertThat(saved.get(0).getErrorType()).startsWith("IllegalStateException:");
        assertThat(saved.get(0).isSequenceGapChecked()).isFalse();

        List<TelegramNotificationLogEntity> logs = telegramLogRepository.findAll();
        assertThat(logs).hasSize(1);
        assertThat(logs.get(0).getType()).isEqualTo(TelegramNotificationService.HEALTH_CHECK_ALERT);
        assertThat(logs.get(0).getSessionLabel()).isEqualTo("건전성점검");
        assertThat(logs.get(0).getMessageText()).contains("운영 건전성 점검 실행 실패").doesNotContain("|");
    }

    // ── 4. 건전성 점검 이상 감지: Discord 장애와 무관하게 텔레그램 알림 ───────

    @Test
    @DisplayName("건전성 이상 감지 시 Discord 전송이 예외를 던져도 Telegram HEALTH_CHECK_ALERT 경보는 독립적으로 기록된다")
    void healthCheckAnomalyAlertsTelegramEvenWhenDiscordFails() {
        LiveTradingSessionEntity session = liveSessionRepository.saveAndFlush(LiveTradingSessionEntity.builder()
                .sessionType("REAL")
                .strategyType("COMPOSITE_BREAKOUT")
                .coinPair("KRW-BTC")
                .timeframe("H1")
                .initialCapital(new BigDecimal("10000.00"))
                .availableKrw(new BigDecimal("2000.00"))
                .totalAssetKrw(new BigDecimal("10000.00"))
                .investRatio(new BigDecimal("0.8000"))
                .status("RUNNING")
                .maxHoldHours(0)
                .build());
        positionRepository.saveAndFlush(PositionEntity.builder()
                .coinPair("KRW-BTC").side("BUY")
                .entryPrice(new BigDecimal("90000000")).avgPrice(new BigDecimal("90000000"))
                .size(new BigDecimal("0.00008889")).investedKrw(new BigDecimal("8000"))
                .status("OPEN").sessionId(session.getId()).sessionKind("LIVE")
                .openedAt(Instant.now().minus(48, ChronoUnit.HOURS))
                .build());

        DiscordWebhookClient brokenDiscord = mock(DiscordWebhookClient.class);
        when(brokenDiscord.embed(anyString(), anyString(), anyInt())).thenThrow(new RuntimeException("Discord 장애"));

        OperationalHealthCheckService isolated = new OperationalHealthCheckService(
                liveSessionRepository, dynamicSessionRepository, positionRepository, orderRepository,
                snapshotRepository, brokenDiscord);
        ReflectionTestUtils.setField(isolated, "telegramNotificationService", telegramNotificationService);
        ReflectionTestUtils.setField(isolated, "transactionManager", transactionManager);

        DailyHealthSnapshotEntity snap = isolated.runManualCheck();
        assertThat(snap).isNotNull();
        assertThat(snap.getStatus()).isEqualTo("OK");
        assertThat(snap.getStuckPositionCount()).isEqualTo(1);

        List<TelegramNotificationLogEntity> logs = telegramLogRepository.findAll();
        assertThat(logs).hasSize(1);
        assertThat(logs.get(0).getType()).isEqualTo(TelegramNotificationService.HEALTH_CHECK_ALERT);
        assertThat(logs.get(0).getMessageText()).contains("무출구 고착 포지션");
    }

    // ── 5. 아침 브리핑: BRIEFING_DAILY 이력·재시도·수동 동기 계약 ─────────────

    @Test
    @DisplayName("아침 브리핑 수동 트리거는 BRIEFING_DAILY 3건을 재시도 경로로 동기 전송·기록하고 sent=true를 반환한다")
    void morningBriefingLogsThreeSectionsAndRetriesOnTransientFailure() throws Exception {
        List<Integer> statusScript = new CopyOnWriteArrayList<>(List.of(500, 200, 200, 200));
        AtomicInteger callIdx = new AtomicInteger();
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", exchange -> {
            int i = callIdx.getAndIncrement();
            int code = statusScript.get(Math.min(i, statusScript.size() - 1));
            byte[] out = (code == 200 ? "{\"ok\":true}" : "{\"ok\":false}").getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(code, out.length);
            try (OutputStream os = exchange.getResponseBody()) {
                os.write(out);
            }
        });
        server.start();

        try {
            TelegramNotificationService httpTelegram = new TelegramNotificationService(telegramLogRepository) {
                @Override
                boolean pause(long ms) {
                    return true; // 대기 생략
                }
            };
            ReflectionTestUtils.setField(httpTelegram, "botToken", "test-token");
            ReflectionTestUtils.setField(httpTelegram, "chatId", "test-chat");
            ReflectionTestUtils.setField(httpTelegram, "enabled", true);
            ReflectionTestUtils.setField(httpTelegram, "telegramApi",
                    "http://127.0.0.1:" + server.getAddress().getPort() + "/bot");
            ReflectionTestUtils.setField(httpTelegram, "requestTimeout", Duration.ofMillis(500));
            ReflectionTestUtils.setField(httpTelegram, "telegramExecutor", (Executor) Runnable::run);

            TelegramBriefingComposer composer = buildStubbedBriefingComposer(httpTelegram);
            BriefingController controller = new BriefingController(composer);

            ApiResponse<Map<String, Object>> resp = controller.triggerTelegramBriefing();

            assertThat(resp.isSuccess()).isTrue();
            assertThat(resp.getData()).containsEntry("sent", true).containsEntry("channel", "telegram");
            assertThat(callIdx.get()).as("첫 섹션 500 후 재시도 1회 포함 총 4회 HTTP 호출").isEqualTo(4);

            List<TelegramNotificationLogEntity> logs = telegramLogRepository.findAll();
            assertThat(logs).hasSize(3);
            assertThat(logs).allSatisfy(l -> {
                assertThat(l.getType()).isEqualTo(TelegramNotificationService.BRIEFING_DAILY);
                assertThat(l.isSuccess()).isTrue();
            });
            assertThat(logs).extracting(TelegramNotificationLogEntity::getSessionLabel)
                    .containsExactly("아침브리핑-시황", "아침브리핑-시스템", "아침브리핑-뉴스");
        } finally {
            server.stop(0);
        }
    }

    @Test
    @DisplayName("아침 브리핑 스케줄러는 taskExecutor로 작업을 오프로드하고 실행 중 중복 트리거를 차단한다")
    void morningBriefingSchedulerOffloadsAndPreventsOverlap() {
        TelegramBriefingComposer mockComposer = mock(TelegramBriefingComposer.class);
        when(mockComposer.sendMorningBriefingWithResult()).thenReturn(true);

        List<Runnable> submitted = new CopyOnWriteArrayList<>();
        TelegramBriefingScheduler scheduler = new TelegramBriefingScheduler(mockComposer);
        ReflectionTestUtils.setField(scheduler, "taskExecutor", (Executor) submitted::add);

        scheduler.sendMorningBriefing();
        scheduler.sendMorningBriefing(); // 첫 작업이 아직 끝나지 않았으므로 스킵되어야 함

        assertThat(submitted).as("taskScheduler 스레드에서는 즉시 반환되고 taskExecutor에 1건만 제출").hasSize(1);

        submitted.get(0).run();
        scheduler.sendMorningBriefing(); // 완료 후에는 다시 제출 가능
        assertThat(submitted).hasSize(2);
    }

    private TelegramBriefingComposer buildStubbedBriefingComposer(TelegramNotificationService telegram) {
        LogAnalyzerService logAnalyzer = mock(LogAnalyzerService.class);
        MarketTrendScanner trendScanner = mock(MarketTrendScanner.class);
        NewsAggregatorService newsAggregator = mock(NewsAggregatorService.class);
        LlmTaskRouter llmTaskRouter = mock(LlmTaskRouter.class);

        AnalysisReport report = AnalysisReport.builder()
                .currentRegime("TREND")
                .build();
        when(logAnalyzer.analyze(any(), any())).thenReturn(report);
        when(logAnalyzer.buildNoTradeFunnel(any(), any()))
                .thenReturn(new LogAnalyzerService.NoTradeFunnel(0, 0, 0, 0, 0, 0, 0, Map.of()));
        when(trendScanner.scanTopCoins(anyInt())).thenReturn(List.of());
        when(newsAggregator.getRecentByCategory(anyString(), anyInt())).thenReturn(List.of());
        when(llmTaskRouter.route(any(LlmTask.class), anyString(), anyString()))
                .thenReturn(LlmResponse.builder().success(true).content("정상 테스트 시황").build());

        TelegramBriefingComposer composer = new TelegramBriefingComposer(
                logAnalyzer, trendScanner, newsAggregator, llmTaskRouter, telegram, new ObjectMapper());
        // 외부 네트워크 격리(NetworkIsolationGuard) 준수: 공포·탐욕 외부 API 호출 비활성화
        ReflectionTestUtils.setField(composer, "fngUrl", "");
        return composer;
    }

    // ── 6. 워치독: 기본 OFF · 기동 유예 · 원인 3종 · DB 중복 억제 ────────────

    @Test
    @DisplayName("워치독 기본 설정은 OFF이며 기동 유예(10분) 내에는 경보를 발송하지 않는다")
    void watchdogDefaultDisabledAndStartupGrace() {
        ScheduledJobWatchdogService target = AopTestUtils.getUltimateTargetObject(watchdogService);
        assertThat(originalWatchdogEnabled).as("application.yml 기본값은 false").isFalse();

        // 기본 OFF 상태에서는 마감 이후에도 경보 0건
        target.setReadyAtForTest(kst(2026, 12, 16, 4, 0));
        target.checkScheduledJobsAt(kst(2026, 12, 16, 9, 10));
        assertThat(telegramLogRepository.findAll()).isEmpty();

        // ON 전환 후 기동 유예 10분 미만(09:05 기동 → 09:10 점검)에도 경보 0건
        target.setEnabledForTest(true);
        target.setStartupGraceMinutesForTest(10L);
        target.setReadyAtForTest(kst(2026, 12, 16, 9, 5));
        target.checkScheduledJobsAt(kst(2026, 12, 16, 9, 10));
        assertThat(telegramLogRepository.findAll()).isEmpty();
    }

    @Test
    @DisplayName("워치독은 무응답(🔴)·재기동 경유(🟡)·실패 미복구(🔴)를 구분하고 DB 영속 키로 당일 중복 경보를 억제한다")
    void watchdogDistinguishesCausesAndDeduplicatesViaDb() {
        ScheduledJobWatchdogService target = AopTestUtils.getUltimateTargetObject(watchdogService);
        target.setEnabledForTest(true);
        target.setStartupGraceMinutesForTest(10L);

        // 1) 05:44 KST(브리핑 마감 전) → 경보 0건
        target.setReadyAtForTest(kst(2026, 12, 16, 4, 0));
        target.checkScheduledJobsAt(kst(2026, 12, 16, 5, 44));
        assertThat(telegramLogRepository.findAll()).isEmpty();

        // 2) 05:46 KST(브리핑 마감 후, 앱 04:00 기동) → 🔴 무응답 누락 1건
        target.checkScheduledJobsAt(kst(2026, 12, 16, 5, 46));
        List<TelegramNotificationLogEntity> afterMiss = telegramLogRepository.findAll();
        assertThat(afterMiss).hasSize(1);
        assertThat(afterMiss.get(0).getType()).isEqualTo(TelegramNotificationService.WATCHDOG_ALERT);
        assertThat(afterMiss.get(0).getMessageText())
                .contains("무응답 누락")
                .contains("WD:BRIEFING:2026-12-16");

        // 3) 05:56 KST 재점검 → DB 영속 키로 중복 억제(여전히 1건)
        // sent_at이 현재 시각(Instant.now)으로 저장되므로 DB의 sent_at을 테스트 기준일로 맞춰 당일 중복 판정을 검증한다
        jdbcTemplate.update("UPDATE telegram_notification_log SET sent_at = ?",
                java.sql.Timestamp.from(kst(2026, 12, 16, 5, 46)));
        target.checkScheduledJobsAt(kst(2026, 12, 16, 5, 56));
        assertThat(telegramLogRepository.findAll()).hasSize(1);

        // 4) 08:40 KST 재기동 후 09:05 KST 점검 → 건전성 점검은 🟡 재기동 경유 누락 1건 (브리핑은 이미 억제됨)
        target.setReadyAtForTest(kst(2026, 12, 16, 8, 40));
        target.checkScheduledJobsAt(kst(2026, 12, 16, 9, 5));
        List<TelegramNotificationLogEntity> afterRestart = telegramLogRepository.findAll();
        assertThat(afterRestart).hasSize(2);
        assertThat(afterRestart)
                .filteredOn(l -> l.getMessageText().contains("WD:HEALTH:2026-12-16"))
                .singleElement()
                .satisfies(l -> assertThat(l.getMessageText()).contains("재기동 경유 누락"));

        // 5) 다른 날(12-17): FAILED 스냅샷만 있고 OK 없음 → 🔴 실패 미복구
        cleanTables();
        DailyHealthSnapshotEntity failedSnap = snapshotRepository.saveAndFlush(DailyHealthSnapshotEntity.builder()
                .checkedAt(kst(2026, 12, 17, 8, 30))
                .status("FAILED")
                .errorType("RuntimeException: test")
                .triggerSource("SCHEDULED")
                .sequenceGapChecked(false)
                .build());
        assertThat(failedSnap.getId()).isNotNull();

        // 12-17 브리핑은 정상 성공 이력 존재 → 브리핑 경보는 0건, 건전성 점검만 실패 미복구 1건
        TelegramNotificationLogEntity okBriefing = telegramLogRepository.saveAndFlush(
                new TelegramNotificationLogEntity(TelegramNotificationService.BRIEFING_DAILY, "아침브리핑-시황", "시황", true));
        jdbcTemplate.update("UPDATE telegram_notification_log SET sent_at = ? WHERE id = ?",
                java.sql.Timestamp.from(kst(2026, 12, 17, 5, 1)), okBriefing.getId());

        target.setReadyAtForTest(kst(2026, 12, 17, 4, 0));
        target.checkScheduledJobsAt(kst(2026, 12, 17, 9, 5));

        List<TelegramNotificationLogEntity> day2Alerts = telegramLogRepository.findAll().stream()
                .filter(l -> TelegramNotificationService.WATCHDOG_ALERT.equals(l.getType()))
                .toList();
        assertThat(day2Alerts).hasSize(1);
        assertThat(day2Alerts.get(0).getMessageText())
                .contains("실패 미복구")
                .contains("WD:HEALTH:2026-12-17");

        // 6) 같은 날(12-17) 수동 복구(OK 스냅샷) 후에는 별도 날(12-18) OK + BRIEFING OK일 때 경보 0건 확인
        cleanTables();
        snapshotRepository.saveAndFlush(DailyHealthSnapshotEntity.builder()
                .checkedAt(kst(2026, 12, 18, 8, 30))
                .status("OK")
                .triggerSource("SCHEDULED")
                .build());
        TelegramNotificationLogEntity okBriefingDay3 = telegramLogRepository.saveAndFlush(
                new TelegramNotificationLogEntity(TelegramNotificationService.BRIEFING_DAILY, "아침브리핑-시황", "시황", true));
        jdbcTemplate.update("UPDATE telegram_notification_log SET sent_at = ? WHERE id = ?",
                java.sql.Timestamp.from(kst(2026, 12, 18, 5, 1)), okBriefingDay3.getId());

        target.setReadyAtForTest(kst(2026, 12, 18, 4, 0));
        target.checkScheduledJobsAt(kst(2026, 12, 18, 9, 5));

        long day3WatchdogAlerts = telegramLogRepository.findAll().stream()
                .filter(l -> TelegramNotificationService.WATCHDOG_ALERT.equals(l.getType()))
                .count();
        assertThat(day3WatchdogAlerts).isZero();
    }

    @Test
    @DisplayName("워치독 경보가 텔레그램 장애로 계속 실패(success=false)해도 당일 3회 상한에서 추가 발송을 멈춘다")
    void watchdogStopsAfterMaxDailyFailedAttempts() {
        ScheduledJobWatchdogService target = AopTestUtils.getUltimateTargetObject(watchdogService);
        target.setEnabledForTest(true);
        target.setStartupGraceMinutesForTest(10L);
        target.setReadyAtForTest(kst(2026, 12, 19, 4, 0));

        // 3회 실패 이력 사전 적재
        for (int i = 0; i < 3; i++) {
            TelegramNotificationLogEntity failed = telegramLogRepository.saveAndFlush(
                    new TelegramNotificationLogEntity(
                            TelegramNotificationService.WATCHDOG_ALERT, "스케줄감시",
                            "실패 경보 WD:BRIEFING:2026-12-19", false));
            jdbcTemplate.update("UPDATE telegram_notification_log SET sent_at = ? WHERE id = ?",
                    java.sql.Timestamp.from(kst(2026, 12, 19, 5, 46 + i)), failed.getId());
        }

        target.checkScheduledJobsAt(kst(2026, 12, 19, 6, 10));

        long totalBriefingWatchdogLogs = telegramLogRepository.findAll().stream()
                .filter(l -> l.getMessageText().contains("WD:BRIEFING:2026-12-19"))
                .count();
        assertThat(totalBriefingWatchdogLogs).as("3회 상한 도달로 4번째 경보 억제").isEqualTo(3);
    }

    @Test
    @DisplayName("FD05 2차: 수동(MANUAL) OK 스냅샷만 있고 08:30 예약(SCHEDULED) 이력이 없으면 워치독이 무응답 누락을 감지한다")
    void watchdogDoesNotTreatManualOkAsScheduledCompletion() {
        ScheduledJobWatchdogService target = AopTestUtils.getUltimateTargetObject(watchdogService);
        target.setEnabledForTest(true);
        target.setStartupGraceMinutesForTest(10L);
        target.setReadyAtForTest(kst(2026, 12, 20, 4, 0));

        // 당일 브리핑은 정상 완료, 건전성 점검은 01:00 KST 수동(MANUAL) OK만 존재
        TelegramNotificationLogEntity okBriefing = telegramLogRepository.saveAndFlush(
                new TelegramNotificationLogEntity(TelegramNotificationService.BRIEFING_DAILY, "아침브리핑-시황", "시황", true));
        jdbcTemplate.update("UPDATE telegram_notification_log SET sent_at = ? WHERE id = ?",
                java.sql.Timestamp.from(kst(2026, 12, 20, 5, 1)), okBriefing.getId());

        snapshotRepository.saveAndFlush(DailyHealthSnapshotEntity.builder()
                .checkedAt(kst(2026, 12, 20, 1, 0))
                .status(OperationalHealthCheckService.STATUS_OK)
                .triggerSource(OperationalHealthCheckService.TRIGGER_MANUAL)
                .build());

        target.checkScheduledJobsAt(kst(2026, 12, 20, 9, 5));

        List<TelegramNotificationLogEntity> wdAlerts = telegramLogRepository.findAll().stream()
                .filter(l -> TelegramNotificationService.WATCHDOG_ALERT.equals(l.getType()))
                .toList();
        assertThat(wdAlerts).hasSize(1);
        assertThat(wdAlerts.get(0).getMessageText())
                .contains("WD:HEALTH:2026-12-20")
                .contains("무응답 누락");
    }
}
