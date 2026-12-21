# PaperTradingService 분해 설계서 (2027년 1월 무중단 리팩토링)

- 작성: 2026-12-21, 기준 커밋 `20e16347` (project-review-architecture-strategy)
- 대상: `web-api/src/main/java/com/cryptoautotrader/api/service/PaperTradingService.java` (2,465줄)
- 범위: **설계만. 코드 수정 0건.** 12월 말 관측(보호 66세션 #522..587, 전향 모의 A/B·Arm C·Alpha #6) 종료 후 착수.
- 근거: `graphify-out/GRAPH_REPORT.md` — 엣지 수 6위(80), 매개 중심성 0.018의 9개 커뮤니티 연결점
  (Order Execution & Live/Paper Core, Dynamic & Live Session Orchestration, Indicators/Strategies/Watchlist,
  Trading & Backtest REST Controllers, Paper Order Repository, Health Dashboard UI & Snapshots,
  Equity Snapshot/Lease/Trial Cost Cap, PaperTradingService Module(#47: AlignedEntryExpired·RiskMetrics),
  Dynamic Session API & Trading Hooks, Next.js API Proxy & Paper Position Repo).

## 1. 메서드군 분류 (줄번호는 기준 커밋)

### ① 전략 실행 / LIVE_ALIGNED 게이트 (평가 코어)
| 메서드 | 줄 | 비고 |
|---|---|---|
| `runStrategy()` | 823 | `@Scheduled(fixedDelay=60s)` 진입점 |
| `runSessionStrategy(session)` | 906–1369 | 460줄 단일 메서드. EMA200(1053)·BLACK_SWAN_GUARD(1063) 차단 포함 |
| `alignedLock` / `isAligned` / `alignedCandleProblem` / `alignedBtcGate` | 1370 / 1393 / 1402 / 1409 | LIVE_ALIGNED 판정 |
| `alignedPriceExits` / `closeAligned` / `alignedExitsWithoutCandles` | 1422 / 1617 / 1636 | 정렬 청산 |
| `markClosingInTx` / `markClosing` / `settleClosing` / `settleIsolated` / `settleClosingFresh` / `afterClosed` | 1499–1583 | CLOSING 2단계 정산 |
| `alignedCircuitBreaker` / `persistMddPeak` / `alignedRiskCheck` / `realizedEquityPeak` / `alignedGrossLossPct` | 1669–1810 | 위험 한도 |
| `alignedApprovalGate` / `evaluationDecision` | 1811 / 2456 | 승인·평가 시도 게이트 |
| `onRealtimePriceEvent` / `alignedSpikeRate` | 1850 / 1973 | 실시간 가격 이벤트 |
| `executeBuy`(2종) / `closePosition` / `updateUnrealizedPnl` / `saveSignalQuality` | 2011–2281, 1990 | 체결·기록 |
| `afterCommit` / `runReport` | 1464 / 1489 | 커밋 후 훅 |

### ② 캔들·시세 공급
`candlesFor`(887), `h4TrendCandlesFor`(1386), `freshCandles`(2360), `btcMarketGate`(2365),
`closedCandleSlice`/`closedCandleSliceAt`(2373/2377), `fetchRecentCandles` 3종(2385/2416/2420),
`alignedCandlesFor`(2393), `fetchBtcH1MacroCandles`(2398), `judgeNow`(2412), `fetchCurrentPrice`(2432),
`refreshAlignedCoins`(1835), `settleClosingFromMarkBook`(1602).

### ③ 포지션/주문/세션 조회·삭제 CRUD
생성: `start`(176), `startMulti`(189), `createSession`(215).
조회(`readOnly`): `getSessionBalance`(469), `getSessionValuation`(478), `listSessionValuations`(485), `listSessions`(495),
`getChartCandles`(500), `getAllOrders`(508), `getOpenPositions`(513), `getAllPositions`(521), `getOrders`(526), `getSession`(2282).
삭제: `deleteSession`(544), `bulkDeleteSessions`(568) — SessionDeletionGuard(커뮤니티 #48) 연동.

### ④ 정지·진단
정지: `stop`(312), `SessionValuation`(320), `stopWithOutcome`(333), `stopOnceWithCount`(381), `stopOnce`(394), `stopAll`(436).
진단: `getOverallPerformance`(592), `computeRiskMetrics`(729), `stdDevPopulation`(814), `pendingCloseCount`(1584), `restoreAlignedClosing`(1590).

## 2. 단계별 무중단 계획 (2027-01)

공통 원칙: 한 단계 = 한 PR, 공개 메서드 시그니처·트랜잭션 경계·`@Scheduled` 주기 불변, 엔진 동등성(LIVE/DYNAMIC/PAPER 체결 오차 외 동일) 유지,
Flyway 0변경, 보호 66세션 결과값 불변을 회귀로 확인. 각 단계 뒤 운영 1일 관측 후 다음 단계.

### Phase 1 — 조회/삭제 분리 (위험 최저)
- 신규 `PaperSessionQueryService`: ③의 조회 10개 + ④ 진단(`getOverallPerformance`·`computeRiskMetrics`·`stdDevPopulation`·`pendingCloseCount`).
- 신규 `PaperSessionDeletionService`: `deleteSession`·`bulkDeleteSessions`.
- `PaperTradingService`는 위임 메서드만 남겨 컨트롤러·Next.js 프록시 경로 무변경 → 다음 PR에서 컨트롤러 주입 교체.
- 주의: `getSessionValuation`의 `REPEATABLE_READ` 격리 수준을 그대로 옮긴다(자기 호출 프록시 우회 금지).

### Phase 2 — 시세/캔들 공급 분리
- 신규 `PaperMarketDataProvider`: ②의 메서드 전부. `judgeNow()` 시계 주입점을 이 클래스로 모아 시험 가능성 확보.
- 평가 코어는 인터페이스로만 의존. 캔들 개수·마감봉 절단(`closedCandleSliceAt`) 결과가 바이트 단위로 같은지 고정 입력 회귀로 확인.

### Phase 3 — 평가 코어 정리
- `runSessionStrategy`(460줄)를 게이트 체인(EMA200 → BLACK_SWAN → BTC 게이트 → 승인 게이트 → 위험 한도)으로 단계 함수화. 차단 사유 문자열 원문 불변(FE `formatBlockedReasonLabel`·`BlockedReasonNormalizer` 접두어 의존).
- LIVE_ALIGNED 정산(1499–1583)·위험 한도(1669–1810)를 `PaperAlignedSettlement`·`PaperAlignedRiskGuard`로 이동.
- 정지(④ stop*)는 정산과 락(`alignedLock`)을 공유하므로 Phase 3에서 함께 이동.

## 3. 완료 조건 / 멈춤 조건
- 완료: 각 단계 전후 `./gradlew :web-api:test` 동일 통과, PaperTradingService 1,000줄 이하(Phase 3 후), 공개 API 무변경.
- 멈춤: 차단 사유 문자열·체결가·CLOSING 정산 순서 중 하나라도 회귀 차이가 나면 해당 PR 되돌림.
