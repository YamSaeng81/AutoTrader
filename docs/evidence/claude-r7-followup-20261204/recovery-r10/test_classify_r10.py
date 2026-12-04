"""r10 최초 부여 파일 검증·러너 단계 구분 시험 — review-cause-r7 반례2(손상 JSON·빈 객체·first_grant=false 가 성공 분류).

python -I -B -X utf8 test_classify_r10.py                       (r10 classify 대상)
CLASSIFY_CODE_DIR=<r9 폴더> python -I -B -X utf8 test_classify_r10.py   (수정 전 r9 classify 로 같은 반례를 돌려 잘못된 결과를 보존)
모든 파일은 임시 폴더의 합성이다. 외부 호출(subprocess·소켓)은 막는다. 각 경우 분류 전후 입력 바이트 불변을 단언한다.
"""
import json
import os
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
CODE = pathlib.Path(os.environ.get('CLASSIFY_CODE_DIR') or HERE).resolve()
sys.path.insert(0, str(CODE))
sys.path.insert(1, str(HERE))
import classify as cl  # noqa: E402
import test_classify as tc  # noqa: E402  (Fixture·Base·외부 호출 차단을 그대로 쓴다)

assert pathlib.Path(cl.__file__).resolve().parent == CODE, cl.__file__
assert tc.cl is cl

BOOT = '0c8b0dc9-ef86-4748-91aa-67adf8e80a13'
GOOD = {'at': 1796361892.7125137, 'first_grant': True, 'product_boot_id': BOOT, 'target': 'DYNAMIC:94', 'ttl_seconds': 90}
SUCCESS = {'TRANSITION_ADMITTED_OBSERVING', 'NEXT_PLANNED_DEPLOY_HOLD', 'POST_GRANT_HOLD_OTHER', 'POST_GRANT_FINAL'}
INVALID = 'GRANT_EVIDENCE_INVALID'
NOT_OBS = 'TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING'


class R10(tc.Base):
    def admitted(self, grant_bytes=None, phase='OBSERVING', lease_cfg=True):
        """r9 원문 순서: 소비 → 감시기 설정(lease 포함) → phase → 부여 표지 → lease.jsonl 성공 행."""
        f = self.f.consumed_through('monitor')
        cfg = {'mode': 'adopt', 'transition': {}}
        if lease_cfg:
            cfg['lease'] = {'holder': 'pair94-cont', 'review_pin': 'c' * 64, 'accepted_product_boot_id': BOOT,
                            'accepted_kernel_boot_id': '11111111-2222-3333-4444-555555555555'}
        tc.wj(f.b / cl.FOLDER / 'observer-config.json', cfg)
        if phase is None:
            (f.b / cl.FOLDER / 'phase.json').unlink()
        elif isinstance(phase, bytes):
            (f.b / cl.FOLDER / 'phase.json').write_bytes(phase)
        else:
            tc.wj(f.b / cl.FOLDER / 'phase.json', {'phase': phase, 'observer_pid': 2563088, 'watchdog_pid': 2563412})
        f.lease({'at': 1.0, 'ok': True, 'first_grant': True, 'remaining_seconds': 90},
                {'at': 31.0, 'ok': True, 'first_grant': False, 'remaining_seconds': 90})
        f.out.mkdir(parents=True, exist_ok=True)
        (f.out / cl.GRANTED).write_bytes(grant_bytes if grant_bytes is not None else (json.dumps(GOOD) + '\n').encode())
        return f

    def assert_invalid(self, grant_bytes, why, **kw):
        self.admitted(grant_bytes, **kw)
        r = self.run_()
        self.assertNotIn(r['state'], SUCCESS, r['state'])
        self.assertEqual(r['state'], INVALID, r)
        self.assertTrue(any(why in a for a in r['anomalies']), (why, r['anomalies'], r['report'].get('grant_evidence')))
        self.assertTrue(any('부여 근거' in x for x in r['forbidden']))
        self.assertIn('서버 임대 상태', r['unconfirmed_by_design'])
        return r


def g(**over):
    d = dict(GOOD, **over)
    return (json.dumps({k: v for k, v in d.items() if v is not DROP}) + '\n').encode()


DROP = object()


class ReviewCounterexamples(R10):
    """총괄 probe.py 세 경우 — r9 는 모두 TRANSITION_ADMITTED_OBSERVING."""

    def test_invalid_json(self):
        self.assert_invalid(b'not-json', 'JSONDecodeError')

    def test_empty_object(self):
        self.assert_invalid(b'{}', 'MISSING:at')

    def test_first_grant_false_only(self):
        self.assert_invalid(b'{"first_grant":false}', 'NOT_FIRST_GRANT')


