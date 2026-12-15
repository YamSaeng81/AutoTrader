package com.cryptoautotrader.api.service;

import com.cryptoautotrader.exchange.upbit.UpbitApiException;
import com.cryptoautotrader.exchange.upbit.UpbitOrderClient;
import com.cryptoautotrader.exchange.upbit.dto.AccountResponse;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.net.SocketTimeoutException;
import java.net.http.HttpTimeoutException;
import java.sql.Timestamp;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

/**
 * <b>FD06 1차 — 읽기 전용 공유 계좌 ↔ 실자금 세션 자본 대조 서비스</b> (2026-12-15).
 *
 * <p>Upbit 실계좌 잔고({@link UpbitOrderClient#getAccounts()})와 DB 실자금 세션
 * ({@code live_trading_session} {@code session_type='REAL'} · {@code dynamic_session} {@code trading_mode='REAL'})·
 * 실자금 주문·포지션({@code session_kind IN ('LIVE','DYNAMIC')})을 단일 읽기 전용 트랜잭션으로 대조한다.</p>
 *
 * <p><b>절대 불변 계약:</b></p>
 * <ul>
 *   <li>완전 읽기 전용 — {@code PortfolioManager.syncTotalCapital}, {@code PortfolioSyncService.syncBalance},
 *       시세 API({@code getTicker}, 공용 rate-limiter 간섭 방지)를 호출하지 않으며 매매 승인·차단에 관여하지 않는다.</li>
 *   <li>보호 66세션({@code PAPER #522..587})이 속한 {@code paper_trading} 스키마와 {@code PAPER}/{@code DYN_PAPER}
 *       세션·포지션·주문에 일절 접근하지 않는다.</li>
 *   <li>{@code asOf} 시각은 반드시 거래소 {@code getAccounts()} 호출 직전에 마이크로초 단위로 고정한다.</li>
 *   <li>거래소 조회 실패(API 키 미설정·401/403·429·타임아웃·네트워크 오류·null 응답) 시 0원으로 채우지 않고
 *       {@link ReconciliationResult#unavailable(String, String)}를 반환(컨트롤러 HTTP 503)하며 실패 결과는 캐시하지 않는다.</li>
 * </ul>
 */
@Service
@Slf4j
public class AccountReconciliationService {

    /** 정상 대조 결과 캐시 유지 시간 (초). */
    public static final long CACHE_TTL_SECONDS = 30L;
    static final Duration CACHE_TTL = Duration.ofSeconds(CACHE_TTL_SECONDS);

    /**
     * 원화 비교 허용 오차(원).
     * {@code available_krw}(소수 2자리)·{@code reserved_krw}(8자리)·거래소 반올림·수수료(0.05%) 미세 오차를 흡수한다.
     */
    public static final BigDecimal KRW_TOLERANCE = new BigDecimal("100.00");

    /** 코인 수량 절대 허용 오차 (업비트 최소 수량 단위 1e-8). */
    public static final BigDecimal QTY_ABS_TOLERANCE = new BigDecimal("0.00000001");

    /** 코인 수량 상대 허용 오차 (0.01% — 체결·수수료 미세 반올림 흡수). */
    public static final BigDecimal QTY_REL_TOLERANCE = new BigDecimal("0.0001");

    /** 먼지 잔고 추정 평가액 임계값(원) — 업비트 최소 주문 금액(5,000원) 미만. */
    public static final BigDecimal DUST_THRESHOLD_KRW = new BigDecimal("5000.00");

    public static final String ERR_API_KEY_NOT_CONFIGURED = "API_KEY_NOT_CONFIGURED";
    public static final String ERR_EXCHANGE_AUTH_FAILED = "EXCHANGE_AUTH_FAILED";
    public static final String ERR_EXCHANGE_RATE_LIMITED = "EXCHANGE_RATE_LIMITED";
    public static final String ERR_EXCHANGE_TIMEOUT = "EXCHANGE_TIMEOUT";
    public static final String ERR_EXCHANGE_API_ERROR = "EXCHANGE_API_ERROR";
    public static final String ERR_EXCHANGE_UNAVAILABLE = "EXCHANGE_UNAVAILABLE";

    public enum OverallStatus {
        MATCH,
        MISMATCH,
        UNJUDGED
    }

    public enum KrwStatus {
        MATCH,
        SURPLUS_UNASSIGNED,
        OVER_ALLOCATED,
        UNJUDGED
    }

    public enum CoinStatus {
        MATCH,
        DUST,
        UNTRACKED_EXCESS,
        DB_EXCESS,
        /** 설정된 외부·에어드랍 제외 통화(DB 실자금 추적 0건일 때만 분류 — 숨기지 않고 투명 표시). */
        EXCLUDED_EXTERNAL
    }

