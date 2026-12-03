"""monitor-r7 계획 배포 인계(handover) 시험 — 외부 호출 0. python -I -B test_handover.py

실제 cr.main(설정·manifest·run-once·핀·인계 판정·소비 표지) → cr.run → cm.main(감시기, mode=adopt+인계 사양) /
cm.watchdog(보조 감시) → lease_keeper(최초 부여 직전 handover.pregrant) 를 test_admission 의 결정적 시뮬레이터로 연결한다.
이전 배치(현재 실제 r3 모양)도 같은 대역에서 실제 adopt 로 인수·OBSERVING 한 뒤 계획 재기동으로 HOLD 시켜 만든다 — 인계 기록은
그 실제 파일을 읽어 만든다(총괄 역할). DB·계좌·임대 API·docker 핀·/proc 은 대역이며 값은 합성이다.
거절 시험은 실패 조건 목록이 정확히 그 항목인지, 임대·제어 POST 0 인지, 기존 잠금·차단·이전 배치 파일 바이트가 그대로인지 본다.
"""
import copy
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import tempfile
import threading
import unittest
from decimal import Decimal as D
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_admission as ta  # noqa: E402
import test_cont as tc  # noqa: E402   # subprocess/urlopen 차단
import test_adopt as tadopt  # noqa: E402
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402
import handover as ho  # noqa: E402
import lease_keeper as lk  # noqa: E402

CUR = 'pair94-cont-20261202-r2'          # 현재 실제 r3 감시 배치 이름(adopt)
NEXT, NEXT2, NEXT3 = 'pair94-cont-20261203-r1', 'pair94-cont-20261203-r2', 'pair94-cont-20261203-r3'
NEW_BE_IMAGE = 'sha256:' + 'b2' * 32
NEW_BE_AT = '2026-12-03T03:00:00.123456789Z'
NEW2_BE_IMAGE = 'sha256:' + 'c3' * 32
NEW2_BE_AT = '2026-12-03T05:00:00.123456789Z'
NEW2_BOOT = '77777777-2222-4333-8444-555555555555'
KST = datetime.timezone(datetime.timedelta(hours=9))
DROP = object()


def kst(epoch):
    return datetime.datetime.fromtimestamp(int(epoch), KST).isoformat()


def dumps_db(obj):
    """Decimal 을 JSON 숫자 원문으로(운영 psql json 과 같은 모양). parse_float=Decimal 로 다시 읽으면 정확히 같다."""
    s = json.dumps(obj, default=lambda d: '__D__%s__' % d if isinstance(d, D) else str(d))
    return re.sub(r'"__D__([-0-9.]+)__"', r'\1', s).encode()


def canonical(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + '\n').encode('utf-8')


def sha(b):
    return hashlib.sha256(b).hexdigest()