class FieldChecks(R10):
    def test_each_field_missing(self):
        for k in sorted(GOOD):
            with self.subTest(k=k):
                self.tearDown()
                self.setUp()
                self.assert_invalid(g(**{k: DROP}), 'MISSING:' + k)

    def test_each_field_null(self):
        for k in sorted(GOOD):
            with self.subTest(k=k):
                self.tearDown()
                self.setUp()
                self.assert_invalid(g(**{k: None}), 'NULL:' + k)

    def test_wrong_types(self):
        for over, why in (({'at': '1796361892.7'}, 'INVALID:at'), ({'at': True}, 'INVALID:at'), ({'at': 0}, 'INVALID:at'),
                          ({'at': -5.0}, 'INVALID:at'), ({'first_grant': 1}, 'INVALID:first_grant'),
                          ({'first_grant': 'true'}, 'INVALID:first_grant'), ({'ttl_seconds': 90.0}, 'INVALID:ttl_seconds'),
                          ({'ttl_seconds': '90'}, 'INVALID:ttl_seconds'), ({'ttl_seconds': True}, 'INVALID:ttl_seconds'),
                          ({'target': 94}, 'INVALID:target'), ({'product_boot_id': 'boot'}, 'INVALID:product_boot_id'),
                          ({'product_boot_id': BOOT.upper()}, 'INVALID:product_boot_id')):
            with self.subTest(over=over):
                self.tearDown()
                self.setUp()
                self.assert_invalid(g(**over), why)

    def test_policy_mismatch(self):
        for over, why in (({'target': 'DYNAMIC:95'}, 'MISMATCH:target'), ({'target': 'LIVE:203'}, 'MISMATCH:target'),
                          ({'ttl_seconds': 60}, 'MISMATCH:ttl_seconds'),
                          ({'product_boot_id': 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'}, 'MISMATCH:product_boot_id')):
            with self.subTest(over=over):
                self.tearDown()
                self.setUp()
                self.assert_invalid(g(**over), why)

    def test_boot_reference_unknown(self):
        self.assert_invalid(g(), 'BOOT_REFERENCE_UNKNOWN', lease_cfg=False)

    def test_duplicate_key_and_non_finite(self):
        for raw, why in ((b'{"at": 1.0, "at": 2.0, "first_grant": true, "product_boot_id": "%s", "target": "DYNAMIC:94", "ttl_seconds": 90}'
                          % BOOT.encode(), 'DUPLICATE_KEY:at'),
                         (g(at=DROP)[:-2] + b', "at": NaN}\n', 'NON_FINITE:NaN'),
                         (g(at=DROP)[:-2] + b', "at": Infinity}\n', 'NON_FINITE:Infinity'),
                         (g(at=DROP)[:-2] + b', "at": 1e999}\n', 'INVALID:at')):
            with self.subTest(raw=raw):
                self.tearDown()
                self.setUp()
                self.assert_invalid(raw, why)

    def test_not_object_and_extra_key(self):
        self.assert_invalid(b'[1, 2]\n', 'NOT_OBJECT')
        self.tearDown()
        self.setUp()
        self.assert_invalid(g(note='x'), 'UNEXPECTED_KEY:note')

    def test_invalid_grant_blocks_post_grant_states(self):
        """부여 근거가 없으면 보류·종료 기록이 있어도 '전환 성공 뒤' 상태로 분류하지 않는다."""
        for extra in ('hold', 'final'):
            with self.subTest(extra=extra):
                self.tearDown()
                self.setUp()
                self.admitted(b'{}')
                if extra == 'hold':
                    self.f.hold('PIN_CHANGED')
                else:
                    tc.wj(self.f.out / 'final.json', {'status': 'STOPPED', 'reason': 'X'})
                r = self.run_(INVALID)
                if extra == 'hold':
                    self.assertEqual(r['report']['hold']['reason'], 'PIN_CHANGED')


class ValidGrantAndPhase(R10):
    def test_valid_grant_observing(self):
        self.admitted()
        r = self.run_('TRANSITION_ADMITTED_OBSERVING')
        self.assertEqual(r['report']['grant_evidence'], 'VALID')
        self.assertEqual(r['report']['runner_phase'], 'OBSERVING')
        self.assertEqual(r['anomalies'], [])
        for x in ('프로세스 생존(/proc 읽지 않음)', '서버 임대 상태'):
            self.assertIn(x, r['unconfirmed_by_design'])
        self.assertTrue(any('현재 임대 유효' in x for x in r['unconfirmed_by_design']))

    def test_valid_grant_runner_phase_admitting(self):
        """운영 12-04 14:26 모양: 유효한 최초 부여 + phase ADMITTING. OBSERVING 으로 추정하지 않는다."""
        self.admitted(phase='ADMITTING')
        r = self.run_(NOT_OBS)
        self.assertEqual(r['report']['grant_evidence'], 'VALID')
        self.assertEqual(r['report']['runner_phase'], 'ADMITTING')
        self.assertTrue(any('phase.json' in x for x in r['forbidden']))
        self.assertIn('서버 임대 상태', r['unconfirmed_by_design'])

    def test_phase_missing_or_corrupt(self):
        for phase, want in ((None, cl.ABSENT), (b'{bad', cl.UNKNOWN), (b'{"phase": null}', cl.UNKNOWN), (b'{"phase": 3}', cl.UNKNOWN),
                            (b'{"phase": "ARMING"}', 'ARMING')):
            with self.subTest(phase=phase):
                self.tearDown()
                self.setUp()
                self.admitted(phase=phase)
                r = self.run_(NOT_OBS)
                self.assertEqual(r['report']['runner_phase'], want)

    def test_valid_grant_post_grant_states_unchanged(self):
        for reason in sorted(cl.PLANNED_HOLD_REASONS):
            with self.subTest(reason=reason):
                self.tearDown()
                self.setUp()
                self.admitted(phase='ADMITTING')
                self.f.hold(reason)
                self.run_('NEXT_PLANNED_DEPLOY_HOLD')
        self.tearDown()
        self.setUp()
        self.admitted()
        self.f.hold('EXEC_CHANGED')
        self.run_('POST_GRANT_HOLD_OTHER')
        self.tearDown()
        self.setUp()
        self.admitted()
        tc.wj(self.f.out / 'final.json', {'status': 'STOPPED', 'reason': 'X'})
        self.run_('POST_GRANT_FINAL')


class Doc(unittest.TestCase):
    def test_recovery_doc_lists_new_states(self):
        doc = (HERE / 'RECOVERY.md').read_text(encoding='utf-8')
        for k in (INVALID, NOT_OBS):
            self.assertIn('`%s`' % k, doc)
            self.assertIn(k, cl.GUIDE)


if __name__ == '__main__':
    print('CODE_DIR', CODE.name)
    unittest.main(verbosity=2)
