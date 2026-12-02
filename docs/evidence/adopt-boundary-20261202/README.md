# adopt 경계 보완(F1·F2·F3) — 제출

12-02 Claude 로컬 개발 제출. 지시: [review-adopt-ui-20261202/CLAUDE.md](../review-adopt-ui-20261202/CLAUDE.md), 판정 원문: [REVIEW.md](../review-adopt-ui-20261202/REVIEW.md).
**운영 읽기·설정/핀 변경·재기동·임대 부여·세션 제어·주문은 하지 않았다.** 제품 48f44109 불변, backend Java 변경 0. 기존 adopt-r1·UI d73ea7e1·총괄 반례 파일은 바꾸지 않고 새 사본/후속 커밋으로 냈다. 체크섬은 [SHA256SUMS](SHA256SUMS).

| 후보 | 위치 | 값 |
|---|---|---|
| 감시 실행 원문 | [adopt-r2/](adopt-r2/) (adopt-r1 사본) | 바뀐 원문 `cont_monitor.py` d0dd2420…, `cont_runner.py` 73efd273…; 나머지 7개 실행 원문 바이트 동일 |
| 정책 manifest | [adopt-r2/policy-manifest.json](adopt-r2/policy-manifest.json) | **새 review-pin `3b5977e6103e365dfb2633aeb6e140f8dce098d74aabd6bf1a9cb011e23dbb69`** (adopt-r1 `2ecca985…` 대체) |
| UI | 브랜치 `candidate/ui-supervision-lease-48f44109` | **`43e13c76`** (부모 d73ea7e1 → 48f44109) |
| 빈 인수 템플릿 | [adopt-r2/templates/](adopt-r2/templates/) | run-config 템플릿의 핀만 새 값. 그대로는 `*_PLACEHOLDER_UNFILLED` 거절([확인](runs/template-rejection-check.txt)) |

차분: [cont_monitor](runs/cont_monitor.py.diff) · [cont_runner](runs/cont_runner.py.diff) · [test_adopt](runs/test_adopt.py.diff) · [manifest](runs/policy-manifest.json.diff) · [템플릿](runs/run-config.adopt.TEMPLATE.json.diff) · [UI](runs/ui-d73ea7e1..43e13c76.diff)

## 1. 총괄 반례 — 원문 그대로 고정

[repro/repro_adopt.py](repro/repro_adopt.py)·[repro/repro_ui.cjs](repro/repro_ui.cjs)는 총괄 원문 사본이다. 대상 경로·출력 파일명만 환경 변수로 받게 바꿨고 반례 입력과 단언은 그대로다(UI는 정상 경로 대조군 7건·단조 경과 3건을 덧붙였다).

| 반례 | 수정 전 | 수정 후 |
|---|---|---|
| 보조 감시: 시작 변경 + 주감시 오래됨 | adopt-r1 정지 POST 1 | 정지 0, `WATCHDOG_ADOPTED_START_CHANGED` 보류 |
| 시작 변경 + 같은 읽기 CAP stale | adopt-r1 정지 POST 1 | 정지 0, `ADOPTED_START_CHANGED` 보류 |
| 임대 GET targets=[] | adopt-r1 수용(17조건 전부 true) | 거절 |
| 실제 `cont_monitor.py` 가 러너 부모 | adopt-r1 `[]` | `[100]` |
| UI 비활성 안 유효 대상 / 중복 상충 / 시계 후퇴 | d73ea7e1 `disabled`/`valid`/`valid` | 형식 실패 미확인 / 형식 실패 미확인 / `unknown` |

원문: [수정 전 Python 4/4 실패](runs/repro-adopt-before-adopt-r1.log)·[결과](repro/adopt-counterexamples-before-adopt-r1.json), [수정 후 4/4 통과](runs/repro-adopt-after-adopt-r2.log)·[결과](repro/adopt-counterexamples-after-adopt-r2.json), [UI 수정 전](repro/ui-counterexamples-before-d73ea7e1.json)·[수정 후](repro/ui-counterexamples-after-working.json). UI 정상 대조군(유효·차단·비활성·설정 무효·비회원·PAPER·LIVE203 비회원)은 전후 같다.

