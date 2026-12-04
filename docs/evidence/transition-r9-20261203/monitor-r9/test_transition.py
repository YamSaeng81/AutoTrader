"""monitor-r9 계획 배포 전환(transition) 시험 — 외부 호출 0. python -I -B -X utf8 test_transition.py

실제 cr.main(설정·manifest·run-once·핀·전환 판정·소비 표지) → cr.run → cm.main(감시기, mode=adopt+전환 사양) /
cm.watchdog(보조 감시) → lease_keeper(최초 부여 직전 transition.pregrant) 를 test_admission 의 결정적 시뮬레이터로 연결한다.
체인은 같은 대역에서 실제로 만든다: 원점 adopt 인수 → 계획 재기동 HOLD → 실제 handover(r8a 코드 바이트 그대로) → OBSERVING →
두 번째 계획 재기동 HOLD. 전환 기록은 그 실제 파일을 읽어 만든다(총괄 역할). DB·계좌·임대 API·docker 핀·/proc 은 대역이며 값은 합성이다.
**이 시험의 HOLD 뒤 파일 모양은 합성이다. 실제 HOLD 뒤 운영 바이트 확정은 총괄 몫이다.**

시계: 시뮬레이터는 base.utc 를 가상 시계로 바꾼다(test_handover). pair_monitor.block_entries 의 차단 파일 이름 시각도 같은
가상 시계로 맞춘다(운영에서는 둘 다 실제 벽시계). 거절 시험은 실패 조건 목록이 정확히 그 항목인지, 임대·제어 POST 0 인지,
기존 잠금·차단·원점·이전 배치 파일 바이트가 그대로인지 본다.
"""
import datetime
import json
import os
import pathlib
import sys
import threading
import types
import unittest
from decimal import Decimal as D
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_admission as ta  # noqa: E402
import test_cont as tc  # noqa: E402
import test_adopt as tadopt  # noqa: E402
import test_handover as th  # noqa: E402
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402
import handover as ho  # noqa: E402
import transition as tr  # noqa: E402
import lease_keeper as lk  # noqa: E402

ORIGIN, HAND = th.CUR, th.NEXT                       # 원점 adopt, 인계(handover) 배치
S1, S2, S3 = 'pair94-cont-20261204-r1', 'pair94-cont-20261204-r2', 'pair94-cont-20261204-r3'
NEW3_BE_IMAGE = 'sha256:' + 'd4' * 32
NEW3_BE_AT = '2026-12-04T05:00:00.123456789Z'
NEW3_BOOT = '88888888-3333-4444-8555-666666666666'
kst, canonical, sha = th.kst, th.canonical, th.sha
RUNNER_REFUSED = 'TRANSITION_PRECONDITION_FAILED'


