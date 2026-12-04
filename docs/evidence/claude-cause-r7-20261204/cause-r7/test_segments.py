"""r4 운용 구간 직접 경계 시험 — 합성 입력(Synthetic*)과 보존된 실제 12-03 원천(RealFiles)을 구분한다. python -I -X utf8 test_segments.py

외부 호출(subprocess·소켓)은 막는다. r3 집계기와의 바이트 대조(12-01·12-02)는 R3Parity 에 있다.
"""
import hashlib
import importlib.util
import json
import pathlib
import socket
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import segments as sg  # noqa: E402
import cause_summary as cs  # noqa: E402

U, C = sg.UNCOLLECTED, sg.UNCONFIRMED
T0 = 1796223600.0     # 2026-12-03 00:00:00 KST
BOOT_A = '0e517376-ed85-48b2-a19b-733e6a6a7372'
BOOT_B = 'faa56f35-eaa2-4078-8b7d-b069a052b366'
RULE = {'ttl_seconds': 90, 'renew_min_spacing_seconds': 30}


def tl(**k):
    d = {'target': 'DYNAMIC:94', 'renew_rule': RULE, 'window': ['2026-12-03T00:00:00+09:00', '2026-12-04T00:00:00+09:00'],
         'order_rows_retained_basis': 'synthetic'}
    d.update(k)
    return d


def pt(at, started=T0 - 3600, boot=BOOT_A, valid=None, rem=None, cnt=None, pid=None, orders=2, epoch='1796182967.594155',
       clock=sg.SERVER, runner=None, primary=True):
    p = sg._point('syn', at)
    p['at'] = at
    p['clock'] = clock
    p['started'], p['image'], p['boot'] = started, 'sha256:img', boot
    if valid is not None:
        p['lease'] = {'valid': valid, 'remaining_s': rem, 'renew_count': cnt, 'holder': None}
    p['dyn94'] = {'status': 'RUNNING', 'started_epoch': epoch, 'orders': orders}
    p['live203'] = {'status': 'RUNNING', 'orders': 0}
    if pid is not None:
        p['monitor'] = {'primary_pid': pid, 'watchdog_pid': pid + 1, 'phase': 'OBSERVING', 'primary_alive': primary,
                        'watchdog_alive': primary, 'runner_alive': runner, 'manifest': None, 'hold': None, 'final': None}
    return p


def grant(at, boot=BOOT_A, pid=10):
    return {'at': at, 'kind': 'LEASE_FIRST_GRANT', 'boot': boot, 'ttl': 90, 'monitor_pid': pid, 'src': 'syn'}


def seg_at(res, t):
    return [s for s in res['segments'] if s['start'] <= t < s['end']][0]


class SyntheticHandover(unittest.TestCase):
    def test_same_started_epoch_across_monitors_is_one_execution_no_new_orders(self):
        pts = [pt(T0 + 100, valid=True, rem=80, cnt=3, pid=10), pt(T0 + 5000, valid=True, rem=85, cnt=200, pid=20)]
        r = sg.compute(pts, [grant(T0 + 10, pid=10), grant(T0 + 4990, pid=20)], tl())
        self.assertTrue(r['totals']['dyn94_execution']['class'].startswith('SAME_EXECUTION_ACROSS_MONITORS'))
        self.assertEqual(r['totals']['dyn94_new_order_rows']['count'], 0)
        # 서로 다른 감시기(PID) 사이는 갱신 횟수 규칙으로 잇지 않는다
        self.assertEqual(seg_at(r, T0 + 3000)['lease'], 'UNOBSERVED_GAP')

    def test_lifetime_orders_are_not_new_orders_and_delta_only_between_points(self):
        r = sg.compute([pt(T0 + 100, orders=2), pt(T0 + 200, orders=3)], [], tl())
        self.assertEqual(r['totals']['dyn94_new_order_rows']['count'], 1)
        r = sg.compute([pt(T0 + 100, orders=2), pt(T0 + 200, orders=2, epoch='1796300000.0')], [], tl())
        self.assertTrue(str(r['totals']['dyn94_new_order_rows']).startswith(C))       # 실행이 바뀌면 차이를 새 주문으로 쓰지 않는다
        r = sg.compute([pt(T0 + 100), pt(T0 + 200)], [], tl(order_rows_retained_basis=None))
        self.assertTrue(str(r['totals']['dyn94_new_order_rows']).startswith(C))       # 행 보존 근거가 없으면 미확정
        self.assertEqual(sg.compute([], [], tl())['totals']['dyn94_new_order_rows'], U)


