package com.cryptoautotrader.api.service;

import com.fasterxml.jackson.annotation.JsonInclude;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.PreparedStatement;
import java.sql.Timestamp;
import java.sql.Types;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;

/**
 * <b>FD03 1차 — 세션별 읽기 전용 순자산 스냅숏 수집·조회 서비스</b> (2026-12-15, Flyway V100).
 *
 * <h3>설계 원칙</h3>
 * <ul>
 *   <li><b>무잠금·읽기 전용 수집</b>: {@code FOR UPDATE}·계좌 잠금·JPA 엔티티를 일절 쓰지 않고
 *       {@link JdbcTemplate} + {@code REQUIRES_NEW}(timeout=5s)로만 동작한다.</li>
 *   <li><b>일관된 단일 문장 읽기</b>: 실자금({@code LIVE}·{@code DYNAMIC})은 현금·미반영 체결·활성 매수·열린 포지션을
 *       단일 {@code UNION ALL} SQL로 같은 스냅숏에서 읽고, 보유 평가는 {@link PoolLossGuard#valueHoldings}를
 *       재사용해 공유 풀 손실 한도와 공식을 단일화한다.</li>
 *   <li><b>이중계산·대체시세 미판정 분리</b>: {@code PARTIAL_FILLED}/{@code UNKNOWN}/미반영 체결/대체·낡은 시세가
 *       하나라도 있으면 {@code judged=FALSE}, {@code holdings_mark_krw=NULL}, {@code equity_krw=NULL}로 기록한다.</li>
 *   <li><b>모의투자 저장값 전용</b>: {@code PAPER}·{@code DYN_PAPER}는 저장된 잔고 행({@code STORED_TICK})만 읽으며
 *       외부 거래소 API나 실시간 시세 조회를 절대 호출하지 않는다.</li>
 *   <li><b>보호 66세션 이중 차단</b>: {@code PAPER} 종류에 한해 {@link SessionDeletionGuard#isProtectedPaper(Long)}
 *       ({@code 522..587})를 설정으로 해제할 수 없는 바닥값으로 두고, 추가 설정 목록과 합집합으로 수집·조회를
 *       모두 차단한다(조회 시 HTTP 403). {@code LIVE}·{@code DYNAMIC}·{@code DYN_PAPER} 번호에는 적용하지 않는다.</li>
 * </ul>
 */
@Slf4j
@Service
public class SessionEquitySnapshotService {

    /** 스냅숏 보존 기간 — 공유 풀 스냅숏({@code pool_equity_snapshot})과 동일한 35일. */
    public static final Duration SNAPSHOT_RETENTION = Duration.ofDays(35);
    /** 단건 조회 기본·최대 건수. */
    public static final int DEFAULT_QUERY_LIMIT = 200;
    public static final int MAX_QUERY_LIMIT = 2000;

    /** 가격 출처 및 미판정 사유 코드. */
    public static final String SRC_MARK_PRICE_BOOK = "MARK_PRICE_BOOK";
    public static final String SRC_CASH_ONLY = "CASH_ONLY";
    public static final String SRC_STORED_TICK = "STORED_TICK";
    public static final String SRC_UNJUDGED_PARTIAL_OR_UNKNOWN = "UNJUDGED_PARTIAL_OR_UNKNOWN";
    public static final String SRC_UNJUDGED_UNAPPLIED_FILL = "UNJUDGED_UNAPPLIED_FILL";
    public static final String SRC_UNJUDGED_STALE_OR_FALLBACK = "UNJUDGED_STALE_OR_FALLBACK";
    public static final String SRC_UNJUDGED_MISSING_TICK = "UNJUDGED_MISSING_TICK";

    private static final Duration PURGE_INTERVAL = Duration.ofHours(1);
    private static final int TX_TIMEOUT_SECONDS = 5;

    /** 세션 종류. */
    public enum SessionKind {
        LIVE,
        DYNAMIC,
        PAPER,
        DYN_PAPER;

        /** 기본 수집 주기(실자금은 1분 M1, 모의는 1시간 H1). */
        public Granularity defaultGranularity() {
            return (this == LIVE || this == DYNAMIC) ? Granularity.M1 : Granularity.H1;
        }
    }

    /** 스냅숏 버킷 주기. */
    public enum Granularity {
        M1(ChronoUnit.MINUTES),
        H1(ChronoUnit.HOURS);

        private final ChronoUnit unit;

        Granularity(ChronoUnit unit) {
            this.unit = unit;
        }