class HandoverBase(tadopt.AdoptBase):
    OBSERVER_LOOPS = 400

    def setUp(self):
        super().setUp()
        self.alive = set()
        self.monitor_others = []
        self.db_skew = 0
        self.db_over = {}
        self.top_over = {}
        self.db_raw = None
        self.saved_ho = {k: getattr(ho, k) for k in ('pid_state', 'scan_control')}
        self.saved_utc = base.utc
        ho.pid_state = lambda pid, proc=None: 'control' if pid in self.alive else 'dead'
        self.saved_alive = cr.pid_alive
        cr.pid_alive = lambda pid, marker: pid is not None and int(pid) in self.alive   # Windows 에 /proc 없음 — 생존만 대역
        ho.scan_control = lambda allowed, proc=None: list(self.monitor_others)
        base.utc = lambda: datetime.datetime.fromtimestamp(self.clock.wall(), datetime.timezone.utc).isoformat()
        base.sql_query = lambda sql, sid=None, tabular=False: self.db_raw if self.db_raw is not None else dumps_db(self.db())
        (self.dir / 'approvals').mkdir()

    def tearDown(self):
        for k, v in self.saved_ho.items():
            setattr(ho, k, v)
        base.utc = self.saved_utc
        cr.pid_alive = self.saved_alive
        cr.STATE['lock_owned'] = False
        super().tearDown()

    # DB 대역: HANDOVER_SQL·ADOPT_SQL 공통 모양(추가 키는 ADOPT 판정에 영향 없음)
    def db(self):
        t = self.w.t
        d = {'id': 94, 'status': t['status'], 'mode': 'REAL', 'started_epoch': D(repr(t['started_epoch'])),
             'active': t['active_orders'], 'fill_pending': t['fill_pending'], 'open_positions': t['open_positions'],
             'cleanup_pending': t['cleanup_pending'], 'order_ids': sorted(o['id'] for o in t['orders'])}
        for k, v in self.db_over.items():
            if v is DROP:
                d.pop(k, None)
            else:
                d[k] = v
        out = {'db_now_epoch': D(repr(float(self.clock.wall() + self.db_skew))), 'dyn94': d,
               'live215': {'id': 215, 'status': 'STOPPED', 'mode': 'REAL'},
               'live203': {'id': 203, 'status': self.w.l['status'], 'mode': 'REAL'}}
        for k, v in self.top_over.items():
            if v is DROP:
                out.pop(k, None)
            elif isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k] = dict(out[k], **v)
            else:
                out[k] = v
        return out

    # ── 이전 배치: 실제 adopt 인수 → OBSERVING → 계획 재기동 HOLD ─────────────
    def prepare(self, pins_only=False, runner_records=False):
        root = self.make_root(name=CUR)
        self.launch(root)
        self.assertEqual(self.phase(), 'OBSERVING', self.events[-10:])
        ph = json.loads((self.folder / 'phase.json').read_text())
        self.alive = {int((root / 'pid.txt').read_text()), ph['observer_pid'], ph['watchdog_pid']}
        self.pins['backend'] = dict(self.pins['backend'], image=NEW_BE_IMAGE, started_at=NEW_BE_AT)
        if not pins_only:
            self.lease.boot, self.lease.granted = ta.NEW_BOOT, False
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None,
                     max_seconds=1800)
        self.lease.boot, self.lease.granted = ta.NEW_BOOT, False        # 재기동 완료(제품 메모리 임대 소실)
        self.alive = set()                                              # 러너·주감시·보조 감시 모두 종료
        h = self.hold()
        self.assertIsNotNone(h)
        self.assertEqual(self.control_posts(), [])
        if runner_records:      # 러너가 살아 있다가 감시기 HOLD 를 본 경우(__main__ 처리와 같은 기록)
            pid = int((root / 'pid.txt').read_text())
            base.record(self.dir / 'blocks' / ('BLOCKED-RUNNER-%d.json' % pid), {'reason': ho.RUNNER_BLOCK_REASON})
            base.record(root / 'error.json', dict(ho.RUNNER_ERROR))
        self.clock.t += 120                                             # 총괄이 기록을 고정하고 사용자가 확인하는 시간
        self.cur = root
        self.cur_out = self.out
        cr.STATE['lock_owned'] = False                               # 이전 러너 프로세스는 끝났다
        self.base_events = len(self.events)
        return h

    def rewrite_hold(self, reason, stop_sent=False, watchdog_held=False):
        """이전 감시의 HOLD 기록을 같은 형식으로 다시 쓴다(사유 행렬 시험용 — hold/error/차단 표지를 일관되게)."""
        out = self.cur_out
        rec = json.loads((out / 'hold.json').read_text())
        rec.update(reason=reason, stop_sent_by_this_monitor=stop_sent)
        (out / 'hold.json').write_text(json.dumps(rec, sort_keys=True) + '\n')
        (out / 'error.json').write_text(json.dumps(rec, ensure_ascii=True, default=str, sort_keys=True) + '\n')
        for b in (self.dir / 'blocks').glob('BLOCKED-DYNAMIC-94-*'):
            doc = json.loads(b.read_text())
            doc['reason'] = 'HOLD_NO_LEASE:' + reason
            b.write_text(json.dumps(doc, sort_keys=True) + '\n')
        if watchdog_held:
            base.record(out / 'watchdog-held.json', {'at': self.clock.wall(), 'reason': reason})

    def build_record(self, succ, review_pin, pred=None, epoch_txt=tadopt.USER_STARTED_TXT, started=tadopt.USER_STARTED_KST,
                     block_listing=None):
        pred = pred or self.cur
        folder = pred / '01-DYNAMIC-94'
        out = folder / 'observer-output'
        hold = json.loads((out / 'hold.json').read_text())
        hold_at = datetime.datetime.fromisoformat(hold['at']).timestamp()
        ph = json.loads((folder / 'phase.json').read_text())
        opt = lambda p: sha(p.read_bytes()) if p.exists() else None   # noqa: E731
        return {'schema': ho.RECORD_SCHEMA,
                'predecessor': {'batch': pred.name, 'runner_pid': int((pred / 'pid.txt').read_text()),
                                'observer_pid': ph['observer_pid'], 'watchdog_pid': ph['watchdog_pid'],
                                'run_config_sha256': sha((pred / 'run-config.json').read_bytes()),
                                'observer_config_sha256': sha((folder / 'observer-config.json').read_bytes())},
                'execution': {'session': {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'}, 'started_at_kst': started,
                              'started_epoch': epoch_txt, 'dyn94_order_ids': sorted(o['id'] for o in self.w.t['orders'])},
                'deploy': {'window': {'begin_kst': kst(hold_at - 600), 'end_kst': kst(hold_at + 600)}},
                'hold': {'reason': hold['reason'], 'at': hold['at'], 'hold_sha256': sha((out / 'hold.json').read_bytes()),
                         'error_sha256': sha((out / 'error.json').read_bytes()), 'watchdog_held_sha256': opt(out / 'watchdog-held.json'),
                         'root_error_sha256': opt(pred / 'error.json')},
                'block_dir': block_listing if block_listing is not None else ho.listing(self.dir / 'blocks'),
                'successor': {'batch': succ, 'review_pin': review_pin}}

    def make_succ(self, name, rec_mut=None, ap_mut=None, pred=None, be=(NEW_BE_IMAGE, NEW_BE_AT), boot=ta.NEW_BOOT,
                  block_listing=None, record_sha=None, raw_approval=None):
        pred = pred or self.cur
        root = self.dir / name
        root.mkdir()
        for n in cr.SOURCES:
            (root / n).write_bytes((HERE / n).read_bytes())
        raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: sha((HERE / n).read_bytes()) for n in cr.SOURCES}))
        (root / cr.MANIFEST).write_bytes(raw)
        pin = sha(raw)
        rec = self.build_record(name, pin, pred=pred, block_listing=block_listing)
        if rec_mut:
            rec_mut(rec)
        rec_raw = canonical(rec)
        (root / ho.RECORD).write_bytes(rec_raw)
        cfg = {'batch_name': name, 'mode': 'handover', 'predecessor': pred.name, 'interval_budget': '11027.50',
               'live203_reserve': '20050', 'no_decision_grace_seconds': 4200, 'backend_started_at': be[1],
               'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True,
               'lease': dict(ta.LEASE, accepted_product_boot_id=boot, review_pin=pin),
               'backend_image': be[0], 'frontend_image': ta.FE_IMAGE, 'handover': {'record_sha256': record_sha or sha(rec_raw)}}
        (root / 'run-config.json').write_text(json.dumps(cfg))
        now = self.clock.wall()
        ap = {'schema': ho.APPROVAL_SCHEMA, 'handover_record_sha256': sha(rec_raw), 'successor_batch': name,
              'approver_statement': '계획 배포 뒤 인계 기록을 확인하고 1회 승계를 승인(합성 시험값)',
              'approved_at_kst': kst(now - 60), 'expires_at_kst': kst(now + 1800), 'nonce': 'nonce-' + name[-2:] + '-0001'}
        if ap_mut:
            ap_mut(ap, rec)
        ap_path = self.dir / 'approvals' / (name + '.json')
        ap_path.write_bytes(raw_approval if raw_approval is not None else canonical(ap))
        return root, ap_path

    # ── 실행·관측 ─────────────────────────────────────────────────────
    def snapshot(self):
        out = {}
        for top in (self.dir / 'blocks', self.cur):
            for p in sorted(top.rglob('*')):
                if p.is_file():
                    out[str(p.relative_to(self.dir))] = sha(p.read_bytes())
        return out

    def new_posts(self):
        return [e for _, e in self.events[self.base_events:] if not e.startswith('GET ') and e != 'LEASE_GET']

    def refuse(self, root, ap, expect, msg='HANDOVER_PRECONDITION_FAILED'):
        snap = self.snapshot()
        base.SLEEP = self.clock.sleep
        cr.STATE['lock_owned'] = False                               # 새 러너 프로세스의 초기값
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(ap))
        self.assertEqual(str(e.exception), msg)
        self.assertEqual(self.new_posts(), [])                       # 임대·제어 POST 0
        self.assertEqual(self.snapshot(), snap)                      # 잠금·차단·이전 배치 파일 불변
        self.assertFalse((root / '01-DYNAMIC-94').exists())          # 감시기를 띄우지 않았다
        self.assertFalse(cr.STATE['lock_owned'])                     # 거절 실행은 차단 표지를 남길 자격이 없다
        if expect is not None:
            hist = json.loads((root / 'history.json').read_text())
            self.assertEqual(sorted(k for k, v in hist['checks'].items() if not v), sorted(expect), hist.get('record_problem'))
            return hist

    def launch_handover(self, root, ap, seconds=900, until_observing=True):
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
        self.runner = ta.FakeProc(sim, lambda: cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(ap)))
        sim.run(until=lambda: self.runner.rc is not None or (until_observing and self.phase() == 'OBSERVING'), max_seconds=seconds)
        return self.runner

    def assert_pregrant_hold(self, check_names):
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None,
                     max_seconds=900)
        h = self.hold()
        self.assertIsNotNone(h, self.events[-12:])
        self.assertEqual(h['reason'], 'LEASE_HALTED_HANDOVER_PREGRANT_REFUSED')
        self.assertEqual(self.new_posts(), [])                       # 최초 부여 POST 0, 제어 POST 0
        self.assertFalse(self.lease.granted)
        self.assertFalse((self.out / lk.GRANTED_FILE).exists())
        codes = [json.loads(x).get('code') for x in (self.out / 'lease.jsonl').read_text().splitlines()]
        refused = [c for c in codes if c and c.startswith('HANDOVER_PREGRANT_REFUSED:')]
        self.assertEqual(len(refused), 1, codes)
        self.assertEqual(sorted(refused[0].split(':', 1)[1].split(',')), sorted(check_names))
        self.assertEqual(str(self.runner.exc), 'HANDOVER_NOT_ADMITTED')


# ── 1. 정상 단일 인계 ──────────────────────────────────────────────────

