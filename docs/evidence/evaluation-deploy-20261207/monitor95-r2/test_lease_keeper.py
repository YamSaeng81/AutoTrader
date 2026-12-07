"""감시 임대 갱신기 시험 — 외부 호출 0. python -I test_lease_keeper.py

test_cont 의 가짜 세계(DB·한도·계좌·시작/정지·핀·시계)를 그대로 쓰고, 제품 임대 API 는 아래 FakeLease 가 대신한다.
이 시험은 감시기 쪽 규칙(언제 부르는가·실패 처리·정지 0)만 본다. 제품 판정·저장은 web-api SupervisionLeasePgTest 가 본다.
"""
import io
import json
import pathlib
import sys
import unittest
import urllib.error

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_cont as tc  # noqa: E402   # 외부 호출 차단도 여기서 걸린다
import pair_monitor as base  # noqa: E402
import cont_monitor as cm  # noqa: E402
import lease_api  # noqa: E402
import lease_keeper as lk  # noqa: E402

BOOT = '11111111-2222-4333-8444-555555555555'
KBOOT = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
PIN = 'f' * 64
LCFG = {'holder': 'pair95-cont', 'review_pin': PIN, 'accepted_product_boot_id': BOOT, 'accepted_kernel_boot_id': KBOOT}


class FakeLease:
    """제품 임대의 최소 대역 — 응답 형식만 흉내 낸다(판정 정확성은 제품 시험 몫)."""

    def __init__(self):
        self.boot = BOOT
        self.enabled = True
        self.reject = None          # 갱신 거절 코드
        self.view_fail = False
        self.calls = []
        self.granted = False

    def api(self, method, path, body=None):
        if not lease_api.allowed(method, path, body):
            raise ValueError('PATH_METHOD_OR_BODY_REJECTED')
        self.calls.append((method, path))
        if method == 'GET':
            if self.view_fail:
                raise ValueError('HTTP_NON_SUCCESS')
            return {'enabled': self.enabled, 'configValid': self.enabled, 'productBootId': self.boot, 'targets': []}
        if self.reject:
            raise lease_api.LeaseRejected(self.reject)
        first = not self.granted
        self.granted = True
        return {'target': 'DYNAMIC:95', 'firstGrant': first, 'remainingMillis': 90000, 'productBootId': self.boot}

    def posts(self):
        return [p for m, p in self.calls if m == 'POST']


class Adapter(unittest.TestCase):
    def test_allowlist_only_two_paths_and_strict_body(self):
        good = {'target': 'DYNAMIC:95', 'holder': 'h', 'productBootId': BOOT, 'pin': PIN, 'ttlSeconds': 90}
        self.assertTrue(lease_api.allowed('GET', lease_api.GET_PATH, None))
        self.assertTrue(lease_api.allowed('POST', lease_api.POST_PATH, good))
        rejects = [('GET', lease_api.GET_PATH, good), ('POST', lease_api.GET_PATH, good), ('GET', lease_api.POST_PATH, None),
                   ('POST', '/api/v1/dynamic-sessions/95/stop', good), ('POST', '/api/v1/dynamic-sessions/95/emergency-stop', good),
                   ('DELETE', lease_api.GET_PATH, None)]
        for ttl in (True, 0, -1, 91, 90.0, '90', None):
            rejects.append(('POST', lease_api.POST_PATH, dict(good, ttlSeconds=ttl)))
        rejects += [('POST', lease_api.POST_PATH, dict(good, target='DYNAMIC:94')),
                    ('POST', lease_api.POST_PATH, dict(good, extra=1)),
                    ('POST', lease_api.POST_PATH, {k: v for k, v in good.items() if k != 'pin'}),
                    ('POST', lease_api.POST_PATH, dict(good, holder='a\nb'))]
        for r in rejects:
            self.assertFalse(lease_api.allowed(*r), r)
            with self.assertRaises(ValueError):
                lease_api.request(r[0], r[1], 'tok', r[2], opener=lambda *a, **k: self.fail('called'))

    def test_http_409_maps_to_product_code_and_success_parses(self):
        good = {'target': 'DYNAMIC:95', 'holder': 'h', 'productBootId': BOOT, 'pin': PIN, 'ttlSeconds': 90}
        sent = []

        def conflict(req, timeout):
            sent.append((req.get_method(), req.full_url, json.loads(req.data), req.headers.get('Authorization')))
            raise urllib.error.HTTPError(req.full_url, 409, 'Conflict', {}, io.BytesIO(
                b'{"success":false,"error":{"code":"SUPERVISION_LEASE_BOOT_MISMATCH","message":"x"}}'))
        with self.assertRaises(lease_api.LeaseRejected) as e:
            lease_api.request('POST', lease_api.POST_PATH, 'tok', good, opener=conflict)
        self.assertEqual(e.exception.code, 'SUPERVISION_LEASE_BOOT_MISMATCH')
        self.assertEqual(sent[0][0:2], ('POST', 'http://127.0.0.1:8080' + lease_api.POST_PATH))
        self.assertEqual(sent[0][2], good)
        self.assertEqual(sent[0][3], 'Bearer tok')

        def other(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 401, 'Unauthorized', {}, io.BytesIO(b'<html>'))
        with self.assertRaises(lease_api.LeaseRejected) as e2:
            lease_api.request('GET', lease_api.GET_PATH, 'tok', opener=other)
        self.assertEqual(e2.exception.code, 'HTTP_401')

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"success":true,"data":{"productBootId":"' + BOOT.encode() + b'"}}'
        self.assertEqual(lease_api.request('GET', lease_api.GET_PATH, 'tok', opener=lambda r, timeout: Resp())['productBootId'], BOOT)

    def test_config_validation(self):
        lk.validate(dict(LCFG))
        for bad in (dict(LCFG, extra=1), {k: v for k, v in LCFG.items() if k != 'review_pin'}, dict(LCFG, review_pin='F' * 64),
                    dict(LCFG, accepted_product_boot_id='not-a-uuid'), dict(LCFG, accepted_kernel_boot_id=None),
                    dict(LCFG, holder='a b'), dict(LCFG, holder=True)):
            with self.assertRaises(RuntimeError):
                lk.validate(bad)


