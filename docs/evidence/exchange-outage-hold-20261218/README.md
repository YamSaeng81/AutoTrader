# 거래소 시세 장애 진입 보류 및 B2 격리

## 기준과 범위

- 작업 브랜치 `YamSaeng81/cat-w4-1218`, 기준 `6d5dbefe`. 최초 생성 기준 `cc275445`는 조율자 지시에 따라 수정 전에 폐기했고 `git fetch -q; git reset --hard 6d5dbefe` 후 `git merge-base --is-ancestor 2c6ec2ce HEAD` 종료 0을 확인했다.
- 운영 서버·DB·SSH·실제 업비트 API 접근 없이 로컬 대역·H2 시험만 수행했다. PAPER 제품 코드·N03·Stage-C compose·Flyway 변경 없음. push·merge·rebase 없음.

## 결정과 동작

- `ExchangeOutageEntryHold`는 DB FD01과 독립된 메모리 빈이다. 실제 요청 실패가 1회 이상이면 DEGRADED부터 신규 진입을 보류한다. 200 응답의 지연만으로 생긴 DEGRADED는 새 보류를 만들지 않는다. 이미 보류 중이면 UP까지 유지한다. 재기동 시 초기값은 보류 OFF이며 다음 헬스 확인부터 다시 판정한다.
- 기존 FD01 판정 이후 LIVE 두 진입 지점·DYNAMIC REAL 진입 지점에서 확인한다. 자금 예약은 FD01과 마찬가지로 계좌 잠금 뒤와 세션 차감 직전 모두 재확인하며 새 거절 코드 `EXCHANGE_OUTAGE_HOLD`를 사용한다. 매도·손절·추적·주문 폴링은 이 관문을 통과하지 않는다.
- DOWN 이벤트에만 세션별 노출 판정을 적용한다. 종류와 세션 ID를 함께 조회하며 CLOSED가 아닌 포지션 또는 기존 `OrderExecutionEngine.ACTIVE_STATES` 6상태(PENDING, INTENT_READY, SUBMITTING, UNKNOWN, SUBMITTED, PARTIAL_FILLED)·거래소 wait 상태 주문이 있으면 노출이다. 조회 예외는 노출로 판정한다. 이미 FILLED인 과거 매수만으로 노출로 보지 않는다.
- flat REAL은 상태·started_at·전략 상태를 변경하지 않는다. 노출 LIVE는 기존 청산·잔고 갱신·SESSION_STOP 알림·정리 대기 경로를 거쳐 정지하고 복구 재시작 목록에 등록한다. DYNAMIC REAL은 기존 장애 정지 코디네이터와 정리 대기 안전망을 유지한다. DYNAMIC PAPER는 노출 조회와 보류 관문을 호출하지 않는다.
- LIVE 전체 정지는 비트랜잭션 코디네이터와 `stopOneForEmergency(REQUIRES_NEW)`로 나눴다. 한 세션 실패는 LIVE_EMERGENCY(세션 ID·예외 요약)로 알리고 다음 세션을 계속 처리한다. 세션별 기존 LIVE 매수 취소 함수를 사용하므로 DYNAMIC 주문을 건드리지 않는다. DYNAMIC 자체 경로는 이미 종류 필터를 적용한 `cancelSessionActiveBuys`를 호출한다.
- 수동 전체 비상정지는 노출 판정 없이 모든 RUNNING LIVE 세션을 정지한다. **차이:** 종전의 모든 종류·상태 세션에 속한 활성 BUY 일괄 취소 부수효과를 없앴다. 이제 RUNNING LIVE 대상 세션의 매수만 취소하며 DYNAMIC 및 이미 정지한 다른 세션의 주문은 취소하지 않는다. API가 DYNAMIC 전체 정지로 확대되지는 않는다.

## 알림

- 기존 EXCHANGE_DOWN·SESSION_STOP·DYN_EMERGENCY·EXCHANGE_RECOVERED 유형은 유지한다.
- 새 EXCHANGE_OUTAGE_HOLD는 LIVE/DYNAMIC별 정지 목록·신규 진입 보류로 RUNNING 유지 목록·실패 목록을 Telegram과 Discord ALERT에 전달한다.
- UP 시 EXCHANGE_OUTAGE_HOLD_RELEASED: `업비트 시세 API(market/all) UP 복구 — 신규 진입 보류 해제`.
- DOWN 사유는 `Upbit 시세 API(market/all) 연속 N회 무응답`이다. 주문 API 전체 장애라는 의미로 해석하지 않는다. HTTP 비정상 응답도 기존 헬스 실패 카운터에 포함한다.

