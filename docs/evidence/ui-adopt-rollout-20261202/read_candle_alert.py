"""Read only the fixed CandleFreshnessGuard public-data diagnostic lines."""
import pathlib,sys
R=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(R));import control
remote='''import json,pathlib,subprocess,sys
r=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1';sys.path.insert(0,str(r));import ui_worker as w
f=json.loads((r/'final.json').read_text());p=subprocess.run(['docker','logs','--timestamps','--since',f['backend']['started'],'autotrader-backend-1'],capture_output=True,timeout=30)
if p.returncode:raise SystemExit('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode('utf-8','replace').splitlines()
selected=[s for s in lines if 'CandleFreshnessGuard - ' in s and 'KRW-BLEND' in s]
if any('Bearer' in s or 'token' in s.lower() for s in selected):raise SystemExit('SENSITIVE_TEXT_REJECTED')
print(json.dumps({'at':w.now(),'lines':selected,'db':w.state(),'health':w.get('trading/health/exchange')}))
'''
if __name__=='__main__':print(control.call(remote,label='candle-alert').decode())
