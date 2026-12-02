"""Start finite server-only read observer, then retire previous observer by verified PID/source."""
import ast,base64,hashlib,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT));import control
src=(ROOT.parent/'review-runner-lease-20261202/postdeploy-observe.py').read_text(encoding='utf-8')
changes={"/'work-batches/supervised-rollout-20261202-r1'":"/'work-batches/ui-adopt-rollout-20261202-r1'",
         'import rollout_worker as w':'import ui_worker as w',
         'END=dt.datetime(2026,12,2,23,0':'END=dt.datetime(2026,12,2,23,40'}
for a,b in changes.items():assert src.count(a)==1,a;src=src.replace(a,b)
needle="    lease=w.get('trading/supervision-lease')"
assert src.count(needle)==1
src=src.replace(needle,"""    p=subprocess.run(['docker','logs','--since',be['started'],'--tail','20000','autotrader-backend-1'],capture_output=True,timeout=30)
    if p.returncode:raise RuntimeError('INPUT_GUARD_LOG_READ_FAILED')
    loglines=(p.stdout+p.stderr).decode('utf-8','replace').splitlines()
    events=[s for s in loglines if 'CandleFreshnessGuard - ' in s and 'KRW-BLEND:H1' in s]
    input_guard={'market':'KRW-BLEND','timeframe':'H1','status':'UNKNOWN','log_tail_limit':20000,'tail_may_be_truncated':len(loglines)>=20000}
    if events and len(loglines)<20000:
        input_guard['status']='RECOVERED' if '판정 재개' in events[-1] else 'OPEN' if '판정 불가' in events[-1] else 'UNKNOWN'
    if input_guard['status']!='RECOVERED':alerts.append('BLEND_H1_INPUT_GUARD_'+input_guard['status'])
    lease=w.get('trading/supervision-lease')""")
needle="alerts=alerts,live203_trading_is_expected=True)"
assert src.count(needle)==1
src=src.replace(needle,"alerts=alerts,input_guard=input_guard,live203_trading_is_expected=True)")
ast.parse(src);source=src.encode('utf-8')
if __name__=='__main__':
    (ROOT/'night-observe.py').write_bytes(source)
    raw=control.call('''import base64,hashlib,json,os,pathlib,signal,subprocess,sys,time
c=json.load(sys.stdin);os.umask(0o077);r=pathlib.Path.home()/'work-batches/dec-ui-adopt-observe-20261202-r1'
d=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if not json.loads((d/'acceptance.json').read_text())['status'].startswith('AUTHENTICATED_READ_ADMISSION_PASSED'):raise SystemExit('DEPLOYMENT_NOT_ACCEPTED')
b=base64.b64decode(c['source'])
if hashlib.sha256(b).hexdigest()!=c['sha256']:raise SystemExit('SOURCE_CHANGED')
r.mkdir(mode=0o700);(r/'observe.py').write_bytes(b);(r/'source.sha256').write_text(c['sha256']+'\\n')
with (r/'collector.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'observe.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps({'pid':p.pid,'sha256':c['sha256']}))
time.sleep(3)
first=json.loads((r/'sample-0001.json').read_text()) if (r/'sample-0001.json').is_file() else None
if p.poll() is not None or first is None:raise SystemExit('NEW_OBSERVER_LAUNCH_UNCONFIRMED')
old=pathlib.Path.home()/'work-batches/dec-supervised-observe-20261202-r1'
pid=json.loads((old/'launch.json').read_text())['pid'];cmd=pathlib.Path('/proc/%s/cmdline'%pid)
if (old/'source.sha256').read_text().strip()!='af2c3c121c29475a4b3aa371280b2d5662dab42d06edc77c8d96df05d710f653':raise SystemExit('OLD_OBSERVER_SOURCE_CHANGED')
alive=cmd.exists() and str(old/'observe.py').encode() in cmd.read_bytes()
if alive:os.kill(pid,signal.SIGTERM);time.sleep(0.3)
still=cmd.exists() and str(old/'observe.py').encode() in cmd.read_bytes()
rec={'reason':'PLANNED_PIN_CHANGE_OBSERVER_REPLACEMENT','pid':pid,'was_running':alive,'still_running':still,'last_state':json.loads((old/'state.json').read_text()),'historical_alerts_preserved':True}
(r/'predecessor-stop.json').write_text(json.dumps(rec))
print(json.dumps({'job':str(r),'pid':p.pid,'source_sha256':c['sha256'],'first':first,'predecessor':rec}))
if still:raise SystemExit('OLD_OBSERVER_NOT_STOPPED')
''',json.dumps({'source':base64.b64encode(source).decode(),'sha256':hashlib.sha256(source).hexdigest()}).encode(),'observer-launch')
    print(raw.decode())
