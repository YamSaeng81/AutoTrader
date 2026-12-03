# handover 출신 감시의 계획 배포 전환 — 설계·가짜 판정 모형 (구현 0, Codex 검토 대기)

지시: [review-cause-r5 CLAUDE_NEXT](../review-cause-r5-20261203/CLAUDE_NEXT.md) 2단계. 서버/DB/계좌 조회·서비스 등록·프로세스 제어·임대·주문·배포·운영 핀 변경 0. r8a 원문·manifest·handover.py는 바꾸지 않았다. 판정 모형은 메모리 세계만 쓴다.

## 1. 문제

현재 운영 감시는 `pair94-cont-20261203-r1`(r8a, **handover 출신**)이다. 체인은 `pair94-cont-20261202-r2`(adopt, 원점) → `…20261203-r1`(handover 1회)이다. 표지 폴더에는 RUN-LOCK(원점 러너)·ADOPT·원점 HOLD 차단1·HANDOVER 표지 쌍이 있다([실제 소비 기록](../handover-user-execution-20261203/user-handover-read-070207958422Z.json) `handover_consumed.spec.block_dir_expected`).

다음 계획 배포로 r1이 PIN_CHANGED HOLD가 되면, r8a 인계는 **기본값대로 거절**한다. 모형 시험이 실제 r8a 코드를 불러 확인했다.
- `validate_record`: 표지 폴더에 HANDOVER-* 이름 → `RECORD_BLOCK_NAME_REJECTED`
- `predecessor_checks`: `predecessor_adopt_origin`·`run_lock_is_predecessor_adopt`·`not_handed_over_before` 모두 거짓

이 거절은 유지한다. 새 경로는 **별도 모드(transition)·별도 스키마·별도 표지 이름**으로만 추가한다. 잠금·차단·승인 소비 표지를 지우거나 기록을 adopt로 바꾸지 않는다.

## 2. 두 안 비교 — 권고 A

| | A. 사용자 명시 승인으로 정확한 이전→다음 한 전환 | B. 기존 실행 종료·재대조 뒤 새 운용 구간 인수 |
|---|---|---|
| #94 실행 | RUNNING·같은 started_at 유지 | **세션 정지 필요** → 새 started_at. 정지 시점에 보유가 있으면 청산/보유 처리 결정이 따로 필요하다(지금 무보유라도 당연한 절차로 보지 않는다) |
| 사용자 조작 | 전환 승인 파일1 + 러너 직접 실행1 | 세션 정지·재대조 확인·새 시작 승인·adopt 실행·임대 최초 부여 |
| 무임대 공백 | 배포 HOLD ~ 새 감시 최초 부여(r1 실적: 13:01 HOLD → 13:20 부여) | 정지~재시작~adopt 부여. 더 길고, 그 사이 스캔·상태 연속성이 끊긴다 |
| 기존 기록 | 보존 + 새 표지 쌍만 추가 | 보존, 새 원점 체인 시작 |
| 새 위험 | 승인된 체인을 잘못 신뢰 → §4로 원점까지 바이트 재검증 | 세션 재시작 자체의 영향(쿨다운·평가 상태·주문 경로) |
| 운용 변경 크기 | **가장 작다**(감시 프로세스만 교체, 이미 1회 실행한 경로의 일반화) | 크다 |

**권고: A.** 단, 고리 상한 초과·중간 실패·체인 검증 실패 때의 유일한 진행 경로는 B다(자동으로 넘어가지 않으며 별도 사용자 결정).

## 3. 승인에 묶는 항목

전환 기록 `pair94-planned-transition/1`(이전 배치 폴더 바이트에서 작성, 판정 때 모두 다시 해시):