class Normal(HandoverBase):
    def check_accept(self, runner_records=False, pins_only=False):
        self.prepare(pins_only=pins_only, runner_records=runner_records)
        blocks_before = ho.listing(self.dir / 'blocks')
        cur_before = {k: v for k, v in self.snapshot().items() if not k.startswith('blocks')}
        root, ap = self.make_succ(NEXT)
        self.launch_handover(root, ap)
        self.assertEqual(self.phase(), 'OBSERVING', self.events[-12:])
        posts = self.new_posts()
        self.assertEqual(posts, ['LEASE_POST'])                      # 최초 부여 1회, 제어 POST 0
        self.assertTrue((self.out / lk.GRANTED_FILE).is_file())
        self.assertTrue(json.loads((self.out / lk.GRANTED_FILE).read_text())['first_grant'])
        after = ho.listing(self.dir / 'blocks')
        for k, v in blocks_before.items():
            self.assertEqual(after[k], v)                            # 기존 RUN-LOCK·BLOCKED·ADOPT 바이트 그대로
        new = sorted(set(after) - set(blocks_before))
        self.assertEqual([n.split('-')[0] + '-' + n.split('-')[1] for n in new], ['HANDOVER-APPROVAL', 'HANDOVER-pair94'])
        self.assertEqual({k: v for k, v in self.snapshot().items() if not k.startswith('blocks')}, cur_before)
        mcfg = json.loads((self.folder / 'observer-config.json').read_text())
        self.assertEqual(mcfg['mode'], 'adopt')
        self.assertEqual(mcfg['adopt_expected_started_at'], tadopt.USER_STARTED_KST)   # 검증된 기록 원문 그대로
        self.assertEqual(mcfg['baseline_started_epoch'], tadopt.USER_STARTED)
        self.assertEqual(set(mcfg['handover']), ho.SPEC_KEYS)
        self.assertTrue((root / ho.APPROVAL_COPY).read_bytes() == ap.read_bytes())
        n = len(self.lease_posts())
        self.proceed(300)                                            # 이후 정상 갱신
        self.assertGreaterEqual(len(self.lease_posts()) - n, 8)
        self.assertEqual(self.control_posts(), [])
        self.assertIsNone(self.hold())
        return root

    def test_single_handover_ctrl_c_runner_no_root_records(self):
        self.assertEqual(self.prepare_reason(), 'LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED')

    def prepare_reason(self):
        self.check_accept()
        return json.loads((self.cur_out / 'hold.json').read_text())['reason']

    def test_single_handover_runner_alive_records_accepted_when_recorded(self):
        self.check_accept(runner_records=True)

    def test_single_handover_pin_changed_first(self):
        self.check_accept(pins_only=True)
        self.assertEqual(json.loads((self.cur_out / 'hold.json').read_text())['reason'], 'PIN_CHANGED')

    def test_after_handover_guard_sends_recorded_started_at(self):
        self.check_accept()
        self.w.foreign['foreign_active'] = 1                        # 확정 외부 활동 — 기존 정지 정책은 유지
        self.proceed(200)
        self.assertEqual(self.raw_control_posts()[:1], ['POST ' + base.STOP + '?expectedStartedAt=2026-12-02T12%3A42%3A47.594155%2B09%3A00'])


class PlannedReasons(HandoverBase):
    """사유 4종만 수용 — 실제 파일 판정(check_runner 단독, 잠금 전 읽기만)."""
    def precheck(self, reason, watchdog_held=False, stop_sent=False):
        self.rewrite_hold(reason, stop_sent=stop_sent, watchdog_held=watchdog_held)
        root, ap = self.make_succ(NEXT)
        cfg = json.loads((root / 'run-config.json').read_text())
        ok, hist, _ = ho.check_runner(root, cfg, ap, self.cur, self.dir / 'blocks', lambda pid: list(self.others),
                                      cr.lease_view_checks, lambda: self.kboot,
                                      lambda: self.lease.request('GET', cr.lease_api.GET_PATH, 'tok'), base.WALL)
        return ok, sorted(k for k, v in hist['checks'].items() if not v), hist

    def test_each_planned_reason_accepted(self):
        self.prepare()
        for r in sorted(ho.PLANNED_HOLD_REASONS):
            with self.subTest(r):
                ok, failed, _ = self.precheck(r, watchdog_held=(r == 'WATCHDOG_PIN_CHANGED'))
                self.assertEqual(failed, [])
                self.assertTrue(ok)
                for p in self.dir.glob('pair94-cont-20261203-*'):
                    import shutil
                    shutil.rmtree(p)
                if (self.cur_out / 'watchdog-held.json').exists():
                    (self.cur_out / 'watchdog-held.json').unlink()
        self.assertEqual(self.new_posts(), [])                      # 판정(미리보기)만으로 임대 0

    def test_derived_and_other_hold_reasons_refused(self):
        self.prepare()
        for r in ('PIN_CHANGED_BEFORE_STOP:CAP_READ_STALE', 'LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED:X', 'X:PIN_CHANGED',
                  'OPERATOR_CANCEL', 'ADOPT_LEASE_NOT_GRANTED', 'ADOPTED_START_CHANGED', 'ADOPTED_EXECUTION_UNCONFIRMED',
                  'LEASE_HALTED_SUPERVISION_LEASE_HELD_BY_OTHER', 'LEASE_HALTED_HANDOVER_PREGRANT_REFUSED',
                  'SERVER_CONFLICT_UNCONFIRMED', 'WATCHDOG_ADOPT_NOT_ADMITTED', 'HOLD_MARKER_PRESENT', 'pin_changed'):
            with self.subTest(r):
                self.rewrite_hold(r)
                self.n_derived = getattr(self, 'n_derived', 9) + 1
                name = 'pair94-cont-20261203-r%d' % self.n_derived
                root, ap = self.make_succ(name)
                self.refuse(root, ap, ['record_matches_config', 'record_shape'])
                self.assertIn(json.loads((root / 'history.json').read_text())['record_problem'], ('RECORD_HOLD_REJECTED',))

    def test_planned_record_but_file_says_derived_refused(self):
        self.prepare()
        root, ap = self.make_succ(NEXT)
        rec = json.loads((self.cur_out / 'hold.json').read_text())
        rec['reason'] = 'PIN_CHANGED_BEFORE_STOP:CAP_READ_STALE'
        (self.cur_out / 'hold.json').write_text(json.dumps(rec, sort_keys=True) + '\n')
        self.refuse(root, ap, ['predecessor_error_is_same_hold', 'predecessor_hold_planned'] + TIME_CHECKS)

    def test_stop_sent_in_hold_refused(self):
        self.prepare()
        self.rewrite_hold('PIN_CHANGED', stop_sent=True)
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['predecessor_hold_planned'] + TIME_CHECKS)

    def test_watchdog_held_with_other_reason_refused(self):
        self.prepare()
        self.rewrite_hold('PIN_CHANGED', watchdog_held=True)
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['predecessor_watchdog_held_consistent'])


TIME_CHECKS = ['approval_after_hold', 'approval_lifetime_max_60m', 'approval_not_future', 'approval_unexpired',
               'hold_in_deploy_window', 'server_time_confirmed']


# ── 2. 이전 감시 생존·유효 임대·다른 실행 ────────────────────────────────

class LiveOrOther(HandoverBase):
    def test_predecessor_process_alive(self):
        self.prepare()
        ph = json.loads((self.cur / '01-DYNAMIC-94' / 'phase.json').read_text())
        for pid in (int((self.cur / 'pid.txt').read_text()), ph['observer_pid'], ph['watchdog_pid']):
            with self.subTest(pid=pid):
                self.alive = {pid}
                root, ap = self.make_succ('pair94-cont-20261203-r%d' % (pid % 50 + 10))
                self.refuse(root, ap, ['predecessor_processes_dead'])
        self.alive = set()

    def test_pid_state_unreadable_refused(self):
        self.prepare()
        def boom(pid, proc=None):
            raise PermissionError('denied')
        ho.pid_state = boom
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['predecessor_processes_dead'])

    def test_other_control_process_alive(self):
        self.prepare()
        self.others = [282399]
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['no_other_control_process'])

    def test_valid_lease_already_held(self):
        self.prepare()
        self.lease.get_shows_valid = True
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['no_valid_lease_held'])

    def test_lease_view_unreadable_refused(self):
        self.prepare()
        self.lease.enabled = False
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['lease_view_contract', 'no_valid_lease_held'])

    def test_user_restarted_execution_differs(self):
        self.prepare()
        self.w.t['started_epoch'] = tadopt.USER_STARTED + 600
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['same_execution_running_real'])

    def test_epoch_one_microsecond_off_refused(self):
        self.prepare()
        self.db_over = {'started_epoch': D('1796182967.594156')}
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['same_execution_running_real'])

    def test_record_for_other_predecessor_refused(self):
        self.prepare()
        root, ap = self.make_succ(NEXT, rec_mut=lambda r: r['predecessor'].update(batch='pair94-cont-20261202-r9'))
        self.refuse(root, ap, ['predecessor_adopt_origin', 'record_matches_config', 'run_lock_is_predecessor_adopt'])

    def test_kernel_reboot_refused(self):
        self.prepare()
        self.kboot = 'bbbbbbbb-bbbb-4ccc-8ddd-eeeeeeeeeeee'
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['kernel_boot_config'])

    def test_unchanged_backend_or_boot_is_not_planned_deploy(self):
        self.prepare()
        root, ap = self.make_succ(NEXT, boot=ta.BOOT)
        self.lease.boot = ta.BOOT
        self.refuse(root, ap, ['predecessor_config_and_planned_change'])


