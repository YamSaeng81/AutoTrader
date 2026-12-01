"""격리 PG — R1 소유 분류 경계. 실제 수정 SQL(snapshot_sql) 결과를 감시 판정(decide/arm)에 그대로 연결한다.

새 임시 DB 에 고정 44ab73de 마이그레이션 V1~V96 을 적용하고 합성 행만 넣는다. 끝나면 DB 를 지운다.
운영 DB·기존 로컬 DB 에는 접속하지 않는다. PAPER 성과는 읽지 않는다(분류만 확인).
사용: python -I pg_owner_check.py <repo> <out.json>
"""
import json
import pathlib
import subprocess
import sys
from decimal import Decimal as D

HERE = pathlib.Path(__file__).resolve().parent
# 선택 3번째 인자: 대조용으로 다른 후보 폴더의 pair_monitor 를 쓴다(예: 기존 r1). 기본은 이 폴더.
SRC = pathlib.Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else HERE
sys.path.insert(0, str(SRC))
import pair_ledger as pl  # noqa: E402
import pair_monitor as mon  # noqa: E402

REPO, OUT = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
PIN = '44ab73de7b6458dfcb7a0e50816f31e020286074'
DB = 'pair94_owner_check_20261201'
C = 'crypto-auto-trader-db-1'
FEE = D('0.0025')
results = []
notes = []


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
    return sorted(mig, key=lambda n: int(n.rsplit('/V', 1)[1].split('__', 1)[0]))


def cap_view(snap):
    """제품 GET 대신 같은 행 정의로 만든 합성 한도 응답(판정 연결용). 회원 행만 센다."""
    bound = pl.PRIOR
    for o in snap['target']['orders'] + snap['live203']['orders']:
        if o['side'] == 'BUY':
            bound += pl.row_bound(o, FEE)[0]
    return {'enabled': True, 'configProblem': None, 'blockingProblem': None, 'nonMembers': 'REJECT', 'capKrw': D('50000'),
            'priorKrw': pl.PRIOR, 'feeRate': FEE, 'epoch': '2026-10-30T04:16:58Z',
            'members': [{'kind': k, 'id': i, 'memberValid': True} for k, i in pl.MEMBERS], 'rowProblem': None,
            'usage': {'includesPriorKrw': True, 'boundKrw': bound, 'remainingBoundKrw': D('50000') - bound, 'exceeded': False,
                      'unconfirmedRows': 0}}


def breakdown():
    if not hasattr(mon, 'owner_breakdown_sql'):
        return None
    q = ("SELECT json_build_object('orders_active'," + mon.owner_breakdown_sql('"order"', 'o', 'o.state IN ' + mon.ACTIVE_SQL)
         + ",'orders_new_buy'," + mon.owner_breakdown_sql('"order"', 'o', "upper(o.side)='BUY' AND o.created_at >= TIMESTAMPTZ '" + SINCE + "'")
         + ",'positions_open'," + mon.owner_breakdown_sql('position', 'p', "p.status IN ('OPEN','CLOSING')")
         + ",'cleanup_pending'," + mon.owner_breakdown_sql('position_cleanup', 'c', 'c.done_at IS NULL') + ");")
    return json.loads(psql(q))


def judge():
    snap = mon.read(SINCE)
    started = float(snap['target']['started_epoch'])
    ctx = {'armed_epoch': started - 1, 'deadline_epoch': started + 9e5, 'not_after_epoch': started + 9e5,
           'baseline_started_epoch': 1795947825.173954, 'no_decision_grace_seconds': 7200,
           'session_budget': D('16541.25'), 'live203_reserve': D('20050')}
    counts = {k: snap[k] for k in ('foreign_buys', 'foreign_active', 'foreign_open_positions', 'foreign_cleanup')}
    return mon.decide(snap, cap_view(snap), ctx, started + 10), counts


