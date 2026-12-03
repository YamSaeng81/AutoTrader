# 계획 배포 인계 r7 구현 — monitor-r7 handover 모드(제출, 운영0)

작성 12-03 Claude. 지시: [review-handover-gap-20261203/CLAUDE.md](../review-handover-gap-20261203/CLAUDE.md), 판정 D1~D6: [REVIEW.md](../review-handover-gap-20261203/REVIEW.md).
**서버 조회·배포·프로세스 조작·핀/설정 변경·임대·세션 제어·실주문 0.** 운영 r3(`pair94-cont-20261202-r2`, 핀 `a1d5895c`)와 고정 monitor-r6(핀 `362267c9…`, 바이트 불변 확인)·기존 모형·제출·체크섬은 건드리지 않았다. 제품 b2da889c 불변이라 PG·backend 전체 회귀·jar·FE 빌드는 반복하지 않았다.

## 결과 요약

| 항목 | 값 |
|---|---|
| 새 사본 | [monitor-r7/](monitor-r7/) = monitor-r6 + `handover.py`(신규) + `cont_runner.py`·`cont_monitor.py`·`lease_keeper.py` 최소 변경. [r6→r7 차이](r6-to-r7.diff) |
| 새 manifest/검토 핀 | `2b3d34d1d8af3a40f3a538b37f85618c2b1bd953b9241bf90c07a1d10dad21a1` (schema `/3`, sources 10개, PRODUCT b2da889c 그대로) |
| 총괄 반례 3건 | 808579a5 모형 3/3 잘못 수용 → r7 실제 러너 경로 3/3 거절 ([counterexamples.json](counterexamples.json)) |
| 시험(run1) | 새 handover 78 + 기존 r6 시험 198(cont34·admission25·adopt84·expected27(409/503)·existing5·keeper13·r1 7·pregrant3) + r6 기록 실패 보호 4 = **280/280 통과** ([tests.json](run1/tests.json)) |
| 빈 실행 템플릿 | [run-config.handover](monitor-r7/templates/run-config.handover.TEMPLATE.json) · [handover-record](monitor-r7/templates/handover-record.TEMPLATE.json) · [handover-approval](monitor-r7/templates/handover-approval.TEMPLATE.json) (모두 `FILL` — 그대로면 러너가 거절) |

운영 등록·배포 원문으로 승격하지 않았다. 실제 임대 부여는 사용자 직접 러너 1회 단계다.

## 1. 구조 — 어디를 바꿨나

- **러너 `mode=handover`** (D1). start/adopt/takeover 조건·경로·전역 차단 디렉터리는 그대로. 승인 파일은 명령줄 `--handover-approval <파일>`로만 받고, 다른 모드에 주거나 handover에서 빠지면 `HANDOVER_APPROVAL_ARGUMENT_REJECTED`.
- **판정은 `handover.check_runner`**: 실제 파일 바이트·DB·임대 GET·/proc을 읽는다. 인계 기록은 기대값이고, 관측 객체의 true/해시 문자열은 쓰지 않는다. 어긋나면 잠금 전 `HANDOVER_PRECONDITION_FAILED`(history.json에 실패 조건 목록). 임대·제어 POST는 없다.
- **소비(1회)**: 승인 원문 사본(배치 안) → `HANDOVER-<이전 배치>-DYNAMIC-94-<epoch>` → `HANDOVER-APPROVAL-<승인 해시>`. 모두 O_EXCL 생성·fsync·재읽기 검증을 거치고, 끝에 차단 디렉터리 전체를 다시 대조한 뒤 `handover-consumed.json`을 남긴다. 기존 RUN-LOCK·BLOCKED-*·ADOPT-*는 읽기만 한다.
- **감시기는 `mode=adopt` 그대로** 띄운다. 설정에 `handover` 사양만 더한다(adopt에서만 허용). 그래서 adopt-r3~r6 보호가 바뀌지 않는다: armed 조건, 실행 확인 guard, 409/503 보류, 기록 실패 보호. `expectedStartedAt`에는 검증된 기록의 `started_at_kst` 원문을 그대로 넘긴다(시험에서 쿼리 원문 확인).
- **최초 임대 POST 직전 재확인**: `lease_keeper.Keeper.pregrant`(클래스 속성, 생성자 불변)에서 한다. 최초 부여 전에만 부르며 실패·예외는 `HANDOVER_PREGRANT_REFUSED`로 halted 처리한다. 그러면 기존 halted 경로로 `LEASE_HALTED_HANDOVER_PREGRANT_REFUSED` 무임대 보류가 되고 POST는 0이다. 재확인 항목은 다음과 같다.
  - 기록·승인 사본 해시
  - 이전 hold/error 해시
  - DB 엄격 판정(실행·무보유·새 주문·215/203)
  - 로컬·DB 시각으로 본 승인 유효
  - 차단 디렉터리 = 기대 목록(기존+새 표지 2개) 정확히 일치
  - 다른 제어 프로세스 0
  - 임대 형식 일치·유효 임대 0

