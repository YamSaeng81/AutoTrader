"""Read-only diagnostic and finite observer continuation. No trading controls."""
import base64, datetime, hashlib, json, pathlib, shlex, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent
SSH = ['C:/Windows/System32/OpenSSH/ssh.exe', '-F', 'C:/Users/SangJoon_Lee/.ssh/config', '-o',
       'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1', '-T', 'cat-prod']
JOB = 'dec-day-20261202-r1'

def remote(code, payload=None):
    p = subprocess.run(SSH + ['python3 -c ' + shlex.quote(code)],
                       input=None if payload is None else json.dumps(payload).encode(), capture_output=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    (ROOT / ('operation-' + stamp + '.json')).write_bytes(p.stdout)
    (ROOT / ('transport-' + stamp + '.json')).write_text(json.dumps({'rc': p.returncode, 'stderr_bytes': len(p.stderr),
        'stderr_sha256': hashlib.sha256(p.stderr).hexdigest()}))
    if p.returncode or p.stderr:
        raise SystemExit('READ_UNCONFIRMED_NO_RETRY')
    print(p.stdout.decode('utf-8'))

if sys.argv[1] == 'launch':
    src = (ROOT.parent / 'review-claude-overnight-20261202/morning-observe.py').read_text(encoding='utf-8')
    changes = {
        'END=dt.datetime(2026,12,2,1,30': 'END=dt.datetime(2026,12,2,23,0',
        'REPORT=dt.datetime(2026,12,2,1,14': 'REPORT=dt.datetime(2026,12,2,13,14',
        "tag='20261202-1000'": "tag='20261202-2200'",
    }
    for old, new in changes.items():
        assert src.count(old) == 1
        src = src.replace(old, new)
    source = src.encode('utf-8')
    (ROOT / 'day-observe.py').write_bytes(source)
    remote('''import base64,hashlib,json,os,pathlib,subprocess,sys,time
c=json.load(sys.stdin);r=pathlib.Path.home()/'work-batches'/c['job'];os.umask(0o077)
if r.exists():raise SystemExit('JOB_EXISTS')
old=pathlib.Path.home()/'work-batches/dec-morning-20261202-r1'
f=json.loads((old/'final.json').read_text());pid=json.loads((old/'launch.json').read_text())['pid'];p=pathlib.Path('/proc/%s/cmdline'%pid)
if f.get('status')!='OBSERVATIONS_FINISHED_REQUIRES_REVIEW' or (p.exists() and str(old).encode() in p.read_bytes()):raise SystemExit('OLD_JOB_NOT_FINISHED')
b=base64.b64decode(c['source'])
if hashlib.sha256(b).hexdigest()!=c['sha256']:raise SystemExit('HASH_MISMATCH')
r.mkdir(mode=0o700);(r/'observe.py').write_bytes(b);(r/'source.sha256').write_text(c['sha256']+'\\n')
with (r/'collector.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'observe.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps(dict(pid=p.pid,sha256=c['sha256'])))
time.sleep(2)
v=dict(job=str(r),pid=p.pid,alive=p.poll() is None,state=json.loads((r/'state.json').read_text()) if (r/'state.json').is_file() else None,first=json.loads((r/'sample-0001.json').read_text()) if (r/'sample-0001.json').is_file() else None)
print(json.dumps(v))
if not v['alive'] or not v['state'] or not v['first']:raise SystemExit('LAUNCH_UNCONFIRMED')
''', {'job': JOB, 'source': base64.b64encode(source).decode(), 'sha256': hashlib.sha256(source).hexdigest()})
elif sys.argv[1] == 'diagnose':
    remote('''import collections,datetime,json,pathlib,re,sys,subprocess
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/deleteguard-rollout-20261201-r1'))
import worker as w
p=subprocess.run(['docker','logs','--timestamps','--since','2026-12-01T13:00:00Z','--tail','50000','autotrader-backend-1'],capture_output=True,timeout=60)
if p.returncode:raise SystemExit('LOG_READ_FAILED')
raw=(p.stdout+b'\\n'+p.stderr).decode('utf-8','replace')
patterns={'ws_error':'Upbit WebSocket 오류','ws_connected':'WebSocket 연결 성공','rest_ticker_timeout':'REST ticker fallback 실패: request timed out','ws_reconnecting':'재연결','rest_ticker_success':'REST ticker fallback 성공'}
out={}
for key,pat in patterns.items():
 lines=[line for line in raw.splitlines() if pat in line]
 out[key]=dict(count=len(lines),first_timestamp=lines[0].split()[0] if lines else None,last_timestamp=lines[-1].split()[0] if lines else None)
ws=w.get('settings/websocket/status')
safe={k:ws.get(k) for k in ['available','connected','subscribedCoins','reconnectCount','lastPongMs','lastPongSecondsAgo']}
safe['ticker_exchange_timestamps']={k:{n:v.get(n) for n in ['receivedAt','receivedSecondsAgo']} for k,v in (ws.get('lastTickers') or {}).items()}
health=w.get('trading/health/exchange')
print(json.dumps(dict(at=w.now(),log_window_start='2026-12-01T13:00:00Z',tail_limit=50000,lines=len(raw.splitlines()),patterns=out,ws=safe,health={k:health.get(k) for k in ['status','lastCheckedAt']},note='receivedAt is exchange event time, not application receive time; no reconnect or external probe requested')))
''')
elif sys.argv[1] == 'status':
    remote('''import json,pathlib,sys
r=pathlib.Path.home()/'work-batches/dec-day-20261202-r1';sys.path.insert(0,str(r));import observe
v={'current':observe.snapshot()}
for n in ['launch.json','state.json','final.json','error.json','report-capture.json']:
 p=r/n;v[n]=json.loads(p.read_text()) if p.is_file() else None
pid=v['launch.json']['pid'];p=pathlib.Path('/proc/%s/cmdline'%pid)
v['process_matches']=p.exists() and str(r).encode() in p.read_bytes()
print(json.dumps(v))
''')
else:
    raise SystemExit('UNKNOWN_MODE')
