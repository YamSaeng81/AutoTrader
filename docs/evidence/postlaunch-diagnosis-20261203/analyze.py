import base64, hashlib, json, pathlib
R=pathlib.Path(__file__).resolve().parent
v=json.loads((R/'diagnosis-r3-read-051525315311Z.json').read_bytes())
for name,r in v['reports'].items():
    b=base64.b64decode(r['base64'],validate=True)
    assert hashlib.sha256(b).hexdigest()==r['sha256']
    if name in ['20261203-1000.txt','sid203-ledger-20261203.txt']:
        print(name);print(b.decode('utf-8'))
for job,r in v['lease_records'].items():
    rows=r['rows'];ok=[x for x in rows if x.get('ok') is True]
    print(json.dumps({'job':job,'rows':len(rows),'ok':len(ok),'first':rows[0] if rows else None,'last':rows[-1] if rows else None,
        'max_success_gap_seconds':max([b['at']-a['at'] for a,b in zip(ok,ok[1:])],default=None)},ensure_ascii=False))