    public enum UnjudgedReason {
        IN_FLIGHT_ORDERS,
        PENDING_FILL_ACCOUNTING,
        POST_AS_OF_FILLS
    }

    public record ReconciliationResult(
            boolean available,
            AccountReconciliationResponse response,
            String errorCode,
            String errorMessage
    ) {
        public static ReconciliationResult ok(AccountReconciliationResponse response) {
            return new ReconciliationResult(true, response, null, null);
        }

        public static ReconciliationResult unavailable(String errorCode, String errorMessage) {
            return new ReconciliationResult(false, null, errorCode, errorMessage);
        }
    }

    public record StoppedSessionReference(
            int liveStoppedCount,
            BigDecimal liveStoppedAvailableKrw,
            int dynamicStoppedCount,
            BigDecimal dynamicStoppedAvailableKrw
    ) {}

    public record KrwReconciliation(
            KrwStatus status,
            BigDecimal exchangeAvailableKrw,
            BigDecimal exchangeLockedKrw,
            BigDecimal exchangeTotalKrw,
            int liveActiveSessionCount,
            BigDecimal liveActiveAvailableKrw,
            int dynamicActiveSessionCount,
            BigDecimal dynamicActiveAvailableKrw,
            BigDecimal allocatedSessionKrw,
            BigDecimal openBuyCommitmentKrw,
            BigDecimal filledSinceAsOfBuyKrw,
            BigDecimal expectedTrackedKrw,
            BigDecimal unassignedKrw,
            BigDecimal toleranceKrw,
            StoppedSessionReference stoppedReference
    ) {}

    public record CoinReconciliation(
            String currency,
            String coinPair,
            CoinStatus status,
            BigDecimal exchangeBalance,
            BigDecimal exchangeLocked,
            BigDecimal exchangeTotal,
            BigDecimal exchangeAvgBuyPrice,
            BigDecimal dbTrackedSize,
            BigDecimal dbLiveSize,
            BigDecimal dbDynamicSize,
            int dbPositionCount,
            int dbReservedSlotCount,
            BigDecimal diffQty,
            BigDecimal estimatedDiffKrw,
            String estimatedValueSource
    ) {}

    public record CoinSummary(
            int totalCoins,
            int matchCount,
            int dustCount,
            int untrackedExcessCount,
            int dbExcessCount
    ) {}

    public record UnjudgedDiagnostics(
            long inFlightOrderCount,
            long pendingFillAccountingCount,
            long postAsOfFillCount
    ) {}

    public record AccountReconciliationResponse(
            OverallStatus status,
            boolean judged,
            List<UnjudgedReason> unjudgedReasons,
            UnjudgedDiagnostics diagnostics,
            Instant asOf,
            Instant completedAt,
            boolean fromCache,
            long cacheAgeSeconds,
            long cacheTtlSeconds,
            BigDecimal dustThresholdKrw,
            KrwReconciliation krw,
            CoinSummary coinSummary,
            int excludedExternalCount,
            List<CoinReconciliation> coins
    ) {
        AccountReconciliationResponse asCachedCopy(long ageSeconds) {
            return new AccountReconciliationResponse(
                    status,
                    judged,
                    unjudgedReasons,
                    diagnostics,
                    asOf,
                    completedAt,
                    true,
                    Math.max(0L, ageSeconds),
                    cacheTtlSeconds,
                    dustThresholdKrw,
                    krw,
                    coinSummary,
                    excludedExternalCount,
                    coins
            );
        }
    }

    private record CachedEntry(AccountReconciliationResponse response, Instant cachedAt) {}

    private record ExchangeCoinBalance(
            BigDecimal balance,
            BigDecimal locked,
            BigDecimal avgBuyPrice
    ) {
        BigDecimal total() {
            return balance.add(locked);
        }
    }

    private record DbPositionAgg(
            BigDecimal liveSize,
            BigDecimal dynamicSize,
            BigDecimal weightedCostSum,
            int positionCount,
            int reservedSlotCount
    ) {
        BigDecimal totalSize() {
            return liveSize.add(dynamicSize);
        }

        BigDecimal weightedAvgPrice() {
            BigDecimal total = totalSize();
            if (total.compareTo(BigDecimal.ZERO) <= 0 || weightedCostSum.compareTo(BigDecimal.ZERO) <= 0) {
                return BigDecimal.ZERO;
            }
            return weightedCostSum.divide(total, 8, RoundingMode.HALF_UP);
        }
    }

