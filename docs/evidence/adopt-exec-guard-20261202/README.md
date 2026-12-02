# adopt-r3 — 정지 확인 대기 뒤 새 실행 보호(각 자동 제어 POST 직전 실행 확인) — 제출

12-02 15시 Claude 로컬 개발 제출. 지시: [review-adopt-r2-20261202/CLAUDE.md](../review-adopt-r2-20261202/CLAUDE.md), 판정 원문: [REVIEW.md](../review-adopt-r2-20261202/REVIEW.md).
**서버 읽기·설정/핀 변경·재기동·임대 부여·세션 시작/정지·주문은 하지 않았다.** 외부 호출 0, 모든 시험은 합성 IO만 썼다. 제품 48f44109 불변, backend Java·UI 변경 0.
과거 adopt-r1·[adopt-r2](../adopt-boundary-20261202/)·총괄 반례·체크섬은 바꾸지 않았다. 이번 결과는 새 사본 [adopt-r3/](adopt-r3/)에 있다. 체크섬은 [SHA256SUMS](SHA256SUMS)에 있다.

## 0. 최종 핀

| 항목 | 값 |
|---|---|
| 감시 실행 원문 | [adopt-r3/](adopt-r3/) (adopt-r2 사본). **바뀐 실행 원문 2개:** `pair_monitor.py` `46069d38b51b79ae5493e99862c3d148df866af9b2ac8625af878dfcb860b9a4`, `cont_monitor.py` `c811adf6cc7b71bab5ff832dfb3a4619b52b024b33c42ad992535e8a69f1a996`. 나머지 7개 실행 원문은 adopt-r2와 바이트가 같다(`cont_runner` 73efd273… 등) |
| 정책 manifest | [adopt-r3/policy-manifest.json](adopt-r3/policy-manifest.json). **새 review-pin `d57aa6b1cd0173cc6247546091f9e99139ef107d0a4422935dbce9e5f6e520b7`**(adopt-r2 `3b5977e6…`를 대체) |
| 빈 인수 템플릿 | [adopt-r3/templates/](adopt-r3/templates/). run-config 템플릿은 핀 한 줄만 바뀌었고 등록 템플릿은 그대로다. 둘 다 `*_PLACEHOLDER_UNFILLED`로 거절된다. 템플릿 핀은 manifest 해시와 같다([확인](runs/template-rejection-check.txt)). 실제 `check_manifest`는 새 핀으로 통과하고, 옛 핀은 `REVIEW_PIN_NOT_MANIFEST_HASH`로 거절한다([확인](runs/manifest-check.txt)) |
| UI | 변경 없음. 43e13c76은 총괄 최종 빌드 rc0으로 이미 수용됐다 |

**`pair_monitor.py`가 바뀌었다.** 지금까지 이 파일은 r2 검토본(f08ce224…)과 바이트가 같았지만, 이번 지시 3에 따라 제어 경계를 최소 범위로 수정했다. 차분은 아래와 같다.
[pair_monitor](runs/pair_monitor.py.diff) · [cont_monitor](runs/cont_monitor.py.diff) · [test_adopt](runs/test_adopt.py.diff) · [manifest](runs/policy-manifest.json.diff) · [템플릿](runs/run-config.adopt.TEMPLATE.json.diff)

## 1. 총괄 재현 — 수정 전 실패 고정

총괄 원문은 [repro/check_reviewer_original.py](repro/check_reviewer_original.py)에 바이트 그대로 보존했다. [repro/check_r3.py](repro/check_r3.py)는 그 사본이며 원문과 다른 점은 세 가지다.
- 대상 폴더를 `ADOPT_SRC`, 출력 이름을 `OUT_NAME`으로 받는다.
- 수정본이 내는 보류 예외 `cm.Hold`도 원문의 `Abort` 자리에서 잡는다.
- 결과 행에 보류 사유를 덧붙인다.

POST 목록 단언(`[STOP]`뿐이어야 함)과 입력은 원문과 같다.

