# 2026-12-17 05:50 KST 동시 비상정지 — 코드 경로 및 로그 판정표

## 1. 범위·확정 사실·판정 유보

- 대상: LIVE #216(DAILY_SMA20/KRW-BTC/H1), DYNAMIC #95(CMI_V2/H1). 정지 시각·DYN_EMERGENCY 1건·잔여 포지션/미결/정산대기 0건은 **과제에서 전달된 관측**이며 이 작업에서 운영 자료를 직접 검증하지 않았다.
- 로컬 HEAD는 `0a59b19a75d23c6a265d0d8b4d0a29531da0139f`. 운영 소스 기준은 사용자 지정 `2c6ec2ce`(V103). `git merge-base --is-ancestor d2a10986 2c6ec2ce` 및 `git merge-base --is-ancestor 2c6ec2ce HEAD`는 모두 종료코드 0: **d2a10986은 운영 기준에 포함된다**. `git diff --name-only 2c6ec2ce -- web-api/src/main/java exchange-adapter/src/main/java` 출력은 비어 있어 아래 분석 대상 Java는 운영 기준과 동일하다.
- 검토: 로컬 소스 검색, 호출자 추적, `git diff d2a10986^ d2a10986` 전체 변경. 운영 서버·DB·SSH·Upbit API 접속 및 진단 스크립트 실행은 0회. 보호 PAPER 세션의 데이터·성과는 열람하지 않았다. 이 파일만 작성했다.
- **현재 가장 잘 맞는 실행 경로는 독립 REST 헬스체크 3회 실패 → ExchangeDownEvent → LIVE 전체 + DYNAMIC REAL 정지다. 원인 (a) 실제 거래소 장애인지 (c) 이 서버의 통신/실행 문제인지는 아직 미확정이다.** DYN_EMERGENCY 본문이 '거래소 연결 끊김 비상 정지 완료'인지 먼저 확인해야 한다. WS 변경 (b)을 직접 원인으로 단정할 근거는 없다.
- 정지 후 잔여 0건만으로 정지 직전에도 0건이었다고 단정하지 않는다. 동일 '분'에 정지된 것과 동일 이벤트로 정지된 것도 구분한다.

### 근거 경로 표기

아래 `LiveTradingService.java:319` 등의 표기는 실제 파일명과 줄 번호다. 서비스 파일의 공통 경로는 `web-api/src/main/java/com/cryptoautotrader/api/service/`, 컨트롤러는 `web-api/src/main/java/com/cryptoautotrader/api/controller/`, 상수는 `web-api/src/main/java/com/cryptoautotrader/api/util/TradingConstants.java`, Upbit 파일은 `exchange-adapter/src/main/java/com/cryptoautotrader/exchange/upbit/`다. 줄 번호는 위 운영 기준과 동일한 현재 소스 기준이다. 로그 표의 `{}` 및 `%` 형식은 소스 원문을 보존했다.

## 2. EMERGENCY_STOPPED를 쓰는 전체 제품 코드 경로

제품 Java의 `setStatus("EMERGENCY_STOPPED")`는 LIVE 2곳(단건/전체), DYNAMIC 2곳(일반/거래소 전용)뿐이다. 호출자는 HTTP 수동 정지, 각 세션의 서킷브레이커, 공통 ExchangeDownEvent다. 워치독·포지션 한도·일일 건전성 점검은 이 상태를 직접 쓰지 않는다.

