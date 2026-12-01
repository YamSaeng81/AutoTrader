package com.cryptoautotrader.api.service;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import java.util.Set;

/**
 * 세션 삭제 보호 (검토 review-cleanup-prep-20261201 §1, 2026-12-01).
 *
 * <p>삭제는 기록 정리이지 청산·정산 수단이 아니다. 이 판정은 거래소 호출을 하지 않고, 행을 바꾸지 않는다.
 * 호출하는 쪽은 <b>세션 행을 잠근 뒤</b> 이 판정을 부르고 같은 트랜잭션에서 상태를 바꾼다.
 * 조회 오류는 삼키지 않는다(빈 목록·0 으로 바꾸면 허용으로 새기 때문).</p>
 *
 * <ul>
 *   <li>LIVE/DYNAMIC: 자금 모드가 정확히 {@code PAPER} 가 아니면(REAL·미확인) 상태와 무관하게 거절 — 원장 보존.</li>
 *   <li>확인된 PAPER 도 상태가 CREATED·STOPPED·EMERGENCY_STOPPED 가 아니면 거절(RUNNING·PAUSED·CLOSING·불명).</li>
 *   <li>잔여가 있으면 거절: CLOSED 가 아닌 포지션, 종결(FILLED·CANCELLED·FAILED)이 아닌 주문, 회계 반영 대기,
 *       미해결 정산 불일치, 끝나지 않은 정리 대기.</li>
 *   <li>모의(paper_trading) 522~587 은 단건·다건 모두 거절. 다른 종류의 세션 번호에는 적용하지 않는다.</li>
 * </ul>
 */
@Component
public class SessionDeletionGuard {

    /** 삭제 가능한 종료·시작 전 상태. 그 밖(RUNNING·PAUSED·CLOSING·불명)은 거절. */
    static final Set<String> DELETABLE_SESSION_STATUS = Set.of("CREATED", "STOPPED", "EMERGENCY_STOPPED");
    /** 종결 주문 상태 — 이 밖의 상태(활성·UNKNOWN·불명·NULL)는 잔여로 본다. */
    static final String TERMINAL_ORDER_STATES = "('FILLED','CANCELLED','FAILED')";
    /** 보존 대상 모의 세션 번호 — paper_trading.virtual_balance 의 522~587(화면 출력 편차 기록 대상, 지시로 보존). */
    public static final long PROTECTED_PAPER_MIN = 522L;
    public static final long PROTECTED_PAPER_MAX = 587L;

    private final JdbcTemplate jdbc;

