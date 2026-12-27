# PaperTradingService 분해 Phase 1 — 조회·진단·삭제 분리 (2026-12-28)

기준 커밋 `6bd5d87e`. 설계서 `docs/PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md` §2 Phase 1. 로컬 커밋만 했고 push·배포는 하지 않았다.

## 변경 파일
- 신규 `web-api/.../service/PaperSessionQueryService.java` (347줄): getSession, getSessionBalance, getSessionValuation, listSessionValuations, listSessions, getChartCandles, getAllOrders, getOpenPositions, getAllPositions, getOrders, getOverallPerformance, computeRiskMetrics, stdDevPopulation, pendingCloseCount. 본문은 그대로 옮겼다(`SessionValuation`·`PENDING_VALUATION`은 `PaperTradingService.` 접두만 붙임).
- 신규 `web-api/.../service/PaperSessionDeletionService.java` (75줄): deleteSession, bulkDeleteSessions. 검증 순서는 같다.
- 수정 `web-api/.../service/PaperTradingService.java`: **2465 → 2205줄 (−260)**. 공개 메서드 시그니처와 `@Transactional`은 그대로 두고 `queryService()`/`deletionService()`로 위임한다. `sessionStatefulStrategies.remove`는 deleteSession 위임 뒤 PaperTradingService에서 한다(bulk는 종전처럼 정리하지 않음).
- 신규 `web-api/src/test/.../PaperSessionPhase1DecompositionTest.java` (8개 테스트).

## 유지한 계약
- `getSessionValuation`·`listSessionValuations`·`getOverallPerformance`: 두 클래스 모두 `readOnly=true, isolation=REPEATABLE_READ`(리플렉션 테스트). 외부 호출은 PaperTradingService 프록시 트랜잭션 안에서 시작되고 위임 대상도 같은 속성으로 참여한다.
- 보호 66세션(522~587): `SessionDeletionGuard.requireNoProtectedPaper`에서 거절되고 order/position/balance·JDBC 호출 0건.
- 10-인자 `@RequiredArgsConstructor` 생성자는 바꾸지 않았다. 새 서비스는 `@Autowired(required = false)` 필드이며, Spring이 없으면 같은 저장소(삭제는 필드 주입된 `sessionDeletionGuard`)로 지연 생성한다.
- `@Scheduled`, runStrategy/runSessionStrategy, LIVE_ALIGNED 정산·위험한도, 차단 사유 문자열, start/stop* 는 수정하지 않았다. 내부 private `getSession`은 PaperTradingService에 남겼다.

## 검증
```
.\gradlew.bat :web-api:test --offline --tests "*Paper*" --tests "*SessionDeletion*" --tests "*H4Trend*" --tests "*EngineBehaviorParity*"
```
BUILD SUCCESSFUL — 45개 묶음, 196건, 실패 0, 건너뜀 6.

## 한계
- 운영 DB의 REPEATABLE_READ 동작은 실제 PG 통합 시험으로 다시 확인하지 않았다(어노테이션과 위임 경로만 확인).
- 미사용 import 정리는 하지 않았다. 이후 단계(Phase 2+)는 범위 밖이다.
