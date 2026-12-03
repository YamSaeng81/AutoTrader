"""계획 배포 감시 전환(transition) — 설계 판정 모형(가짜 세계, 메모리 전용).

이 파일은 운영 코드가 아니다. 파일·DB·/proc·임대·서버를 읽지 않는다. 세계(World)는 시험이 만든 사전이다.
목적: DESIGN.md 의 최소안 A(사용자 명시 승인으로 정확한 이전→다음 한 전환)의 수용/거절 규칙을 실행 가능한 형태로 고정해
Codex 검토 대상으로 낸다. 구현은 검토 뒤 별도 회차에서 monitor 새 사본에 만든다(handover.py·r8a 는 바꾸지 않는다).

핵심 규칙
- 체인: [adopt 원점] + [handover/transition 고리 …] + 이번 고리 1개. 이미 승인된 고리를 '승인됐다'는 이유로 믿지 않고
  매번 원점까지 실제 바이트(설정·잠금·표지·기록·승인 사본·소비 기록·hold)를 다시 해시해 기록과 대조한다.
- 승인 1개 = 고리 1개. 승인은 기록 해시·이전 배치·다음 배치·고리 번호에 묶인다. 여러 고리를 한 승인으로 잇지 않는다.
- 체인 길이 상한 MAX_LINKS(원점 제외 고리 수). 넘으면 거절 → 안 B(기존 실행 종료·재대조 뒤 새 운용 구간)로만 진행.
- 이전 배치는 실제로 임대를 받은 적이 있어야 한다(lease-granted). 소비 중 실패로 감시를 못 띄운 배치는 고리가 될 수 없다.
- 소비: TRANSITION 표지 → 승인 소비 표지(O_EXCL). 어느 단계든 실패하면 지우거나 재시도하지 않는다(그 이전 배치는 영구 소비).
"""
import hashlib
import json

MAX_LINKS = 3                       # 원점(adopt) 뒤 고리 수 상한(기존 handover 1 포함). 검토 대상 매개변수.
APPROVAL_MAX_SECONDS = 3600
CLOCK_TOLERANCE_SECONDS = 5
PLANNED_HOLD_REASONS = frozenset({'PIN_CHANGED', 'WATCHDOG_PIN_CHANGED',
                                  'LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED', 'LEASE_HALTED_SUPERVISION_LEASE_BOOT_MISMATCH'})
RECORD_SCHEMA = 'pair94-planned-transition/1'
APPROVAL_SCHEMA = 'pair94-transition-operator-approval/1'
LINK_FILES = {   # 고리 종류별 배치 안 파일 이름(handover 는 r8a 이름 그대로)
    'handover': ('handover-record.json', 'handover-approval.used.json', 'handover-consumed.json', 'HANDOVER-', 'HANDOVER-APPROVAL-'),
    'transition': ('transition-record.json', 'transition-approval.used.json', 'transition-consumed.json', 'TRANSITION-', 'TRANSITION-APPROVAL-'),
}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def jb(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=True) + '\n').encode('ascii')


def marker_name(prefix, from_batch, epoch):
    return '%s%s-DYNAMIC-94-%s' % (prefix, from_batch, epoch)


class Refused(Exception):
    pass


# ── 판정 ─────────────────────────────────────────────────────────────

