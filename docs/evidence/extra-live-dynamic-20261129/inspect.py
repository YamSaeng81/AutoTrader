"""Read only the current attempt's own request/response/verification records."""
import base64,json,pathlib,subprocess,hashlib
r=pathlib.Path(__file__).parent
code=r'''import pathlib,json,sys,subprocess
r=pathlib.Path.home()/'work-batches/extra-live-dynamic-20261129'
out={'files':sorted(p.name for p in r.iterdir())}
sys.path.insert(0,str(pathlib.Path.home()/'work-batches/eth-strategy-coldstart-20261129'));import observer,plan
out['pins']={'sha':subprocess.check_output(['git','rev-parse','HEAD'],cwd=observer.APP,text=True).strip(),'image':subprocess.check_output(['docker','inspect','--format','{{.Image}}','autotrader-backend-1'],text=True).strip(),'expected_sha':plan.PRODUCT,'expected_image':plan.IMAGE}
out['flags']=json.loads(observer.sql_query("SELECT json_build_object('enabled',(SELECT is_active FROM strategy_type_enabled WHERE strategy_name='COMPOSITE_MOMENTUM_ICHIMOKU_V2'),'h1',(SELECT is_active FROM strategy_timeframe_enabled WHERE strategy_name='COMPOSITE_MOMENTUM_ICHIMOKU_V2' AND timeframe='H1'));"))
for kind in ['LIVE','DYNAMIC']:
 for suffix in ['verified','stored']:
  p=r/(kind+'-'+suffix+'.json')
  if p.exists():out[kind+'-'+suffix]=json.loads(p.read_text())
 p=r/(kind+'-response.json')
 if p.exists():
  x=json.loads(p.read_text());out[kind+'-response']={'success':x.get('success'),'error_code':(x.get('error') or {}).get('code'),'id':(x.get('data') or {}).get('id')}
print(json.dumps(out))
'''
b=base64.b64encode(code.encode()).decode()
p=subprocess.run([r'C:\Windows\System32\OpenSSH\ssh.exe','-F',r'C:\Users\SangJoon_Lee\.ssh\config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -"],capture_output=True)
(r/'inspection-transport.json').write_text(json.dumps({'rc':p.returncode,'stderr_bytes':len(p.stderr),'stderr_sha256':hashlib.sha256(p.stderr).hexdigest()}))
if p.returncode or p.stderr:raise SystemExit('READ_FAILED')
(r/'inspection.json').write_bytes(p.stdout);print(p.stdout.decode())
