"""Derive a separate fresh-session monitor; leave all #94 source/markers intact."""
import hashlib,json,pathlib,re,runpy,sys
R=pathlib.Path(__file__).resolve().parent
SRC=R.parent/'review-transition-r9-20261204/monitor-bf'
OUT=R/'monitor95-r2'
PRODUCT='581994e630a84910d8409d9388114c87774482f1'
manifest=(SRC/'policy-manifest.json').read_bytes()
assert hashlib.sha256(manifest).hexdigest()=='c9cf1cfe7576e1418a87b04d940682c76e7ca7e9a8cbd8f9aa7edc7f0607433c'
OUT.mkdir(exist_ok=False)
def transform(s):
    s=re.sub(r'(?<![0-9A-Za-z])94(?![0-9A-Za-z])','95',s)
    return s.replace('pair94','pair95').replace('dyn94','dyn95').replace('DYN94','DYN95').replace('bf2514f5a6cf79196c5ad65de667baf5ebd27497',PRODUCT)
for n,h in json.loads(manifest)['sources'].items():
    raw=(SRC/n).read_bytes();assert hashlib.sha256(raw).hexdigest()==h,n
    (OUT/n).write_text(transform(raw.decode()),encoding='utf-8',newline='\n')
p=OUT/'pair_ledger.py';s=p.read_text(encoding='utf-8')
needle="MEMBERS = [('LIVE', 203), ('LIVE', 215), ('DYNAMIC', 95)]"
assert s.count(needle)==1
s=s.replace(needle,"MEMBERS = [('LIVE', 203), ('LIVE', 215), ('DYNAMIC', 94), ('DYNAMIC', 95)]")
p.write_text(s,encoding='utf-8',newline='\n')
p=OUT/'cont_runner.py';s=p.read_text(encoding='utf-8')
needle='def validate_run_config(cfg):\n';assert s.count(needle)==1
s=s.replace(needle,needle+"    if cfg.get('mode') != 'start':\n        raise RuntimeError('FRESH_SESSION_START_ONLY')\n")
begin=s.index('def check_start_history(');end=s.index('\ndef check_takeover_history(',begin)
new='''def check_start_history(pred, prev_blocks):
    # Fresh CREATED#95 only. No reuse of #94 locks, claims or history predicates.
    db = json.loads(base.sql_query(ADOPT_SQL), parse_float=pl.D)
    target = db.get('dyn95') or {}
    old = json.loads(base.sql_query("SELECT json_build_object('status',(SELECT status FROM dynamic_session WHERE id=94), 'orders',(SELECT COALESCE(json_agg(id ORDER BY id),'[]'::json) FROM \\\"order\\\" WHERE session_kind='DYNAMIC' AND session_id=94), 'residual',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND (status='CLOSED') IS NOT TRUE));"))
    checks = {
      'fresh_created_real': target.get('status') == 'CREATED' and target.get('mode') == 'REAL',
      'never_started': target.get('started_epoch') is None,
      'no_orders': target.get('order_ids') == [],
      'empty': all(type(target.get(k)) is int and target[k] == 0 for k in ('active','fill_pending','open_positions','cleanup_pending')),
      'old_stopped_history_preserved': old.get('status') == 'STOPPED' and old.get('orders') == [12341,12344] and old.get('residual') == 0,
      'no_other_controller': control_procs(os.getpid()) == [],
      'live203_real': (db.get('live203') or {}).get('mode') == 'REAL',
      'live215_not_active': (db.get('live215') or {}).get('status') in ('CREATED','STOPPED','EMERGENCY_STOPPED','DELETED'),
    }
    return all(checks.values()), {'checks': checks, 'db': db, 'old': old, 'started_epoch': None}

'''
s=s[:begin]+new+s[end:]
needle="'start': lambda: float(hist['started_epoch'])"
assert s.count(needle)==1
s=s.replace(needle,"'start': lambda: None if hist['started_epoch'] is None else float(hist['started_epoch'])")
needle="'adopt': {'admission_seconds':"
assert s.count(needle)==1
s=s.replace(needle,"'fresh_start': {'target': 95, 'state': 'CREATED', 'never_started': True, 'retained_cost_member': 94, 'old_markers_reused': False},\n            "+needle)
p.write_text(s,encoding='utf-8',newline='\n')
p=OUT/'cont_monitor.py';s=p.read_text(encoding='utf-8')
needle="    if cfg['mode'] == 'start' and be is None:\n        raise RuntimeError('BASELINE_REQUIRED_FOR_START')"
assert s.count(needle)==1
s=s.replace(needle,"    # Fresh start accepts None only; arm rechecks CREATED and never-started.\n    if cfg['mode'] == 'start' and be is not None and be <= 0:\n        raise RuntimeError('BASELINE_INVALID_FOR_START')")
needle="        if t.get('status') != 'STOPPED' or t.get('open_positions') or unsettled94(t):\n            raise RuntimeError('INITIAL_TARGET_NOT_STOPPED_EMPTY')\n        if t.get('started_epoch') is None or float(t['started_epoch']) != float(cfg['baseline_started_epoch']):\n            raise RuntimeError('BASELINE_STARTED_CHANGED')"
assert s.count(needle)==1
replacement="""        fresh = t.get('status') == 'CREATED' and t.get('started_epoch') is None and cfg['baseline_started_epoch'] is None and t.get('orders') == [] and t.get('positions') == []
        resumed = t.get('status') == 'STOPPED' and t.get('started_epoch') is not None and cfg['baseline_started_epoch'] is not None and float(t['started_epoch']) == float(cfg['baseline_started_epoch'])
        if not (fresh or resumed) or t.get('open_positions') or unsettled94(t):
            raise RuntimeError('INITIAL_TARGET_NOT_STOPPED_EMPTY')"""
s=s.replace(needle,replacement)
p.write_text(s,encoding='utf-8',newline='\n')
for p in OUT.glob('*.py'):compile(p.read_bytes(),str(p),'exec')
sys.path.insert(0,str(OUT));import cont_runner as cr
sources={n:hashlib.sha256((OUT/n).read_bytes()).hexdigest() for n in cr.SOURCES}
raw=(json.dumps(cr.policy_manifest(PRODUCT,sources),sort_keys=True,indent=1)+'\n').encode()
(OUT/'policy-manifest.json').write_bytes(raw)
for n in ('test_cont.py','test_lease_keeper.py','test_r1_quiescent.py','test_admission.py','test_start_pregrant.py'):
    source=R.parent/'transition-r9-20261203/monitor-r9'/n
    text=transform(source.read_text(encoding='utf-8'))
    needle="{'kind': 'DYNAMIC', 'id': 95, 'memberValid': True, 'problems': []}"
    if n=='test_cont.py':
        assert text.count(needle)==1
        text=text.replace(needle,"{'kind': 'DYNAMIC', 'id': 94, 'memberValid': True, 'problems': []}, "+needle)
    (OUT/n).write_text(text,encoding='utf-8',newline='\n')
result={'product':PRODUCT,'pin':hashlib.sha256(raw).hexdigest(),'sources':sources,
        'target':95,'cost_members':cr.pl.MEMBERS,'old_files_modified':False}
(R/'monitor95-prepared.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result))
