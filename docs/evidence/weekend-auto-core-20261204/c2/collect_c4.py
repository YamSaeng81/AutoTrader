import pathlib,json,subprocess,hashlib,xml.etree.ElementTree as E,zipfile,shutil
base=pathlib.Path(__file__).resolve().parent
root=pathlib.Path(json.loads((base/'H2_SCRATCH.json').read_text(encoding='utf-8'))['root'])
exit_info=json.loads((base/'C4_EXIT.json').read_text(encoding='utf-8'))
res=root/'web-api/build/test-results/test'
xmls=sorted(res.glob('TEST-*.xml'));counts={k:0 for k in ('tests','failures','errors','skipped')};failed=[]
for p in xmls:
 r=E.parse(p).getroot()
 for k in counts:counts[k]+=int(r.get(k,0))
 for t in r.findall('testcase'):
  for problem in list(t.findall('failure'))+list(t.findall('error')):
   failed.append(dict(classname=t.get('classname'),test=t.get('name'),message=problem.get('message')))
counts['successes']=counts['tests']-counts['failures']-counts['errors']-counts['skipped']
art=pathlib.Path('build/weekend-core-candidate-20261204').resolve();art.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(art/'test-results.zip','w',zipfile.ZIP_DEFLATED) as z:
 for p in xmls:z.write(p,p.name)
net=res/'NET-GUARD-summary.txt'
if net.exists():shutil.copyfile(net,base/'c4-net-guard.txt')
jars=[]
for p in (root/'web-api/build/libs').glob('*.jar'):
 target=art/p.name;shutil.copyfile(p,target)
 jars.append(dict(path=str(target),sha256=hashlib.sha256(target.read_bytes()).hexdigest(),bytes=target.stat().st_size))
rel='web-api/src/main/java/com/cryptoautotrader/api/service/DynamicTradingService.java'
report=dict(exit=exit_info,counts=counts,failures=failed,xml_files=len(xmls),
 source_pin=subprocess.check_output(['git','rev-parse','bf2514f5a']).decode().strip(),
 source_sha256=hashlib.sha256(subprocess.check_output(['git','show','bf2514f5a:'+rel])).hexdigest(),
 candidate_service_sha256=hashlib.sha256((root/rel).read_bytes()).hexdigest(),
 patch_sha256=hashlib.sha256((base/'rollback-protection.patch').read_bytes()).hexdigest(),
 jars=jars,xml_archive=dict(path=str(art/'test-results.zip'),sha256=hashlib.sha256((art/'test-results.zip').read_bytes()).hexdigest()),
 deployable=False,reason='C1 real user-direct/atomic handoff not implemented; image runtime digest absent; final failures must be reviewed')
(base/'C4_RESULT.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps({'counts':counts,'exit':exit_info['exit_code'],'failures':failed},indent=2,ensure_ascii=True))