    private record DbSnapshot(
            int liveActiveCount,
            BigDecimal liveActiveAvailKrw,
            int liveStoppedCount,
            BigDecimal liveStoppedAvailKrw,
            int dynActiveCount,
            BigDecimal dynActiveAvailKrw,
            int dynStoppedCount,
            BigDecimal dynStoppedAvailKrw,
            BigDecimal openBuyCommitmentKrw,
            BigDecimal filledSinceAsOfBuyKrw,
            long inFlightOrderCount,
            long pendingFillAccountingCount,
            long postAsOfFillCount,
            Map<String, DbPositionAgg> positionsByCurrency
    ) {}

    private final JdbcTemplate jdbcTemplate;
    private final TransactionTemplate readTx;
    private final Object cacheLock = new Object();

    @Autowired(required = false)
    private UpbitOrderClient upbitOrderClient;

    private volatile Clock clock = Clock.systemUTC();
    private volatile CachedEntry cachedEntry;
    private volatile Set<String> ignoredCurrencies;

    public AccountReconciliationService(
            JdbcTemplate jdbcTemplate,
            PlatformTransactionManager transactionManager,
            @Value("${app.reconciliation.ignored-currencies:}") String ignoredCurrenciesCsv
    ) {
        this.jdbcTemplate = jdbcTemplate;
        this.readTx = new TransactionTemplate(transactionManager);
        this.readTx.setReadOnly(true);
        this.ignoredCurrencies = parseIgnoredCurrencies(ignoredCurrenciesCsv);
    }

    /**
     * 공유 Upbit 계좌와 실자금 세션(LIVE·DYNAMIC REAL)의 자본·코인 수량을 읽기 전용으로 대조한다.
     *
     * <p>{@code forceRefresh}가 {@code false}이고 30초 캐시가 유효하면 거래소를 재호출하지 않고 캐시 결과를 반환한다.
     * 캐시 만료·강제 재조회 시에도 동시 요청은 직렬화하여 거래소 중복 호출을 방지한다.</p>
     *
     * @param forceRefresh {@code true}이면 유효 캐시를 무시하고 거래소·DB를 새로 조회
     * @return 정상 대조 결과 또는 거래소 불가 오류 결과(0원 대체 없음)
     */
    public ReconciliationResult reconcile(boolean forceRefresh) {
        synchronized (cacheLock) {
            Instant now = clock.instant();
            if (!forceRefresh) {
                CachedEntry entry = this.cachedEntry;
                if (entry != null) {
                    Duration age = Duration.between(entry.cachedAt(), now);
                    if (!age.isNegative() && age.compareTo(CACHE_TTL) < 0) {
                        return ReconciliationResult.ok(entry.response().asCachedCopy(age.getSeconds()));
                    }
                }
            }

            UpbitOrderClient client = this.upbitOrderClient;
            if (client == null) {
                return ReconciliationResult.unavailable(
                        ERR_API_KEY_NOT_CONFIGURED,
                        "Upbit API 키가 설정되지 않아 거래소 잔고를 대조할 수 없습니다."
                );
            }

            // 🔴 반드시 거래소 getAccounts() 호출 전에 asOf를 마이크로초 단위로 고정한다.
            Instant asOf = clock.instant().truncatedTo(ChronoUnit.MICROS);
            List<AccountResponse> accounts;
            try {
                accounts = client.getAccounts();
            } catch (Exception e) {
                return classifyExchangeFailure(e);
            }
            if (accounts == null) {
                log.warn("FD06 거래소 계좌 조회 결과가 null 입니다.");
                return ReconciliationResult.unavailable(
                        ERR_EXCHANGE_UNAVAILABLE,
                        "거래소 잔고 응답이 비어 있어 대조할 수 없습니다. 잠시 후 다시 시도하세요."
                );
            }

            BigDecimal exKrwAvail = BigDecimal.ZERO;
            BigDecimal exKrwLocked = BigDecimal.ZERO;
            Map<String, ExchangeCoinBalance> exCoins = new LinkedHashMap<>();

            for (AccountResponse acc : accounts) {
                if (acc == null || acc.getCurrency() == null || acc.getCurrency().isBlank()) {
                    continue;
                }
                String currency = acc.getCurrency().trim().toUpperCase(Locale.ROOT);
                BigDecimal bal = nz(acc.getBalance());
                BigDecimal lck = nz(acc.getLocked());
                BigDecimal avg = nz(acc.getAvgBuyPrice());

                if ("KRW".equals(currency)) {
                    exKrwAvail = exKrwAvail.add(bal);
                    exKrwLocked = exKrwLocked.add(lck);
                } else if (bal.add(lck).compareTo(BigDecimal.ZERO) > 0) {
                    ExchangeCoinBalance prev = exCoins.get(currency);
                    if (prev == null) {
                        exCoins.put(currency, new ExchangeCoinBalance(bal, lck, avg));
                    } else {
                        BigDecimal mergedBal = prev.balance().add(bal);
                        BigDecimal mergedLck = prev.locked().add(lck);
                        BigDecimal mergedAvg = prev.avgBuyPrice().compareTo(BigDecimal.ZERO) > 0
                                ? prev.avgBuyPrice() : avg;
                        exCoins.put(currency, new ExchangeCoinBalance(mergedBal, mergedLck, mergedAvg));
                    }
                }
            }

            DbSnapshot db = loadDbSnapshotReadOnly(asOf);
            Instant completedAt = clock.instant().truncatedTo(ChronoUnit.MICROS);
            AccountReconciliationResponse response = buildResponse(
                    asOf, completedAt, exKrwAvail, exKrwLocked, exCoins, db
            );
            this.cachedEntry = new CachedEntry(response, completedAt);
            return ReconciliationResult.ok(response);
        }
    }