class TransitionBase(th.HandoverBase):
    def setUp(self):
        super().setUp()
        clock = self.clock

        class SimDT(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.datetime.fromtimestamp(clock.wall(), tz)
        self.saved_dt = base.datetime
        base.datetime = types.SimpleNamespace(datetime=SimDT, timezone=datetime.timezone, timedelta=datetime.timedelta)
        self.saved_tr_pid = tr.ho.pid_state

    def tearDown(self):
        base.datetime = self.saved_dt
        super().tearDown()

    # ── 체인: 원점 adopt HOLD → handover → OBSERVING → 두 번째 계획 재기동 HOLD ──
    def prepare_chain(self, pins_only=False, runner_records=False):
        self.prepare()                                            # 원점(ORIGIN) adopt → 계획 HOLD
        self.origin = self.cur
        root, ap = self.make_succ(HAND)
        self.launch_handover(root, ap)                            # 실제 r8a handover(코드 바이트 동일)
        self.assertEqual(self.phase(), 'OBSERVING', self.events[-12:])
        ph = json.loads((root / '01-DYNAMIC-94' / 'phase.json').read_text())
        self.alive = {int((root / 'pid.txt').read_text()), ph['observer_pid'], ph['watchdog_pid']}
        self.pins['backend'] = dict(self.pins['backend'], image=th.NEW2_BE_IMAGE, started_at=th.NEW2_BE_AT)
        if not pins_only:
            self.lease.boot, self.lease.granted = th.NEW2_BOOT, False
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None,
                     max_seconds=1800)
        self.lease.boot, self.lease.granted = th.NEW2_BOOT, False
        self.alive, self.others, self.monitor_others = set(), [], []
        self.pred, self.pred_out = root, root / '01-DYNAMIC-94' / 'observer-output'
        h = json.loads((self.pred_out / 'hold.json').read_text())
        self.assertIn(h['reason'], tr.PLANNED_HOLD_REASONS)
        if runner_records:
            pid = int((root / 'pid.txt').read_text())
            base.record(self.dir / 'blocks' / ('BLOCKED-RUNNER-%d.json' % pid), {'reason': ho.RUNNER_BLOCK_REASON})
            base.record(root / 'error.json', dict(ho.RUNNER_ERROR))
        self.clock.t += 120
        cr.STATE['lock_owned'] = False
        self.base_events = len(self.events)
        return h

    def build_trans(self, succ, pin, pred=None, block_listing=None):
        pred = pred or self.pred
        origin = self.origin
        folder = pred / '01-DYNAMIC-94'
        out = folder / 'observer-output'
        hold = json.loads((out / 'hold.json').read_text())
        hold_at = datetime.datetime.fromisoformat(hold['at']).timestamp()
        ph = json.loads((folder / 'phase.json').read_text())
        opt = lambda p: sha(p.read_bytes()) if p.exists() else None   # noqa: E731
        hfile = lambda n: sha((pred / n).read_bytes()) if (pred / n).exists() else '0' * 64   # noqa: E731
        return {'schema': tr.RECORD_SCHEMA,
                'origin': {'batch': origin.name, 'run_config_sha256': sha((origin / 'run-config.json').read_bytes())},
                'predecessor': {'batch': pred.name, 'runner_pid': int((pred / 'pid.txt').read_text()),
                                'observer_pid': ph['observer_pid'], 'watchdog_pid': ph['watchdog_pid'],
                                'run_config_sha256': sha((pred / 'run-config.json').read_bytes()),
                                'observer_config_sha256': sha((folder / 'observer-config.json').read_bytes()),
                                'handover_record_sha256': hfile(ho.RECORD), 'handover_approval_sha256': hfile(ho.APPROVAL_COPY),
                                'handover_consumed_sha256': hfile(ho.CONSUMED)},
                'execution': {'session': {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'},
                              'started_at_kst': tadopt.USER_STARTED_KST, 'started_epoch': tadopt.USER_STARTED_TXT,
                              'dyn94_order_ids': sorted(o['id'] for o in self.w.t['orders'])},
                'deploy': {'window': {'begin_kst': kst(hold_at - 600), 'end_kst': kst(hold_at + 600)}},
                'hold': {'reason': hold['reason'], 'at': hold['at'], 'hold_sha256': sha((out / 'hold.json').read_bytes()),
                         'error_sha256': sha((out / 'error.json').read_bytes()), 'watchdog_held_sha256': opt(out / 'watchdog-held.json'),
                         'root_error_sha256': opt(pred / 'error.json')},
                'block_dir': block_listing if block_listing is not None else ho.listing(self.dir / 'blocks'),
                'successor': {'batch': succ, 'review_pin': pin}}

    def make_trans(self, name, rec_mut=None, ap_mut=None, pred=None, be=(th.NEW2_BE_IMAGE, th.NEW2_BE_AT), boot=th.NEW2_BOOT,
                   block_listing=None, record_sha=None, cfg_mut=None):
        pred = pred or self.pred
        root = self.dir / name
        root.mkdir()
        for n in cr.SOURCES:
            (root / n).write_bytes((HERE / n).read_bytes())
        raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: sha((HERE / n).read_bytes()) for n in cr.SOURCES}))
        (root / cr.MANIFEST).write_bytes(raw)
        pin = sha(raw)
        rec = self.build_trans(name, pin, pred=pred, block_listing=block_listing)
        if rec_mut:
            rec_mut(rec)
        rec_raw = canonical(rec)
        (root / tr.RECORD).write_bytes(rec_raw)
        cfg = {'batch_name': name, 'mode': 'transition', 'predecessor': pred.name, 'interval_budget': '11027.50',
               'live203_reserve': '20050', 'no_decision_grace_seconds': 4200, 'backend_started_at': be[1],
               'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True,
               'lease': dict(ta.LEASE, accepted_product_boot_id=boot, review_pin=pin),
               'backend_image': be[0], 'frontend_image': ta.FE_IMAGE, 'transition': {'record_sha256': record_sha or sha(rec_raw)}}
        if cfg_mut:
            cfg_mut(cfg)
        (root / 'run-config.json').write_text(json.dumps(cfg))
        now = self.clock.wall()
        ap = {'schema': tr.APPROVAL_SCHEMA, 'transition_record_sha256': sha(rec_raw), 'predecessor_batch': pred.name,
              'successor_batch': name, 'approver_statement': '계획 배포 뒤 전환 기록을 확인하고 1회 전환을 승인(합성 시험값)',
              'approved_at_kst': kst(now - 60), 'expires_at_kst': kst(now + 1800), 'nonce': 'tnonce-' + name[-2:] + '-0001'}
        if ap_mut:
            ap_mut(ap, rec)
        ap_path = self.dir / 'approvals' / (name + '.json')
        ap_path.write_bytes(canonical(ap))
        return root, ap_path

    # ── 실행·관측 ─────────────────────────────────────────────────────
    def snapshot(self):
        out = {}
        for top in (self.dir / 'blocks', self.origin, self.pred):
            for p in sorted(top.rglob('*')):
                if p.is_file():
                    out[str(p.relative_to(self.dir))] = sha(p.read_bytes())
        return out

    def refuse_t(self, root, ap, expect, msg=RUNNER_REFUSED):
        snap = self.snapshot()
        base.SLEEP = self.clock.sleep
        cr.STATE['lock_owned'] = False
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, transition_approval=str(ap))
        self.assertEqual(str(e.exception), msg)
        self.assertEqual(self.new_posts(), [])                       # 임대·제어 POST 0
        self.assertEqual(self.snapshot(), snap)                      # 잠금·차단·원점·이전 배치 바이트 불변
        self.assertFalse((root / '01-DYNAMIC-94').exists())
        self.assertFalse(cr.STATE['lock_owned'])
        hist = json.loads((root / 'history.json').read_text())
        if expect is not None:
            self.assertEqual(sorted(k for k, v in hist['checks'].items() if not v), sorted(expect), hist.get('record_problem'))
        return hist

    def launch_transition(self, root, ap, seconds=900, until_observing=True):
        sim = ta.Sim(self.clock)
        self.sim = sim
        base.SLEEP = sim.sleep
        self.procs = {}

        def spawn(args, **kw):
            path = args[-1]
            if '--watchdog' in args:
                self.procs['watchdog'] = ta.FakeProc(sim, lambda: cm.watchdog(path, max_loops=self.WATCHDOG_LOOPS))
                return self.procs['watchdog']
            self.procs['observer'] = ta.FakeProc(sim, lambda: cm.main(path, max_loops=self.OBSERVER_LOOPS))
            return self.procs['observer']
        cr.SPAWN = spawn
        self.root, self.folder = root, root / '01-DYNAMIC-94'
        self.out = self.folder / 'observer-output'
        self.runner = ta.FakeProc(sim, lambda: cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir,
                                                       transition_approval=str(ap)))
        sim.run(until=lambda: self.runner.rc is not None or (until_observing and self.phase() == 'OBSERVING'), max_seconds=seconds)
        return self.runner

    def assert_pregrant_hold_t(self, check_names):
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None,
                     max_seconds=900)
        h = self.hold()
        self.assertIsNotNone(h, self.events[-12:])
        self.assertEqual(h['reason'], 'LEASE_HALTED_HANDOVER_PREGRANT_REFUSED')   # lease_keeper 코드 그대로(변경 0)
        self.assertEqual(self.new_posts(), [])
        self.assertFalse(self.lease.granted)
        self.assertFalse((self.out / lk.GRANTED_FILE).exists())
        codes = [json.loads(x).get('code') for x in (self.out / 'lease.jsonl').read_text().splitlines()]
        refused = [c for c in codes if c and c.startswith('HANDOVER_PREGRANT_REFUSED:')]
        self.assertEqual(len(refused), 1, codes)
        self.assertEqual(sorted(refused[0].split(':', 1)[1].split(',')), sorted(check_names))
        self.assertEqual(str(self.runner.exc), 'TRANSITION_NOT_ADMITTED')

    def accept(self, name=S1, **kw):
        blocks_before = ho.listing(self.dir / 'blocks')
        hist_before = {k: v for k, v in self.snapshot().items() if not k.startswith('blocks')}
        root, ap = self.make_trans(name, **kw)
        self.launch_transition(root, ap)
        self.assertEqual(self.phase(), 'OBSERVING', self.events[-12:])
        self.assertEqual(self.new_posts(), ['LEASE_POST'])           # 최초 부여 1회, 제어 POST 0
        self.assertTrue(json.loads((self.out / lk.GRANTED_FILE).read_text())['first_grant'])
        after = ho.listing(self.dir / 'blocks')
        for k, v in blocks_before.items():
            self.assertEqual(after[k], v)                            # RUN-LOCK·ADOPT·BLOCKED·HANDOVER 바이트 그대로
        new = sorted(set(after) - set(blocks_before))
        self.assertEqual(len(new), 2)
        self.assertTrue(new[0].startswith('TRANSITION-APPROVAL-') and new[1] == 'TRANSITION-%s-DYNAMIC-94-%s' % (
            self.pred.name, tadopt.USER_STARTED_TXT), new)
        self.assertEqual({k: v for k, v in self.snapshot().items() if not k.startswith('blocks')}, hist_before)
        mcfg = json.loads((self.folder / 'observer-config.json').read_text())
        self.assertEqual(mcfg['mode'], 'adopt')
        self.assertNotIn('handover', mcfg)
        self.assertEqual(set(mcfg['transition']), tr.SPEC_KEYS)
        self.assertEqual(mcfg['adopt_expected_started_at'], tadopt.USER_STARTED_KST)
        self.assertEqual((root / tr.APPROVAL_COPY).read_bytes(), ap.read_bytes())
        return root, ap