        /** 관측 시각을 버킷 시작 UTC 시각으로 절삭한다. */
        public Instant truncate(Instant now) {
            return now.truncatedTo(unit);
        }
    }

    /** 단건 시계열 응답 포인트 — null 필드도 계약을 일관되게 노출한다. */
    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record SnapshotPoint(
            Instant bucketAt,
            Instant takenAt,
            BigDecimal availableKrw,
            BigDecimal openBuyCommitKrw,
            BigDecimal holdingsCostKrw,
            BigDecimal holdingsMarkKrw,
            BigDecimal equityKrw,
            int openPositions,
            int closingPositions,
            String priceSource,
            boolean judged,
            Instant sourceUpdatedAt
    ) {}

    /** 단건 세션 시계열 응답 본문. */
    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record SnapshotSeriesResponse(
            SessionKind sessionKind,
            long sessionId,
            Granularity granularity,
            int count,
            List<SnapshotPoint> items
    ) {}

    /** 한 번의 수집 실행 요약(금액·성과 미포함). */
    public record CollectionSummary(int attempted, int inserted, int unjudged, int failed) {}

    private record SnapshotDraft(
            SessionKind sessionKind,
            long sessionId,
            Granularity granularity,
            Instant bucketAt,
            Instant takenAt,
            BigDecimal availableKrw,
            BigDecimal openBuyCommitKrw,
            BigDecimal holdingsCostKrw,
            BigDecimal holdingsMarkKrw,
            BigDecimal equityKrw,
            int openPositions,
            int closingPositions,
            String priceSource,
            boolean judged,
            Instant sourceUpdatedAt
    ) {}

    private static final String INSERT_SQL = """
            INSERT INTO session_equity_snapshot (
                session_kind, session_id, granularity, bucket_at, taken_at,
                available_krw, open_buy_commit_krw, holdings_cost_krw, holdings_mark_krw, equity_krw,
                open_positions, closing_positions, price_source, judged, source_updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """;

    private final JdbcTemplate jdbcTemplate;
    private final PoolLossGuard poolLossGuard;
    private final TransactionTemplate readTx;
    private final TransactionTemplate writeTx;
    private final boolean enabled;
    private final Set<Long> extraExcludedPaperIds;
    private final AtomicReference<Instant> lastPurgedAt = new AtomicReference<>(null);

    public SessionEquitySnapshotService(
            JdbcTemplate jdbcTemplate,
            PoolLossGuard poolLossGuard,
            PlatformTransactionManager transactionManager,
            @Value("${app.equity-snapshot.enabled:false}") boolean enabled,
            @Value("${app.equity-snapshot.excluded-paper-session-ids:}") String excludedPaperSessionIdsCsv
    ) {
        this.jdbcTemplate = jdbcTemplate;
        this.poolLossGuard = poolLossGuard;
        this.enabled = enabled;
        this.extraExcludedPaperIds = parseExcludedIds(excludedPaperSessionIdsCsv);

        TransactionTemplate r = new TransactionTemplate(transactionManager);
        r.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        r.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        r.setReadOnly(true);
        r.setTimeout(TX_TIMEOUT_SECONDS);
        this.readTx = r;

        TransactionTemplate w = new TransactionTemplate(transactionManager);
        w.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
        w.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
        w.setReadOnly(false);
        w.setTimeout(TX_TIMEOUT_SECONDS);
        this.writeTx = w;
    }

    /**
     * 해당 세션이 보호 제외 대상인지 판정한다.
     *
     * <p>{@link SessionKind#PAPER}에만 적용되며, {@link SessionDeletionGuard#isProtectedPaper(Long)}
     * ({@code 522..587})를 설정으로 끌 수 없는 바닥값으로 강제한다.</p>
     */
    public boolean isExcluded(SessionKind kind, long sessionId) {
        if (kind != SessionKind.PAPER) {
            return false;
        }
        return SessionDeletionGuard.isProtectedPaper(sessionId)
                || extraExcludedPaperIds.contains(sessionId);
    }

    /** 실자금(LIVE·DYNAMIC) 1분 스냅숏 스케줄러 — {@code fixedDelay}, 기존 작업과 엇갈린 40초 지연. */
    @Scheduled(fixedDelay = 60_000, initialDelay = 40_000)
    public void collectRealSessionsScheduled() {
        if (!enabled) {
            return;
        }
        Instant now = Instant.now();
        CollectionSummary summary = collectRealSessions(now);
        maybePurgeExpired(now);
        if (summary.failed() > 0) {
            log.warn("[FD03] 실자금 세션 스냅숏 수집 부분 실패: attempted={}, inserted={}, unjudged={}, failed={}",
                    summary.attempted(), summary.inserted(), summary.unjudged(), summary.failed());
        } else {
            log.debug("[FD03] 실자금 세션 스냅숏 수집 완료: attempted={}, inserted={}, unjudged={}",
                    summary.attempted(), summary.inserted(), summary.unjudged());
        }
    }