class SyntheticLease(unittest.TestCase):
    def test_no_lease_points_are_not_proven_and_not_chained(self):
        r = sg.compute([pt(T0 + 100, valid=False), pt(T0 + 400, valid=False), pt(T0 + 700, valid=False)], [], tl())
        s = seg_at(r, T0 + 200)
        self.assertEqual((s['lease'], s['lease_proven_seconds'], s['no_lease_points']), ('NO_LEASE_AT_POINTS', 0.0, 2))   # 마지막 관측점은 '관측 뒤' 구간의 시작
        self.assertEqual(r['totals']['lease_proven_seconds'], 0.0)

    def test_renewcount_rule_boundary(self):
        # 부여 t=0(횟수0, TTL90) → t=1000 관측. bound = floor((1000-0-90)/30) = 30
        for cnt, chained in ((30, False), (31, True)):
            r = sg.compute([pt(T0 + 1000, valid=True, rem=90, cnt=cnt, pid=10)], [grant(T0, pid=10)], tl())
            self.assertEqual(r['totals']['lease_proven_seconds'] == 1090.0, chained, cnt)
            if not chained:
                self.assertEqual(r['totals']['lease_proven_seconds'], 180.0)   # 각 기준점 [t, t+r] 만
                self.assertEqual(seg_at(r, T0 + 500)['lease'], 'UNOBSERVED_GAP')

    def test_count_decrease_or_regrant_breaks_chain(self):
        r = sg.compute([pt(T0 + 100, valid=True, rem=80, cnt=50, pid=10), pt(T0 + 2000, valid=True, rem=80, cnt=40, pid=10)], [], tl())
        self.assertEqual(r['totals']['lease_proven_seconds'], 160.0)
        r = sg.compute([pt(T0 + 100, valid=True, rem=80, cnt=3, pid=10), pt(T0 + 2000, valid=True, rem=80, cnt=500, pid=10)],
                       [grant(T0 + 1500, pid=10)], tl())
        self.assertLess(r['totals']['lease_proven_seconds'], 1900.0)   # 새 최초 부여 앞은 잇지 않는다

    def test_planned_restart_cuts_lease_and_boot_not_chained(self):
        s2 = T0 + 1000
        pts = [pt(T0 + 950, valid=True, rem=90, cnt=40, pid=10),
               pt(s2 + 50, started=s2, boot=BOOT_B, valid=False, pid=10), pt(s2 + 100, started=s2, boot=BOOT_B, valid=False, pid=10)]
        ev = [grant(T0 + 10, pid=10), {'at': s2 - 1, 'kind': 'PLANNED_RESTART_INTENT', 'src': 'intent', 'image': 'x', 'reason': 'r'}]
        r = sg.compute(pts, ev, tl())
        self.assertEqual(r['lease_proven'][0]['end'], s2)               # 남은 90초가 있어도 기동 시각에서 끝난다
        self.assertEqual(seg_at(r, s2 + 10)['container_planned'], 'PLANNED(intent)')
        self.assertEqual(seg_at(r, s2 + 60)['lease'], 'NO_LEASE_AT_POINTS')
        self.assertEqual(seg_at(r, s2 + 10)['boot'], BOOT_B)         # 새 boot 의 무임대 관측은 이전 boot 임대로 잇지 않는다
        self.assertEqual(r['totals']['container_starts_in_window'], 1)
        r2 = sg.compute(pts, ev[:1], tl())                               # 의도 원천이 없으면 계획이라고 쓰지 않는다
        self.assertEqual(seg_at(r2, s2 + 10)['container_planned'], C)

    def test_running_monitor_without_grant_is_not_effective(self):
        r = sg.compute([pt(T0 + 100, valid=False, pid=10), pt(T0 + 130, valid=False, pid=10)], [], tl())
        self.assertEqual(r['totals']['lease_proven_seconds'], 0.0)
        self.assertEqual(seg_at(r, T0 + 110)['monitors'][0]['phases'], ['OBSERVING'])

    def test_parent_runner_exit_does_not_end_monitor(self):
        pts = [pt(T0 + 100, valid=True, rem=90, cnt=2, pid=10, runner=False), pt(T0 + 400, valid=True, rem=90, cnt=12, pid=10, runner=False)]
        r = sg.compute(pts, [grant(T0 + 40, pid=10)], tl())
        s = seg_at(r, T0 + 200)
        self.assertEqual(s['lease'], 'LEASE_PROVEN')
        self.assertEqual((s['monitors'][0]['primary_alive'], s['monitors'][0]['runner_alive']), (['True'], ['False']))