## 2. 변경 내용

**F1 실행 식별 공통화(cont_monitor).** adopt는 arm 때 `ctx.adopted_execution = {kind DYNAMIC, id 94, started_epoch}`를 고정한다.
- 정지 직전 공통 확인 `current_execution_problem`: DB를 새로 읽어 비교한다. 다르면 `ADOPTED_START_CHANGED`, 읽기 실패·형식 불명·고정값 없음이면 `ADOPTED_EXECUTION_UNCONFIRMED`. 적용 지점은 자동 정지/비상 정지(`conclude`→`hold_reason_before_stop`), 감시기 예외 fallback(`run_armed`), 보조 감시 정지(`watchdog`)다. 결과는 무임대 보류이며 정지·청산 POST는 0이다.
- 반복 사유 우선순위: 스냅숏에서 실행 변경·확인 불가가 보이면 대조 불일치·CLOCK_MOVED·CAP_READ_STALE 등보다 먼저 택한다. 명시 중단(CANCEL)만 기존 명시 정책대로 정지한다.
- start/takeover는 바꾸지 않았다(고정 실행이 없으면 확인을 건너뜀).

**F2 프로세스 확인(cont_runner).** 조상 전체 제외를 없앴다. 러너 자신과 조상 중 검증된 쉘 래퍼(`sh|bash|dash -c`, 명령의 제어 표지가 `cont_runner.py` 하나)만 뺀다. cmdline 읽기에서 사라진 PID(`FileNotFoundError`·`ProcessLookupError`)만 정상 부재로 보고, 권한 오류 등 다른 `OSError`는 `PROC_CMDLINE_UNREADABLE` 거절이다. 실제 서버 `/proc` 읽기·프로세스 실행은 하지 않았다(가짜 /proc만 사용).

**F3 임대 GET(cont_runner·시험 대역).** `lease_view_checks`는 48f44109 `view()` 키 8개·행 키 7개와 형을 확인한다. 정책 값(활성·유효 설정·configProblem null·holder `pair94-cont`·ttlMax 90·유예 900)이 맞아야 하고, 대상 이름 중복이 없고 DYNAMIC:94 행이 정확히 하나여야 한다. 무효 행은 remainingMillis 0이어야 한다. 이를 모두 만족해야 새 조건 `lease_view_contract`가 참이다. `no_valid_lease_held`는 이 계약이 참이고 모든 행이 valid=false일 때만 참이다. 시험 대역 `AdoptLease`는 실제 GET 형태(회원 3행, 무효 행 remainingMillis 0, 비활성 시 targets []·holder/유예 null)로 바꿨다.

**F3 UI(43e13c76).** `isLeaseView`가 서버 정의와 모순인 응답을 형식 실패로 돌린다. 대상은 비활성/무효인데 대상 행·holder·유예가 있는 응답, 대상 중복, 유효 설정의 holder·productBootId·유예·회원 결측, 유효 설정에 configProblem이 있는 응답이다. 화면은 이를 '조회 실패 — 현재 미확인'으로 보인다. `leaseVerdict(…, monoElapsed)`는 벽시계 경과가 음수이거나 단조 경과와 2초 넘게 다르면 '브라우저 시계 후퇴·불연속 — 현재 미확인'으로 보인다. 유효 기간 판정에는 둘 중 큰 경과를 쓴다. 상태 줄은 응답마다 `performance.now()` 기준점을 잡는다(1초 틱). GET만 쓰며 쓰기는 0이다. PAPER·비회원·무효 설정 전 REAL 차단 계약은 유지된다.

## 3. 시험(합성, 외부 호출 0)

