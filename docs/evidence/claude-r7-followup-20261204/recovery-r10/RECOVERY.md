# r9 전환 실패·보류 뒤 인계 절차 (문서·파일 전용 검사기, 운영 실행기 아님)

> **r10 사본(12-04, [claude-r7-followup](../README.md)).** 원본 [transition-recovery-r9 RECOVERY.md](../../transition-recovery-r9-20261204/RECOVERY.md)는 그대로다. 바뀐 곳: 링크 경로(한 단계 깊어짐), §1 `TRANSITION_ADMITTED_OBSERVING` 판별, 새 상태 `GRANT_EVIDENCE_INVALID`·`TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING`, §4(운영 14:26 phase ADMITTING 원문 확인). 아래 첫 문단의 "운영 r9 전환은 아직 실행되지 않았다"는 r9 작성 시점 문장이며, 12-04 14:24 실제 전환 관측은 §4에만 적었다.

지시: [review-transition-r9 CLAUDE_NEXT §2](../../review-transition-r9-20261204/CLAUDE_NEXT.md). 기준 원문은 [monitor-bf](../../review-transition-r9-20261204/monitor-bf/)의 `transition.py`·`cont_runner.py`·`cont_monitor.py`·`lease_keeper.py`(r9와 해당 부분 바이트 동일)다. **운영 r9 전환은 아직 실행되지 않았다. 아래 상태별 실제 파일은 하나도 관측하지 않았으므로 모든 '남는 근거'는 원문 코드에서 유도한 기대이며 실제 모양은 미확인이다.**

이 문서·검사기는 재시도·잠금 삭제·표지 재작성·세션 정지/시작·B안 실행을 하지 않는다. 상한 이후 자동 재전환도 없다.

## 0. 파일 순서 (r9 원문)

| 순서 | 위치 | 만드는 곳 | 비고 |
|---|---|---|---|
| 1 | 배치 `run-once`, `pid.txt` | `cont_runner.main` | 같은 배치 재실행은 `ALREADY_RAN` 이고 **`error.json` 을 덮어써 첫 실패 사유를 잃는다** |
| 2 | 배치 `history.json` | 판정 결과(`checks` 참/거짓) | 판정 전 실패(설정·manifest·핀·인자)면 없음 |
| 3 | 배치 `transition-approval.used.json` | `transition.consume` 첫 단계 | 표지보다 먼저 쓴다 |
| 4 | 표지 `TRANSITION-<이전 배치>-DYNAMIC-94-<started_epoch>` | O_EXCL·fsync·재읽기 | 여기서부터 `lock_owned` → 이후 러너 실패는 `BLOCKED-RUNNER-<pid>.json` |
| 5 | 표지 `TRANSITION-APPROVAL-<승인 사본 sha256>` | 같은 본문 | |
| 6 | 배치 `transition-consumed.json` | 표지 목록 재대조 뒤 | |
| 7 | `01-DYNAMIC-94/observer-config.json`·`phase.json`, `observer-output/armed.json` | `run` | 감시기 mode=adopt + 전환 사양 |
| 8 | `observer-output/lease.jsonl`·`lease-state.json` | `lease_keeper` | 부여 직전 거절 = `ok:false, code:HANDOVER_PREGRANT_REFUSED:<조건>`, POST 0 |
| 9 | `observer-output/lease-granted.json` | 최초 POST 성공 응답 검증 뒤 | 이것이 '전환 성공'의 파일 근거 |
| 10 | `observer-output/hold.json` → `BLOCKED-DYNAMIC-94-<시각>Z.json` → `error.json` | `cont_monitor.hold` | 정지·청산 POST 0 |
| 11 | 배치 `error.json` | 러너 예외 | `{status: INCOMPLETE_NO_RETRY, category, reason}` |

## 1. 상태별 인계 표

공통 금지(모든 상태): RUN-LOCK·ADOPT·HANDOVER·TRANSITION·BLOCKED 표지 삭제·재작성, 배치 기록 수정, 같은 배치 러너 재실행, 같은 승인 파일 재사용, 세션 정지·시작·청산 자동 실행, B안 자동 실행. 파일 검사기로는 언제나 **미확인**: 프로세스 생존, DB 보유·미결·정산·정리 대기·실행 동일성, 서버 임대 상태, 체인 의미 재검증.