| 회차 | 대상 | 결과 | 실제 POST(started_epoch) |
|---|---|---|---|
| [수정 전](runs/repro-before-r3-unmodified.log) | adopt-r3 복사 직후(=adopt-r2 바이트) | **FAIL**, rc=1 | `stop`(1796182967.594155) → **`emergency-stop`(1796183567.594155, 새 실행)**. [반환값](repro/escalation-before-adopt-r3-unmodified.json) |
| [수정 후](runs/repro-after-adopt-r3.log) | adopt-r3 | **OK**, rc=0 | `stop`(1796182967.594155)만 보냈다. 비상 정지 0. 보류 `ADOPTED_START_CHANGED_BEFORE_EMERGENCY_STOP:WATCHDOG_LOST`, 차단 표지 있음. [반환값](repro/escalation-after-adopt-r3.json) |

수정 전 회차는 총괄의 [escalation-result.json](../review-adopt-r2-20261202/escalation-result.json)과 같은 POST·epoch를 냈다. 두 회차 모두 실행 전에 adopt-r2 제출 체크섬 57/57이 일치했다.

## 2. 변경 내용

**pair_monitor(제어 경계 한 곳).**
- `stop_once(…, guard=None)`는 stop POST 직전과 emergency-stop POST 직전에 각각 `check_guard(guard, 'STOP'|'EMERGENCY_STOP')`를 부른다. emergency-stop 직전 확인은 정지 확인 대기(최대 60초) 뒤에 이뤄진다.
- guard가 사유를 돌려주면 그 POST와 표지(`sent-*`)를 만들기 전에 `ControlHold`가 난다. guard 자체가 예외를 내도 `GUARD_FAILED_*` 보류로 처리한다.
- `finish(…, guard=None)`와 `fallback(…, guard=None)`은 guard를 그대로 전달한다. `fallback`의 catch-all은 `ControlHold`를 삼키지 않고 다시 올린다.
- guard 기본값은 None이다. 이 파일 자체의 main·watchdog을 포함해 guard를 넘기지 않는 호출은 r2와 동작이 같다. 이는 단위 시험으로 확인했다.
- 프로세스 전역 monkeypatch는 쓰지 않았다. 기존 stop API에 없는 필드도 보내지 않는다.

**cont_monitor(명시적 전달).** `execution_guard(ctx)`는 adopt일 때만 `current_execution_problem(ctx)`를 돌려준다. 이 함수는 DB를 새로 읽어 kind·ID·started_epoch를 비교한다. start/takeover에는 None을 돌려준다. 이 guard를 세 경로에 넘긴다.
- 주감시: `conclude → finish → base.finish → stop_once`. 명시 중단(`OPERATOR_CANCEL`)에는 guard를 넘기지 않아 기존 정책을 유지한다. `ControlHold`는 `hold()`로 기록한 뒤 `Hold`로 바꿔 올린다. `run_armed`는 `except Hold: raise`로 처리하므로 fallback이나 비상 정지로 이어지지 않는다.
- 감시기 예외: `run_armed → base.fallback(guard=…)`. `ControlHold`가 나면 보류를 기록하고 원래 예외를 다시 올린다. 이때 fallback 차단 사유(`OBSERVER_FAILURE:`)는 기록하지 않는다.
- 보조 감시: `watchdog → base.stop_once(guard=…)`. `ControlHold`가 나면 `hold()`와 `watchdog-held.json`을 남기고 `HELD`를 돌려준다. `watchdog-fired.json`과 `WATCHDOG_HEARTBEAT_STALE` 차단은 기록하지 않는다.

**보류 사유.** 형식은 `<ADOPTED_START_CHANGED|ADOPTED_EXECUTION_UNCONFIRMED>_BEFORE_<STOP|EMERGENCY_STOP>:<원래 정지 사유>`다. 보조 감시에서는 앞에 `WATCHDOG_`가 붙는다. 결과는 무임대 보류다. 그 POST는 0이고, 감시기가 끝나 임대 갱신이 멈추며, 차단·경보·hold.json이 남는다. 정지 확인 대기 뒤 보류된 경우 hold.json의 `stop_sent_by_this_monitor`가 true여서, 원래 실행에 stop이 이미 나갔다는 사실이 기록에 남는다.