    /**
     * 단일 읽기 전용 트랜잭션 안에서 LIVE·DYNAMIC REAL 세션, 실자금 매수 약정·미판정 주문,
     * 실자금 포지션만 조회한다. {@code paper_trading} 스키마와 {@code PAPER}/{@code DYN_PAPER}는 원천 제외한다.
     */
    private DbSnapshot loadDbSnapshotReadOnly(Instant asOf) {
        final Timestamp asOfTs = Timestamp.from(asOf);
        DbSnapshot snapshot = readTx.execute(status -> {
            // 1) LIVE REAL 세션 집계 (활성 배정 상태 vs 정지 참고용 분리)
            int[] liveCounts = new int[2]; // [0]=active, [1]=stopped
            BigDecimal[] liveSums = new BigDecimal[]{BigDecimal.ZERO, BigDecimal.ZERO};
            jdbcTemplate.query(
                    "SELECT status, COUNT(*) AS cnt, COALESCE(SUM(available_krw), 0) AS avail_sum "
                            + "FROM live_trading_session "
                            + "WHERE session_type = 'REAL' "
                            + "AND status IN ('RUNNING', 'PAUSED', 'CREATED', 'STOPPED', 'EMERGENCY_STOPPED') "
                            + "GROUP BY status",
                    (RowCallbackHandler) rs -> {
                        String st = rs.getString("status");
                        int cnt = rs.getInt("cnt");
                        BigDecimal sum = nz(rs.getBigDecimal("avail_sum"));
                        if (isAllocatingStatus(st)) {
                            liveCounts[0] += cnt;
                            liveSums[0] = liveSums[0].add(sum);
                        } else {
                            liveCounts[1] += cnt;
                            liveSums[1] = liveSums[1].add(sum);
                        }
                    }
            );

            // 2) DYNAMIC REAL 세션 집계 (trading_mode = 'REAL' 한정)
            int[] dynCounts = new int[2];
            BigDecimal[] dynSums = new BigDecimal[]{BigDecimal.ZERO, BigDecimal.ZERO};
            jdbcTemplate.query(
                    "SELECT status, COUNT(*) AS cnt, COALESCE(SUM(available_krw), 0) AS avail_sum "
                            + "FROM dynamic_session "
                            + "WHERE trading_mode = 'REAL' "
                            + "AND status IN ('RUNNING', 'PAUSED', 'CREATED', 'STOPPED', 'EMERGENCY_STOPPED') "
                            + "GROUP BY status",
                    (RowCallbackHandler) rs -> {
                        String st = rs.getString("status");
                        int cnt = rs.getInt("cnt");
                        BigDecimal sum = nz(rs.getBigDecimal("avail_sum"));
                        if (isAllocatingStatus(st)) {
                            dynCounts[0] += cnt;
                            dynSums[0] = dynSums[0].add(sum);
                        } else {
                            dynCounts[1] += cnt;
                            dynSums[1] = dynSums[1].add(sum);
                        }
                    }
            );

            // 3) 열린 매수 약정액 (OrderRepository.sumOpenBuyCommitmentKrw 와 동일 공식)
            BigDecimal openBuyCommit = nz(jdbcTemplate.queryForObject(
                    "SELECT COALESCE(SUM(COALESCE(reserved_krw, "
                            + "CASE WHEN order_type = 'MARKET' THEN quantity "
                            + "ELSE COALESCE(price, 0) * quantity END)), 0) "
                            + "FROM \"order\" "
                            + "WHERE side = 'BUY' AND session_kind IN ('LIVE', 'DYNAMIC') "
                            + "AND state IN ('PENDING', 'INTENT_READY', 'SUBMITTING', 'UNKNOWN', 'SUBMITTED', 'PARTIAL_FILLED')",
                    BigDecimal.class
            ));

            // 4) asOf 이후(경계 포함) 로컬 종결 매수 약정액 (OrderRepository.sumBuyCommitmentFilledSince 와 동일)
            BigDecimal filledSinceBuy = nz(jdbcTemplate.queryForObject(
                    "SELECT COALESCE(SUM(COALESCE(reserved_krw, "
                            + "CASE WHEN order_type = 'MARKET' THEN quantity "
                            + "ELSE COALESCE(price, 0) * quantity END)), 0) "
                            + "FROM \"order\" "
                            + "WHERE side = 'BUY' AND session_kind IN ('LIVE', 'DYNAMIC') "
                            + "AND state IN ('FILLED', 'CANCELLED') "
                            + "AND filled_at IS NOT NULL AND filled_at >= ?",
                    BigDecimal.class,
                    asOfTs
            ));

            // 5) 미판정 사유 진단 카운트 (실자금 LIVE/DYNAMIC 주문 한정)
            //    시장가(MARKET) SUBMITTED 주문은 거래소에서 이미 체결됐으나 로컬 폴러가 아직
            //    FILLED 로 갱신하기 직전일 수 있어 일시 불일치 오탐 방지를 위해 보류에 포함한다.
            //    지정가(LIMIT) SUBMITTED 는 체결 전 장시간 대기할 수 있으므로 제외한다.
            long[] diag = jdbcTemplate.queryForObject(
                    "SELECT "
                            + "COALESCE(SUM(CASE WHEN state IN ('SUBMITTING', 'UNKNOWN', 'PARTIAL_FILLED') "
                            + "  OR (state = 'SUBMITTED' AND UPPER(order_type) = 'MARKET') THEN 1 ELSE 0 END), 0) AS in_flight_cnt, "
                            + "COALESCE(SUM(CASE WHEN fill_accounting_pending = TRUE THEN 1 ELSE 0 END), 0) AS pending_acc_cnt, "
                            + "COALESCE(SUM(CASE WHEN filled_at IS NOT NULL AND filled_at >= ? THEN 1 ELSE 0 END), 0) AS post_asof_cnt "
                            + "FROM \"order\" "
                            + "WHERE session_kind IN ('LIVE', 'DYNAMIC')",
                    (rs, rowNum) -> new long[]{
                            rs.getLong("in_flight_cnt"),
                            rs.getLong("pending_acc_cnt"),
                            rs.getLong("post_asof_cnt")
                    },
                    asOfTs
            );
            if (diag == null) {
                diag = new long[]{0L, 0L, 0L};
            }

            // 6) 실자금 OPEN/CLOSING 포지션 (LIVE REAL + DYNAMIC REAL 한정, PAPER/DYN_PAPER 배제)
            Map<String, DbPositionAgg> posMap = new LinkedHashMap<>();
            jdbcTemplate.query(
                    "SELECT p.coin_pair, p.session_kind, COALESCE(p.size, 0) AS sz, COALESCE(p.avg_price, 0) AS avg_p "
                            + "FROM position p "
                            + "WHERE p.status IN ('OPEN', 'CLOSING') "
                            + "AND ("
                            + "  (p.session_kind = 'LIVE' AND (p.session_id IS NULL OR EXISTS ("
                            + "    SELECT 1 FROM live_trading_session l WHERE l.id = p.session_id AND l.session_type = 'REAL'"
                            + "  ))) "
                            + "  OR "
                            + "  (p.session_kind = 'DYNAMIC' AND (p.session_id IS NULL OR EXISTS ("
                            + "    SELECT 1 FROM dynamic_session d WHERE d.id = p.session_id AND d.trading_mode = 'REAL'"
                            + "  )))"
                            + ")",
                    (RowCallbackHandler) rs -> {
                        String currency = extractCurrency(rs.getString("coin_pair"));
                        if (currency == null) {
                            return;
                        }
                        String kind = rs.getString("session_kind");
                        BigDecimal sz = nz(rs.getBigDecimal("sz"));
                        BigDecimal avgP = nz(rs.getBigDecimal("avg_p"));
                        DbPositionAgg prev = posMap.getOrDefault(
                                currency,
                                new DbPositionAgg(BigDecimal.ZERO, BigDecimal.ZERO, BigDecimal.ZERO, 0, 0)
                        );
                        if (sz.compareTo(BigDecimal.ZERO) > 0) {
                            BigDecimal nextLive = "LIVE".equals(kind) ? prev.liveSize().add(sz) : prev.liveSize();
                            BigDecimal nextDyn = "DYNAMIC".equals(kind) ? prev.dynamicSize().add(sz) : prev.dynamicSize();
                            BigDecimal nextCost = avgP.compareTo(BigDecimal.ZERO) > 0
                                    ? prev.weightedCostSum().add(sz.multiply(avgP))
                                    : prev.weightedCostSum();
                            posMap.put(currency, new DbPositionAgg(
                                    nextLive, nextDyn, nextCost, prev.positionCount() + 1, prev.reservedSlotCount()
                            ));
                        } else {
                            posMap.put(currency, new DbPositionAgg(
                                    prev.liveSize(), prev.dynamicSize(), prev.weightedCostSum(),
                                    prev.positionCount(), prev.reservedSlotCount() + 1
                            ));
                        }
                    }
            );

            return new DbSnapshot(
                    liveCounts[0], liveSums[0], liveCounts[1], liveSums[1],
                    dynCounts[0], dynSums[0], dynCounts[1], dynSums[1],
                    openBuyCommit, filledSinceBuy,
                    diag[0], diag[1], diag[2],
                    posMap
            );
        });

        if (snapshot == null) {
            throw new IllegalStateException("FD06 읽기 전용 DB 스냅숏이 null 입니다.");
        }
        return snapshot;
    }

