"""Read existing session settings for a fresh-session deployment path; GET only."""
import pathlib,runpy,json
R=pathlib.Path(__file__).resolve().parent;E=R.parent
c=runpy.run_path(str(E/'ui-adopt-rollout-20261202/control.py'),run_name='fresh_basis_transport')
c['call'].__globals__['ROOT']=R
code='''import hashlib,json,pathlib,sys
h=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((h/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(h));import ui_worker as w
s=w.get('dynamic-sessions/94')
keys=('id','status','tradingMode','strategyType','strategy','timeframe','initialCapital','initialCapitalKrw','capital','availableKrw','strategyParams','startedAt','scanIntervalMinutes','maxPositions','minOrderAmount','riskConfig','name','universeConfig')
print(json.dumps({'at':w.now(),'source':w.run(['git','rev-parse','HEAD']).decode().strip(),'backend':w.info('autotrader-backend-1'),'db':w.state(),'session':{k:s[k] for k in keys if k in s},'response_field_names':sorted(s),'lease':w.get('trading/supervision-lease')},default=str))
'''
raw=c['call'](code,label='fresh-session-basis')
with (R/'fresh-session-basis.json').open('xb') as f:f.write(raw)
print(raw.decode())
