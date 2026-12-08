# BacktestEngine ↔ 운영 청산 규칙 동등성 코드 대조 (2026-12-08)

> **문서 성격:** `docs/PROJECT_REVIEW_20261208.md` §7.2(백테스트↔운영 청산 동등성 선검증)를 위해 코드만 대조한 읽기 전용 감사 기록이다. 운영 접속·코드 수정·빌드는 수행하지 않았다.  
> **기준 커밋:** `cbba056c` (`nerite` 작업 사본)

---

## 1. 핵심 결론

> [!WARNING]
> **현재 `BacktestEngine`을 그대로 실행하면 운영 DYNAMIC(#95)과 동일한 청산 구조를 재현하지 못합니다.**  
> 2026-09-08에 SL/TP 공식(`ExitRuleFormula`)과 `shouldTimeStop`·`SignalExitGate`를 통합했음에도, **치명적 비동등성(P0) 2건**과 **중요 차이(P1) 4건**이 남아 있어 2순위 청산 비교 실험 전에 반드시 보정 또는 통제해야 합니다.

| 등급 | 발견 항목 | 요약 |
|---|---|---|
| **P0-1** | `STRATEGY_SIGNAL_EXIT_ENABLED=false` 누락 | 운영 `DYNAMIC`에만 적용되고 `BACKTEST`·`LIVE`·`PAPER` 3곳에는 플래그 자체가 없음 |
| **P0-2** | 트레일링 TP 3중 불일치 + 백테스트 Look-Ahead | `DYNAMIC`·`PAPER`는 수학적으로 고정 TP 즉시청산, `LIVE`는 WS/폴링 분리로 우연 래칫, `BACKTEST`는 **미래 고가로 TP를 먼저 올린 뒤 같은 봉에서 부풀린 가격에 익절** |
| **P1-1** | SL/TP/TIME_STOP 순서 불일치 & `maxHoldHours` 고정 | 4엔진의 청산 우선순위가 제각각이며, `BacktestService`는 `maxHoldHours=24` 고정(LIVE `#203`의 `0` 미반영) |
| **P1-2** | `ExitRuleOverrides` 미연결 · `TP_PCT_MAX=8%` 고정 | `BacktestEngine`은 `slAtrMultiplier`/`tpRrMultiplier` 오버라이드를 받지 못하며 `TP_PCT_MAX=8.0` 하드코딩 |
| **P1-3** | 비결정론적 몬테카를로(`ThreadLocalRandom`) | Doji 대칭 봉 양방향 터치 시 시드 없는 난수 사용 → 동일 입력 재현성 저해 가능 |
| **P1-4** | `BlackSwanGuard` 부재 · SCANNING 완화 미주입 | `BacktestEngine`에 `BlackSwanGuard` 없음; DYNAMIC 진입 완화 파라미터(`0.20/0.40/0.7/3%`) 기본 미주입 |

---

## 2. 4엔진 청산 규칙 정밀 대조표

| 항목 | BACKTEST (`BacktestEngine`) | DYNAMIC (`DynamicTradingService`) | LIVE (`LiveTradingService`) | PAPER (`PaperTradingService`) | 동등성 |
|---|---|---|---|---|---|
| **SL 공식** | `ExitRuleFormula.resolveStopLossPct(..., null)` ([L377-378](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L377-L378)) | `ExitRuleCalculator.resolveStopLossPct(..., overrides)` ([L1652-1653](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L1652-L1653)) | 동일 ([L1536-1537](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L1536-L1537)) | 동일 ([L983-984](../web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java#L983-L984)) | 기본값 일치 / 오버라이드 **불일치** |
| **TP 공식** | `ExitRuleFormula.resolveTakeProfitPrice(..., null)` — 상한 `8.0%` 고정 ([L424-425](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L424-L425)) | `ExitRuleCalculator.resolveTakeProfitPrice(..., overrides)` — 상한 `8.0%` 고정 ([L1666-1667](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L1666-L1667)) | 동일 ([L1550-1552](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L1550-L1552)) | 동일 ([L996-998](../web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java#L996-L998)) | 기본값 일치 / 오버라이드 **불일치** |
| **전략 SELL 비활성 플래그** | **없음** — 게이트 통과 시 항상 청산 ([L440-489](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L440-L489)) | **`strategySignalExitEnabled` 체크** (운영 `false` → 차단, [L271-272](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L271-L272), [L1503-1507](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L1503-L1507)) | **없음** — 게이트 통과 시 항상 청산 ([L1381-1414](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L1381-L1414)) | **없음** — 게이트 통과 시 항상 청산 ([L888-920](../web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java#L888-L920)) | 🔴 **P0 불일치** |
| **전략 SELL 게이트** | `exitChecker.allowsSignalExit` → `SignalExitGate` ([L450](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L450)) | `SignalExitGate.decide` (+ 세션 오버라이드, [L1513-1522](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L1513-L1522)) | `SignalExitGate.decide` (기본 상수, [L1397-1400](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L1397-L1400)) | `SignalExitGate.decide` (기본 상수, [L903-906](../web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java#L903-L906)) | 기본 조건식 일치 (DYNAMIC은 플래그로 선차단) |
| **트레일링 TP 위치·순서** | `updateTrailingStops(nextCandle.high)` **선행** → `checkCandleExitWithPath` ([L187-195](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L187-L195)) | 60s 폴링: `updateTrailingStops(price)` 선행 → `price>=TP` ([L1408-1429](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L1408-L1429))<br>5s WS: **트레일링 없이** `price>=TP` 즉시 익절 ([L3439-3447](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L3439-L3447)) | 60s 폴링: **트레일링 없이** `price>=TP` ([L1261-1270](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L1261-L1270))<br>5s WS: **TP 익절 없이** `updateTrailingStops(price)`만 실행 ([L3381-3392](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L3381-L3392)) | 60s 폴링: `updateTrailingStops(price)` 선행 → `checkPriceExit` ([L841-862](../web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java#L841-L862)) | 🔴 **P0 3중 불일치** |
| **청산 체크 우선순위** | `SL/TP 경로재구성` → `TIME_STOP` → `SELL` ([L193-305](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L193-L305)) | `TP` → `SL` → `TIME_STOP` → `SELL` ([L1421-1531](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L1421-L1531)) | `TP` → **`TIME_STOP` → `SL`** → `SELL` ([L1261-1320](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L1261-L1320)) | `SL` → `TP` → `TIME_STOP` → `SELL` ([L853-874](../web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java#L853-L874)) | 🟠 **P1 불일치** |
| **시간 초과 (`maxHoldHours`)** | `BacktestConfig.maxHoldHours` (단, `BacktestService`는 **`24` 고정**, [L70](../web-api/src/main/java/com/cryptoautotrader/api/service/BacktestService.java#L70), [L114](../web-api/src/main/java/com/cryptoautotrader/api/service/BacktestService.java#L114)) | `session.getMaxHoldHours()` (기본 24h) | `session.getMaxHoldHours()` (#203은 `0` 비활성) | `session.getMaxHoldHours()` (기본 `0`) | `BacktestService` 경유 시 LIVE 비활성 미반영 |
| **SL/TP 체결 판정** | `nextCandle` OHLC 4-point + Doji MC 200회 (`ThreadLocalRandom`) | 5s WS + 60s 폴링 현재가 | 5s WS(SL만) + 60s 폴링 현재가 | 60s 폴링 현재가 | 구조적 차이 + MC 비결정성 |
| **기간 종료 미청산** | 마지막 봉 종가로 강제청산 + 비용 반영 ([L504-519](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L504-L519)) | 해당 없음 (실보유 유지) | 해당 없음 (실보유 유지) | 해당 없음 | 백테스트 전용 (정상) |

---

## 3. P0 치명적 비동등성 상세 분석

### P0-1. `STRATEGY_SIGNAL_EXIT_ENABLED=false`의 DYNAMIC 단독 적용
- [.env.example](../.env.example#L84-L87) 및 [application.yml](../web-api/src/main/resources/application.yml#L108-L112)은 `trading.strategy-signal-exit.enabled=false`를 운영 기본값으로 두고 *"TP/SL/TIME_STOP 만 사용한다"*고 명시합니다.
- 그러나 실제 `@Value("${trading.strategy-signal-exit.enabled:false}")` 필드는 **`DynamicTradingService`([L271-272](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L271-L272)) 한 곳에만** 존재합니다.
- **`BacktestEngine` 영향:** `BacktestEngine.java:440-489`에는 해당 플래그 자체가 없어, DYNAMIC 대상 전략(`CMI_V2` 등)을 백테스트할 때도 운영 DYNAMIC에서 꺼져 있는 전략 SELL 청산이 그대로 실행됩니다. 과거 DYN_PAPER 실측에서 전략 SELL이 적자 전액(`-10,298원`)을 차지했던 경로이므로, 이 차이가 살아 있으면 백테스트 기준선 자체가 운영 DYNAMIC과 다른 거래 모집단을 측정합니다.
- **참고 (LIVE `#203` `DAILY_SMA20`):** `LiveTradingService`에도 플래그가 없어 LIVE에서는 전략 SELL이 `SignalExitGate` 통과 시 실행됩니다. (`DailySmaTrendStrategy.java:30` 주석 *"전략 SELL 차단은 이 클래스 밖에서 그대로 적용"*과 실제 동작이 불일치하므로 문서/주석 해석 시 주의 필요.)

### P0-2. 트레일링 TP(`updateTrailingStops`)의 3중 불일치 및 백테스트 Look-Ahead
[ExitRuleChecker.java:345-352](../core-engine/src/main/java/com/cryptoautotrader/core/risk/ExitRuleChecker.java#L345-L352)는 `trailedTp = high × (1 - 0.005) > currentTp`일 때만 `newTp = trailedTp`로 갱신합니다. 이 공식과 각 엔진의 호출 순서가 맞물려 **세 가지 전혀 다른 거동**이 발생합니다.

1. **DYNAMIC · PAPER (사실상 고정 TP 상한, 추적 익절 불발):**
   - 가격이 완만히 상승해 `currentPrice == TP`(예: +8.0%)에 닿으면 `currentPrice × 0.995 = +7.46% < +8.0%`이므로 TP가 오르지 않고 즉시 고정 TP 청산됩니다.
   - 설령 한 틱 사이에 +8.55% 이상으로 급등해 `trailedTp > TP`가 되더라도, 바로 다음 줄의 익절 판정 `currentPrice >= trailedTp`(`P >= P × 0.995`)가 **항상 참**이므로 어차피 그 틱에서 즉시 청산됩니다.
   - 게다가 DYNAMIC은 5초 WS([L3440](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L3440))가 트레일링 없이 `price >= TP` 즉시 익절을 실행합니다. 즉 **DYNAMIC에서 트레일링 TP는 추세를 따라 올라가는 기능이 사실상 작동하지 않습니다.**
2. **BACKTEST (봉 내 미래 고가 Look-Ahead 익절가 부풀림):**
   - [BacktestEngine.java:187-195](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L187-L195)는 **`updateTrailingStops(nextCandle.getHigh(), ...)`를 먼저 실행**한 뒤 `checkCandleExitWithPath(..., stopLossPrice, 새 takeProfitPrice)`를 호출합니다.
   - H1 캔들이 기존 TP(+8%)를 뚫고 봉 중 +14%까지 치솟았다가 하락 마감하면, `updateTrailingStops`가 그 봉의 **미래 고가(+14%)를 먼저 보고 TP를 `+13.43%`로 끌어올린 뒤**, 같은 봉 안에서 `high(+14%) >= newTp(+13.43%)`가 참이 되어 **`+8%`가 아닌 `+13.43%`로 익절 체결**됩니다.
   - 즉 실전 DYNAMIC에서는 +8%에 잘릴 급등 봉을 **백테스트만 고점 -0.5%에 팔아주는 상향 왜곡(Look-Ahead)**이 발생합니다.
3. **LIVE (5초 WS와 60초 폴링 분리로 인한 우연한 래칫):**
   - LIVE 5초 WS([L3381-3392](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L3381-L3392))는 SL만 체크하고 TP 익절은 체크하지 않은 채 `updateTrailingStops`만 저장합니다. 60초 폴링([L1262-1270](../web-api/src/main/java/com/cryptoautotrader/api/service/LiveTradingService.java#L1262-L1270))은 반대로 `updateTrailingStops` 없이 `price >= TP`만 체크합니다.
   - 따라서 WS 틱이 60초 폴링 사이에 +8.55%를 넘겼다 되밀리면 TP만 올라간 채 포지션이 유지되는, 다른 3개 엔진과 전혀 다른 동작이 일어납니다.

---

## 4. P1 중요 차이 및 부수 관찰

1. **P1-1 (체크 순서 · `maxHoldHours` 고정):**
   - LIVE는 `TP → TIME_STOP → SL` 순서라, 24시간 만료와 SL 도달이 겹치는 틱에서는 `TIME_STOP`으로 분류됩니다(DYNAMIC은 `TP → SL → TIME_STOP`, PAPER는 `SL → TP → TIME_STOP`).
   - [BacktestService.java:70,114,157](../web-api/src/main/java/com/cryptoautotrader/api/service/BacktestService.java#L70)는 `maxHoldHours`를 `DynamicSessionEntity.DEFAULT_MAX_HOLD_HOURS`(24시간)로 고정해 넘기므로, LIVE `#203`(`maxHoldHours=0`)이나 시간 청산 제거 대안을 `BacktestService` API로 그대로 비교할 수 없습니다.
2. **P1-2 (`ExitRuleOverrides` 미연결 · `TP_PCT_MAX` 하드코딩):**
   - `BacktestEngine`은 `ExitRuleFormula.resolveStopLossPct`/`resolveTakeProfitPrice`에 오버라이드 배수를 `null`로 고정 전달합니다([L377-378](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L377-L378), [L424-425](../core-engine/src/main/java/com/cryptoautotrader/core/backtest/BacktestEngine.java#L424-L425)). 또한 `ExitRuleFormula.TP_PCT_MAX = 8.0`이 상수로 고정돼 있어 TP 상한 해제 실험 시 오프라인 실험 전용 옵션/시뮬레이터가 필요합니다.
3. **P1-3 (비결정론적 몬테카를로):**
   - [ExitRuleChecker.java:247](../core-engine/src/main/java/com/cryptoautotrader/core/risk/ExitRuleChecker.java#L247)의 `resolveByMonteCarlo`가 시드 없는 `ThreadLocalRandom.current()`를 사용합니다. 완전 대칭 Doji 봉에서 동일 입력의 백테스트 결과가 실행마다 달라질 수 있습니다.
4. **P1-4 (진입 게이트·파라미터 차이):**
   - `BacktestEngine`에는 `BlackSwanGuard`가 없습니다(`ENGINE_PARITY.md` 의도적 제외 항목이나, 12-01 `#94` 실전에서 BUY 3건 중 2건이 `BLACK_SWAN`에 차단됐으므로 해석 시 분리 표기 필요).
   - `DynamicTradingService`([L245-248](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L245-L248))는 SCANNING 시 `weak=0.20`, `strong=0.40`, `emaDampen=0.7`, `ema200Margin=3.0%`(또는 DB `risk_config` 값)을 별도 주입하지만, `BacktestEngine`은 `strategyParams`에 명시하지 않으면 `CompositeStrategy` 기본값(`0.30 / 0.50 / 0.0 / 0%`)으로 돕니다.
5. **부수 관찰 (알림 순서 누락 1건):**
   - [DynamicTradingService.java:3457-3458](../web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java#L3457-L3458)의 WS 실시간 손절 경로에서 `telegramService.notifyStopLoss(...)`가 `executeSell(...)` 반환값 확인 전에 호출됩니다(60초 폴링 `:1452-1454` 및 LIVE `:3353-3356`은 2026-10-07 수정 완료).

---

## 5. 2순위 청산 비교 실험 설계에 반영할 필수 통제 조건

위 대조 결과에 따라, 추후 **청산 구조 비교 백테스트(현행 vs 익절 상한·시간 청산 해제 대안)**를 설계할 때는 기존 `BacktestEngine`을 그대로 쓰지 말고 아래 4가지를 **기준선(Baseline) 통제 조건**으로 고정해야 합니다.

1. **전략 SELL 스위치 명시 분리:** DYNAMIC 기준선은 `STRATEGY_SIGNAL_EXIT_ENABLED=false`(전략 SELL 완전 차단)로, LIVE `DAILY_SMA20` 기준선은 `true`(일봉 종가 ≤ SMA20 청산 허용)로 명확히 분리합니다.
2. **트레일링 TP Look-Ahead 차단:** 현행 기준선에서 `updateTrailingStops(nextCandle.high)` 선행 호출을 제거하고, 실제 DYNAMIC 운영과 동일하게 **고정 TP(≤8%)**로 평가합니다(추적 익절 대안은 반드시 **이전 닫힌 봉 고가 기준의 샹들리에/ATR 트레일링 스탑**으로 Look-Ahead 없이 구현).
3. **결정론적 보수 체결 고정:** SL·TP 동시 터치 봉은 비결정론적 MC 대신 보수적 SL 우선(`checkCandleExit`, ambiguous 건수 별도 집계)으로 고정해 100% 재현성을 확보합니다.
4. **파라미터·비용 출처 통일:** `maxHoldHours`(DYNAMIC 24h vs 대안 비활성, LIVE 0h)와 DYNAMIC SCANNING 완화 파라미터를 명시적으로 고정하고, 비용은 [EXECUTION_COST_FACTCHECK_20261208.md](EXECUTION_COST_FACTCHECK_20261208.md)의 2축(`0.30%` 주 비용 / `0.50%` 보수 스트레스)을 동일 적용합니다.