class SyntheticMissing(unittest.TestCase):
    def test_unknown_clock_not_used_for_proof(self):
        r = sg.compute([pt(T0 + 100, valid=True, rem=90, cnt=5, pid=10, clock=None)], [], tl())
        self.assertEqual(r['totals']['lease_proven_seconds'], 0.0)
        self.assertEqual(r['unclocked_points'], ['syn'])

    def test_timestamps_without_zone_or_garbage_are_not_guessed(self):
        self.assertIsNone(sg.ts('2026-12-03T08:00:00'))
        self.assertIsNone(sg.ts('어제'))
        self.assertEqual(sg.ts('2026-12-03T04:01:19.729892716Z'), sg.ts('2026-12-03T13:01:19.729892+09:00'))

    def test_after_last_point_is_unobserved_not_zero_or_no_lease(self):
        r = sg.compute([pt(T0 + 100, valid=False)], [], tl())
        last = r['segments'][-1]
        self.assertEqual(last['lease'], 'UNOBSERVED_AFTER_LAST_POINT')
        self.assertIn('UNOBSERVED_AFTER_LAST_POINT', {n['lease'] for n in r['needed']})

    def test_stale_point_before_window_does_not_fill_window(self):
        r = sg.compute([pt(T0 - 5000, valid=True, rem=90, cnt=1, pid=10)], [], tl())
        self.assertEqual(r['totals']['lease_proven_seconds'], 0.0)
        self.assertEqual(r['totals']['observed_until_kst'], U)

    def test_night_sample_alert_semantics(self):
        doc = {'at': '2026-12-03T00:00:00+00:00', 'db': {'dyn94': 'RUNNING', 'dyn94_orders': 2, 'live203': 'RUNNING', 'live203_orders': 0},
               'alerts': ['DYN94_RUNNING_WITHOUT_VALID_LEASE'], 'input_guard': {'market': 'KRW-BLEND', 'timeframe': 'H1', 'status': 'UNKNOWN'}}
        p = sg.from_night_sample(doc, 's', 'DYNAMIC:94')[0][0]
        self.assertIs(p['lease']['valid'], False)
        self.assertEqual(p['input_guard']['status'], 'UNKNOWN')       # UNKNOWN 은 회복으로 바꾸지 않는다
        doc['db']['dyn94'] = 'STOPPED'
        self.assertIsNone(sg.from_night_sample(doc, 's', 'DYNAMIC:94')[0][0]['lease'])   # RUNNING 이 아니면 경보로 임대를 말하지 않는다

    def test_hash_mismatch_refused(self):
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, 'a.json').write_text('{"at": "2026-12-03T00:00:00+00:00"}', encoding='utf-8')
            bad = tl(sources=[{'path': 'a.json', 'sha256': '0' * 64, 'shape': 'read', 'clock': 'server'}])
            with self.assertRaisesRegex(RuntimeError, 'SOURCE_HASH_MISMATCH'):
                sg.build_timeline(bad, pathlib.Path(d))


