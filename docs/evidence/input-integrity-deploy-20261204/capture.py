"""Read selected non-secret transition evidence and classified startup logs."""
import base64,hashlib,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=ROOT
remote=r'''import base64,collections,hashlib,json,pathlib,re,subprocess
h=pathlib.Path.home()/'work-batches';new=h/'pair94-cont-20261204-r1';old=h/'pair94-cont-20261203-r1';block=h/'pair94-continuous-blocks'
targets={'new-record.json':new/'transition-record.json','new-run-config.json':new/'run-config.json',
'old-hold.json':old/'01-DYNAMIC-94/observer-output/hold.json','old-error.json':old/'01-DYNAMIC-94/observer-output/error.json',
'new-block.json':block/'BLOCKED-DYNAMIC-94-20261204T051639314069Z.json'}
files={}
for n,p in targets.items():
 if p.is_symlink() or not p.is_file():raise RuntimeError('EVIDENCE_PATH_REJECTED')
 b=p.read_bytes();files[n]={'sha256':hashlib.sha256(b).hexdigest(),'base64':base64.b64encode(b).decode()}
p=subprocess.run(['docker','logs','--timestamps','--since','2026-12-04T05:16:51.421692006Z','autotrader-backend-1'],capture_output=True,timeout=30)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
raw=p.stdout+bytes([10])+p.stderr
if len(raw)>16*1024*1024:raise RuntimeError('LOG_WINDOW_TOO_LARGE')
counts=collections.Counter();markets=set()
for s in raw.decode('utf-8','replace').splitlines():
 if ' ERROR ' in s:counts['CANDLE_GUARD' if 'CandleFreshnessGuard' in s else 'OTHER_REQUIRES_REVIEW']+=1
 if '404' in s:
  counts['LINES_WITH_404']+=1;markets.update(re.findall(r'KRW-[A-Z0-9]+',s))
 if 'SCANNING' in s and ('입력' in s or '캔들부족' in s):counts['SCANNING_DIAGNOSTIC_LINES']+=1
print(json.dumps({'files':files,'startup_log':{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'counts':dict(counts),'markets_404':sorted(markets),'raw_exported':False}}))
'''
if __name__=='__main__':
 v=json.loads(control.call(remote,label='capture'))
 out=ROOT/'actual-files';out.mkdir()
 for n,item in v['files'].items():
  b=base64.b64decode(item.pop('base64'));assert hashlib.sha256(b).hexdigest()==item['sha256']
  (out/n).write_bytes(b)
 (ROOT/'capture-index.json').write_text(json.dumps(v,indent=2)+'\n')
 print(json.dumps(v))
