"""Read original finite-observer samples/report and fixed BLEND diagnostics; no trading controls."""
import base64,datetime,hashlib,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'ui-adopt-rollout-20261202'));import control
control.ROOT=ROOT
remote='''import base64,hashlib,json,pathlib,re,subprocess,sys
r=pathlib.Path.home()/'work-batches/dec-ui-adopt-observe-20261202-r1';sys.path.insert(0,str(r));import observe as o
names=['observe.py','source.sha256','launch.json','state.json','final.json','error.json','report-capture.json','report-error.json']
names += [p.name for p in sorted(r.glob('sample-*.json')) if re.fullmatch(r'sample-\\d{4}(?:-error)?\\.json',p.name)]
names += [str(p.relative_to(r)) for p in sorted((r/'report-20261202-2200').glob('*')) if p.is_file()]
files={}
for n in names:
 p=r/n
 if p.is_file():
  if p.is_symlink():raise SystemExit('SYMLINK_REJECTED')
  b=p.read_bytes();files[n]={'sha256':hashlib.sha256(b).hexdigest(),'base64':base64.b64encode(b).decode()}
v=o.snapshot();lease=o.w.get('trading/supervision-lease')
p=subprocess.run(['docker','logs','--timestamps','--since',v['backend']['started'],'autotrader-backend-1'],capture_output=True,timeout=40)
if p.returncode:raise SystemExit('BLEND_LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode('utf-8','replace').splitlines()
selected=[s for s in lines if ('[결측 재수집] KRW-BLEND:H1' in s or ('CandleFreshnessGuard - ' in s and 'KRW-BLEND:H1' in s))]
if any('Bearer' in s or 'token' in s.lower() for s in selected):raise SystemExit('SENSITIVE_DIAGNOSTIC_REJECTED')
print(json.dumps({'files':files,'current':v,'lease':lease,'blend_diagnostics':selected,'db_lock_timeout_env':[e for e in json.loads(o.w.run(['docker','inspect','autotrader-backend-1']))[0]['Config']['Env'] if e.startswith('DB_LOCK_TIMEOUT=')],'at':o.w.now()}))
'''
if __name__=='__main__':
    raw=control.call(remote,label='night-collect');v=json.loads(raw)
    out=ROOT/('capture-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S%fZ'));out.mkdir()
    for n,f in v['files'].items():
        p=pathlib.PurePosixPath(n)
        if p.is_absolute() or '..' in p.parts:raise SystemExit('PATH_REJECTED')
        b=base64.b64decode(f['base64'])
        if hashlib.sha256(b).hexdigest()!=f['sha256']:raise SystemExit('HASH_MISMATCH')
        target=out/n;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b)
    (out/'hashes.json').write_text(json.dumps({n:f['sha256'] for n,f in v['files'].items()},indent=2)+'\n')
    del v['files'];(ROOT/'current-and-blend.json').write_text(json.dumps(v,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({'capture':str(out),'files':len(list(out.rglob('*'))),'current':v['current'],'blend':v['blend_diagnostics'],'lock_timeout_env':v['db_lock_timeout_env']},ensure_ascii=False))
