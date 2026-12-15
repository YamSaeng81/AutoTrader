-- V99 — FD01 실자금 신규 진입 일시중지 상태 (단일 행, id = 1 고정, 2026-12-15)
--
-- 목적:
--   1) 운영자가 기존 보유 포지션의 손절·트레일링·시간초과 청산과 주문 추적은 그대로 유지하면서
--      실자금(LIVE·DYNAMIC) 신규 매수만 즉시 중단/재개할 수 있도록 영속 상태를 보존한다.
--   2) 달력월(KST) 손실 한도 도달 시 별도 트랜잭션(REQUIRES_NEW)으로 paused=TRUE,
--      source='CALENDAR_MONTH_LOSS' 를 기록해 프로세스 재기동과 월 경계를 넘어
--      운영자가 수동 재개할 때까지 신규 진입 차단을 유지한다.
--   3) suppressed_month_kst 는 운영자가 달력월 손실 자동 중단을 같은 달 안에 수동 재개했을 때
--      1분 주기 스냅숏/다음 매수 판정이 즉시 재잠금하지 않도록 해당 KST 연월(YYYY-MM)을 기록한다.
--      다음 달이 되면 자동으로 감시가 재개된다.

CREATE TABLE IF NOT EXISTS entry_pause_state (
    id                   SMALLINT      PRIMARY KEY CHECK (id = 1),
    paused               BOOLEAN       NOT NULL DEFAULT FALSE,
    reason               VARCHAR(500),
    source               VARCHAR(30)   CHECK (source IS NULL OR source IN ('MANUAL', 'CALENDAR_MONTH_LOSS')),
    updated_by           VARCHAR(100),
    updated_at           TIMESTAMPTZ,
    suppressed_month_kst VARCHAR(7)
);

COMMENT ON TABLE  entry_pause_state                      IS 'FD01 실자금(LIVE·DYNAMIC) 신규 진입 일시중지 단일 상태 행(id=1)';
COMMENT ON COLUMN entry_pause_state.paused               IS 'TRUE면 실자금 신규 매수만 차단(청산·손절·추적·PAPER 불변)';
COMMENT ON COLUMN entry_pause_state.reason               IS '일시중지 또는 재개 사유(최대 500자)';
COMMENT ON COLUMN entry_pause_state.source               IS '중단 출처: MANUAL(운영자 수동) | CALENDAR_MONTH_LOSS(달력월 손실 한도)';
COMMENT ON COLUMN entry_pause_state.updated_by           IS '마지막 변경 주체(운영자 또는 SYSTEM_CALENDAR_MONTH_LOSS)';
COMMENT ON COLUMN entry_pause_state.updated_at           IS '마지막 상태 변경 시각(UTC)';
COMMENT ON COLUMN entry_pause_state.suppressed_month_kst IS '달력월 손실 자동 중단을 수동 재개한 KST 연월(YYYY-MM, 같은 달 내 재잠금 방지)';

INSERT INTO entry_pause_state (id, paused)
VALUES (1, FALSE)
ON CONFLICT (id) DO NOTHING;
