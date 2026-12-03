"""전환 판정 모형 시험 — 수용/거절표(DESIGN.md §5)를 가짜 세계로 실행한다.

python -I -X utf8 test_transition_model.py   (이 폴더에서)
외부 호출(subprocess·소켓)은 막는다. 마지막 묶음은 r8a 실제 handover.py 를 읽기 전용으로 불러 '기본 단일 인계 거절'이
그대로인지 확인한다(임시 폴더·가짜 /proc 없음 → 파일 판정만).
"""
import copy
import json
import pathlib
import socket
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
R8A = HERE.parent / 'handover-legacy-r3-20261203' / 'monitor-r8a'
sys.path.insert(0, str(HERE))


def _forbidden(*a, **k):
    raise AssertionError('EXTERNAL_CALL_ATTEMPTED')


subprocess.run = subprocess.Popen = socket.create_connection = _forbidden
import transition_model as tm  # noqa: E402
from transition_model import jb, sha  # noqa: E402

EP = '1796182967.594155'
P0, P1, S2, S3, S4 = ('pair94-cont-20261202-r2', 'pair94-cont-20261203-r1', 'pair94-cont-20261203-r2',
                      'pair94-cont-20261203-r3', 'pair94-cont-20261203-r4')
BOOT_OLD, BOOT_NEW, BOOT_NEWER = 'boot-b2', 'boot-next', 'boot-next2'
MAN_OLD, MAN_NEW, MAN_NEWER = 'a' * 64, 'b' * 64, 'c' * 64
T_HOLD = 1796300000.0
RESULTS = []


def hold_block(reason='PIN_CHANGED'):
    return jb({'sid': 94, 'reason': 'HOLD_NO_LEASE:' + reason, 'at': 'x'})


def batch(name, mode, runner, boot, manifest, hold_reason=None, hold_at=None, armed=True):
    out = {'armed.json': b'{}\n'}
    if armed:
        out['lease-granted.json'] = b'{}\n'
    if hold_reason:
        out['hold.json'] = jb({'status': 'HOLD_NO_LEASE_OPERATOR_REVIEW', 'reason': hold_reason, 'at': hold_at})
    return {'run-config.json': jb({'mode': mode, 'batch_name': name}), 'observer-output': out, 'runner_pid': runner,
            'observer_pid': runner + 1, 'watchdog_pid': runner + 2, 'accepted_product_boot_id': boot,
            'accepted_kernel_boot_id': 'kernel-1', 'manifest_sha256': manifest}


def world_now():
    """현재 실제 모양: P0(adopt) → P1(handover, r8a). 다음 계획 배포로 P1 이 PIN_CHANGED HOLD, 새 boot/manifest 기동 완료."""
    bd = {'RUN-LOCK': jb({'batch': P0, 'pid': 1000, 'at': 'x', 'mode': 'adopt', 'started_epoch': EP}),
          'ADOPT-DYNAMIC-94-' + EP: b'adopt\n',
          'BLOCKED-DYNAMIC-94-20261203T040109054958Z.json': hold_block()}
    b0 = batch(P0, 'adopt', 1000, 'boot-r3', 'r3' * 32, 'PIN_CHANGED', 'h0')
    b1 = batch(P1, 'handover', 2000, BOOT_OLD, MAN_OLD, 'PIN_CHANGED', 'h1')
    rec1, ap1 = jb({'schema': 'pair94-planned-handover/2', 'successor': P1}), jb({'schema': 'ho-approval', 'n': 1})
    body1 = jb({'batch': P1, 'pid': 2000, 'at': 'x', 'mode': 'handover', 'from_batch': P0, 'started_epoch': EP,
                'from_run_lock_sha256': sha(bd['RUN-LOCK']), 'record_sha256': sha(rec1), 'approval_sha256': sha(ap1)})
    b1.update({'handover-record.json': rec1, 'handover-approval.used.json': ap1, 'handover-consumed.json': jb({'m': 1})})
    bd['HANDOVER-%s-DYNAMIC-94-%s' % (P0, EP)] = body1
    bd['HANDOVER-APPROVAL-' + sha(ap1)] = body1
    bd['BLOCKED-DYNAMIC-94-20261204T010000000000Z.json'] = hold_block()      # P1 의 계획 HOLD
    return {'block_dir': bd, 'batches': {P0: b0, P1: b1, S2: batch(S2, 'transition', 3000, BOOT_NEW, MAN_NEW, armed=False)},
            'procs': {}, 'kernel_boot': 'kernel-1', 'lease_view': {'productBootId': BOOT_NEW, 'valid': False},
            'current_manifest_sha256': MAN_NEW, 'review_pin': 'pin-next',
            'db': {'status': 'RUNNING', 'mode': 'REAL', 'started_epoch': EP, 'active': 0, 'fill_pending': 0, 'open_positions': 0,
                   'cleanup_pending': 0, 'order_ids': [11, 12]},
            'now': T_HOLD + 600, 'db_now': T_HOLD + 600.4, 'other_control_pids': [], 'runner_batch': S2, 'runner_record_sha256': None}


