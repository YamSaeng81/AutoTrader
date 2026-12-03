# 12-03 Claude 제출 — 집계 r6 필수 구역 결측 처리 (운영 0, 검토 대기)

지시: [review-cause-r5 CLAUDE_NEXT](../review-cause-r5-20261203/CLAUDE_NEXT.md) F1. r5 원문(`claude-cause-r5-20261203`)·sealed 원천·`review-cause-r5` 산출은 바꾸지 않았다. Java 회귀·빌드·운영 조회 0.

| 항목 | 결과 | 근거 |
|---|---|---|
| 반례3 고정 | counts.decisions 누락 / details.after_user_grant=null / counts.new_orders 누락이 **더 이상 0이 아니다**. 각각 `미수집(구역 사유)`, 차감은 미확정, 주문 단계·정산은 미수집 | `test_segments_r6.py` ProbeCounterexamples(실제 sealed 원천을 메모리에서 같은 방식으로 변형) |
| 필수 구역 경계 | 4구역 × 누락·null·배열 아님(dict·문자열·숫자)·행 비객체 / 행 필드 누락·형식 오류(bool ID, 음수·실수·문자열 건수, 빈 종류, 시간대 없는 시각, 숫자 시각) / first_at>last_at / 중복 집계키 → 모두 미수집 | SectionBoundary |
| 정상 빈 배열 | `[]`만 확정 0(주문0 → 정산 '해당 없음') | NormalEmptyIsZero |
| 부분 결과 | 결측 구역에 기대는 칸만 미확정: 인수 전 차감, 차단 행 수 대조, 로그 대 DB(DB 쪽 결측이면 '일치/불일치' 판정 안 함), 임대·한도 차단 판정. 다른 정상 구역은 그대로 | PartialImpact |
| 범위 끝 시각 | counts.snapshot_at·details.at 누락·해석 불가 → `REQUIRED_TIME_INVALID` 명시 실패 | PartialImpact |
| 보고서 | 미수집 구역을 표에 그대로 쓰고 0으로 그리지 않음, 결측 목록 한 줄 추가 | test_markdown_shows_uncollected_not_zero |
| 완전 원천 불변 | r5 원천 → r5 `out` json/md **바이트 동일**, 확장 원천 → `review-cause-r5/extended-output` **바이트 동일**. 정상 원천에서는 새 칸을 더하지 않는다 | CompleteSourceParity |

시험: r6 신규 **16/16** [로그](runs/test_segments_r6.log), r5 시험을 r6 사본에서 **32/32**(R4 바이트 대조 포함) [로그](runs/test_segments_r5-on-r6.log). 코드 차분 [segments.py r5→r6](runs/segments.py.r5-to-r6.diff). `cause_summary.py`·원천 목록·r5 시험 파일은 r5와 바이트 동일하다.

## 한계

- 검증 범위는 `decide`가 쓰는 네 구역과 두 범위 끝 시각이다. counts.blocks·strategy_usage는 집계에 쓰지 않아 검사하지 않는다. 스캔 로그 지표의 `metrics.get(...) or 0`(scan_read)은 이번 범위 밖이며 그대로다.
- 원천 해시 일치는 여전히 내용 완전성을 대신하지 않는다. 이 검증은 형식과 중복만 보며, 서버가 행을 빠뜨린 경우는 잡지 못한다.

## 경보 시간 표현(후속 요약용 인용)

[REVIEW §보존 로그](../review-cause-r5-20261203/REVIEW.md)의 보완을 따른다. 'WARN 탐지 예상 3~4분'은 3분 미점검 임계 + 60초 주기를 가정한 **탐지 예상 범위이며 보장 상한이 아니다**. 휴대폰 알림은 별개다. DYNAMIC은 조회 실패·구독 누락이면 그 탐지 회차에 보내지만, 낡은 시세가 계속 반환되는 등 **조회 실패가 아닌 미점검 지속은 연속 5회 조건**까지 늦어질 수 있다. 이전 문서는 당시 원문으로 둔다.

## 다음

감시 전환 설계는 [transition-design](../transition-design-20261203/DESIGN.md)에 따로 제출했다(구현 0).
