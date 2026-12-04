# 12-04 Claude 제출 — 집계 r7 스캔 지표 결측 처리 (운영 0, 검토 대기)

지시: [review-transition-r9 CLAUDE_NEXT §1](../review-transition-r9-20261204/CLAUDE_NEXT.md). r6 원문·체크섬(`claude-cause-r6-20261203`, 재대조 일치)·sealed 원천·기존 출력은 바꾸지 않았다. 새 조회·Java·회귀·빌드 0.

## 찾은 결측→0 변환 (r6)

| 위치 | r6 동작 | r7 |
|---|---|---|
| `decide` 인수 뒤 로그 대 DB | `metrics.get('HOLD') or 0` 합 → 누락·null 회차를 0으로 더해 **'일치'** 판정(반례: DB HOLD 8, 회차 7+1+누락 → 8 '일치') | 정상 정수만 더한다. 결측 회차가 있으면 `미확정(부분합 N, 결측 k회차)`, 판정은 `미확정(... 판정 안 함)` |
| 같은 | 문자열 값은 TypeError, `True`는 1로 합산 | 정수·0 이상·bool 아님만 정상 |
| 같은 | 같은 시각 회차 두 번 셈, 로그 창이 범위 일부만 덮어도 대조 | 중복·창 부분·시각 불명 행·구역 결측이면 그 쪽 합 미확정 |
| `scans_span` 평가 회차 | `HOLD+SELL+EMA200차단` 에 `or 0` → 평가 지표 누락 회차를 '평가 없음'으로 셈 | 정상 평가 칸 중 양수가 있으면 평가, 셋 다 정상 0이면 없음, 그 밖은 `미확정(확인 N, 판정 불가 k회차)` |
| `scans_span` 지표 합 | 정수 아닌 값은 조용히 빠짐 | 그 칸만 `미확정(부분합 …)`, 다른 칸 정수 유지 |
| `from_scan_read` | 행 비객체 → AttributeError, 시각 불명·`metrics` 없음 행은 조용히 빠져 회차 수 감소 | 시각 불명 행 → 겹치는 구간 회차 수·지표·평가 미확정. `metrics` 결함 → 회차는 세고 모든 칸 결측 |
| `dyn94_scans` 구역 | 누락·null·배열 아님 → `or []` → 로그 창이 덮은 구간을 **회차 0**으로 표시 | `미수집(<원천> dyn94_scans MISSING/NULL/NOT_LIST:…)`. 빈 배열만 회차 0 |

필수 회차 칸 5개(`HOLD`·`SELL`·`EMA200차단`·`캔들부족`·`캔들미갱신`)는 제품 로그 줄(`DynamicTradingService` '스캔 완료', 11칸)에 항상 찍히고 [read.py](../input-sl-review-20261203/read.py) 정규식이 잡는 칸이다. 결함이 있을 때만 `scan_defects` 칸을 더하고 보고서에 `스캔 지표 결측(0 으로 바꾸지 않음…)` 한 줄을 쓴다. 코드 차분: [segments.py r6→r7](runs/segments.py.r6-to-r7.diff). 나머지 r6 파일 9개는 바이트 동일.

## 시험

| 묶음 | 결과 | 로그 |
|---|---|---|
| r7 신규 반례·경계(합성 + 실제 sealed 원천 메모리 변형) | 수정 전 r6 코드: 정상 6 통과·반례 18 실패/오류(잘못된 '일치'·회차 0·중복 합·크래시 보존) → r7 **24/24** | [r6 전](runs/test_segments_r7-on-r6-before.log) · [r7](runs/test_segments_r7-on-r7.log) |
| 완전 원천 불변 | r5 원천 → r5 `out` json/md, 확장 원천 → review-cause-r5 `extended-output` **바이트 동일** | 위 r7 로그 CompleteSourceParity |
| r6 시험 on r7 | 16/16 | [로그](runs/test_segments_r6-on-r7.log) |
| r4·r3 시험 on r7 | 19/19, 22/22 | [segments](runs/test_segments-on-r7.log) · [cause](runs/test_cause-on-r7.log) |
| r5 시험 on r7 | **31/32 — 1건 의도된 변경**: r5 `Scans` 합성 문서가 `EMA200차단` 칸을 빼 두어 r7은 HOLD0·SELL0 회차를 '판정 불가'로 둔다(r6은 0으로 보고 '평가 없음'). 같은 문서에 `EMA200차단:0`을 넣은 경우는 r7 시험 `test_complete_unchanged` 에서 기존 값(회차 3·평가 2) 그대로. r5 시험 파일은 바꾸지 않았다 | [로그](runs/test_segments_r5-on-r7.log) |

## 미확인·한계

- **read.py가 제품 로그 11칸 중 6칸을 잡지 않는다**: `RANGE차단`·`블랙스완차단`·`BTC급락차단`·`손실쿨다운차단`·`동일코인차단`·`WF미검증차단`(정규식의 `블랙스완`·`BTC게이트`·`레짐`·`BUY`는 실제 줄 이름과 맞지 않음). 기존 원천에서 이 6칸은 0이 아니라 **미수집**이다. 지시대로 완전 원천 출력을 바꾸지 않으려고 r7은 이 6칸을 필수로 두지 않았고 출력 문구도 바꾸지 않았다. 실제 69회차는 잡힌 5칸 합 = 대상 수였지만(관측), 이것으로 6칸이 0이었다고 채우지 않는다. 다음 회수부터 정규식에 6칸을 넣을지는 총괄 결정.
- 원천 해시 일치는 내용 완전성을 대신하지 않는다. 서버 로그 자체가 회차를 빠뜨린 경우는 잡지 못한다.
- 수익성·전략 무신호로 결측을 해석하지 않았다.
