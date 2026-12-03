"""계획 배포 뒤 인계 공백의 현행 반례 — 외부 호출 0. python -I -B test_handover_gap.py

대상 코드: execguard-final-20261203/monitor-r6 고정본(핀 362267c9…)을 그대로 import 한다(읽기만, 바이트코드 미생성).
실제 cr.main → cr.run → cm.main/cm.watchdog → lease_keeper 를 r6 시험 대역(test_admission.Sim·FakeLease, test_adopt.AdoptBase)으로
돌린다. DB·계좌·임대 API·docker 핀·/proc 은 대역이고 값은 합성이다. 운영 파일·잠금·임대·세션은 건드리지 않는다.

장면: (1) 사용자가 직접 시작한 #94 를 adopt 로 인수해 OBSERVING·임대 유효(현재 실제 r3 와 같은 모양)
      (2) 그 상태에서 새 인수(adopt·takeover) 시도 → 거절
      (3) 계획된 backend 재기동(이미지·기동 시각·제품 boot 변경, 제품 임대 소실) → 감시기 정지 없이 HOLD
      (4) 모든 감시 프로세스가 끝난 뒤 새 핀으로 adopt·takeover·start 시도 → 모두 거절
각 거절은 기대 결과다. 잠금·차단·ADOPT 표지 삭제나 과거 final/phase 위조는 하지 않고, 거절 전후 파일 해시가 같은지 본다.
"""
import hashlib
import json
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
R6 = pathlib.Path(__file__).resolve().parent.parent / 'execguard-final-20261203' / 'monitor-r6'
sys.path.insert(0, str(R6))

import test_admission as ta  # noqa: E402
import test_cont as tc  # noqa: E402   # subprocess/urlopen 차단
import test_adopt as tadopt  # noqa: E402
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import cont_runner as cr  # noqa: E402

CUR = 'pair94-cont-20261202-r2'          # 현재 실제 r3 감시 배치 이름
STAGED = 'pair94-cont-20261202-r1'
NEXT = 'pair94-cont-20261203-r1'
NEXT2 = 'pair94-cont-20261203-r2'
NEXT3 = 'pair94-cont-20261203-r3'
NEW_BE_IMAGE = 'sha256:' + 'b2' * 32     # 합성: 계획 배포 뒤 backend 이미지
NEW_BE_AT = '2026-12-03T03:00:00.123456789Z'
OBSERVER_PIDS = (282399, 282703)        # 실제 주/보조 감시 PID 모양(합성 대역에서 생존 여부만 흉내)


