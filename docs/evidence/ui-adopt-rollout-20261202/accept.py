"""Read-only admission of completed maintenance, bounded startup warnings retained."""
import base64,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT));import control
policy=(ROOT.parent/'review-runner-lease-20261202/startup_error_policy.py').read_bytes()
remote='''import base64,json,pathlib,subprocess,sys
c=json.load(sys.stdin);r=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1';sys.path.insert(0,str(r));import ui_worker as w
f=json.loads((r/'final.json').read_text())
if f['status']!='DEPLOYED_API_ACCEPTED':raise SystemExit('DEPLOYMENT_NOT_COMPLETE')
if w.info('autotrader-backend-1')!=f['backend'] or w.info('autotrader-frontend-1')!=f['frontend']:raise SystemExit('RUNTIME_CHANGED')
w.safe();checks=w.authenticated_reads();w.w.single_backend()
if w.run(['git','rev-parse','HEAD']).decode().strip()!=w.NEW:raise SystemExit('SOURCE_CHANGED')
config=json.loads(w.run(w.DC+['config','--format','json']))
if config['services']['backend']['environment'].get('TRADING_SUPERVISIONLEASE_REVIEWPIN')!=w.PIN:raise SystemExit('PIN_NOT_PASSED')
lease=w.get('trading/supervision-lease');w.lease_check(lease)
p=subprocess.run(['docker','logs','--since',f['backend']['started'],'autotrader-backend-1'],capture_output=True,timeout=30)
if p.returncode:raise SystemExit('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode('utf-8','replace').splitlines()
active=[s for s in lines if 'SupervisionLease' in s and 'DYNAMIC:94' in s and lease['productBootId'] in s and 'pair94-cont' in s and '900' in s]
if len(active)!=1:raise SystemExit('LEASE_STARTUP_NOT_CONFIRMED')
if not any('[SignalQuality] 시작 Catchup 완료' in s for s in lines):
 print(json.dumps({'status':'PENDING_CATCHUP_COMPLETION','at':w.now(),'active_lease_config':True}));raise SystemExit(0)
ns={};exec(compile(base64.b64decode(c['policy']),'<reviewed-startup-policy>','exec'),ns)
log_policy=ns['classify'](lines)
log_policy['warning_note']='Known SignalQuality startup Catchup market404; raw ERROR retained'
a=dict(status='AUTHENTICATED_READ_ADMISSION_PASSED_WITH_WARNINGS' if log_policy['startup_error_count'] else 'AUTHENTICATED_READ_ADMISSION_PASSED',at=w.now(),
 source=w.NEW,backend=f['backend'],frontend=f['frontend'],checks=checks,lease=lease,review_pin=w.PIN,kernel_boot_id=f['kernel_boot_id'],
 backend_instances=w.w.single_backend(),startup_log_policy=log_policy,lease_grants=0,trading_controls=0,browser_visual_checked=False)
w.save('acceptance.json',a);print(json.dumps(a))
'''
if __name__=='__main__':print(control.call(remote,json.dumps({'policy':base64.b64encode(policy).decode()}).encode(),'acceptance').decode())
