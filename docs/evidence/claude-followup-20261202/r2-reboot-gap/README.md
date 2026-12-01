# R2 — 재부팅/재기동 공백 설계 제출 (구현·서비스 등록 0)

지시: [후속 지시 R2](../../review-claude-overnight-20261202/CLAUDE.md), 반례: [REVIEW §3 R2](../../review-claude-overnight-20261202/REVIEW.md).
운영 SSH·DB·계좌·주문·설정·배포 0. 제품 코드는 바꾸지 않았다. 아래 "모형"은 설계 규칙의 대역 실행이며 제품 구현이 아니다.

## 1. 문제

- 제품 `DynamicTradingService.tick()`은 기동 50초 뒤부터 `findByStatus("RUNNING")`으로 #94를 이어 돌린다(46e78907 `DynamicTradingService.java:826-828`).
- 감시기·보조 감시는 OS 재부팅에 살아남지 않는다. 연속 후보는 새 기동 시각 핀 때문에 인수·제어도 거절한다.
- 그래서 재부팅부터 사람 확인까지 #94는 **감시 없이 신규 매수를 할 수 있다**. 5만원 한도는 유지되지만 감시 지속성 관문은 아니다.
- 서비스(systemd 등)를 자동 재시작해도 backend가 감시기보다 먼저 매수하지 않는다는 보장이 없다. **기동 순서만으로 공백 0을 주장하지 않는다.**

## 2. 권고 최소안 — 제품 lease 관문(94 신규 매수만) + 독립 감시 인수

공백을 닫는 쪽은 **제품**이다. 감시기가 아무리 빨리 떠도 backend가 먼저 뜨는 구간이 남기 때문이다.

| 구성 | 내용 |
|---|---|
| 제품 boot_id | backend 기동마다 새 임의값(UUID). 이전 값을 다시 쓰지 않는다. 읽기 GET에 노출(감시기 확인용) |
| lease 행 | `(session_kind, session_id)` 1행: holder, product_boot_id, pin_hash, expires_at(DB `now()` 기준), heartbeat_at. 새 마이그레이션 1개 |
| 판정 위치 | `CapitalReservationService.reserveForBuy` **①-4 시험 누적 한도 바로 뒤 ①-5**. 계좌 잠금 안이라 LIVE·DYNAMIC 모든 실자금 매수가 지나고 동시 승인이 직렬화된다 |
| 판정 | lease 회원(설정 `DYNAMIC:94`)의 신규 BUY 예약만. 행 없음 / boot_id 불일치 / pin_hash 불일치 / 만료 → 거절 코드 `SUPERVISION_LEASE_*` |
| 갱신 API | `POST /api/v1/dynamic-sessions/94/supervision-lease` {holder, productBootId, pinHash, ttlSeconds≤120}. 첫 부여는 UNKNOWN 주문·미정산이 있으면 보류. 다른 holder의 살아 있는 lease 탈취 거절 |
| 바꾸지 않는 것 | 매도·보호 청산(SL/TP/시간)·정지·정리, #203(회원 아님), 5만원 한도(①-4가 먼저), 기존 중복 매수 차단 |
| 만료 효과 | **신규 매수 거절만**. 세션 정지·청산하지 않는다(정지 API는 보유를 시장가 청산 — 감시 상실을 청산으로 바꾸지 않음) |

이 조합에서:

- **재부팅·backend 재기동 직후 #94 신규 매수 0**: 옛 lease는 boot_id가 달라 TTL이 남아도 무효다(모형 `test_reboot_within_ttl_previous_boot_lease_rejected`). 서비스 기동 순서와 무관하다.
- **감시 프로세스 둘 다 소실(재부팅 아님)**: 공백 상한은 TTL이다(권고 90초, 상한 120초). 0이 아니다. 기존 감시기의 `WATCHDOG_LOST`·보조 감시 정지는 그대로 남는다.
- backend만 재기동되고 감시기가 살아 있으면 옛 boot_id 갱신이 거절된다. 감시기는 제품의 현재 boot_id를 다시 읽어 맞추지 않는다. 기존 `PIN_CHANGED` 경로로 간다.

## 3. 감시기 부팅 인수 순서 (cont_runner 추가분)

순서가 바뀌면 거절한다. 어느 단계든 실패하면 **lease 미부여 = 제품이 매수를 계속 막는 상태**로 남는다. 제어 POST 0.

1. **커널 boot_id**(`/proc/sys/kernel/random/boot_id`)를 읽는다. `RUN-LOCK`·`TAKEOVER-*`·`BLOCKED-*` 등 표지에는 만든 부팅의 커널 boot_id를 같이 기록한다. **다른 부팅의 표지는 인수 근거로 쓰지 않는다.** 지우지도 않고 사람 확인으로 넘긴다.
2. **핀 재검증**은 두 부류로 나눈다.
   - 불변 핀: git·backend/frontend 이미지 ID. 고정 출처와 같아야 한다.
   - 기동 핀: StartedAt·RestartCount. 재부팅 뒤 반드시 바뀌므로 새 값을 **새 부팅 기록 파일**(커널 boot_id·제품 boot_id·StartedAt 나노초·읽은 시각)에 1회 기록한다.
   - 읽기 실패는 불일치다.
   - 최소안에서는 새 기동 핀 수용을 사람(Codex) 검토 1회로 둔다. 자동 수용은 §6 선택지 B.
