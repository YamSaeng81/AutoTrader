package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.TelegramNotificationLogEntity;
import com.cryptoautotrader.api.repository.TelegramNotificationLogRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;

import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;

import java.math.BigDecimal;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.stream.Collectors;

/**
 * 텔레그램 봇 알림 서비스.
 * - 매수/매도 이벤트는 내부 버퍼에 적재 후 12:00 / 00:00 KST 일별 요약으로 일괄 전송.
 * - 세션별로 분리하여 각 세션 요약을 개별 메시지로 전송.
 * - 세션 시작/종료, 손절, 거래소 장애 등 긴급 알림은 즉시 전송.
 * - 전송 이력은 telegram_notification_log 테이블에 저장.
 */
@Service
@RequiredArgsConstructor
public class TelegramNotificationService {

    private static final Logger log = LoggerFactory.getLogger(TelegramNotificationService.class);

    /**
     * 텔레그램 API 베이스 URL.
     *
     * <p>{@code static final} 상수가 아니라 필드다 — 상수면 컴파일 시간에 기계어로
     * 인라이닝돼 테스트에서 스텀 서버로 돌릴 방법이 없다. 전송 실패·폴백 경로는
     * 실제 HTTP 응답에 따라 갈리므로 모의 서버 없이는 검증할 수 없다.</p>
     */
    private String telegramApi = "https://api.telegram.org/bot";

    /**
     * sendMessage 응답 대기 시간. 필드인 이유는 {@link #telegramApi} 와 같다 —
     * "응답을 못 받은" 경우의 동작(폴백하지 않는다)을 검증하려면 테스트에서
     * 짧게 줄일 수 있어야 한다. 10초를 실제로 기다리는 테스트는 아무도 안 돌린다.
     */
    private Duration requestTimeout = Duration.ofSeconds(10);
    private static final DateTimeFormatter KST_FMT = DateTimeFormatter
            .ofPattern("yyyy-MM-dd HH:mm:ss")
            .withZone(ZoneId.of("Asia/Seoul"));
    private static final DateTimeFormatter KST_TIME_FMT = DateTimeFormatter
            .ofPattern("HH:mm")
            .withZone(ZoneId.of("Asia/Seoul"));

    @Value("${telegram.bot-token}")
    private String botToken;

    @Value("${telegram.chat-id}")
    private String chatId;

    @Value("${telegram.enabled:true}")
    private boolean enabled;

    private final TelegramNotificationLogRepository logRepository;

