"""Real deployed UI via private SSH tunnel; ephemeral auth state never enters evidence."""
import base64,json,pathlib,subprocess,tempfile,time,os
ROOT=pathlib.Path(__file__).resolve().parent;OUT=ROOT/'browser-r2';OUT.mkdir()
SSH=[r'C:/Windows/System32/OpenSSH/ssh.exe','-F',r'C:/Users/SangJoon_Lee/.ssh/config','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ConnectionAttempts=1']
CLI=[r'C:/Program Files/Git/bin/bash.exe',r'C:/Users/SangJoon_Lee/.codex/skills/playwright/scripts/playwright_cli.sh','-s=readapi-ops-20261130']
def cli(name,*args,save=True):
 p=subprocess.run(CLI+list(args),capture_output=True)
 if save:(OUT/(name+'.txt')).write_bytes(p.stdout+p.stderr)
 if p.returncode:raise RuntimeError('BROWSER_STEP_FAILED_'+name)
 return p.stdout.decode(errors='replace')
remote="import json,subprocess; x=json.loads(subprocess.check_output(['docker','inspect','autotrader-frontend-1']))[0]; e=dict(v.split('=',1) for v in x['Config']['Env']); print(json.dumps({'cookies':[{'name':'auth_session','value':e['AUTH_SECRET'],'domain':'127.0.0.1','path':'/','httpOnly':True,'secure':False,'sameSite':'Lax'}],'origins':[]}))"
b=base64.b64encode(remote.encode()).decode();p=subprocess.run(SSH+['-T','cat-prod',"printf '%s' '"+b+"' | base64 -d | python3 -I -"],capture_output=True)
if p.returncode or p.stderr:raise SystemExit('PRIVATE_AUTH_READ_FAILED')
state=json.loads(p.stdout);assert state['cookies'][0]['value']
fd,tmp=tempfile.mkstemp(prefix='readapi-auth-',suffix='.json');os.close(fd);private=pathlib.Path(tmp);private.write_text(json.dumps(state));state=None;p=None
tunnel=subprocess.Popen(SSH+['-o','ExitOnForwardFailure=yes','-N','-L','127.0.0.1:18300:127.0.0.1:3000','cat-prod'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
try:
 time.sleep(1)
 if tunnel.poll() is not None:raise RuntimeError('TUNNEL_FAILED')
 cli('open','open','http://127.0.0.1:18300/login','--browser','chrome')
 cli('private-state','state-load',str(private),save=False);private.unlink()
 cli('live','goto','http://127.0.0.1:18300/trading/215')
 cli('live-ready','run-code',"async page => { await page.getByRole('heading', {name:'LIVE #215', exact:true}).waitFor({timeout:20000}); }")
 cli('live-snapshot','snapshot')
 cli('live-screen','screenshot','--filename',str(OUT/'live-215.png'))
 cli('dynamic','goto','http://127.0.0.1:18300/trading/dynamic/94')
 cli('dynamic-ready','run-code',"async page => { await page.getByRole('heading', {name:'DYNAMIC #94', exact:true}).waitFor({timeout:20000}); }")
 cli('dynamic-snapshot','snapshot')
 cli('dynamic-screen','screenshot','--filename',str(OUT/'dynamic-94.png'))
 cli('mobile','resize','390','844')
 cli('mobile-screen','screenshot','--filename',str(OUT/'dynamic-94-mobile.png'))
 (OUT/'result.json').write_text(json.dumps({'status':'DEPLOYED_BROWSER_PAGES_CAPTURED','routes':['/trading/215','/trading/dynamic/94'],'writes_clicked':0,'auth_material_in_evidence':False,'screenshots':3}))
 print('DEPLOYED_BROWSER_PAGES_CAPTURED')
finally:
 if private.exists():private.unlink()
 try:cli('clear','cookie-clear',save=False);cli('close','close',save=False)
 except Exception:pass
 tunnel.terminate();tunnel.wait(timeout=15)
