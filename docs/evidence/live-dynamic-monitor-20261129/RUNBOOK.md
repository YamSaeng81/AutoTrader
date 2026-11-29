# LIVE#215·DYNAMIC#94 운영 반영 절차 (Codex 단일 실행자용)

설계와 한계는 [README](README.md)에 있다. 아래 각 단계는 **명령 / 기대 / 멈춤 / 보고** 순서로 적었다. 명령을 요약에서 다시 만들지 말고 이 폴더의 원문과 `SHA256SUMS`로 확인한다. 모든 단계는 1회만 실행하며 재전송·재시도하지 않는다.

## 0. 선행 조건 (모두 충족 전에는 1단계로 가지 않는다)

| 확인 | 기대 | 멈춤 |
|---|---|---|
| ETH 순차 시험 `read_status.py`(eth-strategy-coldstart 폴더) | `final.status=COMPLETE`, `error=null`, 모든 사례 gate PASS·cash 일치 | 진행 중, error, 미확정 |
| 다른 운영 실행자·예약 | 이 세션 외 주문 실행자 0, 서버 batch/observer 프로세스 0 | 하나라도 있음 |
| 사용자 승인 범위 | 누적 5만 원 한도, #215·#94 시작 승인 유지 | 변경·보류 지시 |

보고: ETH 인계 합계 `total_gross_buy_cost_including_prior` 값을 적는다. 이하 이 값을 `H`라 한다.

## 1. 원문 해시 대조

- 명령: `sha256sum -c SHA256SUMS` (이 폴더)
- 기대: 전부 OK. `gate_check.py`=feaef6a8…, `recovery-gate-v4.sql`=ecc0faa3…(기존 고정 사본과 같음)
- 멈춤: 하나라도 FAILED

## 2. 실행 설정 작성

`run-config.example.json`을 복사해 `run-config.json`을 만든다. 이 파일은 커밋하지 않아도 되며, 실행 뒤 해시를 보고에 적는다.

- `batch_name`: `live-dynamic-20261129-r1` (이미 쓴 이름은 서버가 거절한다. 다음 회차는 r2)
- `cases` 순서: **권장은 LIVE 다음 DYNAMIC.** LIVE를 먼저 두는 이유는 제품 1회 제한이 있어 위험이 낮기 때문이다.
  - LIVE: `session_budget` `"5600"` 고정, `observe_seconds` 600~14400, `no_decision_grace_seconds` 480 권장
  - DYNAMIC: `observe_seconds` 600~43200, `no_decision_grace_seconds` 4200 권장(H1 한 봉보다 길게)
- DYNAMIC `session_budget` ≤ `50000 − H − 5600`(LIVE 예약). 5,600의 배수로 내림한다. 예: H=15,456.93이면 최대 28,943.07 → `"28000"`(5건). 감시기는 남은 한도를 다시 계산해 이보다 크면 시작 전에 거절한다.
- `not_after_epoch`: 전송 시각부터 12시간 안의 UTC epoch 숫자
- `backend_started_at`: 서버 `docker inspect --format '{{.State.StartedAt}}' autotrader-backend-1` 실제 값. 재기동이 있었다면 바뀐 값을 쓰고 보고한다.
- `allow_emergency_escalation`: `true` 권장. 정지가 60초 안에 확인되지 않을 때 DYNAMIC 비상 정지를 1회 보낸다. `false`면 미완료로 두고 사람이 처리한다.

## 3. dry-run

- 명령: `python -I launch.py`
- 기대: 8파일 해시가 `SHA256SUMS`와 같고 네트워크 호출은 없다.
- 멈춤: CRLF 또는 고정 사본 불일치 오류

## 4. 전송·점검·시작 (1회)

