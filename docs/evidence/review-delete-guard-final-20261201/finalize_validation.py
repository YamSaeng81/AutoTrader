import pathlib,json,hashlib,zipfile,subprocess,shutil
ROOT=pathlib.Path(__file__).resolve().parent;WORK=pathlib.Path('D:/tmp/deleteguard-final-lf-20261201')
summary=json.loads((ROOT/'full-regression/summary.json').read_text());total={k:sum(v[k] for v in summary['modules'].values()) for k in ['tests','passed','failed','errors','skipped']}
assert total=={'tests':1973,'passed':1850,'failed':0,'errors':0,'skipped':123}
manifest=json.loads((ROOT/'full-regression/test-results-manifest.json').read_text());bad=[]
with zipfile.ZipFile(ROOT/'full-regression/test-results.zip') as z:
 assert set(z.namelist())=={x['path'] for x in manifest}
 for x in manifest:
  if hashlib.sha256(z.read(x['path'])).hexdigest()!=x['sha256']:bad.append(x['path'])
assert not bad
jar=json.loads((ROOT/'jar-once/final.json').read_text());assert not jar['non_class_delta']
names=subprocess.check_output(['git','-c','safe.directory='+str(WORK),'-C',str(WORK),'diff','--name-only','44ab73de','HEAD','--','web-api/src/main/java']).decode().splitlines()
allowed={pathlib.Path(n).stem for n in names}
delta=json.loads((ROOT/'jar-once/delta.json').read_text());unexpected=[]
for n in sum(delta.values(),[]):
 if pathlib.Path(n).stem.split('$',1)[0] not in allowed:unexpected.append(n)
assert not unexpected
files=sorted(p for p in (ROOT.parent/'review-pair-monitor-r2-20261201').glob('status-04*.json') if not p.name.endswith('-transport.json'))
shutil.copyfile(files[-1],ROOT/'operation-final-read.json')
result={'source':jar['source'],'tests':total,'raw_files_in_zip':len(manifest),'zip_hash_mismatches':bad,'java_source_files':names,'unexpected_jar_sources':unexpected,'jar':jar,'frontend_build':json.loads((ROOT/'frontend-build/exit.json').read_text()),'operational_snapshot_source':files[-1].as_posix(),'deployed':False}
(ROOT/'validation-result.json').write_bytes((json.dumps(result,indent=2)+'\n').encode());print(json.dumps({'tests':total,'zip_files':len(manifest),'source_java':len(names),'unexpected_delta':unexpected}))