# ── 3. 상태 불명·형식(총괄 반례 3건 포함) ────────────────────────────────

class Unknown(HandoverBase):
    def setUp(self):
        super().setUp()
        self.prepare()

    def one(self, expect, i, **kw):
        root, ap = self.make_succ('pair94-cont-20261203-r%d' % (10 + i), **kw.pop('succ', {}))
        for k, v in kw.items():
            setattr(self, k, v)
        try:
            self.refuse(root, ap, expect)
        finally:
            self.db_over, self.top_over, self.db_raw, self.db_skew = {}, {}, None, 0

    def test_counterexample_live215_null_status(self):
        self.one(['live215_known_not_running'], 0, top_over={'live215': {'status': None}})

    def test_counterexample_started_at_2020_rebound(self):
        self.one(['record_matches_config', 'record_shape'], 1,
                 succ={'rec_mut': lambda r: r['execution'].update(started_at_kst='2020-01-01T00:00:00+09:00')})

    def test_counterexample_boolean_active_count(self):
        self.one(['flat_settled_strict'], 2, db_over={'active': False})

    def test_live215_unknown_values(self):
        cases = [{'live215': {'status': 'UNKNOWN'}}, {'live215': {'status': 'RUNNING'}}, {'live215': {'status': 'PAUSED'}},
                 {'live215': None}, {'live215': DROP}, {'live215': {'mode': 'PAPER'}}, {'live215': {'mode': None}},
                 {'live215': {'id': 216}}, {'live215': {'id': True}}, {'live215': {'extra': 1}}]
        for i, c in enumerate(cases):
            with self.subTest(c=str(c)):
                self.one(['live215_known_not_running'], 20 + i, top_over=c)

    def test_live203_unknown_values(self):
        cases = [{'live203': {'status': None}}, {'live203': {'status': 'UNKNOWN'}}, {'live203': {'mode': None}},
                 {'live203': {'mode': 'PAPER'}}, {'live203': None}, {'live203': {'id': 204}}]
        for i, c in enumerate(cases):
            with self.subTest(c=str(c)):
                self.one(['live203_known_real'], 40 + i, top_over=c)

    def test_count_types(self):
        for i, v in enumerate((False, True, -1, '0', D('0.0'), None, 1)):
            for j, k in enumerate(('active', 'fill_pending', 'open_positions', 'cleanup_pending')):
                with self.subTest(k=k, v=repr(v)):
                    self.one(['flat_settled_strict'], 50 + i * 4 + j - 40, db_over={k: v})

    def test_missing_key_and_status_unknown(self):
        self.one(['dyn94_shape', 'flat_settled_strict'], 1, db_over={'cleanup_pending': DROP})
        self.one(['same_execution_running_real'], 2, db_over={'status': 'UNKNOWN'})
        self.one(['same_execution_running_real'], 3, db_over={'status': None})
        self.one(['same_execution_running_real'], 4, db_over={'mode': None})
        self.one(['dyn94_shape'], 5, db_over={'id': True})
        self.one(['no_order_since_record'], 6, db_over={'order_ids': [2, 1]})
        self.one(['no_order_since_record'], 7, db_over={'order_ids': [1, 2, 100]})

    def test_duplicate_key_or_nan_in_db_json(self):
        good = dumps_db(self.db()).decode()
        dup = good.replace('"active": 0', '"active": 0, "active": 0', 1)
        self.assertNotEqual(dup, good)
        all_db = sorted(['dyn94_shape', 'same_execution_running_real', 'flat_settled_strict', 'no_order_since_record',
                         'live215_known_not_running', 'live203_known_real', 'server_time_confirmed', 'approval_not_future',
                         'approval_unexpired'])
        self.one(all_db, 1, db_raw=dup.encode())
        self.one(all_db, 2, db_raw=good.replace('"active": 0', '"active": NaN', 1).encode())

    def test_server_time_unconfirmed(self):
        for i, kw in enumerate(({'top_over': {'db_now_epoch': DROP}}, {'top_over': {'db_now_epoch': None}},
                                {'db_skew': 10}, {'db_skew': -10}, {'top_over': {'db_now_epoch': True}})):
            with self.subTest(kw=str(kw)):
                self.one(['approval_not_future', 'approval_unexpired', 'server_time_confirmed'], 60 + i, **kw)


# ── 4. 보유·미결 ─────────────────────────────────────────────────────

class Holding(HandoverBase):
    def test_holding_or_unresolved_refused(self):
        self.prepare()
        for i, k in enumerate(('open_positions', 'active', 'fill_pending', 'cleanup_pending')):
            with self.subTest(k=k):
                self.db_over = {k: 1}
                root, ap = self.make_succ('pair94-cont-20261203-r%d' % (10 + i))
                self.refuse(root, ap, ['flat_settled_strict'])
        self.db_over = {}

    def test_new_order_since_record_refused(self):
        self.prepare()
        root, ap = self.make_succ(NEXT)
        self.w.t['orders'].append(tc.order(300, 'BUY', 'KRW-XRP', '5499.00000000', '2.74950000', '1.25000000', state='CANCELLED'))
        self.refuse(root, ap, ['no_order_since_record'])


# ── 5. 표지·파일 변경·추가·손상 ─────────────────────────────────────────

