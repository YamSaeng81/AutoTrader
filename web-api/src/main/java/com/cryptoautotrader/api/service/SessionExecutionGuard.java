package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.exception.ExecutionChangedException;
import com.cryptoautotrader.api.exception.ExecutionCheckUnavailableException;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceException;
import org.springframework.dao.DataAccessException;
import jakarta.persistence.PersistenceContext;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.locks.ReentrantLock;

/**
 * <b>세션 실행 잠금과 기대 실행 확인</b> (12-02 야간 §1, 기점 43e13c76).
 *
 * <p>실행 식별자는 {@code started_at} 이다 — 이 값은 시작({@code LiveTradingService.startLocked}: 수동 시작·거래소 복구 재시작 공용,
 * {@code DynamicTradingService.startSession})에서만 쓰인다. 정지·비상정지는 바꾸지 않는다.</p>
 *
 * <h3>왜 세션 행 잠금이 아니라 권고 잠금인가</h3>
 * <p>정지·비상정지의 상태 전이는 {@code balanceUpdater.apply}(REQUIRES_NEW, 같은 스레드의 다른 연결)가 세션 행을 UPDATE 한다. 바깥 정지
 * 트랜잭션이 확인할 때 세션 행을 {@code FOR UPDATE} 로 쥐면 안쪽 갱신이 바깥을 기다리고 바깥은 안쪽이 끝나기를 기다린다 — 2026-08-25
 * DYNAMIC 자기 교착(16세션 29시간 무응답)과 같은 형태다. 계좌 잠금({@code account_capital_lock})은 모든 세션의 매수 예약을 막으므로
 * 정지 본체(취소 요청 등 외부 호출 포함) 동안 쥐지 않는다.</p>
 *
 * <p>그래서 <b>세션별 트랜잭션 수명 권고 잠금</b>을 쓴다 — {@code pg_advisory_xact_lock(class, id)}. 이 잠금을 잡는 곳은 셋뿐이다:
 * ① 새 실행을 만드는 시작·복구 재시작(트랜잭션 맨 앞, 계좌·세션 잠금보다 먼저) ② 기대값이 있는 정지 ③ 기대값이 있는 비상정지(둘 다
 * 확인 직전). 정지 본체 안쪽의 REQUIRES_NEW 트랜잭션·체결 반영·평가 루프는 이 잠금을 잡지 않으므로 자기 교착이 없고, 시작은 이 잠금을
 * 기다리는 동안 다른 잠금을 쥐지 않으므로 순환이 없다. 기대값 없는 기존 수동 정지는 잡지 않는다(기존 계약).</p>
 *
 * <p>확인 뒤 커밋까지 같은 세션에 새 실행(새 started_at)이 커밋될 수 없다. 사람의 기대값 없는 정지는 그 사이에도 들어올 수 있지만 새 실행을
 * 만들지 않는다 — 정지 본체의 기존 상태 검사가 다룬다.</p>
 *
 * <p>시험 기반(H2)은 같은 수명의 JVM 잠금이다(단일 인스턴스는 기동 시 강제된다) — {@code OrderExecutionEngine.lockSellSubmission} 과 같은 방식.</p>
 */
@Slf4j
@Component
public class SessionExecutionGuard {

    /** 세션 표 — 번호는 표마다 따로 매긴다. */
    public enum Table {
        LIVE(0x45584C56, "LiveTradingSessionEntity"),      // "EXLV"
        DYNAMIC(0x45584459, "DynamicSessionEntity");        // "EXDY"

        final int lockClass;
        final String entity;

        Table(int lockClass, String entity) {
            this.lockClass = lockClass;
            this.entity = entity;
        }
    }

    @PersistenceContext
    private EntityManager em;

    @Autowired(required = false)
    private JdbcTemplate jdbcTemplate;

    private volatile Boolean postgres;
    private final ConcurrentHashMap<String, ReentrantLock> jvmLocks = new ConcurrentHashMap<>();

