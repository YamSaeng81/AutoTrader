"""HISTORY_SQL 수정본 1묶음 — 고정 V96(46e78907 V1~V96) 격리 로컬 PG. 운영 DB·SSH 0.

사용: python -I run_history_sql_h1.py <마이그레이션 폴더> <해시 목록> <수정 전 cont_runner.py> <수정 cont_runner.py> <출력 json>
- 컨테이너는 --network none 일회용이며 끝나면 삭제한다.
- 마이그레이션은 46e78907 에서 꺼낸 V1~V96 을 기존 해시 목록과 대조한 뒤 버전 순으로 적용한다.
- 두 cont_runner 에서 HISTORY_SQL 을 바이트 그대로 꺼낸다(재작성 없음). 각 경우는 BEGIN … ROLLBACK.
- 판정식은 cont_runner.check_start_history 의 DB 유래 3항목을 그대로 옮겼다(파일 조건 final·pid·lock 은 범위 밖).
"""
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import time

CONTAINER = 'claude-histsql-h1-20261202'
IMAGE = 'timescale/timescaledb:latest-pg15'
MIG = pathlib.Path(sys.argv[1])
SUMS = pathlib.Path(sys.argv[2])
OLD = pathlib.Path(sys.argv[3])
NEW = pathlib.Path(sys.argv[4])
OUT = pathlib.Path(sys.argv[5])


def sql_of(p):
    return re.search(r'HISTORY_SQL = r"""(.*?)"""', p.read_bytes().decode('utf-8'), re.S).group(1)