3. **제품 boot_id**를 GET으로 읽는다. 2의 기록과 같은 기동인지 확인한다(StartedAt 이후 생성).
4. **UNKNOWN 주문·미정산**(진행 중 주문·회계 대기·매도 미반영·정리 대기)이 있으면 보류한다. 정해진 창(권고 600초, 기존 `TAKEOVER_SETTLE_SECONDS`와 같음) 동안 다시 본다. 끝나도 남으면 보류인 채로 끝낸다. 기존 인수 거절은 정지 1회였지만, lease 아래에서는 매수가 이미 막혀 있으므로 정지하지 않는 쪽을 권고한다(**결정점 1**).
5. **허용된 기동 후 대조**: R1 규칙(조용하지 않으면 전체 DEFERRED)으로 현금·잔량·#203 BTC 장부를 대조한다.
   - MATCH일 때만 다음 단계로 간다.
   - DEFERRED면 재시도한다.
   - MISMATCH면 lease를 주지 않고 차단 표지를 남긴다. 자동 정지(청산)를 할지는 **결정점 2**다. 매수는 이미 막혀 있다.
6. lease를 부여받는다(TTL 90초).
   - 30초마다 갱신한다(heartbeat). 갱신에는 부여받은 boot_id만 쓴다.
   - 갱신 실패는 기존 정지 사유와 별도로 경보를 남긴다.
   - 3회 연속 실패하면 감시기 `WATCHDOG_LOST`와 같은 등급으로 본다(**결정점 3**).

## 4. 서비스·권한 — 미확정

현재 서버에서 아래를 쓸 수 있는지 **확인하지 않았다**. 확인 전까지 쓸 수 있다고 쓰지 않는다.

- `systemd --user` 사용 가능 여부, `loginctl enable-linger` 권한, cron `@reboot` 사용 가능 여부.
- docker 그룹 권한으로 감시기가 `docker inspect`를 계속 읽을 수 있는지(기존 핀 읽기와 같은 권한).
- 커널 boot_id 읽기 권한(일반 사용자 읽기 가능이 보통이나 이 서버에서 미확인).

서비스 원문 초안(등록하지 않음, 검토용):

```ini
# ~/.config/systemd/user/pair94-boot-takeover.service — 초안, 미등록
[Unit]
Description=pair94 boot takeover (lease grant only after pin/boot/reconcile checks)
After=default.target
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I %h/work-batches/pair94-boot/cont_runner.py --boot-takeover %h/work-batches/pair94-boot/run-config.json
# 재시도 없음 — 실패하면 lease 미부여(매수 0) 상태로 남고 사람 확인
Restart=no
```

이 서비스가 없어도 §2 관문만으로 재부팅 뒤 신규 매수는 0이다. 서비스는 **재개 자동화**를 위한 것이지 안전 조건이 아니다.

## 5. 대역 실행 자료

**모형** `lease_model.py`·`test_lease_model.py`. 외부 호출 0, `python -I test_lease_model.py`.

| 회차 | 결과 | 구분 |
|---|---|---|
| [r1](runs/lease-model-r1.txt) | 20건 중 실패 1 | **모형 결함**: TTL 형 검사가 `isinstance(ttl,int)`라 `True`를 받음. 제품 구현 때도 같은 함정(JSON boolean→정수)을 시험해야 함 |
| [r2](runs/lease-model-r2.txt) | **20/20** | `type(ttl) is int` |

다루는 경계:

- **부팅 순서**: backend 선기동 동안 매수 0·매도 허용. TTL 안 재부팅도 거절. backend만 재기동되면 생존 감시기도 갱신 거절. 새 부팅 검증 뒤 재개.
- **감시 유실**: 두 프로세스가 소실되면 TTL 뒤 매수가 거절되고 정지 POST는 0. TTL 안 1건은 가능하다(설계 한계로 명시). 정상 heartbeat로 유지된다. 다른 holder 탈취는 거절된다.
- **옛 표지**: 다른 부팅의 RUN-LOCK·TAKEOVER 표지로는 인수하지 않는다. 위조 boot_id·TTL 초과·boolean TTL은 거절된다.
- **핀 불일치**: 감시기 불일치·읽기 실패 시 lease 0·제어 0. 다른 빌드로 재배포되면 pin_hash 불일치로 보류된다.
- **UNKNOWN/미정산**: UNKNOWN 주문은 보류(정지 0). 미정산은 보류 뒤 정산되면 부여. 기동 후 대조 DEFERRED는 보류 뒤 MATCH면 부여. MISMATCH는 보류(정지 0).
- **불변 항목**: #203 영향 0, lease가 있어도 5만원 한도 우선, 회원 밖 lease 거절.