class Markers(HandoverBase):
    def setUp(self):
        super().setUp()
        self.prepare()
        self.blocks = self.dir / 'blocks'

    def bl(self):
        return sorted(self.blocks.glob('BLOCKED-DYNAMIC-94-*'))[0]

    def after_record(self, mutate, expect):
        root, ap = self.make_succ(NEXT)
        mutate()
        self.refuse(root, ap, expect)

    def test_blocked_bytes_changed(self):
        def m():
            doc = json.loads(self.bl().read_text())
            doc['at'] = doc['at'] + ' '
            self.bl().write_text(json.dumps(doc, sort_keys=True) + '\n')
        self.after_record(m, ['block_dir_exactly_recorded'])

    def test_blocked_reason_changed(self):
        def m():
            doc = json.loads(self.bl().read_text())
            doc['reason'] = 'HOLD_NO_LEASE:OPERATOR_CANCEL'
            self.bl().write_text(json.dumps(doc, sort_keys=True) + '\n')
        self.after_record(m, ['block_dir_exactly_recorded', 'blocked_reasons_planned'])

    def test_new_block_added(self):
        self.after_record(lambda: base.record(self.blocks / 'BLOCKED-DYNAMIC-94-20261203T090000000000Z.json',
                                              {'sid': 94, 'reason': 'HOLD_NO_LEASE:PIN_CHANGED', 'at': 'x'}),
                          ['block_dir_exactly_recorded'])

    def test_unknown_or_uncommitted_file_added(self):
        self.after_record(lambda: (self.blocks / 'RUN-LOCK.uncommitted').write_text('{}'), ['block_dir_exactly_recorded'])

    def test_block_removed(self):
        self.after_record(lambda: self.bl().unlink(), ['block_dir_exactly_recorded', 'blocked_reasons_planned'])

    def test_run_lock_changed(self):
        def m():
            lock = json.loads((self.blocks / 'RUN-LOCK').read_text())
            lock['pid'] = 1234
            (self.blocks / 'RUN-LOCK').write_text(json.dumps(lock))
        self.after_record(m, ['block_dir_exactly_recorded', 'run_lock_is_predecessor_adopt'])

    def test_adopt_marker_removed(self):
        self.after_record(lambda: (self.blocks / ('ADOPT-DYNAMIC-94-' + tadopt.USER_STARTED_TXT)).unlink(),
                          ['adopt_marker_is_execution', 'block_dir_exactly_recorded'])

    def test_previous_handover_marker_present(self):
        self.after_record(lambda: (self.blocks / ('HANDOVER-%s-DYNAMIC-94-%s' % (CUR, tadopt.USER_STARTED_TXT))).write_text('x\n'),
                          ['block_dir_exactly_recorded', 'not_handed_over_before'])

    def test_record_lists_handover_marker_rejected(self):
        (self.blocks / ('HANDOVER-%s-DYNAMIC-94-%s' % (CUR, tadopt.USER_STARTED_TXT))).write_text('x\n')
        root, ap = self.make_succ(NEXT)
        self.refuse(root, ap, ['record_matches_config', 'record_shape'])

    def test_hold_file_corrupt(self):
        self.after_record(lambda: (self.cur_out / 'hold.json').write_bytes(b'{"status":'),
                          ['predecessor_error_is_same_hold', 'predecessor_hold_planned'] + TIME_CHECKS)

    def test_error_file_changed(self):
        self.after_record(lambda: (self.cur_out / 'error.json').write_text('{}\n'), ['predecessor_error_is_same_hold'])

    def test_stop_or_final_markers_in_output(self):
        for i, n in enumerate(('sent-stop', 'sent-emergency-stop', 'cancel-start.flag', 'watchdog-fired.json', 'final.json',
                               'stop-response.json', 'stop-error.json', 'settled-state.json', 'unknown.json')):
            with self.subTest(n=n):
                root, ap = self.make_succ('pair94-cont-20261203-r%d' % (10 + i))
                (self.cur_out / n).write_text('{}\n')
                try:
                    self.refuse(root, ap, ['predecessor_output_known_no_stop_or_final'])
                finally:
                    (self.cur_out / n).unlink()

    def test_root_final_or_other_root_error(self):
        root, ap = self.make_succ(NEXT)
        (self.cur / 'final.json').write_text('{"status": "COMPLETE"}\n')
        self.refuse(root, ap, ['predecessor_root_not_final'])
        (self.cur / 'final.json').unlink()
        root, ap = self.make_succ(NEXT2)
        base.record(self.cur / 'error.json', {'status': 'INCOMPLETE_NO_RETRY', 'category': 'RuntimeError', 'reason': 'X'})
        self.refuse(root, ap, ['predecessor_root_not_final'])

    def test_record_hash_not_config(self):
        root, ap = self.make_succ(NEXT, record_sha='0' * 64)
        self.refuse(root, ap, ['record_file_is_config_hash'])

    def test_record_bytes_changed_after_config(self):
        root, ap = self.make_succ(NEXT)
        (root / ho.RECORD).write_bytes((root / ho.RECORD).read_bytes() + b' ')
        self.refuse(root, ap, ['approval_bound_to_record', 'record_file_is_config_hash'])

    def test_record_duplicate_key_rejected(self):
        root, ap = self.make_succ(NEXT)
        raw = (root / ho.RECORD).read_bytes().replace(b'"schema":', b'"schema": "x",\n "schema":', 1)
        (root / ho.RECORD).write_bytes(raw)
        cfg = json.loads((root / 'run-config.json').read_text())
        cfg['handover']['record_sha256'] = sha(raw)
        (root / 'run-config.json').write_text(json.dumps(cfg))
        self.refuse(root, ap, ['approval_bound_to_record', 'record_matches_config', 'record_shape'])


# ── 6. 승인 ──────────────────────────────────────────────────────────

class Approval(HandoverBase):
    def setUp(self):
        super().setUp()
        self.prepare()
        self.now = self.clock.wall()
        self.hold_at = datetime.datetime.fromisoformat(json.loads((self.cur_out / 'hold.json').read_text())['at']).timestamp()

    def ap(self, i, mut, expect):
        root, ap = self.make_succ('pair94-cont-20261203-r%d' % (10 + i), ap_mut=mut)
        self.refuse(root, ap, expect)

    def test_expired(self):
        self.ap(0, lambda a, r: a.update(approved_at_kst=kst(self.hold_at + 1), expires_at_kst=kst(self.now - 10)), ['approval_unexpired'])

    def test_future(self):
        self.ap(1, lambda a, r: a.update(approved_at_kst=kst(self.now + 100), expires_at_kst=kst(self.now + 1000)), ['approval_not_future'])

    def test_lifetime_over_60m_or_inverted(self):
        self.ap(2, lambda a, r: a.update(approved_at_kst=kst(self.now - 60), expires_at_kst=kst(self.now - 60 + 3601)),
                ['approval_lifetime_max_60m'])
        self.ap(3, lambda a, r: a.update(approved_at_kst=kst(self.now - 60), expires_at_kst=kst(self.now - 60)),
                ['approval_lifetime_max_60m', 'approval_unexpired'])

    def test_before_hold(self):
        self.ap(4, lambda a, r: a.update(approved_at_kst=kst(self.hold_at - 10), expires_at_kst=kst(self.hold_at + 1800)),
                ['approval_after_hold'])

    def test_bound_to_other_record_or_successor(self):
        self.ap(5, lambda a, r: a.update(handover_record_sha256='1' * 64), ['approval_bound_to_record'])
        self.ap(6, lambda a, r: a.update(successor_batch=NEXT3), ['approval_bound_to_record'])

    def test_shape(self):
        for i, mut in enumerate((lambda a, r: a.pop('nonce'), lambda a, r: a.update(extra=1), lambda a, r: a.update(approver_statement=' '),
                                 lambda a, r: a.update(approved_at_kst='2026-12-03T00:00:00Z'), lambda a, r: a.update(schema='x'),
                                 lambda a, r: a.update(nonce='short'))):
            with self.subTest(i=i):
                self.ap(20 + i, mut, ['approval_bound_to_record', 'approval_shape'])

    def test_missing_or_misused_argument(self):
        root, ap = self.make_succ(NEXT)
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.assertEqual(str(e.exception), 'HANDOVER_APPROVAL_ARGUMENT_REJECTED')
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(self.dir / 'approvals' / 'missing.json'))
        self.assertEqual(str(e.exception), 'HANDOVER_PRECONDITION_FAILED')
        adopt_root = self.make_root(name=NEXT2)
        with self.assertRaises(RuntimeError) as e:
            cr.main(adopt_root, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(ap))
        self.assertEqual(str(e.exception), 'HANDOVER_APPROVAL_ARGUMENT_REJECTED')
        self.assertEqual(self.new_posts(), [])
        self.assertEqual(cr.parse_argv([]), None)
        self.assertEqual(cr.parse_argv(['--handover-approval', 'a.json']), 'a.json')
        for bad in (['--handover-approval'], ['a.json'], ['--x', 'a'], ['--handover-approval', '']):
            with self.assertRaises(RuntimeError):
                cr.parse_argv(bad)

    def test_expires_right_before_first_grant(self):
        """러너 판정 때는 유효(2초 남음), 최초 부여 POST 직전에는 만료 → 부여 0·무임대 보류."""
        root, ap = self.make_succ(NEXT, ap_mut=lambda a, r: a.update(approved_at_kst=kst(self.now - 100), expires_at_kst=kst(self.now + 2)))
        self.launch_handover(root, ap, until_observing=False)
        self.assertTrue(json.loads((root / 'history.json').read_text())['checks']['approval_unexpired'])
        self.assert_pregrant_hold(['approval_unexpired'])


# ── 7. 소비 도중 기록 실패 ────────────────────────────────────────────