# ── 1. 정상 단일 전환 ──────────────────────────────────────────────────

class Normal(TransitionBase):
    def test_single_transition_boot_change(self):
        self.prepare_chain()
        root, _ = self.accept()
        n = len(self.lease_posts())
        self.proceed(300)
        self.assertGreaterEqual(len(self.lease_posts()) - n, 8)      # 이후 정상 갱신
        self.assertEqual(self.control_posts(), [])
        self.assertIsNone(self.hold())

    def test_single_transition_pin_changed_first(self):
        h = self.prepare_chain(pins_only=True)
        self.assertEqual(h['reason'], 'PIN_CHANGED')
        self.accept()

    def test_single_transition_runner_recorded_hold(self):
        self.prepare_chain(runner_records=True)
        self.accept()

    def test_guard_after_transition_sends_recorded_started_at(self):
        self.prepare_chain()
        self.accept()
        self.w.foreign['foreign_active'] = 1
        self.proceed(200)
        self.assertEqual(self.raw_control_posts()[:1],
                         ['POST ' + base.STOP + '?expectedStartedAt=2026-12-02T12%3A42%3A47.594155%2B09%3A00'])


# ── 2. 총괄 반례 3건(probe.py) — 실제 러너에서 거절 ──────────────────────

class Counterexamples(TransitionBase):
    def deny(self, pid_set):
        def pid_state(pid, proc=None):
            if pid in pid_set:
                raise PermissionError('/proc/%d/cmdline' % pid)    # 권한 오류 = 확인 불가(부재 아님)
            return 'dead'
        ho.pid_state = pid_state

    def test_1_predecessor_proc_permission_error_is_not_absence(self):
        self.prepare_chain()
        ph = json.loads((self.pred / '01-DYNAMIC-94' / 'phase.json').read_text())
        root, ap = self.make_trans(S1)
        self.deny({ph['observer_pid']})
        self.refuse_t(root, ap, ['predecessor_processes_proven_dead'])

    def test_1b_origin_proc_permission_error_is_not_absence(self):
        self.prepare_chain()
        ph = json.loads((self.origin / '01-DYNAMIC-94' / 'phase.json').read_text())
        root, ap = self.make_trans(S1)
        self.deny({ph['watchdog_pid']})
        self.refuse_t(root, ap, ['origin_processes_proven_dead'])

    def test_1c_real_pid_state_raises_on_permission_error(self):
        class P:
            def __init__(self, err):
                self.err = err

            def __truediv__(self, other):
                return self

            def read_bytes(self):
                raise self.err
        ho.pid_state = self.saved_ho['pid_state']                  # 실제 r8a 함수
        self.assertEqual(ho.pid_state(123, proc=P(FileNotFoundError())), 'dead')
        with self.assertRaises(PermissionError):
            ho.pid_state(123, proc=P(PermissionError()))
        with self.assertRaises(OSError):
            ho.pid_state(123, proc=P(OSError(5, 'EIO')))
        ho.pid_state = lambda pid, proc=None: 'weird'
        with self.assertRaises(RuntimeError):
            tr.proven_not_control(123)

    def test_2_historical_approval_contradicts_record_and_successor(self):
        """probe bad_approval 과 같은 변조: 승인 사본을 다른 기록·다른 후속으로 바꾸고 표지 이름·본문까지 그 해시로 맞춘다."""
        self.prepare_chain()
        blocks = self.dir / 'blocks'
        old_raw = (self.pred / ho.APPROVAL_COPY).read_bytes()
        ap = json.loads(old_raw)
        ap.update(handover_record_sha256='0' * 64, successor_batch='pair94-cont-20261203-r9')
        new_raw = canonical(ap)
        (self.pred / ho.APPROVAL_COPY).write_bytes(new_raw)
        hname = 'HANDOVER-%s-DYNAMIC-94-%s' % (ORIGIN, tadopt.USER_STARTED_TXT)
        body = json.loads((blocks / hname).read_text())
        (blocks / ('HANDOVER-APPROVAL-' + sha(old_raw))).unlink()
        body['approval_sha256'] = sha(new_raw)
        braw = (json.dumps(body, sort_keys=True) + '\n').encode('ascii')
        (blocks / hname).write_bytes(braw)
        (blocks / ('HANDOVER-APPROVAL-' + sha(new_raw))).write_bytes(braw)
        root, apath = self.make_trans(S1)                           # 새 기록은 변조된 바이트 해시를 그대로 묶는다
        self.refuse_t(root, apath, ['handover_approval_linked', 'handover_consumed_linked', 'historical_blocks_unchanged',
                                    'predecessor_granted_after_handover', 'new_blocks_linked_to_predecessor_hold',
                                    'adopt_marker_is_execution'])

    def test_2b_approval_semantics_only_successor_wrong(self):
        self.prepare_chain()
        self._rewrite_json(self.pred / ho.APPROVAL_COPY, lambda a: a.update(successor_batch=S3))
        root, ap = self.make_trans(S1)
        self.refuse_t(root, ap, ['handover_approval_linked', 'handover_consumed_linked', 'historical_blocks_unchanged',
                                 'predecessor_granted_after_handover', 'new_blocks_linked_to_predecessor_hold',
                                 'adopt_marker_is_execution'])

    def test_2c_approval_before_origin_hold(self):
        self.prepare_chain()
        hrec = json.loads((self.pred / ho.RECORD).read_text())
        before = kst(datetime.datetime.fromisoformat(hrec['hold']['at']).timestamp() - 30)
        self._rewrite_json(self.pred / ho.APPROVAL_COPY, lambda a: a.update(approved_at_kst=before))
        root, ap = self.make_trans(S1)
        hist = self.refuse_t(root, ap, None)
        self.assertFalse(hist['checks']['handover_approval_linked'])

    def _rewrite_json(self, p, fn):
        doc = json.loads(p.read_text())
        fn(doc)
        p.write_bytes(canonical(doc))

    def consumed_tamper(self, fn):
        self.prepare_chain()
        p = self.pred / ho.CONSUMED
        doc = json.loads(p.read_text())
        doc = fn(doc)
        base.record(p, doc) if isinstance(doc, dict) else p.write_bytes(doc)
        root, ap = self.make_trans(S1)
        return self.refuse_t(root, ap, None)

    def assert_consumed_refused(self, hist):
        failed = sorted(k for k, v in hist['checks'].items() if not v)
        self.assertIn('handover_consumed_linked', failed)
        self.assertTrue(set(failed) <= {'handover_consumed_linked', 'historical_blocks_unchanged', 'adopt_marker_is_execution',
                                        'predecessor_granted_after_handover', 'new_blocks_linked_to_predecessor_hold'}, failed)

    def test_3_consumed_record_no_semantic_binding(self):
        self.assert_consumed_refused(self.consumed_tamper(lambda d: {'markers': ['wrong']}))

    def test_3b_consumed_wrong_block_list(self):
        def f(d):
            d['spec']['block_dir_expected']['BLOCKED-DYNAMIC-94-20261203T000000000000Z.json'] = '1' * 64
            return d
        self.assert_consumed_refused(self.consumed_tamper(f))

    def test_3c_consumed_markers_swapped(self):
        self.assert_consumed_refused(self.consumed_tamper(lambda d: dict(d, markers=d['markers'][::-1])))

    def test_3d_consumed_wrong_record_root_or_batch(self):
        def f(d):
            d['spec']['batch_root'] = d['spec']['batch_root'].replace(HAND, S3)
            return d
        self.assert_consumed_refused(self.consumed_tamper(f))

    def test_3e_consumed_time_outside_approval(self):
        def f(d):
            d['at'] = datetime.datetime.fromtimestamp(self.clock.wall() + 7200, datetime.timezone.utc).isoformat()
            return d
        self.assert_consumed_refused(self.consumed_tamper(f))

    def test_3f_consumed_spec_not_what_handover_monitor_used(self):
        """소비 기록 자체는 일관되지만 이전 감시 설정의 인계 사양과 다르다(record_sha 만 다른 사양)."""
        def f(d):
            d['spec']['predecessor_root'] = d['spec']['predecessor_root'] + '-x'
            return d
        self.assert_consumed_refused(self.consumed_tamper(f))

    def test_3g_marker_body_pid_mismatch(self):
        self.prepare_chain()
        blocks = self.dir / 'blocks'
        hname = 'HANDOVER-%s-DYNAMIC-94-%s' % (ORIGIN, tadopt.USER_STARTED_TXT)
        aname = [n for n in os.listdir(blocks) if n.startswith('HANDOVER-APPROVAL-')][0]
        body = json.loads((blocks / hname).read_text())
        body['pid'] = body['pid'] + 1
        braw = (json.dumps(body, sort_keys=True) + '\n').encode('ascii')
        (blocks / hname).write_bytes(braw)
        (blocks / aname).write_bytes(braw)
        root, ap = self.make_trans(S1)
        hist = self.refuse_t(root, ap, None)
        self.assert_consumed_refused(hist)


