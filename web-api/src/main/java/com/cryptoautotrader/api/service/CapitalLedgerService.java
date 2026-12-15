package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.exception.SessionNotFoundException;
import com.cryptoautotrader.api.service.SessionEquitySnapshotService.SessionKind;
import com.fasterxml.jackson.annotation.JsonInclude;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.math.BigDecimal;
import java.sql.Timestamp;
import java.sql.Types;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.function.Supplier;

/**
 * FD02 — 실자금 세션({@code LIVE}·{@code DYNAMIC} REAL)의 불변(Append-only) 자금 변동 원장 기록 및 단건 조회 서비스.
 *
 * <p><b>쓰기 핵심 불변식 (동일 트랜잭션 수명):</b></p>
 * <ul>
 *   <li>본 서비스는 독자 트랜잭션을 열지 않고 호출자의 현재 트랜잭션({@code WITHIN} 또는 갱신기
 *       {@code REQUIRES_NEW})에 {@link JdbcTemplate}으로 합류한다.</li>
 *   <li>따라서 낙관적 락 재시도 롤백, 바깥 트랜잭션 롤백, {@code dynamic_sell_settlement} PK 중복 차단 시
 *       원장 INSERT도 잔고 변경과 함께 롤백되어 유령·중복 원장 기록이 발생하지 않는다.</li>
 *   <li>실제 가용 KRW 변동분({@code afterAvailable - beforeAvailable})이 0이면 기록하지 않아,
 *       감시목록·MDD 고점·상태 전환·평가손익만 갱신하는 호출은 자동으로 제외된다.</li>
 *   <li>{@code PAPER}·{@code DYN_PAPER}(보호 66세션 {@code #522..587} 포함)는 쓰기에서 이중 차단하며,
 *       조회에서도 보호 {@code PAPER #522..587} 은 HTTP 403, 그 외 비실자금은 HTTP 400 으로 거절한다.</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class CapitalLedgerService {

    /** 매수 자금 예약 차감 ({@link CapitalReservationService#reserveForBuy}). */
    public static final String EVENT_RESERVE = "RESERVE";
    /** 미체결 매수 예약 해제·복원. */
    public static final String EVENT_RESERVE_RELEASE = "RESERVE_RELEASE";
    /** 시장가 매수 미사용 KRW 반환 ({@link OrderSettlementService}, {@link OrderExecutionEngine}). */
    public static final String EVENT_BUY_REFUND = "BUY_REFUND";
    /** 확정 매도 대금 입금 및 정산 정정. */
    public static final String EVENT_SELL_CREDIT = "SELL_CREDIT";
    /** 팬텀 포지션 추정 매도 입금 (확정 매도 {@link #EVENT_SELL_CREDIT} 과 분리 보존). */
    public static final String EVENT_PHANTOM_SELL_CREDIT = "PHANTOM_SELL_CREDIT";
    /** 장기 UNKNOWN 주문 수동 조정 반환 ({@link UnknownOrderAdjustmentService}). */
    public static final String EVENT_MANUAL_RELEASE = "MANUAL_RELEASE";
    /** 주문 행이 없는 고아 포지션의 투입액 복원. */
    public static final String EVENT_ORPHAN_RESTORE = "ORPHAN_RESTORE";
    /** 잔고 정합성 안전망 복원 (절대값 대입 시 전후 실차분 기록). */
    public static final String EVENT_RECONCILE = "RECONCILE";
    /** 기타 명시 분류 외 실자금 변동(레거시 롤백 보상 등). */
    public static final String EVENT_OTHER = "OTHER";

    public static final Set<String> ALLOWED_EVENT_TYPES = Set.of(
            EVENT_RESERVE,
            EVENT_RESERVE_RELEASE,
            EVENT_BUY_REFUND,
            EVENT_SELL_CREDIT,
            EVENT_PHANTOM_SELL_CREDIT,
            EVENT_MANUAL_RELEASE,
            EVENT_ORPHAN_RESTORE,
            EVENT_RECONCILE,
            EVENT_OTHER
    );

    /** 호출부 트랜잭션 합류 모드. */
    public static final String TX_MODE_WITHIN = "WITHIN";
    /** 갱신기 독립 트랜잭션 모드. */
    public static final String TX_MODE_REQUIRES_NEW = "REQUIRES_NEW";

    /** 원장 커버리지: 이벤트 없음. */
    public static final String COVERAGE_NO_EVENTS = "NO_EVENTS";
    /** 원장 커버리지: V101 원장 기록 시작 이후 구간(과거 소급 추정 없음). */
    public static final String COVERAGE_SINCE_LEDGER_START = "SINCE_LEDGER_START";

    public static final int DEFAULT_QUERY_LIMIT = 100;
    public static final int MAX_QUERY_LIMIT = 500;

    private static final String INSERT_SQL =
            "INSERT INTO capital_ledger_event ("
                    + "session_kind, session_id, event_type, "
                    + "delta_available_krw, delta_total_asset_krw, available_before_krw, available_after_krw, "
                    + "order_id, position_id, settlement_order_ref, source, tx_mode"
                    + ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)";

    /**
     * 호출 지점 메타데이터 스코프.
     *
     * <p>{@link SessionBalanceUpdater}·{@link DynamicSessionBalanceUpdater} 의 기존 2-인자 메서드
     * 시그니처를 변경하지 않고({@code @SpyBean} / Mockito 스터빙 호환 유지) 호출처의 이벤트 유형과
     * 참조 키(orderId·positionId)를 전달한다. 중첩 호출 시 이전 컨텍스트를 복원하고, 최외곽 종료 시
     * {@link ThreadLocal#remove()} 로 스레드 풀 잔류를 차단한다.</p>
     */
    private static final ThreadLocal<LedgerContext> CURRENT_CONTEXT = new ThreadLocal<>();

    private final JdbcTemplate jdbcTemplate;

    /** 현재 스레드에 바인딩된 원장 메타데이터 (없으면 {@code null}). */
    public static LedgerContext currentContext() {
        return CURRENT_CONTEXT.get();
    }

    /** 지정된 메타데이터 스코프 안에서 작업을 실행하고 종료 시 이전 상태를 복원한다. */
    public static void runWithContext(LedgerContext context, Runnable action) {
        LedgerContext prev = CURRENT_CONTEXT.get();
        if (context == null) {
            CURRENT_CONTEXT.remove();
        } else {
            CURRENT_CONTEXT.set(context);
        }
        try {
            action.run();
        } finally {
            if (prev == null) {
                CURRENT_CONTEXT.remove();
            } else {
                CURRENT_CONTEXT.set(prev);
            }
        }
    }

    /** 지정된 메타데이터 스코프 안에서 값을 반환하는 작업을 실행하고 종료 시 이전 상태를 복원한다. */
    public static <T> T callWithContext(LedgerContext context, Supplier<T> action) {
        LedgerContext prev = CURRENT_CONTEXT.get();
        if (context == null) {
            CURRENT_CONTEXT.remove();
        } else {
            CURRENT_CONTEXT.set(context);
        }
        try {
            return action.get();
        } finally {
            if (prev == null) {
                CURRENT_CONTEXT.remove();
            } else {
                CURRENT_CONTEXT.set(prev);
            }
        }
    }

    /**
     * 원장 이벤트 메타데이터. 호출 지점의 분류와 참조 키를 잔고 갱신기에 전달한다.
     *
     * @param eventType          이벤트 유형 (예: {@link #EVENT_SELL_CREDIT})
     * @param orderId            연결 주문 ID (없으면 {@code null})
     * @param positionId         연결 포지션 ID (없으면 {@code null})
     * @param settlementOrderRef {@code dynamic_sell_settlement.order_ref} (없으면 {@code null})
     * @param source             호출 지점 식별 코드 (최대 64자)
     */
    public record LedgerContext(
            String eventType,
            Long orderId,
            Long positionId,
            String settlementOrderRef,
            String source
    ) {
        public static LedgerContext of(String eventType, String source) {
            return new LedgerContext(eventType, null, null, null, source);
        }

        public static LedgerContext withOrder(String eventType, Long orderId, String source) {
            return new LedgerContext(eventType, orderId, null, null, source);
        }

        public static LedgerContext withPosition(String eventType, Long positionId, String source) {
            return new LedgerContext(eventType, null, positionId, null, source);
        }

        public static LedgerContext withOrderAndPosition(
                String eventType, Long orderId, Long positionId, String source) {
            return new LedgerContext(eventType, orderId, positionId, null, source);
        }

        public static LedgerContext withSettlement(
                String eventType, Long orderId, Long positionId, String settlementOrderRef, String source) {
            return new LedgerContext(eventType, orderId, positionId, settlementOrderRef, source);
        }
    }

    /** 단건 원장 이벤트 항목. */
    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record LedgerEventItem(
            long id,
            String eventType,
            BigDecimal deltaAvailableKrw,
            BigDecimal deltaTotalAssetKrw,
            BigDecimal availableBeforeKrw,
            BigDecimal availableAfterKrw,
            Long orderId,
            Long positionId,
            String settlementOrderRef,
            String source,
            String txMode,
            Instant createdAt
    ) {}

    /**
     * 세션 전체 원장 요약 — 페이지 범위가 아닌 세션 전체 원장 행 기준 집계.
     *
     * <p>{@code preLedgerDeltaKrw}는 원장 도입 이전의 미기록 구간을 추정하지 않음을 명시하기 위해 항상 {@code null}이다.</p>
     */
    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record LedgerSummary(
            String coverage,
            long totalEventCount,
            Long firstEventId,
            Instant firstEventAt,
            BigDecimal openingAvailableKrw,
            BigDecimal recordedDeltaSumKrw,
            Long latestEventId,
            Instant latestEventAt,
            BigDecimal latestAvailableAfterKrw,
            BigDecimal currentAvailableKrw,
            Instant currentReadAt,
            Boolean chainConsistent,
            Boolean currentMatchesLatest,
            BigDecimal preLedgerDeltaKrw
    ) {}

    /** 단건 세션 자금 변동 원장 응답. */
    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record SessionLedgerResponse(
            SessionKind sessionKind,
            long sessionId,
            LedgerSummary summary,
            int count,
            boolean hasMore,
            Long nextBeforeId,
            List<LedgerEventItem> items
    ) {}

    /**
     * 가용 KRW 변동이 실제로 발생한 경우에만 현재 트랜잭션 안에서 원장 행을 1건 추가한다.
     *
     * <p>가용 KRW 차분({@code afterAvailable - beforeAvailable})이 0이면 아무 것도 쓰지 않고
     * {@code false}를 반환한다. 허용된 실자금 종류({@code LIVE}, {@code DYNAMIC}) 외에는
     * 기록하지 않는다.</p>
     *
     * @param sessionKind     {@code "LIVE"} 또는 {@code "DYNAMIC"}
     * @param sessionId       세션 ID
     * @param beforeAvailable 갱신 전 가용 KRW
     * @param afterAvailable  갱신 후 가용 KRW
     * @param beforeTotal     갱신 전 총자산 KRW (미추적 시 {@code null})
     * @param afterTotal      갱신 후 총자산 KRW (미추적 시 {@code null})
     * @param txMode          {@link #TX_MODE_WITHIN} 또는 {@link #TX_MODE_REQUIRES_NEW}
     * @param context         이벤트 메타데이터 ({@code null}이면 {@code OTHER}로 기록)
     * @return 실제 원장 행이 기록되었으면 {@code true}, 변동 0 또는 비대상이어서 생략되었으면 {@code false}
     */
    public boolean recordIfChanged(
            String sessionKind,
            Long sessionId,
            BigDecimal beforeAvailable,
            BigDecimal afterAvailable,
            BigDecimal beforeTotal,
            BigDecimal afterTotal,
            String txMode,
            LedgerContext context
    ) {
        if (sessionId == null || (!"LIVE".equals(sessionKind) && !"DYNAMIC".equals(sessionKind))) {
            return false;
        }
        BigDecimal before = beforeAvailable == null ? BigDecimal.ZERO : beforeAvailable;
        BigDecimal after = afterAvailable == null ? BigDecimal.ZERO : afterAvailable;
        BigDecimal deltaAvailable = after.subtract(before);
        if (deltaAvailable.signum() == 0) {
            return false;
        }

        final BigDecimal deltaTotal = (beforeTotal != null && afterTotal != null
                && afterTotal.compareTo(beforeTotal) != 0)
                ? afterTotal.subtract(beforeTotal)
                : null;

        String eventType = truncate(
                context != null && context.eventType() != null && !context.eventType().isBlank()
                        ? context.eventType() : EVENT_OTHER,
                32);
        String source = truncate(
                context != null && context.source() != null && !context.source().isBlank()
                        ? context.source() : "UNKNOWN",
                64);
        String mode = truncate(txMode != null && !txMode.isBlank() ? txMode : TX_MODE_WITHIN, 16);
        Long orderId = context != null ? context.orderId() : null;
        Long positionId = context != null ? context.positionId() : null;
        String settlementRef = context != null ? truncate(context.settlementOrderRef(), 120) : null;

        jdbcTemplate.update(INSERT_SQL, ps -> {
            ps.setString(1, sessionKind);
            ps.setLong(2, sessionId);
            ps.setString(3, eventType);
            ps.setBigDecimal(4, deltaAvailable);
            if (deltaTotal != null) {
                ps.setBigDecimal(5, deltaTotal);
            } else {
                ps.setNull(5, Types.NUMERIC);
            }
            ps.setBigDecimal(6, before);
            ps.setBigDecimal(7, after);
            if (orderId != null) {
                ps.setLong(8, orderId);
            } else {
                ps.setNull(8, Types.BIGINT);
            }
            if (positionId != null) {
                ps.setLong(9, positionId);
            } else {
                ps.setNull(9, Types.BIGINT);
            }
            if (settlementRef != null) {
                ps.setString(10, settlementRef);
            } else {
                ps.setNull(10, Types.VARCHAR);
            }
            ps.setString(11, source);
            ps.setString(12, mode);
        });
        log.debug("[FD02] 자금 원장 기록: kind={} sessionId={} eventType={} orderId={} positionId={} source={} txMode={}",
                sessionKind, sessionId, eventType, orderId, positionId, source, mode);
        return true;
    }

    /**
     * 단건 실자금 세션의 자금 변동 원장 요약 및 이벤트 페이지({@code id DESC})를 읽기 전용으로 조회한다.
     *
     * <p>거절 순서: ① 보호 {@code PAPER #522..587} → HTTP 403 ② {@code LIVE}/{@code DYNAMIC} 외 종류 → HTTP 400
     * ③ 파라미터 범위 위반 → HTTP 400 ④ 세션 미존재 → HTTP 404 ⑤ 비실자금({@code PAPER}) 세션 → HTTP 400.</p>
     *
     * @param kind      세션 종류 ({@code LIVE}·{@code DYNAMIC}만 허용; {@code PAPER #522..587}은 403)
     * @param sessionId 세션 ID (양수)
     * @param eventType 이벤트 유형 필터 (선택, {@link #ALLOWED_EVENT_TYPES} 중 하나)
     * @param beforeId  커서 페이지네이션 기준 ID (이 ID 미만만 조회, 양수, 선택)
     * @param limit     최대 조회 건수 (1~500, 생략 시 100)
     * @return 세션 전체 요약과 최신순({@code id DESC}) 이벤트 페이지
     */
    public SessionLedgerResponse querySessionLedger(
            SessionKind kind,
            long sessionId,
            String eventType,
            Long beforeId,
            Integer limit
    ) {
        if (kind == null) {
            throw new IllegalArgumentException("세션 종류는 필수입니다.");
        }
        // ① 보호 66세션 판정을 최우선 적용해 스냅숏 API와 동일하게 HTTP 403 반환
        if (kind == SessionKind.PAPER && SessionDeletionGuard.isProtectedPaper(sessionId)) {
            throw new ResponseStatusException(
                    HttpStatus.FORBIDDEN,
                    "사전 등록 비열람 보호 모의 세션(#522..#587)은 조회할 수 없습니다.");
        }
        // ② 모의투자 종류 차단
        if (kind != SessionKind.LIVE && kind != SessionKind.DYNAMIC) {
            throw new IllegalArgumentException("실자금 자금 원장 조회 대상이 아닙니다: " + kind);
        }
        // ③ 파라미터 유효성 검증
        if (sessionId <= 0) {
            throw new IllegalArgumentException("sessionId는 양수여야 합니다: " + sessionId);
        }
        int effectiveLimit = limit == null ? DEFAULT_QUERY_LIMIT : limit;
        if (effectiveLimit < 1 || effectiveLimit > MAX_QUERY_LIMIT) {
            throw new IllegalArgumentException("limit은 1 이상 " + MAX_QUERY_LIMIT + " 이하여야 합니다: " + effectiveLimit);
        }
        if (beforeId != null && beforeId <= 0) {
            throw new IllegalArgumentException("beforeId는 양수여야 합니다: " + beforeId);
        }
        String normalizedEventType = null;
        if (eventType != null && !eventType.isBlank()) {
            normalizedEventType = eventType.trim().toUpperCase();
            if (!ALLOWED_EVENT_TYPES.contains(normalizedEventType)) {
                throw new IllegalArgumentException("지원하지 않는 eventType 입니다: " + eventType);
            }
        }

        // ④⑤ 세션 행 존재 및 실자금(REAL) 모드 검증
        Instant readAt = Instant.now();
        BigDecimal currentAvailableKrw = readRealSessionAvailableOrThrow(kind, sessionId);

        // 세션 전체 기준 요약 집계 (페이지 범위·eventType 필터와 독립)
        LedgerSummary summary = buildSessionSummary(kind.name(), sessionId, currentAvailableKrw, readAt);

        // 페이지 조회 (limit + 1 조회로 hasMore 판정)
        StringBuilder sql = new StringBuilder(
                "SELECT id, event_type, delta_available_krw, delta_total_asset_krw, "
                        + "available_before_krw, available_after_krw, order_id, position_id, "
                        + "settlement_order_ref, source, tx_mode, created_at "
                        + "FROM capital_ledger_event WHERE session_kind = ? AND session_id = ? ");
        List<Object> params = new ArrayList<>();
        params.add(kind.name());
        params.add(sessionId);
        if (normalizedEventType != null) {
            sql.append("AND event_type = ? ");
            params.add(normalizedEventType);
        }
        if (beforeId != null) {
            sql.append("AND id < ? ");
            params.add(beforeId);
        }
        sql.append("ORDER BY id DESC LIMIT ?");
        params.add(effectiveLimit + 1);

        List<LedgerEventItem> fetched = jdbcTemplate.query(
                sql.toString(),
                (rs, rowNum) -> new LedgerEventItem(
                        rs.getLong(1),
                        rs.getString(2),
                        rs.getBigDecimal(3),
                        rs.getBigDecimal(4),
                        rs.getBigDecimal(5),
                        rs.getBigDecimal(6),
                        rs.getObject(7) == null ? null : ((Number) rs.getObject(7)).longValue(),
                        rs.getObject(8) == null ? null : ((Number) rs.getObject(8)).longValue(),
                        rs.getString(9),
                        rs.getString(10),
                        rs.getString(11),
                        toInstant(rs.getTimestamp(12))
                ),
                params.toArray()
        );

        boolean hasMore = fetched.size() > effectiveLimit;
        List<LedgerEventItem> page = hasMore ? fetched.subList(0, effectiveLimit) : fetched;
        Long nextBeforeId = hasMore && !page.isEmpty() ? page.get(page.size() - 1).id() : null;

        return new SessionLedgerResponse(
                kind,
                sessionId,
                summary,
                page.size(),
                hasMore,
                nextBeforeId,
                page
        );
    }

    private record SessionRowInfo(BigDecimal availableKrw, String mode) {}

    private BigDecimal readRealSessionAvailableOrThrow(SessionKind kind, long sessionId) {
        String sql = kind == SessionKind.LIVE
                ? "SELECT available_krw, session_type FROM live_trading_session WHERE id = ?"
                : "SELECT available_krw, trading_mode FROM dynamic_session WHERE id = ?";
        List<SessionRowInfo> rows = jdbcTemplate.query(
                sql,
                (rs, rowNum) -> new SessionRowInfo(rs.getBigDecimal(1), rs.getString(2)),
                sessionId
        );
        if (rows.isEmpty()) {
            throw new SessionNotFoundException(sessionId);
        }
        SessionRowInfo row = rows.get(0);
        if (!"REAL".equalsIgnoreCase(row.mode())) {
            throw new IllegalArgumentException(
                    "실자금(REAL) 세션만 자금 원장 조회 대상입니다: " + kind + "#" + sessionId);
        }
        return row.availableKrw();
    }

    private record AggregateRow(long count, BigDecimal sumDelta, Long minId, Long maxId) {}

    private record BoundaryRow(BigDecimal beforeKrw, BigDecimal afterKrw, Instant createdAt) {}

    private LedgerSummary buildSessionSummary(
            String sessionKind, long sessionId, BigDecimal currentAvailableKrw, Instant readAt) {
        AggregateRow agg = jdbcTemplate.queryForObject(
                "SELECT COUNT(*), COALESCE(SUM(delta_available_krw), 0), MIN(id), MAX(id) "
                        + "FROM capital_ledger_event WHERE session_kind = ? AND session_id = ?",
                (rs, rowNum) -> new AggregateRow(
                        rs.getLong(1),
                        rs.getBigDecimal(2),
                        rs.getObject(3) == null ? null : ((Number) rs.getObject(3)).longValue(),
                        rs.getObject(4) == null ? null : ((Number) rs.getObject(4)).longValue()
                ),
                sessionKind, sessionId
        );
        if (agg == null || agg.count() == 0 || agg.minId() == null || agg.maxId() == null) {
            return new LedgerSummary(
                    COVERAGE_NO_EVENTS,
                    0L,
                    null,
                    null,
                    null,
                    BigDecimal.ZERO,
                    null,
                    null,
                    null,
                    currentAvailableKrw,
                    readAt,
                    null,
                    null,
                    null
            );
        }

        BoundaryRow first = readBoundaryRow(agg.minId());
        BoundaryRow latest = agg.maxId().equals(agg.minId()) ? first : readBoundaryRow(agg.maxId());

        BigDecimal opening = first != null ? first.beforeKrw() : null;
        BigDecimal latestAfter = latest != null ? latest.afterKrw() : null;
        BigDecimal sumDelta = agg.sumDelta() == null ? BigDecimal.ZERO : agg.sumDelta();

        Boolean chainConsistent = (opening != null && latestAfter != null)
                ? opening.add(sumDelta).compareTo(latestAfter) == 0
                : null;
        Boolean currentMatchesLatest = (latestAfter != null && currentAvailableKrw != null)
                ? latestAfter.compareTo(currentAvailableKrw) == 0
                : null;

        return new LedgerSummary(
                COVERAGE_SINCE_LEDGER_START,
                agg.count(),
                agg.minId(),
                first != null ? first.createdAt() : null,
                opening,
                sumDelta,
                agg.maxId(),
                latest != null ? latest.createdAt() : null,
                latestAfter,
                currentAvailableKrw,
                readAt,
                chainConsistent,
                currentMatchesLatest,
                null
        );
    }

    private BoundaryRow readBoundaryRow(long eventId) {
        List<BoundaryRow> rows = jdbcTemplate.query(
                "SELECT available_before_krw, available_after_krw, created_at "
                        + "FROM capital_ledger_event WHERE id = ?",
                (rs, rowNum) -> new BoundaryRow(
                        rs.getBigDecimal(1),
                        rs.getBigDecimal(2),
                        toInstant(rs.getTimestamp(3))
                ),
                eventId
        );
        return rows.isEmpty() ? null : rows.get(0);
    }

    private static Instant toInstant(Timestamp ts) {
        return ts == null ? null : ts.toInstant();
    }

    private static String truncate(String value, int maxLen) {
        if (value == null) {
            return null;
        }
        return value.length() <= maxLen ? value : value.substring(0, maxLen);
    }
}
