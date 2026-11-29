# 읽기 API 1단계 구현 후보 — 주문 허용 필드 DTO · DYNAMIC 주문 페이지 · 누적 시험 한도 GET

**상태: 개발 후보 제출(수용 전). 운영 접속·배포·재시작 0.** 지시: [총괄 검토 README](../review-frontend-913f5ebf-20261129/README.md) "Claude 다음 실행". 설계: [읽기 API 계약](../read-api-contracts-20261130/README.md) §1·§4·A0.

| 항목 | 값 |
|---|---|
| 기점 | `7afb5df5` (조상 확인 `git merge-base --is-ancestor` 통과) |
| 후보 | 브랜치 `candidate/read-api-stage1-7afb5df5`, 코드 커밋 **`12af16c0`** (+ 이 근거 커밋) |
| 변경 범위 | `web-api/src/main/java` 10파일 + 시험 3파일. frontend·compose·`resources`(설정·마이그레이션)·core/exchange/strategy 차이 0 |
| 패치 | [`candidate-7afb5df5..12af16c0.patch`](candidate-7afb5df5..12af16c0.patch) — 13 files, +1548/−30 |
| 시험 DB | H2(기본 시험 프로필) + 로컬 격리 PG `timescale/timescaledb:latest-pg15` 컨테이너 `readapi-pg`(127.0.0.1:55437, 새 DB, Flyway 전체). 운영 DB·PAPER522~587 자료 미사용 |

## 1. 주문 DTO + DYNAMIC 주문 페이지

### 프런트 소비 필드 호환표 (`GET /trading/sessions/{id}/orders`)

| 소비자 | 읽는 필드 | 새 응답 |
|---|---|---|
| 913f5ebf `trading/[sessionId]` `OrderTable`·`openOrders` | `id, createdAt, side, state, price, quantity, orderType, filledQuantity, filledAt, signalReason, failureCode, failedReason, fillAccountingPending, settlementFinal`, `data.content`·`data.totalElements` | `failedReason`만 없음 → 대신 `hasFailedReason`(bool). 나머지 그대로 |
| 기점 7afb5df5 같은 화면(구판) | `id, coinPair, createdAt, side, state, price, orderType, filledQuantity, filledAt, signalReason, failedReason, exchangeOrderId` | `failedReason`·`exchangeOrderId` 없음 → `hasFailedReason`, `hasExchangeOrderId`·`exchangeOrderIdTail`("…" + 끝 6자리) |
| `useSessionOrders` 훅 | 내보내기만, 사용처 0 | — |
| `settings/upbit-logs` | **전역** `GET /trading/orders`(`responseJson` 표시) | 변경 안 함(아래 남은 노출) |

`types.ts LiveOrder`의 `responseJson/failedReason/exchangeOrderId`는 이 경로에서 이제 `undefined`다. 타입·표시 보완은 프런트 후속(913f5ebf에 합치지 않았다).

### 계약

