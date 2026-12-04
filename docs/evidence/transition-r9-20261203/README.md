# 12-04 Claude 제출 — monitor-r9 한 번의 계획 전환(transition) 로컬 구현 (운영 0, 검토 대기)

지시: [review-transition-design CLAUDE_NEXT](../review-transition-design-20261203/CLAUDE_NEXT.md). 서버 조회·전송·설정·재기동·프로세스 조작·임대·세션 제어·주문 0. 제품 Java 회귀·jar·PG·FE 빌드는 반복하지 않았다. r8a 원문·과거 실패 기록·r6/설계 제출물은 바꾸지 않았다(r6·설계는 f78c826d 로 이미 커밋·push 되어 있고 체크섬 일치를 다시 확인했다).

## 범위와 결과

| 항목 | 결과 |
|---|---|
| 허용 체인 | 원점 adopt → 기존 handover 1 → 이번 transition 1 **만**(원점 뒤 최대 2고리, manifest `max_links_after_origin: 2`, `retransition_from_transition: false`) |
| 기존 경로 | handover.py 바이트 동일. adopt/takeover/start/handover 조건 완화 0. r9 에서도 handover 출신·transition 출신의 handover 는 r8a 그대로 거절 |
| 반례3 | 수정 전 모형은 3건 모두 **잘못 수용**(총괄 probe.py 를 모형 임시 사본에서 그대로 실행, 결과가 검토 파일과 같음). r9 실제 러너에서는 3건 모두 거절 |
| 직접 시험 | 신규 전환 **58/58**, 기존 감시 시험 r9 사본 **276/276**(handover78·adopt84·cont34·admission25·keeper13·expected27·기타15), 기록 실패 **4/4** = 338. [tests.json](runs/pass1/tests.json) |
| 운영 | 0. 실제 HOLD 뒤 운영 바이트 확정·서버 이미지 준비·배포·인수는 총괄 몫 |

## 바뀐 파일 (r8a → r9)

| 파일 | 변경 |
|---|---|
| `transition.py` | **신규**. 기록/승인 형식, 체인 의미 검증, 이전 배치 판정, 러너 판정·소비, 감시기 pregrant |
| `cont_runner.py` | `mode=transition`, `--transition-approval`(parse_cli), SOURCES+transition.py, manifest `/4`·transition 정책, 감시기에 전환 사양 전달. [차분](runs/cont_runner.py.r8a-to-r9.diff) |
| `cont_monitor.py` | 설정 `transition` 키(adopt 에서만, handover 와 동시 불가) + 최초 부여 직전 `transition.pregrant` 연결. [차분](runs/cont_monitor.py.r8a-to-r9.diff) |
| 나머지 실행 원문 8개 | r8a 와 바이트 동일(`cont_monitor.py`는 r8a 원본처럼 CRLF 유지) |
| `lease_keeper.py` | 변경 0. 그래서 전환 pregrant 실패 코드도 `HANDOVER_PREGRANT_REFUSED:<조건>` → `LEASE_HALTED_HANDOVER_PREGRANT_REFUSED` 무임대 보류로 기록된다(이름 공유) |
| 템플릿 | [run-config.transition](monitor-r9/templates/run-config.transition.TEMPLATE.json) · [transition-record](monitor-r9/templates/transition-record.TEMPLATE.json) · [transition-approval](monitor-r9/templates/transition-approval.TEMPLATE.json) (빈 설정, FILL 이 남으면 러너가 거절) |

**새 감시 핀(policy-manifest.json SHA-256): `4f65e9b281b97ae4c6e520337bd24aef626a804c74bdb396f09b273cdf003dd8`**, 제품 b2da889c 그대로. 전체 manifest: [monitor-r9/policy-manifest.json](monitor-r9/policy-manifest.json) (transition.py `bdcba1b7…`, cont_runner.py `dce72bc4…`, cont_monitor.py `de108483…`, 나머지 8개 r8a 해시 그대로).

## 판정 내용

