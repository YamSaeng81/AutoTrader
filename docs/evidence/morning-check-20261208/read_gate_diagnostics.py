"""Count gate timeouts and strategy-save failures without collecting SQL bodies."""
import pathlib,runpy,json
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='gate_diagnostic_transport')
c['call'].__globals__['ROOT']=R
code='''import collections,hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((h/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(h));import ui_worker as u
b=u.info('autotrader-backend-1');p=subprocess.run(['docker','logs','--timestamps','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=45)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode(errors='replace').splitlines()
gate=[];failures=[];scans=[]
for line in lines:
 if 'Evaluation attempt unconfirmed:' in line:
  reason=line.split('Evaluation attempt unconfirmed:',1)[1].strip()
  gate.append({'at':line.split()[0],'reason':reason if re.fullmatch('[A-Za-z_]+',reason) else 'DETAIL_WITHHELD'})
 if ('전략 로그 저장 실패' in line or ('DynamicTradingService' in line and ' ERROR ' in line)):
  failures.append({'at':line.split()[0],'kind':'STRATEGY_LOG_SAVE_FAILED' if '전략 로그 저장 실패' in line else 'DYNAMIC_ERROR','detail_sha256':hashlib.sha256(line.encode()).hexdigest()})
 if '[Dynamic] SCANNING 완료:' in line and '(id=95,' in line:scans.append(line)
sql="""SELECT json_build_object('claims_by_hour',(SELECT json_agg(x) FROM (SELECT date_trunc('hour',claimed_at) AS hour,count(*) AS count FROM evaluation_attempt WHERE engine='DYNAMIC' AND session_id=95 GROUP BY 1 ORDER BY 1) x),'logs_by_hour',(SELECT json_agg(x) FROM (SELECT date_trunc('hour',created_at) AS hour,count(*) AS count FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=95 GROUP BY 1 ORDER BY 1) x));"""
print(json.dumps({'at':u.now(),'gate_warnings':gate,'gate_warning_counts':dict(collections.Counter(x['reason'] for x in gate)),'save_or_engine_failures':failures,'scan_lines':scans,'hourly':json.loads(u.m.sql_query(sql))},ensure_ascii=False))
'''
raw=c['call'](code,label='gate-diagnostics')
(R/'gate-diagnostics.json').write_bytes(raw);v=json.loads(raw)
print(json.dumps({k:v[k] for k in ('at','gate_warning_counts','save_or_engine_failures','hourly')},ensure_ascii=False))
