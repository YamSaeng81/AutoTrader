import json,pathlib,shutil,xml.etree.ElementTree as E,re
out=pathlib.Path('docs/evidence/weekend-auto-core-20261204/c2');root=pathlib.Path(json.loads((out/'H2_SCRATCH.json').read_text(encoding='utf-8'))['root']);res=root/'web-api/build/test-results/test'
for name,target in [('TEST-com.cryptoautotrader.api.service.WeekendProtectionRecoveryProbeTest.xml','h2-candidate.xml'),('NET-GUARD-summary.txt','h2-candidate-net-guard.txt')]:shutil.copyfile(res/name,out/target)
r=E.parse(res/'TEST-com.cryptoautotrader.api.service.WeekendProtectionRecoveryProbeTest.xml').getroot();print(json.dumps(r.attrib,ensure_ascii=True))
p=root/'web-api/src/test/java/com/cryptoautotrader/api/service/WeekendProtectionRecoveryProbeTest.java';s=p.read_text(encoding='utf-8');limit=s.index('    @Test\n    void recoveredFailedSellMustRetainRecrossProtection')
prefix,tail=s[:limit],s[limit:]
# Remove inherited copied test bodies; keep fixture helpers. Avoid repeating them
# beside the original class during the final suite.
pattern=re.compile(r'    @Test\s+(?:@[^\n]+\s+)*void\s+[^\s(]+\s*\([^)]*\)\s*\{')
while True:
 m=pattern.search(prefix)
 if not m:break
 level=1;i=m.end()
 tokens=re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/|[{}]',re.S)
 for t in tokens.finditer(prefix,i):
  if t.group()=='{':level+=1
  elif t.group()=='}':level-=1
  if level==0:
   prefix=prefix[:m.start()]+prefix[t.end():];break
 else:raise RuntimeError('TEST_BODY_SCAN_FAILED')
s=prefix+tail
assert s.count('@Test')==3,s.count('@Test')
p.write_text(s,encoding='utf-8');(out/p.name).write_text(s,encoding='utf-8')