    private AccountReconciliationResponse buildResponse(
            Instant asOf,
            Instant completedAt,
            BigDecimal exKrwAvail,
            BigDecimal exKrwLocked,
            Map<String, ExchangeCoinBalance> exCoins,
            DbSnapshot db
    ) {
        List<UnjudgedReason> reasons = new ArrayList<>();
        if (db.inFlightOrderCount() > 0) {
            reasons.add(UnjudgedReason.IN_FLIGHT_ORDERS);
        }
        if (db.pendingFillAccountingCount() > 0) {
            reasons.add(UnjudgedReason.PENDING_FILL_ACCOUNTING);
        }
        if (db.postAsOfFillCount() > 0) {
            reasons.add(UnjudgedReason.POST_AS_OF_FILLS);
        }
        boolean judged = reasons.isEmpty();

        // ── KRW 대조 ───────────────────────────────────────────────
        BigDecimal exKrwTotal = scaleKrw(exKrwAvail.add(exKrwLocked));
        BigDecimal allocatedSessionKrw = scaleKrw(db.liveActiveAvailKrw().add(db.dynActiveAvailKrw()));
        BigDecimal openBuyCommit = scaleKrw(db.openBuyCommitmentKrw());
        BigDecimal filledSinceBuy = scaleKrw(db.filledSinceAsOfBuyKrw());
        BigDecimal expectedTrackedKrw = scaleKrw(allocatedSessionKrw.add(openBuyCommit).add(filledSinceBuy));
        BigDecimal unassignedKrw = scaleKrw(exKrwTotal.subtract(expectedTrackedKrw));

        KrwStatus krwStatus;
        if (!judged) {
            krwStatus = KrwStatus.UNJUDGED;
        } else if (unassignedKrw.compareTo(KRW_TOLERANCE.negate()) < 0) {
            krwStatus = KrwStatus.OVER_ALLOCATED;
        } else if (unassignedKrw.abs().compareTo(KRW_TOLERANCE) <= 0) {
            krwStatus = KrwStatus.MATCH;
        } else {
            krwStatus = KrwStatus.SURPLUS_UNASSIGNED;
        }

        KrwReconciliation krwRec = new KrwReconciliation(
                krwStatus,
                scaleKrw(exKrwAvail),
                scaleKrw(exKrwLocked),
                exKrwTotal,
                db.liveActiveCount(),
                scaleKrw(db.liveActiveAvailKrw()),
                db.dynActiveCount(),
                scaleKrw(db.dynActiveAvailKrw()),
                allocatedSessionKrw,
                openBuyCommit,
                filledSinceBuy,
                expectedTrackedKrw,
                unassignedKrw,
                KRW_TOLERANCE,
                new StoppedSessionReference(
                        db.liveStoppedCount(),
                        scaleKrw(db.liveStoppedAvailKrw()),
                        db.dynStoppedCount(),
                        scaleKrw(db.dynStoppedAvailKrw())
                )
        );

        // ── 코인별 수량 대조 (getTicker 호출 0회) ───────────────────
        Set<String> allCurrencies = new TreeSet<>();
        allCurrencies.addAll(exCoins.keySet());
        for (Map.Entry<String, DbPositionAgg> e : db.positionsByCurrency().entrySet()) {
            // size=0 예약 슬롯만 있고 거래소 잔고가 0인 코인은 불필요한 잡음 행을 만들지 않는다.
            if (e.getValue().totalSize().compareTo(BigDecimal.ZERO) > 0 || exCoins.containsKey(e.getKey())) {
                allCurrencies.add(e.getKey());
            }
        }

        List<CoinReconciliation> coinList = new ArrayList<>();
        int matchCount = 0;
        int dustCount = 0;
        int untrackedCount = 0;
        int dbExcessCount = 0;
        int excludedExternalCount = 0;
        Set<String> ignored = this.ignoredCurrencies;

        for (String currency : allCurrencies) {
            ExchangeCoinBalance ex = exCoins.getOrDefault(
                    currency,
                    new ExchangeCoinBalance(BigDecimal.ZERO, BigDecimal.ZERO, BigDecimal.ZERO)
            );
            DbPositionAgg pos = db.positionsByCurrency().getOrDefault(
                    currency,
                    new DbPositionAgg(BigDecimal.ZERO, BigDecimal.ZERO, BigDecimal.ZERO, 0, 0)
            );
            BigDecimal exTotal = ex.total();
            BigDecimal dbTotal = pos.totalSize();
            BigDecimal diffQty = exTotal.subtract(dbTotal);
            BigDecimal absDiff = diffQty.abs();
            BigDecimal refQty = exTotal.max(dbTotal);
            BigDecimal qtyTol = QTY_ABS_TOLERANCE.max(refQty.multiply(QTY_REL_TOLERANCE));

            BigDecimal estDiffKrw = null;
            String estSource = "UNKNOWN";
            if (ex.avgBuyPrice().compareTo(BigDecimal.ZERO) > 0) {
                estDiffKrw = scaleKrw(absDiff.multiply(ex.avgBuyPrice()));
                estSource = "EXCHANGE_AVG_BUY_PRICE";
            } else {
                BigDecimal dbAvg = pos.weightedAvgPrice();
                if (dbAvg.compareTo(BigDecimal.ZERO) > 0) {
                    estDiffKrw = scaleKrw(absDiff.multiply(dbAvg));
                    estSource = "DB_AVG_PRICE";
                }
            }

            CoinStatus coinStatus;
            if (absDiff.compareTo(qtyTol) <= 0) {
                coinStatus = CoinStatus.MATCH;
                matchCount++;
            } else if (diffQty.compareTo(BigDecimal.ZERO) > 0) {
                if (ignored.contains(currency)
                        && dbTotal.compareTo(BigDecimal.ZERO) == 0
                        && pos.positionCount() == 0) {
                    // 에어드랍·외부 보유로 등록된 통화라도 DB 실자금 포지션이 없을 때만 투명 제외한다.
                    coinStatus = CoinStatus.EXCLUDED_EXTERNAL;
                    excludedExternalCount++;
                } else if (estDiffKrw != null && estDiffKrw.compareTo(DUST_THRESHOLD_KRW) < 0) {
                    coinStatus = CoinStatus.DUST;
                    dustCount++;
                } else {
                    coinStatus = CoinStatus.UNTRACKED_EXCESS;
                    untrackedCount++;
                }
            } else {
                coinStatus = CoinStatus.DB_EXCESS;
                dbExcessCount++;
            }

            coinList.add(new CoinReconciliation(
                    currency,
                    "KRW-" + currency,
                    coinStatus,
                    scaleQty(ex.balance()),
                    scaleQty(ex.locked()),
                    scaleQty(exTotal),
                    scaleQty(ex.avgBuyPrice()),
                    scaleQty(dbTotal),
                    scaleQty(pos.liveSize()),
                    scaleQty(pos.dynamicSize()),
                    pos.positionCount(),
                    pos.reservedSlotCount(),
                    scaleQty(diffQty),
                    estDiffKrw,
                    estSource
            ));
        }

        coinList.sort(Comparator
                .comparingInt((CoinReconciliation c) -> severityRank(c.status()))
                .thenComparing(CoinReconciliation::currency));

        OverallStatus overallStatus;
        if (!judged) {
            overallStatus = OverallStatus.UNJUDGED;
        } else if (krwStatus == KrwStatus.OVER_ALLOCATED || dbExcessCount > 0 || untrackedCount > 0) {
            overallStatus = OverallStatus.MISMATCH;
        } else {
            overallStatus = OverallStatus.MATCH;
        }

        return new AccountReconciliationResponse(
                overallStatus,
                judged,
                List.copyOf(reasons),
                new UnjudgedDiagnostics(
                        db.inFlightOrderCount(),
                        db.pendingFillAccountingCount(),
                        db.postAsOfFillCount()
                ),
                asOf,
                completedAt,
                false,
                0L,
                CACHE_TTL_SECONDS,
                DUST_THRESHOLD_KRW,
                krwRec,
                new CoinSummary(coinList.size(), matchCount, dustCount, untrackedCount, dbExcessCount),
                excludedExternalCount,
                List.copyOf(coinList)
        );
    }