**체인 의미 검증(재귀 신뢰 금지, 러너와 최초 부여 직전 둘 다):**
원점 run-config(mode adopt) → 인계 배치 run-config(mode handover, 원점이 predecessor, 기록 해시) → 인계 기록(r8a `validate_record`, 원점 설정·observer-config 해시, 후속=인계 배치·핀, 같은 실행·마이크로초, 주문 ID 포함관계) → 원점 hold/error/watchdog/루트 error 바이트 → 인계 승인 사본(r8a `validate_approval`, 기록 해시·후속 배치, HOLD 이후·60분 이내) → 인계 소비 기록(키 4개, `marker_names`로 유도한 표지 이름·순서, spec 의 배치·이전 루트·기록/승인 해시·**전체 표지 목록**, 시각이 승인 유효 안) → 두 표지 본문(같은 바이트·해시, pid=인계 러너, mode·from_batch·started_epoch·RUN-LOCK 해시·기록/승인 해시, 시각) → 인계 감시 observer-config 의 `handover` 사양이 그 소비 spec 과 같음 → 소비 당시 표지 목록이 지금도 바이트 그대로 → RUN-LOCK(원점 adopt·원점 러너 pid) → ADOPT 표지 → 원점 프로세스 확정 종료 → TRANSITION-* 없음.

**/proc:** r8a `pid_state` 를 그대로 쓰고, 사라진 PID 또는 비제어 PID 재사용만 통과한다. 권한·입출력 오류는 예외로 올라가 거절이다(반례1).

**이전(handover) 배치 HOLD:** 정확 4사유·hold=error·watchdog-held 일관·출력 파일 허용 목록·**최초 임대가 인계 소비 뒤 HOLD 전**·루트 final 없음·start/CANCEL 없음·pid/phase·observer-config(adopt+handover 사양·기대 started_at·같은 epoch)·새 product boot/같은 kernel/같은 holder·프로세스 확정 종료.

**새 차단 파일(개수 일반화 안 함):** 인계 소비 때 확정된 목록 밖의 파일은 하나하나 — `BLOCKED-DYNAMIC-94-*`: sid 94·사유 `HOLD_NO_LEASE:<계획 4종>`·최초 임대 ≤ HOLD ≤ 이름 시각 ≤ 본문 시각 ≤ HOLD+60초; `BLOCKED-RUNNER-<인계 러너 pid>`: 러너 HOLD 사유이고 루트 error.json 이 함께 있을 때만. 그 밖의 이름·연결 안 되는 차단은 거절, 이전 HOLD 사유와 같은 차단이 최소 1개. 차단 파일에는 배치 필드가 없으므로 배치 연결은 '이 배치의 최초 임대 이후·이 배치 HOLD 직후' 시각으로 한다.

**그 밖에 유지:** 승인 60분·HOLD 이후·미래 아님·만료 전(로컬·DB, 시계 5초), 같은 실행/마이크로초 RUNNING REAL, 무보유·미결·정산·정리 대기 0, 새 주문 0, #215 비실행, 다른 제어 프로세스·유효 임대 없음, 필드 누락·NULL·형식 오류 거절. 1승인=1전환, O_EXCL+fsync+재읽기, 소비 뒤 실패는 표지 보존·자동 재시도·정지/청산/B안 자동 전환 0.

## 시험 (합성 — 실제 HOLD 뒤 운영 바이트가 아니다)

[test_transition.py](monitor-r9/test_transition.py): 실제 `cr.main → cr.run → cm.main/cm.watchdog → lease_keeper(pregrant)` 를 기존 결정적 시뮬레이터로 연결한다. 체인은 같은 대역에서 원점 adopt → 계획 HOLD → 실제 handover(r8a 코드) → OBSERVING → 두 번째 계획 재기동 HOLD 로 만든 뒤 그 파일에서 전환 기록을 만든다. 차단 파일 이름 시각도 시뮬레이터 시계로 맞췄다(운영은 둘 다 실제 시계). 거절 시험은 실패 조건 목록, 임대·제어 POST 0, 표지 폴더·원점·이전 배치 바이트 불변, 감시기 미기동을 단언한다.