| 진입 경로 | 트리거·시간·범위 | 저장되는 값 | 텔레그램·반복 억제 | 근거 |
|---|---|---|---|---|
| 헬스체크 → 공통 DOWN | `/v1/market/all` 독립 HTTP GET. initialDelay 10초, **fixedDelay 30초**. 연결/요청 타임아웃 각 10초. HTTP 200 이외 또는 예외 연속 3회 이상, 상태가 DOWN으로 바뀔 때 이벤트. 성공 200이면 실패 횟수 0. 200 응답 >3000ms는 DEGRADED이며 실패 누적 아님 | 이벤트 reason=`Upbit API 연속 %d회 연결 실패`. 비200도 이 reason이므로 '연결 실패'라는 문구만으로 TCP 실패로 해석하면 안 됨 | 이벤트 한 번당 하위 경로 발송. DOWN 상태를 유지하면 같은 상태 이벤트 재발행 없음. UP/DEGRADED 뒤 다시 DOWN이면 재발행 가능. 15분 공통 쿨다운 없음 | ExchangeHealthMonitor.java:35, ExchangeHealthMonitor.java:46, ExchangeHealthMonitor.java:88, ExchangeHealthMonitor.java:254 |
| DOWN → LIVE 전체 | 동기 리스너 `@Order(10)` → `self.emergencyStopAll(false)`. LIVE 테이블 RUNNING 전체. **이 메서드만으로 DYNAMIC은 정지하지 않음** | `status=EMERGENCY_STOPPED`, `stopped_at=Instant.now()`. **CB reason/triggered_at/trip_count는 쓰지 않음**(기존 값 있으면 보존) | 먼저 `EXCHANGE_DOWN`, 각 세션은 `SESSION_STOP`(본문 '실전매매 비상 정지'). `LIVE_EMERGENCY` 호출 없음. 쿨다운 없음 | LiveTradingService.java:317, LiveTradingService.java:868, LiveTradingService.java:906, TelegramNotificationService.java:146, TelegramNotificationService.java:188 |
| DOWN → DYNAMIC REAL 전체 | 같은 이벤트의 동기 리스너 `@Order(20)`; RUNNING 중 `!isPaper()`만. 활성 매수 취소, 청산, 실패 시 잔여 OPEN/CLOSING 정리 대기 등록 안전망, 상태 갱신 순. 안전망까지 실패하면 상태 전환하지 않고 실패 집계 | `status=EMERGENCY_STOPPED`, `stopped_at=now`. **CB 필드는 쓰지 않음** | 정지 결과 전체를 **DYN_EMERGENCY 한 건**으로 집계(실패 목록도 포함), 대상 없으면 발송 없음. 쿨다운 없음. 자동 재개 없음 | DynamicTradingService.java:845, DynamicTradingService.java:875, DynamicTradingService.java:909, DynamicTradingService.java:930 |
| LIVE 단건 수동/API | HTTP 비상정지 → emergencyStopSession. expectedStartedAt 버전은 실행 회차 검증 후 동일 경로. 수치 임계값 없음. 주문 취소·강제 청산 후 상태 갱신 | status/stopped_at, 기본 overload는 CB 필드 변경 없음 | `SESSION_STOP` emergency=true. 쿨다운 없음. 다른 세션 정지 안 함 | TradingController.java:128, LiveTradingService.java:694, LiveTradingService.java:815 |
| LIVE 전체 수동/API | 전체 비상정지 API → emergencyStopAll(false). RUNNING LIVE 전체. **dryRun=true는 로그만 남기며 상태 전환 없음** | status/stopped_at, CB 필드 변경 없음 | 각 세션 `SESSION_STOP`; HTTP 호출 자체는 `EXCHANGE_DOWN`/`LIVE_EMERGENCY` 발송 안 함 | TradingController.java:225, TradingController.java:233, LiveTradingService.java:895 |
| DYNAMIC 단건 수동/API | 컨트롤러 → emergencyStop, expectedStartedAt overload도 실행 회차 검증 후 동일. 활성 매수 취소·청산 후 상태 갱신 | status/stopped_at, 기본 overload는 CB 필드 변경 없음 | **일반 emergencyStop 자체에는 텔레그램 호출 없음**. 다른 세션 정지 안 함 | DynamicSessionController.java:97, DynamicTradingService.java:739, DynamicTradingService.java:814 |
| LIVE 서킷브레이커 | 60초 fixedDelay 평가마다 각 세션 평가. circuitBreakerEnabled=true일 때 MDD ≥ 설정 임계값(널이면 10%), 또는 연속 확정 손실 ≥ 설정 횟수(널이면 5). 한 번 판정으로 발동하며 'N번 연속 체크' 아님 | 단건 비상정지와 같은 갱신으로 CB triggered_at=now, reason=판정문, trip_count+1, status/stopped_at | `SESSION_STOP`; `LIVE_EMERGENCY` 아님. 해당 세션만 | LiveTradingService.java:1093, LiveTradingService.java:1149, RiskManagementService.java:489 |
| DYNAMIC 서킷브레이커 | processTick의 RUNNING 재조회 후 동일 정책. 과거 청산 중 현재 startedAt 이후 확정 손익 기준. 각 세션 독립 평가 | triggered_at/reason/trip_count+1 및 status/stopped_at | 비상정지 성공 후 `DYN_EMERGENCY` ('서킷 브레이커 발동 — 비상 정지'). 쿨다운 없음. 해당 세션만 | DynamicTradingService.java:1054, DynamicTradingService.java:1065, DynamicTradingService.java:1075 |

**서킷 reason 원문**: `MDD %.2f%% 초과 (한도: %.2f%%, 피크: %s → 현재: %s)` 또는 `연속 손실 %d회 초과 (한도: %d회)` (RiskManagementService.java:512, RiskManagementService.java:534). 피크가 없거나 비양수면 초기 자본 기준. 확정 비용을 모르는 청산은 손실/이익으로 세지 않고 연속 집계를 끊으며 ENTRY_UNDETERMINED로 신규 진입만 막는다(RiskManagementService.java:502, RiskManagementService.java:520, RiskManagementService.java:537). 실제 risk_config 설정은 이번 작업에서 읽지 않았으므로 기본값을 운영값이라고 쓰지 않는다.

