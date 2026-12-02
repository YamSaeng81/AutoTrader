# 기동 직후 KRW-BLAST/BONK/STORJ 404 출처 — 정적 추적(48f44109)

12-02 Claude 로컬 조사. **운영 조회·새 수집·예외 완화·데이터 삭제·설정 변경 0.** 제품 변경 없음. 근거는 고정 SHA `48f441098fbb09ac4a0998113b5ff6cb4a9ce3cf`의 소스와 기존 인수 기록 [startup404-detail.json](../review-runner-lease-20261202/startup404-detail.json)뿐이다. BONK/STORJ/BLAST의 거래지원 종료 여부는 추정하지 않는다. 사실로 다루는 것은 "업비트 캔들 API가 `404 Code not found`를 돌려줬다"는 것까지다.

## 결론(가장 유력한 출처, 확정은 아래 읽기 1회 필요)

**`SignalQualityService.catchupOnStartup`**(ApplicationReadyEvent, @Async)에서 시작된다. 이 처리기는 과거 `strategy_log`의 미평가 신호를 평가하면서 `fetchClosePrice` → `UpbitRestClient.getCandles(coin,"minutes",60,target,1)`을 호출한다. 이때 404 마켓이 프로세스당 마켓 1회씩 ERROR를 남긴다.

| 관측 사실(인수 기록) | 소스상 대응 |
|---|---|
| backend 기동 02:12:07Z 뒤 24~27초(02:12:31~34Z)에 발생 | ApplicationReadyEvent 직후 비동기 Catchup. 5분 지연 정기 실행이 아니다 |
| 로거 UpbitRestClient, ERROR, URL에 `market=KRW-…` | `getCandles`만 URL을 포함한 ERROR를 남긴다(UpbitRestClient.java:91). ticker 404는 WARN, orderbook ERROR는 마켓을 찍지 않는다 |
| **마켓당 정확히 1건**, 다른 ERROR 0건 | `fetchClosePrice`는 404를 `delistedMarkets`(프로세스 메모리 집합)에 넣고 같은 프로세스에서는 다시 호출하지 않는다. 예외는 WARN(`[SignalQuality] … 거래소에 없다(404)`)과 DEBUG로만 남는다(SignalQualityService.java fetchClosePrice) |
| 재기동할 때마다 반복(12-01 22시 보고에도 같은 3마켓) | 소스 주석: "재시작하면 마켓당 1회는 다시 호출한다". 미평가 행은 저장되지 않아 영구히 남는다("남는 문제(별도 사안)"). 주석에 10-01 운영 실측으로 KRW-BONK 520건·KRW-STORJ 154건이 기록돼 있다 |

## 경로 연결표(48f44109)

| 경로 | 시점 | 마켓 선택 | 404 시 로그 | 이번 3건과 일치 |
|---|---|---|---|---|
| SignalQualityService.catchupOnStartup → evaluateLoop/evaluateHoldBaselineLoop → fetchClosePrice | 기동 직후(비동기) + 30분 주기(첫 5분 지연) | 전역 `strategy_log`의 미평가 BUY/SELL(4h/24h)과 HOLD 기준선(시간대별 1건). **세션 종류(REAL/PAPER/DYN_PAPER) 필터 없음**. 과거에 기록된 코인이 그대로 대상 | UpbitRestClient ERROR 1 + SignalQuality WARN 1(첫 1회), 이후 호출 0 | **예** |
| MarketDataSyncService.syncMarketData(첫 실행 즉시, 60초 주기) | 기동 즉시 | RUNNING 단일코인 PAPER·LIVE 세션 coinPair + 위험관문 KRW-BTC | UpbitRestClient ERROR + UpbitCandleCollector `캔들 수집 실패` ERROR(2건 이상) | 아니오(ERROR 개수가 다름) |
| DynamicTradingService.tick → loadCandles → fetchWithCache | initialDelay 50초 | RUNNING 동적 세션 감시목록 | collector ERROR + `[Dynamic] 캔들 조회 실패` WARN | 아니오(시점·개수) |
| WatchlistFilterService.buildWatchlist | 감시목록 갱신 때(세션 설정 60분) | **매번 실시간 `market/all`**에서 KRW 목록을 새로 받는다(장기 마켓 캐시 없음) | 현재 목록에 없는 코인은 새로 선택하지 않는다 | 아니오 |
| MarketTrendScanner.scanTopCoins | 보고서 생성 때 | 실시간 `market/all` | DEBUG | 아니오 |
| LogAnalyzerService.fetchPriceChange | 정기 보고 시각 | 로그의 코인 | DEBUG(호출 자체는 UpbitRestClient ERROR) | 시점이 다름. 22시 보고 구간에는 섞일 수 있음 |

따라서 이 404는 거래·감시 판단 경로가 아니다. **과거 신호 품질 평가의 백로그**가 원인이며, 신규 주문·#94 임대·한도와는 연결되지 않는다. 현재 감시목록 선택은 실시간 마켓 목록을 쓰므로 404 마켓을 새로 고르지 않는다.

## 확정용 읽기(다음 승인된 읽기에서 1회, 이번에는 실행하지 않음)

1. backend 로그에서 각 ERROR 바로 뒤 같은 마켓의 `[SignalQuality] KRW-… 는 거래소에 없다(404)` WARN이 있는지 확인한다. 같은 스레드에 `[SignalQuality] 시작 Catchup 시작/완료`가 앞뒤로 있으면 확정이다.
2. 읽기 전용 SQL: `strategy_log`에서 coin_pair가 세 마켓인 행 중 price_after_4h 또는 price_after_24h가 NULL이고 signal_price가 NOT NULL인 행을 signal·session_type별 건수와 최소/최대 created_at으로 센다. 행을 바꾸거나 지우지 않는다.

## 보완 선택지(총괄 판정 전 미구현)

- A(현행 유지): 재기동마다 3건 ERROR는 그대로 두고 인수 경고 규칙(정확히 이 조합만)을 유지한다. 비용 0, 소음은 남는다.
- B(호출 전 거르기): Catchup 전에 실시간 `market/all`에 없는 코인의 행을 이번 실행에서 건너뛴다(행은 그대로). 404 호출과 ERROR가 0이 된다. 다만 '목록에 없음' 판정을 새로 도입하는 것이므로 별도 후보·반례·직접 시험이 필요하다.
- C(백로그 종결 표지): 영구 404 행에 평가 불가 표지를 저장한다. 데이터 쓰기이므로 이번 범위 밖이다.
- 로그 등급만 낮추는 방식은 분류 완화라 제안하지 않는다(N03 원문 🔴 유지).
