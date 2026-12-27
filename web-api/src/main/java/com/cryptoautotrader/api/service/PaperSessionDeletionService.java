package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.repository.paper.PaperOrderRepository;
import com.cryptoautotrader.api.repository.paper.PaperPositionRepository;
import com.cryptoautotrader.api.repository.paper.VirtualBalanceRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;

/**
 * 모의투자 세션 이력 삭제 (PaperTradingService 분해 Phase 1, 2026-12-28).
 * 검증 순서·삭제 보호는 종전과 같다. 전략 상태 정리는 호출자(PaperTradingService)가 한다.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class PaperSessionDeletionService {

    private final VirtualBalanceRepository balanceRepo;
    private final PaperPositionRepository positionRepo;
    private final PaperOrderRepository orderRepo;
    private final SessionDeletionGuard sessionDeletionGuard;

    /**
     * 모의투자 세션 이력 단건 삭제 (삭제 보호 2026-12-01).
     * <ul>
     *   <li>NULL·없는 ID → IllegalArgumentException(404).</li>
     *   <li>보존 범위 522~587 → 거절(IllegalStateException).</li>
     *   <li>행을 잠근 뒤: STOPPED 가 아니면(RUNNING·불명) 거절, CLOSING(청산 대기)·OPEN·불명 포지션, 미체결(PENDING)·불명 주문이 있으면 거절.</li>
     * </ul>
     * 거절은 아무것도 지우지 않는다.
     */
    @Transactional
    public void deleteSession(Long sessionId) {
        if (sessionId == null) {
            throw new IllegalArgumentException("세션 ID 가 필요합니다.");
        }
        sessionDeletionGuard.requireNoProtectedPaper(List.of(sessionId));
        // v1.148 W2 의 청산 대기 거절 포함 — 잠근 행·커밋된 포지션 상태로 판정한다(정산 커밋 전이면 CLOSING 을 보고 거절).
        sessionDeletionGuard.lockAndRequireDeletablePaper(List.of(sessionId));
        orderRepo.deleteBySessionId(sessionId);
        positionRepo.deleteBySessionId(sessionId);
        balanceRepo.deleteById(sessionId);
        log.info("모의투자 세션 이력 삭제 완료: id={}", sessionId);
    }

    /**
     * 모의투자 세션 이력 다건 삭제 (삭제 보호 2026-12-01 — 전부 아니면 전무).
     * <ul>
     *   <li>목록이 NULL·비어 있음, 원소 NULL, 없는 ID → IllegalArgumentException, 한 건도 지우지 않음.</li>
     *   <li>중복 ID 는 한 번으로 본다(같은 세션을 두 번 지우지 않음).</li>
     *   <li>보존 범위 522~587 이 하나라도 있거나, 단건 삭제 조건에 걸리는 세션이 하나라도 있으면 전체 거절.</li>
     * </ul>
     * 종전(v1.148 W3)에는 막힌 세션을 건너뛰고 나머지를 지웠다 — 이제는 요청 전체를 거절한다.
     */
    @Transactional
    public void bulkDeleteSessions(List<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            throw new IllegalArgumentException("삭제할 세션 ID 목록이 비어 있습니다.");
        }
        if (ids.stream().anyMatch(java.util.Objects::isNull)) {
            throw new IllegalArgumentException("세션 ID 목록에 NULL 이 있습니다 — 요청 전체를 거절합니다.");
        }
        List<Long> deletableIds = new java.util.ArrayList<>(new java.util.LinkedHashSet<>(ids));
        sessionDeletionGuard.requireNoProtectedPaper(deletableIds);
        sessionDeletionGuard.lockAndRequireDeletablePaper(deletableIds);
        orderRepo.deleteBySessionIdIn(deletableIds);
        positionRepo.deleteBySessionIdIn(deletableIds);
        balanceRepo.deleteAllByIdInBatch(deletableIds);
        log.info("모의투자 세션 이력 다건 삭제 완료: ids={}", deletableIds);
    }
}
