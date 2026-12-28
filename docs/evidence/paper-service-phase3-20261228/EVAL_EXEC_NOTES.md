# PaperTradingService Phase 3 — 평가 게이트·체결 컴포넌트 추출 (트랙 B)

- 기준: `6085b83b` / 설계서 `docs/PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md` §2 Phase 3
- 범위: 신규 파일만. `PaperTradingService.java` 는 수정하지 않았다(아직 위임 연결 전 — 통합 단계 몫).

## 구현

| 컴포넌트 | 메서드 | 원문(PaperTradingService) |
|---|---|---|
| `PaperExecutionEngine` | `saveSignalQuality` | 줄 1730~1740 |
| | `executeBuy(…, expiresAt, EntryClock, posRepoOverride, afterCommitRunner)` | 줄 1770~1928 |
| | `closePosition(…, posRepoOverride, afterCommitRunner)` | 줄 1934~1994 |
| | `updateUnrealizedPnl(…, posRepoOverride, currentPriceLookup)` | 줄 1996~2021 |
| `PaperEvaluationGates` | `applyEntryGates` → `EntryGateOutcome(signal, ema200Pass)` | 줄 792~835 |
| | `saveEvaluatedSignalLog` | 줄 837~864 |
| | `evaluateLegacyPriceExit` → `LegacyExitDecision` | 줄 876~929 |
| | `evaluateSellSignal` → `SellGateDecision` | 줄 976~1039 |

- 재사용: `PaperTradingService.buyFillPrice/sellFillPrice/isH4Trend/alignedRaceHook/AlignedEntryExpired/alignedReportFailures`, `PaperExecutionMode.isLiveAligned`.
- `afterCommitRunner == null` 이면 원문 `afterCommit` 과 같은 트랜잭션 동기화 등록(없으면 즉시, 보고 예외는 warn+카운터).
- 판정 시각은 호출자가 넘긴다: `nowRef` = `aligned ? judgeNow() : Instant.now()` (진입 F1·SELL 보유시간). F1 BTC H1 봉은 `btcH1MacroSupplier` 가 닫힌 봉 슬라이스로 준다.
- 청산 실행(`closePosition`/`closeAligned`)과 신호 품질 기록 호출은 게이트가 아니라 호출자 몫이다.

## 보존한 차단 사유 문자열 (원문 그대로)

- `EMA200 레짐 필터 — 현재가 EMA200 이하`
- `RANGE 레짐 — 추세 추종 전략 횡보장 신규 진입 차단`
- `BLACK_SWAN_GUARD 발동 — ` + reason
- `BTC_MARKET_GUARD 판정 불가 — ` / `BTC_MARKET_GUARD 발동 — ` + reason (aligned: `blocksEntry()`, 기존: `triggered()`)
- ENTRY_FILTER: `efRes.reason()` 그대로
- `전략 SELL 청산 비활성화 (pnl=%s%%) — TP/SL/TIME_STOP 만 사용`
- `전략 신호: %s -- %s (pnl=%s%%)`, `시간 초과 청산 — 보유 %d시간 ≥ %d시간`, SignalExitGate 사유 그대로

## 시험

- `PaperEvalExecPhase3Test` 14건 통과(진입 5단계 사유·h4 우회, SELL 4건, 매수 최소주문/aligned·기존 avgPrice/만료/H4 비중, 청산 원가).
- `.\gradlew.bat :web-api:test --offline --tests "*PaperEvalExecPhase3Test" --tests "*Paper*"` → BUILD SUCCESSFUL, 결과 XML 합계 214건 실패 0.

## 한계

- 서비스 위임 연결 전이라 원문과 컴포넌트가 당분간 이중으로 존재한다. 통합 때 원문 블록 삭제와 함께 같은 시험을 다시 돌려야 한다.
- 컴포넌트에 `alignedMode` 판별 `isAligned` 와 `runReport` 사본이 있다(원문이 private). 통합 때 한 곳으로 모은다.
- `evaluateLegacyPriceExit`·`saveEvaluatedSignalLog`·`updateUnrealizedPnl` 은 직접 단위 시험이 없다(원문 복사, 통합 후 기존 Paper 시험으로 확인).
