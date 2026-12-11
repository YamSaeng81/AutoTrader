package com.cryptoautotrader.api.dto;

import com.fasterxml.jackson.annotation.JsonInclude;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;

/**
 * 등록 시험 누적 매수 원가 한도 조회 응답 — {@code GET /api/v1/trading/trial-cost-cap} (읽기 API 1단계, 2026-11-29).
 *
 * <h3>필드 정의 (고정)</h3>
 * <ul>
 *   <li>{@code enabled=false} — 설정 전부 비어 있음(기존 동작). 나머지 값은 모두 {@code null}.</li>
 *   <li>{@code configProblem} — 설정 무효({@code TRIAL_COST_CAP_INVALID}). 이때 회원·사용량은 {@code null} 이며 모든 실자금 매수가 거절된다.</li>
 *   <li>{@code blockingProblem} — 지금 상태로 <b>회원 매수 승인 전에</b> 거절되는 사유 코드({@code check} 의 판정 순서: 설정 무효 → 회원 무효 →
 *       행 판정 불가). 없으면 {@code null}. {@code null} 이 "다음 매수 통과"를 뜻하지는 않는다 — 금액 판정({@code REACHED})은 새 매수액에 달렸다.</li>
 *   <li>{@code usage.boundKrw} = 선행 원가 + Σ 회원 BUY 행 상한, {@code usage.confirmedKrw} = 선행 원가 + 확정 원가가 있는 행의 합.
 *       <b>둘 다 {@code priorKrw} 를 포함한다</b>({@code includesPriorKrw=true}). {@code memberRowsBoundKrw} = 앱 DB 회원 행 상한만.</li>
 *   <li>{@code usage.remainingBoundKrw} = {@code capKrw − boundKrw}. 음수면 그대로(잘라내지 않음), {@code exceeded=true}.
 *       새 매수는 {@code 매수액 × (1 + feeRate) ≤ remainingBoundKrw} 일 때만 승인된다. 매도대금은 더하지 않는다.</li>
 *   <li>판정 불가 행이 있으면 {@code usage=null}, {@code rowProblem=TRIAL_COST_CAP_ROW_INVALID}(행 ID·금액은 싣지 않는다 — 서버 로그 참조).</li>
 *   <li>{@code lastDecision} — 승인 판정 기록 원천이 서버 로그뿐이라 이 API 는 수집하지 않는다: 항상 {@code null},
 *       {@code lastDecisionSource=NOT_COLLECTED}.</li>
 *   <li>{@code asOf} 는 서버 조회 시각. 회원 판정과 행 합계는 한 읽기 스냅숏(REPEATABLE READ)에서 계산한다({@code snapshot}).</li>
 * </ul>
 *
 * <p>싣지 않는 것: 행 원문·주문 ID·회원별 금액·계좌 잔고·다른 세션 원문·인증값·환경 비밀.</p>
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record TrialCostCapView(
        Instant asOf,
        boolean enabled,
        String configProblem,
        String configProblemDetail,
        String trialId,
        BigDecimal capKrw,
        BigDecimal priorKrw,
        Instant epoch,
        BigDecimal feeRate,
        String nonMembers,
        List<Member> members,
        String blockingProblem,
        Usage usage,
        String rowProblem,
        Object lastDecision,
        String lastDecisionSource,
        String snapshot) {

    public static final String NOT_COLLECTED = "NOT_COLLECTED";
    public static final String SNAPSHOT = "REPEATABLE_READ";

    public record Member(String kind, Long id, boolean memberValid, List<String> problems) {
    }

    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record Usage(boolean includesPriorKrw, BigDecimal boundKrw, BigDecimal confirmedKrw, BigDecimal memberRowsBoundKrw,
                        int rows, int confirmedRows, int unconfirmedRows, int provenZeroRows,
                        BigDecimal remainingBoundKrw, boolean exceeded) {
    }
}