| 상태 | 판별(파일) | 남는 근거 | 추가 금지 | 사용자에게 보고할 값 | 다음 결정 경계 |
|---|---|---|---|---|---|
| `PRE_CONSUME_FAILURE` 소비 전 실패 | 배치 `error.json` 있음, 이 배치의 TRANSITION 표지 없음, 감시기 폴더 없음 | `run-once`·`pid.txt`·(있으면)`history.json`·`error.json`·(있으면)승인 사본. 표지 폴더 불변, 러너 차단 없음, 임대 POST 0 | — (공통) | 배치, `error.reason`, 실패 조건 목록(`history.checks` 거짓), 단계(`before_checks`/`checks_refused`/`consume_started_before_first_marker`), 다른 배치가 같은 이전 배치를 먼저 소비했는지 | 이전 배치는 아직 전환되지 않았다. 원인을 고친 뒤 **새 배치·새 전환 기록·새 승인**으로 다시 할지, 무임대 유지할지 사용자 결정. 다른 배치가 소비했으면 그 배치를 따로 분류 |
| `POST_MARKER_FAILURE` 첫 표지 뒤 실패 | 이 배치의 TRANSITION 표지 있음, `lease-granted.json`·`hold.json` 없음, `error.json` 있음 | TRANSITION 표지(+승인 표지·소비 기록·감시기 폴더 중 도달한 만큼), `BLOCKED-RUNNER-<pid>.json`, `error.json` | 같은 이전 배치 transition 재시도(표지가 있어 `no_prior_transition` 영구 거절), 표지·차단 정리 후 재실행 | 배치, 단계(표지 사이/소비 기록 뒤 감시기 전/감시기 기동 뒤), `error.reason`, 표지 이름, 러너 차단 유무(없으면 강제 종료 의심) | **전환 경로 닫힘.** 무임대 유지 또는 B안을 사용자가 별도 결정 |
| `PREGRANT_HOLD` 최초 임대 전 보류 | TRANSITION 표지·감시기 있음, `hold.json` 있음, `lease-granted.json` 없음 | `hold.json`(사유), 새 `BLOCKED-DYNAMIC-94-*`, `lease.jsonl` 거절 행(`HANDOVER_PREGRANT_REFUSED:<조건>`, `api_post_called:false`), 보통 러너 `TRANSITION_NOT_ADMITTED`·`BLOCKED-RUNNER` | 같은 이전 배치 transition 재시도, 보류 해제·임대 수동 요청 | 보류 사유·시각, 부여 직전 거절 조건 목록, POST 호출 0 여부, 새 차단 파일 이름 | **전환 경로 닫힘.** 사유 보고 후 무임대 유지 또는 B안을 사용자가 별도 결정 |
| `TRANSITION_ADMITTED_OBSERVING` 전환 성공 | **r10:** `lease-granted.json` 이 유효한 부여 근거(5칸·타입·대상 `DYNAMIC:94`·TTL 90·`first_grant=true`·boot=감시기 설정 `accepted_product_boot_id`)이고 러너 `phase.json` 이 `OBSERVING`, `hold.json`·`final.json` 없음. 현재 임대 유효·생존은 여전히 미확인 | 표지 2개·소비 기록·감시기 파일·`lease-granted.json`·`lease.jsonl` 성공 행 | 이 배치를 이전 배치로 한 transition·handover(상한 2고리, 코드가 거절) | 최초 부여 시각·`first_grant`·product boot, 성공 행 수 | 다음 계획 배포 **전에** 배포 뒤 승계 경로가 없다는 점을 사용자가 먼저 결정 |
| `NEXT_PLANNED_DEPLOY_HOLD` 전환 성공 뒤 다음 계획 배포 | `lease-granted.json` 있음, `hold.json` 사유가 계획 4종 | 위 + `hold.json`·새 차단 파일 | 이 배치에서 transition·handover 재전환, 상한 이후 자동 재전환 | 보류 사유·시각, 최초 부여 시각 | 무임대 유지 또는 B안을 사용자가 별도 결정. 새 승계 설계는 별도 검토 |