# ── 3. 승인 재사용·동시 소비·소비 후 실패 ───────────────────────────────

class RaceRepeatFailure(TransitionBase):
    def test_same_approval_other_successor_refused(self):
        self.prepare_chain()
        _, ap = self.make_trans(S1)
        root2, _ = self.make_trans(S2)
        self.refuse_t(root2, ap, ['approval_bound_to_record'])

    def test_approval_for_other_predecessor_refused(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1, ap_mut=lambda a, r: a.update(predecessor_batch=ORIGIN))
        self.refuse_t(root, ap, ['approval_bound_to_record'])

    def test_two_concurrent_runs_one_wins(self):
        self.prepare_chain()
        r1, a1 = self.make_trans(S1)
        r2, a2 = self.make_trans(S2)
        barrier = threading.Barrier(2, timeout=30)
        real = tr.consume
        reached, errors = [], []

        def consume(*a, **k):
            barrier.wait()
            return real(*a, **k)

        def stub_run(cfg, folder, block_dir, baseline, expected, spec):
            reached.append(cfg['batch_name'])
            return {}
        base.SLEEP = self.clock.sleep

        def go(root, ap):
            try:
                cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, transition_approval=str(ap))
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
        with patch.object(tr, 'consume', consume), patch.object(cr, 'run', stub_run):
            ts = [threading.Thread(target=go, args=x) for x in ((r1, a1), (r2, a2))]
            [t.start() for t in ts]
            [t.join(60) for t in ts]
        self.assertEqual(len(reached), 1, (reached, errors))
        self.assertEqual(errors, ['TRANSITION_ALREADY_CONSUMED'])
        self.assertEqual(len([n for n in os.listdir(self.dir / 'blocks') if n.startswith('TRANSITION-')]), 2)
        self.assertEqual(self.new_posts(), [])

    def test_reuse_after_success_and_new_approval_same_predecessor_refused(self):
        self.prepare_chain()
        listing0 = ho.listing(self.dir / 'blocks')
        root, ap = self.accept()
        ph = json.loads((self.folder / 'phase.json').read_text())
        self.monitor_others = self.others = [ph['observer_pid'], ph['watchdog_pid']]
        self.lease.granted, self.lease.get_shows_valid = False, False
        self.base_events = len(self.events)
        base.SLEEP = self.clock.sleep
        # 같은 승인 파일을 같은 배치에서 다시: run-once 가 먼저 막는다
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, transition_approval=str(ap))
        self.assertEqual(str(e.exception), 'ALREADY_RAN')
        # 같은 이전 배치·새 승인(기록은 소비 전 목록): 표지 폴더·재전환·다른 감시로 거절
        root2, ap2 = self.make_trans(S2, block_listing=listing0)
        hist = self.refuse_t(root2, ap2, None)
        failed = sorted(k for k, v in hist['checks'].items() if not v)
        self.assertTrue({'block_dir_exactly_recorded', 'no_other_control_process', 'no_prior_transition'} <= set(failed), failed)
        # 현재 목록으로 기록을 만들면 TRANSITION 표지 때문에 기록 형식부터 거절
        root3, ap3 = self.make_trans(S3)
        hist = self.refuse_t(root3, ap3, None)
        self.assertEqual(hist['record_problem'], 'RECORD_PRIOR_TRANSITION_REJECTED')

    def test_failure_after_first_marker_keeps_markers_no_retry_no_lease(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1)
        real = ho._write_excl
        calls = []

        def write_excl(path, data):
            calls.append(pathlib.Path(path).name)
            if pathlib.Path(path).name.startswith('TRANSITION-APPROVAL-'):
                raise OSError(28, 'ENOSPC')
            return real(path, data)
        base.SLEEP = self.clock.sleep
        cr.STATE['lock_owned'] = False
        with patch.object(ho, '_write_excl', write_excl):
            with self.assertRaises(OSError):
                cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, transition_approval=str(ap))
        self.assertTrue(cr.STATE['lock_owned'])                      # __main__ 은 BLOCKED-RUNNER 를 남긴다(표지 보존)
        names = os.listdir(self.dir / 'blocks')
        self.assertIn('TRANSITION-%s-DYNAMIC-94-%s' % (HAND, tadopt.USER_STARTED_TXT), names)
        self.assertFalse(any(n.startswith('TRANSITION-APPROVAL-') for n in names))
        self.assertFalse((root / '01-DYNAMIC-94').exists())         # 감시기 미기동 → 임대 0
        self.assertEqual(self.new_posts(), [])                       # 정지·청산·재시작(B안) 자동 0
        cr.STATE['lock_owned'] = False
        # 새 배치·새 승인으로 재시도: 기록은 실패 전 목록 → 표지 폴더·재전환으로 거절
        root2, ap2 = self.make_trans(S2)
        hist = self.refuse_t(root2, ap2, None)
        self.assertEqual(hist['record_problem'], 'RECORD_PRIOR_TRANSITION_REJECTED')


