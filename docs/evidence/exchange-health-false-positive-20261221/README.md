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

## 개선 구현 (사용자 승인 12-21 "추천대로 진행", 운영 반영은 별도 배포 승인)

1. **DOWN 선언 전 교차 확인** — `ExchangeHealthMonitor.escalateAfterFailure()`: 점검이 3회 이상 연속 실패해도 최근 90초 안에 (a) 공개 시세 REST 200 응답(`UpbitQuotationLiveness`, 모든 `UpbitRestClient` 인스턴스 공용, 상태 점검 자신의 요청은 제외) 또는 (b) 실제 WS 틱(`markWsTick`, 연결 성립·부팅 리셋은 제외)이 있으면 DOWN 대신 DEGRADED. 신규 진입 보류는 그대로 유지(실패 중 `failures>0`), 점검 성공(UP) 시 해제. 실패 구간당 1회 `EXCHANGE_OUTAGE_HOLD` 유형 알림("상태 점검만 실패 — 장애 선언·비상정지 보류"). 근거가 없거나 사라지면 종전대로 DOWN(12-17 형태 장애는 그대로 정지·청산).
2. **실패 시 점검 전용 연결 재생성** — 예외(timeout 등) 뒤 `HttpClient`를 새로 만들어 멈춘 연결을 다음 점검에서 재사용하지 않는다. 실패 횟수·주기·임계(3회)는 그대로라 실제 장애 시 DOWN 시점은 바뀌지 않는다.
3. 점검 대상 엔드포인트 교체는 보류(현행 `market/all` 유지 — 교차 확인으로 오탐 영향이 사라져 변경 이득이 작음).

- 엔진 동일성: LIVE·DYNAMIC 모두 같은 `ExchangeDownEvent`를 받으므로 두 엔진에 같은 효과, PAPER 무관.
- 실제 장애 시 지연: 마지막 시세 성공이 첫 점검 실패와 거의 같은 시각이면 3회째(약 90초 뒤)에 근거가 경계에 걸려 DOWN이 한 주기(약 40초) 늦어질 수 있다. 12-17은 3회째 시점에 시세 정지가 약 125초째라 그대로 DOWN이었다.
- 남는 한계: 점검 요청만 장시간 계속 실패하면(시세는 정상) 그동안 신규 진입 보류가 이어진다. 알림·30초마다 WARN 로그로 드러나며, 연결 재생성으로 멈춘 연결 원인은 다음 점검에서 끊긴다.
- 시험: 신규 `ExchangeHealthProbeOnlyFailureTest` 6건(12-21 재현·WS 근거·12-17 형태 DOWN 유지·근거 소멸 시 DOWN·WS 연결은 근거 아님·구간당 알림 1회), `UpbitQuotationLivenessTest` 1건. 기존 DOWN 경로 시험 2개는 근거 없음으로 고정해 종전 계약 유지. 전체 `:exchange-adapter:test :web-api:test --offline --continue`(12-21): exchange-adapter 19건 실패 0, web-api **1,973건 · 실패 1 · 건너뜀 166**(실패는 기존 날짜 의존 `EntryPriorityRoundsTest`).

## 운영 반영

- 12-21 사용자 배포 `4a1f090e → be4701d5`(compose `0c098dbe…c5c8` 불변). 10:13 KST 사후 점검: HEAD `be4701d5`, UP, `#217`·`#96` RUNNING(`#96` started 09:38:50), 보유·미결·정산대기 0, 장애 알림 0건.
