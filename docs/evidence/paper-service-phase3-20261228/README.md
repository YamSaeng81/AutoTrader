# `PaperTradingService` 분해 Phase 3 완료 증적 (2026-12-28)

## 1. 목표 및 설계서 대조
- 설계서: [PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md](../../PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md) §2 Phase 3 · §3 완료 조건
- **줄 수 축소 결과:**
  - 원복 전 (분해 시작): **2,465줄**
  - Phase 1 후: **2,205줄** (`PaperSessionQueryService`, `PaperSessionDeletionService`)
  - Phase 2 후: **2,166줄** (`PaperMarketDataProvider`)
  - **Phase 3 완료 후: 938줄 (목표 `<= 1,000줄` 달성, -61.9% 축소)**

## 2. Phase 3 신규 전담 서비스 (4종)
| 서비스 | 역할 |
|---|---|
| `PaperAlignedRiskGuard` | `LIVE_ALIGNED` 서킷브레이커(MDD 피크 영속화), 전역 위험 한도(일/주/월 gross loss), 승인 차례 게이트, 30초 급변율 계산 |
| `PaperAlignedSettlement` | `alignedLock` 공유 정지(`stopWithOutcome`/`stopAll`), 2단계 `CLOSING` 정산(`markClosing*`/`settleClosing*`/`restoreAlignedClosing`), 캔들 불가 회차 청산, 실시간 시세 보호(`doOnAlignedRealtimePrice`), `afterCommit`/`runReport` |
| `PaperExecutionEngine` | `executeBuy`(2종, `H4_TREND`/`VolTarget`/`PaperMaxInvestment`/`AlignedEntryExpired`), `closePosition`, `updateUnrealizedPnl`, `saveSignalQuality` |
| `PaperEvaluationGates` | 진입 게이트 5단계 체인(EMA200 → RANGE → BLACK_SWAN → BTC → ENTRY_FILTER), 전략 로그 저장, 기존 PAPER(보호 66세션) `581994e6` 가격 청산 순서, `SELL` `SignalExitGate` 판정 |

## 3. 보존된 불변식
- 10-인자 생성자 시그니처·공개 API·`@Scheduled(fixedDelay=60_000, initialDelay=35_000)`·`REPEATABLE_READ` 스냅샷·보호 66세션(`#522..#587`) 정지/삭제 차단 100% 불변.
- 기존 `Aligned*`/`Sma20*`/`Paper*`/`H4Trend*` 테스트 리플렉션 필드·메서드·`alignedRaceHook`·`alignedReportFailures` 100% 호환.
- 차단 사유 문자열 원문·체결가 공식·`CLOSING` 2단계 정산 순서·`LiveTradingService`·`DynamicTradingService`·Flyway·`docker-compose.prod.yml` 0변경.
- 세부 게이트·체결 분해 노트는 [EVAL_EXEC_NOTES.md](EVAL_EXEC_NOTES.md) 참조.