def chain_of(w, upto):
    """w 의 실제 바이트에서 체인 기록값을 만든다(기록 작성 도구의 역할 — 판정은 이 값을 다시 바이트와 대조)."""
    bd, bs = w['block_dir'], w['batches']
    ch = [{'kind': 'adopt', 'batch': P0, 'run_config_sha256': sha(bs[P0]['run-config.json']), 'run_lock_sha256': sha(bd['RUN-LOCK']),
           'adopt_marker_sha256': sha(bd['ADOPT-DYNAMIC-94-' + EP])}]
    for name in upto:
        b = bs[name]
        kind = json.loads(b['run-config.json'])['mode']
        rn, _, cn, mp, _ = tm.LINK_FILES[kind]
        frm = ch[-1]['batch']
        ch.append({'kind': kind, 'batch': name, 'from_batch': frm, 'run_config_sha256': sha(b['run-config.json']),
                   'marker_sha256': sha(bd[tm.marker_name(mp, frm, EP)]), 'record_sha256': sha(b[rn]), 'consumed_sha256': sha(b[cn])})
    return ch


def make(w, links, succ, new_boot=BOOT_NEW, new_man=MAN_NEW, approved=None, life=1800, nonce='n1', link_index=None):
    pred = links[-1]
    pb = w['batches'][pred]
    hold = pb['observer-output']['hold.json']
    rec = {'schema': tm.RECORD_SCHEMA, 'execution': {'started_epoch': EP, 'dyn94_order_ids': [11, 12]},
           'chain': chain_of(w, links),
           'predecessor': {'batch': pred, 'hold_sha256': sha(hold), 'hold_at': json.loads(hold)['at'], 'hold_at_epoch': T_HOLD,
                           'manifest_sha256': pb['manifest_sha256']},
           'deploy': {'window': [T_HOLD - 300, T_HOLD + 300], 'new_product_boot_id': new_boot, 'new_manifest_sha256': new_man},
           'block_dir': {k: sha(v) for k, v in w['block_dir'].items()}, 'successor': {'batch': succ, 'review_pin': w['review_pin']}}
    rec_raw = jb(rec)
    t = T_HOLD + 60 if approved is None else approved
    ap = {'schema': tm.APPROVAL_SCHEMA, 'transition_record_sha256': sha(rec_raw), 'predecessor_batch': pred, 'successor_batch': succ,
          'link_index': len(rec['chain']) if link_index is None else link_index, 'approved_at': t, 'expires_at': t + life, 'nonce': nonce}
    w['runner_batch'], w['runner_record_sha256'] = succ, sha(rec_raw)
    return rec_raw, jb(ap)


