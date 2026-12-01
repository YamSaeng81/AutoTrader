# 삭제 보호 후보 — REAL 삭제·전체 초기화 차단, PAPER 522~587 보호 (Claude 제출, 운영 0)

[검토 지시](../review-cleanup-prep-20261201/REVIEW.md)(main `5fccd6a5`)의 "Claude 다음 작업"을 구현했다. 운영 접속·실제 삭제·배포·재기동·세션 제어는 하지 않았다. 운용 중인 #203·#94와 서버 감시기도 건드리지 않았다. 전체 회귀·jar·이미지 빌드는 하지 않았고, 영향받는 시험만 돌렸다.

## 후보

| 항목 | 값 |
|---|---|
| 브랜치 | `candidate/delete-guard-44ab73de` (push 완료) |
| 커밋 | `849aa52b` 시험 먼저 → **`5ab4c7b6`** 구현. 부모는 종료 이력 분리 후보 `8bba0079`, 그 부모는 운영 고정 `44ab73de` |
| 차이 | `candidate-44ab73de-to-5ab4c7b6.diff`(운영 기준 전체, 23파일), `guard-8bba0079-to-5ab4c7b6.diff`(이번 보호분, 21파일) |
| 범위 | 백엔드: 서비스 4개, 컨트롤러 2개, 새 `SessionDeletionGuard`. 프런트: 화면 4곳과 시험. API 경로와 DB 스키마는 바꾸지 않았다 |

## 서버 보호 (서비스 계층에서 강제하므로 화면을 우회한 직접 API 호출에도 적용된다)

- **LIVE·DYNAMIC 삭제**(`deleteSession`)
  - 먼저 세션 행을 `lockAndReadStatus`로 잠근다. 신규 진입 승인과 같은 잠금이다. 그 뒤에 읽은 상태로 판정한다.
  - 자금 모드가 정확히 `PAPER`가 아니면 상태와 관계없이 거절한다. REAL과 모드 미확인이 여기에 해당하고, 미확인을 PAPER로 바꾸지 않는다. 203·215·94도 이 정책으로 보존되며 설정의 회원 여부는 보지 않는다.
  - PAPER도 상태가 CREATED·STOPPED·EMERGENCY_STOPPED가 아니면 거절한다(RUNNING·PAUSED·CLOSING·불명).
  - 다음 잔여가 하나라도 있으면 거절한다:
    - CLOSED가 아닌 포지션
    - 종결(FILLED·CANCELLED·FAILED)이 아닌 주문. UNKNOWN·불명·NULL 포함
    - `fill_accounting_pending`
    - 미해결 `order_settlement_discrepancy`
    - `done_at`이 없는 `position_cleanup`
  - 조회 오류는 그대로 예외가 된다(0으로 바꾸지 않는다).
  - **OPEN 포지션을 장부만 CLOSED로 바꾸던 코드는 두 서비스에서 모두 지웠다.** 삭제 경로 안에 거래소 매도·취소 호출은 없다.
- **DB 초기화**
  - `resetLiveTrading`·`resetPaperTrading`은 첫 줄에서 `ResetDisabledException`을 던진다. DELETE 문은 실행되지 않는다.
  - 컨트롤러는 이 두 범주를 비밀번호와 설정 확인보다 먼저 서비스에 보내므로 409가 된다.
  - 없는 `paper_trading.trade_log` 문장은 고치지 않았다(기능을 되살리지 않음). 백테스트 초기화는 그대로다.
- **모의 이력 삭제**(`paper_trading.virtual_balance`)
  - 522~587은 단건·다건 모두 거절한다. LIVE·DYNAMIC 번호에는 적용하지 않는다.
  - 행을 `FOR UPDATE`로 잠근 뒤 STOPPED가 아니면 거절한다.
  - CLOSING이면 종전 문구("청산 대기")로 거절하고, OPEN·불명 포지션이나 PENDING·불명 주문이 있어도 거절한다.
- **다건 삭제 입력 처리** — 전부 아니면 전무다. 종전에는 막힌 세션을 건너뛰고 나머지를 지웠다.
  - NULL·빈 목록, 원소 NULL, 없는 ID → 400. 한 건도 지우지 않는다.
  - 중복 ID → 한 번으로 본다.
  - 보호 ID나 차단 상태가 하나라도 있음 → 전체 409. 한 건도 지우지 않는다.

