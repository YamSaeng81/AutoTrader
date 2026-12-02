import pathlib,hashlib,json
R=pathlib.Path(__file__).resolve().parent
paths=sorted(p for p in R.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
(R/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix()+'\n' for p in paths),encoding='ascii')
print('Sealed',len(paths),'files')
