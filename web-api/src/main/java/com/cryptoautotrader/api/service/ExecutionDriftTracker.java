package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.entity.ExecutionDriftLogEntity;
import com.cryptoautotrader.api.repository.ExecutionDriftLogRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 20260415_analy.md Tier 3 §14 — 실전/백테스트 drift 트래커.
 *
 * <p>실전 체결가(fillPrice)와 신호 생성 시 가정 체결가(signalPrice)의 편차를
 * 거래별로 {@link ExecutionDriftLogEntity}에 기록하고, 7일 누적 평균 slippage 가
 * {@value #ALERT_THRESHOLD_PCT}% 이상이면 경고 로그를 남긴다.</p>
 *
 * <p>호출 시점: {@code LiveTradingService} 또는 {@code OrderExecutionEngine} 에서
 * 주문이 체결될 때 {@link #record} 를 호출한다.</p>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class ExecutionDriftTracker {

    /** 7일 누적 평균 slippage 경고 임계치(%) — 이를 초과하면 전략 재검증 필요 */
    static final double ALERT_THRESHOLD_PCT = 0.5;

    /** 알림 쿨다운 — 같은 전략은 이 시간 내 재발송하지 않는다 (7일 롤링 평균이라 값이 거의 안 변함) */
    static final long ALERT_COOLDOWN_HOURS = 24;

    /** 쿨다운 중이라도 평균값이 이 폭(%p) 이상 변하면 즉시 재발송 */
    static final double ALERT_RESEND_DELTA_PCT = 0.1;

    private final ExecutionDriftLogRepository driftRepo;
    private final TelegramNotificationService telegramService;

    /**
     * 독립 트랜잭션(REQUIRES_NEW) 실행용 매니저 (FD13).
     * 생성자 시그니처 호환을 위해 선택적 필드 주입을 사용한다.
     */
    @Autowired(required = false)
    private PlatformTransactionManager txManager;

    /** 전략별 마지막 알림 상태 — 재시작 시 초기화되어 1회 재발송될 수 있음(허용) */
    private final Map<String, AlertState> lastAlerts = new ConcurrentHashMap<>();

    /**
     * 주문 제출 직전~응답 수신 지연(ms) 인메모리 임시 버퍼 (V104, orderId → latencyMs).
     * 주문 엔티티에 영속하지 않으며 정산 기록 시 1회 소비된다. 재기동·재조정 정산은 NULL 유지.
     * 단일 모니터 락 기반 LRU LinkedHashMap 으로 동시 삽입 시에도 {@value #MAX_PENDING_LATENCY_ENTRIES} 상한을 엄격히 보장한다.
     */
    static final int MAX_PENDING_LATENCY_ENTRIES = 2048;
    private final Map<Long, Long> orderSubmitLatencyMs = Collections.synchronizedMap(
            new LinkedHashMap<>(64, 0.75f, false) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<Long, Long> eldest) {
                    return size() > MAX_PENDING_LATENCY_ENTRIES;
                }
            });

    private record AlertState(Instant sentAt, double valuePct) {}

    /**
     * 거래소 주문 생성 HTTP 왕복 지연(ms)을 메모리 버퍼에 임시 기록한다 (V104).
     * {@code orderId == null} 이거나 음수 지연이면 무시하며, LRU 상한 초과 시 가장 오래된 1건만 원자적으로 축출한다.
     */
    public void recordOrderSubmitLatency(Long orderId, long latencyMs) {
        if (orderId == null || latencyMs < 0L) {
            return;
        }
        orderSubmitLatencyMs.put(orderId, latencyMs);
    }

    /** 기록된 주문 제출 지연(ms)을 1회 소비하며 반환한다. 없으면 {@code null}. */
    Long consumeOrderSubmitLatency(Long orderId) {
        return orderId == null ? null : orderSubmitLatencyMs.remove(orderId);
    }

    /** 테스트용 버퍼 현재 크기 조회. */
    int pendingLatencyBufferSize() {
        return orderSubmitLatencyMs.size();
    }

    /**
     * 체결 완료 시 drift 기록.
     *
     * @param sessionId    세션 ID
     * @param sessionKind  세션 출처 (LIVE | DYNAMIC | DYN_PAPER | PAPER) — 별도 시퀀스라 ID만으로는 모호하다
     * @param coinPair     코인 페어 (예: KRW-BTC)
     * @param strategyType 전략명
     * @param side         BUY | SELL
     * @param signalPrice  신호 생성 시 가정 체결가 (캔들 종가 등)
     * @param fillPrice    실제 체결가
     * @param executedAt   체결 시각
     */
    @Transactional
    public void record(Long sessionId, String sessionKind, String coinPair, String strategyType,
                       String side, BigDecimal signalPrice, BigDecimal fillPrice,
                       Instant executedAt) {
        saveDrift(sessionId, sessionKind, coinPair, strategyType, side, signalPrice, fillPrice, executedAt, null, null);
    }

    /**
     * 독립 트랜잭션({@code REQUIRES_NEW})으로 체결 drift 를 기록한다 (FD13).
     *
     * <p>정산·청산 커밋 이후({@code afterCommit}) 또는 외부 트랜잭션 경계 밖에서 호출되며,
     * 저장 실패가 정산·청산 트랜잭션을 롤백하거나 호출자에게 전파되지 않도록 격리한다.
     * {@code orderId} 가 주어지면 주문당 최대 1회만 기록하며(중복 시 조용히 생략),
     * {@link #recordOrderSubmitLatency(Long, long)} 로 계측된 지연(ms)이 있으면 자동 매칭한다.</p>
     */
    public void recordInNewTransaction(Long sessionId, String sessionKind, String coinPair, String strategyType,
                                       String side, BigDecimal signalPrice, BigDecimal fillPrice,
                                       Instant executedAt, Long orderId) {
        recordInNewTransaction(sessionId, sessionKind, coinPair, strategyType, side,
                signalPrice, fillPrice, executedAt, orderId, null);
    }

    /**
     * 독립 트랜잭션({@code REQUIRES_NEW})으로 체결 drift 와 주문 제출 지연(ms)을 함께 기록한다 (FD13 V104).
     *
     * @param latencyMs 명시적 주문 제출 지연(ms, null 이면 {@code orderId} 매칭 버퍼를 조회, 없으면 NULL 저장)
     */
    public void recordInNewTransaction(Long sessionId, String sessionKind, String coinPair, String strategyType,
                                       String side, BigDecimal signalPrice, BigDecimal fillPrice,
                                       Instant executedAt, Long orderId, Long latencyMs) {
        if (!isValidInput(sessionId, coinPair, side, signalPrice, fillPrice)) {
            return;
        }
        Long resolvedLatencyMs = (latencyMs != null && latencyMs >= 0L)
                ? latencyMs
                : consumeOrderSubmitLatency(orderId);
        try {
            if (txManager != null) {
                TransactionTemplate tx = new TransactionTemplate(txManager);
                tx.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
                tx.executeWithoutResult(status -> saveDrift(
                        sessionId, sessionKind, coinPair, strategyType, side,
                        signalPrice, fillPrice, executedAt, orderId, resolvedLatencyMs));
            } else {
                saveDrift(sessionId, sessionKind, coinPair, strategyType, side,
                        signalPrice, fillPrice, executedAt, orderId, resolvedLatencyMs);
            }
        } catch (DataIntegrityViolationException dup) {
            log.debug("[DriftTracker] 동일 orderId 중복 기록 생략 (orderId={}, {} {})",
                    orderId, coinPair, side);
        } catch (RuntimeException ex) {
            log.warn("[DriftTracker] 독립 트랜잭션 기록 실패 — 정산/매매에는 영향 없음 (orderId={}, {}#{} {} {}): {}",
                    orderId, sessionKind, sessionId, coinPair, side, ex.getMessage());
        }
    }

    private boolean isValidInput(Long sessionId, String coinPair, String side,
                                 BigDecimal signalPrice, BigDecimal fillPrice) {
        return sessionId != null
                && coinPair != null && !coinPair.isBlank()
                && side != null && !side.isBlank()
                && signalPrice != null && signalPrice.signum() > 0
                && fillPrice != null && fillPrice.signum() > 0;
    }

    private void saveDrift(Long sessionId, String sessionKind, String coinPair, String strategyType,
                           String side, BigDecimal signalPrice, BigDecimal fillPrice,
                           Instant executedAt, Long orderId, Long latencyMs) {
        if (!isValidInput(sessionId, coinPair, side, signalPrice, fillPrice)) {
            return; // 가정가/체결가/필수키 없으면 기록 생략
        }
        if (orderId != null && driftRepo.existsByOrderId(orderId)) {
            log.debug("[DriftTracker] 이미 기록된 주문 생략 (orderId={})", orderId);
            return;
        }
        String resolvedStrategy = (strategyType == null || strategyType.isBlank()) ? "UNKNOWN" : strategyType;
        Instant resolvedExecutedAt = executedAt != null ? executedAt : Instant.now();

        BigDecimal slippagePct = fillPrice.subtract(signalPrice)
                .divide(signalPrice, 6, RoundingMode.HALF_UP)
                .multiply(BigDecimal.valueOf(100));

        Long safeLatencyMs = (latencyMs != null && latencyMs >= 0L) ? latencyMs : null;

        ExecutionDriftLogEntity record = ExecutionDriftLogEntity.builder()
                .sessionId(sessionId)
                .sessionKind(sessionKind)
                .coinPair(coinPair)
                .strategyType(resolvedStrategy)
                .side(side)
                .signalPrice(signalPrice)
                .fillPrice(fillPrice)
                .slippagePct(slippagePct)
                .latencyMs(safeLatencyMs)
                .executedAt(resolvedExecutedAt)
                .orderId(orderId)
                .build();
        driftRepo.save(record);

        log.info("[DriftTracker] {} {} 체결 — 신호가:{} 체결가:{} slippage:{}% latencyMs:{} (orderId={})",
                resolvedStrategy, side, signalPrice, fillPrice, slippagePct, safeLatencyMs, orderId);
    }

    /**
     * 1시간마다 전략별 7일 평균 slippage 점검.
     * 임계치 초과 시 경고 로그 + Telegram 알림.
     *
     * <p>알림 쿨다운: 7일 롤링 평균은 시간당 거의 변하지 않아 같은 값이 매시간 재발송되던
     * 문제(2026-07-08, 오탐 1건이 최대 168통)를 막기 위해, 전략별 {@value #ALERT_COOLDOWN_HOURS}시간
     * 내 재발송을 억제한다. 단 평균값이 {@value #ALERT_RESEND_DELTA_PCT}%p 이상 변하면 즉시 재발송.</p>
     */
    @Scheduled(fixedDelay = 3_600_000)
    public void checkDriftAlert() {
        Instant since = Instant.now().minus(7, ChronoUnit.DAYS);

        // 실거래(LIVE·DYNAMIC·레거시 NULL) 최근 7일 전략 목록만 추출 — 모의(DYN_PAPER·PAPER) 제외
        List<String> strategies = driftRepo.findDistinctLiveStrategyTypesSince(since);

        for (String strategy : strategies) {
            BigDecimal avgSlippage = driftRepo.avgSlippagePctSince(strategy, since);
            double value = avgSlippage.doubleValue();
            if (avgSlippage.abs().doubleValue() > ALERT_THRESHOLD_PCT) {
                AlertState prev = lastAlerts.get(strategy);
                boolean cooldownActive = prev != null
                        && Duration.between(prev.sentAt(), Instant.now()).toHours() < ALERT_COOLDOWN_HOURS
                        && Math.abs(value - prev.valuePct()) < ALERT_RESEND_DELTA_PCT;
                if (cooldownActive) {
                    continue;
                }
                String msg = String.format(
                        "[DriftAlert] %s — 7일 평균 slippage %.4f%% (임계치 %.1f%% 초과). "
                        + "백테스트 가정가와 실전 체결가 갭 확인 필요.",
                        strategy, value, ALERT_THRESHOLD_PCT);
                log.warn(msg);
                telegramService.sendCustomNotification(msg);
                lastAlerts.put(strategy, new AlertState(Instant.now(), value));
            } else {
                // 임계치 아래로 회복 — 상태 제거해 재돌파 시 즉시 알림
                lastAlerts.remove(strategy);
            }
        }
    }

    /** 세션별 최근 20건 drift 조회 (API/모니터링용) */
    public List<ExecutionDriftLogEntity> getRecentBySession(Long sessionId) {
        return driftRepo.findTop20BySessionIdOrderByExecutedAtDesc(sessionId);
    }

    /** 전략별 7일 평균 slippage(%) 조회 */
    public BigDecimal getWeeklyAvgSlippage(String strategyType) {
        return driftRepo.avgSlippagePctSince(strategyType,
                Instant.now().minus(7, ChronoUnit.DAYS));
    }
}
