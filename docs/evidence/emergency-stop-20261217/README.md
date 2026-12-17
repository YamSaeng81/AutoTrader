# 2026-12-17 05:50 KST 실거래 동시 비상정지 — 원인 판정

- **근거:** 사용자 실행 `diagnose_emergency_stop_readonly.ps1` 출력(조회 `2026-12-17 17:03:32 KST`, 스크립트는 브랜치 `claude/emergency-stop-20261217` `48ec97d8` 판). 원문은 사용자 붙여넣기이며 저장소에 싣지 않았다(보호 세션 행은 스크립트가 제외). 판정 기준표: [CODE_PATH_ANALYSIS.md](CODE_PATH_ANALYSIS.md) §5.
- **판정 상태:** 실행 경로 **확정**, 직접 원인 (b) `d2a10986` **배제**, 궁극 원인 (a) 업비트 측 지연 vs (c) 이 서버의 헬스체크 연결·경로 문제는 **미확정(추가 읽기 1회 필요)**.

## 1. 시간순 (로그는 UTC, 괄호 KST)

| 시각 | 사건 | 근거 |
|---|---|---|
| 20:05:01 (05:05:01) | DYNAMIC #95 `KRW-LIT` 매수 FILLED (주문 12440) | [3] |
| 20:48:55 (05:48:55) | 헬스체크 `GET /v1/market/all` 실패 1/3 `request timed out (10001ms)`, `UP → DEGRADED` | [5a] |
| 20:49:35 (05:49:35) | 실패 2/3 timeout 10002ms | [5a] |
| 20:50:15.277 (05:50:15) | 실패 3/3 → `DEGRADED → DOWN`, `ExchangeDownEvent 발행 (Upbit API 연속 3회 연결 실패)` | [5a] |
| 20:50:15.958~.984 | LIVE 전체 비상정지: 주문 취소 0건, **1개 세션(#216) 정지** | [5a], [1] `stopped 05:50:15` |
| 20:50:15.987~16.029 | DYNAMIC 실자금 1건(#95) 거래소 장애 비상정지 전환 | [5a], [1] `stopped 05:50:16` |
| 20:50:16.147 (05:50:16) | #95 `KRW-LIT` 시장가 **매도 제출·FILLED**(주문 12441, 손익 -4 KRW) | [5a], [3], 텔레그램 100289 |
| 20:50:16 | 텔레그램 `EXCHANGE_DOWN`·`SESSION_STOP(세션#216)`·`DYN_EMERGENCY` 모두 success=t | [2] |
| 20:50:56 / 20:51:36 | 실패 4회·5회(모두 10초 timeout) | [5a] |
| 20:52:15 (05:52:15) | 헬스 200 응답이지만 9,270ms → `DOWN → DEGRADED` | [5a] |
| 20:52:45 (05:52:45) | `DEGRADED → UP`, `ExchangeRecoveredEvent`. LIVE 자동 재시작 시도 1건 → **#216은 제한시험이라 거절**(EMERGENCY_STOPPED·started_at 유지). 텔레그램 `EXCHANGE_RECOVERED` | [5a], [2] |

헬스체크 이상 구간은 약 **3분 50초**(05:48:45경~05:52:45)이다. 자금 잔여 0은 #95 보유 포지션을 비상정지 경로가 **시장가 청산한 결과**다(정지 전부터 0이 아니었다).

## 2. 판정

1. **실행 경로 — 확정(높음).** `ExchangeHealthMonitor.checkHealth()`(30초 간격, 자체 `HttpClient`, 10초 timeout)가 `market/all` 3회 연속 timeout → DOWN → `LiveTradingService.onExchangeDown`(@Order 10) → `DynamicTradingService` 실자금 정지. 서킷브레이커(cb_cnt 0, reason 없음)·수동 정지·DB 오류 흔적 없음.
2. **(b) `d2a10986` 직접 원인 — 배제(높음).** 헬스체크는 `UpbitRestClient`·`UpbitWebSocketClient`를 쓰지 않는 별도 `HttpClient`이며 마지막 변경은 `1e57b214`(FD10)로 `d2a10986`과 무관하다. WS 관련 줄(`WebSocket 연결 해제 감지` 20:50:16.030, `재연결 — 끊김 0초` 20:50:16.061)은 **DOWN 선언 뒤**에 나온다. 첫 실패 이전 구간의 `Pong 응답 없음`/`공개 GET 일시 오류` 유무는 [5b]가 마지막 300줄(20:55 이후 캔들 수집 줄)로 잘려 **확인하지 못했다** → 간접 영향(요청량 증가로 인한 제한)은 §3 추가 읽기로 닫는다. 다만 실패 형태가 429가 아니라 timeout이라 간접 경로 가능성도 낮다.
3. **(a) 업비트 측 vs (c) 서버 측 — 미확정.**
   - 전면 장애 반대 근거: DOWN 1초 뒤 같은 `api.upbit.com`에 #95 매도 주문이 **정상 제출·체결**됐고 WS도 즉시 재연결됐다. 업비트 전체가 멈춘 상황은 아니다.
   - 남는 후보: (a) 업비트 시세(quotation) API `market/all` 응답만 일시 지연, (c) 헬스체크 전용 `HttpClient`의 재사용 연결이 멈춰 요청마다 timeout(새 연결을 쓰는 다른 호출은 정상), 또는 서버 네트워크 경로 일시 지연.
   - 공개 검색에서 12-17 새벽 업비트 점검 공지는 찾지 못했다. 캔들 결측 줄(19:00Z 저유동 4종목)은 체결 없는 봉으로 이 사건과 무관하다.

## 3. 남은 확인 (사용자 실행, 읽기 전용 1회)

같은 스크립트를 좁은 구간으로 다시 실행하면 [5b]가 잘리지 않는다.

```powershell
.\scripts\ops\diagnose_emergency_stop_readonly.ps1 -LogSinceUtc 2026-12-16T20:47:30Z -LogUntilUtc 2026-12-16T20:53:30Z
```

판정 규칙: 20:48:45~20:52:15 사이 `UpbitCandleCollector 캔들 수집 완료`·ticker 등 **다른 공개 REST 호출이 정상**이면 (c) 헬스체크 연결 문제 유력, 이들도 timeout/지연이면 (a) 업비트 시세 API 지연 유력. `Pong 응답 없음`·`공개 GET 일시 오류(status=429)`가 첫 실패 전에 몰려 있으면 (b) 간접 영향 재검토.

## 4. 재개 관련 고정 사실

- **LIVE #216 재개 불가:** `DAILY_SMA20`은 `LIMITED_TEST_STRATEGIES`(`LiveTradingService.java:195`)라 자동 재시작을 거절했고(로그 20:52:45), 수동 재시작도 `CREATED`·`started_at` 없음만 허용한다. 실거래 LIVE를 다시 하려면 새 세션 생성·`TRIAL_COST_CAP_MEMBERS` 등록이 필요하다(사용자 결정).
- **DYNAMIC #95:** 거래소 장애 정지는 자동 재개하지 않는다(텔레그램 원문 "복구 후에도 자동 재개되지 않습니다"). 가용 9,398 KRW.
- **결함 후보(구현 안 함, 승인 대상):** 약 4분 동안 시세 API 하나가 느려진 것만으로 56일 제한시험이 영구 종료됐다. 헬스 판정이 한 엔드포인트(`market/all`, 응답이 큼)에 대한 단일 연결 프로브 3회(약 80초)에만 기대고, 같은 시각 주문·체결이 정상인 반대 증거를 보지 않는다. 후보: 가벼운 엔드포인트, 실패 시 연결 재생성, 다른 REST/WS 틱 신선도와 교차 확인 후 DOWN. 진입이 막히거나 세션이 끝나는 안전장치도 결함으로 보는 운영 목표에 따라 별도 설계·승인 항목으로 남긴다.