- **LIVE** `GET /api/v1/trading/sessions/{id}/orders?page=0&size=20&sort=createdAt,desc` → `ApiResponse<Page<OrderView>>`. `data` 키는 기존 PageImpl과 같다(`content, pageable, last, totalPages, totalElements, first, size, number, sort, numberOfElements, empty` — 시험 ②가 집합 일치 확인). 기본 순서 createdAt 최신순 유지.
- **DYNAMIC** `GET /api/v1/dynamic-sessions/{id}/orders?page&size&sort` → `{ success, data: { sessionKind, sessionId, tradingMode, asOf, sort, page:{number,size,totalElements,totalPages}, content:[OrderView] } }`. `sessionKind`는 세션 행 모드로 정한 조회 범위(REAL→`DYNAMIC`, PAPER→`DYN_PAPER`). `asOf`는 응답 생성 시각.
- **소유 범위**: 두 경로 모두 `(session_kind, session_id)` 쌍으로만 조회(`SessionOrderPages`). LIVE는 `LIVE`, DYNAMIC은 `DynamicTradingService.sessionKind`. `positionId`는 행 원값이며 다시 검증·보정하지 않는다.
- **입력**: `page ≥ 0`, `1 ≤ size ≤ 100`, `sort` 키 `createdAt|id`, 방향 `asc|desc`. 동률은 같은 방향 `id`로 끊는다. 위반은 LIVE HTTP 400(`GlobalExceptionHandler`), DYNAMIC은 이 컨트롤러 기존 규약대로 HTTP 200 + `success=false, INVALID_REQUEST`. **LIVE의 동작 변경 두 가지**: size 101 이상이 이제 400(기존 허용, 현재 프런트 최대 50), 동률 순서가 id로 고정.
- **세션 없음**: LIVE 404, DYNAMIC `success=false, NOT_FOUND`. 빈 목록이 아니다. 범위 밖 page는 빈 `content` + 원래 총계.
- **OrderView 허용 필드**(`@JsonInclude(ALWAYS)` — NULL도 키가 있다): `id, sessionKind, sessionId, positionId, coinPair, side, orderType, state, price, quantity, filledQuantity, reservedKrw, executedFunds, appliedExecutedFunds, appliedPaidFee, reportedExecutedFunds, reportedPaidFee, reportedExecutedVolume, reportedState, feeSource, fillPriceSource, fillAccountingPending, settlementFinal, failureCode, hasFailedReason, unknownReason, signalReason, hasExchangeOrderId, exchangeOrderIdTail, createdAt, intentCommittedAt, claimedAt, submittedAt, filledAt(앱 체결 확인), cancelledAt, cancelRequestedAt, cancelConfirmedAt, sellAppliedAt, reportedObservedAt`.
- **나가지 않음**: `responseJson, clientOrderId, intentOwner, failedReason, exchangeOrderId(전체), signalPrice, settlementVersion/NextCheckAt/Attempts, unknownProbeCount/ProbedAt, cancelCheckedAt`. `settlementFinal=false`는 원값 그대로이며 "확정 표시 없음"이다(미정산 확정 아님 — DTO 주석에 명시).

## 2. 누적 시험 한도 GET

`GET /api/v1/trading/trial-cost-cap` (인증: 기존 `SecurityConfig` 공개 목록 밖 → Bearer 필요, 시험 ⑦).

```
{ asOf, enabled, configProblem, configProblemDetail, trialId, capKrw, priorKrw, epoch, feeRate, nonMembers,
  members:[{kind,id,memberValid,problems:[NOT_FOUND|NOT_REAL|BEFORE_EPOCH]}],
  blockingProblem, usage:{ includesPriorKrw:true, boundKrw, confirmedKrw, memberRowsBoundKrw, rows, confirmedRows,
  unconfirmedRows, provenZeroRows, remainingBoundKrw, exceeded }, rowProblem,
  lastDecision:null, lastDecisionSource:"NOT_COLLECTED", snapshot:"REPEATABLE_READ" }
```

- **같은 정의**: `check` 안의 BUY 행 반복문과 회원 검사를 `TrialCostCap.usage()`·`memberStatuses()`로 옮겨 `check`와 GET이 함께 쓴다. 질의 문장·거절 문구·판정 순서(설정 무효 → 비회원 → 회원 무효 → 행 판정 불가 → REACHED)·로그는 그대로다. GET은 `snapshot()`만 부르며 `check`를 부르지 않는다. `CapitalReservationService` 차이 0 — 계좌 잠금 안 검사 위치·차감·의도 저장 순서 불변.
- **필드 고정**: `boundKrw`·`confirmedKrw`는 **선행 원가 포함**. `confirmedKrw` = 선행 + 확정 원가가 있는 행 합(미확정 행 미포함). `remainingBoundKrw = capKrw − boundKrw`, 음수면 그대로 + `exceeded=true`. 새 매수는 `매수액×(1+feeRate) ≤ remainingBoundKrw`일 때만 승인(시험 ④가 `check`로 경계 양쪽 대조). 매도대금은 더하지 않는다.
- **모르는 값**: 비활성은 `enabled=false` + 나머지 null. 설정 무효는 `configProblem=TRIAL_COST_CAP_INVALID`, 값·회원·usage null. 회원 무효는 회원별 코드 + `blockingProblem=MEMBER_INVALID`(usage는 계산). 행 판정 불가는 `usage=null`, `rowProblem=TRIAL_COST_CAP_ROW_INVALID`(행 ID·사유 원문 미포함). `blockingProblem=null`이 다음 매수 통과를 뜻하지 않는다(금액 판정은 새 매수액에 달림).
- **스냅숏**: `TrialCostCapReadService.read()` = `REQUIRES_NEW` + `REPEATABLE READ` + 읽기 전용. 회원 질의와 행 질의가 한 PG 스냅숏이다. 호출자 트랜잭션에 합류하지 않는다(합류하면 격리 수준 무시).
- **조회 실패**: HTTP 503 `TRIAL_COST_CAP_READ_FAILED`, `data` 없음, 오류 원문 미포함(서버 로그에만).
- **싣지 않음**: 계좌 잔고, 회원별 금액, 주문 ID·행 원문, 다른 세션 원문, 인증값·환경 비밀. `lastDecision`은 원천이 서버 로그뿐이라 미수집(null) — 메모리 추적을 새로 넣지 않았다.

