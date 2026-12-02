"""Read-only admission failure diagnosis; export categories/counts, not raw backend logs."""
import pathlib,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R));import control
remote='''import collections,json,pathlib,re,subprocess,sys
r=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1';sys.path.insert(0,str(r));import ui_worker as w
f=json.loads((r/'final.json').read_text());v={}
for name,fn in [('safe',w.safe),('auth_reads',w.authenticated_reads),('single_backend',w.w.single_backend)]:
 try:result=fn();v[name]={'ok':True,'count':len(result) if isinstance(result,list) else result}
 except Exception as e:v[name]={'ok':False,'category':type(e).__name__,'reason':str(e) if str(e).isupper() else 'WITHHELD'}
p=subprocess.run(['docker','logs','--since',f['backend']['started'],'autotrader-backend-1'],capture_output=True,timeout=30)
lines=(p.stdout+p.stderr).decode('utf-8','replace').splitlines();errors=[s for s in lines if ' ERROR ' in s]
v['logs']={'read_rc':p.returncode,'catchup_completed':any('[SignalQuality] 시작 Catchup 완료' in s for s in lines),
 'lease_active_lines':sum('SupervisionLease' in s and 'DYNAMIC:94' in s and 'pair94-cont' in s for s in lines),
 'error_count':len(errors),'errors':[{'logger':s.split(' ERROR ',1)[1].split(' - ',1)[0].strip(),'markets':sorted(set(re.findall(r'KRW-[A-Z0-9]+',s))),
 'market404':('404' in s and 'Code not found' in s)} for s in errors]}
v['acceptance_exists']=(r/'acceptance.json').exists();v['at']=w.now();print(json.dumps(v))
'''
if __name__=='__main__':print(control.call(remote,label='admission-diagnosis').decode())
