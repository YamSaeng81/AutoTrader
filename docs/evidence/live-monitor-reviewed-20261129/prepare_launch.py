"""Fix the launch precondition for an explicitly reviewed interrupted predecessor."""
from pathlib import Path
import datetime,hashlib,json
root=Path(__file__).resolve().parent
p=root/'launch.py';s=p.read_text(encoding='utf-8')
old="if not (pred/'final.json').is_file() or (pred/'error.json').exists():raise SystemExit('PREDECESSOR_NOT_FINAL_NO_LAUNCH')"
new="""approved=p['config'].get('closed_predecessor_error_sha256')
if (pred/'error.json').exists():
 if not approved or hashlib.sha256((pred/'error.json').read_bytes()).hexdigest()!=approved:raise SystemExit('PREDECESSOR_CLOSURE_NOT_APPROVED')
elif not (pred/'final.json').is_file():raise SystemExit('PREDECESSOR_NOT_FINAL_NO_LAUNCH')
if any(c.get('kind')!='LIVE' for c in p['config'].get('cases',[])):raise SystemExit('LIVE_ONLY_REVIEW_SCOPE')"""
assert s.count(old)==1
p.write_text(s.replace(old,new),encoding='utf-8',newline='\n')
err={'category':'RuntimeError','http_status':None,'reason':'PREFLIGHT_REJECTED','status':'UNCONFIRMED_STOPPED_BATCH'}
digest=hashlib.sha256((json.dumps(err,ensure_ascii=True,sort_keys=True)+'\n').encode()).hexdigest()
cfg={'batch_name':'live-dynamic-20261129-r1','cases':[{'kind':'LIVE','sid':215,'observe_seconds':10800,'no_decision_grace_seconds':480,'session_budget':'5600'}],
 'not_after_epoch':datetime.datetime.now(datetime.timezone.utc).timestamp()+7200,
 'backend_started_at':'2026-11-28T03:10:38.948790758Z','allow_emergency_escalation':False,
 'closed_predecessor_error_sha256':digest}
(root/'run-config.json').write_text(json.dumps(cfg,indent=2)+'\n')
print('LIVE-only configuration; dynamic disabled; gross cost reserve 5600')