**동시 정지 보장 범위**: 공통 이벤트가 두 리스너를 차례로 부르며 DB 전체가 하나의 원자적 정지 트랜잭션인 것은 아니다. LIVE 리스너 바깥은 try/catch로 격리되지 않으므로 앞 단계 예외가 DYNAMIC 호출을 막을 가능성이 있다. LIVE 내부는 세션별 실패를 기록하고 계속하며, DYNAMIC은 리스너 전체 및 세션별 예외를 격리한다(LiveTradingService.java:319, LiveTradingService.java:917, DynamicTradingService.java:848, DynamicTradingService.java:869). 이번처럼 둘 다 정지라면 양쪽 완료 로그를 확인한다.

### 정지 경로의 주요 로그 원문

| 위치 | warn/error 문자열 그대로 |
|---|---|
| ExchangeHealthMonitor.java:115 | `거래소 비정상 응답: status={}, latency={}ms (연속 실패 {}/{}회)` |
| ExchangeHealthMonitor.java:131 | `거래소 연결 실패 ({}/{}회): {} ({}ms)` |
| ExchangeHealthMonitor.java:135 | `거래소 연속 {}회 실패 — DOWN 선언` (예외 분기) |
| ExchangeHealthMonitor.java:262 | `거래소 DOWN 감지 — ExchangeDownEvent 발행 ({})` |
| LiveTradingService.java:320 | `거래소 DOWN 이벤트 수신 -- 모든 실전매매 세션을 비상 정지합니다.` |
| LiveTradingService.java:819 / LiveTradingService.java:836 | `실전매매 세션 비상 정지: id={}` / `실전매매 세션 비상 정지 완료: id={}` |
| LiveTradingService.java:869 / LiveTradingService.java:922 | `전체 비상 정지 실행! (dryRun={})` / `전체 비상 정지 완료: {}개 세션 {} (dryRun={})` |
| LiveTradingService.java:918 | `세션 비상 정지 실패 (id={}): {}` |
| DynamicTradingService.java:825 | `[Dynamic] 세션 비상 정지 완료: id={}` |
| DynamicTradingService.java:858 | `[Dynamic] 거래소 연결 끊김 감지 (사유: {}) — 실자금 동적 세션 {}건 비상 정지 시작` |
| DynamicTradingService.java:870 | `[Dynamic] 거래소 장애 비상 정지 실패 (id={}): {}` |
| DynamicTradingService.java:914 | `[Dynamic] 거래소 장애 중 활성 매수 취소 실패 — 상태 전환 계속 진행 (id={}): {}` |
| DynamicTradingService.java:922 | `[Dynamic] 거래소 장애 중 포지션 강제 청산 실패 — 잔존 포지션 정리 대기 등록 안전망 실행 (id={}): {}` |
| DynamicTradingService.java:934 | `[Dynamic] 거래소 장애 비상 정지 상태 전환 완료: id={} (사유: {})` |
| DynamicTradingService.java:883 / DynamicTradingService.java:886 | `[Dynamic] 거래소 장애 비상 정지 텔레그램 알림 실패: {}` / `[Dynamic] 거래소 연결 끊김 리스너 처리 중 예기치 못한 오류: {}` |
| LiveTradingService.java:1151 / DynamicTradingService.java:1068 | `서킷 브레이커 발동 (sessionId={}): {}` / `[Dynamic] 서킷 브레이커 발동 (id={}): {}` |

## 3. 비상 알림과 비상 상태를 혼동하지 않을 경로

