# 계획 배포 뒤 감시 인계 — 현행 반례와 인계 절차 설계(제출, 운영0)

작성 12-03 Claude. 지시: [CLAUDE_NEXT](../execguard-final-20261203/CLAUDE_NEXT.md). **운영 읽기·배포·프로세스 종료·시작/정지·임대·주문 0.** 현재 실제 r3(`pair94-cont-20261202-r2`, 핀 `a1d5895c`)의 파일·잠금·임대·세션은 건드리지 않았다. 감시 r6 고정본(`monitor-r6`, manifest 해시 `362267c9…` 재확인)은 읽기 전용으로 import만 했다(바이트코드 미생성, git 변경 0). 제품·운영 스크립트 변경 0, CLI 안내(§3)는 이번에 구현하지 않았다.

## 1. 현행 반례 — 계획 재기동 뒤 승계할 경로가 없다

[test_handover_gap.py](test_handover_gap.py) 4/4 통과([출력](gap-tests.stderr.txt)). r6 실제 `cr.main → cr.run → cm.main/cm.watchdog → lease_keeper`를 r6 시험 대역으로 돌렸다. 거절 전후로 잠금·차단·ADOPT 표지·현재 배치 파일 해시가 같고 제어·임대 POST가 0인지도 확인했다.

| 장면 | 시도 | 결과(실패 조건, 정확히 이것만) |
|---|---|---|
| r3 생존·임대 유효 | 새 adopt | `ADOPT_PRECONDITION_FAILED`: continuous_lock_absent·no_other_control_process·no_valid_lease_held·predecessor_closed·session_not_adopted_before |
| 〃 | takeover | `TAKEOVER_PRECONDITION_FAILED`: predecessor_processes_dead |
| 계획 재기동(이미지·기동·제품 boot 변경, 임대 소실) | — | 정지 POST 없이 HOLD. boot가 먼저 보이면 `LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED`, docker 핀이 먼저 보이면 `PIN_CHANGED`. BLOCKED 1개, out/error.json만 있고 final은 없음, #94 RUNNING 유지, 재기동 뒤 임대 POST 0 |
| HOLD 뒤 전부 종료, 새 핀 | 새 adopt | continuous_blocks_clear·continuous_lock_absent·predecessor_closed(`RAN_NOT_CLOSED:`)·session_not_adopted_before |
| 〃 | takeover | predecessor_no_stop_or_unknown_start(hold.json·error.json) |
| 〃 | start | dyn94_stopped_real_settled·predecessor_final_complete_gate_pass |
| 〃 | 이전 핀 그대로 adopt | `RUNTIME_PIN_MISMATCH`(잠금 전) |

추가로 확인한 점:
- **`predecessor_closed`는 프로세스가 모두 죽어도 실패한다.** 배치 루트의 final/error는 러너만 쓴다. 실제 r3 러너(282298)는 사용자의 Ctrl+C로 이미 끝났다. `KeyboardInterrupt`는 `except Exception`에 잡히지 않으므로 루트 error.json이 남지 않는다. 이 관측은 코드 경로에서 추론한 것이고 실제 서버 파일은 읽지 않았다.
- 거절은 모두 기대 결과다. 잠금·표지를 지우거나 과거 final/phase를 위조하면 이 거절을 우회할 수 있다는 뜻이며, 그 방법은 쓰지 않는다.
- 재기동 뒤에는 제품 임대가 없으므로 #94 신규 매수가 막힌다(제품 무임대 관문). 매도·보호 청산은 허용된다.

## 2. 인계 절차 설계(새 모드 `handover`, 미구현·운영 등록 0)

판정 규칙은 [handover_model.py](handover_model.py)의 순수 함수로 적었다. 이 파일은 운영에서 실행할 수 없다(서버 경로·API 없음). [test_handover_model.py](test_handover_model.py) 30/30 통과([출력](model-tests.stderr.txt)). 각 거절 시험은 실패 조건 목록이 정확히 그 항목만인지 본다.

입력은 세 가지다. ① Codex가 배포 뒤 고정하는 **인계 기록**(`pair94-planned-handover/1`), ② 사용자의 **1회 승인**(`…-operator-approval/1`, 기록 해시에 묶임), ③ 실행 순간의 **읽기 관측**(기존 adopt와 같은 읽기: ADOPT_SQL·임대 GET·control_procs·kernel boot·docker 핀·block 디렉터리 목록).

### 한 장 요약 — 수용하는 것과 여전히 거절하는 것

