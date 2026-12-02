import hashlib,pathlib
p=pathlib.Path(__file__).resolve().parent
files=sorted(x for x in p.rglob('*') if x.is_file() and x.name!='SHA256SUMS')
(p/'SHA256SUMS').write_text(''.join(hashlib.sha256(x.read_bytes()).hexdigest()+' *'+x.relative_to(p).as_posix()+'\n' for x in files),encoding='utf-8',newline='\n')
print(len(files))