## 2. 판정 경계(지시 §1)

- **상태 불명 거절**:
  - LIVE215: id=215, REAL이고 상태가 {CREATED, STOPPED, EMERGENCY_STOPPED, DELETED}일 때만 통과. NULL·UNKNOWN·RUNNING·PAUSED·행 없음·키 추가·id bool은 거절.
  - LIVE203: id=203, REAL이고 상태가 {CREATED, RUNNING, PAUSED, STOPPED, EMERGENCY_STOPPED}일 때만 통과.
  - #94: 키 집합이 정확해야 하고 id가 int 94여야 한다.
- **개수**: `type(v) is int and v == 0`. bool·음수·문자열·소수·None·1은 거절한다.
- **JSON**: 중복 키·NaN/Infinity는 거절한다(DB·기록·승인 공통). 소수는 Decimal로 읽는다.
- **started_at**: 기록 원문(+09:00) → 정수 마이크로초 Decimal = 기록 epoch = DB epoch. 셋이 같아야 한다(1µs 차이도 거절, 부동소수 비교 없음).
- **승인**: 다음을 모두 만족해야 한다.
  - 기록 바이트 해시와 다음 배치 이름에 결합돼 있다.
  - 승인 시각이 hold.json `at`(파일에서 읽음) 이후이고, 로컬·DB 시각 둘 다보다 이전이다.
  - 유효기간이 0초 초과 3600초 이하이고, 로컬·DB 시각 둘 다 만료 전이다.
  - DB 시각을 읽을 수 있고 로컬과 5초 넘게 차이 나지 않는다.
  - 승인 문구는 비어 있지만 않으면 된다(인증 수단 아님).
- **이전 배치**:
  - run-config가 `mode=adopt`여야 한다(D4, 연쇄 거절).
  - hold.json 7키, 사유는 정확히 4종(D3), `stop_sent=false`. error.json은 같은 HOLD여야 한다.
  - watchdog-held.json은 `WATCHDOG_PIN_CHANGED`일 때만 허용한다.
  - 출력 폴더에는 허용 목록에 있는 이름만 있어야 한다(sent-stop·final·stop-response·settled-state·알 수 없는 파일 거절).
  - 루트 final 없음. 루트 error는 없거나(Ctrl+C) 러너 `OBSERVER_UNCONFIRMED_FINAL` 형식만 허용한다. 루트 종료 기록을 새로 만들지 않는다.
  - pid.txt·phase(OBSERVING)는 기록과 같아야 한다.
  - observer-config가 adopt이고 expected 원문·epoch가 같아야 한다.
  - backend(이미지 또는 기동)와 제품 boot가 바뀌었고 kernel boot는 같아야 한다.
- **잠금·차단**: 차단 디렉터리 전체 {이름: 해시}가 기록과 정확히 같아야 한다. RUN-LOCK은 이전 배치·adopt·같은 epoch·러너 pid여야 하고, ADOPT 표지가 있어야 한다. BLOCKED-DYNAMIC-94는 정확히 1개이고 사유가 `HOLD_NO_LEASE:<그 사유>`여야 한다. BLOCKED-RUNNER는 그 러너 pid의 것 하나만 선택으로 허용한다.
- **프로세스**:
  - 이전 PID 3개: /proc cmdline에 제어 표지가 있으면 생존으로 본다(같은 PID의 다른 실행일 수 있다). 표지가 없으면 PID가 재사용된 다른 프로세스다. 권한 오류는 거절한다.
  - 감시기 쪽 허용 대상: 자신(cont_monitor + 이 설정 경로, `--watchdog` 없음), 부모 러너(cont_runner), phase의 보조 감시(`--watchdog` + 이 설정 경로)만. PID가 같아도 명령줄이 다르면 허용하지 않는다(단위 시험).

## 3. 소비 단계별 중단과 다시 실행