## 프런트 표시

- LIVE·DYNAMIC 목록과 LIVE 이력 화면: REAL·모드 미확인 세션의 삭제 버튼을 비활성으로 두고 이유를 보이게 적었다("REAL 실자금 세션은 원장 보존 대상", "자금 모드 미확인"). 확인된 PAPER의 삭제 확인창에는 "잔여가 있으면 서버가 거절, 삭제는 청산하지 않음"을 적었다. 시작·재시작·정지·비상 정지는 그대로다.
- 삭제된 행은 "삭제됨(기록 보존) — 청산·잔고 대조 완료를 뜻하지 않음"으로 표시한다. 상세 조회는 유지한다. 탭 분리(`8bba0079`)는 읽기 필터일 뿐 상태를 바꾸지 않는다.
- DB 초기화 화면: 실전·모의 카드는 건수가 있어도 버튼을 비활성으로 두고 이유를 표시한다.
- 모의 이력 화면: 522~587 행에 "보존 대상"을 표시하고 체크박스·삭제를 비활성으로 둔다. 전체 선택에서도 뺀다. 일괄 삭제 확인창은 "섞이면 전체 거절"로 바꿨다.

## 검증

**실제 Java 서비스·컨트롤러 경로 (Spring 통합 시험, H2)**
- 새 시험 `DeletionGuardTest` 31건.
- **보호를 넣기 전 제품(`849aa52b` = 44ab73de + 시험)에서는 27건이 실패해 위험이 재현됐다**(`junit-before-guard-…txt`). 통과한 4건은 기존에도 막히던 RUNNING 거절 2건(LIVE·DYNAMIC REAL)과 PAPER RUNNING 거절, 그리고 깨끗한 PAPER 대조군이다.
- **보호 뒤에는 영향 시험 57/57 통과**(`junit-after-5ab4c7b6.txt`, `TEST-DeletionGuardTest-after.xml`). 구성은 DeletionGuard 31, SessionKindIsolation 8, AlignedV148 14, DbResetPassword 4다.
- 확인한 경우:
  - REAL RUNNING·STOPPED·EMERGENCY_STOPPED·CREATED 거절(LIVE와 DYNAMIC 각각). 한도 회원 203(RUNNING)·215(STOPPED)·94(RUNNING)와 비회원 REAL 거절
  - 모드 미확인 거절
  - LIVE PAPER + OPEN 거절, 이때 포지션은 OPEN 그대로
  - DYNAMIC PAPER 잔여 10종 거절: OPEN·CLOSING·불명 포지션, SUBMITTED·UNKNOWN·PENDING·불명 주문, 회계 반영 대기, 미해결 정산, 정리 대기
  - PAPER 상태 RUNNING·PAUSED·CLOSING·불명 거절
  - 두 초기화 거절. 운용 중 203과 주문·포지션, 모의 550이 그대로 남았다
  - 모의 522·550·587 단건 거절, 경계 521·588은 허용
  - 다건: 보호 ID·RUNNING·OPEN·PENDING 혼합은 전체 거절. 없는 ID·NULL·빈 목록·null은 400이고 불변. 중복은 한 번만 삭제
  - 대조군: 잔여 없는 종료 PAPER는 DELETED가 되고 주문 행과 CLOSED 포지션은 보존
- 모든 거절에서 확인한 것:
  - 거절 전후의 세션·주문·포지션·정리·정산·모의 행 전체 스냅숏이 같다. 누적 한도의 입력인 세션 행과 매수 주문 행도 여기에 포함된다.
  - 거래소 `createOrder`·`cancelOrder`·`cancelOrderByIdentifier`·`createTestOrder` 호출이 0이다. 배경 작업이 계좌를 읽는 호출은 세지 않았다.
