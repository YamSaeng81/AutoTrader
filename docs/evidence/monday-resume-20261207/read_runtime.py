"""Reuse the reviewed read-only runtime query; retain Monday evidence separately."""
import json
import pathlib
import runpy

ROOT = pathlib.Path(__file__).resolve().parent
source = ROOT.parent / 'weekend-20261204/read_status.py'
module = runpy.run_path(str(source), run_name='monday_runtime_import')
control = module['m']['m']['control']
control.ROOT = ROOT

if __name__ == '__main__':
    raw = control.call(module['remote'], label='monday-runtime')
    (ROOT / 'runtime.json').write_bytes(raw)
    value = json.loads(raw)
    print(json.dumps({key: value.get(key) for key in
        ('at', 'source', 'backend', 'db', 'lease', 'processes',
         'heartbeat_age_seconds', 'hold', 'observer_error', 'weekend')},
        ensure_ascii=False))
