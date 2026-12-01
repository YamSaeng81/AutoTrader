# 삭제 보호 최종 후보 `c346b585` — 모의 단건 HTTP 계약·DELETED 재시작 차단·격리 PG 확인 (Claude 제출, 운영 0)

[검토 지시](../review-delete-guard-20261201/REVIEW.md)(main `acba06b2`)의 "Claude 다음 작업" 1~4를 한 통합 후보로 마쳤다. 서버 접속·운영 DB·설정·배포·재기동·#203/#94 제어·실제 삭제·외부 메시지/주문 호출은 하지 않았다. 전체 회귀·`next build`·jar·이미지는 지시대로 돌리지 않았다.

## 후보

| 항목 | 값 |
|---|---|
| 브랜치 | `candidate/delete-guard-44ab73de` (push 완료, 원격 = `c346b585cb13216ee46f154fa22a32e501b34ea3`) |
| 커밋 | `115c086f` 시험 먼저 → **`c346b585` 구현(최종 SHA)**. 부모 `5ab4c7b6` ← `8bba0079` ← 운영 고정 `44ab73de` |
| 이번 차이 | `followup-5ab4c7b6-to-c346b585.diff` — 9파일(+821/−20). 제품 6파일: `PaperTradingController`, `SessionDeletionGuard`, `LiveTradingService`, `LiveTradingSessionRepository`(읽기 쿼리 1개), `DynamicTradingService`, `DbResetService`(주석만). 시험 3파일 |
| 운영 기준 전체 | `44ab73de..c346b585` 26파일(+1,788/−144). API 경로·DB 스키마·프런트 제품 코드는 이번에 바꾸지 않았다 |

## 1. 모의 단건 삭제 HTTP 계약 (지시 1)

- 원인: 컨트롤러가 서비스 예외를 `ResponseStatusException`으로 다시 감쌌고, 전역 처리기에는 그 타입 처리가 없어 `Exception → 500`이 됐다.
- 수정: 이 경로만 고쳤다. 재포장을 없애고 전역 처리기의 **기존** 타입으로 보낸다. 전역 처리기 자체는 바꾸지 않았다.
  - 보호(522~587)·STOPPED 아님·청산 대기·OPEN/불명 포지션·미체결 주문 → `IllegalStateException` → **409 `CONFLICT`**
  - 숫자가 아님·1 미만·`long` 범위 초과 → `IllegalArgumentException` → **400 `BAD_REQUEST`**. 경로 변수를 문자열로 받아 직접 해석한다. 종전에는 `abc`가 형 변환 예외로 500이었다
  - 없는 ID → 보호 판정의 새 하위 타입 `PaperSessionNotFoundException`(IllegalArgumentException)을 단건 컨트롤러만 `SessionNotFoundException`으로 바꿈 → **404 `NOT_FOUND`**
  - 정상 → **204**
- 다건 계약은 그대로다(없는 ID 400, 보호·상태 409, 전부 아니면 전무).
- 응답 본문은 기존 `ApiResponse.error(code, message)` 형식이다. 예외 이름·스택·`trace`가 본문에 없음을 시험에서 확인했다.
- 프런트는 axios 비-2xx를 모두 오류 경로로 처리한다(다건 409와 같은 경로). 프런트 제품 변경이 없으므로 기존 화면 47건은 다시 돌리지 않았다.

## 2. LIVE·DYNAMIC DELETED 재시작 차단 (지시 2)

| 경로 | 1차 거절(잠금 전) | 2차 거절(행 잠금 뒤) | 잠금 순서 |
|---|---|---|---|
| LIVE `startSession` | 잠금 없는 상태 읽기(`readStatus`, 네이티브 스칼라 — 엔티티를 관리하지 않음). 계좌 동기화·계좌 잠금·배정 검사 전 | 기존 `lockAndReadStatus` 결과로 다시 판정 | 계좌 → 세션 (종전 그대로) |
| DYNAMIC REAL | 엔티티 상태. `requireAllocation`(동기화·잠금·배정) 전 | `requireAllocation` 안 `refresh` 직후, 배정 검사 전 | 계좌 → 세션 (종전 그대로) |
| DYNAMIC PAPER | 엔티티 상태 | **새로** 세션 행 `lockAndReadStatus` + `refresh` 뒤 다시 판정 | 세션 행만. 이 트랜잭션은 다른 잠금을 더 잡지 않는다 |