| 시험 | 결과 |
|---|---|
| [test_adopt](runs/final-test_adopt.log) | **70/70**(기존 40 + 새 30: F1 9·F3 15·F2 6) |
| 영향받는 기존: [existing_refuse](runs/final-test_existing_refuse.log) 5 · [admission](runs/final-test_admission.log) 25 · [cont](runs/final-test_cont.log) 34 · [lease_keeper](runs/final-test_lease_keeper.log) 13 · [r1_quiescent](runs/final-test_r1_quiescent.log) 7 · [start_pregrant](runs/final-test_start_pregrant.log) 3 | 전부 통과 |
| [변이 점검](runs/mutation-check.txt)([스크립트](runs/mutate.py)) | 새 보호 10개를 하나씩 제거한 사본 모두 시험이 잡음 |
| UI e2e [session-lease](runs/ui-e2e-session-lease.log)(Next dev + MSW, [요청 기록](runs/ui-e2e/requests.jsonl)) | **19/19**(기존 15 + 새 4). 새 4건은 d73ea7e1 판정 파일로 되돌리면 [4/4 실패](runs/ui-e2e-new-cases-on-d73ea7e1-FAILED-EXPECTED.log) |
| UI tsc --noEmit · eslint(변경 4파일) | 오류 0 |

F1 정상 운용 대조군(같은 실행이면 기존대로 정지 1회): 보조 감시 heartbeat 상실, CAP 읽기 공백, 감시기 예외 fallback. 기존 명시 중단·확정 외부 활동·감시 상실 정지 시험도 그대로 통과한다. 거절·보류 경우는 모두 시작·정지·비상정지 0을 단언한다.

**실패 원문/시험기 수정.** adopt-r2 첫 전체 실행에서 `test_unknown_order_state` 1건이 `'ORDER_UNKNOWN_BEFORE_ARM' not found in 'ADOPT_NOT_ADMITTED:ORDER_UNKNOWN'`로 실패했고 단독 재실행은 통과했다. 원문 로그는 저장하지 않았고 위 출력 줄만 남아 있다. 원인은 adopt-r1부터 있던 시험기 경합이다. `race()`는 phase.json이 생긴 뒤의 읽기만 셌는데, 러너가 감시기 스레드를 띄운 뒤 phase.json을 쓰기 전에 감시기 첫 읽기가 일어나면 주입이 arm 뒤로 밀린다. 러너는 `base.read`를 부르지 않으므로(사전 확인은 `sql_query` 직접 호출) phase 조건을 빼 결정적으로 고쳤다. 제품 세션·주문 값은 바꾸지 않았다.

PG·전체 회귀·jar는 backend Java 변경이 없어 하지 않았다. UI 최종 build는 수용 뒤 Codex가 1회 진행한다.

## 4. 운영 의존성과 남은 한계

- 새 manifest라 운영 `SUPERVISION_LEASE_REVIEW_PIN`은 `3b5977e6…`로 바뀌어야 한다. 이는 backend 재생성과 새 boot 인수를 동반한다. 반영 순서는 adopt-r1 [ADOPT_RESULT §4](../dynamic94-manual-restart-20261202/ADOPT_RESULT.md)와 같고, UI 43e13c76 배포와 묶이면 그 배포 뒤 값으로 한 번만 한다. 총괄 판정·사용자 실행 전에는 적용하지 않는다.
- 동작 변경(의도): adopt에서 **부여 뒤에도** 감시기 예외·보조 감시 발동 시 DB를 읽을 수 없으면 기존 fallback 정지 대신 무임대 보류한다. 갱신이 멈추므로 제품은 #94 신규 매수를 막고, 매도·보호 청산은 그대로 허용된다.
- 정지 직전 확인과 실제 POST 사이(바이트 고정 `pair_monitor.finish/stop_once`), 그리고 정지 확인 대기 뒤 비상 정지 사이에는 재확인이 없다. 그 수십 초 안의 사용자 재시작은 잡지 못한다.
- 감시기 keeper의 GET 확인(`lease_keeper`, 바이트 불변)은 활성·boot만 본다. F3 형식 검증은 러너의 부여 전 조건에 둔다.
- 제어 프로세스 판별은 이름 기준이다. 표지가 있는 다른 형태의 조상(예: sudo 래퍼)은 거절 쪽으로 처리된다.
- UI의 단조 기준점은 응답을 처음 본 틱(≤1초)에 잡는다. 새 응답 직후 한 틱은 벽시계만 쓰지만 음수 검사는 적용된다.
- 404 조사(현행 A 유지)·모의 이력 1280 넘침은 이번 범위 밖이며 손대지 않았다.