# ── 4. 기록·승인·표지 변조 ─────────────────────────────────────────────

class Tamper(TransitionBase):
    def test_record_bytes_not_config_hash(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1, record_sha='e' * 64)
        self.refuse_t(root, ap, ['record_file_is_config_hash'])

    def test_record_hold_reason_unplanned_or_null(self):
        for i, mut in enumerate((lambda r: r['hold'].update(reason='OPERATOR_CANCEL'), lambda r: r['hold'].update(reason=None),
                                 lambda r: r['predecessor'].update(observer_pid=None), lambda r: r.pop('origin'),
                                 lambda r: r['execution'].update(started_epoch=None),
                                 lambda r: r['predecessor'].update(handover_consumed_sha256=None))):
            with self.subTest(i=i):
                if i == 0:
                    self.prepare_chain()
                root, ap = self.make_trans('pair94-cont-20261204-r%d' % (i + 1), rec_mut=mut)
                hist = self.refuse_t(root, ap, None)
                failed = sorted(k for k, v in hist['checks'].items() if not v)
                self.assertIn('record_shape', failed)
                self.assertTrue(hist['record_problem'].startswith('RECORD_'), hist['record_problem'])

    def test_approval_lifetime_over_60m_and_partial_fields(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1, ap_mut=lambda a, r: a.update(expires_at_kst=kst(self.clock.wall() + 3600)))
        self.refuse_t(root, ap, ['approval_lifetime_max_60m'])
        root2, ap2 = self.make_trans(S2, ap_mut=lambda a, r: a.pop('nonce'))
        self.refuse_t(root2, ap2, ['approval_shape', 'approval_bound_to_record'])

    def test_run_lock_bytes_changed(self):
        self.prepare_chain()
        lock = self.dir / 'blocks' / 'RUN-LOCK'
        doc = json.loads(lock.read_text())
        lock.write_text(json.dumps(dict(doc, at=doc['at'] + 'x')))
        root, ap = self.make_trans(S1)
        self.refuse_t(root, ap, ['historical_blocks_unchanged', 'run_lock_is_origin_adopt'])

    def test_origin_hold_bytes_changed(self):
        self.prepare_chain()
        p = self.origin / '01-DYNAMIC-94' / 'observer-output' / 'hold.json'
        p.write_bytes(p.read_bytes() + b' ')
        root, ap = self.make_trans(S1)
        self.refuse_t(root, ap, ['origin_hold_unchanged'])

    def test_origin_config_changed(self):
        self.prepare_chain()
        p = self.origin / 'run-config.json'
        p.write_bytes(p.read_bytes() + b'\n')
        root, ap = self.make_trans(S1)                              # 새 기록은 바뀐 원점 설정 해시를 묶는다
        hist = self.refuse_t(root, ap, None)
        self.assertFalse(hist['checks']['handover_record_linked'])     # 인계 기록이 묶은 원점 설정과 다르다

    def test_handover_record_changed(self):
        self.prepare_chain()
        p = self.pred / ho.RECORD
        p.write_bytes(p.read_bytes().replace(b'\n', b'\r\n'))      # 같은 내용, 다른 바이트
        root, ap = self.make_trans(S1)
        hist = self.refuse_t(root, ap, None)
        failed = sorted(k for k, v in hist['checks'].items() if not v)
        self.assertIn('predecessor_is_handover', failed)             # 인계 배치 run-config 의 기록 해시와 다르다

    def test_predecessor_observer_config_without_handover_spec(self):
        self.prepare_chain()
        p = self.pred / '01-DYNAMIC-94' / 'observer-config.json'
        doc = json.loads(p.read_text())
        doc.pop('handover')
        base.record(p, doc)
        root, ap = self.make_trans(S1)
        hist = self.refuse_t(root, ap, None)
        failed = set(k for k, v in hist['checks'].items() if not v)
        self.assertTrue({'handover_consumed_linked', 'predecessor_config_and_planned_change'} <= failed, failed)

    def test_handover_markers_deleted(self):
        self.prepare_chain()
        for n in os.listdir(self.dir / 'blocks'):
            if n.startswith('HANDOVER-APPROVAL-'):
                (self.dir / 'blocks' / n).unlink()
        root, ap = self.make_trans(S1)
        hist = self.refuse_t(root, ap, None)
        failed = set(k for k, v in hist['checks'].items() if not v)
        self.assertIn('handover_consumed_linked', failed)

    def test_predecessor_was_not_handover(self):
        """이전 배치가 adopt(원점 자신)면 transition 이 아니다 — 기존 handover 경로의 몫."""
        self.prepare()
        self.origin = self.pred = self.cur
        root, ap = self.make_trans(S1, pred=self.cur, be=(th.NEW_BE_IMAGE, th.NEW_BE_AT), boot=ta.NEW_BOOT)
        hist = self.refuse_t(root, ap, None)
        self.assertIn(hist['record_problem'], ('RECORD_PREDECESSOR_REJECTED',))


