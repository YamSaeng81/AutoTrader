"""(12-03 CLI 후보) OBSERVING 확정 직후 1회 안내 — 외부 호출 0. python -I -B test_cli_notice.py

test_handover 의 결정적 시뮬레이터를 그대로 쓴다. 확인하는 것:
- 실제 인수(OBSERVING) 뒤 안내가 정확히 1회, 주/보조 PID·로그·heartbeat 경로·Ctrl+C 뜻을 담는다. 임대·제어 POST 는 기존과 같다.
- 최초 부여 전 보류(HANDOVER_NOT_ADMITTED)·사전 조건 거절에서는 안내가 없다.
- 출력이 실패해도(닫힌 터미널) 러너 흐름·예외·POST 가 바뀌지 않는다.
"""
import contextlib
import io
import json
import pathlib
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_handover as th  # noqa: E402  (경로·외부 호출 차단은 test_handover/test_cont 가 한다)

cr, lk, base = th.cr, th.lk, th.base
NOTICE = '[감시 인수 확인] OBSERVING'


class BrokenStdout(io.StringIO):
    def write(self, s):
        raise OSError('stdout closed')


class Notice(th.HandoverBase):
    def launch_capture(self, stream, root, ap, **kw):
        with contextlib.redirect_stdout(stream):
            runner = self.launch_handover(root, ap, **kw)
            return runner

    def test_notice_once_after_observing_with_pids_and_paths(self):
        self.prepare()
        root, ap = self.make_succ(th.NEXT)
        buf = io.StringIO()
        runner = self.launch_capture(buf, root, ap)
        self.assertEqual(self.phase(), 'OBSERVING')
        self.assertIsNone(runner.rc)                                  # 러너는 계속 감시 종료를 기다린다
        with contextlib.redirect_stdout(buf):
            self.proceed(200)                                         # 이후 갱신 동안 추가 출력 없음
        text = buf.getvalue()
        self.assertEqual(text.count(NOTICE), 1, text)
        ph = json.loads((self.folder / 'phase.json').read_text())
        for needle in ('PID %s' % ph['observer_pid'], 'PID %s' % ph['watchdog_pid'], str(self.folder / 'observer.log'),
                       str(self.folder / 'watchdog.log'), str(self.out / 'heartbeat.json'), str(self.out / 'watchdog-heartbeat.json'),
                       'Ctrl+C 는 이 대기(부모 러너)만 끝내며', '모드 handover'):
            self.assertIn(needle, text)
        self.assertNotIn('CANCEL', text)                              # 명시 중단(보유 청산) 방법은 안내하지 않는다
        self.assertEqual(self.new_posts()[:1], ['LEASE_POST'])
        self.assertEqual(self.control_posts(), [])

    def test_no_notice_when_not_admitted(self):
        self.prepare()
        now = self.clock.wall()
        root, ap = self.make_succ(th.NEXT, ap_mut=lambda a, r: a.update(approved_at_kst=th.kst(now - 100), expires_at_kst=th.kst(now + 2)))
        buf = io.StringIO()
        self.launch_capture(buf, root, ap, until_observing=False)
        with contextlib.redirect_stdout(buf):
            self.assert_pregrant_hold(['approval_unexpired'])         # 기존 시험과 같은 보류·POST 0·HANDOVER_NOT_ADMITTED
        self.assertNotIn(NOTICE, buf.getvalue())
        self.assertNotIn('OBSERVING', buf.getvalue())

    def test_no_notice_when_precondition_refused(self):
        self.prepare()
        self.lease.get_shows_valid = True
        root, ap = self.make_succ(th.NEXT)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.refuse(root, ap, ['no_valid_lease_held'])
        self.assertNotIn(NOTICE, buf.getvalue())

    def test_print_failure_does_not_change_flow(self):
        self.prepare()
        root, ap = self.make_succ(th.NEXT)
        runner = self.launch_capture(BrokenStdout(), root, ap)
        self.assertEqual(self.phase(), 'OBSERVING')
        self.assertIsNone(runner.rc)
        self.assertIsNone(runner.exc)
        self.proceed(200)
        self.assertEqual(self.new_posts()[:1], ['LEASE_POST'])
        self.assertEqual(self.control_posts(), [])
        self.assertIsNone(self.hold())

    def test_notice_text_unit(self):
        import pathlib
        t = cr.observing_notice({'mode': 'adopt'}, pathlib.Path('/b/r1/01-DYNAMIC-94'), pathlib.Path('/b/r1/01-DYNAMIC-94/observer-output'), 11, 12)
        self.assertTrue(t.startswith(NOTICE))
        self.assertEqual(len(t.splitlines()), 6)
        self.assertIn('PID 11', t)
        self.assertIn('PID 12', t)


if __name__ == '__main__':
    th.unittest.main(verbosity=2)