보조 상태(검사기가 함께 내는 값):

| 상태 | 뜻 | 다음 |
|---|---|---|
| `NOT_RUN` | 러너 실행 흔적 없음 | 사용자 직접 1회 실행 계약대로 |
| `RUNNER_IN_PROGRESS_OR_UNKNOWN` | `run-once` 있고 `error.json`·표지 없음 | 생존을 총괄 읽기 전용으로 확인하기 전 조치 없음 |
| `POST_MARKER_IN_PROGRESS_OR_UNKNOWN` | 표지 있고 error·보류·부여 없음 | 같음 |
| `POST_GRANT_HOLD_OTHER` | 부여 뒤 계획 밖 사유 보류 | 사유 보고, 원인 확인 전 조치 없음 |
| `POST_GRANT_FINAL` | 부여 뒤 감시 종료 기록 | 종료 사유·정지 요청 여부 보고 |
| `GRANT_EVIDENCE_INVALID` (r10) | `lease-granted.json` 은 있으나 읽기·JSON(중복 키·NaN 포함)·객체·필수 5칸·null·타입·정책값 중 하나라도 확정 안 됨, 또는 감시기 설정의 boot 기준을 읽을 수 없음. 보류·종료 기록이 있어도 이 상태 | 원문 보존. 이 파일을 부여 근거로 쓰지 않는다. 총괄이 `lease.jsonl`·서버 임대·프로세스를 읽기 전용으로 확인 |
| `TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING` (r10) | 유효한 최초 부여 근거는 있으나 `phase.json` 이 `ADMITTING`·다른 값·없음·손상 | 오류로도 `OBSERVING` 으로도 추정하지 않는다. `phase.json` 고쳐 쓰기·같은 명령 재실행 금지. 생존·heartbeat·갱신은 총괄 읽기 전용 확인(§4) |
| `INCONSISTENT` | 표지 여러 개·기록과 다른 표지 이름·pid 불일치·소비 기록 없는 부여·부여 표지 없는 성공 행·이 배치 출신 승계 표지·표지 없는 감시기 폴더·표지 본문 형식 오류·표지 폴더 없음 | 원문 보존, 총괄 검토 |
| `NOT_TRANSITION_BATCH` | 설정이 transition 이 아님·이름 불일치·형식 오류 | 올바른 폴더로 다시 분류 |

## 2. B안이 필요할 때 적을 것 (실행하지 않음)

[설계 §2](../../transition-design-20261203/DESIGN.md) B안 = #94 세션 정지 → 재대조 → 새 시작 승인 → 새 원점 adopt → 최초 임대. 결정 전에 따로 적을 사항만:

- **보유 청산 효과**: 세션 정지 시점에 보유가 있으면 청산 또는 보유 처리 결정이 따로 필요하다(무보유라도 당연한 절차로 보지 않는다). 현재 보유·미결·정산·정리 대기 값은 이 검사기로 알 수 없다(미확인) — 결정 직전 실제 읽기 필요.
- 무임대 동안 #94 신규 매수는 제품이 거절하고 매도·보호 청산은 허용된다(`cont_monitor.hold` 기록 문구). 무임대 유지 자체는 정지·청산이 아니다.
- 새 `started_at`, 정지~재시작 사이 스캔·상태 연속성 단절, 쿨다운·평가 상태·주문 경로 영향.
- 5만원 누적 한도·월 손실 4만원·#203 설정은 이 절차로 바뀌지 않는다.

## 3. 검사기

`python -I -B -X utf8 classify.py --batch <전환 배치 폴더> --block-dir <표지 폴더>` → 표준 출력 JSON(상태·뜻·금지·다음 결정·보고 값·파일별 sha256·이상·설계상 미확인). 입력 파일을 만들거나 고치지 않고, 네트워크·SSH·DB·/proc 호출이 없다. 심볼릭 링크·중복 키·NaN·과대 파일은 값으로 쓰지 않는다. 체인 의미 검증은 하지 않으므로 이 결과를 전환 가능 판정으로 쓰지 않는다.