## 3. 직접 시험 — 새 경계(합성, 외부 호출 0)

[test_adopt](runs/final-test_adopt.log)의 새 클래스 `AdoptControlGuard`는 14건이다. 거절 사례마다 다음을 단언한다.
- 새 실행에 대한 stop·비상 정지 0(`control_posts`가 정확히 기대 목록과 같음)
- hold.json 사유가 정확함
- `HOLD_NO_LEASE` 차단이 있음
- fallback·보조 감시 발동 차단이 없음
- `sent-emergency-stop`이 없음

| 경계 | 주감시(conclude) | 감시기 예외 fallback | 보조 감시 |
|---|---|---|---|
| 최초 확인 통과 뒤, 실제 stop 직전 실행 변경 | POST 0, `…_BEFORE_STOP:CAP_READ_STALE` | POST 0, `…_BEFORE_STOP:OBSERVER_FAILURE_OSError` | POST 0, `WATCHDOG_…_BEFORE_STOP`(읽기 3번째가 POST 직전 확인) |
| 정지 확인 대기 중 사용자 재시작(실제 wait_status) | stop 1·비상 0, `…_BEFORE_EMERGENCY_STOP` | stop 1·비상 0 | stop 1·비상 0, `HELD` |
| 비상 정지 직전 DB 읽기 실패 | stop 1·비상 0, `ADOPTED_EXECUTION_UNCONFIRMED_BEFORE_EMERGENCY_STOP` | 같음 | 같음 |
| **대조군** 같은 실행이 대기 뒤에도 RUNNING | stop 1 + 비상 1(재전송 0) | stop 1 + 비상 1 | stop 1 + 비상 1, `FIRED` |

추가 시험은 두 건이다.
- 실제 러너→감시기→보조 감시→keeper 한 회차(확정 외부 활동 → 정지 → 대기 중 재시작): stop 1·비상 0·보류가 확인됐고, **stop 이후 임대 POST는 0**이었다.
- 단위 시험: guard 예외는 보류로 처리된다. guard가 없으면 r2와 같게 stop+비상을 보낸다(pair_monitor 자체 경로 불변). start/takeover의 `execution_guard`는 None이다.

같은 실행의 정상 정지 대조군은 기존 시험으로 유지된다. 보조 감시 heartbeat 상실·CAP 공백·fallback 정지 1회와 명시 중단 정지 1회가 그 예다.

[변이 점검](runs/mutation-check.txt)([스크립트](runs/mutate_r3.py))에서는 새 보호 8개를 하나씩 제거한 사본을 만들었다. 8개 모두 새 시험이 실패로 잡았다(**8/8 CAUGHT**). 대상은 다음과 같다.
- check_guard 무효화
- stop 직전 확인 제거
- 비상 정지 직전 확인 제거
- fallback의 ControlHold 삼킴
- conclude·fallback·watchdog 각각의 guard 미전달
- conclude의 Hold 변환 제거

## 4. 기존 영향 시험(공통 제어 함수 영향분, 한 묶음 1회)

| 묶음 | 결과 |
|---|---|
| [test_adopt](runs/final-test_adopt.log) | **84/84**(기존 70 + 새 14) |
| 나머지 87건 — [existing_refuse](runs/final-test_existing_refuse.log) 5 · [admission](runs/final-test_admission.log) 25 · [cont](runs/final-test_cont.log) 34 · [lease_keeper](runs/final-test_lease_keeper.log) 13 · [r1_quiescent](runs/final-test_r1_quiescent.log) 7 · [start_pregrant](runs/final-test_start_pregrant.log) 3 | **87/87** |

