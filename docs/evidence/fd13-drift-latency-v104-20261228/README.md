# FD13 5차 — `execution_drift_log.latency_ms` (V104) 구현 증적 (2026-12-28)

## 1. 목적 및 설계 근거
- 설계서: [FD13_DRIFT_LATENCY_DESIGN_20261222.md](../../FD13_DRIFT_LATENCY_DESIGN_20261222.md)
- 기존 `DecisionEvidenceService`의 `executionDrift.avgLatencyMs`가 `execution_drift_log` 컬럼 부재로 항상 `null`이던 한계를 해소하고, 실거래 주문 생성 HTTP 왕복 지연(ms)을 단조 시계(`System.nanoTime`)로 계측·집계한다.

## 2. 변경 파일 요약
| 파일 | 변경 내용 |
|---|---|
| `web-api/.../db/migration/V104__execution_drift_latency.sql` | `ALTER TABLE execution_drift_log ADD COLUMN IF NOT EXISTS latency_ms BIGINT;` (nullable, 기본값·백필 없음) |
| `web-api/src/test/resources/schema-h2.sql` | H2 테스트 스키마 V104 동기화 |
| `web-api/.../entity/ExecutionDriftLogEntity.java` | `@Column(name = "latency_ms") private Long latencyMs;` 추가 |
| `web-api/.../service/ExecutionDriftTracker.java` | `recordOrderSubmitLatency` / `consumeOrderSubmitLatency` (상한 2048 인메모리 버퍼) 및 `recordInNewTransaction(..., orderId, latencyMs)` 오버로드 추가 (기존 9-인자 경로 자동 매칭) |
| `web-api/.../service/OrderExecutionEngine.java` | `upbitOrderClient.createOrder` 직전/직후 `nanoTimeSupplier` 기반 지연 측정 및 예외 완전 격리 |
| `web-api/.../service/DecisionEvidenceService.java` | `summarizeDrift`에서 `latencyMs != null && latencyMs >= 0` 평균(`avgLatencyMs`, scale 2) 집계, 0건은 `null` 유지 |
| `web-api/.../service/Fd13DriftLatencyTest.java` · `Fd13DecisionEvidenceTest.java` | 단위·엔진 지연 계측·예외 격리·H2 V103/V104 호환 통합 테스트 추가 |

## 3. 롤백 호환성 및 안전성
- `latency_ms`는 `NULL` 허용·기본값 없음·백필 없음이므로 PostgreSQL 메타데이터 전용 무중단 적용이며, **V103 구판 jar 롤백 시에도 여분 컬럼 허용으로 완전 하위 호환**된다.
- 주문 엔티티(`OrderEntity`) 스키마·매매 판단·손절/청산·`LiveTradingService`·`DynamicTradingService`·`PAPER` 모의투자 로직 변경 0건 (`PAPER` 및 재기동 복구 정산은 `latency_ms = NULL` 기록).
- **운영 배포 참고:** 본 커밋부터 Flyway **`V104`** 마이그레이션이 포함되므로 운영 배포 전 백업 확인 및 기존 V103 전용 점검 스크립트(`check_rollback_compat_readonly.ps1`) 참조 시 V104 반영 여부를 인지해야 한다.