| 중단 지점 | 남는 것 | lock_owned(__main__ 차단 표지) | 같은 배치 재실행 | 새 배치·새 승인 |
|---|---|---|---|---|
| 판정 실패 | 없음 | False | `ALREADY_RAN` | 원인이 해소되면 가능 |
| 승인 사본 쓰기 실패 | 배치 안 사본 일부 | False | `ALREADY_RAN` | 가능(차단 디렉터리 불변, 시험에서 OBSERVING 확인) |
| HANDOVER 표지 생성 뒤 쓰기/fsync/검증 실패 | HANDOVER 표지 | True → BLOCKED-RUNNER | `ALREADY_RAN` | 영구 거절(block_dir·not_handed_over_before), 별도 검토 |
| 승인 소비 표지 실패 | 두 표지 | True | `ALREADY_RAN` | 영구 거절 |
| 소비 중 차단 디렉터리 변화·결과 기록 실패 | 두 표지 | True | `ALREADY_RAN` | 영구 거절 |
| 경쟁에서 짐(HANDOVER 표지 O_EXCL 실패) | 없음 | False(이긴 쪽을 막지 않음) | — | — |

어느 단계든 감시기를 띄우지 않으므로 임대 0·제어 0이다. 일부 생긴 표지는 지우지 않고 자동으로 다시 시도하지 않는다.

## 4. 시험(지시 §3) — 실제 러너→감시기→보조 감시→임대 갱신기 대역 연결

이전 배치는 대역에서 실제 adopt 인수·OBSERVING을 거친 뒤 계획 재기동으로 HOLD시켜 만들었다. 인계 기록은 그 실제 파일을 읽어 만들었다(총괄 역할). 거절 시험은 다음 네 가지를 단언한다.
- 실패 조건 목록이 정확히 그 항목이다.
- 임대·제어 POST가 0이다.
- 차단 디렉터리와 이전 배치 파일의 해시가 불변이다.
- 감시기가 미기동이다.

| 경계 | 시험 |
|---|---|
| 정상 단일 인계 | Ctrl+C(루트 기록 없음)·러너 생존 기록 있음·PIN_CHANGED 먼저 3종 모두 OBSERVING. 최초 POST 1(firstGrant), 이후 300초 갱신 ≥8, 제어 0. 기존 표지 바이트 불변·새 표지 2개. 부여 뒤 확정 외부 활동 정지 1회에 `expectedStartedAt=<기록 원문>` |
| 사유 4종 수용 / 파생·기타 13종 거절 | 4종 판정 통과(미리보기 POST 0). 접두·접미·CANCEL·ADOPT_*·HELD_BY_OTHER·소문자 등 거절. 기록은 4종인데 파일이 파생이면 거절. stop_sent·watchdog-held 불일치 거절 |
| r3 생존·유효 임대·다른 실행 | 러너·주·보조 PID 각각 생존, PID 읽기 권한 오류, 다른 제어 프로세스, 유효 임대, 임대 형식 불명, 사용자 재시작, epoch 1µs 차이, 다른 이전 배치 기록, kernel 재부팅, backend/boot 미변경 |
| 불명 상태 | 총괄 반례 3, 215 10종, 203 6종, 개수 형 28조합, 키 누락·상태 NULL/UNKNOWN·id bool·순서/새 order, DB JSON 중복 키·NaN, 서버 시각 없음·NULL·±10초·bool |
| 보유/미결 | open/active/fill/cleanup 각 1, 기록 뒤 새 주문 |
| 변경·추가·손상 표지 | BLOCKED 바이트/사유 변경·추가·삭제, `.uncommitted`, RUN-LOCK 변경, ADOPT 삭제, 선행 HANDOVER 표지(파일·기록), hold 손상, error 변경, 출력 폴더 정지·final 등 9종, 루트 final/다른 error, 기록 해시·바이트·중복 키 |
| 승인 | 만료, 미래, 61분·0분, HOLD 이전, 다른 기록·다른 배치, 형식 6종, 인자 누락·오용·파일 없음, 같은 승인 다른 배치 |
| 최초 부여 직전 만료 | 러너 판정 때 2초 남음 → POST 직전 `approval_unexpired`로 halted·부여 0 |
| 소비 도중 기록 실패 | §3 표 6단계 + 재실행 결과 |
| 경쟁 실행 | 두 배치가 모두 판정을 통과한 뒤 동시에 소비(barrier) → 최초 임대 경로 도달 1, 다른 하나 `HANDOVER_ALREADY_CONSUMED`, 표지 2개 |
| 두 번째 승인 재실행 | 인계 성공 뒤 같은 이전 배치·실행에 새 승인 → 거절 |
| 연쇄 인계 | 인계 뒤 adopt/takeover/start 거절. 두 번째 계획 재기동 HOLD 뒤 인계→인계는 기록 형식과 adopt 출신 조건에서 모두 거절 |
| 최초 준비 뒤 상태 변경 | armed 뒤 새 차단·다른 프로세스·임대 점유·새 주문·215 시작·승인 사본 변경·서버 시각 상실 → pregrant 정확한 조건으로 보류·부여 0. 사용자 재시작은 기존 adopt 확인이 먼저 잡아도 부여·정지 0 |
| 단위 | pid_state·scan_control(가짜 /proc, PID 재사용·권한 오류), keeper 훅(부여 전만·실패/예외 halted·기본 None), 감시기 설정 키, 마이크로초 파서, run-config 키 |

