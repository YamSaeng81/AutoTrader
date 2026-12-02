import pathlib,re,hashlib,json,subprocess
ROOT=pathlib.Path(__file__).resolve().parent;SUB=ROOT.parent/'dynamic94-manual-restart-20261202'
rows=[]
for folder,mf in [(SUB,'SHA256SUMS-adopt-r1'),(SUB,'SHA256SUMS-ui-lease'),(ROOT.parent/'market404-source-20261202','SHA256SUMS')]:
    for line in (folder/mf).read_text(encoding='utf-8').splitlines():
        m=re.fullmatch(r'([0-9a-f]{64})\s+\*?(.*)',line);assert m,line
        h,name=m.groups();p=folder/name
        rows.append({'manifest':mf,'path':name,'matches':hashlib.sha256(p.read_bytes()).hexdigest()==h})
work=pathlib.Path('D:/Claude Code/projects/cat-ui-lease')
native=(work/'crypto-trader-frontend/src/lib/sessionDetail/lease.ts').read_text(encoding='utf-8')
blob=subprocess.check_output(['git','show','d73ea7e1:crypto-trader-frontend/src/lib/sessionDetail/lease.ts']).decode()
out={'files':rows,'mismatches':[x for x in rows if not x['matches']],
     'ui_working_source_matches_candidate':native.replace('\r\n','\n')==blob.replace('\r\n','\n'),
     'candidate_parent':subprocess.check_output(['git','rev-parse','d73ea7e1^']).decode().strip()}
(ROOT/'source-check.json').write_text(json.dumps(out,indent=2)+'\n')
print(json.dumps({'files':len(rows),'mismatches':len(out['mismatches']),'ui_matches_candidate':out['ui_working_source_matches_candidate']}))
assert not out['mismatches'] and out['ui_working_source_matches_candidate']