    /** 모의투자(PAPER·DYN_PAPER) 1시간 스냅숏 스케줄러 — 저장값 전용, 외부 API 0건. */
    @Scheduled(fixedDelay = 3_600_000, initialDelay = 100_000)
    public void collectPaperSessionsScheduled() {
        if (!enabled) {
            return;
        }
        Instant now = Instant.now();
        CollectionSummary summary = collectPaperSessions(now);
        maybePurgeExpired(now);
        if (summary.failed() > 0) {
            log.warn("[FD03] 모의 세션 스냅숏 수집 부분 실패: attempted={}, inserted={}, unjudged={}, failed={}",
                    summary.attempted(), summary.inserted(), summary.unjudged(), summary.failed());
        } else {
            log.debug("[FD03] 모의 세션 스냅숏 수집 완료: attempted={}, inserted={}, unjudged={}",
                    summary.attempted(), summary.inserted(), summary.unjudged());
        }
    }

    /**
     * 현재 실행 중인 실자금({@code LIVE}·{@code DYNAMIC}) 세션의 1분 스냅숏을 수집·저장한다.
     * 세션 단위로 예외를 격리해 한 세션 실패가 다른 세션이나 매매 엔진에 전파되지 않게 한다.
     */
    public CollectionSummary collectRealSessions(Instant now) {
        int attempted = 0;
        int inserted = 0;
        int unjudged = 0;
        int failed = 0;

        List<Long> liveIds = readTx.execute(status -> jdbcTemplate.queryForList(
                "SELECT id FROM live_trading_session WHERE session_type = 'REAL' AND status = 'RUNNING' ORDER BY id",
                Long.class));
        if (liveIds != null) {
            for (Long id : liveIds) {
                attempted++;
                try {
                    SnapshotDraft draft = readRealSessionSnapshot(SessionKind.LIVE, id, now);
                    if (draft != null) {
                        if (!draft.judged()) {
                            unjudged++;
                        }
                        if (insertIdempotent(draft)) {
                            inserted++;
                        }
                    }
                } catch (Exception e) {
                    failed++;
                    log.warn("[FD03] LIVE 세션 스냅숏 수집 실패 (sessionId={}): {}", id, e.getMessage());
                }
            }
        }

        List<Long> dynamicIds = readTx.execute(status -> jdbcTemplate.queryForList(
                "SELECT id FROM dynamic_session WHERE trading_mode = 'REAL' AND status = 'RUNNING' ORDER BY id",
                Long.class));
        if (dynamicIds != null) {
            for (Long id : dynamicIds) {
                attempted++;
                try {
                    SnapshotDraft draft = readRealSessionSnapshot(SessionKind.DYNAMIC, id, now);
                    if (draft != null) {
                        if (!draft.judged()) {
                            unjudged++;
                        }
                        if (insertIdempotent(draft)) {
                            inserted++;
                        }
                    }
                } catch (Exception e) {
                    failed++;
                    log.warn("[FD03] DYNAMIC 세션 스냅숏 수집 실패 (sessionId={}): {}", id, e.getMessage());
                }
            }
        }
        return new CollectionSummary(attempted, inserted, unjudged, failed);
    }

