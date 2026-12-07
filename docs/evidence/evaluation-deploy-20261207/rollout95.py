"""Transfer/activate approved release, then separately launch fresh monitored start once."""
import hashlib,json,pathlib,runpy,sys
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='rollout95_transport')
c['call'].__globals__['ROOT']=R
JOB='eval-ledger-activate95-20261207-r1'
mode=sys.argv[1:]
if mode==['launch']:
    assert not (R/'activation-launch.json').exists()
    manifest=(R/'monitor95-r2/policy-manifest.json').read_bytes()
    files={'activate95_worker.py':(R/'activate95_worker.py').read_text(encoding='utf-8'),
           'source-paths.json':(R/'source-paths.json').read_text(encoding='utf-8'),
           'monitor95/policy-manifest.json':manifest.decode()}
    for n,h in json.loads(manifest)['sources'].items():
        raw=(R/'monitor95-r2'/n).read_bytes();assert hashlib.sha256(raw).hexdigest()==h
        files['monitor95/'+n]=raw.decode()
    hashes={n:hashlib.sha256(v.encode()).hexdigest() for n,v in files.items()}
    code='''import hashlib,json,os,pathlib,subprocess,sys
p=json.load(sys.stdin);os.umask(0o077);r=pathlib.Path.home()/'work-batches'/JOB;r.mkdir(mode=0o700)
for n,text in p['files'].items():
 rel=pathlib.PurePosixPath(n)
 if rel.is_absolute() or '..' in rel.parts:raise RuntimeError('TRANSFER_PATH_INVALID')
 raw=text.encode()
 if hashlib.sha256(raw).hexdigest()!=p['hashes'][n]:raise RuntimeError('TRANSFER_CHANGED')
 dest=r.joinpath(*rel.parts);dest.parent.mkdir(exist_ok=True)
 with dest.open('xb') as f:f.write(raw)
with (r/'worker.log').open('xb') as log:
 child=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'activate95_worker.py')],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=r)
v={'pid':child.pid,'job':str(r),'files_verified':len(p['files']),'hashes':p['hashes']}
with (r/'launch.json').open('x') as f:json.dump(v,f)
print(json.dumps(v))
'''.replace('JOB',repr(JOB))
    out=c['call'](code,json.dumps({'files':files,'hashes':hashes}).encode(),label='activation-launch')
    (R/'activation-launch.json').write_bytes(out);print(out.decode())
elif mode==['status']:
    code='''import json,pathlib
r=pathlib.Path.home()/'work-batches'/JOB
names=('launch.json','before.json','restart-intent.json','activation-intent.json','startup-checks.json','fresh-start-preflight.json','rollback-boundary.json','final.json','error.json')
v={n:json.loads((r/n).read_bytes()) if (r/n).is_file() else None for n in names}
print(json.dumps(v))
'''.replace('JOB',repr(JOB))
    out=c['call'](code,label='activation-status');(R/'activation-status.json').write_bytes(out);print(out.decode())
elif mode==['start']:
    assert not (R/'fresh-start-launch.json').exists()
    code='''import hashlib,json,os,pathlib,subprocess,sys
h=pathlib.Path.home()/'work-batches';r=h/JOB
release=json.loads((r/'final.json').read_bytes())
if release['status']!='DEPLOYED_ACCEPTED_NEW95_READY_NOT_STARTED':raise RuntimeError('RELEASE_NOT_ACCEPTED')
n=pathlib.Path(release['fresh_batch'])
manifest=(n/'policy-manifest.json').read_bytes()
if hashlib.sha256(manifest).hexdigest()!=release['review_pin']:raise RuntimeError('POLICY_CHANGED')
for name,digest in json.loads(manifest)['sources'].items():
 if hashlib.sha256((n/name).read_bytes()).hexdigest()!=digest:raise RuntimeError('SOURCE_CHANGED')
with (n/'operator-approved-start.json').open('x') as f:json.dump({'approval':'User explicitly authorized #94 stop, new 10000 KRW session, deployment and monitored real-money start under cumulative 50000 KRW cap','at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()},f)
if (n/'run-once').exists():raise RuntimeError('START_ALREADY_ATTEMPTED')
entry=n/('cont_'+'runner.py')
with (n/'detached-runner.log').open('xb') as log:
 p=subprocess.Popen([sys.executable,'-I','-B','-u',str(entry)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,cwd=n)
v={'pid':p.pid,'batch':str(n),'source':release['source'],'review_pin':release['review_pin'],'automatic_retry':False}
with (n/'detached-launch.json').open('x') as f:json.dump(v,f)
print(json.dumps(v))
'''.replace('JOB',repr(JOB))
    out=c['call'](code,label='fresh-start-launch');(R/'fresh-start-launch.json').write_bytes(out);print(out.decode())
else:raise SystemExit('USE launch OR status OR start')
