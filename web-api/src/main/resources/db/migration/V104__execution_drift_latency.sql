-- V104 — FD13 5차 execution_drift_log 주문 제출 지연(latency_ms) 계측 컬럼 추가 (2026-12-28)
-- nullable · 기본값 없음 · 백필 없음 → PostgreSQL 메타데이터 전용 무중단 변경이며
-- V103 구판 jar 롤백 시에도 여분 컬럼 허용으로 완전 하위 호환된다.
ALTER TABLE execution_drift_log ADD COLUMN IF NOT EXISTS latency_ms BIGINT;

COMMENT ON COLUMN execution_drift_log.latency_ms IS
    '주문 제출 직전 ~ 거래소 주문 응답 수신(ms, System.nanoTime 기반). 계측 전 행/PAPER/재기동 복구 정산은 NULL';
