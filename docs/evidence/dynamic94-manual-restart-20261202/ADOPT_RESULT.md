# 사용자 직접 시작 #94 명시 인수(adopt-r1) — 제출

12-02 Claude 로컬 개발 제출. **운영 읽기·설정·재기동·임대 부여·시작/정지·주문은 하지 않았다.** 제품 SHA 48f44109 불변, 감시 실행 원문만 바뀌었다. 체크섬은 [SHA256SUMS-adopt-r1](SHA256SUMS-adopt-r1).

## 1. 결론

- 기존 start/takeover로는 현재 #94를 정당하게 인수할 수 없다. 이 점을 반례 5건으로 고정했고 기점 monitor-r2 사본과 새 사본에서 결과가 같다([기점](adopt-runs/base-r2-test_existing_refuse.log)/[새 사본](adopt-runs/final-test_existing_refuse.log)).
  - start: `HISTORY_NOT_CLOSED`(dyn94_stopped_real_settled=false)이며 재시작 요청 0. 감시기 arm도 `INITIAL_TARGET_NOT_STOPPED_EMPTY`로 막힌다.
  - takeover: 준비만 된 r1에서는 armed 이력·pid가 없어 `TAKEOVER_PRECONDITION_FAILED`, 12-01 유한 배치에서는 `TAKEOVER_ONLY_FROM_CONTINUOUS_BATCH`로 거절된다. 이력·잠금은 만들지 않는다.
- 새 모드 `adopt`를 [adopt-r1/](adopt-r1/)에 추가했다. 변경한 파일은 `cont_runner.py`와 `cont_monitor.py` 둘뿐이고 나머지 7개 원문은 바이트가 같다. 차분: [runner](adopt-runs/cont_runner.diff), [monitor](adopt-runs/cont_monitor.diff).

## 2. adopt 계약

| 단계 | 조건(하나라도 아니면 거절) | 거절 시 |
|---|---|---|
| 러너 설정 | `mode=adopt`, RUN_KEYS+`adopt.registration_sha256`, manifest 핀, 런타임 핀(Git·이미지·StartedAt·재시작0) | 잠금 전 종료, 제어0 |
| 사전 등록 | `adopt-registration.json`의 해시가 run-config와 같아야 한다. FILL 0, 사용자 직접 시작 명시, DYNAMIC 94 REAL, started_at_kst와 epoch가 정확히 일치해야 하고 관측 시각은 시작 이후여야 한다. 제품 SHA·이미지·StartedAt·재시작0·boot 2개는 run-config와 같아야 한다. 등록 시점 #94 주문 ID와 `adopt-evidence/` 근거 해시도 고정한다 | 잠금 전 종료 |
| 실제 대조(읽기만) | #94 RUNNING/REAL, DB started_epoch=등록값, 활성·회계대기·보유·정리0, 등록 뒤 #94 새 주문0, 215 비실행, 203 REAL, kernel boot와 GET productBootId=등록값, 제품 임대 활성, **유효 임대 없음**, 다른 제어 감시·러너 프로세스0, 직전 배치 미실행 또는 종결, 12-01 차단·잠금 보유자 없음, 연속 차단0, **RUN-LOCK 없음**, 같은 시작의 ADOPT 표지 없음 | `ADOPT_PRECONDITION_FAILED`, history.json에 실패 항목 |
| 잠금 | RUN-LOCK을 새로 만들고 `ADOPT-DYNAMIC-94-<epoch>`를 1회 만든다. 기존 잠금은 넘겨받거나 지우지 않는다 | 차단 표지 |
| 감시기 arm | RUNNING, started=등록값, 무미결·**무보유**(OPEN/CLOSING/상태불명 포지션0), UNKNOWN 주문0, 외부 REAL0, 한도 첫 주문 여유, 기준점 조용함(120초 안), 기준점 시점에 같은 세션·무보유인지 재확인, BTC=#203 장부, KRW locked0 | 무임대 보류(`ADOPT_REFUSED_HOLD_NO_LEASE`), 정지0·부여0 |
| 최초 부여 | 주·보조 감시 heartbeat, DB·한도 신선, 최근 핀 일치일 때만 keeper가 POST | 300초 안에 부여가 없으면 `ADOPT_LEASE_NOT_GRANTED` 보류 |
| 부여 뒤 | 기존 정책 유지: 명시 중단·확정 외부 활동·감시 상실은 정지한다. 갱신 실패만으로는 정지하지 않는다. #203 활동은 사유가 아니다 | — |
| 시작 시각 변경 | 인수한 started_epoch가 바뀌면 `ADOPTED_START_CHANGED` | 부여 전후 모두 정지 없이 보류, 갱신 중단 |

시작·정지·비상정지 POST는 adopt 경로에 없다. 러너는 GET만 보낸다.

## 3. 시험(합성 원천, 외부 호출 차단)

| 시험 | 결과 |
|---|---|
| [test_adopt](adopt-runs/final-test_adopt.log): 실제 `cr.main`→감시기→보조 감시→keeper 대역 | 40/40 |
| [test_existing_refuse](adopt-runs/final-test_existing_refuse.log) | 5/5(기점 5/5) |
| 기존 admission 25·cont 34·lease_keeper 13·r1_quiescent 7·start_pregrant 3 | 전부 통과 |

