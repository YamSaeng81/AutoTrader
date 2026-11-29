package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.TrialCostCapView;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.List;

/**
 * 등록 시험 누적 한도 <b>읽기 전용</b> 조회 (읽기 API 1단계, 2026-11-29).
 *
 * <ul>
 *   <li>🔴 승인 판정 {@code TrialCostCap.check} 를 부르지 않는다 — 같은 설정·회원 판정·BUY 행 질의·{@link TrialCostLedger#cost}
 *       ({@code TrialCostCap.snapshot}) 를 쓴다. 계좌 잠금을 잡지 않으며 예약 경로의 잠금 안 검사 위치·순서는 그대로다.</li>
 *   <li>🔴 <b>한 읽기 스냅숏</b>: 새 트랜잭션(REQUIRES_NEW)·REPEATABLE READ·읽기 전용. PG 에서 첫 문장의 스냅숏을 끝까지 쓰므로
 *       회원 판정과 행 합계가 다른 시점 값으로 섞이지 않는다. 호출자의 트랜잭션에 합류하지 않는다(합류하면 격리 수준이 무시된다).</li>
 *   <li>🔴 조회 실패는 예외 그대로 — 컨트롤러가 오류 응답으로 바꾼다. 0·PASS 로 바꾸지 않는다.</li>
 *   <li>상태 없는 조회다. 마지막 승인 판정을 메모리에 새로 추적하지 않는다({@code lastDecision=null}).</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
public class TrialCostCapReadService {

    private final TrialCostCap trialCostCap;

    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ, propagation = Propagation.REQUIRES_NEW)
    public TrialCostCapView read() {
        Instant asOf = Instant.now();
        TrialCostCap.Snapshot s = trialCostCap.snapshot();
        return toView(asOf, s);
    }

    static TrialCostCapView toView(Instant asOf, TrialCostCap.Snapshot s) {
        TrialCostCap.Config c = s.config();
        if (!c.enabled()) {
            return new TrialCostCapView(asOf, false, null, null, null, null, null, null, null, null, null, null, null, null,
                    null, TrialCostCapView.NOT_COLLECTED, TrialCostCapView.SNAPSHOT);
        }
        if (c.problem() != null) {
            return new TrialCostCapView(asOf, true, TrialCostCap.INVALID, c.problem(), null, null, null, null, null, null, null,
                    TrialCostCap.INVALID, null, null, null, TrialCostCapView.NOT_COLLECTED, TrialCostCapView.SNAPSHOT);
        }
        List<TrialCostCapView.Member> members = s.members().stream()
                .map(m -> new TrialCostCapView.Member(m.kind(), m.id(), m.valid(), m.problems()))
                .toList();
        boolean memberInvalid = members.stream().anyMatch(m -> !m.memberValid());
        TrialCostCap.Usage u = s.usage();
        String rowProblem = u.rowProblem() != null ? TrialCostCap.ROW_INVALID : null;
        TrialCostCapView.Usage usage = null;
        if (rowProblem == null) {
            usage = new TrialCostCapView.Usage(true, u.bound(), u.confirmed(), u.bound().subtract(c.priorKrw()),
                    u.rows(), u.confirmedRows(), u.unconfirmed(), u.provenZero(),
                    c.capKrw().subtract(u.bound()), u.bound().compareTo(c.capKrw()) > 0);
        }
        String blocking = memberInvalid ? TrialCostCap.MEMBER_INVALID : rowProblem;
        return new TrialCostCapView(asOf, true, null, null, c.trialId(), c.capKrw(), c.priorKrw(), c.epoch(), c.feeRate(),
                c.rejectNonMembers() ? "REJECT" : "ALLOW", members, blocking, usage, rowProblem,
                null, TrialCostCapView.NOT_COLLECTED, TrialCostCapView.SNAPSHOT);
    }
}
