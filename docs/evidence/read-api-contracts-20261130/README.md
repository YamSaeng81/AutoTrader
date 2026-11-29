# 읽기 API 계약 설계 — 화면이 추정하지 않도록 필요한 원천 4종

**상태: 설계 문서(구현 0, backend 변경 0, PG/시험 실행 0).** 지시: [야간 지시 §3](../overnight-20261129/CLAUDE_ORDER.md). 근거 코드는 고정 `7afb5df5`(backend 마지막 변경 `1729d01c`) — 사본 `D:/tmp/fe-stage1-7afb5df5`에서 필요한 부분만 읽었다. 현행 제품에 없는 정확성을 이 문서가 보장하지 않는다. 각 항목은 *현재 원천 / 누락 원천 / 최소 계약 / 영향 파일 / 직접 검증 사례 / 우선순위*만 적는다.

공통 원칙: GET 전용 · 세션 종류와 ID 를 함께 받아 소유 검증 · **엔티티 직렬화 금지, 허용 필드 DTO**(아래 A0) · 모르는 값은 `null` 과 사유 코드(0·빈 목록으로 채우지 않음) · 응답마다 `asOf`(서버 조회 시각)와 값별 원천 시각 구분 · 인증값·계좌 전체·다른 세션 원문 미포함.

## A0. 먼저 알릴 기존 위험 (변경 제안 아님)

- `GET /api/v1/trading/sessions/{id}/orders`(`TradingController.java:193`)는 `Page<OrderEntity>`를 그대로 직렬화한다. `OrderEntity`에는 `responseJson`(거래소 원문, `entity/OrderEntity.java:88`)·`clientOrderId`·`intentOwner` 등 내부 필드가 있다. 프런트 1차 화면은 이 중 일부만 렌더링하지만 응답 자체에는 실린다. 새 DYNAMIC 주문 API(§1)는 같은 방식을 따르지 말고, LIVE 쪽 축소는 별도 승인 항목으로 남긴다.
- `/settings/websocket/status`의 `lastTickers[].receivedAt`은 업비트 메시지의 `tms`(거래소 측 타임스탬프, `UpbitWebSocketClient.java:334`)다 — 앱 수신 시각이 아니다. 이름과 의미가 다르다.

## 1. DYNAMIC 주문 페이지

