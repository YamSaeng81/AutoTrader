import pathlib,hashlib
R=pathlib.Path(__file__).resolve().parent
for folder,pattern,out in [('adopt-user-execution-20261203','read-*.json','runtime-0839.json'),('ui-adopt-rollout-20261202','current-*.json','runtime-0841.json')]:
    ps=[p for p in (R.parent/folder).glob(pattern) if not p.name.endswith('-transport.json')]
    (R/out).write_bytes(max(ps,key=lambda p:p.stat().st_mtime).read_bytes())
files=sorted(p for p in R.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix()+'\n' for p in files),encoding='ascii')
print('Sealed',len(files),'files')