| 경로 | 조건/동작·상태 | 알림·억제 | 근거 및 주요 로그 원문 |
|---|---|---|---|
| PositionLimitMonitor | 10초 fixedDelay(initial 25초). 포지션 한도 도달: auto-stop=false 기본은 경보/진입차단, true는 **일반 stopSession → STOPPED**. 판정불가 기본 180초 이상은 경보만. 동시 EMERGENCY_STOPPED 원인 아님 | 도달은 RISK_LIMIT(처리 기록으로 중복 방지), 판정불가는 세션 종류별 DYN_EMERGENCY/LIVE_EMERGENCY 한 번, 복구 CUSTOM. 재시작 시 메모리 타이머 초기화 | PositionLimitMonitor.java:61, PositionLimitMonitor.java:86, PositionLimitMonitor.java:109, PositionLimitMonitor.java:155. `[포지션 한도] 자동 정지 실패 {}: {}`, `🔴 [포지션 한도] {} {} 포지션 #{} → {}: {} | {}`, `🔴 [포지션 한도] {}` |
| LIVE SL 워치독 | 60초마다 RUNNING+OPEN, 마지막 실제 SL 점검이 3분보다 오래됐거나 없음 → 강제 REST 갱신 시도. **세션 정지 없음** | LIVE_EMERGENCY. 세션+원인 동일하면 15분 억제. INVALID_PRICE는 억제 제외. OPEN 없음/실제 점검 정상화면 쿨다운 제거 | LiveTradingService.java:2986, LiveTradingService.java:3005, LiveTradingService.java:3021. `[§9] SL 미점검 경고: sessionId={} coin={} 마지막체크={} ({}분 초과)`, `[§9] LIVE SL 워치독 경보 쿨다운 억제: sessionId={} coin={} cause={} lastSent={}` |
| DYNAMIC SL 워치독 | 60초마다 RUNNING+실제 OPEN; 3분 미점검 → 재구독/REST 갱신. REST 실패·가격 이상·미구독이면 즉시 사람 경보, 그 외 연속 미점검 5회부터. STALE도 조회 자체는 fetched=true라 5회 기준 적용. **정지 없음** | DYN_EMERGENCY. 동일 세션+원인 15분 억제, INVALID_PRICE 제외. 정상 복귀/OPEN 없음 시 초기화 | DynamicTradingService.java:4094, DynamicTradingService.java:4138, DynamicTradingService.java:4183. `[Dynamic][§9] SL 미점검: sessionId={} coin={} 마지막체크={} ({}분 초과, 연속 {}회, WS구독={}, REST강제갱신={} {})`, `[Dynamic][§9] SL 워치독 경보 쿨다운 억제: sessionId={} coin={} cause={} lastSent={}` |
| WS REST 폴백 | WS 해제 또는 전역 실제 WS 틱 stale ≥30초 → 5초마다 공개 ticker 조회. **DOWN 상태 전이/정지 없음** | 직접 비상정지 알림 없음 | ExchangeHealthMonitor.java:185, ExchangeHealthMonitor.java:224, ExchangeHealthMonitor.java:248, LiveTradingService.java:2892. `[§9] WS 이상(끊김/틱정지) >{}초 지속 — REST ticker fallback 활성화 (감시 코인 {}개 {})` |
| 일일 운영 건전성·스케줄 감시 | 결과/누락/오류 경보이며 직접 emergencyStop 호출 없음 | HEALTH_CHECK_ALERT / WATCHDOG_ALERT | OperationalHealthCheckService.java:128, OperationalHealthCheckService.java:382, ScheduledJobWatchdogService.java:132, ScheduledJobWatchdogService.java:166 |
| 전략 폐기 기준 | auto-stop 켠 경우에도 일반 정지 호출. EMERGENCY_STOPPED 원인 아님 | 별도 폐기/리스크 경보 | StrategyKillCriteriaService.java:428 |

그 밖의 DYN_EMERGENCY: 매도 롤백 후 세션 비가동/다른 코인 감시로 재결속 불가(DynamicTradingService.java:3415, DynamicTradingService.java:3445), 보유 원금이 가용 잔고에 풀린 정합성 이상(정상 복귀 전 한 번, DynamicTradingService.java:3891). 이들도 알림 자체가 세션 비상정지를 뜻하지 않는다. LIVE_EMERGENCY 역시 보호 매도 보류(LiveTradingService.java:2853), 미추적 잔고 확정(연속 의심 후 6시간 쿨다운, LiveTradingService.java:3120, LiveTradingService.java:3375), 공유 시가 갱신 장애(HeldMarkRefresher.java:237) 등에 쓰인다.

### DYN_EMERGENCY 한 건, LIVE_EMERGENCY 없음의 해석

1. **공통 DOWN의 정상 유형 분리**: DYNAMIC 집계 DYN_EMERGENCY 1건 + LIVE EXCHANGE_DOWN/SESSION_STOP. LIVE_EMERGENCY 부재가 정상이다. DYNAMIC 서킷 1건 + LIVE 서킷 SESSION_STOP도 가능하지만 두 CB reason/로그가 각각 필요하다.
2. **15분은 SL 워치독의 세션별·원인별 억제다**. Telegram 서비스 전역 type 쿨다운이 아니며 거래소 DOWN 집계나 CB 알림을 억제하지 않는다. SL 본문 한 건이라면 별도로 정지 원인을 찾아야 한다.
3. 전송 실패/큐 포화만으로 'DB 알림 행 없음'까지 설명되지는 않는다. DYN_EMERGENCY/LIVE_EMERGENCY/EXCHANGE_DOWN/SESSION_STOP 모두 RETRY_TYPES이며 총 3시도, 일반 실패는 2초/5초 대기, 429는 retry_after(누적 대기 상한 30초). 최종 결과 **한 행**을 기록하므로 1건은 시도 1회라는 뜻이 아니다(TelegramNotificationService.java:860, TelegramNotificationService.java:865, TelegramNotificationService.java:933, TelegramNotificationService.java:963).
4. 큐 포화는 `[큐 포화 — 전송 안 함]` 본문+success=false 저장; HTTP 최종 실패도 success=false. 이력 저장 자체 실패/프로세스 종료/아직 큐 대기/조회 필터는 행 부재의 별도 가설이다. `success=false`에도 응답 미수신이면 실제 메시지 도착·중복 가능(TelegramNotificationService.java:892, TelegramNotificationService.java:907, TelegramNotificationService.java:939, TelegramNotificationService.java:1004). 'DYN 한 건만'이 전체 type 조회인지 비상 type만인지 확인한다.