## 5. 한계(원자성 주장 없음)

- 러너 판정 → 소비 → 감시기 armed → 최초 POST 직전 재확인은 각각 별도 읽기다. 이 확인들은 서버 계좌 잠금 안에서 하나로 묶이지 않는다. 마지막 재확인과 임대 POST 사이(수 ms~1회 GET)에 사용자가 #94를 재시작하거나 주문·차단을 만들거나 다른 감시를 띄우는 경합은 남는다.
- 그 경우 부여 뒤 다음 반복의 기존 adopt 실행 확인이 그 변화를 잡는다. 실행 변경이면 정지 없이 보류하고, 주문·보유는 기존 정책을 따른다.
- 이미 거래소에 예약된 주문이 재확인 뒤에 체결되는 것은 막지 못한다(제품 무임대 관문은 신규 매수만 막는다).
- 기대 실행 정지 API 보호(409/503 → 무임대 보류)는 그대로다.
- 승인 파일은 서버 계정으로 쓸 수 있는 사람이면 만들 수 있다. 위조 방지는 절차에 맡긴다: 총괄이 기록 해시를 run-config에 고정하고 사용자가 직접 실행한다.
- 동시 HOLD 2건(BLOCKED-DYNAMIC-94 2개, error.json 사유 덮어쓰기)은 계획 사유라도 거절한다. 실제로 생기면 원천을 보존하고 개별 검토한다.
- LIVE215 행이 없으면 불명으로 거절한다. 실제 215 상태가 CREATED가 아닌 다른 비실행 값이면 사전 판정에서 드러난다.

## 6. 시험기 결함·수정 기록(제품 판정 코드와 별개)

| 회차 | 내용 | 수정 |
|---|---|---|
| 작성 중 | `cr.STATE['lock_owned']`가 같은 프로세스의 이전 adopt 실행 값으로 남아 있었다 | 새 러너 시작을 흉내 낼 때 False로 초기화 |
| 작성 중 | Windows text 모드 pid.txt `\r\n` | 판정을 `[0-9]+\r?\n`으로 완화(운영 Linux는 `\n`, 숫자 한 줄만 허용 유지). **판정 코드 변경이므로 검토 대상** |
| 작성 중 | consume fsync 실패 주입이 history.json의 fsync까지 셌다 | consume 안에서만 셈 |
| 작성 중 | 시험 이름 충돌·만료 시험의 승인 시각이 HOLD보다 앞섬·경쟁/재실행 시험의 생존 대역 누락 | 시험 값만 수정 |
| r0 | 연쇄 시험에서 `base.SLEEP`을 일반 시계로 바꾼 채 살아 있는 시뮬레이터 스레드를 재개해 SIM_STALL. 남은 스레드가 다음 시험들의 시계를 밀어 승인 만료 오탐(개수 형 등)까지 생김. 원문: [r0-test_handover-harness-stall.txt](r0-test_handover-harness-stall.txt) | 재개 전 시뮬레이터 sleep 복원 |
| run1 | 280/280 통과 | — |

작성 중 회차의 원문 출력은 파일로 남기지 않았다. 위 표가 그 기록이다.

## 파일

| 파일 | 내용 |
|---|---|
| monitor-r7/ | r7 실행 사본(소스 10·manifest·시험·템플릿) |
| r6-to-r7.diff | r6 대비 전체 차이 |
| make_manifest.py | r7 manifest 재생성 |
| counterexamples.py · counterexamples.json | 총괄 반례 3건 전/후 |
| run_all.py · run1/ | 시험 묶음 원문·tests.json |
| r0-test_handover-harness-stall.txt | 시험기 결함 회차 원문 |
| SHA256SUMS | 이 폴더 전체 해시 |

§3 CLI 안내는 구현하지 않았다(이번 인계 구현과 독립, 필요 시 별도 후보).
