# FD13 execution_drift_log 주문 지연(latency_ms) 계측 사전 설계 (2026-12-22, 1월 승인 대기)

상태: **설계만**. `V104__*.sql`·엔티티·계측 코드는 아직 만들지 않는다(1월 승인 시 생성). 기준 커밋 `2aad85db`.

## 1. 현재 `avgLatencyMs` 가 항상 null 인 원인
- `ExecutionDriftLogEntity`(`execution_drift_log`) 컬럼은 session_kind·session_id·coin_pair·strategy_type·side·signal_price·fill_price·order_id·slippage_pct·executed_at·created_at 뿐이다. 지연 값을 담는 컬럼이 없다(V102 가 정밀도·order_id 만 추가).
- `ExecutionDriftTracker.recordInNewTransaction` 은 체결가/신호가로 슬리피지만 계산·저장한다. 주문 제출·응답 시각을 받지 않는다.
- `DecisionEvidenceService` 의 `DriftSummary` 는 마지막 인자 `avgLatencyMs` 를 두 경로 모두 `null` 로 고정한다(`NO_SAMPLES`, `OK` 모두). 클래스 주석에도 "지연 컬럼은 없어 항상 null" 로 명시.
- 즉 원인은 **저장소 스키마·기록 경로·집계 세 곳 모두 지연을 다루지 않음**이다. 버그가 아니라 미구현.

## 2. V104 마이그레이션 초안 (파일 미생성)
```sql
-- V104__execution_drift_latency.sql (1월 승인 후 생성)
ALTER TABLE execution_drift_log ADD COLUMN latency_ms BIGINT;   -- nullable, 기본값 없음
COMMENT ON COLUMN execution_drift_log.latency_ms IS '주문 제출 직전 ~ 거래소 주문 응답 수신(ms, System.nanoTime 기반). 계측 전 행/측정 불가는 NULL';
```
- 기본값·NOT NULL·백필 없음 → 대형 테이블 재작성 없음(PostgreSQL 메타데이터 변경만).
- 현재 마지막 번호는 V103 이므로 V104. 1월 생성 시점에 다른 브랜치가 V104 를 선점했는지 다시 확인한다.

## 3. 계측 기준점
- 시작: `OrderExecutionEngine` 이 Upbit 주문 생성 API(`UpbitOrderClient` 주문 POST)를 호출하기 **직전** `long t0 = System.nanoTime()`.
- 끝: 그 HTTP 응답(주문 uuid 수신 또는 오류 응답)을 받은 직후 `t1`. `latency_ms = (t1 - t0) / 1_000_000`.
- 벽시계(`Instant.now()`)는 NTP 보정으로 역행할 수 있어 쓰지 않는다. 체결 완료까지(폴링 포함) 시간은 별도 지표로 두고 이 컬럼에 섞지 않는다.
- 값 전달: 주문 엔티티에 영속하지 않고, 주문 결과 객체 → 정산(`OrderSettlementService`) → `ExecutionDriftTracker.recordInNewTransaction(..., Long latencyMs)` 로 넘긴다. 재시작/재조정(reconcile)으로 정산되는 주문은 메모리 값이 없으므로 `NULL`.
- 🔴 매매 판단·주문 실행·손절/청산 로직 자체는 바꾸지 않는다. 시간 측정 두 줄과 값 전달만 추가하며, 측정 실패는 `NULL` 로 남기고 예외를 던지지 않는다.

## 4. 집계
- `DecisionEvidenceService` 의 drift 요약에서 `latency_ms IS NOT NULL` 표본의 평균을 `avgLatencyMs` 로 채운다. 표본 0건이면 계속 `null`(슬리피지 표본 수와 분리해 `latencySamples` 를 함께 내릴지 1월에 결정).

## 5. 롤백 호환성
- 컬럼이 nullable 이라 **V103 기준 구판 jar** 는 이 컬럼을 모르고 INSERT 에서 빼므로 그대로 동작한다(JPA `ddl-auto=validate` 는 여분 컬럼을 허용).
- 신판 → 구판 롤백 시 DB 롤백(컬럼 DROP) 불필요. Flyway 이력도 그대로 두고 재배포 시 신판이 이어 쓴다.
- 신판 엔티티 필드는 `@Column(name="latency_ms") Long latencyMs` (nullable).

## 6. 테스트 계획
1. `ExecutionDriftTracker` 단위: latencyMs 전달 시 엔티티에 저장, null 전달 시 null 저장.
2. `OrderExecutionEngine` 단위: 가짜 시계/지연 주입 클라이언트로 측정값이 0 이상·상한 이내, 주문 실패 응답에도 측정, 예외 시 null.
3. `DecisionEvidenceService` 단위: latency 표본 혼합(null 포함) 평균, 0건 null 유지.
4. Flyway 통합(Testcontainers PG): V103→V104 적용 후 구 컬럼 셋 INSERT 성공(구판 호환), 신 컬럼 셋 INSERT 성공.
5. 회귀: `*Fd13*`, `EngineBehaviorParityTest`(LIVE/DYNAMIC/PAPER 동일성 — PAPER 는 거래소 호출이 없으므로 null 로 기록되는지 확인).