    /**
     * 현재 실행 중인 모의투자({@code PAPER}·{@code DYN_PAPER}) 세션의 1시간 스냅숏을 저장값으로 수집·저장한다.
     * 보호 범위({@code PAPER #522..587}) 및 추가 제외 목록은 SQL·서비스 양쪽에서 제외한다.
     */
    public CollectionSummary collectPaperSessions(Instant now) {
        int attempted = 0;
        int inserted = 0;
        int unjudged = 0;
        int failed = 0;

        List<Long> paperIds = readTx.execute(status -> jdbcTemplate.queryForList(
                "SELECT id FROM paper_trading.virtual_balance WHERE status = 'RUNNING' "
                        + "AND NOT (id BETWEEN ? AND ?) ORDER BY id",
                Long.class,
                SessionDeletionGuard.PROTECTED_PAPER_MIN,
                SessionDeletionGuard.PROTECTED_PAPER_MAX));
        if (paperIds != null) {
            for (Long id : paperIds) {
                if (isExcluded(SessionKind.PAPER, id)) {
                    continue;
                }
                attempted++;
                try {
                    SnapshotDraft draft = readPaperSessionSnapshot(id, now);
                    if (draft != null) {
                        if (!draft.judged()) {
                            unjudged++;
                        }
                        if (insertIdempotent(draft)) {
                            inserted++;
                        }
                    }
                } catch (Exception e) {
                    failed++;
                    log.warn("[FD03] PAPER 세션 스냅숏 수집 실패 (sessionId={}): {}", id, e.getMessage());
                }
            }
        }

        List<Long> dynPaperIds = readTx.execute(status -> jdbcTemplate.queryForList(
                "SELECT id FROM dynamic_session WHERE trading_mode = 'PAPER' AND status = 'RUNNING' ORDER BY id",
                Long.class));
        if (dynPaperIds != null) {
            for (Long id : dynPaperIds) {
                attempted++;
                try {
                    SnapshotDraft draft = readDynPaperSessionSnapshot(id, now);
                    if (draft != null) {
                        if (!draft.judged()) {
                            unjudged++;
                        }
                        if (insertIdempotent(draft)) {
                            inserted++;
                        }
                    }
                } catch (Exception e) {
                    failed++;
                    log.warn("[FD03] DYN_PAPER 세션 스냅숏 수집 실패 (sessionId={}): {}", id, e.getMessage());
                }
            }
        }
        return new CollectionSummary(attempted, inserted, unjudged, failed);
    }

    /**
     * 단건 세션의 순자산 스냅숏 시계열을 조회한다(오름차순 정렬).
     *
     * <p>보호 세션({@code PAPER #522..587} 및 추가 제외 대상)은 HTTP 403({@link ResponseStatusException})으로
     * 즉시 거절한다.</p>
     *
     * @param kind        세션 종류
     * @param sessionId   세션 PK (양수)
     * @param granularity 주기(null 이면 종류별 기본값: 실자금 M1, 모의 H1)
     * @param from        조회 시작 버킷 시각(포함, null 허용)
     * @param to          조회 종료 버킷 시각(포함, null 허용)
     * @param limit       최대 반환 건수(1..{@value #MAX_QUERY_LIMIT}, null 이면 {@value #DEFAULT_QUERY_LIMIT})
     * @return 버킷 시각 오름차순으로 정렬된 시계열 응답
     */
    public SnapshotSeriesResponse querySnapshots(
            SessionKind kind,
            long sessionId,
            Granularity granularity,
            Instant from,
            Instant to,
            Integer limit
    ) {
        if (kind == null) {
            throw new IllegalArgumentException("sessionKind는 필수입니다.");
        }
        if (sessionId <= 0) {
            throw new IllegalArgumentException("sessionId는 양수여야 합니다.");
        }
        if (isExcluded(kind, sessionId)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "보호 세션 — 스냅숏 수집 제외");
        }
        if (from != null && to != null && from.isAfter(to)) {
            throw new IllegalArgumentException("from 시각은 to 시각보다 늦을 수 없습니다.");
        }
        int effectiveLimit = limit == null ? DEFAULT_QUERY_LIMIT : limit;
        if (effectiveLimit < 1 || effectiveLimit > MAX_QUERY_LIMIT) {
            throw new IllegalArgumentException("limit는 1 이상 " + MAX_QUERY_LIMIT + " 이하여야 합니다.");
        }
        Granularity effectiveGranularity = granularity != null ? granularity : kind.defaultGranularity();

        StringBuilder sql = new StringBuilder(
                "SELECT bucket_at, taken_at, available_krw, open_buy_commit_krw, holdings_cost_krw, "
                        + "holdings_mark_krw, equity_krw, open_positions, closing_positions, "
                        + "price_source, judged, source_updated_at "
                        + "FROM session_equity_snapshot "
                        + "WHERE session_kind = ? AND session_id = ? AND granularity = ?");
        List<Object> params = new ArrayList<>();
        params.add(kind.name());
        params.add(sessionId);
        params.add(effectiveGranularity.name());
        if (from != null) {
            sql.append(" AND bucket_at >= ?");
            params.add(Timestamp.from(from));
        }
        if (to != null) {
            sql.append(" AND bucket_at <= ?");
            params.add(Timestamp.from(to));
        }
        sql.append(" ORDER BY bucket_at DESC LIMIT ?");
        params.add(effectiveLimit);

