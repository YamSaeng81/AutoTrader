"""데이터 정리 준비 — 삭제 기능의 연결 관계를 격리 PG 에서 실제 SQL 로 확인한다(운영 접속 0).

- 새 임시 DB 에 고정 제품 44ab73de 마이그레이션 V1~V96(95개)을 적용하고 합성 행만 넣는다. 끝나면 DB 를 지운다.
- 초기화 SQL 은 고정 커밋의 DbResetService.java 에서 jdbc.update("...") 문자열을 그대로 뽑아 쓴다(재구성하지 않음).
- 누적 한도 조회는 TrialCostCap.java 의 회원 확인·매수 행 질의를 옮겨 쓴다(파라미터만 값으로 바꿈).
- soft-delete(LIVE/DYNAMIC 삭제)는 Java 코드가 하는 일(OPEN→CLOSED, status=DELETED)을 같은 UPDATE 로 재현한다.
- 각 경우는 BEGIN … ROLLBACK 안에서 실행해 서로 영향을 주지 않는다.

사용: python -I pg_delete_links.py <repo> <out.json>
"""
import json
import pathlib
import re
import subprocess
import sys

REPO, OUT = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
PIN = '44ab73de7b6458dfcb7a0e50816f31e020286074'
DB = 'data_cleanup_check_20261201'
C = 'crypto-auto-trader-db-1'
EPOCH = '2026-10-30T04:16:58Z'
results = []


def check(name, ok, detail=None):
    results.append({'case': name, 'pass': bool(ok), 'detail': detail})


def psql(sql, db=DB, allow_error=False):
    args = ['docker', 'exec', '-i', '-e', 'PGOPTIONS=-c client_min_messages=error', C, 'psql', '-X', '-qAt', '-F', '|',
            '-v', 'ON_ERROR_STOP=1', '-U', 'trader', '-d', db]
    p = subprocess.run(args, input=sql.encode(), capture_output=True)
    err = p.stderr.decode('utf-8', 'replace').strip()
    if (p.returncode or err) and not allow_error:
        raise RuntimeError('PSQL rc=%s %s' % (p.returncode, err[:500]))
    return p.stdout.decode('utf-8').strip(), err


def q(sql):
    return psql(sql)[0]


def show(path):
    return subprocess.run(['git', 'show', '%s:%s' % (PIN, path)], cwd=REPO, capture_output=True, check=True).stdout.decode('utf-8')


def java_updates(src, method):
    """메서드 본문 안의 jdbc.update("...") 문자열을 순서대로 뽑는다(자바 이스케이프 \\" 만 풀면 된다)."""
    body = src.split('public Map<String, Integer> %s()' % method, 1)[1].split('\n    }\n', 1)[0]
    return [s.replace('\\"', '"') for s in re.findall(r'jdbc\.update\("((?:[^"\\]|\\.)*)"\)', body)]


SVC = 'web-api/src/main/java/com/cryptoautotrader/api/service/'
reset_src = show(SVC + 'DbResetService.java')
LIVE_RESET = java_updates(reset_src, 'resetLiveTrading')
PAPER_RESET = java_updates(reset_src, 'resetPaperTrading')
cap_src = show(SVC + 'TrialCostCap.java')
# 고정 원문에 아래 질의 조각이 그대로 있는지 확인한 뒤 같은 문장을 쓴다.
CAP_BUY_FROM = ('FROM \\"order\\" WHERE upper(side) = \'BUY\' AND ((session_kind = \'LIVE\' AND session_id IN (:live)) "\n'
                '                                + "OR (session_kind = \'DYNAMIC\' AND session_id IN (:dyn))) ORDER BY id')
CAP_MEMBER_LIVE = 'SELECT id, session_type, created_at FROM live_trading_session WHERE id IN (:ids)'
CAP_MEMBER_DYN = 'SELECT id, trading_mode, created_at FROM dynamic_session WHERE id IN (:ids)'
check('source_sql_found', len(LIVE_RESET) == 8 and len(PAPER_RESET) == 5 and CAP_BUY_FROM in cap_src
      and CAP_MEMBER_LIVE in cap_src and CAP_MEMBER_DYN in cap_src, {'live_reset': LIVE_RESET, 'paper_reset': PAPER_RESET})
