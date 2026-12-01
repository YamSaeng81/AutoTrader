"""격리 PG 1묶음 — 고정 제품 44ab73de 마이그레이션(V1~V96)을 새 임시 DB 에 적용하고 합성 행으로 새 SQL 만 확인한 뒤 DB 를 지운다.

운영 DB·기존 로컬 DB 는 건드리지 않는다(새 DB 이름으로만 접속). 사용: python -I pg_schema_check.py <repo> <out.json>
"""
import json
import pathlib
import subprocess
import sys
import tempfile
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pair_ledger as pl  # noqa: E402
import pair_monitor as mon  # noqa: E402
import pair_runner as rn  # noqa: E402

REPO, OUT = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
PIN = '44ab73de7b6458dfcb7a0e50816f31e020286074'
DB = 'pair94_schema_check_20261201'
C = 'crypto-auto-trader-db-1'
results = []


def check(name, ok, detail=None):
    results.append({'case': name, 'pass': bool(ok), 'detail': detail})


def psql(sql, db=DB, write=False, sid=None, tabular=False):
    args = ['docker', 'exec', '-i', '-e', 'PGOPTIONS=-c client_min_messages=error' if write else
            'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000',
            C, 'psql', '-X', '-qA', '-F', '|', '-P', 'footer=off', '-v', 'ON_ERROR_STOP=1', '-U', 'trader', '-d', db]
    if not tabular:
        args.append('-t')
    if sid is not None:
        args += ['-v', 'sid=' + str(int(sid))]
    p = subprocess.run(args, input=sql.encode(), capture_output=True)
    if p.returncode or p.stderr:
        raise RuntimeError('PSQL rc=%s %s' % (p.returncode, p.stderr.decode('utf-8', 'replace')[:400]))
    return p.stdout


def W(sql):
    return psql(sql, write=True)


def migrations():
    names = subprocess.run(['git', 'ls-tree', '-r', '--name-only', PIN], cwd=REPO, capture_output=True, check=True).stdout.decode().split()
    mig = [n for n in names if '/db/migration/V' in n and n.endswith('.sql')]
    key = lambda n: int(n.rsplit('/V', 1)[1].split('__', 1)[0])  # noqa: E731
    return sorted(mig, key=key)


mon.sql_query = lambda sql, sid=None, tabular=False: psql(sql, sid=sid, tabular=tabular)
exists = psql("SELECT 1 FROM pg_database WHERE datname='%s'" % DB, db='postgres').strip()
if exists:
    raise SystemExit('SCRATCH_DB_ALREADY_EXISTS')