class ConsumeFailure(HandoverBase):
    def setUp(self):
        super().setUp()
        self.prepare()
        self.listing0 = ho.listing(self.dir / 'blocks')

    def fail_run(self, ctx_patch, expect_msg, markers, owned):
        root, ap = self.make_succ(NEXT)
        base.SLEEP = self.clock.sleep
        with ctx_patch:
            with self.assertRaises(Exception) as e:
                cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(ap))
        self.assertIn(expect_msg, str(e.exception))
        self.assertEqual(self.new_posts(), [])                       # 감시기 미기동 — 임대·제어 0
        self.assertFalse((root / '01-DYNAMIC-94').exists())
        names = sorted(n for n in os.listdir(self.dir / 'blocks') if n.startswith('HANDOVER-'))
        self.assertEqual([n.split('-')[1] for n in names], markers)  # 생긴 표지는 지우지 않는다
        self.assertEqual(cr.STATE['lock_owned'], owned)              # __main__ 의 BLOCKED-RUNNER 기록 여부
        for k, v in self.listing0.items():
            self.assertEqual(ho.listing(self.dir / 'blocks')[k], v)  # 기존 표지 바이트 그대로
        # 다시 실행: 같은 배치는 run-once, 새 배치·새 승인은 표지가 남아 있으면 거절(자동 재시도 0)
        with self.assertRaises(RuntimeError) as e2:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(ap))
        self.assertEqual(str(e2.exception), 'ALREADY_RAN')
        cr.STATE['lock_owned'] = False
        root2, ap2 = self.make_succ(NEXT2, block_listing=self.listing0)
        if markers:
            self.refuse(root2, ap2, ['block_dir_exactly_recorded', 'not_handed_over_before'])
        return root2, ap2

    def nth_fsync(self, n):
        """consume 안의 n 번째 fsync 만 실패(1=승인 사본, 2=HANDOVER 표지, 3=승인 소비 표지). history.json 등 앞선 기록은 세지 않는다."""
        import contextlib
        calls = {'n': 0, 'on': False}
        real_fsync, real_consume = os.fsync, ho.consume

        def f(fd):
            if calls['on']:
                calls['n'] += 1
                if calls['n'] == n:
                    raise OSError('SYNTHETIC_FSYNC_FAILURE')
            return real_fsync(fd)

        def consume(*a, **k):
            calls['on'] = True
            try:
                return real_consume(*a, **k)
            finally:
                calls['on'] = False
        stack = contextlib.ExitStack()
        stack.enter_context(patch.object(ho.os, 'fsync', f))
        stack.enter_context(patch.object(ho, 'consume', consume))
        return stack

    def test_approval_copy_write_fails_nothing_consumed(self):
        root2, ap2 = self.fail_run(self.nth_fsync(1), 'SYNTHETIC_FSYNC_FAILURE', [], False)
        self.launch_handover(root2, ap2)                             # 표지가 없으므로 새 배치·새 승인은 진행 가능
        self.assertEqual(self.phase(), 'OBSERVING')

    def test_handover_marker_fsync_fails(self):
        self.fail_run(self.nth_fsync(2), 'SYNTHETIC_FSYNC_FAILURE', ['pair94'], True)

    def test_approval_marker_fsync_fails(self):
        self.fail_run(self.nth_fsync(3), 'SYNTHETIC_FSYNC_FAILURE', ['APPROVAL', 'pair94'], True)

    def test_handover_marker_verify_fails(self):
        real = ho.read_file

        def rf(p):
            b = real(p)
            return b + b'x' if pathlib.Path(p).name.startswith('HANDOVER-pair94') else b
        self.fail_run(patch.object(ho, 'read_file', rf), 'HANDOVER_MARKER_VERIFY_FAILED', ['pair94'], True)

    def test_block_dir_changed_during_consume(self):
        real = ho._write_excl

        def we(path, data):
            real(path, data)
            if pathlib.Path(path).name.startswith('HANDOVER-APPROVAL-'):
                (self.dir / 'blocks' / 'BLOCKED-DYNAMIC-94-20261203T090000000000Z.json').write_text('{}\n')
        self.fail_run(patch.object(ho, '_write_excl', we), 'BLOCK_DIR_CHANGED_DURING_CONSUME', ['APPROVAL', 'pair94'], True)

    def test_consumed_result_record_fails(self):
        real = base.record

        def rec(p, v):
            if pathlib.Path(p).name == ho.CONSUMED:
                raise OSError('SYNTHETIC_RECORD_FAILURE')
            return real(p, v)
        self.fail_run(patch.object(base, 'record', rec), 'SYNTHETIC_RECORD_FAILURE', ['APPROVAL', 'pair94'], True)


# ── 8. 경쟁·재실행·연쇄 ──────────────────────────────────────────────