포함 범위: 정상 인수(제어 POST0, 기준점 뒤 최초 부여, 30~35초 갱신), #203 체결 비오인, 등록 누락·변경·FILL·시각 불일치·핀 불일치·근거 해시, 재시작·새 주문·비RUNNING, kernel/product boot 불일치, 다른 감시 생존·유효 임대·기존 잠금·이전 차단, DB 보유·미결 4종, arm 직전과 기준점 직전의 경쟁(보유 발생·불명 주문·활성 주문·재시작), 조용하지 않음·장부 불일치, 보조 감시 미준비, 임대 거절, 러너 확인 뒤 backend 재기동, 부여 전후 재시작, 중복 인수(잠금을 사람이 지운 경우 포함)·같은 배치 재실행, 가짜 /proc 로 실행 래퍼(조상) 제외·다른 감시 탐지·/proc 불가 거절, 명시 중단·외부 활동·감시 상실 정지, 갱신 실패만으로는 정지하지 않음. 거절 경우에는 모두 부여0·시작0·정지0을 단언한다.

**실패 원문 보존**
- [run1](adopt-runs/test_adopt-run1-FAILED.log) 2건은 시험기 결함이었다. 하나는 Windows cp949 읽기, 다른 하나는 거절된 갱신 요청을 부여로 단언하고 재시작 시점을 기한 뒤로 둔 것이다. 정정 뒤 통과했다.
- 기점 monitor-r2의 기존 시험 2건 실패: [base-r2-results](base-r2-results/). r2가 '부여 전 감시 상실=보류'로 바뀌었는데 옛 기대값이 남아 있었다. 새 사본에서 부여 표지를 두거나 Hold를 기대하도록 정정했다([차분](adopt-runs/test_cont.diff), [차분](adopt-runs/test_lease_keeper.diff)).
- 최종 점검 중 실행 래퍼(`sh -c`)의 명령줄을 다른 제어 프로세스로 오인해 정상 인수까지 거절하는 결함을 찾았다. 러너 조상을 제외하도록 보완하고 가짜 /proc 시험 3건을 추가했다(run5, 40/40). 이 보완으로 cont_runner 해시와 핀이 다시 바뀌었으며 위 값이 최종이다.
- [변이 점검](adopt-runs/mutation-check.txt): 보호 14개를 하나씩 제거했을 때 모두 시험이 잡았다(조상 제외 보완 전 코드 기준이며, 해당 14개 보호 코드는 그 뒤 바뀌지 않았다). M10은 처음에 잡히지 않아 정확한 사유를 단언하는 시험을 추가했다.

## 4. 정책 핀과 운영 의존성

- 새 manifest는 [adopt-r1/policy-manifest.json](adopt-r1/policy-manifest.json)이다(schema `/2`, adopt 정책 포함). **새 review-pin은 `2ecca985fe381af519ac29abeb80704f14eaef16bde6dd20e7373994e11f641a`**이다. 현재 설정된 `0cd03c4a…`로는 `REVIEW_PIN_NOT_MANIFEST_HASH`로 거절되는 것을 확인했다.
- 제품은 `trading.supervision-lease.review-pin`을 기동 때 `@Value`로만 읽는다. 운영 경로에 재설정 API가 없다(48f44109 `SupervisionLease.java`, configure는 시험 전용). 따라서 **재기동 없이 쓸 수 있는 대안은 없다.** 원문을 manifest에서 빼거나 옛 핀을 재사용하는 방법은 쓰지 않는다.
- 후속 운영 의존성(총괄 판정 뒤, 사용자 직접 수행):
  1. `.env`의 `SUPERVISION_LEASE_REVIEW_PIN`을 새 핀으로 바꾸고 backend를 재생성한다. 나머지 임대 3키, 누적 5만원, 선행 9,954.18210375원, 회원 3개, 비회원 거절, TTL90/갱신30/유예900은 바꾸지 않는다.
  2. 새 배포를 인수한다: 이미지·StartedAt·재시작0·새 productBootId·kernel boot_id. productBootId가 바뀌므로 수용값도 새로 받는다.
  3. 재기동 뒤 #94 상태와 started_at을 다시 읽는다. 재기동이 #94 실행에 미치는 영향은 이 작업에서 검증하지 않았다. 사용자가 다시 시작했다면 그 시각이 등록값이다.
  4. 그 값으로 [등록 템플릿](adopt-r1/templates/adopt-registration.TEMPLATE.json)과 [run-config 템플릿](adopt-r1/templates/run-config.adopt.TEMPLATE.json)을 채우고 근거 파일을 `adopt-evidence/`에 둔 뒤 해시를 고정한다. 두 템플릿은 그대로는 `*_PLACEHOLDER_UNFILLED`로 거절된다([확인](adopt-runs/template-rejection-check.txt)).
  5. 사용자가 `python3 -I cont_runner.py`를 1회 실행한다. 준비된 r1 배치는 바꾸지 않고 predecessor로만 참조한다.
- 프런트 표시 변경(다음 작업)이 같은 배포에 묶이면 Git 소스 핀·이미지·StartedAt도 함께 바뀐다. 이 경우 1~4는 그 배포 뒤의 값으로 한 번만 한다.

## 5. 남은 한계

- 실제 서버의 `/proc` 제어 프로세스 표지(cont_/pair_ monitor·runner)는 이름 기준이며 러너 자신과 조상(sh -c 래퍼)은 제외한다. 읽기 관측 `dec-supervised-observe`와는 겹치지 않는다. 그 밖의 오탐은 거절 쪽으로 처리된다.
- OPEN 보유 상태의 신규 인수는 이번 범위가 아니다(arm에서 거절).
- 수익성이나 운용 완료를 주장하지 않는다. 사용자 직접 재시작을 정상 감시 운용으로 기록하지 않는다.