def run(cmd, inp=None, timeout=120):
    p = subprocess.run(cmd, input=inp.encode() if inp is not None else None, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout.decode(errors='replace'), p.stderr.decode(errors='replace')


def psql(text, db='autotrader'):
    return run(['docker', 'exec', '-i', CONTAINER, 'psql', '-U', 'postgres', '-d', db, '-At', '-v', 'ON_ERROR_STOP=1'], text)


DYN = ("INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode,started_at)"
       " VALUES (94,'X','H1',10000,10000,10000,'STOPPED','REAL','2026-12-01T01:33:04Z');")
LIVES = ("INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type)"
         " VALUES (203,'X','KRW-BTC','D1',20000,20000,20000,'RUNNING','REAL'),(215,'X','KRW-BTC','D1',20000,20000,20000,'STOPPED','REAL');")
BASE = DYN + LIVES
ORD = ('INSERT INTO "order"(coin_pair,side,order_type,quantity,state,session_id,session_kind,fill_accounting_pending)'
       " VALUES ('KRW-SOL','BUY','MARKET',1,{state},94,'DYNAMIC',{fap});")
POS = ("INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_id,session_kind)"
       " VALUES ({pid},'KRW-SOL','LONG',1,1,{size},{status},94,'DYNAMIC');")
CLN = ("INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at,done_at)"
       " VALUES ({pid},'DYNAMIC',94,'STOP',now(),{done});")
RELAX_ORDER_STATE = 'ALTER TABLE "order" ALTER COLUMN state DROP NOT NULL;'

# expect: 새 SQL 기준 시작 DB 부분 통과 여부
CASES = {
    'normal_empty_session': (BASE, True),
    'normal_closed_positive_size': (BASE + ORD.format(state="'FILLED'", fap='false') + POS.format(pid=9101, size='0.5', status="'CLOSED'")
                                    + CLN.format(pid=9101, done='now()'), True),
    'terminal_cancelled_failed_orders': (BASE + ORD.format(state="'CANCELLED'", fap='false') + ORD.format(state="'FAILED'", fap='false'), True),
    'null_position_status': (BASE + POS.format(pid=9102, size='1', status='NULL'), False),
    'unlisted_position_status': (BASE + POS.format(pid=9103, size='1', status="'OPENING'"), False),
    'unlisted_order_state_partially': (BASE + ORD.format(state="'PARTIALLY_FILLED'", fap='false'), False),
    'unlisted_order_state_lowercase': (BASE + ORD.format(state="'filled'", fap='false'), False),
    'null_order_state_v96_insert': (BASE + ORD.format(state='NULL', fap='false'), 'INSERT_REJECTED'),
    'null_order_state_schema_relaxed': (RELAX_ORDER_STATE + BASE + ORD.format(state='NULL', fap='false'), False),
    'kept_listed_active_submitted': (BASE + ORD.format(state="'SUBMITTED'", fap='false'), False),
    'kept_fill_pending_on_filled': (BASE + ORD.format(state="'FILLED'", fap='true'), False),
    'kept_cleanup_pending_on_closed': (BASE + POS.format(pid=9104, size='1', status="'CLOSED'") + CLN.format(pid=9104, done='NULL'), False),
}


def db_checks(db):
    d94 = db.get('dyn94') or {}
    return {
        'dyn94_stopped_real_settled': d94.get('status') == 'STOPPED' and d94.get('mode') == 'REAL' and d94.get('started_epoch') is not None
                                      and all(d94.get(k) == 0 for k in ('active', 'fill_pending', 'open_positions', 'cleanup_pending')),
        'live215_not_running': (db.get('live215') or {}).get('status') not in ('RUNNING', 'PAUSED'),
        'live203_real': (db.get('live203') or {}).get('mode') == 'REAL',
    }


def one(fixture, sql):
    rc, out, err = psql('BEGIN;\n' + fixture + '\n' + sql + '\nROLLBACK;\n')
    rows = [ln for ln in out.splitlines() if ln.startswith('{')]
    if rc or len(rows) != 1:
        return {'rc': rc, 'result': 'INSERT_REJECTED' if rc and 'null value in column "state"' in err else 'ERROR', 'stderr': err.strip()}
    db = json.loads(rows[0])
    checks = db_checks(db)
    return {'rc': rc, 'dyn94': db.get('dyn94'), 'checks': checks, 'result': all(checks.values()), 'stderr': err.strip()}


def main():
    want = {}
    for ln in SUMS.read_text().splitlines():
        h, name = ln.split(' *', 1)
        want[name] = h
    files = sorted(MIG.glob('V*__*.sql'), key=lambda p: int(p.name[1:].split('__')[0]))
    got = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    if got != want:
        raise SystemExit('MIGRATION_HASH_MISMATCH')
    img = run(['docker', 'image', 'inspect', IMAGE, '--format', '{{.Id}}'])[1].strip()
    run(['docker', 'rm', '-f', CONTAINER])
    rc, _, err = run(['docker', 'run', '-d', '--name', CONTAINER, '--network', 'none', '-e', 'POSTGRES_PASSWORD=x', IMAGE])
    if rc:
        raise SystemExit('RUN_FAILED ' + err)
    try:
        for _ in range(120):  # 이미지 초기화 뒤 재기동이 끝날 때까지(초기화 완료 로그 + 접속) 기다린다
            logs = run(['docker', 'logs', CONTAINER])
            if 'init process complete' in logs[1] + logs[2] and psql('SELECT 1;', db='postgres')[0] == 0:
                break
            time.sleep(1)
        psql('CREATE DATABASE autotrader;', db='postgres')
        psql('CREATE EXTENSION IF NOT EXISTS timescaledb;')
        applied = []
        for p in files:
            rc, _, err = psql(p.read_text(encoding='utf-8'))
            applied.append({'file': p.name, 'rc': rc})
            if rc:
                raise SystemExit('MIGRATION_FAILED %s %s' % (p.name, err))
        old_sql, new_sql = sql_of(OLD), sql_of(NEW)
        cases = {}
        for name, (fx, expect) in CASES.items():
            o, n = one(fx, old_sql), one(fx, new_sql)
            cases[name] = {'expect_new': expect, 'old_sql': o, 'new_sql': n, 'new_matches_expect': n['result'] == expect}
        _, after, _ = psql('SELECT count(*) FROM dynamic_session; SELECT count(*) FROM "order"; SELECT count(*) FROM position;'
                           ' SELECT is_nullable FROM information_schema.columns WHERE table_name=\'order\' AND column_name=\'state\';')
    finally:
        rm = run(['docker', 'rm', '-f', CONTAINER])
    doc = {'image': IMAGE, 'image_id': img, 'container': CONTAINER, 'network': 'none', 'schema': '46e78907 V1..V96 (%d files)' % len(files),
           'migrations_hash_match': True, 'migrations_applied_errors': sum(1 for a in applied if a['rc']),
           'old_source': OLD.as_posix(), 'old_source_sha256': hashlib.sha256(OLD.read_bytes()).hexdigest(),
           'old_sql_sha256': hashlib.sha256(old_sql.encode()).hexdigest(),
           'new_source': NEW.as_posix(), 'new_source_sha256': hashlib.sha256(NEW.read_bytes()).hexdigest(),
           'new_sql_sha256': hashlib.sha256(new_sql.encode()).hexdigest(),
           'cases': cases, 'after_rollback_counts_and_state_nullable': after.split(), 'container_removed_rc': rm[0]}
    OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({k: {'old': v['old_sql']['result'], 'new': v['new_sql']['result'], 'ok': v['new_matches_expect']}
                      for k, v in cases.items()}, ensure_ascii=False, indent=0))
    print('all_new_match', all(v['new_matches_expect'] for v in cases.values()), 'removed_rc', rm[0])


main()