- 거절 예외는 각 서비스의 기존 형식을 따른다. LIVE는 `SessionStateException`으로 409를 낸다. DYNAMIC은 `IllegalStateException`이고 컨트롤러가 `INVALID_REQUEST` 본문으로 응답한다(DYNAMIC 컨트롤러의 기존 형식).
- 삭제(`deleteSession`)도 같은 세션 행을 먼저 잠그므로 삭제와 시작은 직렬화된다. 삭제는 계좌 잠금을 잡지 않으므로 새로운 역순 잠금은 없다.
- 거래소 복구 자동 재시작은 `EMERGENCY_STOPPED`만 대상이라 DELETED가 원래 제외된다. 바꾸지 않았다.
- 바꾸지 않은 동작:
  - STOPPED·CREATED 시작(대조 시험 통과)
  - 제한시험(DAILY_SMA20) 최초 시작 규칙(기존 `LimitedTestExchangeRecoveryTest` 4/4)
  - #94 같은 STOPPED DYNAMIC REAL 재시작 경로의 순서(동기화 → 계좌 → 세션 → 배정). DELETED 판정 두 줄만 더했다. 이 경로의 성공 시작은 이번에 따로 시험하지 않았다(PG (f)는 거절 쪽만 확인)

## 3. 격리 PostgreSQL 한 묶음 (지시 3)

- 환경: 로컬 새 컨테이너 `delguard-pg`(`timescale/timescaledb:latest-pg15`, PostgreSQL 15.13, `127.0.0.1:15440`)를 띄웠다. 회차마다 **새 DB**를 만들고 Flyway V1~V96을 적용했다. 시험이 `flyway_schema_history` 최대값 = 96을 단정한다.
- 시험: 실제 Spring 서비스 경로 `DeleteGuardPgTest`. 거래소 주문·계좌 동기화·WebSocket은 대역이다.
- 보호 범위 행은 시험이 만든 합성 행뿐이다. 운영 PAPER 522~587은 조회하지 않았다.
- 끝난 뒤 컨테이너와 DB 3개(`delguard_v96`, `_r2`, `_base`)를 지웠다.

| # | 확인 | 결과 |
|---|---|---|
| (a) | 다른 트랜잭션이 행을 잠근 채 RUNNING으로 전환하는 중 삭제 — LIVE·DYNAMIC·모의 단건 | 셋 다 `pg_stat_activity` 잠금 대기(Lock 대기 1)로 확인했다. 커밋 뒤 RUNNING으로 거절했고 상태는 RUNNING 그대로 |
| (b) | 다건의 뒤 대상(RUNNING·OPEN·CLOSING·PENDING·없는 ID)이 거절될 때 | 앞의 깨끗한 대상 2건과 그 포지션·주문까지 전체 스냅숏이 불변. 거절 뒤 앞 대상 행을 다른 트랜잭션이 `FOR UPDATE NOWAIT`로 잠글 수 있었다(잠금 잔존 0) |
| (c) | 보호 522·587 혼합 | 단건 2건, 다건 `[9721,522]`·`[587,9721]`·`[521,550,588]` 모두 거절·불변. 경계 `[588,521]`은 삭제 |
| (d) | 깨끗한 종료 PAPER 대조군 | 모의 단건·다건(중복 포함)은 물리 삭제. LIVE PAPER STOPPED·DYNAMIC PAPER EMERGENCY_STOPPED는 DELETED. 취소 호출 0 |
| (e) | 다건 잠금 순서 정렬 | 9741을 밖에서 잠근 상태에서 `[9742,9741]` 다건을 보냈다. 다건은 9741을 기다리는 동안 **9742를 잡지 않았다**(NOWAIT 탐침 성공). 역순 동시 다건 20쌍은 교착 0이었고, 매번 한쪽 통과·다른 쪽 없는 ID 400 |
| (f) | 시작·삭제 경합 — 실제 `deleteSession`이 트랜잭션을 쥔 동안 시작 | LIVE PAPER·DYNAMIC PAPER는 잠금 대기 뒤 "삭제된 세션" 거절, 상태 DELETED. DYNAMIC REAL은 실자금 삭제가 거절되므로 같은 행 잠금 + DELETED 갱신 트랜잭션으로 경합을 만들었다. 계좌 → 세션 잠금 뒤 거절했다. 세 경우 모두 배정 검사 호출 0 |
| (f2) | 대조 | DELETED가 아닌 LIVE PAPER STOPPED·DYNAMIC PAPER CREATED는 PG에서도 RUNNING으로 시작 |

## 검증 결과