        List<SnapshotPoint> descPoints = readTx.execute(status -> jdbcTemplate.query(
                sql.toString(),
                (rs, rowNum) -> new SnapshotPoint(
                        toInstant(rs.getTimestamp("bucket_at")),
                        toInstant(rs.getTimestamp("taken_at")),
                        rs.getBigDecimal("available_krw"),
                        rs.getBigDecimal("open_buy_commit_krw"),
                        rs.getBigDecimal("holdings_cost_krw"),
                        rs.getBigDecimal("holdings_mark_krw"),
                        rs.getBigDecimal("equity_krw"),
                        rs.getInt("open_positions"),
                        rs.getInt("closing_positions"),
                        rs.getString("price_source"),
                        rs.getBoolean("judged"),
                        toInstant(rs.getTimestamp("source_updated_at"))
                ),
                params.toArray()
        ));
        List<SnapshotPoint> ordered = descPoints == null ? new ArrayList<>() : new ArrayList<>(descPoints);
        Collections.reverse(ordered);
        return new SnapshotSeriesResponse(kind, sessionId, effectiveGranularity, ordered.size(), List.copyOf(ordered));
    }

    /** 보존 기간(35일)이 지난 스냅숏을 삭제한다. */
    public int purgeExpiredSnapshots(Instant now) {
        Timestamp cutoff = Timestamp.from(now.minus(SNAPSHOT_RETENTION));
        Integer deleted = writeTx.execute(status -> jdbcTemplate.update(
                "DELETE FROM session_equity_snapshot WHERE taken_at < ?",
                cutoff));
        return deleted == null ? 0 : deleted;
    }

    // ── 내부 수집 로직 ──────────────────────────────────────────────────────

    /**
     * 실자금 세션({@code LIVE}·{@code DYNAMIC}) 1건의 현금·미반영 체결·활성 매수·열린 포지션을
     * 단일 {@code UNION ALL} SQL로 읽어 일관된 스냅숏 초안을 만든다.
     */
    private SnapshotDraft readRealSessionSnapshot(SessionKind kind, long sessionId, Instant now) {
        String sessionSql = kind == SessionKind.LIVE
                ? "SELECT 'S' AS rt, CAST(NULL AS VARCHAR(20)) AS c1, CAST(available_krw AS NUMERIC(24, 8)) AS n1, "
                        + "CAST(NULL AS NUMERIC(24, 8)) AS n2, CAST(NULL AS NUMERIC(24, 8)) AS n3, "
                        + "CAST(NULL AS VARCHAR(20)) AS s1 "
                        + "FROM live_trading_session WHERE id = ? AND session_type = 'REAL' "
                : "SELECT 'S' AS rt, CAST(NULL AS VARCHAR(20)) AS c1, CAST(available_krw AS NUMERIC(24, 8)) AS n1, "
                        + "CAST(NULL AS NUMERIC(24, 8)) AS n2, CAST(NULL AS NUMERIC(24, 8)) AS n3, "
                        + "CAST(NULL AS VARCHAR(20)) AS s1 "
                        + "FROM dynamic_session WHERE id = ? AND trading_mode = 'REAL' ";

        String unionSql = sessionSql
                + "UNION ALL "
                + "SELECT 'U', CAST(NULL AS VARCHAR(20)), CAST(COUNT(*) AS NUMERIC(24, 8)), "
                + "CAST(NULL AS NUMERIC(24, 8)), CAST(NULL AS NUMERIC(24, 8)), CAST(NULL AS VARCHAR(20)) "
                + "FROM \"order\" o WHERE o.session_kind = ? AND o.session_id = ? "
                + "AND (o.fill_accounting_pending = TRUE "
                + "OR (o.filled_quantity > 0 AND o.applied_executed_funds IS NULL "
                + "AND (o.state IS NULL OR o.state NOT IN ('FILLED', 'CANCELLED', 'FAILED') "
                + "OR o.position_id IS NULL "
                + "OR EXISTS (SELECT 1 FROM position p WHERE p.id = o.position_id AND p.status IN ('OPEN', 'CLOSING'))))) "
                + "UNION ALL "
                + "SELECT 'O', CAST(NULL AS VARCHAR(20)), CAST(reserved_krw AS NUMERIC(24, 8)), "
                + "CAST(COALESCE(filled_quantity, 0) AS NUMERIC(24, 8)), CAST(NULL AS NUMERIC(24, 8)), CAST(state AS VARCHAR(20)) "
                + "FROM \"order\" WHERE session_kind = ? AND session_id = ? AND side = 'BUY' "
                + "AND (state IS NULL OR state NOT IN ('FILLED', 'CANCELLED', 'FAILED')) "
                + "UNION ALL "
                + "SELECT 'P', coin_pair, CAST(size AS NUMERIC(24, 8)), CAST(avg_price AS NUMERIC(24, 8)), "
                + "CAST(unrealized_pnl AS NUMERIC(24, 8)), CAST(status AS VARCHAR(20)) "
                + "FROM position WHERE session_kind = ? AND session_id = ? "
                + "AND status IN ('OPEN', 'CLOSING') AND size > 0";

        String kindName = kind.name();
        List<UnionRow> rows = readTx.execute(status -> jdbcTemplate.query(
                unionSql,
                (rs, rowNum) -> new UnionRow(
                        rs.getString(1) != null ? rs.getString(1).trim() : "",
                        rs.getString(2),
                        rs.getBigDecimal(3),
                        rs.getBigDecimal(4),
                        rs.getBigDecimal(5),
                        rs.getString(6)
                ),
                sessionId,
                kindName, sessionId,
                kindName, sessionId,
                kindName, sessionId
        ));
        if (rows == null || rows.isEmpty()) {
            return null;
        }

        BigDecimal availableKrw = null;
        long unappliedFillCount = 0L;
        BigDecimal openBuyCommitKrw = BigDecimal.ZERO;
        boolean hasAmbiguousOpenBuy = false;
        BigDecimal holdingsCostKrw = BigDecimal.ZERO;
        int closingPositions = 0;
        List<PoolLossGuard.OpenLot> lots = new ArrayList<>();

        for (UnionRow row : rows) {
            switch (row.rowType()) {
                case "S" -> availableKrw = row.n1();
                case "U" -> unappliedFillCount = row.n1() == null ? 0L : row.n1().longValue();
                case "O" -> {
                    String st = row.s1();
                    BigDecimal reserved = row.n1();
                    BigDecimal filled = row.n2() == null ? BigDecimal.ZERO : row.n2();
                    boolean ambiguousState = st == null
                            || "PARTIAL_FILLED".equalsIgnoreCase(st)
                            || "UNKNOWN".equalsIgnoreCase(st);
                    if (ambiguousState || filled.signum() > 0 || reserved == null || reserved.signum() < 0) {
                        hasAmbiguousOpenBuy = true;
                    } else {
                        openBuyCommitKrw = openBuyCommitKrw.add(reserved);
                    }
                }
                case "P" -> {
                    BigDecimal size = row.n1() == null ? BigDecimal.ZERO : row.n1();
                    BigDecimal avg = row.n2() == null ? BigDecimal.ZERO : row.n2();
                    if (size.signum() > 0) {
                        lots.add(new PoolLossGuard.OpenLot(row.c1(), size, avg, row.n3()));
                        holdingsCostKrw = holdingsCostKrw.add(size.multiply(avg));
                        if ("CLOSING".equalsIgnoreCase(row.s1())) {
                            closingPositions++;
                        }
                    }
                }
                default -> { /* 무시 */ }
            }
        }

        if (availableKrw == null) {
            return null;
        }

        BigDecimal scaledAvailable = scale8(availableKrw);
        BigDecimal scaledOpenBuy = scale8(openBuyCommitKrw);
        BigDecimal scaledCost = scale8(holdingsCostKrw);
        Granularity granularity = Granularity.M1;
        Instant bucketAt = granularity.truncate(now);

        if (unappliedFillCount > 0) {
            return new SnapshotDraft(kind, sessionId, granularity, bucketAt, now,
                    scaledAvailable, scaledOpenBuy, scaledCost, null, null,
                    lots.size(), closingPositions, SRC_UNJUDGED_UNAPPLIED_FILL, false, null);
        }
        if (hasAmbiguousOpenBuy) {
            return new SnapshotDraft(kind, sessionId, granularity, bucketAt, now,
                    scaledAvailable, scaledOpenBuy, scaledCost, null, null,
                    lots.size(), closingPositions, SRC_UNJUDGED_PARTIAL_OR_UNKNOWN, false, null);
        }
        if (lots.isEmpty()) {
            BigDecimal equity = scale8(scaledAvailable.add(scaledOpenBuy));
            return new SnapshotDraft(kind, sessionId, granularity, bucketAt, now,
                    scaledAvailable, scaledOpenBuy, BigDecimal.ZERO.setScale(8, RoundingMode.HALF_UP),
                    BigDecimal.ZERO.setScale(8, RoundingMode.HALF_UP), equity,
                    0, 0, SRC_CASH_ONLY, true, null);
        }

        PoolLossGuard.HoldingsValuation hv = poolLossGuard.valueHoldings(lots, now);
        if (!hv.observed()) {
            return new SnapshotDraft(kind, sessionId, granularity, bucketAt, now,
                    scaledAvailable, scaledOpenBuy, scaledCost, null, null,
                    hv.openPositions(), closingPositions, SRC_UNJUDGED_STALE_OR_FALLBACK, false, hv.oldestMarkAt());
        }
        BigDecimal holdingsMark = scale8(hv.holdings());
        BigDecimal equity = scale8(scaledAvailable.add(scaledOpenBuy).add(holdingsMark));
        return new SnapshotDraft(kind, sessionId, granularity, bucketAt, now,
                scaledAvailable, scaledOpenBuy, scaledCost, holdingsMark, equity,
                hv.openPositions(), closingPositions, SRC_MARK_PRICE_BOOK, true, hv.oldestMarkAt());
    }

    /**
     * 모의투자({@code PAPER}) 1건의 저장 잔고와 열린 포지션 집계를 단일 SQL로 읽는다.
     * {@code paper_trading.position.session_kind}는 NULL일 수 있으므로 필터에 넣지 않는다.
     */
    private SnapshotDraft readPaperSessionSnapshot(long sessionId, Instant now) {
        String sql = "SELECT vb.available_krw, vb.total_krw, vb.updated_at, "
                + "COUNT(p.id) AS open_positions, "
                + "COALESCE(SUM(CASE WHEN p.status = 'CLOSING' THEN 1 ELSE 0 END), 0) AS closing_positions, "
                + "COALESCE(SUM(p.size * p.avg_price), 0) AS holdings_cost_krw "
                + "FROM paper_trading.virtual_balance vb "
                + "LEFT JOIN paper_trading.position p "
                + "ON p.session_id = vb.id AND p.status IN ('OPEN', 'CLOSING') AND p.size > 0 "
                + "WHERE vb.id = ? "
                + "GROUP BY vb.id, vb.available_krw, vb.total_krw, vb.updated_at";
        return readStoredTickSnapshot(SessionKind.PAPER, sessionId, sql, now);
    }

    /**
     * 동적 모의투자({@code DYN_PAPER}) 1건의 저장 잔고와 {@code public.position} 집계를 단일 SQL로 읽는다.
     */
    private SnapshotDraft readDynPaperSessionSnapshot(long sessionId, Instant now) {
        String sql = "SELECT ds.available_krw, ds.total_asset_krw, ds.updated_at, "
                + "COUNT(p.id) AS open_positions, "
                + "COALESCE(SUM(CASE WHEN p.status = 'CLOSING' THEN 1 ELSE 0 END), 0) AS closing_positions, "
                + "COALESCE(SUM(p.size * p.avg_price), 0) AS holdings_cost_krw "
                + "FROM dynamic_session ds "
                + "LEFT JOIN position p "
                + "ON p.session_kind = 'DYN_PAPER' AND p.session_id = ds.id "
                + "AND p.status IN ('OPEN', 'CLOSING') AND p.size > 0 "
                + "WHERE ds.id = ? AND ds.trading_mode = 'PAPER' "
                + "GROUP BY ds.id, ds.available_krw, ds.total_asset_krw, ds.updated_at";
        return readStoredTickSnapshot(SessionKind.DYN_PAPER, sessionId, sql, now);
    }

    private SnapshotDraft readStoredTickSnapshot(SessionKind kind, long sessionId, String sql, Instant now) {
        List<StoredTickRow> rows = readTx.execute(status -> jdbcTemplate.query(
                sql,
                (rs, rowNum) -> new StoredTickRow(
                        rs.getBigDecimal(1),
                        rs.getBigDecimal(2),
                        toInstant(rs.getTimestamp(3)),
                        rs.getInt(4),
                        rs.getInt(5),
                        rs.getBigDecimal(6)
                ),
                sessionId
        ));
        if (rows == null || rows.isEmpty()) {
            return null;
        }
        StoredTickRow r = rows.get(0);
        if (r.availableKrw() == null) {
            return null;
        }
        BigDecimal scaledAvailable = scale8(r.availableKrw());
        BigDecimal scaledCost = scale8(r.holdingsCostKrw() == null ? BigDecimal.ZERO : r.holdingsCostKrw());
        BigDecimal zero = BigDecimal.ZERO.setScale(8, RoundingMode.HALF_UP);
        Granularity granularity = Granularity.H1;
        Instant bucketAt = granularity.truncate(now);

        if (r.storedTotalKrw() == null || r.updatedAt() == null) {
            return new SnapshotDraft(kind, sessionId, granularity, bucketAt, now,
                    scaledAvailable, zero, scaledCost, null, null,
                    r.openPositions(), r.closingPositions(), SRC_UNJUDGED_MISSING_TICK, false, r.updatedAt());
        }
        BigDecimal equity = scale8(r.storedTotalKrw());
        BigDecimal holdingsMark = scale8(equity.subtract(scaledAvailable));
        return new SnapshotDraft(kind, sessionId, granularity, bucketAt, now,
                scaledAvailable, zero, scaledCost, holdingsMark, equity,
                r.openPositions(), r.closingPositions(), SRC_STORED_TICK, true, r.updatedAt());
    }

    /**
     * 멱등 저장 — 동일 {@code (session_kind, session_id, granularity, bucket_at)} 버킷이 이미 있으면
     * 예외 없이 건너뛴다({@code ON CONFLICT DO NOTHING}, PostgreSQL·H2 양쪽 호환).
     */
    private boolean insertIdempotent(SnapshotDraft d) {
        Integer updated = writeTx.execute(status -> jdbcTemplate.update(INSERT_SQL, (PreparedStatement ps) -> {
            ps.setString(1, d.sessionKind().name());
            ps.setLong(2, d.sessionId());
            ps.setString(3, d.granularity().name());
            ps.setTimestamp(4, Timestamp.from(d.bucketAt()));
            ps.setTimestamp(5, Timestamp.from(d.takenAt()));
            ps.setBigDecimal(6, d.availableKrw());
            ps.setBigDecimal(7, d.openBuyCommitKrw());
            ps.setBigDecimal(8, d.holdingsCostKrw());
            setNullableDecimal(ps, 9, d.holdingsMarkKrw());
            setNullableDecimal(ps, 10, d.equityKrw());
            ps.setInt(11, d.openPositions());
            ps.setInt(12, d.closingPositions());
            ps.setString(13, d.priceSource());
            ps.setBoolean(14, d.judged());
            setNullableTimestamp(ps, 15, d.sourceUpdatedAt());
        }));
        return updated != null && updated > 0;
    }

    private void maybePurgeExpired(Instant now) {
        Instant prev = lastPurgedAt.get();
        if (prev != null && Duration.between(prev, now).compareTo(PURGE_INTERVAL) < 0) {
            return;
        }
        if (lastPurgedAt.compareAndSet(prev, now)) {
            try {
                int purged = purgeExpiredSnapshots(now);
                if (purged > 0) {
                    log.debug("[FD03] 만료 세션 스냅숏 정리 완료: deleted={}", purged);
                }
            } catch (Exception e) {
                log.warn("[FD03] 만료 세션 스냅숏 정리 실패: {}", e.getMessage());
            }
        }
    }

    private static void setNullableDecimal(PreparedStatement ps, int index, BigDecimal value)
            throws java.sql.SQLException {
        if (value == null) {
            ps.setNull(index, Types.NUMERIC);
        } else {
            ps.setBigDecimal(index, value);
        }
    }

    private static void setNullableTimestamp(PreparedStatement ps, int index, Instant value)
            throws java.sql.SQLException {
        if (value == null) {
            ps.setNull(index, Types.TIMESTAMP);
        } else {
            ps.setTimestamp(index, Timestamp.from(value));
        }
    }

    private static BigDecimal scale8(BigDecimal v) {
        return v.setScale(8, RoundingMode.HALF_UP);
    }

    private static Instant toInstant(Timestamp ts) {
        return ts == null ? null : ts.toInstant();
    }

    private static Set<Long> parseExcludedIds(String csv) {
        if (csv == null || csv.isBlank()) {
            return Set.of();
        }
        Set<Long> ids = new HashSet<>();
        for (String token : csv.split(",")) {
            String trimmed = token.trim();
            if (trimmed.isEmpty()) {
                continue;
            }
            try {
                ids.add(Long.parseLong(trimmed));
            } catch (NumberFormatException e) {
                log.warn("[FD03] app.equity-snapshot.excluded-paper-session-ids 항목 무시: {}", trimmed);
            }
        }
        return Set.copyOf(ids);
    }

    private record UnionRow(
            String rowType,
            String c1,
            BigDecimal n1,
            BigDecimal n2,
            BigDecimal n3,
            String s1
    ) {}

    private record StoredTickRow(
            BigDecimal availableKrw,
            BigDecimal storedTotalKrw,
            Instant updatedAt,
            int openPositions,
            int closingPositions,
            BigDecimal holdingsCostKrw
    ) {}
}