def _load_r3():
    path = HERE.parent.parent / 'claude-execcheck-r5-20261203' / 'cause-r3' / 'cause_summary.py'
    spec = importlib.util.spec_from_file_location('cause_r3', path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m, hashlib.sha256(path.read_bytes()).hexdigest()


class R3Parity(unittest.TestCase):
    """timeline 이 없는 12-01·12-02 원천은 r3 와 JSON·표가 같아야 한다(과거 결과 불변)."""

    def test_20261201_and_20261202_identical_to_r3(self):
        r3, h = _load_r3()
        self.assertEqual(h, '46ff394f75760409a7fc45bcfcf862e3f22ee67d73345f95c3f4eb696b8a4da8')
        for day in ('20261201', '20261202'):
            src = HERE / ('sources-%s.json' % day)
            sources = json.loads(src.read_text(encoding='utf-8'))
            base = (src.parent / sources['base']).resolve()
            a, b = r3.build(sources, base), cs.build(sources, base)
            self.assertEqual(json.dumps(a, ensure_ascii=False, default=str), json.dumps(b, ensure_ascii=False, default=str), day)
            self.assertEqual(r3.to_markdown(a), cs.to_markdown(b), day)


class RealFiles(unittest.TestCase):
    """보존된 실제 12-03 원천(sources-20261203.json). 합성 결과로 대신하지 않는다."""

    @classmethod
    def setUpClass(cls):
        src = HERE / 'sources-20261203.json'
        sources = json.loads(src.read_text(encoding='utf-8'))
        cls.r = cs.build(sources, (src.parent / sources['base']).resolve())
        cls.t = cls.r['timeline']

    def test_two_planned_recreations_and_lease_proof(self):
        st = [s for s in self.t['container_starts'] if s['at'] >= T0]
        self.assertEqual([s['at_kst'] for s in st], ['12-03 13:01:19', '12-03 13:10:17'])
        self.assertTrue(all(s['planned'].startswith('PLANNED(') for s in st))
        self.assertEqual([(iv['start_kst'], iv['end_kst']) for iv in self.t['lease_proven']],
                         [('12-03 08:19:05', '12-03 10:49:02'), ('12-03 13:20:14', '12-03 13:22:48')])

    def test_handover_same_execution_no_new_orders(self):
        tt = self.t['totals']
        self.assertEqual(tt['dyn94_execution']['started_epoch'], '1796182967.594155')
        self.assertTrue(tt['dyn94_execution']['class'].startswith('SAME_EXECUTION_ACROSS_MONITORS'))
        self.assertEqual(tt['dyn94_new_order_rows']['count'], 0)

    def test_gaps_and_no_lease_not_counted_or_called_strategy(self):
        kinds = {s['lease'] for s in self.t['segments']}
        self.assertTrue({'NO_LEASE_AT_POINTS', 'UNOBSERVED_GAP', 'LEASE_STATE_NOT_IN_POINTS', 'UNOBSERVED_AFTER_LAST_POINT'} <= kinds)
        for s in self.t['segments']:
            if s['lease'] != 'LEASE_PROVEN' and s['lease'] != 'LEASE_PROVEN_PARTIAL':
                self.assertEqual(s['lease_proven_seconds'], 0.0)

    def test_evaluations_stay_uncollected_and_not_combined(self):
        for s in self.r['sessions']:
            self.assertEqual(s['evaluations']['total'], U)   # 12-03 판단 원천(strategy_log) 없음
        self.assertTrue(self.r['combined']['evaluations'].startswith('합산하지 않음'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
