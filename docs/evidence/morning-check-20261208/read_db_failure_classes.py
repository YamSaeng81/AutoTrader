"""Classify SQL failure markers and application stack frames, without SQL bodies."""
import pathlib,runpy,json
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='db_failure_transport')
c['call'].__globals__['ROOT']=R
code='''import collections,hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((h/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(h));import ui_worker as u
b=u.info('autotrader-backend-1');p=subprocess.run(['docker','logs','--timestamps','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=45)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode(errors='replace').splitlines();markers=collections.Counter();examples={};ticks=[];frames=collections.Counter()
for i,line in enumerate(lines):
 if 'DynamicTradingService - ' in line and '세션 tick 오류 (id=95)' in line:ticks.append(line.split()[0])
 if 'SqlExceptionHelper' in line or '저장 실패' in line:
  states=re.findall(r'SQLState: ([0-9A-Z]{5})',line);constraints=re.findall(r'constraint "([A-Za-z0-9_]+)"',line)
  kind='SQL_EXCEPTION'
  for token in ('duplicate key','null value','numeric field overflow','deadlock','could not serialize','optimistic','저장 실패'):
   if token.lower() in line.lower():kind=token;break
  key=(kind,','.join(states),','.join(constraints));markers[key]+=1
  examples.setdefault(key,{'at':line.split()[0],'kind':kind,'states':states,'constraints':constraints})
  for following in lines[i+1:i+60]:
   m=re.search(r'at (com\\.cryptoautotrader\\.[A-Za-z0-9_.$]+)\\(([^)]*)\\)',following)
   if m:frames[m.group(1)+'('+m.group(2)+')']+=1
print(json.dumps({'at':u.now(),'tick_error_count':len(ticks),'first_tick_error':ticks[0] if ticks else None,'last_tick_error':ticks[-1] if ticks else None,'db_marker_groups':[dict(examples[k],count=n) for k,n in markers.items()],'application_frames':[{'frame':k,'count':v} for k,v in frames.most_common(14)]},ensure_ascii=False))
'''
raw=c['call'](code,label='db-failure-classes');(R/'db-failure-classes.json').write_bytes(raw);print(raw.decode())
