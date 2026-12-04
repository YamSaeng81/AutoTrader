"""Reviewed entry point: preserve submitted read11/parser, correct only local control discovery."""
import hashlib,json,pathlib,runpy,sys
R=pathlib.Path(__file__).resolve().parent
S=R.parent/'claude-r7-followup-20261204/scan-read11'
PINS={'read11.py':'1701068fd832aead3cf014c5d9166ef39acf5a14b41c187caeccf987bb43a599',
      'scan11.py':'373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e'}
def load():
    for n,h in PINS.items():
        if hashlib.sha256((S/n).read_bytes()).hexdigest()!=h:
            raise SystemExit('READ_SOURCE_CHANGED:'+n)
    sys.path.insert(0,str(R.parent/'ui-adopt-rollout-20261202'))
    m=runpy.run_path(str(S/'read11.py'),run_name='review_import')
    if m['EXPECTED_HEAD']!='bf2514f5a6cf79196c5ad65de667baf5ebd27497':
        raise SystemExit('HEAD_PIN_CHANGED')
    m['control'].ROOT=R
    return m
if __name__=='__main__':
    m=load()
    if sys.argv[1:]==['--check-only']:
        print(json.dumps({'import':'OK','source_hashes':'OK','head':m['EXPECTED_HEAD'],'remote_calls':0}))
    elif not sys.argv[1:]:
        raw=m['control'].call("import json,sys;exec(compile(json.load(sys.stdin)['code'],'readonly-input-sl','exec'))",
            json.dumps({'code':m['CODE']}).encode(),label='scan-read11')
        v=json.loads(raw)
        v['scan_parser_sha256']=PINS['scan11.py']
        (R/'scan-read11-result.json').write_text(json.dumps(v,ensure_ascii=False,indent=1),encoding='utf-8')
        print(json.dumps({'at':v['at'],'backend':v['backend'],'scan_collection':v['scan_collection'],
            'guards':v['guards'],'protection_counts':v['protection_counts'],'scan_rows':len(v['dyn94_scans'])},ensure_ascii=False))
    else:
        raise SystemExit('UNKNOWN_ARGUMENT')