    @Autowired
    @Qualifier("telegramExecutor")
    private Executor telegramExecutor;

    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(10))
            .build();

    private final ObjectMapper objectMapper = new ObjectMapper();

    /** 매수/매도 이벤트 버퍼 (스레드 세이프, O(1) 무복사 적재·드레인) */
    private final Queue<TradeEvent> tradeBuffer = new ConcurrentLinkedQueue<>();

    /**
     * 이 서비스(= 앱 프로세스)가 뜬 시각 — 최소 알림(총괄 v1.190 §4-2, 2026-11-19).
     * 버퍼는 메모리라 재기동 앞 거래가 사라진다. 요약 구간 안에서 재기동했으면 요약 머리에 그 사실을 한 줄 적는다.
     * 버퍼를 영속화하지 않는다 — 원본은 DB 주문/정산이다.
     */
    private volatile Instant startedAt = Instant.now();

    /** 알림 꺼짐일 때 버퍼에 넣지 않고 버린 거래 이벤트 수 — 요약 시각에 로그로만 남기고 0 으로 되돌린다. */
    private final java.util.concurrent.atomic.AtomicLong droppedWhileDisabled = new java.util.concurrent.atomic.AtomicLong();

    private static final ZoneId KST = ZoneId.of("Asia/Seoul");

    /**
     * 거래 요약의 세션 표시 — {@code 종류#ID} 로 통일한다(총괄 v1.190 §4-2). LIVE·DYNAMIC 세션 id 는 독립 시퀀스라
     * {@code "세션#5"} 처럼 종류 없이 쓰면 LIVE#5 와 DYNAMIC#5 의 거래가 한 묶음에 섞인다. 종류를 모르면 그렇다고 적는다.
     */
    public static String sessionLabel(String kind, Long sessionId) {
        return (kind == null || kind.isBlank() ? "종류미상" : kind) + "#" + sessionId;
    }

    // ── 버퍼링 대상: 매수/매도 이벤트 ─────────────────────────────────────────

    /**
     * 매수/매도 체결 이벤트를 버퍼에 적재한다.
     * 실제 전송은 12:00 / 00:00 일별 요약에서 처리된다.
     */
    public void bufferTradeEvent(String sessionLabel, String coinPair, String side,
                                  BigDecimal price, BigDecimal quantity, BigDecimal fee,
                                  BigDecimal realizedPnl, String reason) {
        if (!enabled) {
            // 꺼짐이면 요약이 돌지 않아 아무도 비우지 않는다 — 쌓지 않고 개수만 센다.
            droppedWhileDisabled.incrementAndGet();
            return;
        }
        tradeBuffer.add(new TradeEvent(sessionLabel, coinPair, side, price, quantity, fee, realizedPnl, reason, Instant.now()));
        log.debug("[Telegram] 거래 버퍼 적재: {} {} {} @ {}", sessionLabel, side, coinPair, price);
    }

    // ── 즉시 전송 대상: 세션/긴급 이벤트 ────────────────────────────────────────

    /** 매매 세션 시작 알림 */
    public void notifySessionStarted(Long sessionId, String strategyType, String coinPair, String timeframe, long initialCapital) {
        String msg = String.format(
                "🚀 *실전매매 세션 시작*\n\n" +
                "• 세션 ID: `%d`\n• 전략: `%s`\n• 코인: `%s`\n• 타임프레임: `%s`\n• 투자금: `%,d KRW`\n• 시각: `%s`",
                sessionId, strategyType, coinPair, timeframe, initialCapital,
                KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "SESSION_START", null);
    }

    /** 매매 세션 정지 알림 */
    public void notifySessionStopped(Long sessionId, String coinPair, double returnPct, long totalAsset, boolean isEmergency) {
        String icon = isEmergency ? "🚨" : "🛑";
        String title = isEmergency ? "비상 정지" : "세션 종료";
        String msg = String.format(
                "%s *실전매매 %s*\n\n" +
                "• 세션 ID: `%d`\n• 코인: `%s`\n• 총 자산: `%,d KRW`\n• 수익률: `%s%.2f%%`\n• 시각: `%s`",
                icon, title, sessionId, coinPair, totalAsset,
                returnPct >= 0 ? "+" : "", returnPct,
                KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "SESSION_STOP", "세션#" + sessionId);
    }

    /** 손절 알림 */
    public void notifyStopLoss(String coinPair, double lossPct, long sessionId) {
        String msg = String.format(
                "⚠️ *손절 실행*\n\n" +
                "• 세션 ID: `%d`\n• 코인: `%s`\n• 손실률: `%.2f%%`\n• 시각: `%s`",
                sessionId, coinPair, Math.abs(lossPct),
                KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "STOP_LOSS", "세션#" + sessionId);
    }

    /**
     * 시간 초과 청산(time stop) 알림 — 2026-08-18 신설.
     *
     * <p>time stop 은 손절도 익절도 아니라 {@code STOP_LOSS} 알림 유형에 잡히지 않았고,
     * 그래서 <b>자본 회수 이벤트가 사용자에게 통지되지 않았다</b>. 08-18 LIVE time stop 을
     * 처음 켰을 때 259시간 고착 XRP 4건이 청산됐는데 알림이 한 건도 가지 않은 것이 실측 사례다.
     * 손익 부호와 무관하게 발생하므로 손실률이 아니라 손익률을 그대로 표기한다.</p>
     */
    public void notifyTimeStop(String coinPair, long heldHours, int maxHoldHours,
                               double pnlPct, long sessionId) {
        String msg = String.format(
                "⏱️ *시간 초과 청산*\n\n" +
                "• 세션 ID: `%d`\n• 코인: `%s`\n• 보유: `%d시간` (한도 `%d시간`)\n" +
                "• 손익률: `%+.2f%%`\n• 시각: `%s`",
                sessionId, coinPair, heldHours, maxHoldHours, pnlPct,
                KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "TIME_STOP", "세션#" + sessionId);
    }

    /** 거래소 DOWN 알림 */
    public void notifyExchangeDown(String reason) {
        String msg = String.format(
                "🔴 *업비트 시세 API 장애*\n\n" +
                "• 사유: `%s`\n• 노출 세션은 비상 정지하고, 무노출 세션은 신규 진입만 보류합니다.\n• 시각: `%s`",
                reason, KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "EXCHANGE_DOWN", null);
    }

    /**
     * 정지했으나 <b>정리 미완료</b> — 미해결 제출이 남았다 (V84).
     *
     * <p>🔴 그 주문은 접수됐을 수 있으므로 자금·슬롯을 유지하고 추적을 계속한다. 자동으로 종결하지
     * 않으므로 사람이 근거를 확인해야 한다.</p>
     */
    public void notifyCleanupIncomplete(Long sessionId, long unresolved) {
        String msg = String.format(
                "🔴 *세션 #%d 정지 — 정리 미완료*%n%n" +
                "• 미해결 제출: `%d건` (제출 결과 불명)%n" +
                "• 접수 가능성이 있어 자금·슬롯을 유지하고 식별자로 추적을 계속합니다.%n" +
                "• 자동 종결하지 않으므로 확인이 필요합니다.%n" +
                "• 시각: `%s`",
                sessionId, unresolved, KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "CLEANUP_INCOMPLETE", String.valueOf(sessionId));
    }

    /**
     * 정지 후 정리가 <b>사람 확인을 기다린다</b> (2026-10-14) — 정리 작업이 자동으로 더 진행하지 않는 상태에 들어갈 때 한 번.
     * 포지션은 열린 채이고 정리 대기는 완료되지 않았다.
     */
    public void notifyCleanupNeedsHuman(String sessionKind, Long sessionId, Long positionId, String reason) {
        String msg = String.format(
                "🔴 *%s 세션 #%d 정리 중단 — 확인 필요*%n%n" +
                "• 포지션: `%d` (열린 채 유지)%n" +
                "• 사유: %s%n" +
                "• 정리 작업은 이 포지션에 매도를 더 내지 않습니다.%n" +
                "• 시각: `%s`",
                sessionKind, sessionId, positionId, reason, KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "CLEANUP_NEEDS_HUMAN", sessionKind + "#" + sessionId);
    }

    /** 거래소 복구 후 세션 자동 재시작 알림 */
    public void notifyExchangeRecovered(List<String> restartedSessions, List<String> failedSessions) {
        if (!enabled) return;
        StringBuilder sb = new StringBuilder();
        sb.append("🟢 *거래소 연결 복구*\n\n");
        if (!restartedSessions.isEmpty()) {
            sb.append("✅ *재시작 완료 ").append(restartedSessions.size()).append("개*\n");
            restartedSessions.forEach(s -> sb.append("• `").append(s).append("`\n"));
        }
        if (!failedSessions.isEmpty()) {
            sb.append("❌ *재시작 실패 ").append(failedSessions.size()).append("개*\n");
            failedSessions.forEach(s -> sb.append("• `").append(s).append("`\n"));
        }
        sb.append("• 시각: `").append(KST_FMT.format(Instant.now())).append("`");
        sendMarkdownAndLog(sb.toString(), "EXCHANGE_RECOVERED", null);
    }

    /** 모의투자 세션 시작 알림 */
    public void notifyPaperSessionStarted(Long sessionId, String strategyType, String coinPair, String timeframe, java.math.BigDecimal initialCapital) {
        String msg = String.format(
                "🎮 *\\[모의투자\\] 세션 시작*\n\n" +
                "• 세션 ID: `%d`\n• 전략: `%s`\n• 코인: `%s`\n• 타임프레임: `%s`\n• 초기자본: `%,.0f KRW`",
                sessionId, strategyType, coinPair, timeframe, initialCapital.doubleValue());
        sendMarkdownAndLog(msg, "SESSION_START", "[모의투자] 세션#" + sessionId);
    }

    /** 모의투자 세션 종료 알림 */
    public void notifyPaperSessionStopped(Long sessionId, String strategyName, String coinPair, java.math.BigDecimal totalKrw, double returnPct) {
        String msg = String.format(
                "🛑 *\\[모의투자\\] 세션 종료*\n\n" +
                "• 세션 ID: `%d`\n• 전략: `%s`\n• 코인: `%s`\n" +
                "• 최종 자산: `%,.0f KRW`\n• 수익률: `%s%.2f%%`",
                sessionId, strategyName, coinPair,
                totalKrw.doubleValue(),
                returnPct >= 0 ? "+" : "", returnPct);
        sendMarkdownAndLog(msg, "SESSION_STOP", "[모의투자] 세션#" + sessionId);
    }

    /**
     * 모의투자 세션 정지 — 청산 대기가 남은 경우 (2026-11-11, v1.148 W4). "최종 자산"·수익률을 적지 않는다: 유효 시세가 없어 미정산 보유가
     * 남았고, 첫 유효 시세에 정산된다.
     */
    public void notifyPaperSessionStoppedPendingClose(Long sessionId, String strategyName, String coinPair, long pendingCount) {
        String msg = String.format(
                "🛑 *\\[모의투자\\] 세션 정지 — 청산 대기*\n\n" +
                "• 세션 ID: `%d`\n• 전략: `%s`\n• 코인: `%s`\n" +
                "• 청산 대기: `%d건` (유효 시세 없음, 첫 유효 시세에 정산)\n• 최종 자산: `미확정`",
                sessionId, strategyName, coinPair, pendingCount);
        sendMarkdownAndLog(msg, "SESSION_STOP", "[모의투자] 세션#" + sessionId);
    }

    /** 낙폭 경고 알림 — 손절 임박 시 즉시 전송 (스팸 방지: 세션당 30분 쿨다운은 호출부에서 관리) */
    public void notifyDrawdownWarning(long sessionId, String coinPair, double pnlPct, double stopLossPct) {
        String msg = String.format(
                "📉 *낙폭 경고*\n\n" +
                "• 세션 ID: `%d`\n• 코인: `%s`\n• 현재 손실: `%.2f%%`\n• 손절 한도: `%.2f%%`\n• 시각: `%s`",
                sessionId, coinPair, Math.abs(pnlPct), stopLossPct,
                KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "DRAWDOWN_WARNING", "세션#" + sessionId);
    }

    /** 리스크 한도 초과 알림 */
    public void notifyRiskLimitBreached(String reason) {
        String msg = String.format(
                "⛔ *리스크 한도 초과*\n\n• 사유: `%s`\n• 시각: `%s`",
                reason, KST_FMT.format(Instant.now()));
        sendMarkdownAndLog(msg, "RISK_LIMIT", null);
    }

    // ── 백테스트 비동기 작업 알림 ───────────────────────────────────────────────

    /**
     * 백테스트 완료 알림 — 핵심 성과 지표 + 기간/타임프레임 포함.
     * @param jobId      백테스트 Job ID
     * @param coinPair   코인 쌍 (예: KRW-BTC)
     * @param strategy   전략명
     * @param startDate  백테스트 시작일 (yyyy.MM.dd 포맷)
     * @param endDate    백테스트 종료일 (yyyy.MM.dd 포맷)
     * @param timeframe  타임프레임 (예: 1M, H1)
     * @param result     runBacktest() 반환값 (id, metrics.totalReturn 등)
     */
    public void notifyBacktestCompleted(Long jobId, String coinPair, String strategy,
                                         String startDate, String endDate, String timeframe,
                                         java.util.Map<String, Object> result) {
        try {
            @SuppressWarnings("unchecked")
            java.util.Map<String, Object> metrics = result.containsKey("metrics")
                    ? (java.util.Map<String, Object>) result.get("metrics")
                    : java.util.Map.of();

            Object totalReturn = metrics.getOrDefault("totalReturn", "N/A");
            Object winRate     = metrics.getOrDefault("winRate",     "N/A");
            Object mdd         = metrics.getOrDefault("maxDrawdown", "N/A");
            Object sharpe      = metrics.getOrDefault("sharpeRatio", "N/A");
            Object trades      = metrics.getOrDefault("totalTrades", "N/A");
            Object runId       = result.getOrDefault("id", "N/A");

            String returnStr = (totalReturn instanceof java.math.BigDecimal bd)
                    ? String.format("%s%.2f%%", bd.compareTo(java.math.BigDecimal.ZERO) >= 0 ? "+" : "", bd.doubleValue())
                    : String.valueOf(totalReturn);

            String period = startDate + " ~ " + endDate + " / " + timeframe;

            String msg = String.format(
                    "✅ *백테스트 완료*\n\n" +
                    "• Job ID: `%d`  \\|  Run ID: `%s`\n" +
                    "• 전략: `%s`\n• 코인: `%s`\n" +
                    "• 기간: `%s`\n\n" +
                    "📊 *성과 지표*\n" +
                    "• 수익률: `%s`\n" +
                    "• 승률: `%s%%`\n" +
                    "• MDD: `%s%%`\n" +
                    "• Sharpe: `%s`\n" +
                    "• 거래 횟수: `%s`\n\n" +
                    "• 완료 시각: `%s`",
                    jobId, runId,
                    escapeMarkdownV2(strategy), escapeMarkdownV2(coinPair),
                    escapeMarkdownV2(period),
                    escapeMarkdownV2(returnStr),
                    escapeMarkdownV2(String.valueOf(winRate)),
                    escapeMarkdownV2(String.valueOf(mdd)),
                    escapeMarkdownV2(String.valueOf(sharpe)),
                    escapeMarkdownV2(String.valueOf(trades)),
                    KST_FMT.format(java.time.Instant.now()));

            sendMarkdownAndLog(msg, "BACKTEST_COMPLETE", "백테스트#" + jobId);
        } catch (Exception e) {
            log.warn("[Telegram] 백테스트 완료 알림 전송 실패: jobId={}, error={}", jobId, e.getMessage());
        }
    }

    /**
     * 백테스트 실패 알림 — 오류 원인 + 기간/타임프레임 포함.
     * @param jobId      백테스트 Job ID
     * @param coinPair   코인 쌍
     * @param strategy   전략명
     * @param startDate  백테스트 시작일 (yyyy.MM.dd 포맷)
     * @param endDate    백테스트 종료일 (yyyy.MM.dd 포맷)
     * @param timeframe  타임프레임
     * @param cause      발생한 예외
     */
    public void notifyBacktestFailed(Long jobId, String coinPair, String strategy,
                                      String startDate, String endDate, String timeframe,
                                      Throwable cause) {
        try {
            String errorMsg = cause.getMessage() != null ? cause.getMessage() : cause.getClass().getSimpleName();
            StackTraceElement[] stack = cause.getStackTrace();
            String location = (stack != null && stack.length > 0)
                    ? stack[0].getClassName() + "." + stack[0].getMethodName() + ":" + stack[0].getLineNumber()
                    : "알 수 없음";

            String period = startDate + " ~ " + endDate + " / " + timeframe;

            String msg = String.format(
                    "❌ *백테스트 실패*\n\n" +
                    "• Job ID: `%d`\n" +
                    "• 전략: `%s`\n• 코인: `%s`\n" +
                    "• 기간: `%s`\n\n" +
                    "🔴 *오류 정보*\n" +
                    "• 오류 유형: `%s`\n" +
                    "• 오류 메시지: `%s`\n" +
                    "• 발생 위치: `%s`\n\n" +
                    "• 시각: `%s`",
                    jobId,
                    escapeMarkdownV2(strategy), escapeMarkdownV2(coinPair),
                    escapeMarkdownV2(period),
                    escapeMarkdownV2(cause.getClass().getSimpleName()),
                    escapeMarkdownV2(errorMsg.length() > 200 ? errorMsg.substring(0, 200) + "..." : errorMsg),
                    escapeMarkdownV2(location),
                    KST_FMT.format(java.time.Instant.now()));

            sendMarkdownAndLog(msg, "BACKTEST_FAILED", "백테스트#" + jobId);
        } catch (Exception e) {
            log.warn("[Telegram] 백테스트 실패 알림 전송 실패: jobId={}, error={}", jobId, e.getMessage());
        }
    }

    /**
     * Walk-Forward 배치 완료 알림.
     * 백테스트 완료 알림과 별도 포맷: verdict 분포(ROBUST/CAUTION/OVERFITTING) +
     * 코인×전략별 OOS 수익률과 판정 목록을 표시한다.
     *
     * @param jobId    배치 Job ID
     * @param results  executeWalkForwardBatchAsync에서 수집한 결과 리스트
     *                 각 요소: { coin, strategy, verdict, oosTotalReturn, overfittingScore } 또는 { coin, strategy, error }
     * @param period   "yyyy.MM.dd ~ yyyy.MM.dd / TF" 형식 기간 문자열
     */
    /**
     * Walk-Forward 배치 완료 알림.
     * verdict 값: ACCEPTABLE(양호) / CAUTION(주의) / OVERFITTING(과적합)
     * OOS 수익률: windows[].outSample.totalReturn 합산
     */
    @SuppressWarnings("unchecked")
    public void notifyWalkForwardBatchCompleted(Long jobId, java.util.List<java.util.Map<String, Object>> results, String period) {
        try {
            long total        = results.size();
            long failCnt      = results.stream().filter(r -> r.containsKey("error")).count();
            long acceptable   = results.stream().filter(r -> !r.containsKey("error") && "ACCEPTABLE".equals(r.get("verdict"))).count();
            long caution      = results.stream().filter(r -> !r.containsKey("error") && "CAUTION".equals(r.get("verdict"))).count();
            // 2026-09-09: 표본 부족(판정 불가) 및 홀드아웃 실패를 과적합과 분리 집계한다.
            long insufficient = results.stream()
                    .filter(r -> !r.containsKey("error") && "INSUFFICIENT_DATA".equals(r.get("verdict"))).count();
            long holdOutFail  = results.stream()
                    .filter(r -> !r.containsKey("error") && "HOLD_OUT_FAILED".equals(r.get("verdict"))).count();
            long overfit      = results.stream()
                    .filter(r -> !r.containsKey("error") && "OVERFITTING".equals(r.get("verdict"))).count();
            long eligible     = results.stream()
                    .filter(r -> !r.containsKey("error") && Boolean.TRUE.equals(r.get("promotionEligible"))).count();

            StringBuilder detail = new StringBuilder();
            for (var r : results) {
                String coin     = String.valueOf(r.getOrDefault("coin", "?")).replace("KRW-", "");
                String strategy = String.valueOf(r.getOrDefault("strategy", "?"));
                // 전략명 축약
                strategy = strategy.replace("COMPOSITE_MOMENTUM_ICHIMOKU_V2", "CMI_V2")
                                   .replace("COMPOSITE_MOMENTUM_ICHIMOKU",    "CMI_V1")
                                   .replace("COMPOSITE_MOMENTUM",             "C_MOM")
                                   .replace("COMPOSITE_BREAKOUT",             "C_BRK");
                if (r.containsKey("error")) {
                    detail.append(String.format("  ❌ %s/%s — 오류\n", coin, strategy));
                } else {
                    String verdict = String.valueOf(r.getOrDefault("verdict", "?"));
                    boolean isEligible = Boolean.TRUE.equals(r.get("promotionEligible"));
                    String icon    = isEligible ? "✅"
                            : "ACCEPTABLE".equals(verdict) ? "⚠️" // 과적합 낮음이나 OOS 손실·부적격
                            : "CAUTION".equals(verdict) ? "⚠️"
                            : "INSUFFICIENT_DATA".equals(verdict) ? "➖"   // 판정 불가 — 과적합과 구분
                            : "🔴";

                    // 병합 OOS 수익률(aggregatedOutSample.totalReturn, 이미 % 단위) 우선 사용.
                    // 구버전 페이로드 호환을 위해 없을 때만 windows[].outSample.totalReturn 합산.
                    Double oosPct = null;
                    Object aggObj = r.get("aggregatedOutSample");
                    if (aggObj instanceof java.util.Map<?, ?> aggMap) {
                        Object tr = aggMap.get("totalReturn");
                        if (tr instanceof java.math.BigDecimal bd) oosPct = bd.doubleValue();
                        else if (tr instanceof Number n) oosPct = n.doubleValue();
                    }
                    if (oosPct == null) {
                        double oosSum = 0.0;
                        var windows = r.get("windows");
                        if (windows instanceof java.util.List<?> wList) {
                            for (var w : wList) {
                                if (w instanceof java.util.Map<?, ?> wm) {
                                    var outSample = wm.get("outSample");
                                    if (outSample instanceof java.util.Map<?, ?> om) {
                                        Object tr = om.get("totalReturn");
                                        if (tr instanceof java.math.BigDecimal bd) oosSum += bd.doubleValue();
                                        else if (tr instanceof Number n) oosSum += n.doubleValue();
                                    }
                                }
                            }
                        }
                        oosPct = oosSum;
                    }
                    String oosStr = String.format("%+.2f%%", oosPct);

                    Object score = r.get("overfittingScore");
                    String scoreStr = (score instanceof java.math.BigDecimal bd2)
                            ? String.format("%.4f", bd2.doubleValue())
                            : (score instanceof Number n3) ? String.format("%.4f", n3.doubleValue()) : "-";

                    String eligTag = isEligible ? "적격"
                            : ("ACCEPTABLE".equals(verdict) ? "OOS손실" : verdict);
                    detail.append(String.format("  %s %s/%s (%s) OOS:%s score:%s\n",
                            icon, coin, strategy, eligTag, oosStr, scoreStr));
                }
            }

            String msg = String.format(
                    "📈 *Walk-Forward 배치 완료*\n\n" +
                    "• Job ID: `%d`  |  총 `%d`개 조합\n" +
                    "• 기간: `%s`\n\n" +
                    "📊 *판정 요약*\n" +
                    "• 🏆 승격 적격(OOS 양수): `%d`개\n" +
                    "• ✅ ACCEPTABLE(과적합 낮음): `%d`개\n" +
                    "• ⚠️ CAUTION: `%d`개\n" +
                    "• 🔴 OVERFITTING: `%d`개  |  홀드아웃 실패: `%d`개\n" +
                    "• ➖ 판정불가(표본부족): `%d`개\n" +
                    "• ❌ 오류: `%d`개\n\n" +
                    "📋 *코인×전략 결과*\n%s\n" +
                    "• 완료 시각: `%s`",
                    jobId, total,
                    period,
                    eligible, acceptable, caution, overfit, holdOutFail, insufficient, failCnt,
                    detail.toString(),
                    KST_FMT.format(java.time.Instant.now()));

            sendMarkdownAndLog(msg, "WF_BATCH_COMPLETE", "WF배치#" + jobId);
        } catch (Exception e) {
            log.warn("[Telegram] Walk-Forward 배치 완료 알림 전송 실패: jobId={}, error={}", jobId, e.getMessage());
        }
    }

    /** 테스트 메시지 전송 — 결과 확인이 필요하므로 동기 전송 */
    public boolean sendTestMessage() {
        String msg = String.format(
                "✅ *텔레그램 알림 연동 테스트*\n\n" +
                "크립토 자동매매 시스템이 정상적으로\n텔레그램 알림에 연결되었습니다! 🎉\n\n• 시각: `%s`",
                KST_FMT.format(Instant.now()));
        return doSendMarkdownAndLog(msg, "TEST", null);
    }

    // ── 일별 요약 스케줄 ────────────────────────────────────────────────────────

    /** 매일 정오(12:00 KST) 오전 거래 요약 전송 */
    @Scheduled(cron = "0 0 12 * * *", zone = "Asia/Seoul")
    public void sendNoonSummary() {
        sendDailySummary("오전 거래 요약 (자정~정오)", Instant.now());
    }

    /** 매일 자정(00:00 KST) 오후 거래 요약 전송 */
    @Scheduled(cron = "0 0 0 * * *", zone = "Asia/Seoul")
    public void sendMidnightSummary() {
        sendDailySummary("오후 거래 요약 (정오~자정)", Instant.now());
    }

    private void sendDailySummary(String periodLabel, Instant now) {
        for (String[] m : buildDailySummaries(periodLabel, now)) {
            sendMarkdownAndLog(m[1], "TRADE_SUMMARY", m[0]);
            log.info("[Telegram] {} {} 요약 전송", periodLabel, m[0] == null ? "거래 없음" : m[0]);
        }
    }

    /** 요약 구간 시작 — 요약 시각을 KST 0시/12시로 내린 뒤 12시간 앞. 늦게 돈 회차(12:00:00.5)도 같은 구간을 가리킨다. */
    static Instant periodStart(Instant now) {
        java.time.ZonedDateTime z = now.atZone(KST).truncatedTo(java.time.temporal.ChronoUnit.HOURS);
        return z.withHour(z.getHour() < 12 ? 0 : 12).minusHours(12).toInstant();
    }

    /**
     * 요약 메시지를 만든다(전송은 호출자) — [세션 표시 또는 null(거래 없음), 본문]. 꺼낸 거래는 버퍼에서 비운다.
     * 알림 꺼짐이면 아무것도 만들지 않고, 버퍼에 남은 것(꺼지기 전 적재분)을 버리며 버린 개수를 로그로만 남긴다.
     */
    List<String[]> buildDailySummaries(String periodLabel, Instant now) {
        List<String[]> out = new ArrayList<>();
        if (!enabled) {
            int left = 0;
            while (tradeBuffer.poll() != null) {
                left++;
            }
            long dropped = droppedWhileDisabled.getAndSet(0) + left;
            if (dropped > 0) {
                log.info("[Telegram] 알림 꺼짐 — {} 요약 생략, 적재하지 않은 거래 이벤트 {}건(원본은 DB 주문/정산)", periodLabel, dropped);
            }
            return out;
        }

        List<TradeEvent> events = new ArrayList<>();
        for (TradeEvent ev = tradeBuffer.poll(); ev != null; ev = tradeBuffer.poll()) {
            events.add(ev);
        }
        String restart = restartNote(now);

        if (events.isEmpty()) {
            String msg = String.format("📊 *%s*\n%s\n• 해당 시간대 매매 없음\n• 기준 시각: `%s`\n",
                    periodLabel, restart, KST_FMT.format(now));
            out.add(new String[]{null, msg});
            return out;
        }

        // 세션별로 그룹화 — 세션 하나에 메시지 하나
        Map<String, List<TradeEvent>> bySession = events.stream()
                .collect(Collectors.groupingBy(TradeEvent::sessionLabel, LinkedHashMap::new, Collectors.toList()));
        for (Map.Entry<String, List<TradeEvent>> entry : bySession.entrySet()) {
            out.add(new String[]{entry.getKey(), buildSessionSummary(periodLabel, entry.getKey(), entry.getValue(), restart, now)});
        }
        return out;
    }

    /** 요약 구간 안에 재기동했으면 그 한 줄(줄바꿈 포함), 아니면 빈 문자열. MarkdownV2 예약 문자(. ( ) - 등)는 쓰지 않는다. */
    private String restartNote(Instant now) {
        Instant s = startedAt;
        if (s.isAfter(periodStart(now)) && !s.isAfter(now)) {
            return String.format("⚠️ `%s` 재기동 — 그 앞 거래는 이 요약에 없음 · 원본은 DB 주문/정산\n", KST_TIME_FMT.format(s));
        }
        return "";
    }

    private String buildSessionSummary(String periodLabel, String sessionLabel, List<TradeEvent> events,
                                       String restart, Instant now) {
        StringBuilder sb = new StringBuilder();
        sb.append(String.format("📊 *%s*\n", periodLabel));
        sb.append(restart);
        sb.append(String.format("📌 세션: `%s`\n\n", escapeMarkdownV2(sessionLabel)));

        long buyCount  = events.stream().filter(e -> "BUY".equals(e.side())).count();
        long sellCount = events.stream().filter(e -> "SELL".equals(e.side())).count();

        BigDecimal totalFee = events.stream()
                .map(TradeEvent::fee)
                .reduce(BigDecimal.ZERO, BigDecimal::add);

        BigDecimal totalPnl = events.stream()
                .filter(e -> "SELL".equals(e.side()) && e.realizedPnl() != null)
                .map(TradeEvent::realizedPnl)
                .reduce(BigDecimal.ZERO, BigDecimal::add);

        sb.append(String.format("• 매수: `%d회` / 매도: `%d회`\n", buyCount, sellCount));
        sb.append(String.format("• 누적 수수료: `%,.0f KRW`\n", totalFee.doubleValue()));
        sb.append(String.format("• 실현 손익 합계: `%s%,.0f KRW`\n",
                totalPnl.compareTo(BigDecimal.ZERO) >= 0 ? "+" : "", totalPnl.doubleValue()));
        sb.append(String.format("• 기준 시각: `%s`\n\n", KST_FMT.format(now)));

        sb.append("*상세 내역*\n");
        events.stream().limit(10).forEach(e -> {
            String icon = "BUY".equals(e.side()) ? "📈" : "📉";
            String pnlStr = ("SELL".equals(e.side()) && e.realizedPnl() != null)
                    ? String.format(" | 손익 `%s%,.0f`",
                        e.realizedPnl().compareTo(BigDecimal.ZERO) >= 0 ? "+" : "",
                        e.realizedPnl().doubleValue())
                    : "";
            sb.append(String.format("%s `%s` `%s` @ `%,.0f` \\[%s\\]%s\n",
                    icon, e.coinPair(), e.side(), e.price().doubleValue(),
                    KST_TIME_FMT.format(e.time()), pnlStr));
        });
        if (events.size() > 10) {
            sb.append(String.format("\\.\\.\\. 외 %d건\n", events.size() - 10));
        }

        return sb.toString();
    }

    // ── 전송 이력 조회 ────────────────────────────────────────────────────────

    public Page<TelegramNotificationLogEntity> getLogs(int page, int size) {
        return logRepository.findAllByOrderBySentAtDesc(PageRequest.of(page, size));
    }

    // ── 내부 전송 ────────────────────────────────────────────────────────────

    /**
     * 비동기 전송 — telegramExecutor에 제출 후 즉시 반환.
     * 텔레그램 서버 지연/장애가 매매 루프를 블로킹하지 않도록 분리.
     */
    /** 범용 알림 — 분류 가능한 type/session 이 없는 경우 */
    public void sendCustomNotification(String message) {
        sendMarkdownAndLog(message, "CUSTOM", "system");
    }

    /**
     * 04:10 KST 캔들 갱신 보고(이력 없음·요청 상한) — {@code CUSTOM} 에서 분리한 전용 유형 (2026-10-22 리뷰).
     *
     * <p>운영 30일 중 17일 이 보고가 {@code CUSTOM} 1회 시도로 전송 성공 미확인({@code Connection reset})이었다 — 운영 점검 자료의 신뢰성 문제다.
     * 이 보고만 {@link #RETRY_TYPES} 에 넣어 같은 횟수·대기 상한·최종 이력 정책을 쓴다. {@code CUSTOM} 전체는 재시도 대상으로 바꾸지 않는다.</p>
     */
    public void notifyCandleRefreshReport(String message) {
        sendMarkdownAndLog(message, CANDLE_REFRESH_REPORT, "캔들갱신");
    }

    /** 캔들 갱신 보고의 알림 유형 — 이력 {@code type} 열(30자) 안. */
    static final String CANDLE_REFRESH_REPORT = "CANDLE_REFRESH_REPORT";

    /**
     * 동적 실거래(DYNAMIC) 비상 정지 알림(거래소 연결 끊김·서킷브레이커) — FD04 (2026-12-15).
     *
     * <p>종전 {@code CUSTOM}은 1회 시도 + 큐 포화 시 이력 없이 드롭되므로, 실거래 비상 정지 알림을
     * {@link #RETRY_TYPES} 전용 유형({@link #DYN_EMERGENCY})으로 분리해 최대 3회 재시도와
     * 큐 포화 이력({@code success=false}) 보존을 보장한다.</p>
     */
    public void notifyExchangeOutageHold(String message, boolean released) {
        sendMarkdownAndLog(message, released ? "EXCHANGE_OUTAGE_HOLD_RELEASED" : "EXCHANGE_OUTAGE_HOLD", "시세장애진입보류");
    }

    public void notifyDynamicEmergency(String message) {
        sendMarkdownAndLog(message, DYN_EMERGENCY, "동적비상");
    }

    /** 동적 실거래 비상 정지 알림 유형 — 이력 {@code type} 열(30자) 안. */
    static final String DYN_EMERGENCY = "DYN_EMERGENCY";

    /**
     * 일반 실거래(LIVE) 및 공유 실자금 계좌 비상·SL 감시 이상 알림 — FD04 3·4차 (2026-12-15).
     *
     * <p>{@link #DYN_EMERGENCY}와 동일하게 {@link #RETRY_TYPES}에 편입해 최대 3회 재시도와
     * 큐 포화 시 {@code success=false} 이력 보존을 보장하면서, 이력의 세션 라벨을 {@code "실거래비상"}으로
     * 구분한다.</p>
     */
    public void notifyLiveEmergency(String message) {
        sendMarkdownAndLog(message, LIVE_EMERGENCY, "실거래비상");
    }

    /** 일반 실거래 비상·SL 감시 이상 알림 유형 — 이력 {@code type} 열(30자) 안. */
    static final String LIVE_EMERGENCY = "LIVE_EMERGENCY";

    /**
     * 일일 운영 건전성 점검(08:30 KST 또는 수동) 이상 감지·실행 실패 알림 — FD05 1차 (2026-12-16).
     *
     * <p>종전에는 Discord 웹훅으로만 통지하고 점검 자체 예외는 로그에만 남겼다.
     * {@link #RETRY_TYPES}에 편입해 최대 3회 재시도와 큐 포화 이력({@code success=false}) 보존을 보장한다.</p>
     */
    public void notifyHealthCheckAlert(String message) {
        sendMarkdownAndLog(message, HEALTH_CHECK_ALERT, "건전성점검");
    }

    /** 운영 건전성 점검 알림 유형 — 이력 {@code type} 열(30자) 안, 구분자('|') 미포함. */
    public static final String HEALTH_CHECK_ALERT = "HEALTH_CHECK_ALERT";

    /**
     * 매일 05:00 KST 텔레그램 아침 시황 브리핑 섹션 동기 전송 — FD05 1차 (2026-12-16).
     *
     * <p>종전 {@link #sendMarkdown(String)} 직접 호출은 이력 기록과 재시도가 모두 빠져 있었다.
     * 3개 섹션(시황·시스템·뉴스)의 순서 보존과 {@code BriefingController} 동기 계약 유지를 위해
     * 호출 스레드({@code taskExecutor} 또는 수동 HTTP 요청 스레드)에서 {@link #doSendMarkdownAndLog}를 실행해
     * {@link #RETRY_TYPES} 재시도와 {@code telegram_notification_log} 기록을 보장한다.</p>
     *
     * @param sectionLabel 이력 세션 라벨(예: {@code "아침브리핑-시황"})
     * @param markdown     전송할 본문
     * @return 전송 성공 여부({@code telegram.enabled=false}인 시험 환경에서는 {@code true})
     */
    public boolean sendMorningBriefingSectionSync(String sectionLabel, String markdown) {
        return doSendMarkdownAndLog(markdown, BRIEFING_DAILY, sectionLabel);
    }

    /** 일일 아침 브리핑 알림 유형 — 이력 {@code type} 열(30자) 안, 구분자('|') 미포함. */
    public static final String BRIEFING_DAILY = "BRIEFING_DAILY";

    /**
     * 일일 핵심 스케줄 작업(브리핑·건전성 점검) 무응답/누락 워치독 경보 — FD05 1차 (2026-12-16).
     *
     * <p>{@link #RETRY_TYPES}에 편입해 재시도 및 큐 포화 이력 보존을 보장하며, 본문에 포함된
     * 날짜별 중복 방지 키로 재기동 간에도 동일 일자 중복 경보를 억제한다.</p>
     */
    public void notifyWatchdogAlert(String message) {
        sendMarkdownAndLog(message, WATCHDOG_ALERT, "스케줄감시");
    }

    /** 스케줄 무응답/누락 워치독 경보 유형 — 이력 {@code type} 열(30자) 안, 구분자('|') 미포함. */
    public static final String WATCHDOG_ALERT = "WATCHDOG_ALERT";

    // ── 데이터 수집 완료 알림 ─────────────────────────────────────────────────

    /**
     * 배치 캔들 수집 완료 시 텔레그램으로 결과를 전송한다.
     *
     * @param timeframe      타임프레임 (H1, M5 등)
     * @param startDate      수집 시작일
     * @param endDate        수집 종료일
     * @param results        코인별 수집 결과
     * @param totalDurationMs 전체 소요 시간 (ms)
     */
    public void notifyDataCollectionCompleted(String timeframe,
                                               java.time.LocalDate startDate,
                                               java.time.LocalDate endDate,
                                               java.util.List<com.cryptoautotrader.api.dto.CoinCollectResult> results,
                                               long totalDurationMs) {
        if (!enabled) return;
        try {
            long successCount = results.stream().filter(com.cryptoautotrader.api.dto.CoinCollectResult::isSuccess).count();
            long totalCandleCount = results.stream().mapToLong(com.cryptoautotrader.api.dto.CoinCollectResult::getCandleCount).sum();

            StringBuilder sb = new StringBuilder();
            sb.append("✅ *데이터 수집 완료*\n\n");
            sb.append("📅 기간: `").append(startDate).append(" ~ ").append(endDate).append("`\n");
            sb.append("⏱ 타임프레임: `").append(formatTimeframe(timeframe)).append("`\n");
            sb.append("━━━━━━━━━━━━━━━━\n");

            for (com.cryptoautotrader.api.dto.CoinCollectResult r : results) {
                if (r.isSuccess()) {
                    sb.append("✅ ").append(r.getCoinPair())
                      .append(": `").append(String.format("%,d", r.getCandleCount())).append("개`")
                      .append(" (").append(formatDuration(r.getDurationMs())).append(")\n");
                } else {
                    sb.append("❌ ").append(r.getCoinPair()).append(": 실패");
                    if (r.getErrorMessage() != null && !r.getErrorMessage().isBlank()) {
                        String errShort = r.getErrorMessage().length() > 50
                                ? r.getErrorMessage().substring(0, 50) + "…"
                                : r.getErrorMessage();
                        sb.append(" — `").append(errShort).append("`");
                    }
                    sb.append("\n");
                }
            }

            sb.append("━━━━━━━━━━━━━━━━\n");
            sb.append("• 총 캔들: `").append(String.format("%,d", totalCandleCount)).append("개`\n");
            sb.append("• 소요시간: `").append(formatDuration(totalDurationMs)).append("`\n");
            sb.append("• 성공: `").append(successCount).append("/").append(results.size()).append("` 코인\n");
            sb.append("• 시각: `").append(KST_FMT.format(Instant.now())).append("`");

            sendMarkdownAndLog(sb.toString(), "DATA_COLLECTION", "데이터수집");
        } catch (Exception e) {
            log.warn("[Telegram] 데이터 수집 완료 알림 전송 실패: {}", e.getMessage());
        }
    }

    private static String formatTimeframe(String tf) {
        return switch (tf.toUpperCase()) {
            case "M1"  -> "1분봉";
            case "M5"  -> "5분봉";
            case "M15" -> "15분봉";
            case "M30" -> "30분봉";
            case "H1"  -> "1시간봉";
            case "H4"  -> "4시간봉";
            case "D1"  -> "일봉";
            default    -> tf;
        };
    }

    private static String formatDuration(long ms) {
        if (ms < 1000) return ms + "ms";
        long seconds = ms / 1000;
        if (seconds < 60) return seconds + "초";
        long minutes = seconds / 60;
        long remaining = seconds % 60;
        return minutes + "분 " + (remaining > 0 ? remaining + "초" : "");
    }

    /**
     * 전송 실패 시 재시도하는 알림 유형 — 유실되면 사람이 개입할 기회 자체가 사라지는 것들.
     *
     * <p><b>왜 필요한가 (2026-08-06 운영 DB 실측)</b>: 08-04 18:32 세션 41의 {@code STOP_LOSS}
     * 알림이 {@code success=false}로 유실됐다. 같은 급락으로 세션 43도 동시에 손절됐고 그쪽
     * 알림은 <b>1초 뒤 성공</b>했다 — 두 건이 1초 안에 몰려 텔레그램 레이트리밋에 걸린 것으로
     * 보인다. 동적 세션 7개가 워치리스트를 공유해 같은 코인을 동시에 들고 있으므로(같은 날
     * 39·45가 DOGE 동시 진입) <b>손절이 여러 건 동시에 터지는 것은 예외가 아니라 기본 패턴</b>
     * 이고, 그때마다 뒤쪽 알림이 조용히 사라진다.</p>
     *
     * <p><b>RISK_LIMIT 추가 (2026-10-21, 리뷰)</b>: 공유 풀 손실 한도·포지션별 한도·격리·판별 불가 매도·보유 코인 캔들 판정 불가 경보다.
     * 자동 정지가 기본 OFF 라 이 경보가 운영자에게 집행을 맡기는 유일한 신호인데, 1회 시도라 실패하면 집행 기회가 사라졌다.</p>
     *
     * <p><b>CLEANUP_NEEDS_HUMAN·CLEANUP_INCOMPLETE·EXCHANGE_DOWN 추가 (2026-10-21, 리뷰 동의)</b>: 정리 중단·정리 미완료(제출 결과 불명)·
     * 거래소 연결 끊김(전 세션 비상 정지) — 모두 사람이 대응해야 하는 경보다. 운영 이력에 {@code EXCHANGE_DOWN} 실패 1건(10-18)이 있다.</p>
     *
     * <p><b>CANDLE_REFRESH_REPORT 추가 (2026-10-22, 리뷰)</b>: 04:10 KST 캔들 갱신 보고 — 사람 대응 경보는 아니지만 30일 중 17일 전송 성공 미확인이라
     * 운영 점검 자료의 신뢰성을 해쳤다. 하루 한 번(많아야 두 건)이라 큐 부담은 작다. {@code CUSTOM} 전체는 넣지 않는다.</p>
     *
     * <p>호출하는 쪽은 모두 상태가 바뀔 때 한 번만 보낸다 — 다음 주기에 다시 오지 않는다. 다만 그것만으로 큐 부담이 없다고 보지 않는다:
     * 재시도 대기 동안 다른 알림은 큐에서 기다리고, 큐가 차면 실행기가 받지 않는다({@link #sendMarkdownAndLog} 가 그 실패를 기록한다).</p>
     *
     * <p>요약(TRADE_SUMMARY) 같은 정기 알림은 다음 주기에 다시 오므로 재시도하지 않는다.</p>
     *
     * <p>🔴 최종 실패: 이 유형이 재시도까지 모두 실패하면 ERROR 로그(문구는 {@link #finalFailureNote})를 남기고 이력에 {@code success=false} 로
     * 한 줄 기록한다 — 이 유형의 {@code success=false} 는 "재시도까지 모두 실패" 또는 "큐 진입 실패" 를 뜻한다. 정기 점검(10:00·22:00)이 이력을 조회해 찾는다.</p>
     */
    static final Set<String> RETRY_TYPES = Set.of(
            "STOP_LOSS", "SESSION_STOP", "RISK_LIMIT", "CLEANUP_NEEDS_HUMAN", "CLEANUP_INCOMPLETE", "EXCHANGE_DOWN",
            "CANDLE_REFRESH_REPORT", DYN_EMERGENCY, LIVE_EMERGENCY,
            HEALTH_CHECK_ALERT, BRIEFING_DAILY, WATCHDOG_ALERT);

    /** 재시도 총 횟수(최초 시도 포함) */
    private static final int RETRY_MAX_ATTEMPTS = 3;

    /** 재시도 간 대기(ms) — 레이트리밋이 아닌 실패(응답 미수신·거부)에 쓴다. 최대 추가 지연 7초. */
    private static final long[] RETRY_BACKOFF_MS = {2000L, 5000L};

    /**
     * 재시도 대기의 합계 상한(ms) — 429 의 {@code retry_after} 를 따르되, 다음 대기가 이 상한을 넘기면 기다리지 않고 최종 실패로 끝낸다.
     * 전송 실행기는 평소 스레드 1개(큐 50 이 찬 뒤에만 최대 2개)라 한 알림이 오래 붙잡으면 뒤의 알림이 밀린다.
     */
    static final long RETRY_TOTAL_WAIT_CAP_MS = 30_000L;

    /** 테스트에서만 0으로 낮춘다 — 재시도 횟수 검증에 실제 대기가 필요하지 않다. */
    long backoffMs(int attemptIndex) {
        return RETRY_BACKOFF_MS[Math.min(attemptIndex, RETRY_BACKOFF_MS.length - 1)];
    }

    /** 재시도 사이 대기 — 테스트에서 실제로 자지 않고 대기 시간만 기록하도록 바꿔 끼운다. 끼어들면 {@code false}. */
    boolean pause(long ms) {
        try {
            Thread.sleep(ms);
            return true;
        } catch (InterruptedException ie) {
            Thread.currentThread().interrupt();
            return false;
        }
    }

    /** 큐 진입 실패 이력의 본문 머리 — Q10·이력 화면에서 전송 실패와 구별한다. */
    static final String QUEUE_REJECTED_MARK = "[큐 포화 — 전송 안 함] ";

    /**
     * 큐 진입 실패 기록은 호출한 쪽 스레드(트랜잭션 안일 수 있다)에서 일어난다 — 그 트랜잭션에 섞이지 않게 새 트랜잭션으로 쓴다.
     * 바깥이 롤백돼도 기록은 남고, 기록이 실패해도 바깥의 커밋·롤백 결과는 바뀌지 않는다({@code TelegramQueueRejectTxIntegrationTest}).
     * 🔴 다만 새 연결을 잡는 동안의 대기(연결 풀)는 호출한 쪽 처리 시간에 그대로 더해진다.
     */
    @Autowired(required = false)
    private PlatformTransactionManager transactionManager;

    /**
     * 실행기에 넘긴다. 🔴 큐가 차면 실행기가 받지 않는다(2026-10-21 리뷰) — 그때 전송 함수에 닿지 않아 이력에도 남지 않던 것을,
     * 재시도 유형은 ERROR 와 이력 {@code success=false}(본문 앞에 {@link #QUEUE_REJECTED_MARK})로 남긴다. 그 밖의 유형은 WARN 만.
     */
    private void sendMarkdownAndLog(String text, String type, String sessionLabel) {
        try {
            telegramExecutor.execute(() -> doSendMarkdownAndLog(text, type, sessionLabel));
        } catch (RejectedExecutionException e) {
            if (type != null && RETRY_TYPES.contains(type)) {
                log.error("[Telegram] 🔴 {} 알림 큐 진입 실패(큐 포화) — 전송하지 못함(이력 success=false): {}", type,
                        text.substring(0, Math.min(120, text.length())));
                recordQueueRejected(type, sessionLabel, text);
            } else {
                log.warn("[Telegram] 알림 큐 포화 — {} 드롭", type);
            }
        }
    }

    private void recordQueueRejected(String type, String sessionLabel, String text) {
        TelegramNotificationLogEntity row = new TelegramNotificationLogEntity(type, sessionLabel, QUEUE_REJECTED_MARK + text, false);
        saveLogIsolated(row, "큐 진입 실패 이력 저장 실패");
    }

    /**
     * 동기 전송 및 최종 이력 저장 — {@code sendTestMessage()}, {@code sendMorningBriefingSectionSync()} 및
     * 비동기 실행기 내부에서 공용으로 사용한다. 이력은 재시도가 끝난 뒤 최종 결과로 한 줄만 남기며,
     * 호출 스레드에 열려 있는 바깥 트랜잭션의 롤백이나 제약 위반이 서로 영향을 주지 않도록
     * {@code REQUIRES_NEW}로 격리 저장한다.
     */
    // 테스트에서 이력 기록(최종 성공·최종 실패)을 직접 검증할 수 있게 package-private
    boolean doSendMarkdownAndLog(String text, String type, String sessionLabel) {
        boolean success = sendWithRetry(text, type);
        saveLogIsolated(new TelegramNotificationLogEntity(type, sessionLabel, text, success), "이력 저장 실패");
        return success;
    }

    private void saveLogIsolated(TelegramNotificationLogEntity row, String failurePrefix) {
        try {
            if (transactionManager == null) {
                logRepository.save(row);
                return;
            }
            TransactionTemplate tx = new TransactionTemplate(transactionManager);
            tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
            tx.executeWithoutResult(s -> logRepository.save(row));
        } catch (Exception e) {
            log.warn("[Telegram] {}: {}", failurePrefix, e.getMessage());
        }
    }

    /**
     * {@link #RETRY_TYPES}에 해당하면 실패 시 재시도하고, 그 외 유형은 1회만 시도한다.
     *
     * <p>대기: 429 면 응답의 {@code retry_after}(초)를 따르고, 그 밖의 실패는 {@link #backoffMs}. 대기 합계가
     * {@link #RETRY_TOTAL_WAIT_CAP_MS} 를 넘게 되면 기다리지 않고 끝낸다.</p>
     *
     * <p>이 메서드는 {@code telegramExecutor}(평소 스레드 1개, 큐 50 이 찬 뒤 최대 2개) 위에서 돈다 — 대기 동안 다른 알림은 큐(50)에서 기다리고,
     * 큐가 차면 받지 않는다(유실 — {@link #sendMarkdownAndLog} 가 재시도 유형의 큐 진입 실패를 기록한다).</p>
     */
    // 테스트에서 백오프를 0으로 낮춰 재시도 로직만 검증할 수 있게 package-private
    boolean sendWithRetry(String text, String type) {
        boolean retryable = type != null && RETRY_TYPES.contains(type);
        int attempts = retryable ? RETRY_MAX_ATTEMPTS : 1;
        long waited = 0;
        boolean anyNoResponse = false;
        Attempt last = null;
        int tried = 0;

        for (int i = 0; i < attempts; i++) {
            last = sendAttempt(text);
            tried++;
            if (last.ok()) {
                if (i > 0) {
                    log.info("[Telegram] {} 재전송 성공 ({}번째 시도)", type, i + 1);
                }
                return true;
            }
            if (last.outcome() == Outcome.NO_RESPONSE) anyNoResponse = true;
            if (i < attempts - 1) {
                long wait = last.outcome() == Outcome.RATE_LIMITED && last.retryAfterMs() >= 0 ? last.retryAfterMs() : backoffMs(i);
                if (waited + wait > RETRY_TOTAL_WAIT_CAP_MS) {
                    log.warn("[Telegram] {} 재시도 중단 — 다음 대기 {}ms 가 대기 상한 {}ms 를 넘는다(이미 {}ms)",
                            type, wait, RETRY_TOTAL_WAIT_CAP_MS, waited);
                    break;
                }
                log.warn("[Telegram] {} 전송 실패({}) — {}ms 후 재시도 ({}/{})", type, last.outcome(), wait, i + 1, attempts);
                if (!pause(wait)) return false;
                waited += wait;
            }
        }
        if (retryable) {
            log.error("[Telegram] 🔴 {} 알림 {}회 시도 — {}(이력 success=false): {}", type, tried,
                    finalFailureNote(anyNoResponse, last), text.substring(0, Math.min(120, text.length())));
        }
        return false;
    }

    /**
     * 최종 실패 문구. 응답을 못 받은 시도가 한 번이라도 있으면 그 메시지는 도착했을 수 있다 — "유실" 이 아니라 확인 실패다(2026-10-21 리뷰).
     * 모든 시도가 거부(429 포함)면 전달되지 않았다.
     */
    static String finalFailureNote(boolean anyNoResponse, Attempt last) {
        if (anyNoResponse) return "최종 실패: 전송 성공 확인 실패 — 중복 도착 가능";
        return "최종 실패: 전달되지 않음(마지막 " + (last == null ? "?" : last.outcome() + " HTTP " + last.status()) + ")";
    }

    /** 한 번 보낸 결과의 종류. */
    enum Outcome { SENT, REJECTED, RATE_LIMITED, NO_RESPONSE }

    /** 한 번 보낸 결과 — {@code retryAfterMs} 는 429 응답의 {@code retry_after}(없으면 -1). */
    record Attempt(Outcome outcome, int status, long retryAfterMs) {
        static Attempt sent() { return new Attempt(Outcome.SENT, 200, -1); }
        static Attempt rejected(int status) { return new Attempt(Outcome.REJECTED, status, -1); }
        static Attempt rateLimited(long retryAfterMs) { return new Attempt(Outcome.RATE_LIMITED, 429, retryAfterMs); }
        static Attempt noResponse() { return new Attempt(Outcome.NO_RESPONSE, -1, -1); }
        boolean ok() { return outcome == Outcome.SENT; }
    }

    /**
     * Markdown 형식 메시지 전송.
     *
     * <p><b>서식 오류(400)면 서식 없이 한 번 다시 보낸다 (2026-09-01)</b>.
     * {@link #escapeMarkdownV2} 는 {@code *} {@code [} {@code ]} <code>`</code> 를 일부러
     * 이스케이프하지 않는다 — 알림 템플릿이 그 문자로 굵게·코드 서식을 쓰기 때문이다.
     * 템플릿은 짝을 맞춰 쓰니 안전하지만, <b>밖에서 온 텍스트</b>(LLM 응답, 외부 오류 문구)는
     * 짝이 안 맞을 수 있고 그러면 텔레그램이 400 을 돌려 <b>메시지가 통째로 사라진다</b>.
     * 서식을 잃는 편이 내용을 잃는 것보다 낫다.</p>
     *
     * <p>🔴 <b>평문 재전송은 400 에만 한다 (2026-10-21 리뷰)</b> — 429(레이트리밋)에 곧바로 평문을 보내면 같은 제한에 또 걸리고 요청만 늘어난다.
     * 429 는 {@code retry_after} 를 돌려주고 대기는 {@link #sendWithRetry} 가 정한다. 그 밖의 거부(401·403·5xx 등)도 서식 문제가 아니라 다시 보내지 않는다.</p>
     *
     * <p><b>전송 계층 오류(타임아웃 등)에는 폴백하지 않는다</b> — 응답을 못 받았을 뿐
     * 메시지는 이미 도착했을 수 있고, 그 상태에서 재전송하면 중복 알림이 된다.
     * 실제로 2026-09-01 10:12 세션 LLM 분석은 {@code success=false} 로 기록됐지만
     * 메시지는 정상 도착했다 — 응답 수신에만 실패한 경우다.</p>
     *
     * @return 전송 성공 여부
     */
    public boolean sendMarkdown(String text) {
        return sendAttempt(text).ok();
    }

    /** {@link #sendMarkdown} 의 본체 — 실패의 종류(거부·레이트리밋·응답 미수신)를 재시도에 넘긴다. */
    Attempt sendAttempt(String text) {
        // 2026-12-22 1월 준비: 4,000자 초과는 줄바꿈 경계로 나눠 차례로 보낸다(텔레그램 4,096자 상한). 이하는 기존 경로 그대로.
        if (enabled && text != null && text.length() > SPLIT_THRESHOLD) {
            List<String> chunks = splitMessage(text, SPLIT_CHUNK_MAX);
            Attempt last = Attempt.sent();
            for (String chunk : chunks) {
                last = sendSingleAttempt(chunk);
                if (!last.ok()) return last;   // 앞 청크는 이미 도착 — 재시도 시 중복 가능(설계 한계, 증적 README 참조)
            }
            return last;
        }
        return sendSingleAttempt(text);
    }

    /** 텔레그램 단일 메시지 상한. */
    static final int TELEGRAM_MAX_LENGTH = 4096;
    /** 이 길이 이하는 나누지 않는다. */
    static final int SPLIT_THRESHOLD = 4000;
    /** 청크 본문 상한 — MarkdownV2 이스케이프·(i/N) 머리말 여유. */
    static final int SPLIT_CHUNK_MAX = 3900;

    /**
     * 긴 메시지를 {@code maxLength} 이하 청크로 나눈다. 줄바꿈 경계를 우선하고, 한 줄이 너무 길면 강제로 자른다.
     * 2개 이상이면 각 청크 앞에 {@code (i/N)\n} 머리말을 붙이며 머리말 포함 길이도 {@code maxLength} 이하다.
     * null·빈 문자열은 빈 목록, {@code maxLength} 이하는 원문 1개.
     */
    static List<String> splitMessage(String text, int maxLength) {
        if (text == null || text.isEmpty()) return List.of();
        int max = maxLength <= 0 ? SPLIT_CHUNK_MAX : Math.min(maxLength, TELEGRAM_MAX_LENGTH);
        if (text.length() <= max) return List.of(text);
        // 머리말 "(N/N)\n" 길이는 N 에 따라 달라진다 — 청크 수가 안정될 때까지 다시 나눈다.
        int n = 2;
        for (int guard = 0; guard < 10; guard++) {
            int prefix = prefixLength(n, n);
            int body = max - prefix;
            if (body < 1) break;                       // 머리말조차 못 담는 극소 상한 — 머리말 없이 나눈다
            List<String> parts = cut(text, body);
            if (prefixLength(parts.size(), parts.size()) == prefix) {
                int total = parts.size();
                List<String> out = new java.util.ArrayList<>(total);
                for (int k = 0; k < total; k++) out.add("(" + (k + 1) + "/" + total + ")\n" + parts.get(k));
                return out;
            }
            n = parts.size();
        }
        return cut(text, max);
    }

    private static int prefixLength(int i, int n) {
        return String.valueOf(i).length() + String.valueOf(n).length() + 4;   // "(" "/" ")" "\n" — i<=n 이므로 i=n 이 최대
    }

    /** 줄바꿈 우선으로 {@code body} 이하 조각으로 자른다(조각 끝 개행 하나는 경계로 소비). */
    private static List<String> cut(String text, int body) {
        List<String> parts = new java.util.ArrayList<>();
        int pos = 0;
        while (pos < text.length()) {
            int end = Math.min(text.length(), pos + body);
            boolean nlCut = false;
            if (end < text.length()) {
                int nl = text.lastIndexOf('\n', end);   // 개행 자체는 본문에서 빠지므로 end 위치까지 허용
                if (nl > pos) { end = nl; nlCut = true; }
            }
            parts.add(text.substring(pos, end));
            pos = nlCut ? end + 1 : end;
        }
        if (!parts.isEmpty()) {
            int last = parts.size() - 1;
            String tail = parts.get(last);
            if (tail.endsWith("\n")) parts.set(last, tail = tail.substring(0, tail.length() - 1));   // 원문 끝 개행 하나는 경계로 본다
            if (tail.isEmpty()) parts.remove(last);
        }
        return parts;
    }

    private Attempt sendSingleAttempt(String text) {
        if (!enabled) {
            log.debug("[Telegram] 알림 비활성화 상태. 메시지 스킵: {}", text.substring(0, Math.min(50, text.length())));
            return Attempt.sent();
        }
        Reply r = post(escapeMarkdownV2(text), "MarkdownV2");
        if (r.status() == 200) {
            log.info("[Telegram] 메시지 전송 성공");
            return Attempt.sent();
        }
        if (r.status() == 400) {
            log.warn("[Telegram] MarkdownV2 거부(HTTP 400) — 서식 없이 재전송한다");
            return toAttempt(post(text, null));
        }
        return toAttempt(r);   // 429·그 밖의 거부·응답 미수신 — 평문으로 다시 보내지 않는다
    }

    private static Attempt toAttempt(Reply r) {
        if (r.status() == 200) return Attempt.sent();
        if (r.status() == 429) return Attempt.rateLimited(r.retryAfterSec() >= 0 ? r.retryAfterSec() * 1000L : -1);
        if (r.status() > 0) return Attempt.rejected(r.status());
        return Attempt.noResponse();
    }

    /**
     * 서식 없이 그대로 전송한다. {@code parse_mode} 를 붙이지 않으므로 어떤 문자가
     * 들어있든 파싱 오류가 나지 않는다.
     */
    boolean sendPlain(String text) {
        if (!enabled) return true;
        return post(text, null).status() == 200;
    }

    /** sendMessage 응답 — 상태코드와 429 의 {@code parameters.retry_after}(초, 없으면 -1). */
    private record Reply(int status, long retryAfterSec) {}

    /**
     * sendMessage 호출 — HTTP 상태코드를 그대로 돌려준다.
     *
     * <p><b>응답을 받지 못한 경우에만 {@code -1}</b> 이다. "거부당함"과 "모름"을 구별해야
     * 폴백 여부를 정할 수 있다 — 둘을 같은 {@code false} 로 뭉개면 중복 발송을 막을 수 없다.</p>
     */
    private Reply post(String text, String parseMode) {
        try {
            String body = objectMapper.writeValueAsString(
                    new SendMessageRequest(chatId, text, parseMode));

            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(telegramApi + botToken + "/sendMessage"))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(body))
                    .timeout(requestTimeout)
                    .build();

            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() != 200) {
                log.warn("[Telegram] 메시지 전송 거부: HTTP {} / {}", response.statusCode(), response.body());
            }
            return new Reply(response.statusCode(), response.statusCode() == 429 ? retryAfterSec(response.body()) : -1);
        } catch (Exception e) {
            log.error("[Telegram] 메시지 전송 중 오류(응답 미수신): {}", e.getMessage());
            return new Reply(-1, -1);
        }
    }

    /** 429 응답 본문 {@code {"ok":false,"error_code":429,"parameters":{"retry_after":N}}} 의 N(초). 없거나 읽을 수 없으면 -1. */
    private long retryAfterSec(String body) {
        try {
            com.fasterxml.jackson.databind.JsonNode n = objectMapper.readTree(body).path("parameters").path("retry_after");
            return n.canConvertToLong() && n.asLong() >= 0 ? n.asLong() : -1;
        } catch (Exception e) {
            return -1;
        }
    }

    private String escapeMarkdownV2(String text) {
        return text
                .replace("_", "\\_")
                .replace(".", "\\.")
                .replace("!", "\\!")
                .replace("#", "\\#")
                .replace("+", "\\+")
                .replace("-", "\\-")
                .replace("=", "\\=")
                .replace("|", "\\|")
                .replace("{", "\\{")
                .replace("}", "\\}")
                .replace("<", "\\<")
                .replace(">", "\\>")
                .replace("(", "\\(")
                .replace(")", "\\)")
                .replace("~", "\\~");
    }

    // parse_mode 가 null 이면 필드 자체를 빼고 보낸다 — 평문 전송은 서식을
    // 지정하지 않는 것이지 "null 이라는 서식"을 지정하는 게 아니다.
    @com.fasterxml.jackson.annotation.JsonInclude(
            com.fasterxml.jackson.annotation.JsonInclude.Include.NON_NULL)
    record SendMessageRequest(String chat_id, String text, String parse_mode) {}

    int bufferedTradeEvents() { return tradeBuffer.size(); }

    long droppedWhileDisabled() { return droppedWhileDisabled.get(); }

    void setStartedAtForTest(Instant v) { this.startedAt = v; }

    record TradeEvent(
            String sessionLabel, String coinPair, String side,
            BigDecimal price, BigDecimal quantity, BigDecimal fee,
            BigDecimal realizedPnl, String reason, Instant time
    ) {}
}