- 명령: `python -I launch.py --send`
- 서버 동작 순서:
  1. 폴더가 이미 있으면 거절한다.
  2. ETH `final.json`이 없거나 `error.json`이 있으면 거절한다.
  3. 해시를 검증하고 파일을 쓴다.
  4. 읽기 전용 SQL 점검: 두 대상이 CREATED·계약 일치·주문 0인지 보고, 장부·사전 읽기·판단 요약 SQL이 파싱되는지 확인한다.
  5. runner를 분리 실행한다.
- 기대 출력:
  - `probe.targets` = LIVE와 DYNAMIC 모두 `{"status":"CREATED","contract_ok":true,"orders":0}`
  - `probe.unresolved=0`, `foreign_buys=0`, `real_running=[]`
  - `probe.confirmed_total` = H
  - `handoff.ok=true`, `pid`가 있고 `child_rc=null`
- 멈춤(재전송 금지, 원문 보존):
  - `SQL_PROBE_FAILED_NO_RUN`, `TARGETS_NOT_CREATED_EMPTY_NO_RUN`, `PREDECESSOR_NOT_FINAL_NO_LAUNCH`
  - `handoff.ok=false`
  - `error`가 있음
  - 전송 rc≠0 또는 stderr가 비어 있지 않음
- 보고: 폴더, PID, 인계 합계, 점검 결과, 출력 해시

## 5. 관측 중 읽기

- 명령: `python -I read_status.py live-dynamic-20261129-r1` (읽기 전용, 필요할 때만)
- 기대:
  - `phase.phase=OBSERVING`이고, 해당 사례가 `status=RUNNING`이며 `start_sent=true`
  - `blocked=[]`, `ledger.worst_total + 5600 ≤ 50000`
  - DYNAMIC은 매수 횟수가 늘 수 있다(정상)
- 멈춤·보고 즉시: `blocked`에 항목이 생김, `observer_error`, `watchdog_fired`, `emergency_sent=true`, `ledger.unresolved`가 계속 남음
- **중단이 필요하면:** 서버 `~/work-batches/<batch_name>/CANCEL` 빈 파일 1개를 만든다. 감시기는 `OPERATOR_CANCEL`로 정상 정지 절차를 밟고, runner는 뒤 사례를 시작하지 않는다. API로 직접 정지하지 않는다(중복 정지·대조 누락 방지).

## 6. 종료 판정

| 결과 | 뜻 | 다음 |
|---|---|---|
| 사례 `final.status=COMPLETE` | STOPPED, 게이트 PASS, 매매 코인 잔량 0, 보유 목록 불변, 현금 대조 일치, 장부 미확정 0 | 다음 사례 자동 진행 |
| `REVIEW_REQUIRED` | 위반 사유 또는 대조 불일치. `BLOCKED-*` 생성 | 뒤 사례 자동 중단. 해당 주문·잔량을 따로 읽고 사람이 판단 |
| `NOT_STARTED` | 시작이 확인되지 않음, 주문 0 | 순차 중단. 시작 응답 원문 확인 |
| `error.json` INCOMPLETE | 감시 실패. 정지 1회는 시도함 | 세션 상태·잔량을 따로 읽고 사람 확인. 재실행 금지 |
| runner `final.json` COMPLETE | 모든 사례 COMPLETE | 7단계 |

## 7. 결과표

- 명령: 각 사례의 `observer-output/final.json`을 회수한 뒤 `python -I results.py <폴더> <final.json>...`
- 기대: `RESULTS.md`·`results.json`. 확정 손익은 COMPLETE·현금 일치 사례만 들어가고, 외부 직접 왕복은 별도 줄이다.
- 보고: 세션별 행, 누적 확정 비용, 남은 한도. 결과는 현재 계획 첫머리에 한 줄과 근거 링크로 남긴다.

## 금지

- 세션 생성·재생성, 전략/위험 설정 변경, SID203·PAPER 세션 변경
- 같은 batch_name 재실행, 정지/시작 재전송
- BLOCKED가 있는 상태에서 새 회차 시작
- 외부 직접 주문 결과를 앱 전략 근거에 합산
