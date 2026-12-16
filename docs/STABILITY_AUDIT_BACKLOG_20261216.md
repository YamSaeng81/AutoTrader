# 24/7 운영 안정성·보안 교차 감사 결과 및 후속 백로그 (2026-12-16)

> 작성 기준: `321ec068` 운영 배포 이후 Wave 18~31 다중 에이전트(Gemini·Claude #1 감사·Claude #2 구현) 읽기 전용 감사 및 즉시 패치 결과 종합.  
> 원칙: 운영 중 실거래(`LIVE #216` · `DYNAMIC #95`)·전향 A/B/C(`#607..633`)·보호 세션(`#522..587`)의 매매 판단 및 체결 실행 경로는 오늘 무간섭(0변경)으로 보존하고, 매매 외 경로 P1/P2는 즉시 패치·교차 감사(GO)까지 완료한다.

---

## 1. 오늘 즉시 패치 및 교차 감사 완료 항목 (16:30 증분 배포 포함)

| 분류 | 대상 파일 | 발견 결함 / 리스크 | 적용된 패치 | 검증 · 감사 |
|---|---|---|---|---|
| **FD16 2차 FE 세션** | `crypto-trader-frontend/src/lib/sessionToken.ts`, `login/route.ts`, `proxy.ts` | 세션 쿠키가 `AUTH_SECRET` 원문 고정값(만료·회수 불가) | Web Crypto API HMAC-SHA256 `v1.<exp>.<nonce>.<sig>` 서명 토큰, 만료(7일)·상수시간 검증, 전역 30/분 + IP 10/분 제한, 옛 원문 쿠키 거부(배포 후 1회 재로그인) | FE 185/185 + Claude Wave 19 **GO** |
| **Alpha #6 2단계 PAPER 격리** | `StrategyRegistry`, `StrategyCatalog`, `MarketDataSyncService`, `PaperTradingService`, `paper-trading/page.tsx` | `H4_TREND_EXPANSION` 실자금 차단 및 3게이트(EMA200/BlackSwan/BtcMarketGuard) 정합성 | `readiness=BLOCKED` 100% 실자금 차단, `isH4Trend` 단일 술어 격리(900봉·BTC H4·LL24/Chandelier 전용 청산), Flyway 0건 | 격리 7 + E2E 5 = 12/12 + Claude Wave 20/21/24 **GO** |
| **Alpha #6 전향 점검** | `docs/ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md`, `scripts/ops/report_alpha6_h4_forward_prod.ps1` | 초안 SQL 컬럼 불일치(`strategy_type`/`total_asset_krw`) | 실제 Entity 컬럼(`strategy_name`/`total_krw`) + `BEGIN TRANSACTION READ ONLY` + `ROLLBACK` + `#522..587` 제외 | Claude Wave 24 **GO** |
| **백테스트 잡 엔진 P1** | `AsyncConfig.java`, `BacktestJobService.java`, `WalkForwardBatchRequest.java`, `GlobalExceptionHandler.java` | 큐 포화 시 묵시 드롭(`PENDING` 영구 고착), `catch(Exception)` OOM 고착, 취소 덮어쓰기, 무제한 조합 OOM, `@NotEmpty` 누락 | `AbortPolicy` + 6경로 `dispatchOrMarkFailed` + `catch(Throwable)` + `isCancelledInDb` + 조합 상한 `200` + `RejectedExecutionException` HTTP `503 QUEUE_FULL`(고정 문구) | `BacktestJobStabilityTest` 9/9 + `GlobalExceptionHandlerQueueTest` 3/3 + Claude Wave 24/27/29 **GO** |
| **Upbit WebSocket P1** | `UpbitWebSocketClient.java` | `onClose`/`onError`/Pong 무응답 중복 재연결, half-open 소켓 미종료, `HttpClient` 매번 신규 생성 | `AtomicBoolean reconnectPending` 단일 예약, 세대 번호(`connectionGeneration`) 구소켓 콜백 무시, `abortExistingSocket()`, 공유 `HttpClient`(10s timeout), Ping 60s 단축 | `UpbitWebSocketClientReconnectTest` 3/3 + Claude Wave 27 **GO** |
| **Upbit REST P2** | `UpbitRestClient.java` | 공개 GET 429/5xx 일시 장애 시 즉시 실패 | 공개 GET 4종에 한해 429/502/503/504 최대 2회 지수 백오프 재시도(404 비재시도·`POST /orders` 무간섭) | `UpbitRestClientRetryTest` 3/3 + Claude Wave 29 **GO** |
| **데이터 수집 동시성 P2** | `DataCollectionService.java` | 동일 코인·타임프레임 수동 배치 중복 실행 시 스로틀 장시간 점유 | `inFlightKeys` (`ConcurrentHashMap.newKeySet`) 획득·`finally` 해제, 배치 중복 시 3초 대기 없이 즉시 스킵 | `DataCollectionServiceConcurrencyTest` 4/4 |
| **승격 알림 메모리 누수 P2** | `PaperSessionPromotionService.java` | `notifiedSessions` 집합이 종료 세션 제거 없이 누적 | `notifiedSessions.retainAll(runningIds)` 정리 | `PaperSessionPromotionServiceTest` + Claude Wave 19 **GO** |
| **컨트롤러·CSV 방어 P1/P2** | `BacktestController.java`, `DataController.java`, `CsvExportService.java` | `trades size` 무제한, `compare`/`bulk` ID 무제한, 날짜 범위 미검증, CSV 수식 인젝션, 무필터 `findAll()` OOM | `size ≤ 10,000` 클램핑, ID ≤ 100 검증, `@Valid`, 날짜 역전/3660일 초과 차단, `CsvExportService.q()` 수식 프리픽스 방어(순수 숫자 보존), 무필터 전체 `findAll()` 50,000행 상한 | `BacktestAndCsvInputGuardTest` 9/9 + 통합 테스트 2종 + Claude Wave 34 **GO** |
| **보호 66세션 정지 방어 P1** | `PaperTradingService.java`, `PaperTradingController.java`, `api.ts` | 백엔드 `stop`/`stopAll`이 보호 `#522..587` 검사 없이 정지 가능 | `stopWithOutcome` 보호 세션 `DeletionBlockedException` → HTTP `409 CONFLICT` 거부, `stopAll` 보호 세션 자동 제외, FE 미사용 `api.ts` `stopAll` 제거 | `PaperProtectedSessionStopGuardTest` 5/5 + `H4TrendExpansionPaperIsolationTest` 7/7 |
| **FE 외부 링크 스킴 가드** | `safeUrl.ts`, `safeUrl.test.mjs`, `admin/news-sources/page.tsx`, `admin/reports/page.tsx` | 외부 RSS/Notion URL 비허용 스킴 방어 미비 | 공용 `safeExternalUrl` (`http:`/`https:`만 허용, 제어문자 차단) + `rel="noopener noreferrer"` | FE `187/187` + `tsc` + `next build` |
| **Alpha #6 자본 모델 계량·운영 점검** | `compare_capital_models.py`, `ALPHA6_H4_FORWARD_PAPER_PREREG_20261216.md`, `verify_prod_health_readonly.ps1` | 공유 자본 vs PAPER 4세션 독립 자본 기대치 미계량, 통합 읽기 점검 부재 | Dev/Holdout 자본 모델 비교(거래 100% 일치, Holdout Sharpe `1.037` vs `1.035`, PF `1.86` vs `1.94`, 노출 `~1/4`) + 1-SSH 통합 읽기 전용 점검 스크립트 | `pytest` 3/3 + Dev/Holdout 실측 근거 고정 |

---

## 2. 차기 전용 단계 이월 백로그 (실거래 핵심 경로 — 오늘 무간섭 원칙)

아래 항목은 현재 운영 중인 `LIVE #216` · `DYNAMIC #95` 의 실시간 주문/비상정지 핵심 서비스에 속하거나 대량 스트리밍 구조 변경이 필요하므로, **전용 테스트 스위트와 사용자 명시 승인 하에 별도 단계로 진행**한다.

### B1. `OrderExecutionEngine.pollActiveOrders` 트랜잭션 경계 분리 (Wave 26 P1)
- **근거:** `OrderExecutionEngine.java:1890-1891` (`@Transactional`) 내부에서 주문별 `checkOrderStatus(:1250)` → Upbit `getOrder(:2546, 타임아웃 15초)` HTTP 호출 수행.
- **위험:** 활성 주문 N건 시 DB 커넥션 최대 N×15초 점유 및 1건의 `rollback-only`가 같은 회차 다른 주문 반영까지 되돌릴 가능성.
- **권고 해법:** `pollActiveOrders`에서 외부 `@Transactional` 제거 → 거래소 HTTP 조회를 트랜잭션 밖에서 먼저 수행 → 결과 DB 반영만 주문별 짧은 `TransactionTemplate` + 행 잠금(`FOR UPDATE`)으로 처리.
- **보조 확인:** `cancelOrder(:1498)` · `cancelAllActiveOrders(:1816)`의 HTTP 호출 구간도 동일하게 트랜잭션 분리 검토.
- **현재 완화책:** Grafana `id=37`(Hikari pending) · `id=47`(Hikari pool) · `id=54`(@Async & Hikari) 상시 관측 중이며 현재 실거래 활성 주문 수가 매우 적어(2세션) 즉시 장애 가능성 낮음.

### B2. `LiveTradingService.emergencyStopAll` 격리 및 알림 보강 (Wave 31 P1)
- **근거:**
  1. `OrderExecutionEngine.cancelAllActiveOrders(:1818)`가 세션 종류 구분 없이 모든 활성 `BUY` 주문을 취소해, LIVE 비상정지 시 `DYNAMIC` 매수 주문까지 취소되면서 `DYNAMIC` 세션 자체는 정지되지 않는 비대칭 가능성.
  2. `LiveTradingService.emergencyStopAll(:916-918)`의 세션별 `catch`가 `log.error`만 남기고 텔레그램 경보가 없어, 청산 실패로 `RUNNING`·잔존 포지션이 남았을 때 운영자 즉각 인지 지연 가능.
  3. `emergencyStopAll(:868)` 전체가 단일 `@Transactional`이라 한 세션의 DB 예외가 전체 트랜잭션을 `rollback-only`로 오염시킬 여지.
- **권고 해법:** (1) 세션별 실패 `catch`에 `LIVE_EMERGENCY` 텔레그램 경보 추가, (2) 세션별 청산을 `REQUIRES_NEW`로 격리, (3) `cancelAllActiveOrders`에 `sessionType` 필터 또는 LIVE+DYNAMIC 통합 비상정지 범위 명시.

### B3. `CsvExportService` 전체 거래·전략 로그 스트리밍 전환 (Wave 30 P1 — 임시 상한 50,000행 적용 완료)
- **근거:** `CsvExportService.java`의 무필터 `exportBacktestTrades(null)` · `exportStrategyLogs(null, null)`은 `MAX_UNFILTERED_EXPORT_ROWS = 50_000` 페이지 상한으로 1차 OOM 방어를 완료했으나, 향후 50,000건 초과 전체 내보내기가 필요할 경우 `StreamingResponseBody` + 페이지 단위 스트리밍으로 전환 권고.

### B4. `BacktestJobService` 취소 원자적 갱신 및 `DataCollectionService` 구간 분할 (Wave 24/28 P2)
- **근거:** `BacktestJobService`의 `isCancelledInDb`와 최종 `save` 사이 수 ms 경합 창은 조건부 JPQL `UPDATE ... WHERE status <> 'CANCELLED'`로 0ms화 가능; `DataCollectionService.collectSingle`은 월 단위 구간 분할 저장으로 장기 `M1` 수집 시 힙 피크 절감 가능.

### B5. `StrategyWeightOptimizer.java` 리터럴 NUL 바이트(`0x00`) 치환 및 `@Scheduled` TZ 명시 (Wave 35/36 P2)
- **근거:** `StrategyWeightOptimizer.java`(:148, :152×2, :234, :310, :354, :396)에 타임프레임 구분자용 `\0` 대신 리터럴 `0x00` 바이트 7개가 포함되어 `git`/`grep`이 바이너리 파일로 오인함. 또한 `:172` `@Scheduled(cron = "0 0 21 * * *")` 주석은 `06:00 KST (UTC 21:00)`이나 `zone` 미지정.
- **권고 해법:** 리터럴 `0x00` 7개를 Java 이스케이프(`'\u0000'`/`"\u0000"`, 주석 `\0`)로 치환(런타임 동작 불변)하고 `zone` 명시 여부를 운영 스케줄 정책에 맞춰 정비.

