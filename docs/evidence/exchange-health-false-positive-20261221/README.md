# 12-21 03:45 KST 헬스 DOWN 판정 — 상태 점검 단독 실패(오탐) 판정

- 근거: 사용자 실행 `diagnose_emergency_stop_readonly.ps1 -LogSinceUtc 2026-12-20T18:40:00Z -LogUntilUtc 2026-12-20T18:52:00Z` (조회 2026-12-21 09:38:23 KST, 읽기 전용, 구간 로그 468줄), 같은 날 09:34 `verify_prod_health_readonly.ps1 -Hours 80`.
- 운영: `4a1f090e` / compose `0c098dbe…c5c8`.

## 시간순 (KST)

| 시각 | 사건 |
|---|---|
| 03:43:57 | `ExchangeHealthMonitor` `market/all` timeout 1/3 (10,002ms) → DEGRADED, 신규 진입 보류 시작 |
| 03:44:37 | timeout 2/3 |
| 03:45:17.109 | timeout 3/3 → DOWN → `ExchangeDownEvent` |
| 03:45:17 | LIVE: `#217` 무노출 → 보류·`RUNNING` 유지 / DYNAMIC: `#96` KRW-SOL 보유(12-20 23:05 매수) → 비상정지 03:45:17.996 |
| 03:45:18.052~.124 | 청산 시장가 매도 제출 성공(주문 API 약 70ms) `orderId=12596`, FILLED |
| 03:45:58, 03:46:38 | timeout 4·5회 |
| 03:47:17 | 응답 8,805ms(성공) → DEGRADED |
| 03:47:47 | UP → 보류 해제, `ExchangeRecoveredEvent`(재시작 대상 없음) |

## 판정

**업비트 시세 계열 장애가 아니라, 상태 점검 요청(`market/all`, 상태 점검 전용 `HttpClient`)만 실패한 오탐이다.**

- 같은 구간 `UpbitCandleCollector`(`UpbitRestClient`, 같은 호스트 `api.upbit.com`) 캔들 수집이 분당 27~38건씩 끊김 없이 성공했다(18:44~18:51 UTC 276줄, 요청 간격 약 140ms).
- 주문 API 정상(제출 약 70ms). WebSocket 경고·재연결 줄 0건.
- 12-17 05:50 사건은 헬스·캔들/ticker REST·WS가 함께 멈춘 실제 시세 계열 장애였다([12-17 판정](../emergency-stop-20261217/README.md)). 이번에는 상태 점검만 실패해 성격이 다르다.
- 원인 후보(확정 불가): 상태 점검 전용 클라이언트의 연결 하나가 멈춘 상태로 재사용됐거나(기본 HTTP/2, 요청 timeout이 연결을 닫지 않음), `market/all` 응답만 일시 지연(복구 직전 성공이 8.8초). 같은 초 텔레그램 첫 전송도 `Connection reset`(2번째 성공).
- 영향: `#96` 보유 KRW-SOL을 장애 판정으로 시장가 청산(그 포지션 실현 약 -63 KRW, 주말 합계 +76 KRW). `#217`은 새 판정 덕분에 계속 운용. 사용자 판단으로 `#96` 재개(12-21 오전).
- 같은 80시간 동안 보류 해제 알림이 3건(12-21 00:01:36 등): DOWN까지 가지 않은 짧은 점검 실패도 반복됐다.

## 개선 후보 (미구현, 사용자 결정 대기)

1. DOWN 선언 전 교차 확인: 상태 점검이 3회 실패해도 최근 N초 안에 공개 REST(캔들/ticker) 성공 또는 WS 틱이 있으면 DOWN 대신 "점검 경로 장애"(진입 보류만)로 둔다.
2. 점검 실패 시 새 연결로 즉시 1회 재시도(점검 전용 클라이언트 재생성 또는 HTTP/1.1 고정).
3. 점검 대상을 가벼운 엔드포인트(예: `ticker?markets=KRW-BTC`)로 교체.