| 묶음 | 항목 |
|---|---|
| 실행 | session DYNAMIC/94/REAL, started_epoch·started_at_kst 원문(같은 마이크로초), dyn94 주문 ID 목록 |
| 체인 원점(adopt) | 배치, run-config 해시(mode=adopt), RUN-LOCK 해시(mode adopt·같은 started_epoch·원점 배치), ADOPT 표지 해시 |
| 기존 고리(handover/transition) 각각 | 배치·from_batch, run-config 해시(mode), 표지 이름·바이트 해시, 그 배치의 인계/전환 기록 해시, **승인 사본 해시 = 표지 안 approval_sha256 = 승인 소비 표지 바이트**, 소비 기록 해시, lease-granted 존재 |
| 이전 배치(체인 끝) | 러너/감시/보조 PID, observer-config·manifest 해시, hold/error 해시·사유(계획 4종)·시각, armed/lease-granted 존재 |
| 배포 | 허용창(시작·끝), 새 productBootId(이전과 다름), 같은 kernel boot, 새 manifest 해시·review 핀 |
| 표지 폴더 | 정확한 {이름: 해시} 전체 |
| 다음 배치 | 배치 이름(체인에 없는 새 이름), review 핀 |

승인 `pair94-transition-operator-approval/1`: 기록 해시·이전 배치·다음 배치·**고리 번호(= 기존 체인 길이)**·승인/만료 시각(≤60분)·nonce·문구. 문구는 인증 수단이 아니다.

거절: 새 HOLD(계획 밖 사유, 기록 뒤 생긴 차단 파일), started_at/시각 불일치(서버·로컬 5초 초과 포함), 다른 제어 프로세스, 이전 감시 생존, 유효 임대, 보유·미결·정산 대기, 새 주문 행, 세션 비RUNNING, 승인 시각 HOLD 이전·미래·만료.

소비: `TRANSITION-<이전 배치>-DYNAMIC-94-<started_epoch>` → `TRANSITION-APPROVAL-<승인 해시>` 순서로 O_EXCL 생성·fsync·재검증, 뒤 표지 폴더 전체 재대조. **이전 이력은 바이트 그대로 둔다.** 임대 최초 부여는 기존 계약 그대로 사용자가 직접 실행한 러너의 감시기 프로세스에서, POST 직전 재확인(pregrant) 뒤에만 한다.

## 4. 체인·검증 범위·동시 시도·실패 정책

- **재귀적 신뢰 금지**: '이전 고리가 승인됐다'는 사실을 근거로 쓰지 않는다. 매 판정에서 원점부터 모든 고리의 설정·잠금·표지·기록·승인 사본·소비 기록을 다시 해시해 기록값과 대조한다. 체인에 빠진 고리(표지는 있는데 기록에 없음)는 표지 폴더 정확 일치에서 거절된다.
- **한 승인 = 한 고리**: 승인은 고리 번호에 묶인다. 여러 전환을 한 승인으로 잇거나, 승인 없이 다음 전환을 자동으로 시작하지 않는다. 러너는 상주하지 않고 사용자 직접 실행 1회로만 돈다.
- **체인 길이 상한** `MAX_LINKS=3`(원점 뒤 고리 수, 기존 handover 1 포함, 검토 대상 값). 넘으면 거절 → B.
- **고리 자격**: 이전 배치는 실제로 임대를 받은 적(lease-granted)이 있어야 한다. 소비 뒤 임대 전에 실패한 배치에서는 다시 전환하지 않는다.
- **동시 시도**: 두 러너가 같은 순간 판정을 통과해도 O_EXCL 첫 표지에서 하나만 이긴다. 진 쪽은 표지를 만들지 않았으므로 차단 표지도 남기지 않는다(r8a lock_owned 규칙 그대로).
- **중간 실패**: 판정 단계 실패는 아무것도 소비하지 않는다 → 조건이 풀리면 유효기간 안에서 같은 승인으로 재실행할 수 있다. 첫 표지 생성 뒤 실패는 지우지도, 자동 재시도하지도 않는다 → 그 이전 배치는 영구 소비. 새 승인으로도 같은 이전 배치에서 전환할 수 없다. 진행 경로는 B 또는 별도 검토다.

## 5. 수용/거절표(모형 실행 결과)

