"""Independent byte and JUnit receipt checks; never runs builds or networking."""
import base64, hashlib, json, pathlib, zipfile, xml.etree.ElementTree as ET
ROOT=pathlib.Path(__file__).resolve().parent
CORE=ROOT/'candidate-evidence'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def verify():
    receipt=json.loads((CORE/'c2/C4_CANDIDATE_FULL_RESULT.json').read_bytes())
    checked=[]
    for item in receipt['candidate_patch_stack']+[receipt['xml_zip'],receipt['build_log'],receipt['gradle_html_report']]+receipt['network_guards']:
        path=CORE/'c2'/item['path']
        actual=sha(path.read_bytes())
        assert actual==item['sha256'], (item['path'],actual,item['sha256'])
        checked.append({'path':item['path'],'sha256':actual})
    totals=dict(tests=0,failures=0,errors=0,skipped=0,suites=0)
    with zipfile.ZipFile(CORE/'c2'/receipt['xml_zip']['path']) as z:
        for name in z.namelist():
            if not name.endswith('.xml'):continue
            node=ET.fromstring(z.read(name))
            if node.tag!='testsuite':continue
            totals['suites']+=1
            for key in ('tests','failures','errors','skipped'):totals[key]+=int(node.get(key,'0'))
    assert totals==receipt['junit_xml_totals'],totals
    evidence=json.loads((ROOT/'weekend-saved.json').read_bytes())
    pinned='7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7'
    item=evidence['raw_files']['pair94-cont-20261203-r1/handover-consumed.json']
    raw=base64.b64decode(item['base64'],validate=True)
    assert sha(raw)==item['sha256']==pinned
    target=ROOT/'predecessor-handover-consumed.raw.json'
    if target.exists():assert target.read_bytes()==raw
    else:target.write_bytes(raw)
    result={'candidate_receipt_sha256':sha((CORE/'c2/C4_CANDIDATE_FULL_RESULT.json').read_bytes()),
        'artifact_checks':checked,'xml_totals':totals,'non_skipped':totals['tests']-totals['skipped'],
        'predecessor_sha256':pinned,'predecessor_exact_bytes_recovered':True,
        'new_test_runs':0,'new_builds':0,'deployment':0,
        'limits':['historical byte recovery does not establish a current handover gate',
                  'candidate complete-stack tests do not accept unresolved duplicate-position semantics',
                  'old failed runs remain failed; skipped tests remain skipped']}
    (ROOT/'verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
if __name__=='__main__':verify()