| 구분 | 내용 |
|---|---|
| 현재 원천 | `order` 테이블에 DYNAMIC 주문이 `session_kind ∈ {DYNAMIC, DYN_PAPER}`·`session_id`로 저장(`DynamicSessionController.kindOf`). 저장소 메서드 `findBySessionKindAndSessionIdOrderByCreatedAtDesc(kind,id,Pageable)`가 이미 있다(`OrderRepository.java:81`). 상세 화면은 이력 행의 `orderCount`·매수/매도 사유·`buyAt/sellAt`(체결 우선 1건)만 본다 |
| 누락 원천 | 세션별 주문 목록 API 자체. 의도→제출→부분체결→취소→정산 정정 단계를 화면이 구분할 필드 묶음 |
| 최소 계약 | `GET /api/v1/dynamic-sessions/{id}/orders?page&size(≤100)&sort=createdAt,desc` → `{ sessionKind, sessionId, tradingMode, asOf, page:{number,size,totalElements}, content:[OrderView] }`. 소유 검증: 세션 존재 + `kindOf(id)`로만 조회(경로 ID 와 다른 세션 주문 0). `OrderView` 허용 필드: `id, positionId, coinPair, side, orderType, state, price, quantity, filledQuantity, reservedKrw, appliedExecutedFunds, appliedPaidFee, reportedExecutedFunds, reportedPaidFee, feeSource, fillPriceSource, fillAccountingPending, settlementFinal, failureCode, unknownReason, signalReason, intentCommittedAt, claimedAt, submittedAt, filledAt(앱 체결 확인), cancelRequestedAt, cancelConfirmedAt, sellAppliedAt, reportedObservedAt`. 제외: `responseJson, clientOrderId, exchangeOrderId 전체값(필요 시 끝 6자리), intentOwner, failedReason 원문(코드만)` |
| 단계 표시 규칙(화면) | 의도만(`intentCommittedAt`·`submittedAt` 없음) / 제출 / 부분 체결 / 취소 요청·확정 / 불명(`UNKNOWN`·`unknownReason`) / 반영 대기(`fillAccountingPending`) / 보고≠반영(정정 가능). `settlementFinal=false`는 "확정 표시 없음"일 뿐 미정산 단정 아님 — 정산 서비스가 이 표시를 세우지 않는 경로가 있다(`TrialCostLedger.java` 머리 주석) |
| 영향 파일 | `DynamicSessionController`(새 GET), 새 `dto/OrderView`(LIVE 와 공용 가능), 프런트 `lib/api.ts`(함수 1개 추가)·DYNAMIC 상세 "포지션·이력" 탭 |
| 직접 검증 사례 | ① 다른 세션·LIVE 같은 id 주문이 섞이지 않음 ② PAPER 세션은 `DYN_PAPER`만 ③ 페이지 경계(size 초과 거절, 음수 page 거절) ④ 응답 JSON 에 `responseJson`·`clientOrderId` 키 없음 ⑤ UNKNOWN·반영 대기·보고≠반영·취소확정 행이 각각 원값으로 보임 ⑥ 세션 없음 → NOT_FOUND(빈 목록 아님) |
| 우선순위 | **1** — 화면 F3 "거래 여부 미확인"과 F1 원가 판정을 줄이는 직접 원천 |

## 2. 세션별 시세 구독·감시 상태

| 구분 | 내용 |
|---|---|
| 현재 원천 | 요구 코인: RUNNING 세션의 **OPEN** 포지션 코인(`DynamicTradingService.refreshWsSubscription` 3516행, CLOSING 제외) → `WsSubscriptionManager.updateSource("DYNAMIC", coins)` 합집합. 실제 구독: `WsSubscriptionManager.getSubscribedCoins()`(LIVE·DYNAMIC 합집합). 연결: `wsClient.isConnected()`·`lastPongMs`·코인별 마지막 ticker `tms`(전역, `/settings/websocket/status`). 감시: 세션별 `lastSlCheckAt`(메모리, `warnStaleSlCheck` 3702행 — SL 점검 실제 실행 시각, 재기동 시 소실)·REST 강제 갱신 결과(`forceRefreshPrice`) |
| 누락 원천 | 세션 단위로 묶은 응답. 가격 출처(WS/REST 폴백)와 앱 수신 시각. `lastSlCheckAt`의 외부 노출 |
| 최소 계약 | `GET /api/v1/dynamic-sessions/{id}/monitoring`(LIVE 는 `/trading/sessions/{id}/monitoring`) → `{ asOf, sessionStatus, requiredCoins:[coin], coins:[{ coin, subscribed:bool, lastPriceExchangeAt|null, lastPriceSource:'WS'|'REST'|null, lastSlCheckAt|null }], wsConnected:bool|null, wsLastPongAt|null, verdict, verdictReason }`. `verdict` ∈ `IDLE_NO_HOLDING`(요구 0·조회 성공) / `OK` / `NOT_SUBSCRIBED` / `PRICE_STALE`(임계값은 기존 `position-limit.mark-max-age-seconds` 재사용) / `SL_CHECK_STALE`(기존 `SL_STALE_WARN_MINUTES`) / `WS_DOWN` / `UNKNOWN`(재기동 직후 `lastSlCheckAt` 없음 등). 전역 `wsConnected`만으로 `OK`를 내지 않는다 — 요구 코인별 구독·가격 시각이 모두 있어야 OK |
| 화면 규칙 | 상세 F2 의 "무보유라면 구독 0이 정상일 수 있음"을 `IDLE_NO_HOLDING`일 때만 "정상 유휴"로 승격. 조회 실패·`UNKNOWN`은 판단 안 함 |
| 영향 파일 | `DynamicTradingService`/`LiveTradingService`(읽기 메서드), `WsSubscriptionManager`(읽기), `UpbitWebSocketClient`(앱 수신 시각 필드 추가 시), 두 컨트롤러 |
| 직접 검증 사례 | ① 무보유 RUNNING → IDLE ② OPEN 1·구독됨·가격 신선 → OK ③ OPEN 인데 구독 목록에 없음 → NOT_SUBSCRIBED ④ 구독됨·가격 오래됨 → PRICE_STALE ⑤ 재기동 직후 `lastSlCheckAt` 없음 → UNKNOWN(OK 아님) ⑥ 다른 세션만 구독돼 있어도 이 세션 판정에 쓰지 않음 ⑦ CLOSING 포지션은 요구 코인에서 빠짐을 응답에 그대로 드러냄 |
| 우선순위 | **2** — 운영 감시 판단 직결, 계산 변경 없이 읽기만 |

