# PaperTradingService 분해 Phase 2 — 시세·캔들 공급 분리 (2026-12-28)

기준 커밋 `15530c86`, 설계서 `docs/PAPER_TRADING_SERVICE_DECOMPOSITION_DESIGN_20261221.md` §2 Phase 2. 로컬 커밋만, push·배포 없음.

## 변경 파일
- 신규 `web-api/.../service/PaperMarketDataProvider.java` (`@Service`, 필수 `MarketDataCacheRepository`, 선택 `CandleFreshnessGuard`·`UpbitRestClient`·`EntryClock`)
- 수정 `web-api/.../service/PaperTradingService.java` — 2205줄 → 2166줄 (Get-Content 기준; 시세·캔들 12개 메서드 본문을 공급자 위임으로 교체)
- 신규 `web-api/src/test/.../PaperMarketDataProviderPhase2Test.java` (9건)

## 보존 계약
- 10-인자 Lombok 생성자 무변경. 공급자는 `@Autowired(required = false)` 필드, 없으면 `marketData()`가 같은 저장소로 대체 공급자를 만든다.
- `ReflectionTestUtils` 호환: 서비스의 `entryClock`·`candleFreshnessGuard`·`upbitRestClient` 필드를 유지하고 호출마다 공급자의 덮어쓰기 인자(`judgeNow(EntryClock)`, `freshCandles(..., guard)`, `btcMarketGate(..., guard)`, `alignedCandlesFor/h4TrendCandlesFor(..., clock)`, `fetchCurrentPrice(coin, client)`)로 넘긴다.
- 캐시 키 동일: `timeframe`, `timeframe@판단시계`, `H4@h4trend900[@판단시계]`, `H1@entryFilter600[@판단시계]`. 조회 창(`CANDLE_LOOKBACK`, 900봉, 600시간)·마감봉 절단 수식·현재가 폴백 순서 동일.
- `judgeNow`: `EntryClock` 있으면 `now()`, 없으면 `Instant.now()`.
- `refreshAlignedCoins`/`settleClosingFromMarkBook`, `alignedCandleProblem`/`alignedBtcGate`는 서비스 내부 상태(`alignedCoins`, `markPriceBook`, 정산)와 결합되어 서비스에 남겼다(내부의 `judgeNow`·`closedCandleSliceAt`·`alignedCandlesFor` 호출은 위임 경유).
- `@Scheduled`, 차단 사유 문자열, 조회/삭제 서비스 위임은 손대지 않았다.

## 테스트
`.\gradlew.bat :web-api:test --offline --tests "*Paper*" --tests "*H4Trend*" --tests "*EngineBehaviorParity*" --tests "*EntryPriority*"` → BUILD SUCCESSFUL. 결과 XML 49개, 221건(건너뜀 6, 실패 0, 오류 0). 신규 Phase2Test 9건 통과.
