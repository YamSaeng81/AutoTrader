# 2. 읽기 응답의 원문 노출 범위 점검 + 후속 설계 후보 (구현 없음)

[야간 지시 §2](../../overnight-order-20261201/CLAUDE.md)에 따른 작업이다. 근거는 수용된 `46e78907` 코드다(`dea4d141`도 이 부분은 같다).

- 확인 방법: 코드 읽기와 프런트 사용처 `grep`.
- 하지 않은 일: 운영 응답 가져오기, 서버 접속, 제품 변경.
- 줄 번호는 `46e78907` 기준이다.

## 요약

- **세션 주문**: 이미 `OrderView` 허용 필드 DTO로 보호돼 있다(`TradingController.java:199`, `dto/OrderView.java`).
- **전역 주문** 목록·상세·취소: 아직 **`OrderEntity` 전체를 Jackson으로 직렬화**한다. 그래서 다음 값이 그대로 나간다.
  - 거래소 응답 원문 `responseJson`
  - 거래소 오류 원문이 들어갈 수 있는 `failedReason`
  - 멱등 식별자 `clientOrderId`
  - 실행 주체 식별 `intentOwner`
  - 거래소 주문번호 전체 `exchangeOrderId`
  - 정산 재시도 내부 상태
- **설정 화면 업비트 조회 3개**: 실패할 때 `UpbitApiException.getMessage()`를 그대로 응답에 담는다. 이 메시지에는 **HTTP 응답 본문 원문**이 들어 있다.
- **내부 토큰**: 응답에서 찾지 못했다.
  - 앱 API 토큰은 프런트 프록시 서버 쪽에서만 붙인다(`crypto-trader-frontend/src/app/api/proxy/[...path]/route.ts:15`).
  - 업비트 JWT는 요청마다 만들고 저장하지 않는다.
- **권한**: 백엔드 인증은 Bearer 토큰 하나뿐이고 역할 구분이 없다(`SecurityConfig.java:45-60`). 따라서 로그인한 화면 사용자는 모든 원문 응답에 접근할 수 있다.

## 응답별 대조표

| 응답 | 코드 | 나가는 원문·내부 값 | 실제 프런트 사용 |
|---|---|---|---|
| `GET /trading/orders` 전역 목록(페이지) | `TradingController.java:258` → `Page<OrderEntity>` | `OrderEntity`의 모든 getter, 즉 `responseJson`, `failedReason`, `clientOrderId`, `intentOwner`, `exchangeOrderId` 전체, `settlementNextCheckAt`, `settlementAttempts`, `settlementVersion`, `unknownProbeCount`, `unknownProbedAt`, `cancelCheckedAt`, `signalPrice` 등 (`entity/OrderEntity.java:112-422`. `@JsonIgnore` 없음) | **업비트 로그 화면** `app/settings/upbit-logs/page.tsx:98`. 목록에 `exchangeOrderId.slice(0,8)` 표시(:424-426)하고, 펼치면 전체 주문번호(:442), `failedReason` 원문(:467-471), `responseJson` 정렬 출력(:476-480)을 보인다. **대시보드** `app/page.tsx:200` `useOrders(0,8)`은 `id`, `coinPair`, `side`, `price`, `filledAt`만 쓴다 |
| `GET /trading/orders/{id}` 상세 | `TradingController.java:272` → `OrderEntity` | 위와 같음 | **사용처 없음** (`lib/api.ts`에 클라이언트 함수 없음) |
| `DELETE /trading/orders/{id}` 취소 | `TradingController.java:281` → 취소 뒤 `OrderEntity` | 위와 같음. 취소 직후 거래소 응답이 반영된 행이다 | `hooks/useTrading.ts:181` `useCancelOrder`는 정의만 있고 **쓰는 화면 없음** |
| `GET /trading/sessions/{id}/chart` | `TradingController.java:170`, `toOrderMap` `:325-363` | **원문 없음.** 직접 만든 Map: `id`, `coinPair`, `side`, `price`, `quantity`, `krwAmount`, `fee`, `state`, `signalReason`, `createdAt`, `filledAt`. SELL이면 `buyPrice`, `realizedPnl`, `realizedPnlPct`. `fee`는 주문 실제 수수료가 아니라 `fetchFeeRate`로 다시 계산한 추정값이다 | `app/trading/[sessionId]/page.tsx:67` |
| `GET /paper-trading/sessions/{id}/chart` | 모의 엔티티 Map | 거래소 원문 없음(모의) | 모의 상세 |
| `GET /account/summary` | `AccountService.java:132-135` | 실패하면 `error: "계좌 정보 조회 실패: " + e.getMessage()`. `getAccounts`는 바깥 메시지를 `계좌 조회 실패`로 고정하고 원문은 cause에만 둔다(`UpbitOrderClient.java:367-369`). 그래서 현재 경로로는 본문 원문이 나오지 않는다. 다만 그 밖의 예외 메시지(NPE 등)는 그대로 나간다. 성공 응답은 잔고, 보유, 평가, `fetchedAt` | `app/account/page.tsx:80`, `app/page.tsx:206`, `app/settings/upbit-status/page.tsx:88`, `app/trading/[sessionId]/page.tsx:71` |
| `GET /settings/upbit/status` | `SettingsController.java:97-148` | `accountError`(위 `error` 전달, 또는 `e.getMessage()`), `candleError`(DB 예외 메시지) | upbit-status 화면 |
| `GET /settings/upbit/exchange-orders` | `SettingsController.java:266-280` | 성공하면 **업비트 주문 객체 원문**(`uuid` 전체, `identifier` 등)을 그대로 준다. 실패하면 `error: e.getMessage()`인데, `UpbitApiException`의 메시지가 `"Upbit API %s 실패: HTTP %d - <본문 원문>"`이다(`UpbitApiException.java` 생성자) | `lib/api.ts:347` 클라이언트만 있고 **쓰는 화면 없음** |
| `GET /settings/upbit/order-chance` | `SettingsController.java:214-226` | 실패하면 `error: e.getMessage()`(위와 같은 본문 원문). 성공하면 업비트 응답 원문 Map | `lib/api.ts:343` 클라이언트만 있고 쓰는 화면 없음 |
| `GET /settings/upbit/ticker` | `SettingsController.java:286-295` | 실패하면 `UPBIT_ERROR`에 `e.getMessage()`. 공개 시세라 인증 원문은 없다 | `lib/api.ts:351` 클라이언트만 있고 쓰는 화면 없음 |
| CSV `GET /export/csv/live-trading/orders` | `CsvExportService.java:398-420` | `거래소주문ID` 전체, `실패사유` 원문(`failedReason`) 열 | upbit-logs 화면의 내보내기 |