이 87건에는 start·takeover 경로의 stop/비상 정지 시험이 포함된다. 그 경로의 동작은 바뀌지 않았다. backend·UI 변경이 없어 PG·전체 backend 회귀·jar·FE 빌드는 하지 않았다. Python 3.13.14, Windows 로컬.

## 5. 남은 한계 — DB 읽기와 POST 사이 경합(설계 메모만)

**이번 수정으로 모든 경합이 0이 되지는 않는다.** guard는 DB를 읽은 뒤 HTTP POST를 보낸다. 그 사이(수 ms~수백 ms, 네트워크·GC에 따라 더 길 수 있음)에 사용자가 재시작하면 클라이언트는 그것을 알 수 없다. 이번에 닫은 것은 수십 초 길이의 무검사 구간이다. 정지 확인 대기 60초 뒤의 비상 정지와, 최초 확인 뒤 finish 내부 읽기를 거쳐 stop에 이르는 구간이 여기에 해당한다. 이제 각 POST 직전에 확인하므로, 남는 창은 '마지막 읽기 → POST 도착'뿐이다.

원천 차단 방식은 설계로만 적는다. 제품·스키마·API 변경은 이번 범위가 아니다.
- stop/emergency-stop 요청이 기대 실행 식별자(`expectedStartedAt` 또는 실행 세대 번호)를 받는다.
- 서버는 세션 행 잠금(`SELECT … FOR UPDATE` 또는 기존 세션 제어 잠금) 안에서 현재 started_at과 그 값을 비교한다.
- 다르면 정지·청산 없이 409(`EXECUTION_CHANGED`)를 돌려준다. 같으면 같은 잠금 안에서 상태를 전이한다.
- 시작 요청도 같은 잠금을 잡아야 비교와 전이가 원자적이다.
- 감시기는 409를 무임대 보류로 다룬다.
- 기존 API에는 이 필드가 없다. 이번 제출은 그 필드를 보내지 않으며, 보낸다고 보호된다고 주장하지 않는다.

그 밖의 한계는 다음과 같다.
- 명시 중단(`OPERATOR_CANCEL`)은 지시대로 확대 변경하지 않았다. 대기 중 재시작이 있어도 CANCEL 경로는 기존대로 비상 정지할 수 있다.
- 정지 확인 대기(`wait_status`) **도중** DB 읽기가 예외를 내면 POST 없이 예외로 끝난다. 이 동작은 기존과 같다.
  - 주감시: run_armed가 다시 확인해 보류하거나 같은 실행일 때 guard가 붙은 fallback으로 간다.
  - fallback 안: 기존 catch-all이 받아 차단·error.json을 남긴다.
  - 보조 감시: 예외 종료한다. 이미 보낸 stop 외의 POST는 없다.
  - 어느 쪽도 비상 정지는 보내지 않는다.
- 감시기 keeper의 GET 확인(`lease_keeper`, 바이트 불변)과 adopt-r2 README §4의 다른 한계(이름 기준 프로세스 판별, UI 단조 기준점)는 그대로다.

## 6. 운영 의존성

- 운영 `SUPERVISION_LEASE_REVIEW_PIN`은 `d57aa6b1…`이어야 한다. 이 값은 아직 적용하지 않은 `3b5977e6…`를 대체한다. 핀을 바꾸면 backend 재생성과 새 boot 인수가 따라온다. 순서는 adopt-r1 [ADOPT_RESULT §4](../dynamic94-manual-restart-20261202/ADOPT_RESULT.md)와 같고, UI 43e13c76 배포와 묶으면 그 배포 뒤 값으로 한 번만 한다.
- 운영 변경·사용자 러너 실행·임대 부여는 총괄이 최종 패키지와 실제 상태를 보고 별도로 진행한다. 현재 #94는 무임대 상태라 신규 매수가 차단되고, 기존 읽기 관측은 계속된다(마지막 실제 읽기는 총괄 14:56. 이번 작업에서 새로 읽지 않았다).