| 회차 | 대상 | 결과 |
|---|---|---|
| H2 기점 | `5ab4c7b6` + 새 시험 | `DeleteGuardFollowupTest` **15/19 실패**. 통과 4건은 대조군(LIVE·DYNAMIC PAPER STOPPED/CREATED 시작)이다. 실패 내용: 단건 409·400·404 기대가 모두 500, DELETED LIVE·DYNAMIC이 RUNNING으로 시작, DYNAMIC PAPER 경합은 낙관적 잠금 예외. `DeletionGuardTest`는 30/31 통과, 실패 1건은 단건 587이 500(`h2-before-5ab4c7b6.txt`, `TEST-DeleteGuardFollowupTest-before.xml`) |
| H2 후 | `c346b585`, 직접 영향 + 관련 기존 | **88/88**: DeleteGuardFollowup 19, DeletionGuard 31, SessionKindIsolation 8, AlignedV148 14, DbResetPassword 4, LimitedTestExchangeRecovery 4, CapitalPoolLimit 8 (`h2-after-related.txt`, `runs/after-related/`) |
| PG 기점 | `5ab4c7b6`, 새 DB `delguard_v96_base` | **2/8 실패**: (e)는 NOWAIT 탐침이 `could not obtain lock`(역순 요청이 9742를 먼저 잠금), (f)는 DELETED 세션 시작이 "통과" (`pg-base-5ab4c7b6.txt`) |
| PG r1 | 수정본, `delguard_v96` | 7/8. (a)의 DYNAMIC 거절 문구가 "RUNNING"이 아니라 "실행 중인 세션"이라 시험 단정이 좁았다. 제품 동작(거절·불변)은 맞았다. 단정만 넓혔고 제품 코드는 바꾸지 않았다 (`pg-r1-assert-narrow.txt`) |
| **PG r2** | 수정본, 새 DB `delguard_v96_r2` | **8/8** (`pg-r2-after.txt`, `TEST-DeleteGuardPgTest-r2-after.xml`) |

- 실패 이력: 처음 H2 기점 회차는 LIVE 시험 행의 전략이 제한시험 `DAILY_SMA20`이었다. 그래서 LIVE 경합 시험이 기점에서 다른 규칙(최초 시작만 허용)으로 거절돼 통과했다. 일반 전략 `COMPOSITE_BREAKOUT`으로 바꾸고 거절 문구를 "삭제된 세션"으로 좁힌 뒤 다시 돌렸고, 위 표는 그 결과다.
- 기존 시험 `DeletionGuardTest.controllerPaths`는 단건 587 기대를 500에서 409로 바꿨다(결함 수정에 따른 기대 변경).

## 4. 문서·주석 정정 (지시 1-4)

- `ResetDisabledException` 주석: "403" → 실제 구현·시험대로 "IllegalStateException → 전역 409 CONFLICT". 동작은 바꾸지 않았다.
- 다건 삭제 Javadoc: "RUNNING 건너뜀" → 전부 아니면 전무(409/400, 중복 1회). 단건 Javadoc도 새 계약으로 바꿨다.
- `resetPaperTrading` 주석: "그 문장만 고쳐 기능을 되살리지 않는다" → 없는 표 문장을 포함한 종전 DELETE 문은 **이 메서드에서 모두 제거됐고 과거 Git(`44ab73de`)에만 남아 있다**.
- 지난 제출 [delete-guard README](../delete-guard-20261201/README.md)의 "없는 `paper_trading.trade_log` 문장은 고치지 않았다(기능을 되살리지 않음)"도 같은 뜻으로 정정한다. 문장은 남아 있지 않고 메서드에서 제거됐으며 과거 Git에만 있다. 원문은 이력으로 그대로 둔다.

## 남은 위험·하지 않은 것

- 전역 처리기의 `ResponseStatusException` 미처리(다른 컨트롤러의 400·404·503 → 500)는 지시대로 일괄 수정하지 않았다. DB 초기화의 비밀번호 미설정 503도 여전히 500으로 응답된다.
- DYNAMIC PAPER 시작은 이제 세션 행을 잠근다. 같은 행을 잠그는 틱·정지와 순서가 생길 뿐 다른 행을 더 잡지 않으므로 순환 대기는 없다. 다만 시작이 틱 트랜잭션 종료를 기다릴 수 있다.
- 시험 반영 문구 차이: LIVE는 409, DYNAMIC은 `INVALID_REQUEST` 본문이다(각 컨트롤러의 기존 형식).
- 실행하지 않은 것: 전체 회귀, `next build`, jar·이미지, 화면 47건(프런트 제품 변경 없음), 서버 PG.
- 다음 순서(검토 지시): Codex 검토 → 제품 차이 없는 시험 격리 보완 연결 → 전체 회귀 1회·FE 빌드 1회. 운영 반영은 #94 종료·정산 확인 뒤 별도 판단한다.

## 파일

`SHA256SUMS`에 이 폴더의 모든 파일 해시가 있다.