## 3. 손익 정의 — 저장값 / 주문 원천 기준 / 평가

| 구분 | 내용 |
|---|---|
| 현재 원천 | ① **저장 실현** `position.realized_pnl`: DYNAMIC 매도는 `순매도대금 − 수량×avgPrice`(`DynamicTradingService.java:3195`). avgPrice 는 진입 시 `avgPriceWithFee`(1939행)였다가 공유 풀 시장가 정산에서 `funds/volume`(수수료 제외, `OrderSettlementService.java:544`)로 바뀔 수 있다 → 매수 수수료 반영이 경로마다 다름. 정정은 `deltaNet` 가산(685행). ② **주문 원천 현금 흐름**: `PoolLossGuard`가 이미 `Σ매도(반영대금−반영수수료) − Σ매수(반영대금+반영수수료)`를 쓰고 `realized_pnl`을 쓰지 않는다(머리 주석 43~46행). ③ **평가**: 같은 가드가 `수량×시세×(1−수수료율)`, 시세 신선도 검사. ④ 서버 `totalFee/grossPnl`은 요율 재계산(`DynamicSessionController.toHistoryMap`) |
| 누락 원천 | 포지션·세션 단위로 ②③을 화면에 주는 응답. 반영 안 된 주문 수와 평가 가격·시각 |
| 최소 계약(조회 표시안) | `GET .../{id}/pnl` → `{ asOf, stored:{ realizedPnl, unrealizedPnl, note:'STORED' }, cashFlow:{ buyApplied:{funds,fee}, sellApplied:{funds,fee}, net, pendingOrders:int, unknownOrders:int, complete:bool }, mark:{ openQty, price|null, priceAt|null, priceSource, valueAfterFee|null }, economic:{ value|null, reason } }`. `economic = cashFlow.net + mark.valueAfterFee`는 `complete && price 신선`일 때만 값, 아니면 `null`+사유. 포지션별 같은 모양을 `positions[]`에 |
| 분리 원칙 | **조회 표시안**은 위 계약뿐 — 기존 손실 보호 수식(`PoolLossGuard`·`RiskManagementService`)과 저장 열은 바꾸지 않는다. 보호 수식 변경은 별도 사전 등록·승인 항목이며 이 문서 범위 밖 |
| 영향 파일 | 새 읽기 서비스(가드 계산부를 읽기 전용으로 재사용 또는 같은 질의 복제), 두 컨트롤러, 프런트 상세 요약 칸(저장 실현 옆에 "주문 원천 기준" 칸) |
| 직접 검증 사례 | ① 지시서 경계: 매수 7,500 + 수수료 3.75, 순매도 7,501, 저장 실현 +1 → `cashFlow.net = −2.75`, `stored = +1` 둘 다 원값 ② 반영 대기 주문 1건 → `complete=false`, `economic=null` ③ 시세 오래됨 → `mark.valueAfterFee=null` ④ 부분 매도 뒤 전량 청산 덮어쓰기 경로에서도 `cashFlow`는 주문 합 그대로 ⑤ PAPER 는 별도 모드 표기, REAL 합계와 섞지 않음 |
| 우선순위 | **3** — F1 의 "순손익 판정 원천"을 제공. 가드 질의 재사용 범위 확인 필요 |

