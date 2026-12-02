"""Stage filled adoption registration after accepted deployment. Never launch runner or grant lease."""
import base64,hashlib,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT));import control
package=ROOT.parent/'review-adopt-r3-20261202/release-package'
names=['cont_runner.py','cont_monitor.py','pair_monitor.py','pair_ledger.py','safe_api.py','lease_api.py','lease_keeper.py','dyn_gate_check.py','gate-dynamic.sql','policy-manifest.json']
files={n:base64.b64encode((package/n).read_bytes()).decode() for n in names}
remote='''import base64,datetime,hashlib,json,os,pathlib,sys
from decimal import Decimal
c=json.load(sys.stdin);os.umask(0o077);home=pathlib.Path.home();d=home/'work-batches/ui-adopt-rollout-20261202-r1';sys.path.insert(0,str(d));import ui_worker as w
a=json.loads((d/'acceptance.json').read_text())
if not a['status'].startswith('AUTHENTICATED_READ_ADMISSION_PASSED'):raise SystemExit('DEPLOYMENT_NOT_ACCEPTED')
w.safe()
if w.info('autotrader-backend-1')!=a['backend'] or w.info('autotrader-frontend-1')!=a['frontend']:raise SystemExit('RUNTIME_CHANGED')
r=home/'work-batches/pair94-cont-20261202-r2';r.mkdir(mode=0o700)
for name,encoded in c['files'].items():
 if pathlib.Path(name).name!=name:raise SystemExit('PATH_REJECTED')
 with (r/name).open('xb') as f:f.write(base64.b64decode(encoded))
if hashlib.sha256((r/'policy-manifest.json').read_bytes()).hexdigest()!=w.PIN:raise SystemExit('MANIFEST_CHANGED')
sys.path.insert(0,str(r));import cont_runner as cr
raw=w.m.sql_query(cr.ADOPT_SQL);db=json.loads(raw,parse_float=Decimal);lease=w.get('trading/supervision-lease');w.lease_check(lease)
t=db['dyn94'];epoch=str(t['started_epoch'])
if t['status']!='RUNNING' or t['mode']!='REAL' or epoch!='1796182967.594155':raise SystemExit('USER_STARTED_EXECUTION_CHANGED')
observed=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat()
evidence={'at':observed,'db':db,'lease':lease,'deployment_source':w.NEW,'backend':a['backend'],'frontend':a['frontend']}
(r/cr.EVIDENCE_DIR).mkdir();ev=(json.dumps(evidence,default=str,sort_keys=True,indent=1)+'\\n').encode();(r/cr.EVIDENCE_DIR/'current.json').write_bytes(ev)
reg={'schema':cr.REGISTRATION_SCHEMA,'user_started':True,'user_statement':'User reported directly restarting DYNAMIC94 via UI on 2026-12-02; observed start 12:42:47.594155 KST',
 'session':{'kind':'DYNAMIC','id':94,'trading_mode':'REAL'},'started_at_kst':'2026-12-02T12:42:47.594155+09:00','started_epoch':epoch,
 'product_commit':w.NEW,'backend':{'image':a['backend']['image'],'started_at':a['backend']['started'],'restarts':0},
 'frontend':{'image':a['frontend']['image'],'started_at':a['frontend']['started'],'restarts':0},'product_boot_id':lease['productBootId'],'kernel_boot_id':a['kernel_boot_id'],
 'dyn94_order_ids':t['order_ids'],'observed_at_kst':observed,'evidence':[{'file':'current.json','sha256':hashlib.sha256(ev).hexdigest()}]}
regraw=(json.dumps(reg,sort_keys=True,indent=1)+'\\n').encode();(r/cr.REGISTRATION).write_bytes(regraw)
cfg={'batch_name':r.name,'mode':'adopt','predecessor':'pair94-cont-20261202-r1','interval_budget':'11027.50','live203_reserve':'20050','no_decision_grace_seconds':4200,
 'allow_emergency_escalation':True,'backend_image':a['backend']['image'],'backend_started_at':a['backend']['started'],'frontend_image':a['frontend']['image'],'frontend_started_at':a['frontend']['started'],
 'lease':{'holder':'pair94-cont','review_pin':w.PIN,'accepted_product_boot_id':lease['productBootId'],'accepted_kernel_boot_id':a['kernel_boot_id']},
 'adopt':{'registration_sha256':hashlib.sha256(regraw).hexdigest()}}
(r/'run-config.json').write_text(json.dumps(cfg,sort_keys=True,indent=1)+'\\n')
cr.validate_run_config(cfg);cr.check_manifest(r,cfg);cr.load_registration(r,cfg)
if not cr.cm.pins_ok(cfg):raise SystemExit('PINS_NOT_MATCHED')
ok,history=cr.check_adopt_history(r,cfg,reg,cr.BATCHES/cfg['predecessor'],cr.PREV_BLOCK_DIR,cr.BLOCK_DIR)
if not ok:
 (r/'staging-failed.json').write_text(json.dumps(history,default=str));raise SystemExit('ADOPT_READONLY_PREFLIGHT_FAILED')
checksums={n:hashlib.sha256((r/n).read_bytes()).hexdigest() for n in list(c['files'])+[cr.REGISTRATION,'run-config.json']}
record={'status':'STAGED_NOT_STARTED','job':str(r),'config':cfg,'registration':reg,'history':history,'sha256':checksums,'lease_grants':0,'trading_controls':0,
 'user_command':['python3','-I',str(r/cr.SOURCES[0])],'note':'User must directly execute runner to adopt; staging does not grant a lease.'}
(r/'staging.json').write_text(json.dumps(record,default=str,indent=1))
if any((r/n).exists() for n in ['run-once','pid.txt']):raise SystemExit('RUNNER_UNEXPECTEDLY_STARTED')
print(json.dumps(record,default=str))
'''
if __name__=='__main__':print(control.call(remote,json.dumps({'files':files}).encode(),'adopt-stage').decode())
