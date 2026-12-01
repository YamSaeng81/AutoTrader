# R4 — 원인 집계 결측과 제출 정의

지시: [후속 지시 R4](../../review-claude-overnight-20261202/CLAUDE.md). 반례: [REVIEW §3 R4](../../review-claude-overnight-20261202/REVIEW.md), [summary-repro.json](../../review-claude-overnight-20261202/summary-repro.json).

원본 `cause-summary-20261201/`(cause_summary.py·test_cause.py 13건·12-01 요약)은 **바꾸지 않았다**. 이 폴더의 `cause_summary.py`가 수정 사본이다. 차분은 [runs/cause_summary-original-to-r4.diff](runs/cause_summary-original-to-r4.diff).

## 고친 것

| 경계 | 이전 | 지금 |
|---|---|---|
| FILLED 매도에 `pending`·`sell_applied` 없음 (총괄 반례 1) | `unsettled=0` | `unsettled='미확정'`. `settlement_fields_missing_rows`로 행 수를 따로 낸다 |
| `pending`이 bool이 아님(예: 문자열 `'false'`) | 정산 완료로 셈 | 미확정 |
| 입증된 미정산과 필드 누락이 섞임 | 합쳐서 정수 | `unsettled='미확정'`. `unsettled_proven_rows`(입증분)는 따로 둔다 |
| 포지션 상태 UNKNOWN·None (총괄 반례 2) | `stored_realized_pnl='0'` | `'미확정'` |
| CLOSED인데 `realized_pnl` 없음 | (이전에도 미확정) | 미확정 유지 |
| 포지션 집계 보조 칸 | 없음 | `stored_realized_pnl_confirmed_part`(CLOSED이고 값 있는 행의 부분합), `positions_status_unknown`, `closed_realized_missing`. 불명 행의 값은 부분합에 넣지 않는다 |
| 주문 행 형식(dict·id·side BUY/SELL) | KeyError 또는 셈 | 형식 거절(`ORDER_ROW_SHAPE`). 포지션은 `POSITION_ROW_SHAPE` |
| 주문 기록 수 = "제출" 표시 | `rows`를 제출로 표시 | `rows`(기록)와 `external_submitted`(외부 제출 확인)를 나눈다 |

외부 제출 확인은 상태로만 정한다. 원천에 거래소 주문 ID가 없기 때문이다.

| 분류 | 조건 |
|---|---|
| 확인 | SUBMITTED·PARTIAL_FILLED·FILLED, 또는 체결량이 있는 CANCELLED |
| 의도만(`intent_only_rows`) | PENDING·INTENT_READY·SUBMITTING. 제출로 세지 않는다 |
| 미제출 입증(`not_submitted_proven_rows`) | FAILED이면서 WITHDRAWN_*·RISK_REJECTED·CLIENT_UNAVAILABLE |
| 미확정(`submission_unconfirmed_rows`) | 나머지: UNKNOWN, 체결 없는 취소, EXCHANGE_REJECTED, 목록 밖 상태 |

미확정 행이 하나라도 있으면 `external_submitted='미확정'`이다. 확인된 수는 `external_submitted_confirmed_rows`에 둔다.

요약표 칸 "제출/체결"은 "주문기록/외부제출확인/체결"로 바꿨다.

## 시험 — `python -I test_r4.py` (외부 호출 0)

| 회차 | 원천 | 결과 |
|---|---|---|
| [수정 전](runs/r4-before-original.txt) | `../../cause-summary-20261201`(원본) | 17건 중 실패 8·오류 7. 결함 재현 + 새 칸 없음 |
| [수정 후](runs/r4-after-fixed-copy.txt) | 이 폴더 | **17/17** |

17건의 구성:

- 총괄 반례 2: 입력 그대로
- 정산 필드 6: BUY/SELL별 누락, bool 아님, 입증분과 누락 혼재, 전부 있음, 형식 거절
- 포지션 상태 4: 불명과 부분합 분리, None, CLOSED 값 누락, OPEN은 합에 무관
- 외부 제출 4: INTENT_READY만, 기록≠제출, 미확정 3종, 부분 체결 취소
- 보존 12-01 원천 1건

**보존 12-01 원천 1건**:

- 원천 해시는 그대로이며, 원본 summary의 orders·money·exits·evaluations·approval 기존 칸이 **전부 같은 값**이다.
- 새 칸 값: DYNAMIC94 `external_submitted=2`, `settlement_fields_missing_rows=0`, `positions_status_unknown=0`.
- 재생성 결과: [runs/summary-20261201-r4/](runs/summary-20261201-r4/).
- **기존 실제 수치(−60.96595208 / −63.71595169 등)를 바꿀 근거는 없었다.**

기존 13건(`test_cause.py`)은 원본 그대로 보존했고 이번에 반복 실행하지 않았다.
