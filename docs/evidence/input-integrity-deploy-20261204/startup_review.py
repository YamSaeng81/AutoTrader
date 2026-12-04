"""Read logger names and fixed flags for startup ERROR lines; no raw messages."""
import json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=ROOT
remote=r'''import hashlib,json,re,subprocess
p=subprocess.run(['docker','logs','--timestamps','--since','2026-12-04T05:16:51.421692006Z','autotrader-backend-1'],capture_output=True,timeout=30)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
rows=[]
for s in (p.stdout+bytes([10])+p.stderr).decode('utf-8','replace').splitlines():
 if ' ERROR ' not in s:continue
 logger=re.findall(r'([A-Za-z_][A-Za-z0-9_.$]*)\s+-\s+',s)
 rows.append({'at':s.split()[0],'logger':logger[0] if logger else 'UNPARSED',
 'sha256':hashlib.sha256(s.encode()).hexdigest(),
 'flags':{k:k in s for k in ['404','CandleFreshnessGuard','SignalQualityService','UpbitCandleClient','Catchup','Timeout','UNKNOWN','SQL','계좌','수집 실패','판정 불가']},
 'markets':sorted(set(re.findall(r'KRW-[A-Z0-9]+',s)))})
print(json.dumps({'errors':rows,'raw_exported':False}))
'''
if __name__=='__main__':print(control.call(remote,label='startup-review').decode())
