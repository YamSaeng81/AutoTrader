package com.cryptoautotrader.api.service;

import java.math.BigDecimal;
import java.util.Set;

/**
 * 등록 시험 누적 매수 원가의 <b>주문 1행 상한</b> 계산 — 순수 함수 (시험 누적 한도 후보, 2026-11-29).
 *
 * <p>한 매수 행이 계좌에서 꺼낼 수 있는 최대 금액(매수대금 + 매수수수료)을 돌려준다. 상태·정산값이 나중에 바뀌어도(부분 체결·정정·취소·
 * UNKNOWN 해소·재기동 뒤 복구) 그 행의 실제 지출이 이 값을 넘지 않도록, <b>무체결이 입증된 행만 0</b>으로 내리고 나머지는
 * {@code max(약정액 × (1 + 수수료 상한율), 반영된 체결대금 + 반영된 수수료)} 로 센다.</p>
 *
 * <ul>
 *   <li>🔴 확인되지 않은 금액을 0 으로 채우지 않는다. NULL 은 "모른다" 이고 상한 쪽으로 센다.</li>
 *   <li>🔴 매도대금은 보지 않는다 — 매도 행은 이 계산에 들어오지 않는다(한도 복원 없음).</li>
 *   <li>🔴 체결이 끝난 FILLED 행도 약정 상한으로 센다. 정산값은 {@code settlement_final} 없이 나중에 정정될 수 있으므로(정산 서비스는 그 표시를
 *       세우지 않는다) 반영값만 믿으면 정정 뒤 초과가 생길 수 있다. 시장가 매수의 실제 지출은 약정액 + 수수료를 넘지 않는다.</li>
 *   <li>값을 판단할 수 없는 행(수량 없음·음수·지정가인데 가격 없음)은 {@link IllegalArgumentException} — 호출자는 승인하지 않는다.</li>
 * </ul>
 */
public final class TrialCostLedger {

    /**
     * 외부 제출이 없었음을 입증하는 {@code FAILED} 근거 — {@link OrderExecutionEngine} 의 상수와 같은 문자열.
     * 철회 3종(의도만 있고 claim 전 철회), 제출 전 위험 거절, 클라이언트 없음, 식별자 조회로 주문 없음을 확인한 거래소 거절.
     */
    static final Set<String> NO_EXECUTION_PROOF = Set.of(
            OrderExecutionEngine.WITHDRAWN_STOPPED,
            OrderExecutionEngine.WITHDRAWN_OWNER_LOST,
            OrderExecutionEngine.WITHDRAWN_DISPATCH_LOST,
            OrderExecutionEngine.RISK_REJECTED,
            OrderExecutionEngine.CLIENT_UNAVAILABLE,
            OrderExecutionEngine.EXCHANGE_REJECTED);

    /** 매수 주문 1행 — DB 원문 그대로. {@code null} 은 모른다는 뜻이다. */
    public record Row(Long id, String state, String orderType, BigDecimal quantity, BigDecimal price,
                      BigDecimal reservedKrw, BigDecimal appliedFunds, BigDecimal appliedFee, Boolean accountingPending,
                      String failureCode, BigDecimal reportedVolume, boolean cancelConfirmed) {
    }

    /** 행 1개의 판정 — 상한(누적 한도에 쓰는 값)과 확정 원가(보고용, 확정이 아니면 {@code null}). */
    public record Cost(BigDecimal bound, BigDecimal confirmed, boolean provenZero) {
    }

    private TrialCostLedger() {
    }

    public static Cost cost(Row r, BigDecimal feeRate) {
        if (feeRate == null || feeRate.signum() < 0) {
            throw new IllegalArgumentException("수수료 상한율이 없다");
        }
        boolean pending = r.accountingPending() == null || r.accountingPending();
        BigDecimal funds = r.appliedFunds();
        BigDecimal fee = r.appliedFee();
        if (negative(funds) || negative(fee) || negative(r.reportedVolume()) || negative(r.reservedKrw())) {
            throw new IllegalArgumentException("음수 금액·수량 (orderId=" + r.id() + ")");
        }
        if (provenZero(r, pending, funds, fee)) {
            return new Cost(BigDecimal.ZERO, BigDecimal.ZERO, true);
        }
        BigDecimal commitment = commitment(r);
        BigDecimal bound = commitment.multiply(BigDecimal.ONE.add(feeRate));
        BigDecimal applied = nz(funds).add(nz(fee));
        if (applied.compareTo(bound) > 0) {
            bound = applied;   // 반영값이 약정 상한을 넘는 이상 행 — 큰 쪽을 센다
        }
        BigDecimal confirmed = ("FILLED".equals(r.state()) && !pending && funds != null && fee != null) ? applied : null;
        return new Cost(bound, confirmed, false);
    }

    /** 무체결 입증 — 이 두 경우만 0 원이다. 그 밖의 모든 상태(진행 중·UNKNOWN·부분 체결·입증 없는 종결·모르는 상태)는 상한으로 센다. */
    private static boolean provenZero(Row r, boolean pending, BigDecimal funds, BigDecimal fee) {
        if (pending || !zeroOrNull(funds) || !zeroOrNull(fee)) {
            return false;
        }
        if ("FAILED".equals(r.state())) {
            return r.failureCode() != null && NO_EXECUTION_PROOF.contains(r.failureCode()) && zeroOrNull(r.reportedVolume());
        }
        if ("CANCELLED".equals(r.state())) {
            // 취소 확인 + 거래소 보고 체결량이 명시적으로 0 — NULL(보고 없음)은 입증이 아니다.
            return r.cancelConfirmed() && r.reportedVolume() != null && r.reportedVolume().signum() == 0;
        }
        return false;
    }

    /** 약정액 — 시장가 매수는 요청 KRW(수량 칸)와 예약액 중 큰 값, 그 밖은 가격 × 수량. */
    private static BigDecimal commitment(Row r) {
        BigDecimal q = r.quantity();
        if (q == null || q.signum() <= 0) {
            throw new IllegalArgumentException("매수 약정액을 알 수 없다 — 수량 없음/0 이하 (orderId=" + r.id() + ")");
        }
        BigDecimal c;
        if ("MARKET".equalsIgnoreCase(r.orderType())) {
            c = q;
        } else {
            if (r.price() == null || r.price().signum() <= 0) {
                throw new IllegalArgumentException("지정가 매수인데 가격이 없다 (orderId=" + r.id() + ")");
            }
            c = r.price().multiply(q);
        }
        if (r.reservedKrw() != null && r.reservedKrw().compareTo(c) > 0) {
            c = r.reservedKrw();
        }
        return c;
    }

    private static boolean zeroOrNull(BigDecimal v) {
        return v == null || v.signum() == 0;
    }

    private static boolean negative(BigDecimal v) {
        return v != null && v.signum() < 0;
    }

    private static BigDecimal nz(BigDecimal v) {
        return v != null ? v : BigDecimal.ZERO;
    }
}
