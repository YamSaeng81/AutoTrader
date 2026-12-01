"""R2 대역 실행 — 부팅 순서·감시 유실·옛 표지·핀 불일치·UNKNOWN/미정산·기동 후 대조. 외부 호출 0. python -I test_lease_model.py

이 시험은 설계 모형(lease_model.py)의 규칙이 서로 모순 없이 '재기동 직후 #94 신규 매수 0'을 만드는지 본다.
제품 구현·서버 서비스 등록·systemd 동작을 증명하지 않는다.
"""
import pathlib
import socket
import subprocess
import sys
import unittest
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = urllib.request.urlopen = socket.create_connection = _forbidden

import lease_model as lm  # noqa: E402

PINS = {'git': '46e78907', 'backend_image': '1c25538f', 'frontend_image': 'caadedb6', 'product_hash': 'H-46e78907'}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Base(unittest.TestCase):
    def setUp(self):
        self.c = Clock()
        self.p = lm.ProductModel('H-46e78907', self.c)
        self.kboot = 'kernel-A'

    def monitor(self, name='m1', kboot=None, markers=None, pins=PINS):
        kb = kboot or self.kboot
        return lm.MonitorModel(name, self.p, kb, markers if markers is not None else {'RUN-LOCK': {'kernel_boot_id': kb}},
                               dict(PINS), None if pins is None else dict(pins))

    def running_with_lease(self):
        m = self.monitor()
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'GRANTED')
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'APPROVED')
        return m


class BootOrder(Base):
    def test_backend_up_before_monitor_buys_zero_sells_continue(self):
        self.running_with_lease()
        self.p.reboot()                                   # OS 재부팅: backend 가 먼저 뜨고 RUNNING 94 틱이 돈다
        self.c.t += 5                                     # 옛 lease TTL(90초)이 아직 남은 시점
        for _ in range(10):
            self.c.t += 60
            self.assertNotEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'APPROVED')
        self.assertEqual(len(self.p.buys), 1)             # 재부팅 전 1건뿐
        self.assertEqual(self.p.sell('DYNAMIC', 94, 'STOP_LOSS'), 'SELL_ALLOWED')

    def test_reboot_within_ttl_previous_boot_lease_rejected(self):
        self.running_with_lease()
        self.p.reboot()
        self.c.t += 1                                     # TTL 안 — boot 결속이 없으면 승인됐을 구간
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_PREVIOUS_BOOT')

    def test_backend_only_restart_surviving_monitor_cannot_renew(self):
        m = self.running_with_lease()
        self.p.reboot()                                   # 컨테이너만 재기동(감시기 생존)
        self.assertEqual(m.heartbeat(), 'LEASE_BOOT_MISMATCH')
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_PREVIOUS_BOOT')

    def test_fresh_boot_takeover_after_verification_restores_buys(self):
        self.running_with_lease()
        self.p.reboot()
        self.kboot = 'kernel-B'
        m2 = self.monitor('m2', kboot='kernel-B')        # 새 부팅의 표지·핀 검토가 끝난 새 배치
        self.assertEqual(m2.boot_takeover(lambda: 'MATCH'), 'GRANTED')
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'APPROVED')


class MonitorLoss(Base):
    def test_both_processes_die_buys_stop_after_ttl_no_stop_post(self):
        m = self.running_with_lease()
        self.c.t += 89
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'APPROVED')   # TTL 안 — 공백 상한은 TTL(설계 한계로 명시)
        self.c.t += 2
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_EXPIRED')
        self.assertEqual(m.stop_posts, 0)                 # 만료는 정지·청산이 아니다
        self.assertEqual(self.p.sell('DYNAMIC', 94, 'TAKE_PROFIT'), 'SELL_ALLOWED')

    def test_regular_heartbeat_keeps_lease(self):
        m = self.running_with_lease()
        for _ in range(20):
            self.c.t += lm.RENEW_EVERY
            self.assertEqual(m.heartbeat(), 'RENEWED')
        self.assertEqual(self.p.lease_problem('DYNAMIC', 94), None)

    def test_other_holder_cannot_take_live_lease(self):
        self.running_with_lease()
        self.assertEqual(self.p.renew('DYNAMIC', 94, 'intruder', self.p.boot_id, 'H-46e78907', 90), 'LEASE_HELD_BY_OTHER')


