"""Isolated PG check: product 1b719645 migrations V1-V96 in a scratch DB; synthetic rows only."""
import json, pathlib, subprocess, sys, tempfile
from decimal import Decimal as D
SRC = pathlib.Path(sys.argv[1])
OUT = pathlib.Path(sys.argv[2])
sys.path.insert(0, str(SRC))
import ledger, monitor as mon, runner, dyn_gate_check, gate_check  # noqa

DB = 'ldm_schema_check_20261129'
results = []


def check(n, v, detail=None):
    results.append({'case': n, 'pass': bool(v), 'detail': detail})


def psql(sql, sid=None, tabular=False, write=False):
    args = ['docker', 'exec', '-i']
    args += ['-e', 'PGOPTIONS=-c client_min_messages=warning' if write else 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000']
    args += ['crypto-auto-trader-db-1', 'psql', '-X', '-qA', '-F', '|', '-P', 'footer=off', '-v', 'ON_ERROR_STOP=1', '-U', 'trader', '-d', DB]
    if not tabular:
        args.append('-t')
    if sid is not None:
        args += ['-v', 'sid=' + str(int(sid))]
    p = subprocess.run(args, input=sql.encode(), capture_output=True)
    if p.returncode or p.stderr:
        raise RuntimeError('PSQL rc=%s %s' % (p.returncode, p.stderr.decode()[:400]))
    return p.stdout


mon.sql_query = psql
W = lambda s: psql(s, write=True)
W("""
TRUNCATE strategy_log, position_cleanup, order_settlement_discrepancy, position, "order", live_trading_session, dynamic_session RESTART IDENTITY CASCADE;
INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,invest_ratio,session_type,max_hold_hours,max_investment,stop_loss_pct,strategy_params)
 VALUES (203,'X','KRW-BTC','H1',20200,20200,20200,'CREATED',0.8,'REAL',24,null,5,null),
        (214,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-ETH','H1',10000,10000,10000,'STOPPED',0.55,'REAL',0,5500,5,'{"maxEntries":1}'),
        (215,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-BTC','H1',10000,10000,10000,'CREATED',0.55,'REAL',0,5500,5,'{"maxEntries":1}');
INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,invest_ratio,stop_loss_pct,status,max_candidate_size,target_watch_size,min_atr_pct,max_spread_pct,watchlist_refresh_min,max_hold_hours,trading_mode,strategy_params)
 VALUES (94,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,0.55,5,'CREATED',30,10,0.5,0.1,60,0,'REAL','{"excludeCoins":["KRW-BTC","KRW-ETH"],"maxOrderKrw":5500}'),
        (60,'X','H1',10000,10000,10000,0.8,5,'RUNNING',30,10,0.5,0.1,60,24,'PAPER',null);
INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_kind,session_id,applied_executed_funds,applied_paid_fee,reported_executed_volume,created_at)
 VALUES ('KRW-ETH','BUY','MARKET',5500,'FILLED','LIVE',214,5500,2.75,0.002,'2026-11-29T06:00:00Z'),
        ('KRW-XRP','BUY','MARKET',5500,'FILLED','DYN_PAPER',60,5500,null,1,'2026-11-29T06:00:00Z'),
        ('KRW-BTC','BUY','MARKET',9950,'FILLED','LIVE',150,9950,4.9,0.0001,'2026-10-01T00:00:00Z');
""")
for kind in ('LIVE', 'DYNAMIC'):
    s = mon.read(kind)
    check('snapshot_parses_' + kind, isinstance(s.get('target'), dict) and isinstance(s.get('ledger'), dict))
    check('contract_ok_for_created_' + kind, s['target']['contract_ok'] is True and s['target']['status'] == 'CREATED', s['target'].get('contract_ok'))
    summ = json.loads(psql(mon.decision_summary_sql(kind)), parse_float=D)
    check('decision_summary_parses_' + kind, summ['total'] == 0 and summ['by_signal'] == {} and summ['ruleset_hashes'] == [None] or summ['ruleset_hashes'] == [])
lv = json.loads(psql(ledger.LEDGER_SQL), parse_float=D)
sm = ledger.summarize(lv['rows'])
check('ledger_counts_real_since_epoch_only', len(lv['rows']) == 1 and sm['confirmed_total'] == ledger.PRIOR + D('5502.75'), [r['sid'] for r in lv['rows']])
check('ledger_paper_and_preepoch_not_foreign', lv['foreign_buys'] == 0 and lv['real_running'] == [])
pf = json.loads(psql(runner.PREFLIGHT_SQL), parse_float=D)
check('preflight_sql_parses', {(x['id'], x['status']) for x in pf['real_live']} == {(203, 'CREATED'), (215, 'CREATED')}
      and [(x['id'], x['status']) for x in pf['real_dynamic']] == [(94, 'CREATED')] and pf['sid203_ok'] is True and pf['active_real_orders'] == 0, pf)
# 계약 변조 감지
W("UPDATE dynamic_session SET strategy_params='{\"excludeCoins\":[\"KRW-BTC\"],\"maxOrderKrw\":5500}' WHERE id=94")
check('contract_detects_changed_exclude', mon.read('DYNAMIC')['target']['contract_ok'] is False)
W("UPDATE dynamic_session SET strategy_params='{\"excludeCoins\":[\"KRW-BTC\",\"KRW-ETH\"],\"maxOrderKrw\":5500}' WHERE id=94")
# DYNAMIC 실행 중 — 반복 매수·부분 체결·외부 행
W("""
UPDATE dynamic_session SET status='RUNNING', started_at=now() WHERE id=94;
INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id,exit_reason,invested_krw,realized_pnl,position_fee)
 VALUES (900,'KRW-XRP','BUY',1,1,5000,'CLOSED','DYNAMIC',94,'TAKE_PROFIT',5500,90,5.55),(901,'KRW-SOL','BUY',1,1,1,'OPEN','DYNAMIC',94,null,5500,0,0);
INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_kind,session_id,position_id,applied_executed_funds,applied_paid_fee,reported_executed_volume,sell_applied_at,cancel_confirmed_at,created_at)
 VALUES ('KRW-XRP','BUY','MARKET',5500,'FILLED','DYNAMIC',94,900,5500,2.75,5000,null,null,now()),
        ('KRW-XRP','SELL','MARKET',5000,'FILLED','DYNAMIC',94,900,5600,2.8,5000,now(),null,now()),
        ('KRW-SOL','BUY','MARKET',5500,'PARTIAL_FILLED','DYNAMIC',94,901,3000,1.5,1,null,null,now());
INSERT INTO strategy_log(strategy_name,coin_pair,reason,was_executed,signal,session_type,session_id,ruleset_hash,blocked_reason)
 VALUES ('COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-XRP','r',true,'BUY','DYNAMIC',94,'abc',null),('COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-ADA','r',false,'BUY','DYNAMIC',94,'abc','BTC_MARKET_GUARD 발동'),
        ('COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-ADA','r',false,'HOLD','DYNAMIC',94,'abc',null);
""")
s = mon.read('DYNAMIC')
t = s['target']
check('running_snapshot_counts', t['contract_ok'] is True and t['decision_count'] == 3 and t['active_orders'] == 1 and t['open_positions'] == 1
      and len(t['orders']) == 3 and t['orders'][0]['side'] == 'BUY' and t['orders'][1]['sell_applied'] is True, t)
sm = ledger.summarize(s['ledger']['rows'])
check('partial_fill_in_progress_reserved_in_db_ledger', sm['unresolved'] == 1 and sm['worst_total'] == ledger.PRIOR + D('5502.75') + D('5502.75') + D('5600'), str(sm['worst_total']))
check('running_dynamic_is_listed_real_running', s['ledger']['real_running'] == [{'kind': 'DYNAMIC', 'id': 94, 'status': 'RUNNING'}])
ctx = {'armed_epoch': 0, 'deadline_epoch': 1e12, 'no_decision_grace_seconds': 4200, 'session_budget': D('22400')}
check('decide_continues_on_real_snapshot', mon.decide('DYNAMIC', s, ctx, 100) is None, mon.decide('DYNAMIC', s, ctx, 100))
summ = json.loads(psql(mon.decision_summary_sql('DYNAMIC')), parse_float=D)
check('decision_summary_values', summ['total'] == 3 and summ['by_signal'] == {'BUY': 2, 'HOLD': 1} and summ['executed'] == 1
      and summ['blocked_top'][0]['n'] == 1 and summ['coins_evaluated'] == 2 and summ['ruleset_hashes'] == ['abc'], summ)
W("INSERT INTO \"order\"(coin_pair,side,order_type,quantity,state,session_kind,session_id,created_at) VALUES ('KRW-DOGE','BUY','MARKET',5000,'SUBMITTED','LIVE',88888,now())")
check('orphan_buy_row_counts_foreign', json.loads(psql(ledger.LEDGER_SQL))['foreign_buys'] == 1)
W("DELETE FROM \"order\" WHERE session_id=88888")
# 종료 후 게이트 — 정상
W("""
UPDATE "order" SET state='CANCELLED', cancel_confirmed_at=now() WHERE coin_pair='KRW-SOL' AND side='BUY' AND session_kind='DYNAMIC';
INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_kind,session_id,position_id,applied_executed_funds,applied_paid_fee,reported_executed_volume,sell_applied_at,created_at)
 VALUES ('KRW-SOL','SELL','MARKET',1,'FILLED','DYNAMIC',94,901,2990,1.495,1,now(),now());
UPDATE position SET status='CLOSED', exit_reason='FORCED_STOP' WHERE id=901;
INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at,done_at) VALUES (901,'DYNAMIC',94,'stop',now(),now());
UPDATE dynamic_session SET status='STOPPED', stopped_at=now() WHERE id=94;
""")
with tempfile.TemporaryDirectory() as tmp:
    tp = pathlib.Path(tmp)
    (tp / 'rc').write_text('0\n')

    def gate(kind, sid):
        sqlf, chk = ('gate-dynamic.sql', dyn_gate_check) if kind == 'DYNAMIC' else ('recovery-gate-v4.sql', gate_check)
        (tp / 'g').write_bytes(psql((SRC / sqlf).read_text(encoding='utf-8'), sid=sid, tabular=True))
        (tp / 'reg').write_text(mon.REGISTRATION[kind])
        return chk.judge(str(tp / 'g'), str(tp / 'rc'), str(tp / 'reg'))
    v = gate('DYNAMIC', 94)
    check('dynamic_gate_pass_after_clean_stop', v[0] == 'PASS', v)
    snap = mon.read('DYNAMIC')
    tot = mon.order_totals(snap['target']['orders'])
    check('db_order_totals_partial_fill', tot['buy_gross'] == D('8504.25') and tot['order_net_pnl'] == D('81.455'), {k: str(x) for k, x in tot.items()})
    check('settled_true_after_clean_stop', mon.settled(snap['target']))
    check('exit_classes_from_db', mon.classify_exits(snap['target']['positions']) == {'natural': 1, 'forced': 1, 'entry_rejected': 0, 'open_or_unknown': 0})
    W("INSERT INTO \"order\"(coin_pair,side,order_type,quantity,state,session_kind,session_id,failure_code,created_at) VALUES ('KRW-ETH','BUY','MARKET',5500,'FAILED','DYNAMIC',94,'RISK_REJECTED',now())")
    v = gate('DYNAMIC', 94)
    check('dynamic_gate_fails_excluded_coin_buy', v[0] == 'FAIL' and any('excluded_coin_buys' in x for x in v[1]), v)
    W("DELETE FROM \"order\" WHERE coin_pair='KRW-ETH' AND session_kind='DYNAMIC'")
    W("UPDATE position SET status='CLOSING' WHERE id=901")
    v = gate('DYNAMIC', 94)
    check('dynamic_gate_fails_closing_position', v[0] == 'FAIL', v)
    W("UPDATE position SET status='CLOSED' WHERE id=901; INSERT INTO order_settlement_discrepancy(order_id,kind) SELECT id,'X' FROM \"order\" WHERE session_kind='DYNAMIC' LIMIT 1")
    v = gate('DYNAMIC', 94)
    check('dynamic_gate_holds_open_discrepancy', v[0] == 'HOLD', v)
    W("UPDATE live_trading_session SET status='STOPPED', started_at=now(), stopped_at=now() WHERE id=215")
    v = gate('LIVE', 215)
    check('live_gate_v4_pass_for_215_btc', v[0] == 'PASS', v)
    check('live_contract_still_ok_after_stop', mon.read('LIVE')['target']['contract_ok'] is True)

OUT.write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str) + '\n', encoding='utf-8')
bad = [r for r in results if not r['pass']]
print(len(results) - len(bad), '/', len(results), 'isolated PG checks (scratch DB, synthetic rows)')
for r in bad:
    print('FAIL', r['case'], str(r['detail'])[:600])
raise SystemExit(1 if bad else 0)