def judge(world, rec_raw, ap_raw):
    """→ (ok, {조건: bool}). 읽기만 한다. world 는 바꾸지 않는다."""
    c = {}

    def check(name, fn):
        try:
            c[name] = fn() is True
        except Exception:
            c[name] = False
    try:
        rec, ap = json.loads(rec_raw), json.loads(ap_raw)
    except Exception:
        return False, {'parse': False}
    bd = world['block_dir']
    ex, chain, pred, dep, succ = rec['execution'], rec['chain'], rec['predecessor'], rec['deploy'], rec['successor']
    ep = ex['started_epoch']
    batches = world['batches']

    # 1. 형식·묶음
    check('record_schema', lambda: rec['schema'] == RECORD_SCHEMA)
    check('approval_schema', lambda: ap['schema'] == APPROVAL_SCHEMA)
    check('approval_bound', lambda: ap['transition_record_sha256'] == sha(rec_raw) and ap['predecessor_batch'] == pred['batch']
          and ap['successor_batch'] == succ['batch'] and ap['link_index'] == len(chain))
    check('successor_is_runner_config', lambda: world['runner_batch'] == succ['batch'] and world['runner_record_sha256'] == sha(rec_raw))

    # 2. 체인 구조
    names = [x['batch'] for x in chain]
    # 기존 고리 수(len-1) + 이번 1 ≤ MAX_LINKS. 원점만 있는 체인(adopt 직후)은 r8a handover 기본 경로이므로 여기서 받지 않는다.
    check('chain_len_within_cap', lambda: 2 <= len(chain) <= MAX_LINKS)
    check('chain_origin_adopt', lambda: chain[0]['kind'] == 'adopt')
    check('chain_links_contiguous', lambda: all(chain[i]['kind'] in LINK_FILES and chain[i]['from_batch'] == chain[i - 1]['batch']
                                                for i in range(1, len(chain))))
    check('chain_batches_unique', lambda: len(set(names + [succ['batch']])) == len(chain) + 1)
    check('predecessor_is_chain_tail', lambda: pred['batch'] == chain[-1]['batch'])

    # 3. 원점·각 고리를 실제 바이트로 다시 대조(재귀적 신뢰 없음)
    def origin_bytes():
        o = chain[0]
        b = batches[o['batch']]
        lock = json.loads(bd['RUN-LOCK'])
        return (sha(b['run-config.json']) == o['run_config_sha256'] and json.loads(b['run-config.json'])['mode'] == 'adopt'
                and sha(bd['RUN-LOCK']) == o['run_lock_sha256'] and lock['mode'] == 'adopt' and lock['started_epoch'] == ep
                and lock['batch'] == o['batch'] and sha(bd['ADOPT-DYNAMIC-94-' + ep]) == o['adopt_marker_sha256'])
    check('origin_bytes_match', origin_bytes)

    def links_bytes():
        for L in chain[1:]:
            rec_name, ap_copy, consumed, mpre, apre = LINK_FILES[L['kind']]
            b = batches[L['batch']]
            mk = marker_name(mpre, L['from_batch'], ep)
            body = bd[mk]
            m = json.loads(body)
            if not (sha(body) == L['marker_sha256'] and m['from_batch'] == L['from_batch'] and m['started_epoch'] == ep
                    and m['batch'] == L['batch'] and m['record_sha256'] == sha(b[rec_name]) == L['record_sha256']
                    and m['approval_sha256'] == sha(b[ap_copy]) and sha(bd[apre + m['approval_sha256']]) == sha(body)
                    and sha(b[consumed]) == L['consumed_sha256'] and sha(b['run-config.json']) == L['run_config_sha256']
                    and json.loads(b['run-config.json'])['mode'] == L['kind']):
                return False
            if 'lease-granted.json' not in b['observer-output']:       # 실제로 감시·임대를 받은 고리만
                return False
        return True
    check('links_bytes_match', links_bytes)

    # 4. 표지 폴더: 원점 잠금·adopt 표지 + 고리별 표지 쌍 + 배치별 계획 HOLD 차단 1개(+선택 러너 차단) 정확히
    def block_dir_exact():
        if {k: sha(v) for k, v in bd.items()} != rec['block_dir']:
            return False
        holds = [k for k in bd if k.startswith('BLOCKED-DYNAMIC-94-')]
        markers = [k for k in bd if k.startswith(('HANDOVER-', 'TRANSITION-'))]
        others = set(bd) - set(holds) - set(markers) - {'RUN-LOCK', 'ADOPT-DYNAMIC-94-' + ep} \
            - {'BLOCKED-RUNNER-%d.json' % batches[n]['runner_pid'] for n in names}
        return (not others and len(markers) == 2 * (len(chain) - 1) and len(holds) == len(chain)
                and all(json.loads(bd[k])['reason'][len('HOLD_NO_LEASE:'):] in PLANNED_HOLD_REASONS
                        and json.loads(bd[k])['reason'].startswith('HOLD_NO_LEASE:') for k in holds))
    check('block_dir_exact_and_planned', block_dir_exact)
    check('predecessor_not_transitioned_before', lambda: not any(
        k.startswith(p + pred['batch'] + '-') for k in world['block_dir'] for p in ('HANDOVER-', 'TRANSITION-')))

    # 5. 이전 배치(체인 끝) 실제 상태
    pb = batches[pred['batch']]
    check('predecessor_hold_planned', lambda: sha(pb['observer-output']['hold.json']) == pred['hold_sha256']
          and json.loads(pb['observer-output']['hold.json'])['reason'] in PLANNED_HOLD_REASONS
          and json.loads(pb['observer-output']['hold.json'])['at'] == pred['hold_at'])
    check('predecessor_was_armed', lambda: 'lease-granted.json' in pb['observer-output'])
    check('predecessor_no_final_stop_cancel', lambda: not ({'final.json', 'CANCEL', 'sent-start'} & set(pb)))
    check('predecessor_manifest', lambda: pb['manifest_sha256'] == pred['manifest_sha256'])
    check('predecessor_processes_dead', lambda: not any(world['procs'].get(pb[k]) == 'control'
                                                        for k in ('runner_pid', 'observer_pid', 'watchdog_pid')))

    # 6. 배포 전환: 새 제품 boot·manifest·핀, 같은 커널
    check('deploy_product_boot_changed', lambda: dep['new_product_boot_id'] != pb['accepted_product_boot_id']
          and world['lease_view']['productBootId'] == dep['new_product_boot_id'])
    check('deploy_kernel_same', lambda: world['kernel_boot'] == pb['accepted_kernel_boot_id'])
    check('deploy_manifest_current', lambda: world['current_manifest_sha256'] == dep['new_manifest_sha256']
          and dep['new_manifest_sha256'] != pred['manifest_sha256'] and world['review_pin'] == succ['review_pin'])

    # 7. 실제 DB(같은 실행·무보유·미결/정산 0·새 주문 0)
    d = world['db']
    check('same_execution_running', lambda: d['status'] == 'RUNNING' and d['mode'] == 'REAL' and d['started_epoch'] == ep)
    check('flat_settled', lambda: all(d[k] == 0 and type(d[k]) is int for k in ('active', 'fill_pending', 'open_positions', 'cleanup_pending')))
    check('no_new_order', lambda: d['order_ids'] == ex['dyn94_order_ids'])

    # 8. 시각
    w0, w1, hold_at = dep['window'][0], dep['window'][1], pred['hold_at_epoch']
    now, dbnow = world['now'], world['db_now']
    check('clock_confirmed', lambda: abs(now - dbnow) <= CLOCK_TOLERANCE_SECONDS)
    check('hold_in_window', lambda: w0 <= hold_at <= w1)
    check('approval_after_hold', lambda: hold_at <= ap['approved_at'])
    check('approval_not_future', lambda: ap['approved_at'] <= min(now, dbnow))
    check('approval_lifetime', lambda: 0 < ap['expires_at'] - ap['approved_at'] <= APPROVAL_MAX_SECONDS)
    check('approval_unexpired', lambda: max(now, dbnow) <= ap['expires_at'])

    # 9. 임대·프로세스·소비
    check('no_valid_lease', lambda: world['lease_view']['valid'] is False)
    check('no_other_control_process', lambda: world['other_control_pids'] == [])
    check('approval_not_consumed', lambda: 'TRANSITION-APPROVAL-' + sha(ap_raw) not in bd)
    return all(c.values()), c