    /** 호출자 트랜잭션이 끝날 때까지 이 세션의 실행 잠금을 쥔다. */
    public void lockExecution(Table table, Long sessionId) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()) {
            throw new IllegalStateException("세션 실행 잠금은 트랜잭션 안에서만 잡는다 (" + table + " #" + sessionId + ")");
        }
        int objid = (int) (sessionId ^ (sessionId >>> 32));
        if (isPostgres()) {
            jdbcTemplate.query("SELECT pg_advisory_xact_lock(?, ?)", rs -> null, table.lockClass, objid);
            return;
        }
        ReentrantLock l = jvmLocks.computeIfAbsent(table + ":" + sessionId, k -> new ReentrantLock());
        try {
            if (!l.tryLock(30, TimeUnit.SECONDS)) {
                throw new IllegalStateException("세션 실행 잠금 대기 시간 초과 (" + table + " #" + sessionId + ")");
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("세션 실행 잠금 대기 중단 (" + table + " #" + sessionId + ")", e);
        }
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override
            public void afterCompletion(int status) {
                l.unlock();
            }
        });
    }

    /**
     * 실행 잠금을 쥔 뒤, 기대한 실행이 지금 RUNNING 인 실행인지 확인한다. 아니면 {@link ExecutionChangedException} — 호출자는 아무것도
     * 바꾸기 전에 이 메서드를 부른다. 세션이 없으면 아무것도 하지 않는다(호출자의 기존 없음 처리가 그대로 응답한다).
     *
     * <p>비교는 마이크로초 단위(PostgreSQL {@code timestamp} 정밀도)다. 기대값은 서버가 읽어 보여 준 값을 그대로 보내야 한다 — 정밀도를 줄인
     * 값은 다른 실행으로 거절된다(안전 쪽 실패).</p>
     */
    public void requireExpectedExecution(Table table, Long sessionId, Instant expectedStartedAt) {
        if (expectedStartedAt == null) {
            throw new IllegalArgumentException("기대 실행 식별자가 없다");
        }
        List<Object[]> rows;
        try {
            lockExecution(table, sessionId);
            // 잠금 뒤 DB 에서 다시 읽는다 — JPQL 스칼라 조회는 영속성 컨텍스트가 아니라 DB 를 읽는다(READ COMMITTED: 잠금 전에 커밋된 시작이 보인다).
            rows = em.createQuery("SELECT s.status, s.startedAt FROM " + table.entity + " s WHERE s.id = :id", Object[].class)
                    .setParameter("id", sessionId)
                    .getResultList();
        } catch (DataAccessException | PersistenceException e) {
            // 🔴 12-03 §1: 잠금 대기 제한(PG lock_timeout, 운영 기본 10s)·확인 읽기 실패는 '확인 불가'다 — 성공도 실행 변경도 아니다.
            //    아무것도 바꾸기 전이며 호출자 트랜잭션은 롤백된다. 원인 원문은 응답이 아니라 서버 로그에만 남긴다(처리기 참조).
            log.warn("기대 실행 확인 불가 {} #{} — 취소·청산·상태 전이 없음: {}", table, sessionId, e.getClass().getSimpleName());
            throw new ExecutionCheckUnavailableException(table + " 세션 #" + sessionId + " 기대 실행 확인 불가", e);
        }
        if (rows.isEmpty()) {
            return;
        }
        String status = (String) rows.get(0)[0];
        Instant current = (Instant) rows.get(0)[1];
        Instant expected = expectedStartedAt.truncatedTo(ChronoUnit.MICROS);
        boolean sameRun = current != null && current.truncatedTo(ChronoUnit.MICROS).equals(expected);
        if (sameRun && "RUNNING".equals(status)) {
            return;
        }
        String why = !sameRun
                ? String.format("다른 실행이다 — 기대 started_at %s, 현재 %s (상태 %s)", expectedStartedAt, current, status)
                : String.format("기대한 실행(started_at %s)이 이미 끝났다 — 현재 상태 %s", current, status);
        log.warn("기대 실행 확인 거절 {} #{}: {} — 취소·청산·상태 전이 없음", table, sessionId, why);
        throw new ExecutionChangedException(table + " 세션 #" + sessionId + " " + why, status, current);
    }

    private boolean isPostgres() {
        Boolean v = postgres;
        if (v == null) {
            v = jdbcTemplate != null && Boolean.TRUE.equals(jdbcTemplate.execute(
                    (org.springframework.jdbc.core.ConnectionCallback<Boolean>) c ->
                            c.getMetaData().getDatabaseProductName().toLowerCase(Locale.ROOT).contains("postgres")));
            postgres = v;
        }
        return v;
    }
}