    /**
     * {@link UpbitOrderClient#getAccounts()}의 감싸인 예외 사슬을 분류한다.
     * 원본 메시지·응답 본문·스택은 서버 로그에만 남기고 호출자에는 고정 안전 문구만 돌려준다.
     */
    private ReconciliationResult classifyExchangeFailure(Exception e) {
        Throwable cur = e;
        UpbitApiException apiEx = null;
        boolean timeout = false;
        int depth = 0;
        while (cur != null && depth < 16) {
            if (cur instanceof UpbitApiException uae) {
                apiEx = uae;
                break;
            }
            if (cur instanceof HttpTimeoutException || cur instanceof SocketTimeoutException) {
                timeout = true;
            }
            cur = cur.getCause();
            depth++;
        }

        if (apiEx != null) {
            int code = apiEx.getStatusCode();
            log.warn("FD06 거래소 잔고 조회 API 오류: status={}, errorName={}", code, apiEx.getErrorName());
            if (code == 401 || code == 403) {
                return ReconciliationResult.unavailable(
                        ERR_EXCHANGE_AUTH_FAILED,
                        "거래소 API 인증에 실패했습니다(HTTP " + code + "). API 키·권한·허용 IP를 확인하세요."
                );
            }
            if (code == 429) {
                return ReconciliationResult.unavailable(
                        ERR_EXCHANGE_RATE_LIMITED,
                        "거래소 요청 한도(HTTP 429)를 초과했습니다. 잠시 후 다시 시도하세요."
                );
            }
            return ReconciliationResult.unavailable(
                    ERR_EXCHANGE_API_ERROR,
                    "거래소 잔고 조회에 실패했습니다(HTTP " + code + "). 잠시 후 다시 시도하세요."
            );
        }

        if (timeout) {
            log.warn("FD06 거래소 잔고 조회 시간 초과: {}", e.getClass().getSimpleName());
            return ReconciliationResult.unavailable(
                    ERR_EXCHANGE_TIMEOUT,
                    "거래소 잔고 조회 시간이 초과되었습니다. 잠시 후 다시 시도하세요."
            );
        }

        log.warn("FD06 거래소 잔고 조회 실패: {}", e.getClass().getSimpleName(), e);
        return ReconciliationResult.unavailable(
                ERR_EXCHANGE_UNAVAILABLE,
                "거래소 잔고를 일시적으로 조회할 수 없습니다. 잠시 후 다시 시도하세요."
        );
    }

