package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.ExchangeHealthResponse;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * 거래소 헬스 모니터
 * - 30초마다 Upbit API latency 측정
 * - 상태: UP (< 3초), DEGRADED (3~10초), DOWN (응답 없음)
 * - DOWN 감지 시 ExchangeDownEvent 발행 → 노출 실자금 세션 정지, 무노출 세션 신규 진입 보류
 * - 2026-12-21 오탐 대응: 점검 요청만 연속 실패하고 최근 {@value #QUOTATION_EVIDENCE_SECONDS}초 안에 다른 시세 경로
 *   (공개 REST 200 또는 실제 WS 틱)가 살아 있으면 DOWN 을 선언하지 않는다(DEGRADED + 신규 진입 보류만).
 *   실패할 때마다 점검 전용 연결을 새로 만들어 멈춘 연결 재사용을 끊는다.
 *   근거: docs/evidence/exchange-health-false-positive-20261221/README.md
 * - 최근 5분 latency 이력 유지 (최대 10건)
 */
@Service
@Slf4j
public class ExchangeHealthMonitor {
    @Autowired
    private ExchangeOutageNotifications exchangeOutageNotifications;

    @org.springframework.beans.factory.annotation.Autowired
    private ExchangeOutageEntryHold exchangeOutageEntryHold = new ExchangeOutageEntryHold();

    /**
     * 🔴 기본값은 업비트다. 실제 프로세스 재시작 시험만 JVM 시스템 속성 {@code upbit.health-check-url} 로 거래소 대역을
     * 가리킨다 (2026-10-13) — 외부 인터넷을 막은 시험 환경에서 이 확인이 실패하면 "거래소 DOWN" → 전체 비상 정지가
     * 일어나 시험과 무관한 경로가 끼어든다.
     */
    private static final String HEALTH_CHECK_URL = java.util.Objects.requireNonNullElse(
            com.cryptoautotrader.exchange.TestHooks.require("upbit.health-check-url"), "https://api.upbit.com/v1/market/all");
    private static final long DEGRADED_THRESHOLD_MS = 3000;
    private static final int MAX_LATENCY_HISTORY = 10;

    /** 시세 생존 교차 확인 창 — 캔들 수집이 1분 주기라 한 주기를 놓쳐도 근거가 남도록 90초. */
    static final long QUOTATION_EVIDENCE_SECONDS = 90;

    /** 실패 시 새 연결로 바꾸기 위해 가변이다(점검 스레드에서만 교체). */
    private volatile HttpClient httpClient;
    /** 공개 시세 REST 마지막 성공 시각 공급자 — 기본은 프로세스 공용 기록, 시험만 바꾼다. */
    private volatile java.util.function.Supplier<Instant> restQuotationSuccess =
            com.cryptoautotrader.exchange.upbit.UpbitQuotationLiveness::lastSuccessAt;
    /** 마지막 실제 WS 틱 시각 — {@link #lastWsTickAt}와 달리 연결 성립·부팅 때 리셋하지 않는다(교차 확인 근거). */
    private volatile Instant lastRealWsTickAt;
    /** 이번 실패 구간에 "점검 경로만 실패" 알림을 이미 보냈는가 — UP 에서 초기화. */
    private volatile boolean probeOnlyNotified = false;
    private final ApplicationEventPublisher eventPublisher;
    private final List<Long> recentLatencies = new CopyOnWriteArrayList<>();

    private static final int DOWN_THRESHOLD = 3; // 연속 N회 실패 시 DOWN 선언

    /** 확인 주소 — 기본은 {@link #HEALTH_CHECK_URL}. 같은 패키지 시험만 바꾼다(실제 HTTP 응답으로 상태 전이를 재현). */
    private volatile URI healthCheckUri = URI.create(HEALTH_CHECK_URL);

    void healthCheckUriForTest(URI uri) {
        this.healthCheckUri = uri == null ? URI.create(HEALTH_CHECK_URL) : uri;
    }

    /** 시험 전용 — 교차 확인 근거(공개 REST 마지막 성공·실제 WS 틱)를 고정한다. {@code null}은 근거 없음. */
    void quotationEvidenceForTest(Instant restSuccessAt, Instant realWsTickAt) {
        this.restQuotationSuccess = () -> restSuccessAt;
        this.lastRealWsTickAt = realWsTickAt;
    }

    private volatile String status = "UP";
    /**
     * DOWN 을 선언한 뒤 아직 복구 이벤트를 내지 않았는가 (2026-10-19). 복구는 직전 상태가 아니라 <b>이 표시</b>로 판정한다 —
     * 종전에는 {@code DOWN → UP} 직행만 복구로 봐서, 점검 재개 직후처럼 느린 응답으로 {@code DOWN → DEGRADED → UP} 을 거치면
     * 복구 이벤트가 나지 않았다(비상 정지된 세션이 영영 재시작되지 않는다).
     */
    private volatile boolean downUnrecovered = false;
    private volatile long latencyMs = 0;
    private volatile Instant lastCheckedAt;
    private volatile boolean webSocketConnected = false;
    private volatile Instant wsDisconnectedSince;
    private volatile int consecutiveFailCount = 0;
    /** 마지막으로 실제 WS 틱(체결)을 받은 시각 — "연결됨이지만 조용히 멎은" 상태 감지용 */
    private volatile Instant lastWsTickAt;

    /** §16 — Micrometer 메트릭 */
    @Autowired(required = false)
    private MeterRegistry meterRegistry;

    public ExchangeHealthMonitor(ApplicationEventPublisher eventPublisher) {
        this.eventPublisher = eventPublisher;
        this.httpClient = newProbeClient();
        // 부팅 시각을 틱 기준으로 초기화 — WS가 한 번도 연결되지 않아도(never-connected)
        // 임계 시간 후 stale로 판정돼 REST 폴백이 켜지도록.
        this.lastWsTickAt = Instant.now();
    }

    /**
     * 30초마다 거래소 상태 체크
     */
    @Scheduled(fixedDelay = 30000, initialDelay = 10000)
    public void checkHealth() {
        long start = System.currentTimeMillis();
        try {
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(healthCheckUri)
                    .header("Accept", "application/json")
                    .GET()
                    .timeout(Duration.ofSeconds(10))
                    .build();

            HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            long elapsed = System.currentTimeMillis() - start;

            latencyMs = elapsed;
            lastCheckedAt = Instant.now();
            addLatency(elapsed);

            if (response.statusCode() == 200) {
                consecutiveFailCount = 0;
                if (elapsed > DEGRADED_THRESHOLD_MS) {
                    updateStatus("DEGRADED");
                    log.warn("거래소 응답 지연: {}ms", elapsed);
                } else {
                    updateStatus("UP");
                }
            } else {
                consecutiveFailCount++;
                log.warn("거래소 비정상 응답: status={}, latency={}ms (연속 실패 {}/{}회)",
                        response.statusCode(), elapsed, consecutiveFailCount, DOWN_THRESHOLD);
                escalateAfterFailure();
            }

        } catch (Exception e) {
            long elapsed = System.currentTimeMillis() - start;
            latencyMs = elapsed;
            lastCheckedAt = Instant.now();
            addLatency(elapsed);
            consecutiveFailCount++;
            log.warn("거래소 연결 실패 ({}/{}회): {} ({}ms)",
                    consecutiveFailCount, DOWN_THRESHOLD, e.getMessage(), elapsed);
            // 멈춘 연결(응답 없는 HTTP/2 연결 등)을 다음 점검에서 재사용하지 않도록 점검 전용 연결을 새로 만든다.
            httpClient = newProbeClient();
            escalateAfterFailure();
        }
    }

    private static HttpClient newProbeClient() {
        return HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(10))
                .build();
    }

    /**
     * 점검 실패 뒤 상태 결정. 임계 미만은 DEGRADED. 임계 이상이어도 다른 시세 경로가 최근
     * {@value #QUOTATION_EVIDENCE_SECONDS}초 안에 살아 있으면 DOWN 대신 DEGRADED(신규 진입 보류는 유지)로 둔다.
     * 12-17 처럼 모든 시세 경로가 함께 멈추면 근거가 없어 종전대로 DOWN 이다.
     */
    private void escalateAfterFailure() {
        if (consecutiveFailCount < DOWN_THRESHOLD) {
            updateStatus("DEGRADED");
            return;
        }
        String evidence = quotationAliveEvidence();
        if (evidence != null) {
            updateStatus("DEGRADED");
            log.warn("상태 점검 요청만 연속 {}회 실패 — 다른 시세 경로 정상({}) → DOWN 선언 보류, 신규 진입 보류 유지",
                    consecutiveFailCount, evidence);
            if (!probeOnlyNotified) {
                probeOnlyNotified = true;
                if (exchangeOutageNotifications != null) {
                    try {
                        exchangeOutageNotifications.probeOnlyFailure(consecutiveFailCount, evidence);
                    } catch (Exception ne) {
                        log.warn("점검 경로 단독 실패 알림 실패: {}", ne.getMessage());
                    }
                }
            }
            return;
        }
        updateStatus("DOWN");
        log.error("거래소 연속 {}회 실패 — DOWN 선언", consecutiveFailCount);
    }

    /** 최근 창 안의 독립 시세 생존 근거 설명, 없으면 {@code null}. */
    String quotationAliveEvidence() {
        Instant now = Instant.now();
        StringBuilder sb = new StringBuilder();
        Instant rest = restQuotationSuccess.get();
        if (rest != null) {
            long age = Duration.between(rest, now).getSeconds();
            if (age >= 0 && age <= QUOTATION_EVIDENCE_SECONDS) sb.append("공개 REST ").append(age).append("초 전 성공");
        }
        Instant ws = lastRealWsTickAt;
        if (ws != null) {
            long age = Duration.between(ws, now).getSeconds();
            if (age >= 0 && age <= QUOTATION_EVIDENCE_SECONDS) {
                if (sb.length() > 0) sb.append(", ");
                sb.append("WS 틱 ").append(age).append("초 전");
            }
        }
        return sb.length() == 0 ? null : sb.toString();
    }

    /**
     * 현재 거래소 상태 조회
     */
    public ExchangeHealthResponse getHealthStatus() {
        return ExchangeHealthResponse.builder()
                .status(status)
                .latencyMs(latencyMs)
                .webSocketConnected(webSocketConnected)
                .lastCheckedAt(lastCheckedAt)
                .recentLatencies(List.copyOf(recentLatencies))
                .build();
    }

    /**
     * 현재 상태 문자열 반환 (TradingStatusResponse 용)
     */
    public String getStatus() {
        return status;
    }

    /**
     * FD10 — 최근 헬스체크 응답 지연(ms) 읽기 전용 반환.
     */
    public long getLatestLatencyMs() {
        return latencyMs;
    }

    /**
     * FD10 — 연속 헬스체크 실패 횟수 읽기 전용 반환.
     */
    public int getConsecutiveFailCount() {
        return consecutiveFailCount;
    }

    /**
     * FD10 — 업비트 WebSocket 연결 상태 읽기 전용 반환.
     */
    public boolean isWebSocketConnected() {
        return webSocketConnected;
    }

    /**
     * WebSocket 연결 상태 갱신 (UpbitWebSocketClient에서 호출)
     */
    public void setWebSocketConnected(boolean connected) {
        boolean wasConnected = this.webSocketConnected;
        this.webSocketConnected = connected;
        if (!connected) {
            if (wasConnected || wsDisconnectedSince == null) {
                wsDisconnectedSince = Instant.now();
            }
            log.warn("WebSocket 연결 해제 감지");
        } else {
            if (wsDisconnectedSince != null) {
                log.info("WebSocket 재연결 — REST fallback 해제 (끊김 {}초)",
                        Duration.between(wsDisconnectedSince, Instant.now()).getSeconds());
                // §16 — WS 재연결 횟수 카운터 (Prometheus: exchange_ws_reconnect_total)
                if (meterRegistry != null) {
                    Counter.builder("exchange.ws.reconnect")
                            .description("WebSocket 재연결 횟수")
                            .register(meterRegistry)
                            .increment();
                }
            }
            wsDisconnectedSince = null;
            // 연결 성립 시점을 틱 기준시각으로 리셋 — 재연결 직후 오탐(즉시 stale) 방지
            lastWsTickAt = Instant.now();
        }
    }

    /**
     * §9 — 실제 WS 틱(체결 메시지) 수신 시각 기록.
     * WS 리스너에서만 호출(REST 폴백 이벤트는 제외)해야 "조용히 멎은 WS"를 구분할 수 있다.
     */
    public void markWsTick() {
        Instant now = Instant.now();
        this.lastWsTickAt = now;
        this.lastRealWsTickAt = now;
    }

    /**
     * §9 — WS 끊김이 지정 시간 이상 지속되었는지 판단(명시적 연결해제 기준).
     * @param thresholdSeconds 임계 초 (예: 30)
     */
    public boolean isWsDownLongerThan(long thresholdSeconds) {
        Instant since = wsDisconnectedSince;
        if (since == null || webSocketConnected) return false;
        return Duration.between(since, Instant.now()).getSeconds() >= thresholdSeconds;
    }

    /**
     * §9 — 실시간 틱 신선도 기반 정지 감지(연결 플래그 무관).
     * 소켓이 "연결됨"인데 데이터만 안 오는 조용한 정지(silent stall)뿐 아니라,
     * WS가 한 번도 연결되지 않은(never-connected) 경우까지 포괄한다 — 어느 쪽이든
     * 실시간 가격이 안 들어오면 손절 감시가 굶으므로 REST 폴백이 필요하다.
     * 부팅 시 lastWsTickAt이 초기화되고, 실제 WS 틱마다 markWsTick()으로 갱신된다.
     */
    public boolean isWsStale(long thresholdSeconds) {
        Instant t = lastWsTickAt;
        if (t == null) return false;
        return Duration.between(t, Instant.now()).getSeconds() >= thresholdSeconds;
    }

    /**
     * §9 — WS가 실질적으로 불건전한 상태(명시적 다운 OR 조용한 정지). REST 폴백 발동 기준.
     */
    public boolean isWsUnhealthy(long thresholdSeconds) {
        return isWsDownLongerThan(thresholdSeconds) || isWsStale(thresholdSeconds);
    }

    // ── 내부 메서드 ───────────────────────────────────────────

    void updateStatus(String newStatus) {
        boolean released = exchangeOutageEntryHold.update(newStatus, consecutiveFailCount);
        if (released && exchangeOutageNotifications != null) exchangeOutageNotifications.released();
        String oldStatus = this.status;
        this.status = newStatus;
        if ("UP".equals(newStatus)) probeOnlyNotified = false;

        if (!oldStatus.equals(newStatus)) {
            log.info("거래소 상태 변경: {} → {}", oldStatus, newStatus);

            // DOWN 감지 시 이벤트 발행 → LiveTradingService가 리스닝
            if ("DOWN".equals(newStatus)) {
                downUnrecovered = true;
                String reason = String.format("Upbit 시세 API(market/all) 연속 %d회 무응답", consecutiveFailCount);
                log.error("거래소 DOWN 감지 — ExchangeDownEvent 발행 ({})", reason);
                eventPublisher.publishEvent(new ExchangeDownEvent(this, reason));
                // §16 — 거래소 DOWN 이벤트 카운터 (Prometheus: exchange_down_event_total)
                if (meterRegistry != null) {
                    Counter.builder("exchange.down.event")
                            .description("거래소 DOWN 감지 이벤트 횟수")
                            .register(meterRegistry)
                            .increment();
                }
            }

            // DOWN 후 UP 복구 시 이벤트 발행 → LiveTradingService가 세션 자동 재시작 (DEGRADED 를 거쳐도 — 위 표시 참조)
            if ("UP".equals(newStatus) && downUnrecovered) {
                downUnrecovered = false;
                log.info("거래소 DOWN → UP 복구 감지 (직전 {}) — ExchangeRecoveredEvent 발행", oldStatus);
                eventPublisher.publishEvent(new ExchangeRecoveredEvent(this, "DOWN"));
            }
        }
    }

    private void addLatency(long latency) {
        recentLatencies.add(latency);
        // 최근 10건만 유지 (약 5분치)
        while (recentLatencies.size() > MAX_LATENCY_HISTORY) {
            recentLatencies.remove(0);
        }
    }
}