[transition_model.py](transition_model.py) · [시험](test_transition_model.py) **18/18 통과**, 판정 행 43개 [cases.json](cases.json) · [로그](test_transition_model.log)

| 경우 | 판정 | 주된 실패 조건 |
|---|---|---|
| 01 현재 adopt→handover 뒤 계획 전환 1회 | **수용** | — |
| 02a 같은 승인 재사용 / 02b 같은 이전 배치에 새 승인 | 거절 | approval_not_consumed / predecessor_not_transitioned_before |
| 02c 승인을 다른 다음 배치에서 사용 | 거절 | successor_is_runner_config |
| 02d 동시 두 러너 | 1번째 수용, 2번째 거절 | TRANSITION_ALREADY_CONSUMED |
| 03a~f 조상 변조(RUN-LOCK·ADOPT·원점 설정·이전 기록·승인 사본·소비 기록) | 거절 | origin_bytes_match / links_bytes_match |
| 03g 고리를 뺀 기록 | 거절 | chain_len_within_cap·predecessor_is_chain_tail·block_dir |
| 04a~p 새 HOLD·새 차단·보유·미결·정산·새 주문·started_at·유효 임대·다른 프로세스·이전 감시 생존·시계 6초·만료·boot/manifest 불일치·STOPPED·final | 모두 거절 | 각 조건 |
| 04q/r 승인이 HOLD 이전 / 유효 60분 초과 | 거절 | approval_after_hold / approval_lifetime |
| 05a 전환 뒤 실제 임대 받은 S2가 다음 배포에서 새 승인으로 재전환 | **수용** | — |
| 05b 첫 승인으로 재전환 / 05e 고리 번호 건너뜀 | 거절 | approval_bound |
| 05c 임대를 못 받은 S2에서 재전환 | 거절 | predecessor_was_armed |
| 05d 상한 초과(4번째 고리) | 거절 | chain_len_within_cap |
| 05f 소비 중 실패 뒤 같은/새 승인 재시도 | 거절 | predecessor_not_transitioned_before |
| 05g 판정 실패(유효 임대) 뒤 조건 해소 → 같은 승인 | 거절 → **수용** | — |
| r8a 기본 경로(실제 코드) | 거절 유지 | RECORD_BLOCK_NAME_REJECTED, adopt 출신 3조건 |

## 6. 구현 범위(검토 뒤, 이번에는 하지 않음)

- 새 감시 사본(r9)에 `transition.py` 추가, cont_runner에 `mode=transition`·`--transition-approval`, 감시기 pregrant 분기. **handover.py·adopt 경로·r8a 원문은 바이트 그대로.**
- 시험 입력은 실제 r1 배치·표지 폴더 모양에서 만든다(r3 KeyError 교훈: 대역을 실제 모양이라고 가정하지 않는다). 특히 r1 HOLD 뒤 BLOCKED-RUNNER 유무, hold.json 키, 원점·r1 hold 차단 파일 수를 실제 읽기로 확인한다.
- 모형에서 단순화한 부분: hold 시각을 기록값으로 받음(구현은 r8a처럼 hold.json에서 직접 계산), /proc·DB·임대는 사전값, 시각은 epoch 숫자. 구현은 r8a의 엄격 읽기(strict_json·exact_epoch·kst_exact)를 재사용한다.

## 7. 한계·검토 질문

1. pregrant 확인과 POST 사이, 서버 계좌 잠금 밖 사용자 동시 조작 경합은 r8a와 같이 남는다.
2. `MAX_LINKS=3`이 적절한가. 배포 빈도가 높으면 B 전환 주기가 짧아진다.
3. 계획 HOLD 차단 파일이 '고리마다 정확히1'이라는 규칙은 원점 r2 실측(1개)에 근거한다. r1의 실제 HOLD 모양으로 다시 확인해야 한다.
4. 무임대 공백 동안 신규 매수 차단은 의도된 안전 동작이지만, 공백 시간은 사용자 승인 대기에 좌우된다.