## 4. 등록 시험 누적 한도 조회

| 구분 | 내용 |
|---|---|
| 현재 원천 | `TrialCostCap.check`(224행)가 승인 때마다 `선행 + Σ 회원 BUY 행 상한(bound) / 확정(confirmed) / 미확정 행 수`를 계산해 **로그로만** 남긴다. 설정 `trading.trial-cost-cap.{trial-id, cap-krw, prior-krw, epoch, fee-rate, members, non-members}`는 기동 때 1회 읽음. 행 판정은 순수 함수 `TrialCostLedger.cost`(무체결 입증만 0, 나머지는 상한) |
| 누락 원천 | 위 합계를 읽는 API(현재는 서버 로그·운영 읽기 스크립트로만 확인) |
| 최소 계약 | `GET /api/v1/trading/trial-cost-cap` → `{ asOf, enabled:bool, configProblem:code|null, trialId, capKrw, priorKrw, epoch, feeRate, nonMembers:'ALLOW'|'REJECT', members:[{kind,id,memberValid:bool,problem:code|null}], usage:{ boundKrw, confirmedKrw, unconfirmedRows:int, provenZeroRows:int, rows:int, remainingBoundKrw }, lastDecision:{ at, kind, sessionId, result:'PASS'|code }|null }`. 비활성은 `enabled=false`와 나머지 `null`. 행 원문·주문 ID·계좌 잔고·다른 세션 금액·인증값 미포함 |
| 계산 원칙 | `check`와 **같은 함수·같은 질의**(`buyRows`, `TrialCostLedger.cost`)를 읽기 전용으로 호출 — 별도 근사 계산 금지. 판정 불가 행이 있으면 `usage` 대신 `configProblem='ROW_INVALID'` |
| 화면 원칙 | API 구현 전에는 숫자를 채우지 않는다(현재 화면에 한도 칸 없음 유지) |
| 영향 파일 | `TrialCostCap`(읽기 메서드 노출), 새 컨트롤러 GET 1개, 프런트 설정·위험 탭(후속) |
| 직접 검증 사례 | ① 비활성 → `enabled=false` ② 설정 하나 누락 → `configProblem`, usage null ③ 회원 생성 시각이 epoch 전 → member 무효 ④ UNKNOWN BUY 1행 → bound 에 약정 상한, `unconfirmedRows=1` ⑤ 무체결 입증 FAILED → `provenZeroRows`, bound 0 ⑥ API 값과 같은 시점 `check` 로그의 bound/confirmed/미확정 수 일치 ⑦ 응답에 계좌 전체 잔고 키 없음 |
| 우선순위 | **2** (구독과 동률) — 현재 시험 운영에서 매일 읽는 값. 구현 소량 |

## 5. 권장 순서와 남은 판단

1 DYNAMIC 주문 페이지 → 2 시험 한도 조회 · 세션 감시 상태 → 3 손익 원천 분리. 모두 backend 변경이므로 총괄 승인 뒤 별도 후보로 한다. 결정이 필요한 점: (a) LIVE 주문 API 의 엔티티 직렬화를 같은 DTO 로 바꿀지(프런트 소비 필드 호환 확인 필요) (b) `lastSlCheckAt`을 메모리 값으로 노출할지, 재기동 소실을 `UNKNOWN`으로 둘지 (c) 손익 읽기가 `PoolLossGuard` 질의를 공유할지 복제할지.