    private static boolean isAllocatingStatus(String status) {
        return "RUNNING".equals(status) || "PAUSED".equals(status) || "CREATED".equals(status);
    }

    private static int severityRank(CoinStatus status) {
        return switch (status) {
            case DB_EXCESS -> 0;
            case UNTRACKED_EXCESS -> 1;
            case DUST -> 2;
            case MATCH -> 3;
            case EXCLUDED_EXTERNAL -> 4;
        };
    }

    /**
     * 외부·에어드랍 제외 통화 CSV를 대문자 통화 코드 집합으로 파싱한다.
     * {@code KRW-} 접두어가 붙어 있어도 통화 코드만 추출하며, 원화({@code KRW})는 절대 제외하지 않는다.
     */
    static Set<String> parseIgnoredCurrencies(String csv) {
        if (csv == null || csv.isBlank()) {
            return Set.of();
        }
        Set<String> result = new TreeSet<>();
        for (String token : csv.split(",")) {
            String cur = extractCurrency(token);
            if (cur != null && !cur.isBlank() && !"KRW".equals(cur)) {
                result.add(cur);
            }
        }
        return Set.copyOf(result);
    }

    private static String extractCurrency(String coinPair) {
        if (coinPair == null || coinPair.isBlank()) {
            return null;
        }
        String trimmed = coinPair.trim().toUpperCase(Locale.ROOT);
        if (trimmed.startsWith("KRW-") && trimmed.length() > 4) {
            return trimmed.substring(4);
        }
        return trimmed;
    }