| 구분 | 수용(모두 충족) | 여전히 거절(하나라도) |
|---|---|---|
| 배포 기록 | old/new 제품·이미지·기동 시각·제품 boot·감시 핀이 고정돼 있음. old = 이전 감시 설정. 현재 docker 값 = new(재시작 0). 제품 boot = new ≠ old. kernel boot 불변. 승계 패키지 핀 = new 감시 manifest | new와 다른 이미지·재시작 수 1 이상·kernel 재부팅·boot 불변·검토하지 않은 감시 핀 |
| 이전 감시 종료 원인 | hold.json 사유가 **정확히** `PIN_CHANGED`·`WATCHDOG_PIN_CHANGED`·`LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED`·`LEASE_HALTED_SUPERVISION_LEASE_BOOT_MISMATCH` 중 하나이고 배포 시간 창 안에서 생김. hold/error 바이트가 기록과 같음 | 명시 중단·실행 변경/확인 불가·대조 불일치·정산 미해결·감시 상실·제어 응답 불명·다른 임대 보유자·창 밖 HOLD. 출력 폴더의 sent-stop·sent-emergency-stop·cancel-start·watchdog-fired·final, `stop_sent_by_this_monitor=true` |
| 프로세스·임대 | 기록한 러너·주감시·보조 감시 PID가 모두 죽음. 다른 제어 프로세스 0. 임대 GET 형식 일치·유효 임대 0 | 이전 감시 중 하나라도 생존, 다른 실행 존재, 새 임대가 이미 유효, 임대 형식 불명 |
| 잠금·차단 | RUN-LOCK이 기록 해시 그대로이고 이전 배치의 adopt 잠금(같은 started_epoch). ADOPT 표지 = 이 실행. BLOCKED-* 집합이 기록과 정확히 같고, 사유가 `HOLD_NO_LEASE:<그 사유>` 1개(+러너 `OBSERVER_UNCONFIRMED_FINAL` 선택) | 기록에 없는 새 BLOCKED·알 수 없는 파일·지워진 차단·바뀐 잠금·다른 실행의 ADOPT 표지 |
| 실행·보유 | 같은 started_epoch의 #94 RUNNING REAL. 미결·회계 대기·보유·정리 대기 0. 주문 ID = 기록. #215 미실행·#203 REAL | **보유 1 이상은 이번 최소 절차에서 거절.** 사용자 재시작(다른 epoch)·기록 뒤 새 주문 |
| 승인·1회성 | 승인 해시 = 기록 해시. 승인 시각이 HOLD 이후이고 유효 60분 이내이며 미소비 | 다른 기록의 승인·만료·HOLD 이전 승인·재사용. 같은 (이전 배치, 실행)의 두 번째 인계 |

**잠금 의미 보존:** 기존 RUN-LOCK·BLOCKED-*·ADOPT-*는 지우지도 고쳐 쓰지도 않는다. 수용 뒤 `HANDOVER-<이전 배치>-DYNAMIC-94-<epoch>` → `HANDOVER-APPROVAL-<승인 해시>` 순서로 O_EXCL 표지만 새로 만든다. 새 보유자와 이전 잠금 해시는 인계 표지 안에 적는다. 그래서:
- RUN-LOCK·BLOCKED가 남아 있으므로 start·adopt는 계속 거절된다.
- 잠금 이름이 새 배치가 아니므로 takeover도 거절된다.
- 같은 인계를 동시에 두 번 실행하면 하나만 통과한다(스레드 2개 시험). 새 승인을 받아도 같은 실행의 두 번째 인계는 거절된다.

block 디렉터리를 새로 만들거나 takeover 조건을 완화하지 않는다.

**임대 부여:** 준비 단계(기록 고정·패키지 배치)는 무임대 상태로 끝난다. 실제 부여는 사용자가 승계 러너를 1회 실행할 때만 일어나고, 기존 adopt와 같은 감시기 조건(무보유·조용함·대조·한도·주/보조 건강)을 거친다. 실패하면 무임대 보류(정지 0)다.

### 운영 순서(제안)
1. Codex: 배포 전에 old 값을 고정하고, 배포 창 시작과 끝을 기록한다.
2. 배포를 한다.
3. 실제 r3의 HOLD를 확인한다. 이 절차에서는 프로세스를 종료하지 않는다. 계획 재기동이면 감시기가 스스로 끝나야 한다. 남아 있으면 거절하고 검토한다.
4. Codex: 인계 기록을 고정한다(hold/error·잠금·차단·ADOPT 해시, PID, 주문 ID, new 값).
5. 사용자: 기록 해시에 승인한다.
6. 사용자: 승계 러너를 1회 실행한다.

## 3. 남은 정책 결정(총괄·사용자)

- **D1 구현 위치:** `cont_runner`에 `handover` 모드를 추가해 r7로 재고정할지, 별도 러너로 둘지. 어느 쪽이든 b2da889c와 감시 manifest 재고정, 재검증이 필요하다.
- **D2 승인 유효시간:** 모형은 60분 상한이다.
- **D3 재기동 중 읽기 공백이 먼저 보인 HOLD:** `PIN_CHANGED_BEFORE_STOP:CAP_READ_STALE`처럼 다른 사유 뒤에 핀 재확인으로 HOLD가 된 경우다. 최소안은 거절하지만, 실제 재기동에서 흔히 생길 수 있다. 받기로 하면 어떤 접미 사유를 받을지 정확히 정해야 한다.
- **D4 연쇄 인계:** 인계 배치가 다시 HOLD될 때의 다음 인계. 최소안은 이전 배치가 adopt 잠금일 때만 받는다(`run_lock.mode == 'adopt'`). 연쇄를 허용하려면 RUN-LOCK + HANDOVER 표지 사슬을 검증하는 규칙이 더 필요하다.
- **D5 보유 중 인계:** 최소안은 거절한다. 허용하려면 이전 감시가 정한 보유 청산 책임을 새 감시가 넘겨받는 계약이 별도로 필요하다.
- **D6 배포 시점:** 실제 r3 운용 중에 배포하면 위 순서대로 HOLD가 생긴다. 승계 구현이 수용되기 전에 배포하면 #94는 무임대 차단 상태로 남는다(현행 반례와 같다).

## 파일

| 파일 | 내용 |
|---|---|
| test_handover_gap.py · gap-tests.std*.txt | §1 현행 반례(r6 고정본 import) |
| handover_model.py · test_handover_model.py · model-tests.std*.txt | §2 판정 모형과 시험 |
| SHA256SUMS | 이 폴더 파일 해시 |