## 코드 근거

경로 접두어는 `web-api/src/main/java/com/cryptoautotrader/api/service/`이다.

- 메모리 보류 전이: `ExchangeOutageEntryHold.java:7`, 헬스 요청 결과 연결 `ExchangeHealthMonitor.java:256`, 사유 `ExchangeHealthMonitor.java:268`.
- 종류·ID별 노출 조회 및 fail-safe: `ExchangeExposureService.java:16`.
- LIVE DOWN 분기: `LiveTradingService.java:334`, 전체 정지 코디네이터 `LiveTradingService.java:895`, 독립 트랜잭션 `LiveTradingService.java:922`.
- DYNAMIC DOWN 분기: `DynamicTradingService.java:854`, 자체 종류 필터 취소 `DynamicTradingService.java:3007`.
- 예약 잠금 뒤/차감 직전 관문: `CapitalReservationService.java:233`, `CapitalReservationService.java:322`, `CapitalReservationService.java:363`.
- 알림 유형: `TelegramNotificationService.java:688`, 양 채널 처리 결과 `ExchangeOutageNotifications.java:16`, 복구 동기 해제 `ExchangeOutageRecoveryListener.java:17`.

## 검증 기록

- `:web-api:compileJava --offline` 통과.
- 첫 지정 관련 회귀: 56건 중 5실패. 4건은 이전 flat 정지 계약, 1건은 직접 생성한 서비스 대역의 새 빈 미주입이었다. 최초 로그 `w4-related.log` 보존.
- 두 번째 실행은 새 테스트 fixture의 잘못된 builder 메서드로 compileTestJava 실패(`w4-related-r2.log`). quantity로 바로잡았다.
- 세 번째 지정 관련 회귀: **64건, 실패 0, 오류 0, skip 0**, `w4-related-r3.log`·`related-r3-xml/TEST-*.xml`. 이후 실제 HTTP 지연/실패 구분과 PAPER 관문 미호출 시험을 추가했다.
- 기존 복구 시험은 노출 TRUE fixture로 정지 이후 복구 계약을 계속 검증하고, 제한시험 flat 기대값은 RUNNING·started_at 불변으로 변경했다. 기존 단언을 생략하거나 테스트를 비활성화하지 않았다.
- 이어받은 작업자 검토 수정: LIVE DOWN 분기에서 REAL 이 아닌 세션을 건너뛰던 것을 종전처럼 정지하도록 바꿨다(`LiveTradingService.java` onExchangeDown, 현재 session_type 기본값은 REAL 뿐).
- 전체 `./gradlew :web-api:test --offline`(최종 코드, `w4-full-r2.log`): **1948건 완료, 실패 1, skip 153**. 실패는 `EntryPriorityRoundsTest.sameApprovalRegardlessOfArrivalAndThreads` 1건. 원인: 시험이 임의 캔들 시각(2026-10-14 + 최대 10000시간)을 써서 실제 시계(12-18)보다 앞선 회차가 `승인 실행 만료`로 거절된다. 기준 `6d5dbefe` 임시 worktree에서도 같은 시험이 10건 중 1 실패로 재현돼 이번 변경과 무관한 기존 날짜 의존 실패로 판정했다(수정하지 않음).
- 같은 전체 실행 안의 지정 관련 시험 전부 실패 0: DynamicExchangeDownTest 9, ExchangeHealthRecoveryEventTest 4, ExchangeRecoveryRestartTest 5, LimitedTestExchangeRecoveryTest 6, LiveEmergencyStopUnderConcurrentWriteTest 6, RateLimiterEmergencyStopTest 5, TelegramDynamicEmergencyRetryTest 3, LiveTradingSlWatchdogRecoveryTest 12, DynamicTradingSlWatchdogRecoveryTest 6, EntryPauseGuardTest 6, EngineBehaviorParityTest 5, ExchangeOutageHoldTest 5.

## 배포 시 주의

backend 재기동이 필요하다. Flyway 변경은 없다. 이 작업은 개발 제출이며 배포·실거래 세션 생성·재개 승인이 아니다. 메모리 보류는 재기동 때 사라지고 다음 헬스 표본으로 다시 결정된다. 노출 판정은 해당 시점 조회이며 이미 실행 중인 거래소 요청을 소급 취소하는 장치는 아니다.