참고: `failedReason`에는 주문 생성 실패 때 `"주문 생성 실패: … | body=<업비트 본문>"`이 들어갈 수 있다(`UpbitOrderClient.java:142-152`). `responseJson`은 거래소 응답 원문 그대로다.

## 시각 필드 구분 (추정 없이 코드에서 확인한 출처)

| 필드 | 뜻 | 출처 |
|---|---|---|
| `order.createdAt` | 앱이 주문 행을 만든 시각 | `@PrePersist Instant.now()` (`OrderEntity.java:105`) |
| `submittedAt` | 앱이 제출 처리한 시각. 거래소 접수 시각이 아님 | `OrderExecutionEngine.java:1163, 2151` `Instant.now()` |
| `filledAt` | 앱이 체결을 반영한 시각. **거래소 체결(trade) 시각이 아님** | `OrderExecutionEngine.java:1209, 1223, 1378, 2536, 2564`, DYNAMIC·PAPER 모의 `Instant.now()` |
| `cancelledAt` | 앱이 취소를 확정한 시각 | `OrderExecutionEngine.java:1506, 2582` |
| `reportedObservedAt` | 앱이 거래소 보고를 관측해 저장한 시각 | `OrderSettlementService.java:356` `Instant.now()` |
| WS `lastTickers[].receivedAt` | **거래소 메시지 시각 `tms`.** 앱 수신 시각이 아님 | `SettingsController.java:182` ← `UpbitWebSocketClient.java:334, 359` `.timestamp(tms)` |
| WS `receivedSecondsAgo` | 서버 현재 시각 − 거래소 `tms`. 시계 차이가 섞인다 | `SettingsController.java:183-184` |
| `account.fetchedAt` | 응답을 만든 시각(조회 직후) | `AccountService.java:130` |

없는 값과 후속 요구:

- 거래소 체결·접수 시각 원본: 응답 원문(`trades[].created_at`)에만 있고 정규 열은 없다.
- WS 메시지의 앱 실제 수신 시각: 코드는 `MarkPriceBook`이 따로 갖지만 이 응답에는 없다.
- 응답 생성 시각: 주문 목록에는 없다.