## 3. 시험 결과

결과 원문: [`runs/`](runs/) (JUnit XML). 전체 회귀·jar·frontend build는 지시대로 실행하지 않았다.

| 묶음 | 대상 | 결과 |
|---|---|---|
| `runs/cand-h2` | 후보 12af16c0 작업 사본(커밋과 동일 — `git diff --quiet HEAD`), H2 | `SessionOrderReadApiTest` **7/7**, `TrialCostCapReadApiTest` **7/7**, 영향 시험 `DynamicSessionPaperVisibilityTest` 8/8, `CapitalPoolLimitTest` 8/8, `ConcurrentEntryCapTest` 3/3 — 33/33, 건너뜀 0 |
| `runs/cand-pg` | 후보, 격리 PG | 새 `TrialCostCapReadPgTest` **3/3**, 기존 `TrialCostCapPgTest` **7/7**(비활성 불변·누적·매도 비복원·미확정 상한·무체결 입증·정정·**동시 승인**·조회 실패·설정·재기동 — 승인 결과 불변), `TrialCostLedgerTest` 5/5 — 15/15, 건너뜀 0 |
| `runs/base-h2` | 기점 7afb5df5 + 같은 H2 시험 2파일(직접 실패 먼저) | **13/14 실패**. LIVE 응답에 가짜 `responseJson` 등 원문 노출(①)·엔티티 필드 집합(②), DYNAMIC 주문·한도 GET 없음(500), **같은 createdAt 행 순서 비결정**(⑥: `[13,8,9,10,11,12]`). 통과 1건은 한도 ⑦(500 응답이라 금지 문자열이 없을 뿐) |

직접 사례 대응: DTO 누출(키+내용, 가짜 토큰 원문) ①⑦ · 같은 숫자 ID LIVE/DYNAMIC 실존 격리·PAPER 모드 ③ · 페이지 경계·세션 없음 ④ · NULL/UNKNOWN/부분 체결 취소/반영 대기/보고≠반영/settlementFinal=false ⑤ · 결정적 정렬·페이지 넘김 중복 0 ⑥ · 한도 비활성/부분 설정/기준시각 전·PAPER·없음 회원/무체결0/부분체결/미확정/수수료 정정 초과 음수/매도 비복원/비회원 미포함/행 판정 불가/`check` 경계 일치(H2 ①~⑦) · **동시 수정 중 비혼합**(PG ①: 다른 트랜잭션이 회원 행과 BUY 행을 함께 바꾸고, GET이 회원 질의 뒤 `"order"` 잠금 대기 중일 때 커밋 — 제품은 앞 상태만[회원 유효·11,025], 대조군 READ COMMITTED는 섞인 값[회원 유효·16,037.5]으로 시험이 섞임을 잡음을 확인) · 조회 실패 503(PG ②, 잠금 시간 초과 4초) · 계좌 잠금 보유 중에도 GET 즉시·같은 값(PG ③).

## 4. 남은 노출·한계 (변경 안 함)

