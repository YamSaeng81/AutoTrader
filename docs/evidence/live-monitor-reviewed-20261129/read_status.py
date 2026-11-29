"""실행 중/완료 상태 읽기 초안(읽기 전용) — runner 단계·인계·사례별 최종·차단 표지·DB 누적 비용만 회수한다.

사용: python -I read_status.py live-dynamic-20261129-r1   → status-<UTC시각>.json (+transport). 인증값·원시 API 응답은 반출하지 않는다.
"""
import base64
import datetime
import hashlib
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).parent
name = sys.argv[1] if len(sys.argv) == 2 else ''
if not re.fullmatch(r'live-dynamic-20261129-r[0-9]{1,2}', name):
    raise SystemExit('BATCH_NAME_REQUIRED')
remote = r'''import json,pathlib,sys
r=pathlib.Path.home()/'work-batches'/%r
led=pathlib.Path.home()/'work-batches/cost-ledger-20261129'
sys.path.insert(0,str(r));import monitor as m,ledger as l
def load(p):return json.loads(p.read_text()) if p.is_file() else None
cases=[]
for d in sorted(r.glob('[0-9][0-9]-*')):
 o=d/'observer-output';st=load(o/'state.json') or {};snap=(st.get('snapshot') or {}).get('target') or {}
 f=load(o/'final.json')
 cases.append({'case':d.name,'start_sent':(d/'sent-start').exists(),'stop_sent':(o/'sent-stop').exists(),'emergency_sent':(o/'sent-emergency-stop').exists(),
  'watchdog_fired':(o/'watchdog-fired.json').exists(),'state_at':st.get('at'),'status':snap.get('status'),'buys':sum(1 for x in snap.get('orders') or [] if x.get('side')=='BUY'),
  'open_positions':snap.get('open_positions'),'active_orders':snap.get('active_orders'),'last_decisions':snap.get('decisions'),
  'final':f,'observer_error':load(o/'error.json')})
lv=json.loads(m.sql_query(l.LEDGER_SQL),parse_float=l.D);s=l.summarize(lv['rows'])
print(json.dumps({'phase':load(r/'phase.json'),'handoff':load(r/'handoff.json'),'results':load(r/'results.json'),'final':load(r/'final.json'),'error':load(r/'error.json'),
 'blocked':sorted(p.name for p in led.glob('BLOCKED-*')) if led.is_dir() else [],'owner':(led/'OWNER').read_text() if (led/'OWNER').is_file() else None,
 'ledger':{'confirmed_total':s['confirmed_total'],'worst_total':s['worst_total'],'unresolved':s['unresolved'],'foreign_buys':lv['foreign_buys'],'real_running':lv['real_running'],'db_now':lv['db_now']},
 'cases':cases,'raw_payload_exported':False},default=str))
''' % name
b = base64.b64encode(remote.encode()).decode()
p = subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe', '-F', r'C:\Users\SangJoon_Lee\.ssh\config', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                    '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1', '-T', 'cat-prod', "printf '%s' '" + b + "' | base64 -d | python3 -I -"], capture_output=True)
stamp = 'status-' + datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%f')
(ROOT / (stamp + '-transport.json')).write_text(json.dumps({'rc': p.returncode, 'stderr_bytes': len(p.stderr), 'stderr_sha256': hashlib.sha256(p.stderr).hexdigest()}) + '\n')
if p.returncode or p.stderr:
    raise SystemExit('READ_FAILED_NO_RETRY')
(ROOT / (stamp + '.json')).write_bytes(p.stdout)
print(json.dumps({k: v for k, v in json.loads(p.stdout).items() if k != 'cases'}))