class RaceAndRepeat(HandoverBase):
    def test_two_concurrent_runs_at_most_one_reaches_first_lease_path(self):
        self.prepare()
        r1, a1 = self.make_succ(NEXT)
        r2, a2 = self.make_succ(NEXT2)
        barrier = threading.Barrier(2, timeout=30)
        real = ho.consume
        reached, errors = [], []

        def consume(*a, **k):
            barrier.wait()                                          # 두 실행 모두 판정을 통과한 뒤 동시에 소비
            return real(*a, **k)

        def stub_run(cfg, folder, block_dir, baseline, expected, spec):
            reached.append(cfg['batch_name'])
            return {}
        base.SLEEP = self.clock.sleep

        def go(root, ap):
            try:
                cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(ap))
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
        with patch.object(ho, 'consume', consume), patch.object(cr, 'run', stub_run):
            ts = [threading.Thread(target=go, args=x) for x in ((r1, a1), (r2, a2))]
            [t.start() for t in ts]
            [t.join(60) for t in ts]
        self.assertEqual(len(reached), 1, (reached, errors))
        self.assertEqual(errors, ['HANDOVER_ALREADY_CONSUMED'])
        names = sorted(n for n in os.listdir(self.dir / 'blocks') if n.startswith('HANDOVER-'))
        self.assertEqual(len(names), 2)                             # 이긴 실행의 인계·승인 표지만
        self.assertEqual(self.new_posts(), [])

    def test_second_approval_same_handover_refused(self):
        self.prepare()
        listing0 = ho.listing(self.dir / 'blocks')
        root, ap = self.make_succ(NEXT)
        self.launch_handover(root, ap)
        self.assertEqual(self.phase(), 'OBSERVING')
        n = len(self.events)
        self.base_events = n
        ph = json.loads((self.folder / 'phase.json').read_text())
        self.others = [ph['observer_pid'], ph['watchdog_pid']]       # 인계 배치 감시가 살아 있다
        self.lease.granted = False                                   # 가정: 임대가 끊긴 상태에서도
        self.lease.get_shows_valid = False
        root2, ap2 = self.make_succ(NEXT2, block_listing=listing0)   # 같은 이전 배치·실행, 새 승인
        snap_lock = (self.dir / 'blocks' / 'RUN-LOCK').read_bytes()
        base.SLEEP = self.clock.sleep
        with self.assertRaises(RuntimeError) as e:
            cr.main(root2, self.dir / 'blocks', self.dir / 'prev', self.dir, approval=str(ap2))
        self.assertEqual(str(e.exception), 'HANDOVER_PRECONDITION_FAILED')
        failed = sorted(k for k, v in json.loads((root2 / 'history.json').read_text())['checks'].items() if not v)
        self.assertEqual(failed, ['block_dir_exactly_recorded', 'no_other_control_process', 'not_handed_over_before'])
        self.assertEqual((self.dir / 'blocks' / 'RUN-LOCK').read_bytes(), snap_lock)
        self.assertFalse((root2 / '01-DYNAMIC-94').exists())

    def test_same_approval_reused_for_other_batch_refused(self):
        self.prepare()
        root, ap = self.make_succ(NEXT)
        root2, _ = self.make_succ(NEXT2)
        self.refuse(root2, ap, ['approval_bound_to_record'])        # 다른 기록·다른 배치에 같은 승인 파일

    def test_chain_handover_refused_and_existing_modes_still_refused(self):
        self.prepare()
        root, ap = self.make_succ(NEXT)
        self.launch_handover(root, ap)
        self.assertEqual(self.phase(), 'OBSERVING')
        nxt = root
        ph = json.loads((nxt / '01-DYNAMIC-94' / 'phase.json').read_text())
        self.alive = {int((nxt / 'pid.txt').read_text()), ph['observer_pid'], ph['watchdog_pid']}
        self.others = [ph['observer_pid'], ph['watchdog_pid']]
        # 인계 뒤 기존 모드: 여전히 거절(잠금·차단·표지 그대로)
        self.base_events = len(self.events)
        for name, mode, pred, expect in ((NEXT2, 'adopt', NEXT, 'ADOPT_PRECONDITION_FAILED'),
                                         (NEXT3, 'takeover', NEXT, 'TAKEOVER_PRECONDITION_FAILED'),
                                         ('pair94-cont-20261203-r4', 'start', NEXT, 'HISTORY_NOT_CLOSED')):
            r = self.mode_root(name, mode, pred)
            base.SLEEP = self.clock.sleep
            with self.assertRaises(RuntimeError) as e:
                cr.main(r, self.dir / 'blocks', self.dir / 'prev', self.dir)
            self.assertEqual(str(e.exception), expect, name)
        self.assertEqual(self.new_posts(), [])
        base.SLEEP = self.sim.sleep                                  # 살아 있는 인계 배치 스레드는 시뮬레이터 시계로 되돌린다
        # 두 번째 계획 재기동 → 인계 배치도 계획 HOLD, 모두 종료
        ph = json.loads((nxt / '01-DYNAMIC-94' / 'phase.json').read_text())
        self.alive = {int((nxt / 'pid.txt').read_text()), ph['observer_pid'], ph['watchdog_pid']}
        self.pins['backend'] = dict(self.pins['backend'], image=NEW2_BE_IMAGE, started_at=NEW2_BE_AT)
        self.lease.boot, self.lease.granted = NEW2_BOOT, False
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None, max_seconds=1800)
        self.alive, self.others = set(), []
        self.assertIn(json.loads((nxt / '01-DYNAMIC-94' / 'observer-output' / 'hold.json').read_text())['reason'],
                      ho.PLANNED_HOLD_REASONS)
        self.clock.t += 120
        self.base_events = len(self.events)
        self.cur = nxt
        snap = self.snapshot()
        r5, a5 = self.make_succ('pair94-cont-20261203-r5', pred=nxt, be=(NEW2_BE_IMAGE, NEW2_BE_AT), boot=NEW2_BOOT)
        self.refuse(r5, a5, ['record_matches_config', 'record_shape'])   # 기록에 HANDOVER 표지가 있어 형식부터 거절
        self.assertEqual(self.snapshot(), snap)
        # 기록 형식을 건너뛰어도 이전 배치가 handover(=adopt 출신 아님)라 거절된다
        rec = self.build_record('pair94-cont-20261203-r6', 'f' * 64, pred=nxt)
        cfg = json.loads((r5 / 'run-config.json').read_text())
        res, _ = ho.predecessor_checks(rec, nxt, self.dir / 'blocks', cfg)
        self.assertFalse(res['predecessor_adopt_origin'])
        self.assertFalse(res['run_lock_is_predecessor_adopt'])
        self.assertFalse(res['not_handed_over_before'])

    def mode_root(self, name, mode, pred):
        root = self.dir / name
        root.mkdir()
        for n in cr.SOURCES:
            (root / n).write_bytes((HERE / n).read_bytes())
        raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: sha((HERE / n).read_bytes()) for n in cr.SOURCES}))
        (root / cr.MANIFEST).write_bytes(raw)
        cfg = {'batch_name': name, 'mode': mode, 'predecessor': pred, 'interval_budget': '11027.50', 'live203_reserve': '20050',
               'no_decision_grace_seconds': 4200, 'backend_started_at': NEW_BE_AT, 'frontend_started_at': tc.FE_AT,
               'allow_emergency_escalation': True, 'lease': dict(ta.LEASE, accepted_product_boot_id=ta.NEW_BOOT, review_pin=sha(raw)),
               'backend_image': NEW_BE_IMAGE, 'frontend_image': ta.FE_IMAGE}
        if mode == 'adopt':
            ev = b'{"synthetic": true}\n'
            (root / cr.EVIDENCE_DIR).mkdir()
            (root / cr.EVIDENCE_DIR / 'history-current.json').write_bytes(ev)
            reg = self.registration(backend={'image': NEW_BE_IMAGE, 'started_at': NEW_BE_AT, 'restarts': 0}, product_boot_id=ta.NEW_BOOT,
                                    evidence=[{'file': 'history-current.json', 'sha256': sha(ev)}])
            reg_raw = (json.dumps(reg, ensure_ascii=False, sort_keys=True, indent=1) + '\n').encode()
            (root / cr.REGISTRATION).write_bytes(reg_raw)
            cfg['adopt'] = {'registration_sha256': sha(reg_raw)}
        (root / 'run-config.json').write_text(json.dumps(cfg))
        return root


# ── 9. 최초 준비 뒤 상태 변경(최초 부여 POST 직전 재확인) ───────────────────

class AfterPrep(HandoverBase):
    def run_with(self, mutate, expect):
        self.prepare()
        root, ap = self.make_succ(NEXT)
        real = cm.arm

        def arm(*a, **k):
            r = real(*a, **k)
            mutate()
            return r
        with patch.object(cm, 'arm', arm):
            self.launch_handover(root, ap, until_observing=False)
            self.assertTrue(all(json.loads((root / 'history.json').read_text())['checks'].values()))
            self.assert_pregrant_hold(expect)

    def test_new_block_after_prep(self):
        self.run_with(lambda: base.record(self.dir / 'blocks' / 'BLOCKED-DYNAMIC-94-20261203T090000000000Z.json',
                                          {'sid': 94, 'reason': 'X', 'at': 'x'}), ['block_dir_exactly_expected'])

    def test_other_process_after_prep(self):
        self.run_with(lambda: self.monitor_others.append(424242), ['no_other_control_process'])

    def test_lease_taken_after_prep(self):
        self.run_with(lambda: setattr(self.lease, 'get_shows_valid', True), ['no_valid_lease_held'])

    def test_new_order_after_prep(self):
        self.run_with(lambda: self.w.t['orders'].append(tc.order(301, 'SELL', 'KRW-XRP', '5499.00000000', '2.74950000', '1.25000000',
                                                                 state='CANCELLED')), ['no_order_since_record'])

    def test_live215_started_after_prep(self):
        self.run_with(lambda: self.top_over.update(live215={'status': 'RUNNING'}), ['live215_known_not_running'])

    def test_record_or_approval_copy_changed_after_prep(self):
        self.run_with(lambda: (self.dir / NEXT / ho.APPROVAL_COPY).write_bytes(b'{}'), ['inputs_unchanged'])

    def test_server_clock_lost_after_prep(self):
        self.run_with(lambda: setattr(self, 'db_skew', 30), ['approval_not_future', 'approval_unexpired', 'server_time_confirmed'])

    def test_user_restart_after_prep_is_held_without_grant(self):
        """실행 변경은 감시기의 기존 adopt 실행 확인이 먼저 잡을 수 있다 — 어느 쪽이든 부여·정지 0."""
        self.prepare()
        root, ap = self.make_succ(NEXT)
        real = cm.arm

        def arm(*a, **k):
            r = real(*a, **k)
            self.w.t['started_epoch'] = tadopt.USER_STARTED + 600
            return r
        with patch.object(cm, 'arm', arm):
            self.launch_handover(root, ap, until_observing=False)
            self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None,
                         max_seconds=900)
        self.assertIsNotNone(self.hold())
        self.assertEqual(self.new_posts(), [])
        self.assertFalse(self.lease.granted)


# ── 10. 단위: /proc 판정·keeper 훅·감시기 설정 ────────────────────────────