class KeeperUnit(unittest.TestCase):
    def setUp(self):
        self.lines, self.records = [], {}
        self.fake = FakeLease()
        self.kboot = KBOOT
        self.k = lk.Keeper(dict(LCFG), pathlib.Path('/nonexistent-out'), self.fake.api,
                           lambda p, v: self.records.__setitem__(p.name, v), lambda p, v: self.lines.append((p.name, v)),
                           kernel_boot=lambda: self.kboot)
        self.healthy = {'watchdog_fresh': True, 'db_fresh': True, 'cap_fresh': True, 'pins_recent_ok': True, 'armed': True}

    def test_first_grant_then_every_30s_and_expiry_from_send_time(self):
        r1 = self.k.tick(1000.0, 1.0, self.healthy, 'd')
        self.assertTrue(r1['ok'] and r1['first_grant'])
        self.assertEqual(self.k.expiry_mono, 1090.0)
        self.assertIsNone(self.k.tick(1029.9, 2.0, self.healthy, 'd'))      # 30초 전엔 호출 0
        self.assertEqual(len(self.fake.posts()), 1)
        r2 = self.k.tick(1030.0, 3.0, self.healthy, 'd')
        self.assertTrue(r2['ok'] and not r2['first_grant'])
        self.assertEqual(self.k.expiry_mono, 1120.0)
        self.assertEqual([m for m, _ in self.fake.calls], ['GET', 'POST', 'GET', 'POST'])

    def test_failure_once_recorded_keeps_last_success_expiry_no_control(self):
        self.k.tick(1000.0, 1.0, self.healthy, 'd')
        self.fake.reject = 'SUPERVISION_LEASE_SETTLEMENT_STALE'
        f = self.k.tick(1030.0, 2.0, self.healthy, 'd')
        self.assertFalse(f['ok'])
        self.assertEqual((f['code'], f['consecutive_failures'], f['action']), ('SUPERVISION_LEASE_SETTLEMENT_STALE', 1, 'NONE'))
        self.assertEqual(self.k.expiry_mono, 1090.0)                          # 연장 0
        self.assertEqual(f['remaining_seconds_last_success'], 60.0)
        alerts = [v for n, v in self.lines if n == 'alerts.jsonl']
        self.assertEqual(alerts[-1]['alert'], 'LEASE_RENEW_FAILED')
        f2 = self.k.tick(1060.0, 3.0, self.healthy, 'd')
        self.assertEqual(f2['consecutive_failures'], 2)
        self.assertEqual(self.k.expiry_mono, 1090.0)
        self.fake.reject = None
        ok = self.k.tick(1090.0, 4.0, self.healthy, 'd')
        self.assertTrue(ok['ok'])
        self.assertEqual(self.k.failures, 0)
        self.assertTrue(all(p == lease_api.POST_PATH for p in self.fake.posts()))   # 정지·청산 경로 0

    def test_unhealthy_monitor_calls_no_api(self):
        for k in self.healthy:
            fake_calls = len(self.fake.calls)
            h = dict(self.healthy, **{k: False})
            self.k.last_attempt = None
            r = self.k.tick(2000.0, 1.0, h, 'd')
            self.assertEqual(r['code'], 'MONITOR_UNHEALTHY:' + k)
            self.assertFalse(r['api_post_called'])
            self.assertEqual(len(self.fake.calls), fake_calls, k)
        self.assertIsNone(self.k.expiry_mono)

    def test_boot_not_accepted_never_adopted(self):
        self.fake.boot = '99999999-2222-4333-8444-555555555555'        # backend 재기동 → 새 productBootId
        r = self.k.tick(1000.0, 1.0, self.healthy, 'd')
        self.assertEqual(r['code'], 'PRODUCT_BOOT_NOT_ACCEPTED')
        self.assertEqual(self.fake.posts(), [])
        self.assertEqual(self.k.cfg['accepted_product_boot_id'], BOOT)    # 자동 수용 0
        self.assertEqual(self.k.halted, 'PRODUCT_BOOT_NOT_ACCEPTED')        # 12-02 r2: 갱신 영구 중단
        n = len(self.fake.calls)
        self.fake.boot = BOOT                                              # 원래 값으로 돌아와도 이 감시기는 다시 부르지 않는다
        self.assertIsNone(self.k.tick(1030.0, 2.0, self.healthy, 'd'))
        self.assertEqual(len(self.fake.calls), n)
        self.setUp()
        self.kboot = 'bbbbbbbb-bbbb-4ccc-8ddd-eeeeeeeeeeee'                 # OS 재부팅
        r2 = self.k.tick(1060.0, 3.0, self.healthy, 'd')
        self.assertEqual((r2['code'], self.k.halted), ('KERNEL_BOOT_NOT_ACCEPTED', 'KERNEL_BOOT_NOT_ACCEPTED'))
        self.assertEqual(self.fake.calls, [])                              # 커널 불일치면 GET 도 하지 않는다
        self.setUp()

        def boom():
            raise OSError('no proc')
        self.k.kernel_boot = boom
        r3 = self.k.tick(1090.0, 4.0, self.healthy, 'd')
        self.assertEqual((r3['code'], self.k.halted), ('KERNEL_BOOT_READ_FAILED', None))   # 읽기 실패는 일시 실패(정지·중단 0)
        self.assertEqual(self.fake.posts(), [])

    def test_view_failure_and_inactive_product_and_unexpected_response(self):
        self.fake.view_fail = True
        self.assertEqual(self.k.tick(1000.0, 1.0, self.healthy, 'd')['code'], 'LEASE_VIEW_READ_FAILED')
        self.fake.view_fail, self.fake.enabled = False, False
        self.assertEqual(self.k.tick(1030.0, 2.0, self.healthy, 'd')['code'], 'PRODUCT_LEASE_NOT_ACTIVE')
        self.assertEqual(self.k.halted, 'PRODUCT_LEASE_NOT_ACTIVE')       # 12-02 r2: 설정 불일치 — 중단
        self.k.halted = None                                               # (아래 응답 형식 검사를 이어서 보려고 해제)
        self.fake.enabled = True
        orig = self.fake.api
        self.fake.api = None
        self.k.api = lambda m, p, b=None: (orig(m, p, b) if m == 'GET' else {'target': 'DYNAMIC:95', 'firstGrant': True,
                                                                              'remainingMillis': 120000, 'productBootId': BOOT})
        self.assertEqual(self.k.tick(1060.0, 3.0, self.healthy, 'd')['code'], 'RENEW_RESPONSE_UNEXPECTED')
        self.assertIsNone(self.k.expiry_mono)


