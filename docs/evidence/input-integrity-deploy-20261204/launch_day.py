import ast,base64,hashlib,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=ROOT
if __name__=='__main__':
    source=(ROOT/'day_observer.py').read_bytes();ast.parse(source)
    remote='''import base64,hashlib,json,os,pathlib,subprocess,sys,time
c=json.load(sys.stdin);os.umask(0o077);h=pathlib.Path.home()/'work-batches';old=h/'dec-day-observe-20261203-r1'
f=json.loads((old/'final.json').read_text());pid=json.loads((old/'launch.json').read_text())['pid'];p=pathlib.Path('/proc/%s/cmdline'%pid)
if f.get('status')!='OBSERVATIONS_FINISHED_REQUIRES_REVIEW' or (p.exists() and str(old/'day_observer.py').encode() in p.read_bytes()):raise SystemExit('PREVIOUS_READER_NOT_FINISHED')
r=h/'dec-day-observe-20261204-r1';r.mkdir(mode=0o700);b=base64.b64decode(c['source'])
if hashlib.sha256(b).hexdigest()!=c['sha256']:raise SystemExit('SOURCE_CHANGED')
(r/'day_observer.py').write_bytes(b);(r/'source.sha256').write_text(c['sha256']+'\\n')
with (r/'collector.log').open('xb') as log:p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'day_observer.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps({'pid':p.pid,'sha256':c['sha256']}))
time.sleep(4)
v={'job':str(r),'pid':p.pid,'alive':p.poll() is None,'state':json.loads((r/'state.json').read_text()) if (r/'state.json').is_file() else None,
 'first':json.loads((r/'sample-0001.json').read_text()) if (r/'sample-0001.json').is_file() else None,'predecessor_final':f}
print(json.dumps(v))
if not v['alive'] or not v['first']:raise SystemExit('READ_OBSERVER_LAUNCH_UNCONFIRMED')
'''
    print(control.call(remote,json.dumps({'source':base64.b64encode(source).decode(),'sha256':hashlib.sha256(source).hexdigest()}).encode(),'day-launch').decode())
