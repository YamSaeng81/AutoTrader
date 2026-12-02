import hashlib,pathlib
r=pathlib.Path(__file__).resolve().parent
paths=sorted(p for p in r.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
(r/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(r).as_posix()+'\n' for p in paths),encoding='ascii')
print('sealed',len(paths))