class Units(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proc = pathlib.Path(self.tmp.name) / 'proc'
        self.proc.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, pid, argv):
        d = self.proc / str(pid)
        d.mkdir()
        (d / 'cmdline').write_bytes(b'\0'.join(argv) + b'\0')

    def test_pid_state(self):
        self.add(10, [b'python3', b'-I', b'/x/cont_monitor.py', b'/x/c.json'])
        self.add(11, [b'bash'])
        self.assertEqual(ho.pid_state(10, self.proc), 'control')
        self.assertEqual(ho.pid_state(11, self.proc), 'other')       # PID 재사용된 비제어 프로세스
        self.assertEqual(ho.pid_state(12, self.proc), 'dead')
        real = pathlib.Path.read_bytes

        def rb(p):
            if p.parent.name == '11':
                raise PermissionError('denied')
            return real(p)
        with patch.object(pathlib.Path, 'read_bytes', rb):
            with self.assertRaises(PermissionError):
                ho.pid_state(11, self.proc)

    def test_allowed_monitor_procs_identity_not_pid_only(self):
        out = pathlib.Path(self.tmp.name) / 'batch' / '01-DYNAMIC-94' / 'observer-output'
        out.mkdir(parents=True)
        cfgp = out.parent / 'observer-config.json'
        (out.parent / 'phase.json').write_text(json.dumps({'phase': 'ADMITTING', 'observer_pid': os.getpid(), 'watchdog_pid': 777}))
        me, parent = os.getpid(), os.getppid()
        self.add(me, [b'python3', b'-I', b'-u', b'/b/cont_monitor.py', str(cfgp).encode()])
        self.add(parent, [b'python3', b'-I', b'cont_runner.py', b'--handover-approval', b'a.json'])
        self.add(777, [b'python3', b'-I', b'-u', b'/b/cont_monitor.py', b'--watchdog', str(cfgp).encode()])
        self.add(888, [b'python3', b'/old/cont_monitor.py', b'/old/observer-config.json'])
        self.add(889, [b'python3', b'-I', b'/x/pair_runner.py'])
        self.add(890, [b'vim', b'notes.txt'])
        allowed = ho.allowed_monitor_procs(out, cfgp)
        self.assertEqual(ho.scan_control(allowed, self.proc), [888, 889])
        # 보조 감시 PID 가 다른 설정의 감시기로 재사용되면 허용하지 않는다
        (self.proc / '777' / 'cmdline').write_bytes(b'python3\0/b/cont_monitor.py\0--watchdog\0/other/observer-config.json\0')
        self.assertEqual(ho.scan_control(allowed, self.proc), [777, 888, 889])
        real = pathlib.Path.read_bytes

        def rb(p):
            if p.parent.name == '890':
                raise PermissionError('denied')
            return real(p)
        with patch.object(pathlib.Path, 'read_bytes', rb):
            with self.assertRaises(RuntimeError):
                ho.scan_control(allowed, self.proc)

    def test_keeper_pregrant_only_before_first_grant(self):
        calls, posts = [], []

        def api(method, path, body=None):
            if method == 'GET':
                return {'enabled': True, 'configValid': True, 'productBootId': ta.BOOT}
            posts.append(body)
            return {'target': 'DYNAMIC:94', 'productBootId': ta.BOOT, 'remainingMillis': 90000, 'firstGrant': not posts[:-1]}
        lines = []
        k = lk.Keeper(dict(ta.LEASE), pathlib.Path(self.tmp.name), api, lambda p, v: None, lambda p, v: lines.append(v),
                      kernel_boot=lambda: ta.KBOOT)
        k.pregrant = lambda: calls.append(1)
        health = {'ok': True}
        k.tick(0, 0, health, 'd')
        k.tick(31, 31, health, 'd')
        self.assertEqual((len(calls), len(posts), k.granted_once, k.halted), (1, 2, True, None))
        k2 = lk.Keeper(dict(ta.LEASE), pathlib.Path(self.tmp.name), api, lambda p, v: None, lambda p, v: lines.append(v),
                       kernel_boot=lambda: ta.KBOOT)
        k2.pregrant = lambda: 'approval_unexpired'
        posts.clear()
        e = k2.tick(0, 0, health, 'd')
        self.assertEqual((posts, k2.halted, e['api_post_called'], e['code']),
                         ([], 'HANDOVER_PREGRANT_REFUSED', False, 'HANDOVER_PREGRANT_REFUSED:approval_unexpired'))
        self.assertIsNone(k2.tick(100, 100, health, 'd'))           # halted — 다시 부르지 않는다
        k3 = lk.Keeper(dict(ta.LEASE), pathlib.Path(self.tmp.name), api, lambda p, v: None, lambda p, v: lines.append(v),
                       kernel_boot=lambda: ta.KBOOT)

        def boom():
            raise OSError('x')
        k3.pregrant = boom
        k3.tick(0, 0, health, 'd')
        self.assertEqual((posts, k3.halted), ([], 'HANDOVER_PREGRANT_REFUSED'))
        self.assertIsNone(lk.Keeper.pregrant)                       # 기본은 없음(start/takeover/adopt 불변)

    def test_monitor_config_handover_key_only_for_adopt(self):
        cfgd = {'kind': 'DYNAMIC', 'sid': 94, 'mode': 'start', 'interval_budget': '11027.50', 'live203_reserve': '20050',
                'no_decision_grace_seconds': 4200, 'baseline_started_epoch': tc.PREV_STARTED, 'backend_started_at': tc.BE_AT,
                'frontend_started_at': tc.FE_AT, 'output': 'o', 'block_dir': 'b', 'allow_emergency_escalation': True,
                'lease': dict(ta.LEASE), 'backend_image': ta.BE_IMAGE, 'frontend_image': ta.FE_IMAGE, 'adopt_expected_started_at': None}
        spec = {'batch_root': '/r', 'record_sha256': 'a' * 64, 'approval_sha256': 'b' * 64, 'block_dir_expected': {'RUN-LOCK': 'c' * 64},
                'predecessor_root': '/w/' + CUR}
        p = pathlib.Path(self.tmp.name) / 'c.json'
        for mode, sp, ok in (('start', spec, False), ('adopt', dict(spec, extra=1), False), ('adopt', None, False),
                             ('adopt', dict(spec, predecessor_root='/w/x'), False)):
            c = dict(cfgd, mode=mode, handover=sp)
            if mode == 'adopt':
                c.update(baseline_started_epoch=tadopt.USER_STARTED, adopt_expected_started_at=tadopt.USER_STARTED_KST)
            p.write_text(json.dumps(c))
            with self.assertRaises(RuntimeError):
                cm.load_config(p)
        c = dict(cfgd, mode='adopt', handover=spec, baseline_started_epoch=tadopt.USER_STARTED,
                 adopt_expected_started_at=tadopt.USER_STARTED_KST)
        p.write_text(json.dumps(c))
        self.assertEqual(cm.load_config(p)[0]['handover'], spec)

    def test_record_started_at_exact_microsecond(self):
        self.assertEqual(ho.kst_exact('2026-12-02T12:42:47.594155+09:00'), D('1796182967.594155'))
        self.assertEqual(ho.kst_exact('2026-12-02T12:42:47.5+09:00'), D('1796182967.5'))
        for bad in ('2026-12-02T12:42:47.594155Z', '2026-12-02 12:42:47+09:00', 1796182967.594155, None):
            with self.assertRaises(Exception):
                ho.kst_exact(bad)
        for bad in (True, 1796182967.594155, '1796182967.5941551', 'x'):
            with self.assertRaises(Exception):
                ho.exact_epoch(bad)

    def test_run_config_handover_keys(self):
        good = {'batch_name': NEXT, 'mode': 'handover', 'predecessor': CUR, 'interval_budget': '11027.50', 'live203_reserve': '20050',
                'no_decision_grace_seconds': 4200, 'backend_started_at': NEW_BE_AT, 'frontend_started_at': tc.FE_AT,
                'allow_emergency_escalation': True, 'lease': dict(ta.LEASE), 'backend_image': NEW_BE_IMAGE,
                'frontend_image': ta.FE_IMAGE, 'handover': {'record_sha256': 'a' * 64}}
        cr.validate_run_config(copy.deepcopy(good))
        for mut in (lambda c: c.pop('handover'), lambda c: c['handover'].update(x=1), lambda c: c['handover'].update(record_sha256='A' * 64),
                    lambda c: c.update(predecessor='pair94-20261201-r1'), lambda c: c.update(adopt={'registration_sha256': 'a' * 64})):
            c = copy.deepcopy(good)
            mut(c)
            with self.assertRaises(RuntimeError):
                cr.validate_run_config(c)


if __name__ == '__main__':
    unittest.main(verbosity=2)
