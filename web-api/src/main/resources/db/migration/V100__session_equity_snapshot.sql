-- V100 — FD03 1차 세션별 읽기 전용 순자산 스냅숏 (2026-12-15)
--
-- 목적:
--   1) 세션 단위 순자산 추이를 읽기 전용으로 축적한다(LIVE·DYNAMIC 1분 M1, PAPER·DYN_PAPER 1시간 H1).
--   2) 실자금 세션의 매수 예약/부분체결/대체시세 상태를 가용현금·미체결매수예약·보유원가·보유평가·순자산으로
--      분리 기록하고, 이중계산이나 대체시세 위험이 있는 시점은 judged=FALSE(holdings_mark_krw·equity_krw NULL)로
--      남겨 관측 공백과 미판정 시점을 구분한다.
--   3) session_id 에 외래키(FK)를 두지 않는다 — INSERT 시 부모 세션 행에 FOR KEY SHARE 잠금이 걸려
--      LIVE·DYNAMIC 매수 틱의 FOR UPDATE 와 충돌하는 것을 원천 차단한다.
--   4) 모의투자 보호 66세션(PAPER #522..587)은 수집·조회 단계에서 모두 제외한다.

CREATE TABLE IF NOT EXISTS session_equity_snapshot (
    id                  BIGSERIAL       PRIMARY KEY,
    session_kind        VARCHAR(16)     NOT NULL CHECK (session_kind IN ('LIVE', 'DYNAMIC', 'PAPER', 'DYN_PAPER')),
    session_id          BIGINT          NOT NULL,
    granularity         VARCHAR(8)      NOT NULL CHECK (granularity IN ('M1', 'H1')),
    bucket_at           TIMESTAMPTZ     NOT NULL,
    taken_at            TIMESTAMPTZ     NOT NULL,
    available_krw       NUMERIC(24, 8)  NOT NULL,
    open_buy_commit_krw NUMERIC(24, 8)  NOT NULL DEFAULT 0,
    holdings_cost_krw   NUMERIC(24, 8)  NOT NULL DEFAULT 0,
    holdings_mark_krw   NUMERIC(24, 8),
    equity_krw          NUMERIC(24, 8),
    open_positions      INT             NOT NULL DEFAULT 0,
    closing_positions   INT             NOT NULL DEFAULT 0,
    price_source        VARCHAR(64)     NOT NULL,
    judged              BOOLEAN         NOT NULL,
    source_updated_at   TIMESTAMPTZ,
    CONSTRAINT uq_session_equity_snapshot_bucket UNIQUE (session_kind, session_id, granularity, bucket_at)
);

CREATE INDEX IF NOT EXISTS idx_session_equity_snapshot_lookup
    ON session_equity_snapshot (session_kind, session_id, granularity, bucket_at DESC);

CREATE INDEX IF NOT EXISTS idx_session_equity_snapshot_taken_at
    ON session_equity_snapshot (taken_at);

COMMENT ON TABLE  session_equity_snapshot                     IS 'FD03 1차 세션별 읽기 전용 순자산 스냅숏(FK 없음, 35일 보존)';
COMMENT ON COLUMN session_equity_snapshot.session_kind        IS '세션 종류: LIVE | DYNAMIC | PAPER | DYN_PAPER';
COMMENT ON COLUMN session_equity_snapshot.session_id          IS '해당 세션 테이블의 PK (외래키 미선언)';
COMMENT ON COLUMN session_equity_snapshot.granularity         IS '수집 주기: M1(실자금 1분) | H1(모의 1시간)';
COMMENT ON COLUMN session_equity_snapshot.bucket_at           IS '절삭된 UTC 버킷 시각(분 또는 시 단위, 멱등 키)';
COMMENT ON COLUMN session_equity_snapshot.taken_at            IS '실제 관측 시각(UTC)';
COMMENT ON COLUMN session_equity_snapshot.available_krw       IS '가용 현금(매수 예약 차감 후 잔액)';
COMMENT ON COLUMN session_equity_snapshot.open_buy_commit_krw IS '미체결 매수 주문의 순수 예약액(체결 전 주문만 합산)';
COMMENT ON COLUMN session_equity_snapshot.holdings_cost_krw   IS '열린 포지션(OPEN·CLOSING) 원가 합계(size * avg_price)';
COMMENT ON COLUMN session_equity_snapshot.holdings_mark_krw   IS '열린 포지션 평가액(judged=FALSE 이면 NULL)';
COMMENT ON COLUMN session_equity_snapshot.equity_krw          IS '세션 순자산 평가액(judged=FALSE 이면 NULL)';
COMMENT ON COLUMN session_equity_snapshot.open_positions      IS 'OPEN·CLOSING 상태 포지션 수';
COMMENT ON COLUMN session_equity_snapshot.closing_positions   IS '그중 CLOSING(청산 대기) 상태 포지션 수';
COMMENT ON COLUMN session_equity_snapshot.price_source        IS '가격 출처 또는 미판정 사유 코드';
COMMENT ON COLUMN session_equity_snapshot.judged              IS '신뢰 가능한 평가값 여부(FALSE면 equity_krw·holdings_mark_krw NULL)';
COMMENT ON COLUMN session_equity_snapshot.source_updated_at   IS 'PAPER·DYN_PAPER 저장 시각 또는 실자금 마크 중 가장 이른 관측 시각';