class LoopIntegration(tc.Base):
    """실제 cont_monitor.loop 안에서 — 정지 사유 없는 반복에서만 갱신, 갱신 실패는 정지 0, 감시 상실은 기존 정지 그대로."""

    def setUp(self):
        super().setUp()
        self.cfg_obj['lease'] = dict(LCFG)
        self.cfg_path.write_text(json.dumps(self.cfg_obj))
        self.fake = FakeLease()
        self.keepers = []

    def keeper(self):
        return lk.Keeper(self.cfg_obj['lease'], self.out, self.fake.api, base.record, cm.append_line, kernel_boot=lambda: KBOOT)

    def run_with_keeper(self, loops, keeper):
        cfg, ctxview = self.arm()
        self.clock.sleep(2)
        self.w.api('POST', base.START)
        ctx, view = ctxview
        return cm.loop(cfg, ctx, self.out, view, max_loops=loops, keeper=keeper)

    def test_config_with_lease_loads_and_without_lease_rejected(self):
        # 12-02 r2: 이번 운용 패키지는 lease 필수 — 없으면 감시기 설정을 거절한다(수정 전: 선택 키, 없으면 갱신 없이 운용).
        cfg, _, _ = cm.load_config(self.cfg_path)
        self.assertEqual(cfg['lease']['holder'], 'pair95-cont')
        self.assertIsNotNone(cm.make_keeper(cfg, self.out))
        bad = dict(self.cfg_obj, lease=dict(LCFG, review_pin='x'))
        self.cfg_path.write_text(json.dumps(bad))
        with self.assertRaises(RuntimeError):
            cm.load_config(self.cfg_path)
        plain = {k: v for k, v in self.cfg_obj.items() if k != 'lease'}
        self.cfg_path.write_text(json.dumps(plain))
        with self.assertRaises(RuntimeError):
            cm.load_config(self.cfg_path)

    def test_renews_every_30s_while_healthy_no_control_posts(self):
        k = self.keeper()
        self.assertEqual(self.run_with_keeper(30, k), 'LOOP_LIMIT')           # 30회 × 5초 = 150초
        self.assertEqual(len(self.fake.posts()), 5)                            # 0·30·60·90·120초
        self.assertEqual(self.posts(), [base.START])                           # 제어 POST 는 시작 1회뿐
        lines = [json.loads(x) for x in (self.out / 'lease.jsonl').read_text().splitlines()]
        self.assertTrue(all(x['ok'] for x in lines))
        self.assertTrue(lines[0]['first_grant'])

    def test_renew_failures_recorded_never_stop(self):
        k = self.keeper()
        self.fake.reject = 'SUPERVISION_LEASE_SETTLEMENT_STALE'
        self.assertEqual(self.run_with_keeper(40, k), 'LOOP_LIMIT')
        self.assertEqual(self.posts(), [base.START])                           # 정지·비상정지 0
        self.assertEqual(self.blocked(), [])
        st = json.loads((self.out / 'lease-state.json').read_text())
        self.assertEqual((st['granted_once'], st['last_code']), (False, 'SUPERVISION_LEASE_SETTLEMENT_STALE'))
        self.assertGreaterEqual(st['consecutive_failures'], 6)
        self.assertFalse((self.out / 'final.json').exists())

    def test_watchdog_not_ready_no_renew_then_watchdog_lost_existing_stop(self):
        k = self.keeper()
        self.watchdog_alive = False
        # adopt-r1 시험기 정정: monitor-r2 부터 최초 부여 전 감시 상실은 정지가 아니라 무임대 보류다(START_NOT_ADMITTED).
        with self.assertRaises(cm.Hold) as h:
            self.run_with_keeper(40, k)
        self.assertEqual(str(h.exception), 'START_NOT_ADMITTED:WATCHDOG_LOST')
        self.assertEqual(self.fake.posts(), [])                                # 보조 감시가 없으면 임대 0
        self.assertNotIn(base.STOP, self.posts())                              # 부여 전 — 정지 0
        self.assertTrue((self.out / 'hold.json').exists())
        st = json.loads((self.out / 'lease-state.json').read_text())
        self.assertEqual(st['last_code'], 'MONITOR_UNHEALTHY:watchdog_fresh')

    def test_product_restart_boot_not_accepted_no_post_no_stop_hold(self):
        # 12-02 r2: 수용하지 않은 boot 는 갱신 영구 중단 + 무임대 보류(차단·사람 확인). 정지 POST 0 은 그대로.
        k = self.keeper()
        self.fake.boot = '99999999-2222-4333-8444-555555555555'
        with self.assertRaises(cm.Hold):
            self.run_with_keeper(20, k)
        self.assertEqual(self.fake.posts(), [])
        self.assertEqual(self.posts(), [base.START])
        st = json.loads((self.out / 'lease-state.json').read_text())
        self.assertEqual((st['last_code'], st['halted']), ('PRODUCT_BOOT_NOT_ACCEPTED', 'PRODUCT_BOOT_NOT_ACCEPTED'))
        self.assertTrue(self.blocked())


if __name__ == '__main__':
    unittest.main(verbosity=2)
