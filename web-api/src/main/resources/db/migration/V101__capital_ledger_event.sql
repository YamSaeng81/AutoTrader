-- V101: FD02 1차 — 실자금 세션(LIVE·DYNAMIC REAL) Append-only 자금 변동 원장 (2026-12-15)
--
-- 설계 원칙:
-- 1. 외래키(FK)·UNIQUE·CHECK 제약을 두지 않는다. 원장 INSERT가 잔고 갱신/정산과 같은 트랜잭션에서
--    수행되므로, 부가 제약 실패로 본 매매·정산 트랜잭션이 롤백되는 위험을 원천 차단한다.
-- 2. 같은 트랜잭션 합류(WITHIN / REQUIRES_NEW)로 잔고 변경과 정확히 같은 수명을 갖는다
--    (낙관적 락 재시도·바깥 트랜잭션 롤백·매도 정산 PK 중복 시 원장도 함께 롤백 → 유령·중복 0건).
-- 3. PAPER / DYN_PAPER(특히 보호 66세션 #522..587)는 대상에서 제외한다.
-- 4. V101 적용 이전 세션의 과거 변동은 소급 생성하지 않는다(적용 시점 이후 변동만 불변 기록).
-- 5. 각 이벤트에 변동 전후 가용 잔액(available_before_krw / available_after_krw)을 함께 저장해
--    원장 내부 체인 일관성(opening + Σdelta == latestAfter)을 검증할 수 있게 한다.

CREATE TABLE IF NOT EXISTS capital_ledger_event (
    id                    BIGSERIAL      PRIMARY KEY,
    session_kind          VARCHAR(16)    NOT NULL,
    session_id            BIGINT         NOT NULL,
    event_type            VARCHAR(32)    NOT NULL,
    delta_available_krw   NUMERIC(24, 8) NOT NULL,
    delta_total_asset_krw NUMERIC(24, 8),
    available_before_krw  NUMERIC(24, 8),
    available_after_krw   NUMERIC(24, 8),
    order_id              BIGINT,
    position_id           BIGINT,
    settlement_order_ref  VARCHAR(120),
    source                VARCHAR(64)    NOT NULL,
    tx_mode               VARCHAR(16)    NOT NULL,
    created_at            TIMESTAMPTZ    NOT NULL DEFAULT NOW()
);

-- PostgreSQL now()는 트랜잭션 시작 시각이라 동일 트랜잭션 내 다중 이벤트의 created_at이 같을 수 있다.
-- id DESC 인덱스로 정렬 일관성과 beforeId 커서 페이지네이션을 보장한다.
CREATE INDEX IF NOT EXISTS idx_capital_ledger_session_id
    ON capital_ledger_event (session_kind, session_id, id DESC);

CREATE INDEX IF NOT EXISTS idx_capital_ledger_order
    ON capital_ledger_event (order_id)
    WHERE order_id IS NOT NULL;

COMMENT ON TABLE capital_ledger_event IS 'FD02 실자금 세션(LIVE·DYNAMIC REAL) 불변 자금 변동 원장 (Append-only, FK/CHECK 없음)';
COMMENT ON COLUMN capital_ledger_event.event_type IS 'RESERVE | RESERVE_RELEASE | BUY_REFUND | SELL_CREDIT | PHANTOM_SELL_CREDIT | MANUAL_RELEASE | ORPHAN_RESTORE | RECONCILE | OTHER';
COMMENT ON COLUMN capital_ledger_event.delta_available_krw IS '가용 KRW 변동분 (after - before). 0 변동은 기록하지 않는다.';
COMMENT ON COLUMN capital_ledger_event.delta_total_asset_krw IS '총자산 KRW 변동분 (동시 변동 시에만 기록, 변동 없으면 NULL)';
COMMENT ON COLUMN capital_ledger_event.available_before_krw IS '변동 직전 가용 KRW (원장 시작 기준점·체인 정합성 검증용)';
COMMENT ON COLUMN capital_ledger_event.available_after_krw IS '변동 직후 가용 KRW';
COMMENT ON COLUMN capital_ledger_event.settlement_order_ref IS 'dynamic_sell_settlement.order_ref 연결 키 (DYNAMIC 매도 정산 시)';
COMMENT ON COLUMN capital_ledger_event.tx_mode IS 'WITHIN(호출부 트랜잭션 합류) | REQUIRES_NEW(갱신기 독립 트랜잭션)';
