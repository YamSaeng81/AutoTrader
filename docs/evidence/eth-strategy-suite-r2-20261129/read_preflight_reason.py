import base64
import json
import pathlib
import subprocess

ROOT=pathlib.Path(__file__).parent
out=ROOT/'preflight-reason.json'
if out.exists():raise SystemExit('EXISTING_RESULT')
remote=r'''import decimal,json,pathlib,sys
r=pathlib.Path.home()/'work-batches/eth-strategy-suite-r2-20261129'
sys.path.insert(0,str(r));import preflight_guard,plan
p=next(r.glob('[0-9][0-9]-*/preflight.json'))
d=json.loads(p.read_text());c=d['trial_chance'];D=decimal.Decimal
print(json.dumps({'base_btc_global_pass':preflight_guard.validate_preflight(d),'eth_pass':plan.trial_preflight_ok(d),'eth_input':d['trial_input'],'eth_chance_selected':{'market':c['market_id'],'asset':c['asset'],'state':c['market_state'],'asset_available_zero':D(c['asset_available'])==0,'asset_locked_zero':D(c['asset_locked'])==0,'krw_locked_zero':D(c['krw_locked'])==0,'cash_above_required':D(c['krw_available'])>=30200,'bid_min_total':c['bid_min_total'],'ask_min_total':c['ask_min_total'],'bid_fee':c['bid_fee'],'ask_fee':c['ask_fee']},'new_case_created':any(r.glob('[0-9][0-9]-*/sent-create')),'writes':0,'raw_account_exported':False}))
'''
b=base64.b64encode(remote.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -"],capture_output=True)
if p.returncode or p.stderr:raise SystemExit('DIAGNOSTIC_READ_FAILED')
out.write_bytes(p.stdout);print(p.stdout.decode())