class StaleMarkers(Base):
    def test_previous_boot_runlock_not_reused(self):
        self.p.reboot()
        m = self.monitor('m2', kboot='kernel-B', markers={'RUN-LOCK': {'kernel_boot_id': 'kernel-A'}})
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'REFUSED_STALE_MARKER')
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_ABSENT')

    def test_previous_boot_takeover_marker_not_reused(self):
        m = self.monitor('m2', kboot='kernel-B', markers={'RUN-LOCK': {'kernel_boot_id': 'kernel-B'},
                                                          'TAKEOVER-pair94-cont-x': {'kernel_boot_id': 'kernel-A'}})
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'REFUSED_STALE_MARKER')

    def test_forged_boot_id_and_ttl_rejected(self):
        self.assertEqual(self.p.renew('DYNAMIC', 94, 'm', 'boot-guess', 'H-46e78907', 90), 'LEASE_BOOT_MISMATCH')
        self.assertEqual(self.p.renew('DYNAMIC', 94, 'm', self.p.boot_id, 'H-46e78907', lm.TTL_MAX + 1), 'LEASE_TTL_REJECTED')
        self.assertEqual(self.p.renew('DYNAMIC', 94, 'm', self.p.boot_id, 'H-46e78907', True), 'LEASE_TTL_REJECTED')


class PinMismatch(Base):
    def test_monitor_pin_mismatch_no_lease_no_control(self):
        bad = dict(PINS, backend_image='deadbeef')
        m = self.monitor(pins=bad)
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'REFUSED_PIN_MISMATCH')
        self.assertEqual(m.stop_posts, 0)
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_ABSENT')

    def test_pin_unreadable_is_not_match(self):
        m = self.monitor(pins=None)
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'REFUSED_PIN_UNREADABLE')

    def test_product_redeployed_with_other_build_rejects_old_pin_hash(self):
        self.running_with_lease()
        self.p.reboot(pin_hash='H-other')
        m2 = self.monitor('m2', kboot='kernel-B')
        self.assertEqual(m2.boot_takeover(lambda: 'MATCH'), 'HELD_LEASE_PIN_MISMATCH')
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_PREVIOUS_BOOT')


class UnknownAndUnsettled(Base):
    def test_unknown_order_holds_lease_no_stop(self):
        self.p.unknown_orders[('DYNAMIC', 94)] = 1
        m = self.monitor()
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'HELD_LEASE_HELD_UNKNOWN_ORDER')
        self.assertEqual(m.stop_posts, 0)
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_ABSENT')

    def test_unsettled_at_boot_held_then_granted_after_settle(self):
        self.p.unsettled[('DYNAMIC', 94)] = 1
        m = self.monitor()
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'HELD_LEASE_HELD_UNSETTLED')
        self.p.unsettled[('DYNAMIC', 94)] = 0
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'GRANTED')

    def test_post_boot_reconcile_deferred_then_match(self):
        m = self.monitor()
        self.assertEqual(m.boot_takeover(lambda: 'DEFERRED'), 'HELD_DEFERRED')
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_ABSENT')
        self.assertEqual(m.boot_takeover(lambda: 'MATCH'), 'GRANTED')

    def test_post_boot_reconcile_mismatch_holds_without_stop(self):
        m = self.monitor()
        self.assertEqual(m.boot_takeover(lambda: 'MISMATCH'), 'HELD_MISMATCH')
        self.assertEqual(m.stop_posts, 0)
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'SUPERVISION_LEASE_ABSENT')


class Unchanged(Base):
    def test_live203_not_affected_by_lease(self):
        self.p.reboot()
        self.assertEqual(self.p.reserve_buy('LIVE', 203, 20000), 'APPROVED')

    def test_cap_still_applies_with_valid_lease(self):
        self.running_with_lease()
        self.p.used = 45000
        self.assertEqual(self.p.reserve_buy('DYNAMIC', 94, 5500), 'TRIAL_COST_CAP_REACHED')

    def test_non_member_cannot_get_lease(self):
        self.assertEqual(self.p.renew('LIVE', 203, 'm', self.p.boot_id, 'H-46e78907', 90), 'LEASE_NOT_MEMBER')


if __name__ == '__main__':
    unittest.main(verbosity=2)
