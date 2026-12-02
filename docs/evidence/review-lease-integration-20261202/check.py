import ast, hashlib, json, pathlib, subprocess
r = pathlib.Path(__file__).resolve().parent
repo = r.parents[2]
src = repo/'docs/evidence/claude-lease-integration-20261202'
rows = []
for line in (src/'SHA256SUMS').read_text().splitlines():
    if not line.strip(): continue
    sha, name = line.split(maxsplit=1); name = name.lstrip('*')
    p = src/name
    blob = subprocess.check_output(['git','show','4eb72000:'+p.relative_to(repo).as_posix()], cwd=repo)
    rows.append(dict(path=name, work=hashlib.sha256(p.read_bytes()).hexdigest()==sha,
                     blob=hashlib.sha256(blob).hexdigest()==sha))
tree=ast.parse((src/'h1-history-monitor/cont_runner.py').read_text(encoding='utf-8-sig'))
keys=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
          and any(isinstance(t,ast.Name) and t.id=='RUN_KEYS' for t in n.targets))
run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
mcfg=next(n.value for n in run.body if isinstance(n,ast.Assign)
          and any(isinstance(t,ast.Name) and t.id=='mcfg' for t in n.targets))
out=dict(source='4eb72000',files=len(rows),mismatches=[v for v in rows if not v['work'] or not v['blob']],
         runner_accepts_lease='lease' in keys,
         child_config_contains_lease='lease' in [ast.literal_eval(k) for k in mcfg.keys], rows=rows)
(r/'source-check.json').write_text(json.dumps(out,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in out.items() if k!='rows'}))
assert not out['mismatches']