# ── 5. 새 차단·주문·보유·임대·다른 프로세스 ────────────────────────────────

class Conditions(TransitionBase):
    def test_extra_block_after_record(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1)
        base.record(self.dir / 'blocks' / 'BLOCKED-DYNAMIC-94-20261204T090000000000Z.json', {'sid': 94, 'reason': 'X', 'at': 'x'})
        self.refuse_t(root, ap, ['block_dir_exactly_recorded'])

    def test_recorded_block_not_linked_to_hold(self):
        self.prepare_chain()
        name = 'BLOCKED-DYNAMIC-94-%s.json' % datetime.datetime.fromtimestamp(self.clock.wall(), datetime.timezone.utc).strftime(
            '%Y%m%dT%H%M%S%fZ')
        base.record(self.dir / 'blocks' / name, {'sid': 94, 'reason': 'HOLD_NO_LEASE:PIN_CHANGED',
                                                 'at': base.utc()})           # 사유는 계획이지만 HOLD 120초 뒤
        root, ap = self.make_trans(S1)
        self.refuse_t(root, ap, ['new_blocks_linked_to_predecessor_hold'])

    def test_recorded_block_unplanned_reason(self):
        self.prepare_chain()
        b = [n for n in sorted(os.listdir(self.dir / 'blocks')) if n.startswith('BLOCKED-DYNAMIC-94-')][-1]
        p = self.dir / 'blocks' / b
        doc = json.loads(p.read_text())
        base.record(p, dict(doc, reason='HOLD_NO_LEASE:WATCHDOG_HEARTBEAT_STALE'))
        root, ap = self.make_trans(S1)
        self.refuse_t(root, ap, ['new_blocks_linked_to_predecessor_hold'])

    def test_runner_block_without_root_error(self):
        self.prepare_chain()
        pid = int((self.pred / 'pid.txt').read_text())
        base.record(self.dir / 'blocks' / ('BLOCKED-RUNNER-%d.json' % pid), {'reason': ho.RUNNER_BLOCK_REASON})
        root, ap = self.make_trans(S1)
        self.refuse_t(root, ap, ['new_blocks_linked_to_predecessor_hold'])

    def test_new_order_holding_pending(self):
        for i, (mut, expect) in enumerate((
                (lambda: self.w.t['orders'].append(tc.order(301, 'SELL', 'KRW-XRP', '5499.00000000', '2.74950000', '1.25000000',
                                                            state='CANCELLED')), ['no_order_since_record']),
                (lambda: self.w.t.update(open_positions=1), ['flat_settled_strict']),
                (lambda: self.w.t.update(fill_pending=1), ['flat_settled_strict']),
                (lambda: self.w.t.update(cleanup_pending=1), ['flat_settled_strict']),
                (lambda: self.db_over.update(status='STOPPED'), ['same_execution_running_real']),
                (lambda: self.db_over.update(started_epoch=D('1796182967.594156')), ['same_execution_running_real']),
                (lambda: self.db_over.update(open_positions=None), ['flat_settled_strict']))):
            with self.subTest(i=i):
                if i == 0:
                    self.prepare_chain()
                saved = (list(self.w.t['orders']), dict(self.db_over), {k: self.w.t[k] for k in
                                                                        ('open_positions', 'fill_pending', 'cleanup_pending')})
                root, ap = self.make_trans('pair94-cont-20261204-r%d' % (i + 1))
                mut()
                self.refuse_t(root, ap, expect)
                self.w.t['orders'][:] = saved[0]
                self.db_over.clear()
                self.db_over.update(saved[1])
                self.w.t.update(saved[2])

    def test_valid_lease_and_other_process(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1)
        self.lease.get_shows_valid = True
        self.refuse_t(root, ap, ['no_valid_lease_held'])
        self.lease.get_shows_valid = False
        root2, ap2 = self.make_trans(S2)
        self.others = [424242]
        self.refuse_t(root2, ap2, ['no_other_control_process'])

    def test_predecessor_process_alive(self):
        self.prepare_chain()
        ph = json.loads((self.pred / '01-DYNAMIC-94' / 'phase.json').read_text())
        root, ap = self.make_trans(S1)
        self.alive = {ph['watchdog_pid']}
        self.refuse_t(root, ap, ['predecessor_processes_proven_dead'])

    def test_same_kernel_required_and_product_boot_changed(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1, boot=ta.NEW_BOOT)            # 인계 감시와 같은 product boot
        hist = self.refuse_t(root, ap, None)
        failed = set(k for k, v in hist['checks'].items() if not v)
        self.assertIn('predecessor_config_and_planned_change', failed)  # 이전 감시와 같은 product boot = 계획 변경 아님

    def test_clock_skew_and_expired(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1)
        self.db_skew = 6
        self.refuse_t(root, ap, ['approval_not_future', 'approval_unexpired', 'server_time_confirmed'])
        self.db_skew = 0
        root2, ap2 = self.make_trans(S2, ap_mut=lambda a, r: a.update(approved_at_kst=kst(self.clock.wall() - 60),
                                                                      expires_at_kst=kst(self.clock.wall() - 1)))
        self.refuse_t(root2, ap2, ['approval_unexpired'])


# ── 6. 최초 부여 직전 재확인(감시기 프로세스) ─────────────────────────────