    public SessionDeletionGuard(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 삭제 보호에 걸린 거절. 상태 충돌(409)로 응답한다. */
    public static class DeletionBlockedException extends IllegalStateException {
        public DeletionBlockedException(String message) {
            super(message);
        }
    }

    /**
     * LIVE/DYNAMIC 세션 삭제 가능 판정.
     *
     * @param label   메시지용 대상 표기(예: "LIVE #215")
     * @param mode    LIVE 의 session_type 또는 DYNAMIC 의 trading_mode — 정확히 PAPER 일 때만 진행
     * @param status  잠금 뒤 읽은 세션 상태
     * @param kind    주문·포지션의 session_kind (LIVE / DYN_PAPER)
     */
    public void requireDeletableSession(String label, String mode, String status, String kind, long sessionId) {
        if (!"PAPER".equals(mode)) {
            throw new DeletionBlockedException(label + " 삭제할 수 없습니다 — "
                    + (mode == null || !"REAL".equals(mode) ? "자금 모드 미확인(" + mode + ")" : "REAL 실자금")
                    + " 세션은 원장 보존 대상입니다.");
        }
        if (status == null || !DELETABLE_SESSION_STATUS.contains(status)) {
            throw new DeletionBlockedException(label + " 삭제할 수 없습니다 — 상태 " + status
                    + " (CREATED·STOPPED·EMERGENCY_STOPPED 만 허용). RUNNING 이면 먼저 정지하세요.");
        }
        List<String> residue = new ArrayList<>();
        add(residue, "OPEN/CLOSING·불명 포지션", "SELECT count(*) FROM position WHERE session_kind = ? AND session_id = ? "
                + "AND (status IS NULL OR status <> 'CLOSED')", kind, sessionId);
        add(residue, "활성·UNKNOWN·불명 주문", "SELECT count(*) FROM \"order\" WHERE session_kind = ? AND session_id = ? "
                + "AND (state IS NULL OR state NOT IN " + TERMINAL_ORDER_STATES + ")", kind, sessionId);
        add(residue, "회계 반영 대기 주문", "SELECT count(*) FROM \"order\" WHERE session_kind = ? AND session_id = ? "
                + "AND fill_accounting_pending = TRUE", kind, sessionId);
        add(residue, "미해결 정산 불일치", "SELECT count(*) FROM order_settlement_discrepancy d JOIN \"order\" o ON o.id = d.order_id "
                + "WHERE o.session_kind = ? AND o.session_id = ? AND d.resolved_at IS NULL", kind, sessionId);
        add(residue, "정리 대기", "SELECT count(*) FROM position_cleanup WHERE session_kind = ? AND session_id = ? AND done_at IS NULL",
                kind, sessionId);
        if (!residue.isEmpty()) {
            throw new DeletionBlockedException(label + " 삭제할 수 없습니다 — 잔여 " + String.join(", ", residue)
                    + ". 삭제는 청산·정산을 하지 않습니다(정상 정지·정산 완료 뒤 다시 확인).");
        }
    }

    /**
     * 잠그려던 모의 세션 행이 없음. 다건 삭제에서는 입력 오류(400)로 응답하고(전역 IllegalArgumentException),
     * 단건 삭제 컨트롤러는 이 타입만 404 로 바꾼다.
     */
    public static class PaperSessionNotFoundException extends IllegalArgumentException {
        public PaperSessionNotFoundException(Long id) {
            super("세션을 찾을 수 없습니다: id=" + id);
        }
    }

    /** 모의 세션 번호가 보존 범위(522~587)인지. */
    public static boolean isProtectedPaper(Long id) {
        return id != null && id >= PROTECTED_PAPER_MIN && id <= PROTECTED_PAPER_MAX;
    }

    /** 모의 보존 범위 거절 — 하나라도 있으면 전체 거절. */
    public void requireNoProtectedPaper(Collection<Long> ids) {
        List<Long> hit = ids.stream().filter(SessionDeletionGuard::isProtectedPaper).sorted().toList();
        if (!hit.isEmpty()) {
            throw new DeletionBlockedException("모의 세션 " + hit + " 은 보존 대상(522~587)이라 삭제할 수 없습니다.");
        }
    }

    /**
     * 모의(paper_trading) 세션 행을 잠그고 삭제 가능 판정. 잠근 행의 상태를 돌려받아 판정하므로
     * 동시 시작·정산과 엇갈리지 않는다. 없는 ID 는 {@link PaperSessionNotFoundException}(IllegalArgumentException).
     * 잠금은 ID 오름차순으로 건다 — 서로 반대 순서로 같은 세션들을 지우는 두 요청이 교착하지 않게 한다.
     */
    public void lockAndRequireDeletablePaper(List<Long> ids) {
        for (Long id : ids.stream().sorted().toList()) {
            List<String> st = jdbc.queryForList("SELECT status FROM paper_trading.virtual_balance WHERE id = ? FOR UPDATE", String.class, id);
            if (st.isEmpty()) {
                throw new PaperSessionNotFoundException(id);
            }
            String status = st.get(0);
            if (!"STOPPED".equals(status)) {
                throw new DeletionBlockedException("모의 세션 #" + id + " 삭제할 수 없습니다 — 상태 " + status
                        + " (STOPPED 만 허용). 진행 중이면 먼저 중단하세요.");
            }
            Integer closing = jdbc.queryForObject("SELECT count(*) FROM paper_trading.position WHERE session_id = ? AND status = 'CLOSING'",
                    Integer.class, id);
            if (closing == null || closing > 0) {
                // 종전 문구 유지("청산 대기") — 첫 유효 시세에 정산된 뒤 삭제한다.
                throw new DeletionBlockedException("청산 대기 포지션이 있어 삭제할 수 없습니다 — 첫 유효 시세에 정산된 뒤 삭제하세요. (모의 세션 #" + id + ")");
            }
            List<String> residue = new ArrayList<>();
            add(residue, "OPEN·불명 포지션", "SELECT count(*) FROM paper_trading.position WHERE session_id = ? "
                    + "AND (status IS NULL OR status <> 'CLOSED')", id);
            add(residue, "미체결·불명 주문", "SELECT count(*) FROM paper_trading.\"order\" WHERE session_id = ? "
                    + "AND (state IS NULL OR state NOT IN ('FILLED','CANCELLED'))", id);
            if (!residue.isEmpty()) {
                throw new DeletionBlockedException("모의 세션 #" + id + " 삭제할 수 없습니다 — 잔여 " + String.join(", ", residue) + ".");
            }
        }
    }

    private void add(List<String> residue, String what, String sql, Object... args) {
        Integer n = jdbc.queryForObject(sql, Integer.class, args);
        if (n == null || n > 0) {
            residue.add(what + (n == null ? "(조회값 없음)" : " " + n + "건"));
        }
    }
}
