-- V103: FD05 1차 — 일일 운영 건전성 점검 스냅샷에 실행 상태·오류 유형·실행 출처 추가 (2026-12-16)
-- 기존 저장 행은 모두 정상 완료된 자동 점검으로 간주한다 (status='OK', trigger_source='SCHEDULED').
-- 점검 실행 중 예외가 발생해도 FAILED 스냅샷을 별도 트랜잭션으로 남겨 무응답과 실패를 구분한다.

ALTER TABLE daily_health_snapshot
    ADD COLUMN IF NOT EXISTS status VARCHAR(16) NOT NULL DEFAULT 'OK';

ALTER TABLE daily_health_snapshot
    ADD COLUMN IF NOT EXISTS error_type VARCHAR(200);

ALTER TABLE daily_health_snapshot
    ADD COLUMN IF NOT EXISTS trigger_source VARCHAR(16) NOT NULL DEFAULT 'SCHEDULED';

CREATE INDEX IF NOT EXISTS idx_daily_health_snapshot_checked_status
    ON daily_health_snapshot (checked_at DESC, status);