## 4. d2a10986 인과 분석

### WebSocket 변경과 실제 시간 조건

- Ping: 120초 → **60초**, 첫 실행도 연결 후 60초. `elapsed = now-lastPongTime`이 **120,000ms 초과(>)**인 스케줄 tick에서 half-open 판정. '정확히 2회 무응답' 카운터는 없다. lastPongTime은 onOpen/onPong에서만 갱신되며 데이터 수신이 갱신하지 않는다. 따라서 tick 정밀도에 따라 연결 후 약 120~180초 무Pong에서 발동할 수 있다(UpbitWebSocketClient.java:40, UpbitWebSocketClient.java:204, UpbitWebSocketClient.java:247, UpbitWebSocketClient.java:419).
- 무Pong/동기 sendPing 예외: connected=false → 기존 소켓 null/abort → connectionState(false) 알림 → 재연결 예약. 이전 코드는 240초 초과 감지, 기존 소켓 abort와 false 알림 없이 예약했다. 현재 sendPing 반환 future의 비동기 실패는 별도 exceptionally로 받지 않으므로 동기 예외 경로와 구분해야 한다(UpbitWebSocketClient.java:423, UpbitWebSocketClient.java:434).
- 재연결은 1→2→4→8→16→30초(이후 상한 30초), 성공하면 1초로 리셋. AtomicBoolean CAS로 **예약 하나**를 보장하며 예약 실행 직전 false로 풀린다. 연결 시도 전체의 영구 잠금은 아니다. 세대 번호 증가·기존 소켓 abort, 옛 세대 onOpen/데이터/Pong/close/error 무시, 만료 onOpen 즉시 abort. 연결/handshake 제한 10초 추가. onError도 abort 후 false 통지. disconnect는 세대 증가·예약 취소·ping 취소·close와 abort(UpbitWebSocketClient.java:181, UpbitWebSocketClient.java:196, UpbitWebSocketClient.java:255, UpbitWebSocketClient.java:459, UpbitWebSocketClient.java:522).
- 핵심 로그: `Pong 응답 없음 ({}ms). 기존 소켓 abort 후 재연결 시도.`, `Ping 전송 실패: {}`, `Upbit WebSocket 연결 종료: code={}, reason={} (gen={})`, `Upbit WebSocket 오류 (gen={}): {}`, `Upbit WebSocket 연결 실패 (gen={}): {}`, `{}ms 후 WebSocket 재연결 시도 (누적 {}회)` (UpbitWebSocketClient.java:260, UpbitWebSocketClient.java:273, UpbitWebSocketClient.java:282, UpbitWebSocketClient.java:425, UpbitWebSocketClient.java:437, UpbitWebSocketClient.java:483). `Ping 전송`/`Pong 수신`/중복 예약 스킵은 DEBUG여서 운영 INFO 로그에서 안 보이는 것만으로 미전송/무응답이라고 할 수 없다.

### 공개 REST 변경

- candles/ticker/orderbook/market-all의 멱등 GET에 **HTTP 429·502·503·504만** 2회 추가 재시도(총 3회). 백오프 250/500ms, 매 시도 공용 limiter를 거친다. 500 등 다른 5xx, 400/404, 네트워크 예외/타임아웃은 새 재시도 대상이 아니다. Retry-After 헤더는 사용하지 않는다. 404 ticker의 기존 개별 조회 폴백은 별도 경로이며 변경되지 않았다(UpbitRestClient.java:40, UpbitRestClient.java:118, UpbitRestClient.java:139, UpbitRestClient.java:191, UpbitRestClient.java:219).
- connect timeout 10초/요청 timeout 15초는 기존 유지. 총 시간은 추가 0.75초만으로 제한되지 않으며 최대 3번 HTTP 시간+limiter 대기가 붙는다. 각 시도 15초에 근접하면 약 45.75초+limiter 대기까지 늘 수 있다. 예외가 나면 즉시 이탈한다(UpbitRestClient.java:68, UpbitRestClient.java:196, UpbitRestClient.java:234, UpbitRestClient.java:247).
- 재시도 로그 원문: `Upbit 공개 GET 일시 오류(status={}) — {}ms 후 재시도 ({}/{})` (UpbitRestClient.java:202). 이 로그가 있다고 최종 실패라는 뜻은 아니다. 두 번 경고 후 성공할 수 있다.

