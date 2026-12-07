"""Read bounded, redacted DYNAMIC exception summaries, not SQL or request bodies."""
import pathlib,runpy,json
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='error_cause_transport')
c['call'].__globals__['ROOT']=R
code='''import collections,hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((h/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(h));import ui_worker as u
b=u.info('autotrader-backend-1');p=subprocess.run(['docker','logs','--timestamps','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=45)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode(errors='replace').splitlines();counts=collections.Counter();examples=[]
for i,line in enumerate(lines):
 if ' ERROR ' not in line or 'DynamicTradingService' not in line:continue
 msg=line.split(' - ',1)[-1]
 if re.search(r'password|authorization|bearer|api.?key|secret|jdbc:|INSERT INTO|SELECT .* FROM',msg,re.I):msg='SENSITIVE_OR_SQL_DETAIL_WITHHELD'
 msg=msg[:350];counts[msg]+=1
 frames=[]
 for s in lines[i+1:i+35]:
  if ('DynamicTradingService.' in s or 'Strategy.evaluate' in s or 'CompositeMomentum' in s or re.search(r'java\\.[a-zA-Z.]+Exception:',s)) and not re.search(r'password|authorization|bearer|secret|jdbc:',s,re.I):frames.append(s[:300])
 if not any(e['message']==msg for e in examples):examples.append({'first_at':line.split()[0],'message':msg,'application_frames':frames[:8]})
print(json.dumps({'at':u.now(),'error_count':sum(counts.values()),'groups':[{'message':k,'count':v} for k,v in counts.items()],'examples':examples[:12]},ensure_ascii=False))
'''
raw=c['call'](code,label='error-causes');(R/'error-causes.json').write_bytes(raw);print(raw.decode())