| 묶음 | 경우 |
|---|---|
| 정상 | boot 변경·핀 변경 HOLD·러너 기록 있는 HOLD 각각 단일 전환 수용(최초 부여 1회·이후 갱신·제어 0·기존 표지 바이트 동일·새 표지 2개), 전환 뒤 guard 가 기록 started_at 원문 사용 |
| 반례1 | 이전/원점 감시 PID 권한 오류 → `predecessor/origin_processes_proven_dead`, 실제 `pid_state` 가 PermissionError·EIO 를 올림 |
| 반례2 | probe 와 같은 승인 사본 변조(표지 이름·본문까지 새 해시로 맞춤)·후속 배치만 틀림·HOLD 이전 승인 → `handover_approval_linked` 등 |
| 반례3 | 소비 기록 `{"markers":["wrong"]}`·표지 목록 추가·표지 순서 교환·배치 루트 교체·시각 밖·감시기 사양과 다름·표지 본문 pid 변조 → `handover_consumed_linked` |
| 재사용·동시 | 같은 승인 다른 후속/다른 이전 배치, 동시 두 러너(하나만 소비, 다른 쪽 `TRANSITION_ALREADY_CONSUMED`), 성공 뒤 같은 배치 재실행·새 승인 재전환 |
| 소비 후 실패 | 첫 표지 뒤 승인 표지 쓰기 실패 → 표지 보존·lock_owned·감시기 미기동·POST 0, 이후 새 배치·새 승인도 거절 |
| 변조 | 기록 해시·NULL/누락 필드 6종·승인 60분 초과/필드 누락·RUN-LOCK·원점 hold·원점 설정·인계 기록 바이트·인계 감시 사양 제거·인계 표지 삭제·adopt 이전 배치 |
| 조건 | 기록 뒤 새 차단·HOLD 와 연결 안 되는 계획 사유 차단·계획 밖 사유·루트 error 없는 러너 차단·새 주문·보유·미결·정리·실행 정지/변경·NULL·유효 임대·다른 프로세스·이전 감시 생존·같은 product boot·시계 6초·만료 |
| 최초 부여 직전 | 새 차단·다른 프로세스·임대·새 주문·인계 이력 변조·/proc 권한 오류·만료 2초 전·실행 변경 → 부여 0 무임대 보류(`TRANSITION_NOT_ADMITTED`) |
| 재전환 | 전환 배치가 다음 배포로 HOLD 된 뒤 transition·handover 둘 다 거절, r9 의 handover→handover 거절 유지, 승인 인자 혼용 거절 |
| 단위 | 실제 운영 인계 소비 기록 발췌([fixture](fixtures/handover-consumed-20261203-r1.from-read.json), 12-03 16:02 읽기 원문의 `handover_consumed`)가 r8a 스키마 그대로 표지 이름 유도·spec 형식과 맞음, 차단 이름 시각 해석, spec/설정/명령줄/manifest |

재현: `python -I -B -X utf8 check.py <새 회차 이름>` (기존 회차를 덮어쓰지 않는다). 수정 전 모형 반례 보존: [probe-before.counterexamples.json](runs/pass1/probe-before.counterexamples.json).

## 잔여 경합·한계

1. pregrant 확인과 최초 임대 POST 사이, 서버 계좌 잠금 밖의 사용자 동시 조작 경합은 r8a 와 같이 남는다.
2. 실제 r1(운영 handover 배치)이 계획 HOLD 된 뒤의 표지 폴더·hold 파일 모양은 아직 관측하지 않았다. 이 시험의 HOLD 뒤 모양은 합성이며, 운영 전환 전 총괄이 실제 바이트로 전환 기록을 만들 때 위 판정이 그대로 통과하는지 읽기 전용으로 확인해야 한다(특히 새 차단 파일 수·BLOCKED-RUNNER 유무·hold→차단 시각 간격 60초 이내).
3. 시험의 인계 배치는 r9 사본(handover.py 바이트 동일, cont_monitor 는 transition 분기만 추가)으로 만든다. 운영 r1 은 r8a 이므로 파일 모양은 같다고 보지만, 이것도 2의 실제 읽기로 확정한다.
4. 차단 파일에는 배치 필드가 없어 배치 연결은 시각 순서로만 한다.
5. 전환 pregrant 거절은 lease_keeper 를 바꾸지 않으려고 `HANDOVER_PREGRANT_REFUSED` 이름을 공유한다(조건 목록으로 구분).
6. 상한 도달·소비 실패 뒤 진행은 별도 사용자 결정(B안 포함)이며 자동 경로가 없다.