CAP_BUY = ("SELECT string_agg(session_kind||'#'||session_id||':'||id, ',' ORDER BY id) FROM \"order\" WHERE upper(side) = 'BUY' AND "
           "((session_kind = 'LIVE' AND session_id IN (203,215)) OR (session_kind = 'DYNAMIC' AND session_id IN (94)))")


def cap_state():
    """회원 확인(없음/REAL 아님/기준 시각 전) + 한도 매수 행 — TrialCostCap 과 같은 질의·판정."""
    live = q(CAP_MEMBER_LIVE.replace(':ids', '203,215').replace('SELECT id, session_type, created_at',
             "SELECT string_agg(id||':'||session_type||':'||(created_at >= '%s'), ',' ORDER BY id)" % EPOCH))
    dyn = q(CAP_MEMBER_DYN.replace(':ids', '94').replace('SELECT id, trading_mode, created_at',
            "SELECT string_agg(id||':'||trading_mode||':'||(created_at >= '%s'), ',' ORDER BY id)" % EPOCH))
    return {'live_members': live, 'dyn_members': dyn, 'cap_buy_rows': q(CAP_BUY)}


def in_tx(sql_list, probe):
    """BEGIN; 실행; 탐침 질의; ROLLBACK. 실패하면 오류 원문을 돌려준다."""
    body = 'BEGIN;\n' + ';\n'.join(sql_list) + ';\n' + probe + ';\nROLLBACK;\n'
    out, err = psql(body, allow_error=True)
    return out, err


# 이 스크립트 전용 임시 DB 이름만 다룬다. 이전 실행이 남긴 같은 이름이 있으면 지우고 새로 만든다.
if psql("SELECT 1 FROM pg_database WHERE datname='%s'" % DB, db='postgres')[0]:
    psql('DROP DATABASE %s' % DB, db='postgres')
psql('CREATE DATABASE %s' % DB, db='postgres')
if True:
    names = subprocess.run(['git', 'ls-tree', '-r', '--name-only', PIN], cwd=REPO, capture_output=True, check=True).stdout.decode().split()
    mig = sorted([n for n in names if '/db/migration/V' in n and n.endswith('.sql')],
                 key=lambda n: int(n.rsplit('/V', 1)[1].split('__', 1)[0]))
    for n in mig:
        psql(show(n))
    check('migrations_applied', len(mig) == 95 and mig[-1].endswith('V96__paper_aligned_runtime_state.sql'), len(mig))