### 가능한 사슬과 코드상 이어지지 않는 사슬

| 사슬 | 판정 |
|---|---|
| 새 무Pong abort → WS false → 30초 WS 불건전/틱 stale → REST ticker 폴백 → SL 갱신 실패/지연 → SL 비상 **알림** | 가능. 그러나 이 사슬만으로 세션 EMERGENCY_STOPPED는 쓰지 않는다. 연결 직후 lastWsTickAt 리셋도 있어 반복 재연결이 stale 감지를 지연시킬 수 있음(ExchangeHealthMonitor.java:204, LiveTradingService.java:2895) |
| WS stale/재연결 실패 → ExchangeHealthMonitor의 consecutiveFailCount 증가 → DOWN | **직접 불가**. setWebSocketConnected/markWsTick/isWsUnhealthy는 REST 헬스 실패 횟수나 status를 바꾸지 않음(ExchangeHealthMonitor.java:185, ExchangeHealthMonitor.java:215, ExchangeHealthMonitor.java:248) |
| 공개 GET 503 재시도 실패 → 곧바로 헬스 DOWN 실패 횟수 증가 | **직접 불가**. HealthMonitor는 UpbitRestClient를 쓰지 않는 별도 HttpClient 단발 market/all 요청(ExchangeHealthMonitor.java:76, ExchangeHealthMonitor.java:91) |
| 새 GET 반복 → 요청량/슬롯 점유 증가 → 거래소 측 IP 제한 또는 서버 자원 압박 → 독립 헬스 GET까지 비200/timeout 3회 → 공통 DOWN | **간접 가능성**. 시간순 일치와 실제 헬스 429/timeout, limiter/스레드/네트워크 증거가 추가로 필요. 로컬 분석만으로 확정 못 함. 새 GET도 limiter를 거침. 헬스는 그 limiter를 공유하지 않음 |
| REST 대기 증가 → 스케줄러 지연 → 헬스 DOWN | 지연 자체는 실패를 세지 않으므로 직접 불가. 요청 실행 후 실패가 있어야 함. 기본 scheduler 8개, critical scheduler 4개로 폴백 등은 분리(SchedulerConfig.java:82, SchedulerConfig.java:106). 자원 문제는 c 후보로 별도 검증 |
| 거래소 유지보수/네트워크 장애 → WS 종료 및 헬스 GET 연속 실패 → 공통 정지 | 코드와 부합. a와 서버 측 c를 가르려면 HTTP 상태/예외와 외부의 같은 시각 독립 증거 필요. 05:50이라는 시각만으로 정기 점검 확정 불가 |

### 업비트 점검을 가정한 전후 비교 (점검 발생 자체는 미검증)

| 상황 | 이전 코드 | d2a10986 이후 |
|---|---|---|
| 서버가 정상 close 통지 | false 알림+백오프 재연결. 여러 실패 콜백 예약 중복 가능 | false 알림은 같음. 단일 예약·세대 필터·기존 socket abort로 중복/옛 콜백 영향 감소 |
| half-open, Pong 안 옴 | 120초 주기, 240초 초과 감지. abort/false 통지 없음 | 60초 주기, 120초 초과 감지. abort/false 통지로 빠른 교체. 데이터가 살아 있어도 Pong만 없으면 발동 가능 |
| WS handshake 503/실패 | 실패 후 재연결, 명시적 10초 제한 없음 | 실패 후 재연결, 명시적 10초 제한 및 중복 예약 차단 |
| 공개 GET 503 | 첫 응답 오류가 바로 호출자에게 전달 | 250/500ms 대기 후 최대 두 번 더 요청. 짧은 점검이면 성공 회복 가능, 지속 점검이면 최종 실패와 대기/요청 수 증가 |
| 독립 헬스 GET 503 3회 | DOWN 및 공통 정지 | **같음**. 이 커밋이 HealthMonitor의 판정 정책을 바꾸지 않음 |

## 5. 사용자가 붙일 출력의 즉시 판정표

확신도는 **실행 경로 확인**과 **궁극 원인 귀속**을 구분한다. a=거래소 장애/점검, b=배포 변경 영향, c=기타(서버 통신·DB·수동·리스크 등).

