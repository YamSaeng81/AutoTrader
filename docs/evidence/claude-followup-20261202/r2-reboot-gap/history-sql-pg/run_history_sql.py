"""cont_runner.HISTORY_SQL 1묶음 — 고정 V96(46e78907 V1~V96) 격리 로컬 PG. 운영 DB·SSH 0.

컨테이너: claude-histsql-20261202 (--network none, timescale/timescaledb:latest-pg15). 각 경우는 BEGIN … ROLLBACK 한 트랜잭션.
SQL 은 후보 cont_runner.py 에서 바이트 그대로 꺼낸다(재작성하지 않음). 판정식은 cont_runner.check_start_history 의
DB 유래 3항목(103~107행)을 그대로 옮겼다 — 파일 조건(final·pid·lock)은 이 시험 범위 밖.
사용: python -I run_history_sql.py <cont_runner.py 경로> <출력 json>
"""
import hashlib
import json
import pathlib
import re
import subprocess
import sys

CONTAINER = 'claude-histsql-20261202'
SRC = pathlib.Path(sys.argv[1])
OUT = pathlib.Path(sys.argv[2])
raw = SRC.read_bytes().decode('utf-8')
m = re.search(r'HISTORY_SQL = r"""(.*?)"""', raw, re.S)
SQL = m.group(1)

DYN = ("INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode,started_at)"
       " VALUES (94,'X','H1',10000,10000,10000,'{st}','REAL',{started});")
LIVE = ("INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type)"
        " VALUES ({id},'X','KRW-BTC','D1',20000,20000,20000,'{st}','REAL');")
ORD = ('INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_id,session_kind,fill_accounting_pending)'
       " VALUES ('KRW-SOL','BUY','MARKET',1,'{state}',94,'DYNAMIC',{fap});")
POS = ("INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_id,session_kind)"
       " VALUES ({pid},'KRW-SOL','LONG',1,1,1,{status},94,'DYNAMIC');")
CLN = ("INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at,done_at)"
       " VALUES ({pid},'DYNAMIC',94,'STOP',now(),{done});")

STOPPED = DYN.format(st='STOPPED', started="'2026-12-01T01:33:04Z'")
LIVES = LIVE.format(id=203, st='RUNNING') + LIVE.format(id=215, st='STOPPED')

CASES = {
    'clean_all_zero': STOPPED + LIVES + ORD.format(state='FILLED', fap='false') + POS.format(pid=9001, status="'CLOSED'")
                      + CLN.format(pid=9001, done='now()'),
    'residual_active_order': STOPPED + LIVES + ORD.format(state='SUBMITTED', fap='false'),
    'residual_unknown_order': STOPPED + LIVES + ORD.format(state='UNKNOWN', fap='false'),
    'residual_fill_pending': STOPPED + LIVES + ORD.format(state='FILLED', fap='true'),
    'residual_position_closing': STOPPED + LIVES + POS.format(pid=9002, status="'CLOSING'"),
    'residual_cleanup_open': STOPPED + LIVES + POS.format(pid=9003, status="'CLOSED'") + CLN.format(pid=9003, done='NULL'),
    'null_position_status': STOPPED + LIVES + POS.format(pid=9004, status='NULL'),
    'unlisted_order_state': STOPPED + LIVES + ORD.format(state='PARTIALLY_FILLED', fap='false'),
    'null_started_at': DYN.format(st='STOPPED', started='NULL') + LIVES,
    'target_missing_dyn94': LIVES,
    'target_missing_live215': STOPPED + LIVE.format(id=203, st='RUNNING'),
    'target_missing_live203': STOPPED + LIVE.format(id=215, st='STOPPED'),
    'live215_running': STOPPED + LIVE.format(id=203, st='RUNNING') + LIVE.format(id=215, st='RUNNING'),
}


def psql(text):
    p = subprocess.run(['docker', 'exec', '-i', CONTAINER, 'psql', '-U', 'postgres', '-d', 'autotrader', '-At', '-v', 'ON_ERROR_STOP=1'],
                       input=text.encode(), capture_output=True, timeout=60)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def db_checks(db):
    """cont_runner.check_start_history 103~107행의 DB 유래 판정(그대로)."""
    d94 = db.get('dyn94') or {}
    return {
        'dyn94_stopped_real_settled': d94.get('status') == 'STOPPED' and d94.get('mode') == 'REAL' and d94.get('started_epoch') is not None
                                      and all(d94.get(k) == 0 for k in ('active', 'fill_pending', 'open_positions', 'cleanup_pending')),
        'live215_not_running': (db.get('live215') or {}).get('status') not in ('RUNNING', 'PAUSED'),
        'live203_real': (db.get('live203') or {}).get('mode') == 'REAL',
    }


results = {}
for name, fixture in CASES.items():
    rc, out, err = psql('BEGIN;\n' + fixture + '\n' + SQL + '\nROLLBACK;\n')
    rows = [ln for ln in out.splitlines() if ln.startswith('{')]
    if rc or len(rows) != 1:
        results[name] = {'rc': rc, 'stdout': out, 'stderr': err}
        continue
    db = json.loads(rows[0])
    checks = db_checks(db)
    results[name] = {'db': db, 'checks': checks, 'start_db_part_pass': all(checks.values()), 'stderr': err}

rc, out, err = psql("SELECT count(*) FROM dynamic_session; SELECT count(*) FROM \"order\"; SELECT count(*) FROM position;")
doc = {'source': str(SRC).replace('\\', '/'), 'source_sha256': hashlib.sha256(SRC.read_bytes()).hexdigest(),
       'sql_sha256': hashlib.sha256(SQL.encode()).hexdigest(), 'container': CONTAINER, 'schema': '46e78907 V1..V96 (95 files)',
       'cases': results, 'tables_empty_after': out.split()}
OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding='utf-8')
print(json.dumps({k: v.get('start_db_part_pass', 'ERROR') for k, v in results.items()}, ensure_ascii=False))