class Gap(tadopt.AdoptBase):
    OBSERVER_LOOPS = 400

    def setUp(self):
        super().setUp()
        self.alive = set()
        self.saved_alive = cr.pid_alive
        cr.pid_alive = lambda pid, marker: pid is not None and int(pid) in self.alive   # Windows 에 /proc 없음 — 생존만 대역

    def tearDown(self):
        cr.pid_alive = self.saved_alive
        super().tearDown()

    # 새 핀으로 등록·설정을 만든다(make_root 와 같고 backend/boot 만 바꾼다).
    def make_root2(self, name, mode, predecessor, be_image=ta.BE_IMAGE, be_at=tc.BE_AT, boot=ta.BOOT):
        root = self.dir / name
        root.mkdir()
        for n in cr.SOURCES:
            (root / n).write_bytes((R6 / n).read_bytes())
        raw = cr.manifest_bytes(cr.policy_manifest(cm.PRODUCT, {n: hashlib.sha256((R6 / n).read_bytes()).hexdigest()
                                                               for n in cr.SOURCES}))
        (root / cr.MANIFEST).write_bytes(raw)
        cfg = {'batch_name': name, 'mode': mode, 'predecessor': predecessor, 'interval_budget': '11027.50',
               'live203_reserve': '20050', 'no_decision_grace_seconds': 4200, 'backend_started_at': be_at,
               'frontend_started_at': tc.FE_AT, 'allow_emergency_escalation': True,
               'lease': dict(ta.LEASE, accepted_product_boot_id=boot, review_pin=hashlib.sha256(raw).hexdigest()),
               'backend_image': be_image, 'frontend_image': ta.FE_IMAGE}
        if mode == 'adopt':
            ev = b'{"synthetic": true}\n'
            (root / cr.EVIDENCE_DIR).mkdir()
            (root / cr.EVIDENCE_DIR / 'history-current.json').write_bytes(ev)
            reg = self.registration(backend={'image': be_image, 'started_at': be_at, 'restarts': 0}, product_boot_id=boot,
                                    evidence=[{'file': 'history-current.json', 'sha256': hashlib.sha256(ev).hexdigest()}])
            reg_raw = (json.dumps(reg, ensure_ascii=False, sort_keys=True, indent=1) + '\n').encode()
            (root / cr.REGISTRATION).write_bytes(reg_raw)
            cfg['adopt'] = {'registration_sha256': hashlib.sha256(reg_raw).hexdigest()}
        (root / 'run-config.json').write_text(json.dumps(cfg))
        return root

    def snapshot(self):
        """잠금·차단·ADOPT 표지·현재 배치 전체의 파일 해시(거절 전후 불변 확인용)."""
        out = {}
        for top in (self.dir / 'blocks', self.dir / CUR):
            for p in sorted(top.rglob('*')):
                if p.is_file():
                    out[str(p.relative_to(self.dir))] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out

    def attempt(self, root):
        snap, n_ev = self.snapshot(), len(self.events)
        base.SLEEP = self.clock.sleep
        with self.assertRaises(RuntimeError) as e:
            cr.main(root, self.dir / 'blocks', self.dir / 'prev', self.dir)
        new = [ev for _, ev in self.events[n_ev:] if not ev.startswith('GET ') and ev != 'LEASE_GET']
        self.assertEqual(new, [])                                   # 제어·임대 POST 0(읽기만)
        self.assertEqual(self.snapshot(), snap)                     # 잠금·차단·표지·현재 배치 파일 불변
        self.assertFalse((root / '01-DYNAMIC-94').exists())         # 감시기를 띄우지 않았다
        hist = json.loads((root / 'history.json').read_text()) if (root / 'history.json').exists() else None
        failed = sorted(k for k, v in hist['checks'].items() if not v) if hist else None
        return str(e.exception), failed, hist

    def start_current(self):
        root = self.make_root(name=CUR)
        self.launch(root)
        self.assertEqual(self.phase(), 'OBSERVING', self.events)
        self.assertTrue(self.lease.granted)
        ph = json.loads((self.folder / 'phase.json').read_text())
        self.alive = {int((root / 'pid.txt').read_text()), ph['observer_pid'], ph['watchdog_pid']}
        self.others = list(OBSERVER_PIDS)                           # 다른 제어 감시 프로세스가 보인다
        return root

    def planned_restart(self, pins_only=False):
        """계획 배포: backend 이미지·기동 시각 변경, 제품 boot 변경, 제품 메모리 임대 소실. #94 는 같은 started_epoch 로 RUNNING.

        pins_only: docker 핀 변화가 임대 갱신보다 먼저 보이는 순서(boot 는 그대로) — 감시기의 PIN_CHANGED 경로."""
        self.pins['backend'] = dict(self.pins['backend'], image=NEW_BE_IMAGE, started_at=NEW_BE_AT)
        if not pins_only:
            self.lease.boot = ta.NEW_BOOT
            self.lease.granted = False
        self.sim.run(until=lambda: all(p.rc is not None for p in self.procs.values()) and self.runner.rc is not None,
                     max_seconds=1800)
        self.alive, self.others = set(), []                         # 러너·주감시·보조 감시 모두 종료

    # ── 1. 현재 r3 생존·임대 유효 ─────────────────────────────────────
    def test_1_live_current_refuses_new_adopt_and_takeover(self):
        self.start_current()
        msg, failed, _ = self.attempt(self.make_root2(NEXT, 'adopt', CUR))
        self.assertEqual(msg, 'ADOPT_PRECONDITION_FAILED')
        self.assertEqual(failed, ['continuous_lock_absent', 'no_other_control_process', 'no_valid_lease_held',
                                  'predecessor_closed', 'session_not_adopted_before'])
        msg, failed, _ = self.attempt(self.make_root2(NEXT2, 'takeover', CUR))
        self.assertEqual(msg, 'TAKEOVER_PRECONDITION_FAILED')
        self.assertEqual(failed, ['predecessor_processes_dead'])
        self.assertEqual(self.control_posts(), [])
        self.assertEqual(self.blocked(), [])

    # ── 2. 계획 재기동 → 감시기 HOLD ──────────────────────────────────
    def test_2_planned_restart_holds_without_stop(self):
        self.start_current()
        n = len(self.lease_posts())
        self.planned_restart()
        h = self.hold()
        self.assertIsNotNone(h, self.events[-20:])
        self.assertEqual(h['status'], cm.HOLD_STATUS)
        self.assertEqual(self.control_posts(), [])                  # 정지·청산 POST 0
        self.assertTrue(self.blocked())
        self.assertFalse((self.out / 'final.json').exists())        # final 없음 — HOLD 는 error.json 만
        self.assertFalse((self.root / 'final.json').exists())
        self.assertFalse((self.root / 'error.json').exists())       # 러너 루트 종료 기록 없음(직접 main 호출·Ctrl+C 와 같음)
        self.assertEqual(str(self.runner.exc), 'OBSERVER_UNCONFIRMED_FINAL')
        self.assertEqual(self.w.t['status'], 'RUNNING')
        print('\n[HOLD reason]', h['reason'], '| blocked:', self.blocked(), '| lease posts after restart:',
              len(self.lease_posts()) - n, file=sys.stderr)

    def test_2b_pin_change_seen_first_holds_pin_changed(self):
        self.start_current()
        self.planned_restart(pins_only=True)
        self.assertEqual(self.hold()['reason'], 'PIN_CHANGED')
        self.assertEqual(self.control_posts(), [])
        self.assertTrue(self.blocked())
        self.lease.boot, self.lease.granted = ta.NEW_BOOT, False       # 재기동 완료(임대 소실)
        new = dict(be_image=NEW_BE_IMAGE, be_at=NEW_BE_AT, boot=ta.NEW_BOOT)
        msg, failed, _ = self.attempt(self.make_root2(NEXT, 'adopt', CUR, **new))
        self.assertEqual(failed, ['continuous_blocks_clear', 'continuous_lock_absent', 'predecessor_closed',
                                  'session_not_adopted_before'])
        msg, failed, _ = self.attempt(self.make_root2(NEXT2, 'takeover', CUR, **new))
        self.assertEqual(failed, ['predecessor_no_stop_or_unknown_start'])

    # ── 3. HOLD 뒤 새 핀으로 승계 시도 → 모두 거절 ─────────────────────
    def test_3_after_hold_every_existing_mode_refuses(self):
        self.start_current()
        self.planned_restart()
        reason = self.hold()['reason']
        new = dict(be_image=NEW_BE_IMAGE, be_at=NEW_BE_AT, boot=ta.NEW_BOOT)

        msg, failed, hist = self.attempt(self.make_root2(NEXT, 'adopt', CUR, **new))
        self.assertEqual(msg, 'ADOPT_PRECONDITION_FAILED')
        self.assertEqual(failed, ['continuous_blocks_clear', 'continuous_lock_absent', 'predecessor_closed',
                                  'session_not_adopted_before'])
        self.assertEqual(hist['predecessor_state'], 'RAN_NOT_CLOSED:')   # 프로세스는 모두 죽었지만 루트 final/error 없음

        msg, failed, _ = self.attempt(self.make_root2(NEXT2, 'takeover', CUR, **new))
        self.assertEqual(msg, 'TAKEOVER_PRECONDITION_FAILED')
        self.assertEqual(failed, ['predecessor_no_stop_or_unknown_start'])   # hold.json·error.json

        msg, failed, _ = self.attempt(self.make_root2(NEXT3, 'start', CUR, **new))
        self.assertEqual(msg, 'HISTORY_NOT_CLOSED')
        self.assertEqual(failed, ['dyn94_stopped_real_settled', 'predecessor_final_complete_gate_pass'])

        # 예전 핀 그대로 다시 쓰는 것도 거절(검토하지 않은 코드·기동에 요청하지 않음)
        old = self.make_root2('pair94-cont-20261203-r4', 'adopt', CUR)
        snap = self.snapshot()
        with self.assertRaises(RuntimeError) as e:
            cr.main(old, self.dir / 'blocks', self.dir / 'prev', self.dir)
        self.assertEqual(str(e.exception), 'RUNTIME_PIN_MISMATCH')
        self.assertEqual(self.snapshot(), snap)

        self.assertEqual(self.control_posts(), [])
        self.assertFalse(self.lease.granted)                        # 재기동 뒤 임대 부여 0 → 제품 무임대 관문으로 신규 매수 차단
        print('\n[after HOLD %s] adopt/takeover/start refused; blocks: %s' % (reason, sorted(
            p.name for p in (self.dir / 'blocks').iterdir())), file=sys.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