    private static BigDecimal nz(BigDecimal v) {
        return v == null ? BigDecimal.ZERO : v;
    }

    private static BigDecimal scaleKrw(BigDecimal v) {
        return nz(v).setScale(2, RoundingMode.HALF_UP);
    }

    private static BigDecimal scaleQty(BigDecimal v) {
        return nz(v).setScale(8, RoundingMode.HALF_UP);
    }

    // ── 테스트 전용 훅 (프로덕션 경로에서는 호출되지 않음) ─────────────

    void setUpbitOrderClientForTest(UpbitOrderClient client) {
        synchronized (cacheLock) {
            this.upbitOrderClient = client;
            this.cachedEntry = null;
        }
    }

    UpbitOrderClient getUpbitOrderClientForTest() {
        return this.upbitOrderClient;
    }

    void setClockForTest(Clock clock) {
        synchronized (cacheLock) {
            this.clock = clock == null ? Clock.systemUTC() : clock;
        }
    }

    void clearCacheForTest() {
        synchronized (cacheLock) {
            this.cachedEntry = null;
        }
    }

    void setIgnoredCurrenciesForTest(String csv) {
        synchronized (cacheLock) {
            this.ignoredCurrencies = parseIgnoredCurrencies(csv);
            this.cachedEntry = null;
        }
    }
}
