import hashlib,pathlib,json,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parent
name=sys.argv[1]
paths=[p for p in sorted(ROOT.rglob('*')) if p.is_file() and not p.name.startswith('SHA256SUMS') and '__pycache__' not in p.parts]
with (ROOT/name).open('x',encoding='utf-8',newline='\n') as f:
    for p in paths:f.write(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(ROOT).as_posix()+'\n')
print(json.dumps({'manifest':name,'files':len(paths)}))