## 4. 운영 12-04 14:26 phase ADMITTING 잔존 — 원문 코드로만 확인 (r10, 실행·수정 없음)

관측(총괄 [runtime-1426.json](../../review-cause-r7-20261204/runtime-1426.json)·[1428](../../review-cause-r7-20261204/runtime-1428.json)): 승인 14:24:50, 최초 부여 14:24:52(`first_grant=true`·boot 일치·TTL 90), 갱신 3→6·실패 0, 주 2563088/보조 2563412 생존, 부모(러너) 2562987 없음, `phase.json`=`ADMITTING`, 러너 `error.json` 없음(`runner_error: null`). 이 검사기로 분류하면 `TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING`(부여 근거 유효, 단계 미확정)이다.

원문([monitor-bf](../../review-transition-r9-20261204/monitor-bf/) `cont_runner.py`·[사용자 헬퍼](../../input-integrity-deploy-20261204/approve_and_run.py))에서 확인한 것:

1. 러너는 `phase=ADMITTING` 을 쓴 뒤 `while not granted.is_file(): ... base.SLEEP(1)` 로 기다리고, 루프를 빠져나온 **다음 줄에서야** `phase=OBSERVING` 을 쓴 뒤 `child.wait()` 로 감시기 종료까지 남는다(`cont_runner.run` 597~607행). 정상 경로라면 러너는 살아 있어야 하고 phase 는 OBSERVING 이어야 한다.
2. 감시기·보조 감시는 `spawn(..., start_new_session=True)` 로 따로 띄운다(524행). 러너가 끝나도 둘은 계속 돌고 임대를 스스로 부여·갱신한다 — 관측(부모 없음·주/보조 생존·갱신 증가)과 맞는다.
3. 러너 `__main__` 은 `except Exception` 만 잡아 `BLOCKED-RUNNER-<pid>.json`·`error.json` 을 쓴다(694~705행). `KeyboardInterrupt`(SIGINT·Ctrl+C)는 `Exception` 이 아니어서 잡히지 않고, SIGHUP·SIGTERM·SIGKILL 은 파이썬 처리기가 없어 기본 동작으로 바로 끝난다 → 어느 경우든 `error.json`·러너 차단 없이, phase 는 마지막으로 쓴 `ADMITTING` 에 남는다. 대기 시간 초과(`TRANSITION_NOT_ADMITTED`)·감시기 종료는 `RuntimeError` 라 `error.json` 이 남아야 하는데 관측에는 없다.
4. 헬퍼는 승인 기록 뒤 `os.execv` 로 러너를 **사용자 터미널의 전경 프로세스로** 바꾼다. 안내문([USER_RUNNER.md](../../input-integrity-deploy-20261204/USER_RUNNER.md))도 "Ctrl+C는 부모의 대기를 끝낼 수 있다"고 적었다. 따라서 터미널 Ctrl+C·창/SSH 종료는 원문상 이 모양을 만들 수 있다.
5. `base.record` 는 `<이름>.uncommitted` 를 `xb` 로 만들고 fsync 뒤 `os.replace` 한다(pair_monitor.py 88~95행). OBSERVING 기록 도중 끊겼다면 `01-DYNAMIC-94/phase.json.uncommitted` 가 남을 수 있다 — 총괄 읽기에서 그 파일 유무와 `phase.json` 수정 시각(14:24:52 이전/이후)을 보면 "부여 전 종료"와 "부여 뒤 OBSERVING 기록 전 종료"를 좁힐 수 있다(이 작업에서 읽지 않음).

원문만으로 **확정할 수 없는 것**: 러너가 실제로 어떤 신호로·언제(부여 전인지 1초 대기 사이인지) 끝났는지, 사용자가 무엇을 눌렀는지. 이 문서는 phase 를 고치거나 출력·CLI 안내를 바꾸는 후보를 구현하지 않는다. 러너 종료는 감시·임대 실패의 근거가 아니며, 같은 명령 재실행 근거도 아니다.