| 관측 X / 텔레그램 Y | 즉시 판정 | 확신도·추가 구별 |
|---|---|---|
| 헬스 `status=503` 1/3→3/3, DOWN 이벤트, LIVE 전체 완료, DYNAMIC #95 상태 전환 완료 / Y='거래소 연결 끊김 비상 정지 완료' | 공통 DOWN 경로 확정. a 유력, b 직접 경로 아님 | 경로 높음 / a 중간. 공식 점검 공지 또는 다른 위치 동일 시각 응답 증거가 있어야 a 높음 |
| 헬스 502/504 또는 timeout/ConnectException/DNS/SSL 오류 3회, 같은 완료 로그 | 공통 DOWN. a 또는 서버 통신 c | 경로 높음 / 귀속 낮음~중간. 로컬 호스트만 실패했는지 추가 자료 필요 |
| 헬스 429 누적+직전 공개 GET 재시도 증가 | 제한으로 DOWN; b 간접 증폭 또는 c 요청량, a 거래소 제한 모두 가능 | 경로 높음 / b 낮음. 새 코드가 없어도 발생 가능한지 요청량 비교 필요 |
| 무Pong abort→재연결 반복, 헬스 200 정상 / Y='SL 실시간 감시 이상' | b 후보 WS/Pong 문제 또는 네트워크 c. **이것만으로 두 상태 전환 설명 불가** | WS 경로 높음 / b 귀속 낮음~중간. 별도 정지 로그 계속 확인 |
| 공개 GET 503 재시도만 보이고 DOWN/상태 완료 없음 | 공개 API 일시 장애. 재시도 발생은 b 코드 실행 증거이며 b 결함 증거 아님 | 정지 원인 미판정. tail 절단 가능성 |
| 양쪽 CB reason=MDD/연속손실 + 각 발동 로그 / DYN 서킷 본문 | c 리스크 서킷 개별 발동 | 높음. 과거 CB reason만 남은 경우 배제하려면 triggered_at/trip_count/시각을 맞춤 |
| LIVE 단건/전체 완료와 DYNAMIC 일반 단건 완료, DOWN/CB 없음 | c 수동/API 정지 후보 | 중간. 접속/요청 감사 기록이 있어야 높음. 로그 부재만으로 수동 확정 금지 |
| 포지션 한도 / SL 경보 / HEALTH_CHECK_ALERT / WATCHDOG_ALERT만 | 해당 경보는 직접 공통 비상정지 원인이 아님 | 코드상 높음. 별도 정지 트리거 또는 누락 로그 확인 |
| DB lock/timeout/rollback와 `비상 정지 실패`/`리스너 처리 중 ... 오류` | c 정지 처리 장애/부분 성공 가능 | 높음(처리 실패), 최초 트리거는 별개. DB 예외가 보인다는 이유로 최초 원인도 DB라고 하지 않음 |
| DYN 성공 1행, LIVE_EMERGENCY 0행, EXCHANGE_DOWN/SESSION_STOP 행 존재 | 공통 DOWN의 정상 유형 분리와 부합 | 높음. 본문·세션 ID·초 단위 시각 확인 |
| `[Telegram] ... 큐 진입 실패`/`알림 ...회 시도` + success=false | 통지 실패/확인 실패. 정지 원인과 분리 | 높음. 행 없음이면 이력 저장 실패/종료/필터도 확인 |
| 로그 없음·CB reason null·동일 분 stopped_at만 | 공통 DOWN과 부합하지만 원인 확정 불가 | 낮음. null은 DOWN 전용 reason이 아니며 수동도 null 가능 |

### grep/tail의 사각지대와 W2에 제안할 패턴

전달된 grep `EXCHANGE_DOWN|EMERGENCY|비상|장애|HealthMonitor|WebSocket|Pong|Ping|Upbit|ERROR|WARN`은 위 **WARN/ERROR 로그에서 레벨 문자열이 보존되면** 핵심 실패를 대부분 잡는다. 반면 아래 정보는 놓칠 수 있다. 스크립트는 수정하지 않았다.

- INFO `거래소 상태 변경: {} → {}`, `거래소 DOWN → UP 복구 감지 (직전 {}) — ExchangeRecoveredEvent 발행`(ExchangeHealthMonitor.java:256, ExchangeHealthMonitor.java:278)은 현재 패턴에서 빠질 수 있음. 추가: `거래소 상태 변경|ExchangeDownEvent|ExchangeRecoveredEvent|거래소.*(DOWN|UP)|연속 실패|연결 실패|비정상 응답`.
- INFO `... SESSION_STOP` 유형/성공 또는 재전송 성공과 이력 관련 흔적: `Telegram|SESSION_STOP|EXCHANGE_RECOVERED|DYN_EMERGENCY|LIVE_EMERGENCY|이력 저장 실패|큐 진입 실패|큐 포화` 권장. SL/포지션 한도/서킷은 레벨 접두어에 의존하지 않게 `서킷 브레이커|MDD|연속 손실|SL|쿨다운|포지션 한도|REST.*fallback` 추가.
- DB/서버 원인을 위해 `Hikari|SQLState|SQLException|deadlock|timeout|TimedOut|UnknownHost|ConnectException|SSL|OutOfMemory|스케줄러|Watchdog|HealthCheck|TaskRejected|rollback` 추가 검토. 스택트레이스 후속 줄에 WARN/ERROR가 없을 수 있어 문맥 줄도 유용.
- 가장 큰 제약은 **tail 80**이다. 재시도/재연결 경고가 많으면 3회 헬스 실패의 선행 1·2회, 최초 이벤트, 회복 로그가 잘린다. 좁은 시간대 전체 매칭을 보존하고 정지 앞뒤 문맥을 별도 확인하도록 제안한다. grep에 Ping/Pong을 추가해도 DEBUG 미수집 로그가 생성되는 것은 아니다.
- 05:35~06:05 **KST**는 전날 20:35~21:05 UTC. DB timestamp·컨테이너 로그 시간대와 날짜를 대조한다. stdout에 ISO UTC가 찍히는 경우 단순 05시 필터로 누락될 수 있다.

