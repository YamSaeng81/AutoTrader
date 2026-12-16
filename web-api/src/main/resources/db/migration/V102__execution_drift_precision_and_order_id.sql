-- V102: FD13 1차 — execution_drift_log 소수점 정밀도 확장 및 주문 단위 멱등 키(order_id) 추가 (2026-12-16)
--
-- 1) 저가 알트코인(DOGE·XRP·SHIB 등)의 신호가/체결가가 NUMERIC(20,2)에서 반올림·절사되어
--    슬리피지가 왜곡되던 문제를 해소하기 위해 NUMERIC(20,8)로 확장한다.
--    (정수부 12자리 유지로 BTC 원화 가격에도 충분하며, 기존 행 데이터 손실 없음)
-- 2) 원자적 매수 정산(부분 체결·수수료 정정 반복) 및 지정가 경로와의 중복 드리프트 기록을
--    차단하기 위해 order_id(NULL 허용)와 부분 유니크 인덱스를 추가한다.
--    테스트·이력 정리에 의한 order 삭제와 충돌하지 않도록 외래 키는 두지 않는다.

ALTER TABLE execution_drift_log
    ALTER COLUMN signal_price TYPE NUMERIC(20, 8),
    ALTER COLUMN fill_price   TYPE NUMERIC(20, 8);

ALTER TABLE execution_drift_log
    ADD COLUMN IF NOT EXISTS order_id BIGINT;

CREATE UNIQUE INDEX IF NOT EXISTS uk_execution_drift_order_id
    ON execution_drift_log (order_id)
    WHERE order_id IS NOT NULL;
