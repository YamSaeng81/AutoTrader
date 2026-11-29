"""Create a guarded DYNAMIC-only successor after image validation; never deploy/start here."""
from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parent
stage=json.loads((ROOT/'server-stage-r1/result.json').read_text())
if stage.get('status')!='IMAGE_STAGED_NOT_DEPLOYED':raise SystemExit('STAGE_NOT_VALIDATED')
src=ROOT.parent/'live-dynamic-monitor-20261129';fixed=ROOT.parent/'live-monitor-reviewed-20261129'
dst=ROOT.parent/'dynamic-guarded-20261129';dst.mkdir()
for n in ['ledger.py','runner.py','safe_api.py','gate-dynamic.sql','dyn_gate_check.py','gate_check.py','recovery-gate-v4.sql','read_status.py','launch.py']:(dst/n).write_bytes((src/n).read_bytes())
(dst/'monitor.py').write_bytes((fixed/'monitor.py').read_bytes())
(dst/'.gitattributes').write_text('* -text\n')
def change(n,old,new):
 p=dst/n;s=p.read_text(encoding='utf-8');assert s.count(old)==1,(n,old[:80]);p.write_text(s.replace(old,new),encoding='utf-8',newline='\n')
change('monitor.py',"PRODUCT = '1b719645ef907cb1aa45ffa01438fcfda7566758'","PRODUCT = '7afb5df5ef29e3ace6dcff57173422bacab25436'")
change('monitor.py',"IMAGE = 'sha256:66c4eba80eebdce70746661dd8ac95054d3b0c9c6fbf5b11a96b2f1753315a89'","IMAGE = "+repr(stage['image']))
change('runner.py',"PREDECESSOR = pathlib.Path.home() / 'work-batches/eth-strategy-coldstart-20261129'","PREDECESSOR = pathlib.Path.home() / 'work-batches/live-dynamic-20261129-r1'")
change('runner.py',"alive = pid_alive(pid_txt.read_text().strip(), b'batch.py')","alive = pid_alive(pid_txt.read_text().strip(), b'runner.py')")
change('runner.py',"if c.get('kind') not in mon.SPEC or c.get('sid') != mon.SPEC[c['kind']]['sid']:","if c.get('kind') != 'DYNAMIC' or c.get('sid') != mon.SPEC['DYNAMIC']['sid']:")
change('runner.py',"if phase.get('observer_pid') and pid_alive(phase['observer_pid'], b'observer.py'):","if phase.get('observer_pid') and pid_alive(phase['observer_pid'], b'monitor.py'):")
change('runner.py',"lv = json.loads(mon.sql_query(ledger.LEDGER_SQL), parse_float=D)\n    ok, why, total =", "if phase.get('watchdog_pid') and pid_alive(phase['watchdog_pid'], b'monitor.py'):\n        alive = True\n    lv = json.loads(mon.sql_query(ledger.LEDGER_SQL), parse_float=D)\n    ok, why, total =")
change('ledger.py',"total = dec(pred_final.get('total_gross_buy_cost_including_prior'))", "total = dec(pred_final.get('confirmed_total'))\n        cases = pred_final.get('cases')\n        if not isinstance(cases,list) or len(cases)!=1 or any(x.get('kind')!='LIVE' or x.get('sid')!=215 or x.get('status')!='COMPLETE' or x.get('gate')!='PASS' or not isinstance(x.get('checks'),dict) or x['checks'].get('cash_order_match') is not True for x in cases):\n            return False, 'PREDECESSOR_LIVE_CASE_UNCONFIRMED', None")
change('runner.py',"if not mon.mark_once(LEDGER_DIR / 'OWNER',", "owner = LEDGER_DIR / 'OWNER'\n    if owner.exists():\n        prior_owner = json.loads(owner.read_text())\n        if prior_owner.get('owner') != str(PREDECESSOR) or pid_alive(prior_owner.get('pid'), b'runner.py'):\n            raise RuntimeError('COST_OWNER_NOT_RETIRED')\n        archived = LEDGER_DIR / 'OWNER-before-dynamic-20261129-r2'\n        if archived.exists():\n            raise RuntimeError('OWNER_ARCHIVE_EXISTS_NO_RETRY')\n        owner.rename(archived)\n    if not mon.mark_once(LEDGER_DIR / 'OWNER',")
guard="""    # Actual container settings and this startup's activation line; no secret values are exported.
    inspect = subprocess.run(['docker','inspect','autotrader-backend-1'],capture_output=True,timeout=30)
    if inspect.returncode or inspect.stderr:
        raise RuntimeError('GUARD_ENV_READ_FAILED')
    container = json.loads(inspect.stdout)[0]
    actual = {}
    for item in container['Config']['Env']:
        k,_,v=item.partition('=')
        if k.startswith('TRADING_TRIALCOSTCAP_'):
            if k in actual:raise RuntimeError('DUPLICATE_GUARD_ENV')
            actual[k]=v
    expected={'TRADING_TRIALCOSTCAP_TRIALID':'live-dynamic-20261129','TRADING_TRIALCOSTCAP_CAPKRW':'50000','TRADING_TRIALCOSTCAP_PRIORKRW':'9954.18210375','TRADING_TRIALCOSTCAP_EPOCH':'2026-11-28T00:00:00+09:00','TRADING_TRIALCOSTCAP_FEERATE':'0.0025','TRADING_TRIALCOSTCAP_MEMBERS':'LIVE:215,DYNAMIC:94','TRADING_TRIALCOSTCAP_NONMEMBERS':'REJECT'}
    if actual != expected:
        raise RuntimeError('PRODUCT_GUARD_ENV_MISMATCH')
    logs=subprocess.run(['docker','logs','--since',cfg['backend_started_at'],'autotrader-backend-1'],capture_output=True,timeout=30)
    if logs.returncode:
        raise RuntimeError('GUARD_STARTUP_LOG_READ_FAILED')
    text=(logs.stdout+logs.stderr).decode('utf-8')
    active='\\uc2dc\\ud5d8 \\ub204\\uc801 \\ub9e4\\uc218 \\uc6d0\\uac00 \\ud55c\\ub3c4: trial=live-dynamic-20261129 cap=50000 prior=9954.18210375'
    if active not in text or 'nonMembers=REJECT' not in text:
        raise RuntimeError('PRODUCT_GUARD_ACTIVATION_UNCONFIRMED')
    quality=json.loads(mon.sql_query("SELECT row_to_json(x) FROM (SELECT scan_max_candidate_size,scan_min_atr_pct,scan_max_spread_pct,scan_min_trade_value_krw,scan_max_atr_pct,scan_require_uptrend,scan_exclude_crashing FROM risk_config) x;"))
    universe={}
    for key in ('SHARED_UNIVERSE_ENABLED','SHARED_UNIVERSE_TIMEFRAME','SHARED_UNIVERSE_REFRESH_MIN'):
        values=[x.split('=',1)[1] for x in container['Config']['Env'] if x.startswith(key+'=')]
        if len(values)>1:raise RuntimeError('DUPLICATE_UNIVERSE_ENV')
        universe[key]={'present':bool(values),'value':values[0] if values else None}
"""
change('runner.py',"    db = json.loads(mon.sql_query(PREFLIGHT_SQL), parse_float=D)",guard+"    db = json.loads(mon.sql_query(PREFLIGHT_SQL), parse_float=D)")
change('runner.py',"'fee_within_reserve': ledger.MAX_ORDER * (1 + fee) <= ledger.RESERVE,", "'fee_within_reserve': ledger.MAX_ORDER * (1 + fee) <= ledger.RESERVE,\n        'fee_within_product_trial_bound': fee <= D('0.0025'),")
change('runner.py',"'holdings_currencies': sorted(holdings), 'at':", "'holdings_currencies': sorted(holdings), 'quality_profile':quality, 'selected_universe_env':universe, 'universe_effective_binding_confirmed':False, 'at':")
change('launch.py',"pred=pathlib.Path.home()/'work-batches/eth-strategy-coldstart-20261129'","pred=pathlib.Path.home()/'work-batches/live-dynamic-20261129-r1'")
change('launch.py',"for k in ('LIVE','DYNAMIC'):","for k in ('DYNAMIC',):")
change('launch.py',"r=pathlib.Path.home()/'work-batches'/name", "if len(p['config'].get('cases',[]))!=1 or p['config']['cases'][0].get('kind')!='DYNAMIC':raise SystemExit('DYNAMIC_ONLY_SCOPE')\nr=pathlib.Path.home()/'work-batches'/name")
template={'batch_name':'live-dynamic-20261129-r2','cases':[{'kind':'DYNAMIC','sid':94,'observe_seconds':14400,'no_decision_grace_seconds':4200,'session_budget':'FILL_FROM_RECONCILED_REMAINING_BUDGET'}],'backend_started_at':'FILL_AFTER_ACCEPTED_RESTART','not_after_epoch':'FILL_BEFORE_LAUNCH','allow_emergency_escalation':True}
(dst/'run-config.template.json').write_text(json.dumps(template,indent=2)+'\n')
print('prepared source only; activation requires actual new runtime and reconciled LIVE predecessor')
