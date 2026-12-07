# Claude §2 — 평가원장차단 12번째 칸 수집·집계 (새 사본)

기준: 후보 709cfd4d `DynamicTradingService` 1371~1375행. 요약 줄 11칸 뒤에 `평가원장차단={}`(attemptBlocked)이 붙는다.
`scan12.py`는 새 사본이다. `scan11.py`(scan11/1)와 `segments_checked_v2.py`는 수정하지 않았다. 운영 호출0.

- 현재 scan11에 12칸 줄을 넣으면 `평가원장차단`이 모르는 칸이 되어 줄 전체가 DEFECT가 된다. 0으로 채우지는 않지만 새 로그를 쓸 수 없다(시험으로 고정).
- 파서는 원천의 제품 SHA로 고른다. 줄 모양으로 11/12칸을 추측하지 않는다. 12칸 원천에서 그 칸이 없으면 TRUNCATED/MISSING이며 0이 아니다.
- `classify`는 원장거절(ledger_blocked)·HOLD·매수 차단 합·BUY 잔여(감시−12칸 합)·결측을 나눈다. 과거 11칸 행은 `NOT_COLLECTED`로 두고 새 칸 0을 채우지 않는다.
- 정상·0·중간 결측·중복·이름 잘림·NULL/INVALID·합계 초과·다른 세션·과거 11칸 보존을 시험 11건으로 확인했다(`test_scan12.txt`, OK). 기존 test_scan11도 OK.
- 경계 메모: 12칸이 모두 있고 끝 값만 빈 줄(`평가원장차단=`)은 scan11 끝 칸 규칙과 같이 INVALID다(0 아님).
- 해석 주의: 평가원장차단에는 DB 정상 상태의 작업자 경합(`../claude-gate-review-20261207`)도 들어간다.
- 남은 일(Codex): 집계기 v2에 scan12/1 경로 연결과 운영 읽기 쪽 파서 SHA 고정.
