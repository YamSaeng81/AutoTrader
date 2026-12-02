-- DYNAMIC 세션 종료·정리 게이트 (live-dynamic-monitor-20261129). 읽기 전용. LIVE 게이트 v4와 같은 차단/보류 정의를
-- session_kind='DYNAMIC'·dynamic_session 으로 옮겼다. 1회 제한(buy_rows<=1)은 LIVE 전용이라 넣지 않는다.
-- 대신 제외 코인 매수·매회 상한 초과 요청을 차단 열로 센다. 판정은 dyn_gate_check.py 가 한다.
-- 사용: psql -X -v ON_ERROR_STOP=1 -A -F '|' -P footer=off -v sid=<대상 ID> -f gate-dynamic.sql
WITH t AS (SELECT :'sid'::bigint AS sid),
o AS (SELECT o.* FROM "order" o, t WHERE o.session_kind = 'DYNAMIC' AND o.session_id = t.sid),
p AS (SELECT p.* FROM position p, t WHERE p.session_kind = 'DYNAMIC' AND p.session_id = t.sid)
SELECT
  (s.id IS NOT NULL)                                   AS found,
  t.sid                                                AS target_sid,
  s.status, s.trading_mode, s.strategy_type, s.timeframe,
  s.initial_capital, s.invest_ratio,
  jsonb_typeof(s.strategy_params -> 'maxOrderKrw')     AS max_order_type,
  s.strategy_params ->> 'maxOrderKrw'                  AS max_order_text,
  (s.strategy_params -> 'excludeCoins')::text          AS exclude_coins_text,
  (s.started_at IS NOT NULL)                           AS started,
  (s.stopped_at IS NOT NULL)                           AS stopped_at_set,
  (SELECT count(*) FROM o WHERE o.state IN ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED')) AS active_orders,
  (SELECT count(*) FROM o WHERE o.state IS NULL OR o.state NOT IN
     ('PENDING','INTENT_READY','SUBMITTING','UNKNOWN','SUBMITTED','PARTIAL_FILLED','FILLED','CANCELLED','FAILED')) AS unknown_order_states,
  (SELECT count(*) FROM o WHERE o.fill_accounting_pending)                                   AS fill_accounting_pending,
  (SELECT count(*) FROM o WHERE UPPER(o.side) = 'SELL' AND o.state = 'FILLED' AND o.sell_applied_at IS NULL) AS sell_unapplied,
  (SELECT count(*) FROM p WHERE p.status IN ('OPEN','CLOSING'))                             AS open_or_residual_positions,
  (SELECT count(*) FROM p WHERE p.status IS NULL OR p.status NOT IN ('OPEN','CLOSING','CLOSED')) AS unknown_position_status,
  (SELECT count(*) FROM position_cleanup c, t WHERE c.session_kind = 'DYNAMIC' AND c.session_id = t.sid AND c.done_at IS NULL) AS cleanup_pending,
  (SELECT count(*) FROM o WHERE UPPER(o.side) = 'BUY' AND o.coin_pair IN
     (SELECT jsonb_array_elements_text(COALESCE(s.strategy_params -> 'excludeCoins','[]'::jsonb))))       AS excluded_coin_buys,
  (SELECT count(*) FROM o WHERE UPPER(o.side) = 'BUY' AND (o.quantity IS NULL OR o.quantity > 5500))     AS buys_above_max,
  (SELECT count(*) FROM o WHERE (o.state = 'FAILED' AND (o.failure_code IS NULL OR o.failure_code NOT IN
       ('WITHDRAWN_STOPPED','WITHDRAWN_OWNER_LOST','WITHDRAWN_DISPATCH_LOST','RISK_REJECTED','CLIENT_UNAVAILABLE','EXCHANGE_REJECTED')))
     OR (o.state = 'CANCELLED' AND o.cancel_confirmed_at IS NULL))                            AS unproven_terminal,
  (SELECT count(*) FROM order_settlement_discrepancy d JOIN o ON o.id = d.order_id WHERE d.resolved_at IS NULL) AS discrepancy_open,
  (SELECT count(*) FROM o WHERE UPPER(o.side) = 'BUY')                                       AS buy_rows,
  (SELECT count(*) FROM o WHERE UPPER(o.side) = 'SELL')                                      AS sell_rows,
  (SELECT count(*) FROM position_cleanup c, t WHERE c.session_kind = 'DYNAMIC' AND c.session_id = t.sid AND c.done_at IS NOT NULL) AS cleanup_done,
  (SELECT count(*) FROM o WHERE o.settlement_final = false AND o.fee_source IS NOT NULL AND o.exchange_order_id IS NOT NULL) AS settlement_recheck,
  (SELECT count(*) FROM o WHERE o.state IN ('INTENT_READY','SUBMITTING','UNKNOWN'))          AS unresolved_submissions,
  'END'                                                AS end_mark
FROM t LEFT JOIN dynamic_session s ON s.id = t.sid;