**한계**: 모형은 규칙끼리 모순이 없는지만 본다. 제품 트랜잭션·잠금·마이그레이션·실제 재부팅·systemd 동작은 증명하지 않는다.

## 6. 새 HISTORY_SQL — 고정 V96 격리 로컬 PG 1묶음

[history-sql-pg/](history-sql-pg/):

- 46e78907의 V1~V96 마이그레이션 95개를 일회용 컨테이너 `claude-histsql-20261202`(`--network none`, timescale/timescaledb:latest-pg15 `b2618032…`)에 순서대로 적용했다. 오류는 0, 해시 목록은 `migrations-46e78907.sha256`이다.
- 후보 `cont_runner.py`(`392651255a4c…`)에서 SQL을 **바이트 그대로** 꺼내(`e6f05477…`) 13개 경우를 각각 BEGIN…ROLLBACK으로 1회 실행했다.
- 실행 뒤 표는 비어 있음을 확인했고 컨테이너는 삭제했다. 운영 DB·기존 로컬 DB(`crypto-auto-trader-db-1`)는 건드리지 않았다.
- 원문: [history-sql-r1.json](history-sql-pg/history-sql-r1.json).

| 경우 | 시작 DB 조건 | 판정 |
|---|---|---|
| 전부 0 | 통과 | 정상 |
| 진행 중 주문·UNKNOWN 주문·회계 대기·CLOSING 포지션·정리 미완 | 각각 거절 | 정상(잔여를 셈) |
| started_at NULL | 거절 | 정상 |
| #94 행 없음 / #203 행 없음 | 거절 | 정상 |
| #215 RUNNING | 거절 | 정상 |
| #215 행 없음 | 통과 | 실행할 세션이 없으므로 수용 가능(기록만) |
| **position.status NULL** | **통과** | **결함 후보**: V96에서 `position.status`는 NULL 허용·CHECK 없음. `IN ('OPEN','CLOSING')`가 NULL을 미결 0으로 센다 |
| **목록 밖 주문 상태**(예: `PARTIALLY_FILLED`) | **통과** | **결함 후보**: 상태가 자유 문자열(CHECK 없음)인데 진행 중 목록에 없는 값을 미결 0으로 센다 |

문법·열·표 이름은 V96에서 확인됐다. `fill_accounting_pending`은 NOT NULL(default false)이라 그 NULL 경계는 성립하지 않는다.

수정 SQL 후보(**미실행**, 1묶음 제한을 지켜 재실행하지 않았다). 닫힌 목록을 "종결이 아닌 것 전부"로 뒤집는 방식이다.

```sql
'active',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94 AND state NOT IN ('FILLED','CANCELLED','FAILED')),
'open_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND (status IS NULL OR status <> 'CLOSED')),
```

실제 운영에 NULL·목록 밖 값이 있는지는 미확인이다. 첫 운영 실행을 문법 시험으로 쓰지 않는다는 지시는 이 1묶음으로 충족하고, 수정본의 시험은 Codex 검토 뒤 1회로 둔다.

## 7. Codex 검토용 구현 범위 (최소)

| 순서 | 범위 | 파일(예상) |
|---|---|---|
| 1 | `SupervisionLease` 설정(`trading.supervision-lease.members`, 비면 비활성 = 기존 동작). 하나라도 있으면 전부 필요(TrialCostCap과 같은 규칙) | 새 클래스 1 |
| 2 | 제품 boot_id(기동 시 UUID, 메모리) + 읽기 GET 노출 | 기존 상태 GET 1곳 |
| 3 | `supervision_lease` 표 마이그레이션 V97 | 새 SQL 1 |
| 4 | `reserveForBuy` ①-5 판정 + 거절 코드 | `CapitalReservationService` 1곳 |
| 5 | 갱신 POST(94만, holder/boot/pin/TTL 형 검사, 첫 부여 UNKNOWN·미정산 보류) + `safe_api` 허용 경로 1개 추가 | 컨트롤러 1, 서비스 1 |
| 6 | 감시기: 부팅 인수 순서(§3), 표지에 커널 boot_id, heartbeat 갱신 | cont_runner·cont_monitor 사본 |
| 시험 | 재기동 직후 거절, TTL 만료 거절, 옛 boot 거절, 매도·정지·#203 무영향, 한도 우선, boolean/초과 TTL 거절, 동시 예약 직렬화 | 제품 시험 1~2 |

**결정점**(Codex):

1. 인수 보류(UNKNOWN·미정산)를 정지 1회에서 "정지 없이 보류"로 바꿀지
2. 기동 후 대조 MISMATCH 때 자동 정지 여부
3. lease 갱신 연속 실패를 감시 상실로 볼 횟수
4. TTL 90초 수용 여부(감시 소실 시 공백 상한)

**선택지 B**(최소안 밖): 불변 핀만 맞으면 새 StartedAt을 자동 수용해 무인 재개한다. 서비스 등록과 서버 권한 확인이 선행이며, 이번에 만들지 않았다.

`strategy_profitability_proven=false`.
