"""Preserve the completed failed full run before any targeted rerun."""
import hashlib,json,pathlib,xml.etree.ElementTree as ET,zipfile
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/cat-eval-attempt-1207')
P=R.parent/'evaluation-attempt-r5-20261207'
receipt=json.loads((P/'full-result.json').read_bytes())
bad=[]
with zipfile.ZipFile(R/'failed-full-53a2f6f8.zip','x',zipfile.ZIP_DEFLATED) as z:
    for item in receipt['xml_files']:
        p=W/item['path'];raw=p.read_bytes()
        assert hashlib.sha256(raw).hexdigest()==item['sha256']
        z.writestr(item['path'],raw)
        x=ET.fromstring(raw)
        for case in x.findall('testcase'):
            fail=case.find('failure')
            if fail is not None:
                bad.append({'suite':x.get('name'),'case':case.get('name'),'failure':fail.get('message'),
                            'trace':(fail.text or '')[:1600]})
        if int(x.get('failures','0')):
            text=x.findtext('system-out') or ''
            (R/(x.get('name')+'.output.txt')).write_text(text,encoding='utf-8')
(R/'failures.json').write_text(json.dumps(bad,indent=2)+'\n',encoding='utf-8')
print(json.dumps(bad,indent=2))