- 전역 `GET /trading/orders`·`GET /trading/orders/{id}`·`DELETE /trading/orders/{id}`·`/sessions/{id}/chart`의 주문 직렬화는 그대로다. 전역 목록은 upbit-logs 화면이 `responseJson`을 표시하므로 같은 DTO로 바꾸면 기능이 줄어든다 — 별도 결정 항목.
- `unknownReason`은 설계 허용 필드라 원문으로 나간다. 현재 코드에서 이 열을 쓰는 곳은 NULL로 지우는 `OrderRepository` JPQL 1곳뿐이다(값을 채우는 경로 없음).
- DYNAMIC 오류는 이 컨트롤러 규약대로 HTTP 200 봉투다(LIVE는 400/404). 프런트 `strict()`가 `success`를 보면 같게 처리된다.
- H2는 PG 격리 의미를 재현하지 않는다 — 스냅숏 근거는 PG ①만이다.

## 5. 후속 연결 방법

1. 총괄 수용 후 이 브랜치를 backend 통합 후보에 그대로 합친다(기점 7afb5df5 위 단일 커밋 + 근거 커밋, 충돌 예상 파일 `TradingController`·`DynamicSessionController`·`TrialCostCap`).
2. 프런트 후속(별도 후보): `LiveOrder` 타입 갱신(`hasFailedReason`, `hasExchangeOrderId`, `exchangeOrderIdTail`), OrderTable 실패 칸에 "실패 원문 비공개"(코드 없고 `hasFailedReason=true`일 때), DYNAMIC 상세 "포지션·이력" 탭에 `dynamicApi.orders(id,page,size)` 1개, 한도 GET은 설정·위험 탭.
3. 운영 반영 전 Codex 범위: 실제 체결 행·운영 목록 전체 호환, jar·이미지 빌드, 운영 GET 읽기.

## 체크섬

[`SHA256SUMS`](SHA256SUMS) — 이 폴더 파일. 코드 블롭(커밋 12af16c0)은 아래와 같다(`git ls-tree -r 12af16c0`).

```
2898aebabff6edd997d6d184d7db284fc9613650 web-api/src/main/java/com/cryptoautotrader/api/controller/DynamicSessionController.java
bf39dd7bccddffae879aa69bcf901baff730c10f web-api/src/main/java/com/cryptoautotrader/api/controller/TradingController.java
f66808a1e4ea86425bbc575f11aebcbb0b302af2 web-api/src/main/java/com/cryptoautotrader/api/controller/TrialCostCapController.java
f12559f6b56dae1d3435b0db6cb6e89566a46a90 web-api/src/main/java/com/cryptoautotrader/api/dto/OrderView.java
6d9631e96615f1068ba24575d1ba2bada4bd45f9 web-api/src/main/java/com/cryptoautotrader/api/dto/SessionOrderPageView.java
defa6a69f6fe09784bbb5a02a61d12a54bb52724 web-api/src/main/java/com/cryptoautotrader/api/dto/TrialCostCapView.java
d269e51479eeaf8b97fb994513543651daaf9b64 web-api/src/main/java/com/cryptoautotrader/api/repository/OrderRepository.java
28c01dfbe4040dc97d35a1905a4a4548cc6138e7 web-api/src/main/java/com/cryptoautotrader/api/service/SessionOrderPages.java
896163b19b827e508a6672a6ba90306d20cc30da web-api/src/main/java/com/cryptoautotrader/api/service/TrialCostCap.java
74032df60c1f477c6d9c49a61a71eb22cfb72bee web-api/src/main/java/com/cryptoautotrader/api/service/TrialCostCapReadService.java
13f8d51492431da3a461ae7a0724394f4cff6909 web-api/src/test/java/com/cryptoautotrader/api/controller/SessionOrderReadApiTest.java
6ae8e1d4e293a281e9d24ebc3d7744b35740bf68 web-api/src/test/java/com/cryptoautotrader/api/service/TrialCostCapReadApiTest.java
38ceb852c2db015e4177b81bce5639180f665034 web-api/src/test/java/com/cryptoautotrader/api/service/TrialCostCapReadPgTest.java
```

제외: 권한 설정·비밀·cache·빌드 산출물. 시험 XML의 `FIXTURE`/`FAKE` 문자열은 합성 가짜 값이다(기점 실패 메시지에 원문 노출 근거로 남아 있다).
