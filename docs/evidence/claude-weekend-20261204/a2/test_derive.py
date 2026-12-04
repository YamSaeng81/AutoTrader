"""derive.py 경계 시험 — 파일 전용. subprocess·socket 은 감사 훅으로 막는다."""
import copy
import json
import pathlib
import shutil
import sys
import tempfile
import unittest


def _guard(event, args):
    if event.startswith(('subprocess.', 'socket.', 'os.system', 'os.exec', 'os.spawn', 'os.posix_spawn')):
        raise RuntimeError('BLOCKED:' + event)


sys.addaudithook(_guard)
H = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(H))
import derive as d  # noqa: E402

REAL = d.main()
SCAN = json.loads((d.E / d.SCAN).read_bytes())
BOOT = d.ts(SCAN['backend']['started'])
READ = d.ts(SCAN['at'])
GRANT = d.ts(json.loads((d.E / d.GRANT_READ).read_bytes())['lease_granted']['at'])


def cont(rows):
    return d.scan_range(rows, BOOT, READ, BOOT, READ, 'container')


class Real(unittest.TestCase):
    def test_container_closed(self):
        c = REAL['scan'][1]
        self.assertEqual((c['rounds'], c['buy_signal'], c['buy_entry_rounds'], c['free_events'], c['same_h1_skip']),
                         (33, 0, 0, 0, 223))
        self.assertEqual(c['silent_tick_check']['reasons'], [])

    def test_after_grant(self):
        a = REAL['scan'][2]
        self.assertEqual((a['rounds'], a['buy_signal'], a['same_h1_skip'], a['input_block']['캔들부족_coin_events']),
                         (26, 0, 181, 26))

    def test_day_partial(self):
        x = REAL['scan'][0]
        self.assertEqual(x['buy_signal'], '미확정(부분 0)')
        self.assertEqual(x['rounds'], '미확정(부분 33)')

    def test_orders_partial_day(self):
        self.assertEqual([o['dyn94_new_order_rows'] for o in REAL['orders']], ['미확정(부분 0)'] * 3)
        self.assertEqual(REAL['orders'][0]['covered'], ['12-04 00:00:00', '12-04 16:23:43'])

    def test_orders_closed_inside_span(self):
        pts, why = d.order_span([(r, json.loads((d.E / r).read_bytes())) for r in d.INPUTS if r != d.SCAN])
        o = d.orders(pts, why, GRANT, pts[-1][0], 'x')
        self.assertEqual((o['dyn94_new_order_rows'], o['uncovered']), (0, []))

    def test_h1(self):
        self.assertFalse(REAL['h1']['h1_boundary_inside_window'])
        self.assertEqual(REAL['h1']['later_evals'][0]['watchlist_refreshed_before_s'], 1.387)


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.rows = copy.deepcopy(SCAN['dyn94_scans'])

    def test_missing_middle_round(self):
        del self.rows[10]
        c = cont(self.rows)
        self.assertIn('GAP_GE_2X', c['silent_tick_check']['reasons'])
        self.assertTrue(c['buy_signal'].startswith('미확정'))

    def test_head_room(self):
        c = cont(self.rows[1:])   # 첫 줄 14:19:09 = 기동+138초 ≥ 110
        self.assertIn('HEAD_ROOM', c['silent_tick_check']['reasons'])
        self.assertTrue(c['buy_entry_rounds'].startswith('미확정'))

    def test_tail_room(self):
        c = cont(self.rows[:-1])
        self.assertIn('TAIL_ROOM', c['silent_tick_check']['reasons'])

    def test_free_event_is_buy(self):
        self.rows[5]['watched'] = 9
        self.assertTrue(cont(self.rows)['buy_signal'].startswith('있음'))

    def test_gate_is_buy(self):
        self.rows[5]['metrics']['RANGE차단'] = 1
        self.rows[5]['metrics']['캔들미갱신'] -= 1
        self.assertEqual(cont(self.rows)['buy_signal'], '있음(관문 1, 칸 없는 사건 0)')

    def test_defect_row(self):
        self.rows[3]['metric_defects'] = {'HOLD': 'NULL'}
        self.assertIn('ROW_NOT_COMPLETE', cont(self.rows)['silent_tick_check']['reasons'])

    def test_partial_line(self):
        self.rows[3]['line_status'] = 'PARTIAL_LINE'
        self.assertTrue(cont(self.rows)['buy_signal'].startswith('미확정'))

    def test_order_count_change(self):
        reads = [(r, json.loads((d.E / r).read_bytes())) for r in d.INPUTS if r != d.SCAN]
        reads[-1][1]['db']['dyn_orders'] = 3
        pts, why = d.order_span(reads)
        o = d.orders(pts, why, GRANT, pts[-1][0], 'x')
        self.assertIn('DYN94_COUNT_CHANGED:2→3', o['dyn94_new_order_rows'])

    def test_epoch_change(self):
        reads = [(r, json.loads((d.E / r).read_bytes())) for r in d.INPUTS if r != d.SCAN]
        reads[0][1]['db']['started_epoch'] = 'x'
        pts, why = d.order_span(reads)
        self.assertIn('STARTED_EPOCH_CHANGED', why)

    def test_hash_mismatch(self):
        t = pathlib.Path(tempfile.mkdtemp())
        try:
            for r in d.INPUTS:
                (t / r).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(d.E / r, t / r)
            p = t / d.SCAN
            p.write_bytes(p.read_bytes() + b' ')
            with self.assertRaises(SystemExit) as e:
                d.main(t)
            self.assertIn('INPUT_HASH_MISMATCH', str(e.exception))
        finally:
            shutil.rmtree(t)


if __name__ == '__main__':
    unittest.main(verbosity=2)