try:
    fks = q("""SELECT string_agg(conrelid::regclass||'->'||confrelid::regclass, ', ' ORDER BY 1) FROM pg_constraint
               WHERE contype='f' AND connamespace::regnamespace::text IN ('public','paper_trading')""")
    check('fk_graph', all(x in fks for x in ['"order"->"position"', 'position_cleanup->"position"', 'trade_log->"order"',
                                              'paper_trading."order"->paper_trading.virtual_balance',
                                              'paper_trading."position"->paper_trading.virtual_balance']), fks)
    psql("""
INSERT INTO live_trading_session(id,strategy_type,coin_pair,timeframe,initial_capital,available_krw,total_asset_krw,status,session_type,created_at)
 VALUES (203,'DAILY_SMA20','KRW-BTC','H1',20200,250,20200,'RUNNING','REAL','2026-12-01T00:40:00Z'),
        (215,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','KRW-BTC','H1',10000,10000,10000,'STOPPED','REAL','2026-11-20T00:00:00Z'),
        (214,'X','KRW-ETH','H1',10000,4500,10000,'STOPPED','REAL','2026-11-19T00:00:00Z'),
        (199,'X','KRW-BTC','H1',10000,10000,10000,'STOPPED','PAPER','2026-11-01T00:00:00Z');
INSERT INTO dynamic_session(id,strategy_type,timeframe,initial_capital,available_krw,total_asset_krw,status,trading_mode,created_at)
 VALUES (94,'COMPOSITE_MOMENTUM_ICHIMOKU_V2','H1',10000,10000,10000,'RUNNING','REAL','2026-11-29T10:00:00Z'),
        (93,'X','H1',10000,10000,10000,'STOPPED','REAL','2026-11-28T00:00:00Z');
INSERT INTO position(id,coin_pair,side,entry_price,avg_price,size,status,session_kind,session_id)
 VALUES (1,'KRW-BTC','BUY',1,1,0.00015,'OPEN','LIVE',203),
        (2,'KRW-BTC','BUY',1,1,0.0001,'CLOSED','LIVE',215),
        (3,'KRW-ETH','BUY',1,1,0.002,'OPEN','LIVE',214),
        (4,'KRW-SOL','BUY',1,1,0.02,'CLOSED','DYNAMIC',94);
INSERT INTO "order"(id,coin_pair,side,order_type,quantity,state,session_kind,session_id,position_id,applied_executed_funds,applied_paid_fee,created_at)
 VALUES (11,'KRW-BTC','BUY','MARKET',20000,'FILLED','LIVE',203,1,19900,9.95,now()),
        (12,'KRW-BTC','BUY','MARKET',5500,'FILLED','LIVE',215,2,5490,2.745,'2026-11-21T00:00:00Z'),
        (13,'KRW-BTC','SELL','MARKET',0.0001,'FILLED','LIVE',215,2,5480,2.74,'2026-11-21T06:00:00Z'),
        (14,'KRW-ETH','BUY','MARKET',5500,'FILLED','LIVE',214,3,5500,2.75,'2026-11-19T06:00:00Z'),
        (15,'KRW-SOL','BUY','MARKET',5500,'FILLED','DYNAMIC',94,4,5492,2.746,'2026-11-29T11:00:00Z');
INSERT INTO trade_log(order_id,event_type) VALUES (11,'FILL'),(12,'FILL');
INSERT INTO strategy_log(strategy_name,coin_pair,reason,was_executed,session_type,session_id) VALUES ('X','KRW-BTC','r',true,'LIVE',203);
INSERT INTO paper_trading.virtual_balance(id,total_krw,available_krw,status)
 VALUES (518,10000,10000,'STOPPED'),(522,10000,10000,'STOPPED'),(550,10000,10000,'STOPPED'),(587,10000,10000,'STOPPED'),(600,10000,10000,'RUNNING');
INSERT INTO paper_trading.position(id,coin_pair,side,entry_price,avg_price,size,session_id,status)
 VALUES (5001,'KRW-BTC','BUY',1,1,0.001,522,'CLOSED'),(5002,'KRW-BTC','BUY',1,1,0.001,587,'CLOSED');
INSERT INTO paper_trading."order"(coin_pair,side,order_type,quantity,session_id,position_id)
 VALUES ('KRW-BTC','BUY','MARKET',5000,522,5001),('KRW-BTC','BUY','MARKET',5000,587,5002);
""")
    base = cap_state()
    VB_SQL = "SELECT string_agg(id::text, ',' ORDER BY id) FROM paper_trading.virtual_balance"
    vb_base = q(VB_SQL)  # 마이그레이션 기본 행(id 1) + 합성 518·522·550·587·600
    check('paper_seed', vb_base == '1,518,522,550,587,600', vb_base)
    check('cap_baseline', base == {'live_members': '203:REAL:true,215:REAL:true', 'dyn_members': '94:REAL:true',
                                   'cap_buy_rows': 'LIVE#203:11,LIVE#215:12,DYNAMIC#94:15'}, base)

    # ① LIVE soft-delete(215, STOPPED·잔여 없음) — 행·링크 보존, 한도 질의 불변
    out, err = in_tx(["UPDATE position SET status='CLOSED', closed_at=now() WHERE session_kind='LIVE' AND session_id=215 AND status='OPEN'",
                      "UPDATE live_trading_session SET status='DELETED', stopped_at=coalesce(stopped_at, now()) WHERE id=215"],
                     "SELECT (SELECT count(*) FROM \"order\" WHERE session_kind='LIVE' AND session_id=215)||'|'||(" + CAP_BUY + ")")
    check('soft_delete_live_member_keeps_cap_rows', not err and out == '2|LIVE#203:11,LIVE#215:12,DYNAMIC#94:15', out or err)
    # 회원 확인은 status 를 보지 않는다 → DELETED 여도 회원 유효
    out, err = in_tx(["UPDATE live_trading_session SET status='DELETED' WHERE id=215"],
                     CAP_MEMBER_LIVE.replace(':ids', '215').replace('SELECT id, session_type, created_at', "SELECT id||':'||session_type||':'||status"))
    check('soft_deleted_member_still_valid_for_cap', out == '215:REAL:DELETED', out or err)

    # ② LIVE soft-delete(214, 잔여 OPEN) — 매도 주문 없이 장부만 CLOSED(거래소 보유와 어긋남)
    out, err = in_tx(["UPDATE position SET status='CLOSED', closed_at=now() WHERE session_kind='LIVE' AND session_id=214 AND status='OPEN'",
                      "UPDATE live_trading_session SET status='DELETED', stopped_at=coalesce(stopped_at, now()) WHERE id=214"],
                     "SELECT (SELECT status FROM position WHERE id=3)||'|'||(SELECT count(*) FROM \"order\" WHERE session_kind='LIVE' AND session_id=214 AND upper(side)='SELL')")
    check('soft_delete_closes_open_position_without_sell', out == 'CLOSED|0', out or err)

    # ③ 실전매매 초기화(LIVE_TRADING) 실제 SQL — 정리 대기 행이 LIVE 포지션을 가리키면 FK 로 전체 실패
    psql("INSERT INTO position_cleanup(position_id,session_kind,session_id,reason,pending_at) VALUES (3,'LIVE',214,'r',now())")
    out, err = in_tx(LIVE_RESET, 'SELECT 1')
    check('live_reset_blocked_by_position_cleanup_fk', 'position_cleanup' in err and 'violates foreign key' in err, err[:300])
    psql("DELETE FROM position_cleanup WHERE position_id=3")
    # 정리 대기가 없으면 통과 — 운용 중 203·한도 회원 215 세션과 회원 주문이 모두 지워지고 한도 회원 확인이 '없음'이 된다
    probe = ("SELECT (SELECT count(*) FROM live_trading_session)||'|'||coalesce((" + CAP_BUY + "),'-')||'|'||"
             "(SELECT count(*) FROM \"order\" WHERE session_kind='DYNAMIC')||'|'||(SELECT count(*) FROM dynamic_session)||'|'||"
             "(SELECT count(*) FROM strategy_log)")
    out, err = in_tx(LIVE_RESET, probe)
    check('live_reset_deletes_running_203_and_cap_member_rows', not err and out == '0|DYNAMIC#94:15|1|2|0', out or err)
    # 같은 초기화가 PAPER 세션 199(LIVE 표의 PAPER 행)까지 지운다
    check('live_reset_targets_all_live_sessions_any_status', 'DELETE FROM live_trading_session' in LIVE_RESET, LIVE_RESET[-1])

    # ④ 모의투자 초기화(PAPER_TRADING) 실제 SQL — 522~587 포함 전부 삭제
    # 고정 스키마에는 paper_trading.trade_log·strategy_log 가 없다 → 첫 문장에서 전체가 실패한다(현재는 아무것도 지우지 못함).
    out, err = in_tx(PAPER_RESET, "SELECT count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587")
    check('paper_reset_fails_on_missing_table_now', 'paper_trading.trade_log' in err and 'does not exist' in err, err[:200])
    # 없는 표 문장을 빼면(누가 고치면) 나머지 문장이 522~587 을 포함해 모의 기록 전부를 지운다
    exist = [s for s in PAPER_RESET if 'trade_log' not in s and 'strategy_log' not in s]
    out, err = in_tx(exist, "SELECT count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587")
    check('paper_reset_if_repaired_deletes_522_587', not err and out == '0' and len(exist) == 3, out or err)
    # ⑤ 모의 단건/다건 삭제 — PaperTradingService.deleteSession 의 JPQL 과 같은 순서(주문→포지션→세션). 범위 보호 없음
    out, err = in_tx(["DELETE FROM paper_trading.\"order\" WHERE session_id=522", "DELETE FROM paper_trading.position WHERE session_id=522",
                      "DELETE FROM paper_trading.virtual_balance WHERE id=522"],
                     "SELECT count(*) FROM paper_trading.virtual_balance WHERE id=522")
    check('paper_single_delete_has_no_range_guard', not err and out == '0', out or err)
    # 기준 상태가 그대로인지(모든 경우 ROLLBACK)
    vb = q(VB_SQL)
    check('all_cases_rolled_back', cap_state() == base and vb == vb_base, [cap_state(), vb])
finally:
    psql('DROP DATABASE IF EXISTS %s' % DB, db='postgres')
    check('scratch_db_dropped', not psql("SELECT 1 FROM pg_database WHERE datname='%s'" % DB, db='postgres')[0])
OUT.write_text(json.dumps({'pin': PIN, 'db': DB, 'passed': sum(r['pass'] for r in results), 'total': len(results), 'results': results},
                          ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
print(sum(r['pass'] for r in results), '/', len(results))
for r in results:
    if not r['pass']:
        print('FAIL', r['case'], r['detail'])
