"""r8 에 11칸 실제 원천을 기존 scan_read 모양으로 넣었을 때(r9 어댑터 없이) 생기는 결과. 외부 호출 없음.
python -I -B -X utf8 runs/probe_r8_scan_read.py <r8 또는 r9 폴더> → JSON 출력"""
import copy, hashlib, json, pathlib, sys, tempfile
code = pathlib.Path(sys.argv[1]).resolve()
sys.path.insert(0, str(code))
import segments as sg
EVID = pathlib.Path(__file__).resolve().parent.parent.parent
doc = json.loads((EVID / 'review-r7-followup-20261204/scan-read11-result.json').read_bytes())
F = ('RANGE차단', '블랙스완차단', 'BTC급락차단', '손실쿨다운차단', '동일코인차단', 'WF미검증차단', '캔들부족', '캔들미갱신')
cases = {}
def go(d, shape):
    with tempfile.TemporaryDirectory() as t:
        raw = json.dumps(d, ensure_ascii=False).encode(); (pathlib.Path(t) / 'a.json').write_bytes(raw)
        item = {'path': 'a.json', 'sha256': hashlib.sha256(raw).hexdigest(), 'shape': shape, 'clock': 'server',
                'scan_parser_sha256': '373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e'}
        tl = {'target': 'DYNAMIC:94', 'window': ['2026-12-04T00:00:00+09:00', '2026-12-05T00:00:00+09:00'],
              'renew_rule': {'ttl_seconds': 90, 'renew_min_spacing_seconds': 30}, 'sources': [item]}
        r = sg.build_timeline(tl, pathlib.Path(t))
        seg = [s for s in r['segments'] if isinstance(s.get('scans'), dict)]
        return {'segment_sums': [{k: s['scans']['metric_sums'].get(k) for k in ('HOLD', 'RANGE차단', '캔들미갱신')} for s in seg],
                'overview_scans': r['scan']['scans'], 'ranges': 'ranges' in r['scan']}
shape = 'scan_read11' if 'scan_read11' in sg.SHAPES else 'scan_read'
d = copy.deepcopy(doc)
r = d['dyn94_scans'][3]
for k in F:
    r['metrics'].pop(k)
r['metric_defects'] = {k: 'TRUNCATED' for k in F}; r['line_status'] = 'PARTIAL_LINE'
c = d['scan_collection']['counts']; c['COMPLETE'] -= 1; c['PARTIAL_LINE'] += 1
cases['truncated_tail_row3'] = go(d, shape)
d = copy.deepcopy(doc); d['scan_parser_sha256'] = 'f' * 64
cases['parser_hash_changed'] = go(d, shape)
print(json.dumps({'code': code.name, 'shape': shape, 'cases': cases}, ensure_ascii=False, indent=1))