class Pregrant(TransitionBase):
    def run_with(self, mutate, expect, **kw):
        self.prepare_chain()
        root, ap = self.make_trans(S1, **kw)
        real = cm.arm

        def arm(*a, **k):
            r = real(*a, **k)
            mutate()
            return r
        with patch.object(cm, 'arm', arm):
            self.launch_transition(root, ap, until_observing=False)
            self.assertTrue(all(json.loads((root / 'history.json').read_text())['checks'].values()))
            self.assert_pregrant_hold_t(expect)

    def test_new_block_after_prep(self):
        self.run_with(lambda: base.record(self.dir / 'blocks' / 'BLOCKED-DYNAMIC-94-20261204T090000000000Z.json',
                                          {'sid': 94, 'reason': 'X', 'at': 'x'}), ['block_dir_exactly_expected'])

    def test_other_process_after_prep(self):
        self.run_with(lambda: self.monitor_others.append(424242), ['no_other_control_process'])

    def test_lease_taken_after_prep(self):
        self.run_with(lambda: setattr(self.lease, 'get_shows_valid', True), ['no_valid_lease_held'])

    def test_new_order_after_prep(self):
        self.run_with(lambda: self.w.t['orders'].append(tc.order(301, 'SELL', 'KRW-XRP', '5499.00000000', '2.74950000', '1.25000000',
                                                                 state='CANCELLED')), ['no_order_since_record'])

    def test_handover_history_tampered_after_prep(self):
        self.run_with(lambda: (self.pred / ho.CONSUMED).write_bytes(b'{"markers": ["wrong"]}\n'),
                      ['handover_consumed_linked', 'historical_blocks_unchanged', 'adopt_marker_is_execution',
                       'predecessor_granted_after_handover', 'new_blocks_linked_to_predecessor_hold'])

    def test_predecessor_proc_unreadable_after_prep(self):
        def deny():
            ph = json.loads((self.pred / '01-DYNAMIC-94' / 'phase.json').read_text())

            def pid_state(pid, proc=None):
                if pid == ph['observer_pid']:
                    raise PermissionError('denied')
                return 'dead'
            ho.pid_state = pid_state
        self.run_with(deny, ['predecessor_processes_proven_dead'])

    def test_expires_right_before_first_grant(self):
        self.prepare_chain()
        now = self.clock.wall()
        root, ap = self.make_trans(S1, ap_mut=lambda a, r: a.update(approved_at_kst=kst(now - 100), expires_at_kst=kst(now + 2)))
        self.launch_transition(root, ap, until_observing=False)
        self.assertTrue(all(json.loads((root / 'history.json').read_text())['checks'].values()))
        self.assert_pregrant_hold_t(['approval_unexpired'])

    def test_execution_changed_before_first_grant(self):
        """실행 변경은 감시기의 기존 adopt 실행 확인이 먼저 잡을 수 있다 — 어느 쪽이든 부여·정지 0."""
        self.prepare_chain()
        root, ap = self.make_trans(S1)
        real = cm.arm

        def arm(*a, **k):
            r = real(*a, **k)
            self.w.t['started_epoch'] = tadopt.USER_STARTED + 600
            return r
        with patch.object(cm, 'arm', arm):
            self.launch_transition(root, ap, until_observing=False)
            self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None,
                         max_seconds=900)
        self.assertIsNotNone(self.hold())
        self.assertEqual(self.new_posts(), [])
        self.assertFalse(self.lease.granted)


# ── 7. transition 출신 재전환 거절·기존 경로 불변 ──────────────────────────

class NoRetransition(TransitionBase):
    def test_transition_successor_cannot_transition_or_handover_again(self):
        self.prepare_chain()
        s1, _ = self.accept()
        ph = json.loads((s1 / '01-DYNAMIC-94' / 'phase.json').read_text())
        self.alive = {int((s1 / 'pid.txt').read_text()), ph['observer_pid'], ph['watchdog_pid']}
        self.pins['backend'] = dict(self.pins['backend'], image=NEW3_BE_IMAGE, started_at=NEW3_BE_AT)
        self.lease.boot, self.lease.granted = NEW3_BOOT, False
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None, max_seconds=1800)
        self.alive, self.others, self.monitor_others = set(), [], []
        self.assertIn(json.loads((s1 / '01-DYNAMIC-94' / 'observer-output' / 'hold.json').read_text())['reason'],
                      tr.PLANNED_HOLD_REASONS)
        self.clock.t += 120
        self.base_events = len(self.events)
        prev_pred = self.pred
        self.pred = s1
        # (a) transition 출신 → transition: 기록 형식부터 거절(TRANSITION 표지), 형식을 건너뛰어도 체인 판정이 거절
        root, ap = self.make_trans(S2, pred=s1, be=(NEW3_BE_IMAGE, NEW3_BE_AT), boot=NEW3_BOOT)
        hist = self.refuse_t(root, ap, None)
        self.assertEqual(hist['record_problem'], 'RECORD_PRIOR_TRANSITION_REJECTED')
        rec = self.build_trans(S3, 'f' * 64, pred=s1)
        res, _ = tr.chain_checks(rec, s1, self.origin, self.dir / 'blocks')
        self.assertFalse(res['predecessor_is_handover'])
        self.assertFalse(res['no_prior_transition'])
        self.assertFalse(res['chain_len_within_cap'])
        # (b) transition 출신 → 기존 handover 모드: r8a 기본 거절 그대로
        self.cur = s1
        r4, a4 = self.make_succ('pair94-cont-20261204-r4', pred=s1, be=(NEW3_BE_IMAGE, NEW3_BE_AT), boot=NEW3_BOOT)
        snap = self.snapshot()
        self.refuse(r4, a4, ['record_matches_config', 'record_shape'])
        self.assertEqual(self.snapshot(), snap)
        hrec = self.build_record('pair94-cont-20261204-r5', 'f' * 64, pred=s1)
        cfg = json.loads((r4 / 'run-config.json').read_text())
        res, _ = ho.predecessor_checks(hrec, s1, self.dir / 'blocks', cfg)
        self.assertFalse(res['predecessor_adopt_origin'])
        self.assertFalse(res['run_lock_is_predecessor_adopt'])
        self.assertFalse(res['not_handed_over_before'])
        self.assertTrue(prev_pred.exists())

    def test_handover_from_handover_still_refused_in_r9(self):
        self.prepare_chain()
        self.cur = self.pred
        r, a = self.make_succ(S1, pred=self.pred, be=(th.NEW2_BE_IMAGE, th.NEW2_BE_AT), boot=th.NEW2_BOOT)
        self.refuse(r, a, ['record_matches_config', 'record_shape'])

    def test_transition_mode_needs_its_own_argument(self):
        self.prepare_chain()
        root, ap = self.make_trans(S1)
        base.SLEEP = self.clock.sleep
        for kw, msg in (({}, 'TRANSITION_APPROVAL_ARGUMENT_REJECTED'),
                        ({'approval': str(ap)}, 'HANDOVER_APPROVAL_ARGUMENT_REJECTED')):
            with self.assertRaises(RuntimeError) as e:
                cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, **kw)
            self.assertEqual(str(e.exception), msg)
        self.assertFalse((root / 'run-once').exists())
        self.assertEqual(self.new_posts(), [])


