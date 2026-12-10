# `EXCHANGE_DOWN` 시 `DYNAMIC REAL` 세션 비상 정지 누락 수정 설계서 (2026-12-10)

> **문서 상태:** 설계 초안 (오프라인 읽기 전용 분석, `src/main/**` 수정 0건)  
> **배경 근거:** [live-readonly-check-20261208/README.md](evidence/live-readonly-check-20261208/README.md) §3 (2026-12-08 02:10:12 KST `EXCHANGE_DOWN` 발생 시 `LIVE #203`만 `EMERGENCY_STOPPED`, `DYNAMIC REAL #95`는 `RUNNING` 유지)  
> **배포 주의 (필수):** 운영 배포본 `581994e6`과 `nerite` 브랜치는 `2eb42251`에서 분기되어 `nerite` HEAD에는 `LIMITED_TEST_STRATEGIES`(`#203` 재기동 차단)가 없다. **실제 운영 패치는 반드시 `581994e6` 계열 브랜치에 적용**해야 한다.

---

## 1. 현재 결함 요약

| 항목 | 현재 동작 (`581994e6` · `nerite` 공통) | 위험 |
|---|---|---|
| `LiveTradingService.onExchangeDown()` | `live_trading_session`의 `RUNNING`만 `emergencyStopAll()`로 비상 정지 | `DYNAMIC REAL` 세션(`dynamic_session`)은 계속 `RUNNING` 유지 |
| `OrderExecutionEngine.cancelAllActiveOrders()` | `session_kind` 구분 없이 활성 `BUY` 주문을 전부 취소 | `DYNAMIC REAL` 세션이 `RUNNING` 상태인데 미체결 매수만 취소되는 반쪽 상태 발생 |
| `TelegramNotificationService.notifyExchangeDown()` | "모든 실전매매 세션이 비상 정지됩니다" 고정 문구 발송 | 운영자가 `#95` 등 `DYNAMIC REAL` 세션도 정지된 것으로 오인할 위험 |

---

## 2. 최소·안전 수정 설계 (`581994e6` 계열 대상)

### 2-1. `DynamicTradingService`에 `ExchangeDownEvent` 리스너 추가
- **대상 범위:** `dynamicSessionRepo.findByStatus("RUNNING")` 중 **`"REAL".equals(s.getTradingMode())`**인 세션만 비상 정지 (`PAPER` 동적 세션 제외).
- **자기 프록시(`self`) 경유 호출:** `LiveTradingService`와 동일하게 `@EventListener @Async("marketDataExecutor")`에서 각 세션별로 독립 실행해 한 세션 실패가 다른 세션을 막지 않도록 격리.
- **거래소 `DOWN` 시 청산 실패 방어:**
  - 기존 `emergencyStop(sid)` 내부의 `closeOpenPositions(session, ...)`은 거래소 API가 `DOWN`일 때 시장가 매도 주문이 실패할 수 있다.
  - 따라서 `EXCHANGE_DOWN` 전용 경로(또는 `emergencyStop` 내 예외 처리)에서는 ① `cancelSessionActiveBuys(session)` 시도(실패 로그만 남기고 계속), ② 포지션이 열려 있으면 강제 청산 시도하되 `DOWN`으로 실패 시 `position_cleanup` / 텔레그램 수동 개입 경보 발송, ③ **반드시 `balanceUpdater.apply(sid, s -> { s.setStatus("EMERGENCY_STOPPED"); s.setStoppedAt(Instant.now()); })`**로 상태를 전환해 신규 진입을 원천 차단한다.
- **자동 재개 금지 (기본 안전 원칙):**
  - `DYNAMIC REAL`은 `SupervisionLease`·`TrialCostCap` 감시 체계가 결합되어 있으므로 `EXCHANGE_RECOVERED` 시 **자동 재개하지 않고 수동 확인 후 재개**를 원칙으로 고정한다. (텔레그램 알림에 정지된 `DYNAMIC REAL` 세션 ID 목록을 명시)

### 2-2. `OrderExecutionEngine.cancelAllActiveOrders()` 스코프 정합성
- **선택 A (최소 변경):** `DynamicTradingService.onExchangeDown()`이 `REAL` 동적 세션을 함께 `EMERGENCY_STOPPED`로 내리므로, `cancelAllActiveOrders()`가 활성 `BUY`를 취소해도 더 이상 "세션은 `RUNNING`인데 주문만 취소되는" 반쪽 상태가 해소된다.
- **선택 B (권장 보강):** `cancelAllActiveOrders()`에 `sessionKind` 파라미터를 추가하거나 `LIVE` / `DYNAMIC` 각각 자기 세션의 활성 매수만 취소하도록 분리해 `PAPER`·타 세션 교차 간섭을 원천 차단한다.

---

## 3. 필수 단위 테스트 목록 (패치 구현 시 함께 작성)
1. `onExchangeDown_stopsRunningRealDynamicSessionsOnly`: `RUNNING REAL` 동적 세션은 `EMERGENCY_STOPPED`로 전환되고, `RUNNING PAPER` 동적 세션은 `RUNNING` 유지 검증.
2. `onExchangeDown_stillTransitionsToEmergencyStopped_whenExchangeApiFails`: 거래소 `DOWN`으로 주문 취소·청산 API가 예외를 던져도 세션 상태는 반드시 `EMERGENCY_STOPPED`로 전환되고 텔레그램 경보가 발송되는지 검증.
3. `onExchangeRecovered_doesNotAutoRestartDynamicRealSession`: 거래소 복구 이벤트 수신 시 `DYNAMIC REAL` 세션이 자동 재개되지 않음을 검증.
4. `581994e6` 회귀 확인: `LIVE` `DAILY_SMA20` (`LIMITED_TEST_STRATEGIES`) 재기동 차단 기존 테스트 통과 확인.
