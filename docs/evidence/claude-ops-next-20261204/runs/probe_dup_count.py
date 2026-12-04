"""r8 의 같은 시각 중복 행 결측 회차 이중 계산 확인. python -I -B -X utf8 runs/probe_dup_count.py <코드 폴더>. 외부 호출 없음."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(sys.argv[1]).resolve()))
import segments as sg
T = sg.ts
w = {'kind': 'SCAN_LOG_WINDOW', 'at': T('2026-12-04T05:00:00Z'), 'first': T('2026-12-04T05:00:00Z'), 'last': T('2026-12-04T06:00:00Z'), 'src': 'a'}
row = lambda src: {'kind': 'SCAN', 'at': T('2026-12-04T05:30:00Z'), 'watched': 8, 'src': src, 'row': 0,
                   'metrics': {'HOLD': 1, 'SELL': 0, 'EMA200차단': 0, '캔들부족': 1, '캔들미갱신': 6}}
x = sg.scans_span({'start': T('2026-12-04T05:00:00Z'), 'end': T('2026-12-04T06:00:00Z')}, [w, row('a'), row('b')])
print(pathlib.Path(sys.argv[1]).name, '같은 시각 2행 → HOLD', x['metric_sums']['HOLD'])