def boundary(name, setup_sql, teardown_sql, want_reason, want_counts):
    W(setup_sql)
    try:
        reason, counts = judge()
        check(name, reason == want_reason and counts == want_counts, {'reason': reason, 'counts': counts, 'breakdown': breakdown()})
    finally:
        W(teardown_sql)


mon.sql_query = lambda sql, sid=None, tabular=False: psql(sql, sid=sid, tabular=tabular)
if psql("SELECT 1 FROM pg_database WHERE datname='%s'" % DB, db='postgres').strip():
    raise SystemExit('SCRATCH_DB_ALREADY_EXISTS')
psql('CREATE DATABASE %s' % DB, db='postgres', write=True)
try:
    files = migrations()
    for n in files:
        W(subprocess.run(['git', 'show', '%s:%s' % (PIN, n)], cwd=REPO, capture_output=True, check=True).stdout.decode('utf-8'))
    check('migrations_applied', len(files) == 95 and files[-1].endswith('V96__paper_aligned_runtime_state.sql'), len(files))
    fks = psql("""SELECT COALESCE(json_agg(conname ORDER BY conname),'[]') FROM pg_constraint
                  WHERE contype='f' AND conrelid IN ('"order"'::regclass,'position'::regclass,'position_cleanup'::regclass);""").decode().strip()
    nn = psql("""SELECT json_agg(table_name||'.'||column_name||'='||is_nullable ORDER BY table_name,column_name) FROM information_schema.columns
                 WHERE table_schema='public' AND table_name IN ('order','position','position_cleanup') AND column_name IN ('session_kind','session_id');""").decode().strip()
    notes.append({'schema_fks': json.loads(fks), 'schema_nullability': json.loads(nn)})
    # 고정 스키마에서 session_kind 는 NOT NULL 이다. "종류 NULL" 경계는 방어 확인용으로 임시 DB 에서만 제약을 푼다.
    W('ALTER TABLE "order" ALTER COLUMN session_kind DROP NOT NULL; ALTER TABLE position ALTER COLUMN session_kind DROP NOT NULL;')
    # 없는 세션 ID 를 넣기 위해 임시 DB 에서만 세션 FK 를 푼다(운영 스키마 FK 목록은 notes 에 보존).
    for con in json.loads(fks):
        if 'session' in con:
            for t in ('"order"', 'position', 'position_cleanup'):
                W('ALTER TABLE %s DROP CONSTRAINT IF EXISTS %s;' % (t, con))
    W("""
INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,invest_ratio,session_type,max_hold_hours,max_investment,stop_loss_pct,strategy_params,started_at)
 VALUES (203,'DAILY_SMA20','KRW-BTC','H1',20200,20200,20200,'RUNNING',0.995,'REAL',0,20000,5,'{}',now()-interval '3 hours'),
        (215,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-BTC','H1',10000,10000,10000,'STOPPED',0.55,'REAL',0,5500,5,'{"maxEntries":1}',null),
        (216,'X','KRW-BTC','H1',10000,10000,10000,'STOPPED',0.55,'REAL',0,5500,5,'{}',null),
        (300,'X','KRW-BTC','H1',10000,10000,10000,'RUNNING',0.55,'PAPER',0,5500,5,'{}',now());
INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,invest_ratio,stop_loss_pct,status,max_candidate_size,target_watch_size,min_atr_pct,max_spread_pct,watchlist_refresh_min,max_hold_hours,trading_mode,strategy_params,started_at,stopped_at)
 VALUES (94,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,0.55,5,'STOPPED',30,10,0.5,0.1,60,0,'REAL','{"excludeCoins":["KRW-BTC","KRW-ETH"],"maxOrderKrw":5500}','2026-11-29T10:23:45.173954Z','2026-11-29T14:25:00Z'),
        (60,'X','H1',10000,10000,10000,0.8,5,'RUNNING',30,10,0.5,0.1,60,24,'PAPER',null,now(),null);
INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id,invested_krw)
 VALUES (700,'KRW-BTC','BUY',1,1,0.00015,'OPEN','LIVE',203,19909.95),
        (701,'KRW-ADA','BUY',1,1,1,'CLOSED','LIVE',null,5000),
        (702,'KRW-ADA','BUY',1,1,1,'CLOSED','DYNAMIC',99999,5000),
        (703,'KRW-ADA','BUY',1,1,1,'CLOSED','LIVE',null,5000);
INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_kind,session_id,position_id,applied_executed_funds,applied_paid_fee,reported_executed_volume,fill_accounting_pending,created_at)
 VALUES ('KRW-BTC','BUY','MARKET',20000,'FILLED','LIVE',203,700,19900,9.95,0.00015,false,now()-interval '2 hours'),
        ('KRW-ADA','BUY','MARKET',5000,'FILLED','LIVE',null,701,5000,2.5,1,false,'2026-10-01T00:00:00Z'),
        ('KRW-ADA','BUY','MARKET',5000,'FILLED','DYNAMIC',99999,702,5000,2.5,1,false,'2026-10-01T00:00:00Z'),
        ('KRW-ADA','BUY','MARKET',5000,'FILLED','LIVE',null,null,5000,2.5,1,false,null);
INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at,done_at)
 VALUES (701,'LIVE',0,'OLD','2026-10-01T00:00:00Z','2026-10-01T01:00:00Z');
""")
    SINCE = '2026-12-01T00:00:00+00:00'
    # ── 시작 전: 과거 종결 고아 행만으로는 막지 않는다 → arm 이 실제 SQL 로 통과 ──
    s0 = mon.read(SINCE)
    check('baseline_historical_orphans_not_counted', all(s0[k] == 0 for k in ('foreign_buys', 'foreign_active', 'foreign_open_positions', 'foreign_cleanup')),
          {'counts': {k: s0[k] for k in ('foreign_buys', 'foreign_active', 'foreign_open_positions', 'foreign_cleanup')}, 'breakdown': breakdown()})

    class Acct:
        def api(self, method, path):
            if path == mon.CAP_GET:
                return cap_view(mon.read(SINCE))
            if 'order-chance' in path:
                return {'market': {'id': 'KRW-BTC'}, 'bid_account': {'currency': 'KRW', 'balance': D('35000'), 'locked': D(0)}}
            if path == '/api/v1/account/summary':
                return {'apiKeyConfigured': True, 'holdings': [{'currency': 'KRW', 'balance': D('35000'), 'locked': D(0)},
                                                              {'currency': 'BTC', 'balance': D('0.00015'), 'locked': D(0)}]}
            raise AssertionError('NO_POST_IN_PG_CHECK ' + path)
    acct = Acct()
    mon.api, mon.read_cap = acct.api, (lambda: acct.api('GET', mon.CAP_GET))
    mon.SLEEP = lambda s: None
    import tempfile
    cfg = {'observe_seconds': 21600, 'no_decision_grace_seconds': 4200, 'not_after_epoch': 9e9,
           'baseline_started_epoch': 1795947825.173954}
    with tempfile.TemporaryDirectory() as tmp:
        try:
            mon.arm(cfg, D('16541.25'), D('20050'), pathlib.Path(tmp))
            check('arm_passes_with_real_sql_and_historical_orphans', True)
        except Exception as exc:
            check('arm_passes_with_real_sql_and_historical_orphans', False, str(exc))
    W("INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id,invested_krw) VALUES (750,'KRW-XRP','BUY',1,1,1,'OPEN','LIVE',null,5000);")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            mon.arm(cfg, D('16541.25'), D('20050'), pathlib.Path(tmp))
            check('arm_rejects_unknown_owner_open_position', False)
        except RuntimeError as exc:
            check('arm_rejects_unknown_owner_open_position', str(exc) == 'FOREIGN_ACTIVITY_BEFORE_START', str(exc))
    W('DELETE FROM position WHERE id=750;')

    # ── 94 새 구간 시작 + 정상 203/94 활동 ──
    W("""
UPDATE dynamic_session SET status='RUNNING', started_at=now(), stopped_at=null WHERE id=94;
INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id,invested_krw)
 VALUES (901,'KRW-SOL','BUY',1,1,0.02,'OPEN','DYNAMIC',94,5492.745);
INSERT INTO "order"(id,coin_pair,side,order_type,quantity,state,session_kind,session_id,position_id,applied_executed_funds,applied_paid_fee,reported_executed_volume,fill_accounting_pending,created_at)
 VALUES (9001,'KRW-SOL','BUY','MARKET',5500,'FILLED','DYNAMIC',94,901,5490,2.745,0.02,false,now()),
        (9002,'KRW-BTC','SELL','MARKET',0.00015,'SUBMITTED','LIVE',203,700,null,null,null,true,now());
INSERT INTO strategy_log(strategy_name,coin_pair,reason,was_executed,signal,session_type,session_id,ruleset_hash)
 VALUES ('COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-SOL','r',true,'BUY','DYNAMIC',94,'h');
""")
    reason, counts = judge()
    check('members_203_94_active_not_foreign', reason is None and counts == {'foreign_buys': 0, 'foreign_active': 0, 'foreign_open_positions': 0, 'foreign_cleanup': 0},
          {'reason': reason, 'counts': counts, 'breakdown': breakdown()})

    z = {'foreign_buys': 0, 'foreign_active': 0, 'foreign_open_positions': 0, 'foreign_cleanup': 0}
    ins = "INSERT INTO \"order\"(id,coin_pair,side,order_type,quantity,state,session_kind,session_id,fill_accounting_pending,created_at) VALUES "
    dele = "DELETE FROM \"order\" WHERE id>=9100;"
    boundary('live_session_id_null_new_buy', ins + "(9100,'KRW-ADA','BUY','MARKET',5000,'FILLED','LIVE',null,false,now());", dele,
             'FOREIGN_SPENDING', dict(z, foreign_buys=1))
    boundary('dynamic_session_id_null_active_buy', ins + "(9101,'KRW-ADA','BUY','MARKET',5000,'SUBMITTED','DYNAMIC',null,true,now());", dele,
             'FOREIGN_SPENDING', dict(z, foreign_buys=1, foreign_active=1))
    boundary('kind_null_new_buy', ins + "(9102,'KRW-ADA','BUY','MARKET',5000,'FILLED',null,null,false,now());", dele,
             'FOREIGN_SPENDING', dict(z, foreign_buys=1))
    boundary('kind_null_with_member_id_active', ins + "(9103,'KRW-ADA','SELL','MARKET',1,'SUBMITTED',null,94,true,'2026-11-01T00:00:00Z');", dele,
             'FOREIGN_ACTIVITY', dict(z, foreign_active=1))
    boundary('nonexistent_live_session_new_buy', ins + "(9104,'KRW-ADA','BUY','MARKET',5000,'FILLED','LIVE',88888,false,now());", dele,
             'FOREIGN_SPENDING', dict(z, foreign_buys=1))
    boundary('nonexistent_dynamic_session_active_sell', ins + "(9105,'KRW-ADA','SELL','MARKET',1,'PENDING','DYNAMIC',99999,true,'2026-11-01T00:00:00Z');", dele,
             'FOREIGN_ACTIVITY', dict(z, foreign_active=1))
    boundary('unknown_kind_text_active', ins + "(9106,'KRW-ADA','SELL','MARKET',1,'UNKNOWN','XYZ',203,true,'2026-11-01T00:00:00Z');", dele,
             'FOREIGN_ACTIVITY', dict(z, foreign_active=1))
    boundary('created_at_null_active_unknown_owner', ins + "(9107,'KRW-ADA','BUY','MARKET',5000,'SUBMITTED','LIVE',null,true,null);", dele,
             'FOREIGN_ACTIVITY', dict(z, foreign_active=1))
    boundary('confirmed_foreign_real_new_buy', ins + "(9108,'KRW-ADA','BUY','MARKET',5000,'FILLED','LIVE',216,false,now());", dele,
             'FOREIGN_SPENDING', dict(z, foreign_buys=1))
    boundary('dynamic_kind_on_paper_session_is_unknown', ins + "(9109,'KRW-ADA','BUY','MARKET',5000,'SUBMITTED','DYNAMIC',60,true,now());", dele,
             'FOREIGN_SPENDING', dict(z, foreign_buys=1, foreign_active=1))
    boundary('confirmed_paper_not_counted', ins + "(9110,'KRW-ADA','BUY','MARKET',5000,'SUBMITTED','DYN_PAPER',60,true,now()),"
             "(9111,'KRW-ADA','BUY','MARKET',5000,'SUBMITTED','LIVE',300,true,now());", dele, None, z)
    pins = "INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id,invested_krw) VALUES "
    pdel = "DELETE FROM position WHERE id>=9200;"
    boundary('unknown_owner_open_position_session_null', pins + "(9200,'KRW-ADA','BUY',1,1,1,'OPEN','LIVE',null,5000);", pdel,
             'FOREIGN_ACTIVITY', dict(z, foreign_open_positions=1))
    boundary('unknown_owner_closing_position_missing_session', pins + "(9201,'KRW-ADA','BUY',1,1,1,'CLOSING','DYNAMIC',99999,5000);", pdel,
             'FOREIGN_ACTIVITY', dict(z, foreign_open_positions=1))
    boundary('kind_null_open_position', pins + "(9202,'KRW-ADA','BUY',1,1,1,'OPEN',null,94,5000);", pdel,
             'FOREIGN_ACTIVITY', dict(z, foreign_open_positions=1))
    boundary('confirmed_paper_open_position_not_counted', pins + "(9203,'KRW-ADA','BUY',1,1,1,'OPEN','LIVE',300,5000),(9204,'KRW-ADA','BUY',1,1,1,'OPEN','DYN_PAPER',60,5000);",
             pdel, None, z)
    cins = "INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at) VALUES "
    cdel = "DELETE FROM position_cleanup WHERE done_at IS NULL;"
    boundary('unknown_owner_cleanup_pending_missing_session', cins + "(702,'DYNAMIC',99999,'X',now());", cdel,
             'FOREIGN_ACTIVITY', dict(z, foreign_cleanup=1))
    boundary('unknown_kind_cleanup_pending', cins + "(703,'XYZ',94,'X',now());", cdel,
             'FOREIGN_ACTIVITY', dict(z, foreign_cleanup=1))
    boundary('member_cleanup_pending_not_foreign', cins + "(901,'DYNAMIC',94,'X',now());", cdel, None, z)
    reason, counts = judge()
    check('after_teardown_back_to_zero', reason is None and counts == z, {'reason': reason, 'counts': counts})
finally:
    psql('DROP DATABASE IF EXISTS %s' % DB, db='postgres', write=True)
    check('scratch_db_dropped', not psql("SELECT 1 FROM pg_database WHERE datname='%s'" % DB, db='postgres').strip())
OUT.write_text(json.dumps({'pin': PIN, 'db': DB, 'monitor_source': str(SRC.name), 'passed': sum(r['pass'] for r in results), 'total': len(results), 'notes': notes,
                           'results': results}, ensure_ascii=False, indent=1, default=str) + '\n', encoding='utf-8', newline='\n')
print(sum(r['pass'] for r in results), '/', len(results))
for r in results:
    if not r['pass']:
        print('FAIL', r['case'], json.dumps(r['detail'], default=str)[:600])