def advance(w, succ, nxt, nxt_boot, nxt_man, hold_reason='PIN_CHANGED', armed=True, stamp='20261205T010000000000Z'):
    """succ 가 전환을 받아 실제 감시·임대(armed) → 다음 계획 배포에서 HOLD → nxt 기동 대기."""
    b = w['batches'][succ]
    if armed:
        b['observer-output']['lease-granted.json'] = b'{}\n'
    b['observer-output']['hold.json'] = jb({'status': 'HOLD_NO_LEASE_OPERATOR_REVIEW', 'reason': hold_reason, 'at': 'h-' + succ})
    w['block_dir']['BLOCKED-DYNAMIC-94-%s.json' % stamp] = hold_block(hold_reason)
    w['batches'][nxt] = batch(nxt, 'transition', b['runner_pid'] + 1000, nxt_boot, nxt_man, armed=False)
    w['lease_view']['productBootId'], w['current_manifest_sha256'] = nxt_boot, nxt_man
    w['review_pin'] = 'pin-' + nxt


class Table(unittest.TestCase):
    def expect(self, case, verdict, got, why_contains=None):
        RESULTS.append({'case': case, 'expected': verdict, 'actual': got[0],
                        'reasons': got[1] if got[0] == 'REFUSE' else []})
        self.assertEqual(got[0], verdict, (case, got[1] if got[0] == 'REFUSE' else ''))
        if why_contains:
            self.assertIn(why_contains, got[1], case)

    # §5-1 현재 인수 → 계획 전환 1회
    def test_01_current_handover_to_planned_transition_once(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        self.expect('01 현재 P0(adopt)→P1(handover) 뒤 계획 전환 P1→S2 1회', 'ACCEPT', tm.run(w, rec, ap))
        # 기존 표지는 바이트 그대로, 새 표지 2개만 더해짐
        self.assertEqual(sum(k.startswith('TRANSITION-') for k in w['block_dir']), 2)

    # §5-2 중복 승인
    def test_02_same_approval_twice(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        tm.run(w, rec, ap)
        self.expect('02a 같은 승인 재사용(소비 뒤)', 'REFUSE', tm.run(w, rec, ap))

    def test_02b_new_approval_same_predecessor(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        tm.run(w, rec, ap)
        w2 = copy.deepcopy(w)
        rec2, ap2 = make(w2, [P1], S2, nonce='n2')       # 새 기록·새 승인이라도 같은 이전 배치는 이미 소비됨
        self.expect('02b 같은 이전 배치에 새 승인', 'REFUSE', tm.run(w2, rec2, ap2), 'predecessor_not_transitioned_before')

    def test_02c_approval_for_other_successor(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        w['runner_batch'] = S3
        self.expect('02c 승인을 다른 다음 배치에서 사용', 'REFUSE', tm.run(w, rec, ap), 'successor_is_runner_config')

    def test_02d_concurrent_two_runners(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        self.assertTrue(tm.judge(w, rec, ap)[0])
        self.assertTrue(tm.judge(copy.deepcopy(w), rec, ap)[0])     # 둘 다 판정 통과(같은 순간 읽기)
        first = tm.run(w, rec, ap)
        try:
            second = ('ACCEPT', tm.consume(w, rec, ap))           # 판정 뒤 소비 경합 — O_EXCL 이 하나만 통과
        except tm.Refused as e:
            second = ('REFUSE', [str(e)])
        self.expect('02d 동시 시도 1번째', 'ACCEPT', first)
        self.expect('02d 동시 시도 2번째(소비 경합)', 'REFUSE', second, 'TRANSITION_ALREADY_CONSUMED')

    # §5-3 조상 기록 변조
    def test_03_ancestor_tamper(self):
        cases = {
            '03a RUN-LOCK 바이트 변경': lambda w: w['block_dir'].__setitem__('RUN-LOCK', w['block_dir']['RUN-LOCK'] + b' '),
            '03b ADOPT 표지 변경': lambda w: w['block_dir'].__setitem__('ADOPT-DYNAMIC-94-' + EP, b'x\n'),
            '03c 이전 handover-record 변경': lambda w: w['batches'][P1].__setitem__('handover-record.json', b'{}\n'),
            '03d 이전 승인 사본 변경': lambda w: w['batches'][P1].__setitem__('handover-approval.used.json', b'{}\n'),
            '03e 원점 run-config 변경': lambda w: w['batches'][P0].__setitem__('run-config.json', jb({'mode': 'adopt', 'batch_name': P0, 'x': 1})),
            '03f 이전 handover 소비 기록 변경': lambda w: w['batches'][P1].__setitem__('handover-consumed.json', b'{}\n'),
        }
        for name, f in cases.items():
            with self.subTest(name):
                w = world_now()
                rec, ap = make(w, [P1], S2)      # 기록은 변조 전 바이트로 작성
                f(w)
                self.expect(name, 'REFUSE', tm.run(w, rec, ap))

    def test_03g_record_skips_link(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        r = json.loads(rec)
        r['chain'] = r['chain'][:1]               # handover 고리를 빼고 adopt 에서 바로 이었다고 기록
        r['predecessor']['batch'] = P1
        rec2 = jb(r)
        a = json.loads(ap)
        a.update(transition_record_sha256=sha(rec2), link_index=1)
        w['runner_record_sha256'] = sha(rec2)
        self.expect('03g 체인 고리 누락 기록', 'REFUSE', tm.run(w, rec2, jb(a)))

    # §5-4 새로운 차단·실제 상태
    def test_04_new_blocks_and_state(self):
        cases = {
            '04a 계획 밖 HOLD 사유(이전 배치)': lambda w: w['batches'][P1]['observer-output'].__setitem__(
                'hold.json', jb({'status': 'HOLD_NO_LEASE_OPERATOR_REVIEW', 'reason': 'LEASE_RENEW_FAILED', 'at': 'h1'})),
            '04b 기록 뒤 새 BLOCKED 생김': lambda w: w['block_dir'].__setitem__('BLOCKED-DYNAMIC-94-20261204T020000000000Z.json', hold_block()),
            '04c 보유 1': lambda w: w['db'].__setitem__('open_positions', 1),
            '04d 미결 주문 1': lambda w: w['db'].__setitem__('active', 1),
            '04e 정산 대기 1': lambda w: w['db'].__setitem__('fill_pending', 1),
            '04f 새 주문 행': lambda w: w['db'].__setitem__('order_ids', [11, 12, 13]),
            '04g started_epoch 다름(재시작된 실행)': lambda w: w['db'].__setitem__('started_epoch', '1796300000.000001'),
            '04h 유효 임대 있음': lambda w: w['lease_view'].__setitem__('valid', True),
            '04i 다른 제어 프로세스': lambda w: w['other_control_pids'].append(4242),
            '04j 이전 감시 생존': lambda w: w['procs'].__setitem__(2001, 'control'),
            '04k 서버/로컬 시계 6초 차이': lambda w: w.__setitem__('db_now', w['now'] + 6),
            '04l 승인 만료 뒤': lambda w: w.__setitem__('now', T_HOLD + 60 + 1801) or w.__setitem__('db_now', T_HOLD + 60 + 1801),
            '04m 새 boot 가 기록과 다름': lambda w: w['lease_view'].__setitem__('productBootId', 'boot-other'),
            '04n manifest 가 기록과 다름': lambda w: w.__setitem__('current_manifest_sha256', 'd' * 64),
            '04o 세션 STOPPED': lambda w: w['db'].__setitem__('status', 'STOPPED'),
            '04p 이전 배치 final.json': lambda w: w['batches'][P1].__setitem__('final.json', b'{}'),
        }
        for name, f in cases.items():
            with self.subTest(name):
                w = world_now()
                rec, ap = make(w, [P1], S2)
                f(w)
                self.expect(name, 'REFUSE', tm.run(w, rec, ap))

    def test_04q_hold_outside_window_and_approval_before_hold(self):
        w = world_now()
        rec, ap = make(w, [P1], S2, approved=T_HOLD - 1)
        self.expect('04q 승인 시각이 HOLD 이전', 'REFUSE', tm.run(w, rec, ap), 'approval_after_hold')
        w = world_now()
        rec, ap = make(w, [P1], S2, life=3601)
        self.expect('04r 승인 유효 60분 초과', 'REFUSE', tm.run(w, rec, ap), 'approval_lifetime')

    # §5-5 전환 뒤 다시 재전환
    def test_05a_second_transition_with_new_approval(self):
        w = world_now()
        tm.run(w, *make(w, [P1], S2))
        advance(w, S2, S3, BOOT_NEWER, MAN_NEWER)
        rec, ap = make(w, [P1, S2], S3, new_boot=BOOT_NEWER, new_man=MAN_NEWER, nonce='n3')
        self.expect('05a S2 가 실제 임대 뒤 다음 계획 배포 → 새 승인으로 S2→S3', 'ACCEPT', tm.run(w, rec, ap))

    def test_05b_reuse_old_approval_for_second(self):
        w = world_now()
        rec1, ap1 = make(w, [P1], S2)
        tm.run(w, rec1, ap1)
        advance(w, S2, S3, BOOT_NEWER, MAN_NEWER)
        rec, _ = make(w, [P1, S2], S3, new_boot=BOOT_NEWER, new_man=MAN_NEWER)
        self.expect('05b 첫 승인으로 두 번째 전환', 'REFUSE', tm.run(w, rec, ap1), 'approval_bound')

    def test_05c_successor_never_armed(self):
        w = world_now()
        rec1, ap1 = make(w, [P1], S2)
        tm.run(w, rec1, ap1)
        advance(w, S2, S3, BOOT_NEWER, MAN_NEWER, armed=False)      # S2 는 소비 뒤 임대를 못 받음(중간 실패)
        rec, ap = make(w, [P1, S2], S3, new_boot=BOOT_NEWER, new_man=MAN_NEWER, nonce='n3')
        self.expect('05c 임대를 받은 적 없는 S2 에서 재전환', 'REFUSE', tm.run(w, rec, ap), 'predecessor_was_armed')

    def test_05d_chain_cap(self):
        w = world_now()
        tm.run(w, *make(w, [P1], S2))
        advance(w, S2, S3, BOOT_NEWER, MAN_NEWER)
        tm.run(w, *make(w, [P1, S2], S3, new_boot=BOOT_NEWER, new_man=MAN_NEWER, nonce='n3'))
        advance(w, S3, S4, 'boot-n3', 'e' * 64, stamp='20261206T010000000000Z')
        rec, ap = make(w, [P1, S2, S3], S4, new_boot='boot-n3', new_man='e' * 64, nonce='n4')
        self.expect('05d 고리 상한(%d) 초과 S3→S4' % tm.MAX_LINKS, 'REFUSE', tm.run(w, rec, ap), 'chain_len_within_cap')

    def test_05e_one_approval_cannot_bridge_two_links(self):
        w = world_now()
        tm.run(w, *make(w, [P1], S2))
        advance(w, S2, S3, BOOT_NEWER, MAN_NEWER)
        rec, ap = make(w, [P1, S2], S3, new_boot=BOOT_NEWER, new_man=MAN_NEWER, nonce='n3', link_index=2)  # 고리 번호를 건너뜀
        self.expect('05e 승인 고리 번호 불일치(자동 연쇄)', 'REFUSE', tm.run(w, rec, ap), 'approval_bound')

    def test_05f_retry_after_mid_failure(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        self.expect('05f 소비 중 실패(첫 표지 뒤)', 'REFUSE', tm.run(w, rec, ap, fail_after_first=True))
        self.expect('05f 같은 승인 재시도', 'REFUSE', tm.run(w, rec, ap))
        w2 = copy.deepcopy(w)
        rec2, ap2 = make(w2, [P1], S2, nonce='n9')
        self.expect('05f 새 승인 재시도(이전 배치 영구 소비)', 'REFUSE', tm.run(w2, rec2, ap2), 'predecessor_not_transitioned_before')

    def test_05g_precheck_failure_does_not_consume(self):
        w = world_now()
        rec, ap = make(w, [P1], S2)
        w['lease_view']['valid'] = True
        self.expect('05g 사전 판정 실패(유효 임대)', 'REFUSE', tm.run(w, rec, ap))
        self.assertFalse(any(k.startswith('TRANSITION-') for k in w['block_dir']))
        w['lease_view']['valid'] = False
        self.expect('05g 조건 해소 뒤 같은 승인(유효기간 안)', 'ACCEPT', tm.run(w, rec, ap))


class R8aDefaultsUnchanged(unittest.TestCase):
    """r8a 실제 handover.py: handover 출신 이전 배치는 기존 기본값대로 거절(이 설계는 그 경로를 바꾸지 않는다)."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(R8A))
        import handover
        cls.h = handover

    def test_record_with_handover_markers_rejected(self):
        h = self.h
        rec = {'schema': h.RECORD_SCHEMA,
               'predecessor': {'batch': P1, 'runner_pid': 2000, 'observer_pid': 2001, 'watchdog_pid': 2002,
                               'run_config_sha256': 'a' * 64, 'observer_config_sha256': 'b' * 64},
               'execution': {'session': {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'}, 'started_epoch': EP,
                             'started_at_kst': '2026-12-02T12:42:47.594155+09:00', 'dyn94_order_ids': [11, 12]},
               'deploy': {'window': {'begin_kst': '2026-12-04T10:00:00+09:00', 'end_kst': '2026-12-04T11:00:00+09:00'}},
               'hold': {'reason': 'PIN_CHANGED', 'at': '2026-12-04T01:00:00+00:00', 'hold_sha256': 'c' * 64, 'error_sha256': 'c' * 64,
                        'watchdog_held_sha256': None, 'root_error_sha256': None},
               'block_dir': {'RUN-LOCK': 'd' * 64, 'ADOPT-DYNAMIC-94-' + EP: 'e' * 64,
                             'HANDOVER-%s-DYNAMIC-94-%s' % (P0, EP): 'f' * 64},
               'successor': {'batch': S2, 'review_pin': '1' * 64}}
        with self.assertRaisesRegex(RuntimeError, 'RECORD_BLOCK_NAME_REJECTED'):
            h.validate_record(rec)
        RESULTS.append({'case': 'r8a 기본: HANDOVER 표지가 있는 폴더의 handover 기록', 'expected': 'REFUSE', 'actual': 'REFUSE',
                        'reasons': ['RECORD_BLOCK_NAME_REJECTED (r8a validate_record)']})

    def test_predecessor_checks_reject_handover_origin(self):
        h = self.h
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            pred, blk = root / P1, root / 'blocks'
            (pred / '01-DYNAMIC-94' / 'observer-output').mkdir(parents=True)
            blk.mkdir()
            (pred / 'run-config.json').write_bytes(jb({'mode': 'handover', 'batch_name': P1}))
            (blk / 'RUN-LOCK').write_bytes(jb({'batch': P0, 'pid': 1000, 'at': 'x', 'mode': 'adopt', 'started_epoch': EP}))
            (blk / ('HANDOVER-%s-DYNAMIC-94-%s' % (P0, EP))).write_bytes(b'{}\n')
            rec = {'predecessor': {'batch': P1, 'runner_pid': 2000, 'observer_pid': 2001, 'watchdog_pid': 2002,
                                   'run_config_sha256': sha(jb({'mode': 'handover', 'batch_name': P1})), 'observer_config_sha256': 'b' * 64},
                   'execution': {'started_epoch': EP, 'started_at_kst': '2026-12-02T12:42:47.594155+09:00'},
                   'hold': {'reason': 'PIN_CHANGED', 'at': 'x', 'hold_sha256': 'c' * 64, 'error_sha256': 'c' * 64,
                            'watchdog_held_sha256': None, 'root_error_sha256': None}, 'block_dir': {}}
            res, _ = h.predecessor_checks(rec, pred, blk, {'lease': {}})
        for k in ('predecessor_adopt_origin', 'run_lock_is_predecessor_adopt', 'not_handed_over_before'):
            self.assertFalse(res[k], k)
        RESULTS.append({'case': 'r8a 기본: handover 출신 이전 배치', 'expected': 'REFUSE', 'actual': 'REFUSE',
                        'reasons': ['predecessor_adopt_origin=False', 'run_lock_is_predecessor_adopt=False', 'not_handed_over_before=False']})


if __name__ == '__main__':
    prog = unittest.main(verbosity=2, exit=False)
    (HERE / 'cases.json').write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    sys.exit(0 if prog.result.wasSuccessful() else 1)