def consume(world, rec_raw, ap_raw, fail_after_first=False):
    """수용 뒤 1회. 표지 쌍을 O_EXCL 처럼 만든다. 실패는 Refused 이고 만든 표지는 지우지 않는다."""
    rec = json.loads(rec_raw)
    bd = world['block_dir']
    ep = rec['execution']['started_epoch']
    pred, succ = rec['predecessor']['batch'], rec['successor']['batch']
    body = jb({'batch': succ, 'from_batch': pred, 'started_epoch': ep, 'record_sha256': sha(rec_raw),
               'approval_sha256': sha(ap_raw), 'mode': 'transition', 'link_index': len(rec['chain'])})
    m1, m2 = marker_name('TRANSITION-', pred, ep), 'TRANSITION-APPROVAL-' + sha(ap_raw)
    if m1 in bd:
        raise Refused('TRANSITION_ALREADY_CONSUMED')
    bd[m1] = body
    if fail_after_first:
        raise Refused('INJECTED_FAILURE_AFTER_TRANSITION_MARKER')
    if m2 in bd:
        raise Refused('APPROVAL_ALREADY_CONSUMED')
    bd[m2] = body
    exp = dict(rec['block_dir'], **{m1: sha(body), m2: sha(body)})
    if {k: sha(v) for k, v in bd.items()} != exp:
        raise Refused('BLOCK_DIR_CHANGED_DURING_CONSUME')
    b = world['batches'][succ]
    b['transition-record.json'], b['transition-approval.used.json'] = rec_raw, ap_raw
    b['transition-consumed.json'] = jb({'markers': [m1, m2], 'marker_sha256': sha(body)})
    return body


def run(world, rec_raw, ap_raw, **kw):
    """판정 → 소비. 반환 ('ACCEPT', body) | ('REFUSE', 실패 조건 목록 또는 사유)."""
    ok, c = judge(world, rec_raw, ap_raw)
    if not ok:
        return 'REFUSE', sorted(k for k, v in c.items() if not v)
    try:
        return 'ACCEPT', consume(world, rec_raw, ap_raw, **kw)
    except Refused as e:
        return 'REFUSE', [str(e)]