# ── 8. 단위: 실제 운영 소비 기록 모양·설정·명령줄 ──────────────────────────

REAL_CONSUMED = HERE.parent / 'fixtures' / 'handover-consumed-20261203-r1.from-read.json'


class Units(unittest.TestCase):
    def test_real_r8a_consumed_shape_and_marker_derivation(self):
        """실제 운영 인계 소비 기록(12-03 16:02 읽기 원문에서 발췌)이 r8a 스키마 그대로 이 검증의 형식·표지 이름 유도와 맞는다."""
        doc = json.loads(REAL_CONSUMED.read_text())
        self.assertEqual(set(doc), tr.HANDOVER_CONSUMED_KEYS)
        self.assertTrue(ho.valid_spec(doc['spec']))
        fake = {'predecessor': {'batch': ORIGIN}, 'execution': {'started_epoch': '1796182967.594155'}}
        self.assertEqual(doc['markers'], list(ho.marker_names(fake, doc['spec']['approval_sha256'])))
        self.assertEqual(tr.basename(doc['spec']['batch_root']), HAND)
        self.assertEqual(tr.basename(doc['spec']['predecessor_root']), ORIGIN)
        exp = doc['spec']['block_dir_expected']
        self.assertEqual(exp[doc['markers'][0]], doc['marker_sha256'])
        self.assertEqual(exp[doc['markers'][1]], doc['marker_sha256'])
        # 실제 목록의 이름은 전환 기록 이름 규칙을 통과한다(원점 HOLD 차단은 정확히 1개였다 — 일반화하지 않는다)
        rec_names = [n for n in exp]
        self.assertEqual(sum(1 for n in rec_names if n.startswith('BLOCKED-')), 1)
        self.assertEqual(tr.block_name_epoch('BLOCKED-DYNAMIC-94-20261203T040109054958Z.json'),
                         ho.aware_epoch('2026-12-03T04:01:09.054958+00:00'))

    def test_validate_record_rejects_retransition_and_partial(self):
        good_keys = tr.REC_KEYS
        self.assertEqual(len(good_keys), 8)
        for bad in ({}, None, [], {'schema': tr.RECORD_SCHEMA}):
            with self.assertRaises(RuntimeError):
                tr.validate_record(bad)

    def test_valid_spec(self):
        spec = {'batch_root': '/h/' + S1, 'record_sha256': 'a' * 64, 'approval_sha256': 'b' * 64,
                'block_dir_expected': {'RUN-LOCK': 'c' * 64}, 'predecessor_root': '/h/' + HAND, 'origin_root': '/h/' + ORIGIN}
        self.assertTrue(tr.valid_spec(spec))
        for k in tr.SPEC_KEYS:
            s = dict(spec)
            s.pop(k)
            self.assertFalse(tr.valid_spec(s), k)
            s = dict(spec, **{k: None})
            self.assertFalse(tr.valid_spec(s), k)
        self.assertFalse(tr.valid_spec(dict(spec, block_dir_expected={})))
        self.assertFalse(tr.valid_spec(dict(spec, origin_root='/h/x')))

    def test_monitor_config_transition_only_with_adopt_not_with_handover(self):
        good = {'mode': 'adopt', 'transition': {'bad': 1}}
        with tempfile_path(good) as p:
            with self.assertRaises(RuntimeError):
                cm.load_config(p)
        spec = {'batch_root': '/h/' + S1, 'record_sha256': 'a' * 64, 'approval_sha256': 'b' * 64,
                'block_dir_expected': {'RUN-LOCK': 'c' * 64}, 'predecessor_root': '/h/' + HAND, 'origin_root': '/h/' + ORIGIN}
        for cfg in ({'mode': 'takeover', 'transition': spec}, {'mode': 'adopt', 'transition': spec, 'handover': spec}):
            with tempfile_path(cfg) as p:
                with self.assertRaises(RuntimeError) as e:
                    cm.load_config(p)
                self.assertEqual(str(e.exception), 'CONFIG_REJECTED')

    def test_parse_cli(self):
        self.assertEqual(cr.parse_cli([]), (None, None))
        self.assertEqual(cr.parse_cli(['--handover-approval', 'a.json']), ('a.json', None))
        self.assertEqual(cr.parse_cli(['--transition-approval', 't.json']), (None, 't.json'))
        for bad in (['--transition-approval'], ['--transition-approval', ''], ['--transition-approval', 'a', 'b'],
                    ['--handover-approval', 'a', '--transition-approval', 'b']):
            with self.assertRaises(RuntimeError):
                cr.parse_cli(bad)

    def test_manifest_policy_records_cap_and_no_retransition(self):
        m = cr.policy_manifest(cm.PRODUCT, {})
        self.assertEqual(m['schema'], 'pair94-supervised-dynamic-policy/4')
        self.assertEqual(m['transition']['max_links_after_origin'], 2)
        self.assertIs(m['transition']['retransition_from_transition'], False)
        self.assertEqual(m['transition']['predecessor_mode'], 'handover')
        self.assertEqual(m['handover'], cr.policy_manifest(cm.PRODUCT, {})['handover'])
        self.assertIn('transition.py', cr.SOURCES)


class tempfile_path:
    def __init__(self, obj):
        import tempfile
        self.d = tempfile.TemporaryDirectory()
        self.p = pathlib.Path(self.d.name) / 'c.json'
        self.p.write_text(json.dumps(obj))

    def __enter__(self):
        return self.p

    def __exit__(self, *a):
        self.d.cleanup()


if __name__ == '__main__':
    unittest.main(verbosity=2)