psql('CREATE DATABASE %s' % DB, db='postgres', write=True)
try:
    files = migrations()
    for n in files:
        body = subprocess.run(['git', 'show', '%s:%s' % (PIN, n)], cwd=REPO, capture_output=True, check=True).stdout.decode('utf-8')
        W(body)
    check('migrations_applied', len(files) == 95 and files[-1].endswith('V96__paper_aligned_runtime_state.sql'), len(files))
    W("""
INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,invest_ratio,session_type,max_hold_hours,max_investment,stop_loss_pct,strategy_params,started_at)
 VALUES (203,'DAILY_SMA20','KRW-BTC','H1',20200,20200,20200,'RUNNING',0.995,'REAL',0,20000,5,'{}',now()-interval '3 hours'),
        (215,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-BTC','H1',10000,10000,10000,'STOPPED',0.55,'REAL',0,5500,5,'{"maxEntries":1}',null),
        (216,'X','KRW-BTC','H1',10000,10000,10000,'STOPPED',0.55,'REAL',0,5500,5,'{}',null);
INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,invest_ratio,stop_loss_pct,status,max_candidate_size,target_watch_size,min_atr_pct,max_spread_pct,watchlist_refresh_min,max_hold_hours,trading_mode,strategy_params,started_at,stopped_at)
 VALUES (94,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,0.55,5,'STOPPED',30,10,0.5,0.1,60,0,'REAL','{"excludeCoins":["KRW-BTC","KRW-ETH"],"maxOrderKrw":5500}','2026-11-29T10:23:45.173954Z','2026-11-29T14:25:00Z'),
        (60,'X','H1',10000,10000,10000,0.8,5,'RUNNING',30,10,0.5,0.1,60,24,'PAPER',null,now(),null);
INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id,invested_krw)
 VALUES (700,'KRW-BTC','BUY',1,1,0.00015,'OPEN','LIVE',203,19909.95);
INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_kind,session_id,position_id,applied_executed_funds,applied_paid_fee,reported_executed_volume,fill_accounting_pending,created_at)
 VALUES ('KRW-BTC','BUY','MARKET',20000,'FILLED','LIVE',203,700,19900,9.95,0.00015,false,now()-interval '2 hours'),
        ('KRW-XRP','BUY','MARKET',5500,'FILLED','DYN_PAPER',60,null,5500,null,1,false,now()),
        ('KRW-ETH','BUY','MARKET',5500,'FILLED','LIVE',214,null,5500,2.75,0.002,false,'2026-11-29T06:00:00Z');
INSERT INTO strategy_log(strategy_name,coin_pair,reason,was_executed,signal,session_type,session_id,ruleset_hash,created_at)
 VALUES ('COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-SOL','old interval',false,'HOLD','DYNAMIC',94,'h','2026-11-29T11:00:00Z');
""")
    since = '2026-12-01T00:00:00+00:00'
    s = mon.read(since)
    t, l = s['target'], s['live203']
    check('snapshot_parses', isinstance(t, dict) and isinstance(l, dict), sorted(s))
    check('dyn94_contract_ok_stopped', t['contract_ok'] is True and t['status'] == 'STOPPED' and t['orders'] == [], t['status'])
    check('dyn94_old_interval_decisions_excluded_only_after_new_start', t['decision_count'] == 1, t['decision_count'])
    check('live203_orders_positions_read', len(l['orders']) == 1 and l['orders'][0]['order_type'] == 'MARKET'
          and mon.live203_open_btc(s) == D('0.00015'), l['open_positions'])
    check('live203_running_not_foreign', s['real_running'] == [{'kind': 'LIVE', 'id': 203, 'status': 'RUNNING'}]
          and s['foreign_buys'] == 0 and s['foreign_active'] == 0 and s['foreign_open_positions'] == 0, s['real_running'])
    check('quiescent_with_203_holding', mon.quiescent(s) is True)
    b, c, z = pl.row_bound(l['orders'][0], D('0.0025'))
    check('row_bound_from_db_shape', b == D('20050') and c == D('19909.95'), str(b))
    h = json.loads(psql(rn.HISTORY_SQL), parse_float=D)
    check('history_sql', h['dyn94']['status'] == 'STOPPED' and h['dyn94']['orders'] == 0 and float(h['dyn94']['started_epoch']) == 1795947825.173954
          and h['live215']['status'] == 'STOPPED' and h['live203']['mode'] == 'REAL', h)
    W("UPDATE dynamic_session SET strategy_params='{\"excludeCoins\":[\"KRW-BTC\"],\"maxOrderKrw\":5500}' WHERE id=94")
    check('contract_detects_changed_exclude', mon.read(since)['target']['contract_ok'] is False)
    W("UPDATE dynamic_session SET strategy_params='{\"excludeCoins\":[\"KRW-BTC\",\"KRW-ETH\"],\"maxOrderKrw\":5500}' WHERE id=94")
    # 94 새 구간 시작 + 두 세션 동시 거래 + 외부 REAL 매수 1건
    W("""
UPDATE dynamic_session SET status='RUNNING', started_at=now(), stopped_at=null WHERE id=94;
INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id,invested_krw)
 VALUES (901,'KRW-SOL','BUY',1,1,0.02,'OPEN','DYNAMIC',94,5492.745);
INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_kind,session_id,position_id,applied_executed_funds,applied_paid_fee,reported_executed_volume,fill_accounting_pending,created_at)
 VALUES ('KRW-SOL','BUY','MARKET',5500,'PARTIAL_FILLED','DYNAMIC',94,901,3000,1.5,0.01,true,now());
INSERT INTO strategy_log(strategy_name,coin_pair,reason,was_executed,signal,session_type,session_id,ruleset_hash)
 VALUES ('COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-SOL','r',true,'BUY','DYNAMIC',94,'h');
""")
    s2 = mon.read(since)
    t2 = s2['target']
    check('new_interval_decisions_only', t2['decision_count'] == 1 and t2['decisions'][0]['coin_pair'] == 'KRW-SOL', t2['decision_count'])
    check('dyn94_active_counts', t2['active_orders'] == 1 and t2['fill_pending'] == 1 and t2['open_positions'] == 1 and mon.quiescent(s2) is False)
    check('both_running_allowed', s2['real_running'] == [{'kind': 'DYNAMIC', 'id': 94, 'status': 'RUNNING'}, {'kind': 'LIVE', 'id': 203, 'status': 'RUNNING'}],
          s2['real_running'])
    W("""INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_kind,session_id,created_at)
 VALUES ('KRW-ADA','BUY','MARKET',5500,'SUBMITTED','LIVE',216,now()),('KRW-ADA','BUY','MARKET',5500,'SUBMITTED','DYNAMIC',999,now());""")
    s3 = mon.read(since)
    check('foreign_real_and_unknown_owner_counted', s3['foreign_buys'] == 2 and s3['foreign_active'] == 2, [s3['foreign_buys'], s3['foreign_active']])
    summ = json.loads(psql(mon.decision_summary_sql()), parse_float=D)
    check('decision_summary_new_interval', summ['total'] == 1 and summ['executed'] == 1, summ)
    gate = psql((HERE / 'gate-dynamic.sql').read_text(encoding='utf-8'), sid=94, tabular=True)
    check('gate_sql_runs_for_94', b'END' in gate and b'|' in gate, gate.decode()[:120])
    try:
        mon.snapshot_sql("2026-12-01'; DROP TABLE x; --")
        check('since_injection_rejected', False)
    except ValueError:
        check('since_injection_rejected', True)
finally:
    psql('DROP DATABASE IF EXISTS %s' % DB, db='postgres', write=True)
    gone = not psql("SELECT 1 FROM pg_database WHERE datname='%s'" % DB, db='postgres').strip()
    check('scratch_db_dropped', gone)
OUT.write_text(json.dumps({'pin': PIN, 'db': DB, 'passed': sum(r['pass'] for r in results), 'total': len(results), 'results': results},
                          ensure_ascii=False, indent=1, default=str) + '\n', encoding='utf-8', newline='\n')
print(sum(r['pass'] for r in results), '/', len(results))
for r in results:
    if not r['pass']:
        print('FAIL', r['case'], r['detail'])