- **경합:** 다른 트랜잭션이 세션 행을 잠근 채 RUNNING으로 바꾸고 있으면, 삭제는 잠금이 풀릴 때까지 기다린다(300ms 동안 끝나지 않음을 확인). 풀린 뒤에는 최신 상태인 RUNNING을 보고 거절한다.
- **직접 API:**
  - LIVE REAL → 409
  - DYNAMIC REAL → `INVALID_STATE`
  - 모의 다건에 587 포함 → 409
  - 초기화 LIVE·PAPER → 비밀번호 확인 전에 409
- **기존 시험 2건을 정책 변경에 맞춰 고쳤다.**
  - `AlignedV148FixesTest` W3: 종전 "청산 대기 세션은 건너뛰고 나머지 삭제"에서 "섞이면 전체 거절, 정산 완료 세션만이면 삭제"로.
  - `SessionKindIsolationTest`: 종전 "실전 초기화가 LIVE만 지움"에서 "초기화 거절, LIVE·DYNAMIC 모두 보존"으로.

**합성 화면 (Playwright, 포트 3100, 프록시는 도달 불가 주소, MSW)**
- **47/47 통과**(`playwright-run.txt`): 목록 15, 상세 30, 새 `session-deleteguard` 2.
- 47건 모두 `/api/proxy` 요청은 GET뿐이었고 외부 요청은 0이었다(`requests.jsonl`). 삭제 확인창은 취소로만 시험했다.
- 모의 522·587 행은 MSW 합성 값이다. 운영 세션을 조회하지 않았다.
- 화면: `screens/`.

## 남은 위험·주의

- **기존 결함 (바꾸지 않음):** 전역 예외 처리기에 `ResponseStatusException` 처리가 없어서, 컨트롤러가 던진 400·404·503이 모두 500으로 응답된다.
  - 영향: 모의 단건 삭제 거절은 500으로 응답된다. 거절과 무변경은 확인했다. DB 초기화의 비밀번호 미설정 503도 같다.
  - 이번 보호 경로(다건, 초기화 두 범주)는 이 예외를 쓰지 않아 409·400이 정상으로 나온다.
- **기존 동작 (바꾸지 않음):** LIVE·DYNAMIC `startSession`은 RUNNING만 거절한다. 그래서 DELETED 세션도 다시 시작할 수 있다. 데이터 삭제 위험은 아니지만 별도로 정할 일이다.
- 잔여 판정은 지금 스키마의 열(상태, `fill_accounting_pending`, `resolved_at`, `done_at`)에만 연결했다. 거래소 실제 잔고와 대조하지는 않는다. REAL은 애초에 전부 거절하므로 이 판정이 적용되는 것은 PAPER뿐이다.
- 시험은 H2(PostgreSQL 모드)에서 돌렸다. `FOR UPDATE` 대기는 H2에서 확인했고 PG 잠금 대기 시간은 확인하지 않았다. 운영 PG에서는 `lockAndReadStatus`가 이미 진입 승인에 쓰이고 있다.
- `next build`, 전체 회귀, jar·이미지 빌드는 하지 않았다. 통합 판단은 Codex 몫이다.

## 정정 메모 (지난 제출 [data-cleanup-prep README](../data-cleanup-prep-20261201/README.md)의 원문은 그대로 둔다)

지난 README §2에 "모의 이력 삭제는 RUNNING·CLOSING은 거절"이라고 썼는데 정확하지 않았다. 44ab73de 코드 기준으로 정정한다.
- 세션 상태는 RUNNING만 거절했다. PAUSED·불명 상태는 허용했다.
- 포지션은 CLOSING만 거절했다(v1.148 W2·W3). OPEN 포지션과 PENDING 주문은 거절하지 않았다.
- 다건 삭제는 막힌 세션을 건너뛰고 나머지를 지웠다.

이번 후보는 위 세 가지를 모두 막는다.

## 향후 배포 범위 (판단은 Codex)

- 배포 단위는 `5ab4c7b6` 하나로 묶어야 한다. 이 후보는 백엔드와 프런트를 함께 바꾸고, 종료 이력 분리 `8bba0079`도 포함한다.
- 프런트만 먼저 배포하면 버튼만 꺼질 뿐 서버 보호는 없다.
- 반대로 백엔드만 먼저 배포하면 서버 보호는 되지만, 화면은 삭제 버튼을 활성으로 보여 주고 서버가 거절하는 상태가 된다.