## 6. 재개 전 확인 체크리스트 초안 (실행 승인 아님)

공통: 사용자 출력에서 stopped_at/CB reason/알림 본문과 success/최초 헬스 실패·DOWN·양쪽 정지 완료·복구를 초 단위로 정렬한다. 보호 대상은 조회하지 않고 #216/#95만 확인한다. 포지션·미결·정산대기 0건 관측의 시각이 정지 이후인지 확인하고 정리 실패/고아 포지션 경보가 없는지 확인한다. 계좌/세션 등록·누적 예산/손실 한도·현재 가동 승인 조건은 기존 검토된 실행 출처로 확인하며 이 분석이 새 운영 실행 승인이 되지는 않는다.

| 원인 후보 | 재개 가능 조건 초안 |
|---|---|
| a 거래소 점검/장애 | 점검 종료/장애 해소 증거, 독립 헬스의 최신 200 및 UP(단순 DEGRADED나 한 번 WS 연결 성공과 구분), 후속 관측에서 재실패 없음. 공개 시세의 실제 체결시각 신선도·WS 구독과 틱/보호 점검 경로 확인. 복구 직후 재정지 반복이면 보류 |
| b WS/Pong 또는 재연결 결함 | 최초 abort 전후 gen/연결/마지막 확인 가능한 Pong·헬스 응답을 구분. 헬스 정상인데 재연결만 반복하는지 확인하고 로컬 회귀/수정 또는 명시적 검토된 되돌림 후보를 준비. 배포 변경은 별도 승인 범위. 재연결 성공 한 줄만으로 보호 감시 회복 판정 금지 |
| b REST 재시도 간접 영향 | 헬스 429/timeout와 요청 증가의 연관 증명, retry 폭주/스레드 지연이 해소됐는지 확인. limiter 동작·요청시간/독립 헬스 정상화를 확인하고 필요 시 로컬 후보 검증. 503 재시도 로그 존재만으로 무조건 롤백하지 않음 |
| c 서버 통신/자원/DB | DNS/TLS/네트워크·스케줄 지연·DB 트랜잭션 실패 원인을 해소하고 양쪽 실제 상태/잔여 작업과 헬스 정상 확인. 실패한 정지 집계를 성공으로 읽지 않음 |
| c 서킷브레이커 | 실제 설정 한도·해당 회차의 MDD/확정 연속손실과 triggered_at 일치 확인. 손실 중단 정책에 따른 재개 판단이 선행. reason을 지우거나 재시작으로 원인을 우회하지 않음 |
| c 수동/API | 누가 어떤 실행 회차를 대상으로 정지했는지와 의도 확인, 중단 지시 해소 확인. 임계값 튜닝으로 설명하지 않음 |

LIVE 거래소 복구에는 자동 재시작 코드가 있지만 제한시험 세션은 제외하여 EMERGENCY_STOPPED/started_at을 유지한다(LiveTradingService.java:339, LiveTradingService.java:623, LiveTradingService.java:631). DYNAMIC 거래소 정지는 자동 재개하지 않는다(DynamicTradingService.java:837, DynamicTradingService.java:877). 따라서 'UP 됨'과 '두 세션 재개 허용/실행 완료'는 별도 확인 항목이다.

## 7. 검증과 남은 자료

- 정적 검색으로 상태 쓰기 4곳과 모든 제품 호출자를 확인했다. d2a10986 변경 전후와 운영 기준 포함 여부를 검증했다.
- 단위 테스트는 실행하지 않았다. 이번 산출물은 코드 분석 문서이며 외부 접속 0회 제약을 유지했고, 기존 테스트 결과를 이번 실행 통과로 인용하지 않는다. 소스 테스트에는 UpbitWebSocketClientReconnectTest, UpbitRestClientRetryTest, DynamicExchangeDownTest, DynamicSlWatchdogNoiseTest, LiveTradingSlWatchdogRecoveryTest가 있으나 이번 실행 증거는 아니다.
- 남은 자료: 사용자가 직접 실행한 진단 출력과, a를 확정할 경우 같은 시각 거래소 공식 장애/점검 근거. 이 자료 전에는 실제 원인을 확정하거나 운영 재개를 선언하지 않는다.