이 값들은 필드를 새로 추가해야 할 후속 요구다. 기존 값을 바꿔 붙이거나 추정하지 않는다. 특히 WS `receivedAt`은 이름을 고치거나 `exchangeEventAt`과 `appReceivedAt`을 따로 두는 쪽이 맞다. 다만 프런트 타입 `WsTickerInfo.receivedAt`(`lib/types.ts:36`)도 함께 바꿔야 한다.

## 최소 DTO·권한 분리 후보 (설계만, 이번에 구현하지 않음)

업비트 로그 화면의 기능을 보존하는 순서다.

1. **전역 주문 목록**: `Page<OrderEntity>` 대신 `Page<OrderView>`(기존 세션 주문 DTO 재사용)를 준다. 페이지 모양은 `SessionOrderReadApiTest`의 `PAGE_KEYS`처럼 유지한다. 화면 변경은 다음과 같다.
   - 목록의 앞 8자리 표시 → `exchangeOrderIdTail`(끝 6자리)
   - 상세의 `failedReason` → `failureCode`와 `hasFailedReason` 표시
   - `responseJson` 블록 → 원문 조회 버튼(아래 4)으로 대체
   - 대시보드는 쓰는 필드가 모두 `OrderView`에 있어 바꿀 필요가 없다.
2. **상세 `GET /orders/{id}`**: 사용처가 없으므로 `OrderView` 단건으로 바꾼다. 없는 ID는 404를 유지한다(작업 1 후보가 반영돼야 실제 404가 된다).
3. **취소 `DELETE /orders/{id}`**: 사용 화면이 없으므로 `{id, state, cancelRequestedAt, cancelledAt}` 또는 `OrderView`만 돌려준다. 취소 정책 자체는 바꾸지 않는다.
4. **원문 조회의 권한 분리**: 현재 역할이 없으므로 아래 중 하나를 정해야 한다. 둘 다 새 권한 장치이므로 별도 승인 항목이다.
   - (a) 원문 조회 경로 `GET /trading/orders/{id}/raw`를 새로 두고, 기본으로 끈 설정 + 별도 관리자 토큰 헤더를 요구한다.
   - (b) 원문은 서버 로그·DB에만 두고 화면 기능은 뺀다.
   - 결정 전까지는 1~3만 해도 원문 노출이 사라진다. 화면에서 잃는 기능은 `responseJson`·`failedReason` 원문 보기 하나뿐이다.
5. **설정 화면 업비트 조회**:
   - `exchange-orders`, `order-chance`, `ticker`의 실패 응답을 `UpbitApiException`의 `statusCode`와 `errorName`(업비트 오류 이름) + 고정 문구로 바꾼다. 본문 원문은 서버 로그에만 남긴다.
   - `exchange-orders`의 성공 응답은 `uuid`·`identifier`를 끝자리만 주도록 줄인다. 셋 다 쓰는 화면이 없으므로 화면 변경은 필요 없다.
6. **계좌 조회**: `error`를 고정 문구 + 오류 종류 코드로 바꾼다(`e.getMessage()` 제거). `upbit/status`의 `accountError`·`candleError`도 같다.
7. **CSV**: 거래소 주문번호를 끝자리로, 실패 사유 열을 `failureCode`로 바꾸는 안과 원문 CSV를 관리자 전용으로 두는 안이 있다. 둘 중 4번과 같은 결정을 따른다.

검증 계획(후속 구현 때):

- 응답 키 집합 정확 대조: `SessionOrderReadApiTest`의 `ALLOWED`, `FORBIDDEN_KEYS`, `SECRET_CONTENTS` 방식 재사용.
- 가짜 원문 표지가 응답·CSV 어디에도 나오지 않는지 확인.
- 업비트 로그 화면의 합성 MSW 시험: 목록·펼침·내보내기.
- 운영 응답은 쓰지 않는다.

## 범위 밖으로 둔 것

- `LogController`, 텔레그램 로그(`messageText`), 서버 로그 조회(`/settings/server-logs`)도 원문을 보여 주는 화면이다. 이번 지시 대상(주문·차트·계좌)이 아니어서 정밀 대조하지 않았다. 특히 서버 로그 조회는 로그에 남긴 업비트 본문(`checkResponse`의 `log.error … body=`)을 화면으로 다시 보일 수 있다. 후속 점검 대상으로 적어 둔다.
