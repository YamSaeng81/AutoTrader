"""Record completed staging and local collector checks; no production calls."""
import hashlib,json,pathlib,subprocess,sys,datetime
R=pathlib.Path(__file__).resolve().parent;E=R.parent
facts=E/'maintenance-runtime-adapter-20261207'
checks=[]
for name in ('test_facts_reader.py','test_runtime_observer.py'):
    first=R/(name.removesuffix('.py')+'.txt')
    if name=='test_facts_reader.py':
        assert b'Ran 12 tests' in first.read_bytes() and first.read_bytes().rstrip().endswith(b'OK')
        checks.append({'file':name,'rc':0,'preserved_log':first.name});continue
    code='import pathlib,runpy,sys; p=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(p.parent));sys.argv=[str(p)];runpy.run_path(str(p),run_name="__main__")'
    p=subprocess.run([sys.executable,'-I','-B','-X','utf8','-c',code,str(facts/name)],capture_output=True)
    with (R/(name.removesuffix('.py')+'-r2.txt')).open('xb') as f:f.write(p.stdout+p.stderr)
    checks.append({'file':name,'rc':p.returncode,'first_attempt':'isolated interpreter omitted sibling import path; preserved'})
    assert p.returncode==0
stage=json.loads(sorted(R.glob('stage-status-*.json'))[-1].read_bytes())
assert stage['error.json'] is None and stage['build-exit.json']['rc']==0
assert stage['final.json']['runtime_unchanged'] is True
receipt=dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
             status='IMAGE_STAGED_RESTART_BLOCKED_BY_UNFINISHED_MAINTENANCE_ADMISSION',
             stage=stage['final.json'],local_tests=checks,
             collector_production_read='AUTO_REVIEW_REJECTED_NOT_EXECUTED',
             restart=False,lease_grants=0,session_controls=0)
(R/'RESULT.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
paths=[facts/'facts_reader.py',facts/'test_facts_reader.py',R/'read_maintenance_facts.py']
review={p.relative_to(E).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
(R/'collector-review-hashes.json').write_text(json.dumps(review,indent=2)+'\n',encoding='utf-8')
for folder in (R,E/'protection-final-20261207',E/'protection-alarm-final-20261207'):
    (folder/'.gitattributes').write_text('* -text\n',encoding='utf-8')
    entries=[]
    for p in sorted(folder.rglob('*')):
        if p.is_file() and p.name!='SHA256SUMS':
            assert p.suffix.lower()!='.jar'
            entries.append(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(folder).as_posix())
    (folder/'SHA256SUMS').write_text('\n'.join(entries)+'\n',encoding='utf-8')
print(json.dumps(receipt))
