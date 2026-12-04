"""계획 배포 전환(transition) — monitor-r9. handover 출신 연속 감시가 계획된 핀/boot 전환 HOLD 로 끝난 뒤 같은 #94 실행을 한 번 이어받는다.

범위(review-transition-design-20261203 CLAUDE_NEXT §2)
- 허용 체인은 정확히 하나: 원점 adopt → handover 1회(r8a 실제 기록) → 이번 transition 1회. 원점 뒤 고리 수 최대 2.
  transition 출신 이전 배치(재전환)·표지 폴더에 TRANSITION-* 가 이미 있는 경우·이전 배치가 handover 가 아닌 경우는 모두 거절한다.
- 기존 handover/adopt 경로(handover.py, cont_runner 의 adopt/takeover/start)는 바꾸지 않는다. 이 모듈은 handover.py 의 엄격 읽기·
  DB·시각·/proc 판정을 그대로 다시 쓰고, 인계(handover) 기록은 r8a 실제 스키마(handover.validate_record·validate_approval·
  consume 이 쓰는 표지 본문·소비 기록 모양)로 검증한다.

판정 원칙
- 근거는 실제로 읽은 파일 바이트와 실제 DB·임대·/proc 읽기다. 전환 기록은 기대값일 뿐이다.
- 해시 일치만으로 과거 고리를 믿지 않는다(재귀 신뢰 금지). 과거 인계 기록 → 승인 사본 → 표지 본문 → 소비 기록 → 이전 감시 설정의
  인계 사양까지 의미 연결(배치·실행·시각·해시·표지 목록)을 매번 다시 확인한다.
- /proc 은 사라진 PID(FileNotFoundError·ProcessLookupError)만 부재다. 권한·형식·읽기 오류는 확인 불가(거절)다.
- 계획 HOLD 사유는 정확히 4종. 이전 배치(handover 배치)의 HOLD 뒤 새로 생긴 차단 파일은 개수를 일반화하지 않고 파일마다
  사유·시각(HOLD 이후 BLOCK_LINK_SECONDS 이내, 최초 임대 이후)·러너 PID 연결을 본다. 기록에 없는 파일·연결 안 되는 차단은 거절.
- 승인 1개 = 전환 1개. TRANSITION 표지 → 승인 소비 표지 O_EXCL·fsync·재읽기. 소비 뒤 실패는 표지 보존·자동 재시도·청산 없음.
  상한 도달·소비 실패 때 B안(세션 정지·재시작)으로 자동 전환하지 않는다.
- 최초 임대 POST 직전(감시기 프로세스, lease_keeper.pregrant)에 체인·이전 HOLD·DB·시각·표지 폴더·제어 프로세스·임대를 다시 본다.
  이 확인과 POST 사이, 서버 계좌 잠금 밖의 사용자 동시 조작 경합은 handover 와 같이 남는다.
"""
import json
import os
import pathlib
import re
from decimal import Decimal

import handover as ho
import lease_api
import pair_monitor as base

SID = 94
RECORD = 'transition-record.json'
APPROVAL_COPY = 'transition-approval.used.json'
CONSUMED = 'transition-consumed.json'
RECORD_SCHEMA = 'pair94-planned-transition/1'
APPROVAL_SCHEMA = 'pair94-transition-operator-approval/1'
APPROVAL_MAX_SECONDS = ho.APPROVAL_MAX_SECONDS          # 60분
MAX_LINKS = 2                                           # 원점 adopt 뒤 고리 수 상한: handover 1 + transition 1(검토 고정 값)
LINKS_WITH_THIS = 2                                     # 이 전환이 성립하면 원점 뒤 고리 수(이전 배치는 handover 만 허용)
BLOCK_LINK_SECONDS = 60                                 # HOLD 시각 → 그 HOLD 가 만든 차단 파일 시각 허용 간격
PLANNED_HOLD_REASONS = ho.PLANNED_HOLD_REASONS
HANDOVER_MARKER_KEYS = {'batch', 'pid', 'at', 'mode', 'from_batch', 'started_epoch', 'from_run_lock_sha256', 'record_sha256',
                        'approval_sha256'}
HANDOVER_CONSUMED_KEYS = {'markers', 'marker_sha256', 'spec', 'at'}
LEASE_GRANTED_KEYS = {'at', 'first_grant', 'product_boot_id', 'target', 'ttl_seconds'}

_BATCH = re.compile(r'pair94-cont-2026[0-9]{4}-r[0-9]{1,2}')
_BLOCK_TS = re.compile(r'BLOCKED-DYNAMIC-94-([0-9]{8}T[0-9]{12})Z\.json')
_RUNNER_BLOCK = re.compile(r'BLOCKED-RUNNER-([1-9][0-9]*)\.json')
_HO_APPROVAL_MARKER = re.compile(r'HANDOVER-APPROVAL-[0-9a-f]{64}')

sha, strict_json, read_file, is_sha = ho.sha, ho.strict_json, ho.read_file, ho.is_sha
kst_exact, aware_epoch, exact_epoch, listing = ho.kst_exact, ho.aware_epoch, ho.exact_epoch, ho.listing


def basename(p):
    """서버(POSIX) 경로·시험(Windows) 경로 모두 마지막 이름만."""
    return pathlib.PurePosixPath(str(p).replace('\\', '/')).name


def block_name_epoch(name):
    """BLOCKED-DYNAMIC-94-YYYYMMDDTHHMMSSffffffZ.json → UTC Decimal epoch(pair_monitor.block_entries 의 이름 형식)."""
    m = _BLOCK_TS.fullmatch(name)
    if not m:
        raise ValueError('BLOCK_NAME_REJECTED')
    t = m.group(1)
    iso = '%s-%s-%sT%s:%s:%s.%s+00:00' % (t[0:4], t[4:6], t[6:8], t[9:11], t[11:13], t[13:15], t[15:21])
    return aware_epoch(iso)


# ── 형식 ─────────────────────────────────────────────────────────────

REC_KEYS = {'schema', 'origin', 'predecessor', 'execution', 'deploy', 'hold', 'block_dir', 'successor'}
ORIGIN_KEYS = {'batch', 'run_config_sha256'}
PRED_KEYS = ho.PRED_KEYS | {'handover_record_sha256', 'handover_approval_sha256', 'handover_consumed_sha256'}
APPROVAL_KEYS = {'schema', 'transition_record_sha256', 'predecessor_batch', 'successor_batch', 'approver_statement',
                 'approved_at_kst', 'expires_at_kst', 'nonce'}


def validate_record(rec):
    """전환 기록 형식. 실패는 RuntimeError(RECORD_*). 의미 연결은 chain_checks/predecessor_checks 가 실제 파일로 본다."""
    if not isinstance(rec, dict) or set(rec) != REC_KEYS or rec['schema'] != RECORD_SCHEMA:
        raise RuntimeError('RECORD_KEYS_REJECTED')
    o, p, e, d, h, b, s = (rec[k] for k in ('origin', 'predecessor', 'execution', 'deploy', 'hold', 'block_dir', 'successor'))
    if not (isinstance(o, dict) and set(o) == ORIGIN_KEYS and isinstance(o['batch'], str) and _BATCH.fullmatch(o['batch'])
            and is_sha(o['run_config_sha256'])):
        raise RuntimeError('RECORD_ORIGIN_REJECTED')
    if not (isinstance(p, dict) and set(p) == PRED_KEYS and isinstance(p['batch'], str) and _BATCH.fullmatch(p['batch'])
            and all(ho._pid(p[k]) for k in ('runner_pid', 'observer_pid', 'watchdog_pid'))
            and len({p['runner_pid'], p['observer_pid'], p['watchdog_pid']}) == 3
            and all(is_sha(p[k]) for k in ('run_config_sha256', 'observer_config_sha256', 'handover_record_sha256',
                                           'handover_approval_sha256', 'handover_consumed_sha256'))
            and p['batch'] != o['batch']):
        raise RuntimeError('RECORD_PREDECESSOR_REJECTED')
    if not (isinstance(e, dict) and set(e) == ho.EXEC_KEYS and e['session'] == {'kind': 'DYNAMIC', 'id': SID, 'trading_mode': 'REAL'}
            and type(e['session']['id']) is int and isinstance(e['started_epoch'], str) and ho._EPOCH.fullmatch(e['started_epoch'])
            and isinstance(e['started_at_kst'], str) and ho._KST_TS.fullmatch(e['started_at_kst'])
            and ho.order_ids_ok(e['dyn94_order_ids'])):
        raise RuntimeError('RECORD_EXECUTION_REJECTED')
    if kst_exact(e['started_at_kst']) != Decimal(e['started_epoch']):
        raise RuntimeError('RECORD_STARTED_AT_EPOCH_DIFFER')
    w = d.get('window') if isinstance(d, dict) else None
    if not (isinstance(d, dict) and set(d) == {'window'} and isinstance(w, dict) and set(w) == {'begin_kst', 'end_kst'}
            and kst_exact(w['begin_kst']) < kst_exact(w['end_kst'])):
        raise RuntimeError('RECORD_DEPLOY_REJECTED')
    if not (isinstance(h, dict) and set(h) == ho.HOLD_REC_KEYS and h['reason'] in PLANNED_HOLD_REASONS and isinstance(h['at'], str)
            and is_sha(h['hold_sha256']) and is_sha(h['error_sha256'])
            and ho._sha_or_none(h['watchdog_held_sha256']) and ho._sha_or_none(h['root_error_sha256'])):
        raise RuntimeError('RECORD_HOLD_REJECTED')
    aware_epoch(h['at'])
    if not (isinstance(b, dict) and b and all(isinstance(k, str) and is_sha(v) for k, v in b.items())):
        raise RuntimeError('RECORD_BLOCK_DIR_REJECTED')
    ho_marker = 'HANDOVER-%s-DYNAMIC-94-%s' % (o['batch'], e['started_epoch'])
    for name in b:
        if name.startswith('TRANSITION-'):
            raise RuntimeError('RECORD_PRIOR_TRANSITION_REJECTED')      # 재전환 금지(상한 2)
        if not (name in ('RUN-LOCK', 'ADOPT-DYNAMIC-94-' + e['started_epoch'], ho_marker)
                or _HO_APPROVAL_MARKER.fullmatch(name) or ho._BLOCKED94.fullmatch(name) or _RUNNER_BLOCK.fullmatch(name)):
            raise RuntimeError('RECORD_BLOCK_NAME_REJECTED')
    if not (isinstance(s, dict) and set(s) == {'batch', 'review_pin'} and isinstance(s['batch'], str) and _BATCH.fullmatch(s['batch'])
            and is_sha(s['review_pin']) and s['batch'] not in (p['batch'], o['batch'])):
        raise RuntimeError('RECORD_SUCCESSOR_REJECTED')
    return rec


def validate_approval(ap):
    if not (isinstance(ap, dict) and set(ap) == APPROVAL_KEYS and ap['schema'] == APPROVAL_SCHEMA
            and is_sha(ap['transition_record_sha256']) and isinstance(ap['predecessor_batch'], str)
            and isinstance(ap['successor_batch'], str)
            and isinstance(ap['approver_statement'], str) and ap['approver_statement'].strip()
            and isinstance(ap['nonce'], str) and ho._NONCE.fullmatch(ap['nonce'])):
        raise RuntimeError('APPROVAL_KEYS_REJECTED')
    kst_exact(ap['approved_at_kst'])
    kst_exact(ap['expires_at_kst'])
    return ap


# ── /proc: 확정 부재만 통과 ────────────────────────────────────────────

def proven_not_control(pid):
    """ho.pid_state 가 'dead'(사라진 PID) 또는 'other'(PID 재사용된 비제어)일 때만 True. 권한·형식·읽기 오류는 예외 → 거절."""
    st = ho.pid_state(pid)
    if st not in ('dead', 'control', 'other'):
        raise RuntimeError('PROC_STATE_UNKNOWN')
    return st != 'control'


# ── 체인(원점 adopt → handover) 의미 검증 ──────────────────────────────

def _checker(res):
    def check(name, fn):
        try:
            res[name] = fn() is True
        except Exception:
            res[name] = False
    return check


def chain_checks(rec, pred, origin, block_dir, own_markers=()):
    """원점·인계 고리의 실제 파일. 반환 ({조건: bool}, st). st['expected_hist'] 는 인계 소비 뒤 확정된 표지 폴더 목록,
    st['consumed_at'] 은 인계 소비 기록 시각(Decimal). own_markers: pregrant 때 이 전환이 이미 만든 표지(재전환 판정에서 제외)."""
    o, p, ex = rec['origin'], rec['predecessor'], rec['execution']
    res, st = {}, {}
    check = _checker(res)

    def origin_adopt():
        raw = read_file(origin / 'run-config.json')
        cfg = strict_json(raw)
        return (origin.name == o['batch'] and sha(raw) == o['run_config_sha256'] and cfg.get('mode') == 'adopt'
                and cfg.get('batch_name') == o['batch'])

    def predecessor_is_handover():
        raw = read_file(pred / 'run-config.json')
        cfg = strict_json(raw)
        hc = cfg.get('handover')
        ok = (pred.name == p['batch'] and sha(raw) == p['run_config_sha256'] and cfg.get('mode') == 'handover'
              and cfg.get('batch_name') == p['batch'] and cfg.get('predecessor') == o['batch']
              and 'transition' not in cfg and isinstance(hc, dict) and set(hc) == {'record_sha256'}
              and hc['record_sha256'] == p['handover_record_sha256'])
        if ok:
            st['pred_cfg'] = cfg
        return ok

    def handover_record_linked():
        raw = read_file(pred / ho.RECORD)
        hrec = ho.validate_record(strict_json(raw))            # r8a 실제 스키마
        hp, he, hs = hrec['predecessor'], hrec['execution'], hrec['successor']
        ok = (sha(raw) == p['handover_record_sha256'] == st['pred_cfg']['handover']['record_sha256']
              and hp['batch'] == o['batch'] and hp['run_config_sha256'] == o['run_config_sha256']
              and sha(read_file(origin / '01-DYNAMIC-94' / 'observer-config.json')) == hp['observer_config_sha256']
              and hs['batch'] == p['batch'] and hs['review_pin'] == st['pred_cfg']['lease']['review_pin']
              and he['session'] == ex['session'] and he['started_at_kst'] == ex['started_at_kst']
              and he['started_epoch'] == ex['started_epoch']
              and set(he['dyn94_order_ids']) <= set(ex['dyn94_order_ids']))   # 인계 뒤 정상 체결은 늘 수 있다(줄지는 않는다)
        if ok:
            st['hrec'] = hrec
        return ok

    def origin_hold_unchanged():
        h = st['hrec']['hold']
        out = origin / '01-DYNAMIC-94' / 'observer-output'
        raw = read_file(out / 'hold.json')
        doc = strict_json(raw)
        if not (sha(raw) == h['hold_sha256'] and sha(read_file(out / 'error.json')) == h['error_sha256']
                and isinstance(doc, dict) and doc.get('reason') == h['reason'] and doc.get('at') == h['at']):
            return False
        for f, key in ((out / 'watchdog-held.json', 'watchdog_held_sha256'), (origin / 'error.json', 'root_error_sha256')):
            if f.exists() or f.is_symlink():
                if sha(read_file(f)) != h[key]:
                    return False
            elif h[key] is not None:
                return False
        return not ((origin / 'final.json').exists() or (origin / 'final.json').is_symlink())

    def handover_approval_linked():
        raw = read_file(pred / ho.APPROVAL_COPY)
        ap = ho.validate_approval(strict_json(raw))            # r8a 실제 스키마
        hrec = st['hrec']
        approved, expires = kst_exact(ap['approved_at_kst']), kst_exact(ap['expires_at_kst'])
        ok = (sha(raw) == p['handover_approval_sha256'] and ap['handover_record_sha256'] == p['handover_record_sha256']
              and ap['successor_batch'] == p['batch'] and aware_epoch(hrec['hold']['at']) <= approved
              and 0 < expires - approved <= ho.APPROVAL_MAX_SECONDS)
        if ok:
            st['hap'], st['hap_sha'], st['hap_window'] = ap, sha(raw), (approved, expires)
        return ok

    def handover_consumed_linked():
        raw = read_file(pred / ho.CONSUMED)
        doc = strict_json(raw)
        hrec, hap_sha = st['hrec'], st['hap_sha']
        approved, expires = st['hap_window']
        names = list(ho.marker_names(hrec, hap_sha))
        if not (sha(raw) == p['handover_consumed_sha256'] and isinstance(doc, dict) and set(doc) == HANDOVER_CONSUMED_KEYS
                and doc['markers'] == names and is_sha(doc['marker_sha256']) and ho.valid_spec(doc['spec'])):
            return False
        spec, at = doc['spec'], aware_epoch(doc['at'])
        expected = dict(hrec['block_dir'])
        expected[names[0]] = expected[names[1]] = doc['marker_sha256']
        if not (basename(spec['batch_root']) == p['batch'] and basename(spec['predecessor_root']) == o['batch']
                and spec['record_sha256'] == p['handover_record_sha256'] and spec['approval_sha256'] == hap_sha
                and spec['block_dir_expected'] == expected and approved <= at <= expires):
            return False
        bodies = [read_file(block_dir / n) for n in names]
        if not (bodies[0] == bodies[1] and sha(bodies[0]) == doc['marker_sha256']):
            return False
        body = strict_json(bodies[0])
        if not (isinstance(body, dict) and set(body) == HANDOVER_MARKER_KEYS and basename(body['batch']) == p['batch']
                and type(body['pid']) is int and body['pid'] == p['runner_pid'] and body['mode'] == 'handover'
                and body['from_batch'] == o['batch'] and body['started_epoch'] == ex['started_epoch']
                and body['from_run_lock_sha256'] == hrec['block_dir']['RUN-LOCK'] and body['record_sha256'] == p['handover_record_sha256']
                and body['approval_sha256'] == hap_sha and approved <= aware_epoch(body['at']) <= at):
            return False
        oc = strict_json(read_file(pred / '01-DYNAMIC-94' / 'observer-config.json'))
        if not (isinstance(oc, dict) and oc.get('handover') == spec and 'transition' not in oc):
            return False                                        # 인계 감시가 실제로 쓴 사양이 이 소비 기록이다
        st['expected_hist'], st['consumed_at'] = expected, at
        return True

    def historical_blocks_unchanged():
        cur, exp = listing(block_dir), st['expected_hist']
        return all(cur.get(k) == v and rec['block_dir'].get(k) == v for k, v in exp.items())

    def run_lock_is_origin_adopt():
        raw = read_file(block_dir / 'RUN-LOCK')
        lock = strict_json(raw)
        return (sha(raw) == st['hrec']['block_dir']['RUN-LOCK'] and isinstance(lock, dict)
                and set(lock) == {'batch', 'pid', 'at', 'mode', 'started_epoch'} and basename(lock['batch']) == o['batch']
                and lock['mode'] == 'adopt' and lock['started_epoch'] == ex['started_epoch']
                and lock['pid'] == st['hrec']['predecessor']['runner_pid'])

    def adopt_marker_is_execution():
        name = 'ADOPT-DYNAMIC-94-' + ex['started_epoch']
        return name in st['expected_hist'] and (block_dir / name).is_file() and not (block_dir / name).is_symlink()

    def origin_processes_proven_dead():
        hp = st['hrec']['predecessor']
        return all(proven_not_control(x) for x in (hp['runner_pid'], hp['observer_pid'], hp['watchdog_pid']))

    def no_prior_transition():
        names = {x.name for x in block_dir.iterdir()}
        mine = set(own_markers)
        return (all(n in mine for n in names if n.startswith('TRANSITION-'))
                and not any((b / n).exists() for b in (pred, origin) for n in (RECORD, APPROVAL_COPY, CONSUMED)))

    def chain_len_within_cap():
        # 원점(adopt) → handover(이전 배치) → 이번 transition = 원점 뒤 2고리. 이전 배치가 handover 가 아니면 위에서 이미 거절.
        return 'pred_cfg' in st and st['hrec']['predecessor']['batch'] == o['batch'] and LINKS_WITH_THIS <= MAX_LINKS

    check('origin_adopt_run_config', origin_adopt)
    check('predecessor_is_handover', predecessor_is_handover)
    check('handover_record_linked', handover_record_linked)
    check('origin_hold_unchanged', origin_hold_unchanged)
    check('handover_approval_linked', handover_approval_linked)
    check('handover_consumed_linked', handover_consumed_linked)
    check('historical_blocks_unchanged', historical_blocks_unchanged)
    check('run_lock_is_origin_adopt', run_lock_is_origin_adopt)
    check('adopt_marker_is_execution', adopt_marker_is_execution)
    check('origin_processes_proven_dead', origin_processes_proven_dead)
    check('no_prior_transition', no_prior_transition)
    check('chain_len_within_cap', chain_len_within_cap)
    return res, st


# ── 이전(handover) 배치: 계획 HOLD·출력·프로세스·새 차단 파일 ─────────────────

def predecessor_checks(rec, pred, block_dir, new_cfg, chain_st):
    """반환 ({조건: bool}, hold_at Decimal|None)."""
    p, ex, h = rec['predecessor'], rec['execution'], rec['hold']
    folder, out = pred / '01-DYNAMIC-94', pred / '01-DYNAMIC-94' / 'observer-output'
    res = {}
    state = {'hold_at': None, 'granted_at': None}
    check = _checker(res)

    def hold_planned():
        raw = read_file(out / 'hold.json')
        doc = strict_json(raw)
        ok = (sha(raw) == h['hold_sha256'] and isinstance(doc, dict) and set(doc) == ho.HOLD_KEYS and doc['status'] == ho.HOLD_STATUS
              and doc['reason'] == h['reason'] and doc['reason'] in PLANNED_HOLD_REASONS and type(doc['sid']) is int
              and doc['sid'] == SID and doc['stop_sent_by_this_monitor'] is False and doc['lease_renewal'] == 'STOPPED'
              and doc['at'] == h['at'])
        if ok:
            state['hold_at'] = aware_epoch(doc['at'])
        return ok

    def error_is_same_hold():
        raw = read_file(out / 'error.json')
        return sha(raw) == h['error_sha256'] and strict_json(raw) == strict_json(read_file(out / 'hold.json'))

    def watchdog_held():
        f = out / 'watchdog-held.json'
        if not f.exists() and not f.is_symlink():
            return h['watchdog_held_sha256'] is None
        raw = read_file(f)
        doc = strict_json(raw)
        return (sha(raw) == h['watchdog_held_sha256'] and h['reason'] == 'WATCHDOG_PIN_CHANGED'
                and isinstance(doc, dict) and set(doc) == {'at', 'reason'} and doc['reason'] == h['reason'])

    def output_known():
        names = {x.name for x in out.iterdir()}
        if not names <= ho.PRED_OUTPUT_ALLOWED or not {'armed.json', 'lease-granted.json', 'hold.json', 'error.json'} <= names:
            return False
        return all((out / n).is_file() and not (out / n).is_symlink() for n in names - {'segments'})

    def granted_after_handover():
        doc = strict_json(read_file(out / 'lease-granted.json'))
        if not (isinstance(doc, dict) and set(doc) == LEASE_GRANTED_KEYS and doc['first_grant'] is True
                and doc['target'] == lease_api.TARGET):
            return False
        at = exact_epoch(doc['at'])
        ok = chain_st['consumed_at'] <= at and (state['hold_at'] is None or at <= state['hold_at'])
        if ok:
            state['granted_at'] = at
        return ok

    def root_not_final():
        if (pred / 'final.json').exists() or (pred / 'final.json').is_symlink():
            return False
        f = pred / 'error.json'
        if not f.exists() and not f.is_symlink():
            return h['root_error_sha256'] is None
        raw = read_file(f)
        return sha(raw) == h['root_error_sha256'] and strict_json(raw) == ho.RUNNER_ERROR

    def folder_no_start():
        return not any((folder / n).exists() for n in ('sent-start', 'start-response.json')) \
            and not (pred / 'CANCEL').exists() and not (folder / 'CANCEL').exists()

    def pids_recorded():
        pid_txt = read_file(pred / 'pid.txt').decode('ascii')
        phase = strict_json(read_file(folder / 'phase.json'))
        return (re.fullmatch(r'[0-9]+\r?\n', pid_txt) is not None and int(pid_txt) == p['runner_pid']
                and isinstance(phase, dict) and set(phase) == {'phase', 'observer_pid', 'watchdog_pid'} and phase['phase'] == 'OBSERVING'
                and phase['observer_pid'] == p['observer_pid'] and phase['watchdog_pid'] == p['watchdog_pid'])

    def config_and_planned_change():
        raw = read_file(folder / 'observer-config.json')
        oc = strict_json(raw)
        if not (sha(raw) == p['observer_config_sha256'] and isinstance(oc, dict) and oc.get('mode') == 'adopt'
                and isinstance(oc.get('handover'), dict) and 'transition' not in oc
                and oc.get('adopt_expected_started_at') == ex['started_at_kst']
                and exact_epoch(oc.get('baseline_started_epoch')) == Decimal(ex['started_epoch'])):
            return False
        ol, nl = oc['lease'], new_cfg['lease']
        backend_changed = (oc['backend_image'], oc['backend_started_at']) != (new_cfg['backend_image'], new_cfg['backend_started_at'])
        return (backend_changed and ol['accepted_product_boot_id'] != nl['accepted_product_boot_id']
                and ol['accepted_kernel_boot_id'] == nl['accepted_kernel_boot_id'] and ol['holder'] == nl['holder'])

    def processes_proven_dead():
        return all(proven_not_control(x) for x in (p['runner_pid'], p['observer_pid'], p['watchdog_pid']))

    def block_dir_exact():
        return listing(block_dir) == rec['block_dir']

    def new_blocks_linked():
        """인계 소비 뒤 확정 목록 밖의 파일 = 이전(handover) 배치 HOLD 가 만든 것이어야 한다. 개수를 가정하지 않는다."""
        hist = chain_st['expected_hist']
        hold_at, granted_at = state['hold_at'], state['granted_at']
        if hold_at is None or granted_at is None:
            return False
        linked_hold = 0
        for name, digest in rec['block_dir'].items():
            if name in hist:
                continue
            raw = read_file(block_dir / name)
            if sha(raw) != digest:
                return False
            doc = strict_json(raw)
            if _BLOCK_TS.fullmatch(name):
                if not (isinstance(doc, dict) and set(doc) == {'sid', 'reason', 'at'} and type(doc['sid']) is int and doc['sid'] == SID
                        and isinstance(doc['reason'], str) and doc['reason'].startswith('HOLD_NO_LEASE:')
                        and doc['reason'][len('HOLD_NO_LEASE:'):] in PLANNED_HOLD_REASONS):
                    return False
                named, wrote = block_name_epoch(name), aware_epoch(doc['at'])
                if not (granted_at <= hold_at <= named <= wrote <= hold_at + BLOCK_LINK_SECONDS):
                    return False
                if doc['reason'] == 'HOLD_NO_LEASE:' + h['reason']:
                    linked_hold += 1
            elif name == 'BLOCKED-RUNNER-%d.json' % p['runner_pid']:
                if not (doc == {'reason': ho.RUNNER_BLOCK_REASON} and h['root_error_sha256'] is not None):
                    return False                                # 러너가 HOLD 를 보고 남긴 기록 — 루트 error.json 과 함께만
            else:
                return False                                    # 미등록·연결 불가 차단
        return linked_hold >= 1

    check('predecessor_hold_planned', hold_planned)
    check('predecessor_error_is_same_hold', error_is_same_hold)
    check('predecessor_watchdog_held_consistent', watchdog_held)
    check('predecessor_output_known_no_stop_or_final', output_known)
    check('predecessor_granted_after_handover', granted_after_handover)
    check('predecessor_root_not_final', root_not_final)
    check('predecessor_no_start_or_cancel', folder_no_start)
    check('predecessor_pids_recorded', pids_recorded)
    check('predecessor_config_and_planned_change', config_and_planned_change)
    check('predecessor_processes_proven_dead', processes_proven_dead)
    check('block_dir_exactly_recorded', block_dir_exact)
    check('new_blocks_linked_to_predecessor_hold', new_blocks_linked)
    return res, state['hold_at']


def marker_names(rec, approval_sha):
    return ('TRANSITION-%s-DYNAMIC-94-%s' % (rec['predecessor']['batch'], rec['execution']['started_epoch']),
            'TRANSITION-APPROVAL-' + approval_sha)


def _all_checks(rec, pred, origin, block_dir, cfg, own_markers=()):
    cchecks, cst = chain_checks(rec, pred, origin, block_dir, own_markers)
    # 체인을 확정하지 못하면(expected_hist·consumed_at 없음) 그것에 기대는 판정(최초 임대 시각·새 차단 연결)만 함께 거절된다.
    pchecks, hold_at = predecessor_checks(rec, pred, block_dir, cfg, cst)
    return cchecks, pchecks, hold_at


PRED_CHECK_NAMES = ('predecessor_hold_planned', 'predecessor_error_is_same_hold', 'predecessor_watchdog_held_consistent',
                    'predecessor_output_known_no_stop_or_final', 'predecessor_granted_after_handover', 'predecessor_root_not_final',
                    'predecessor_no_start_or_cancel', 'predecessor_pids_recorded', 'predecessor_config_and_planned_change',
                    'predecessor_processes_proven_dead', 'block_dir_exactly_recorded', 'new_blocks_linked_to_predecessor_hold')
TIME_CHECK_NAMES = ('server_time_confirmed', 'hold_in_deploy_window', 'approval_after_hold', 'approval_not_future',
                    'approval_lifetime_max_60m', 'approval_unexpired')


# ── 러너: 판정 ───────────────────────────────────────────────────────

def check_runner(root, cfg, approval_path, pred, batches, block_dir, control_procs, lease_checks, kernel_boot, lease_get, now):
    """잠금·표지 전 판정(읽기만). 반환 (ok, history, ctx)."""
    checks = {}
    info = {'mode': 'transition'}
    check = _checker(checks)
    rec_raw = ap_raw = None
    rec = ap = None
    try:
        rec_raw = read_file(root / RECORD)
        rec = validate_record(strict_json(rec_raw))
    except Exception as e:
        info['record_problem'] = base.safe_reason(e)
    try:
        ap_raw = read_file(approval_path)
        ap = validate_approval(strict_json(ap_raw))
    except Exception as e:
        info['approval_problem'] = base.safe_reason(e)
    check('record_file_is_config_hash', lambda: rec_raw is not None and sha(rec_raw) == cfg['transition']['record_sha256'])
    check('record_shape', lambda: rec is not None)
    check('approval_shape', lambda: ap is not None)
    check('approval_bound_to_record', lambda: ap['transition_record_sha256'] == sha(rec_raw)
          and ap['predecessor_batch'] == rec['predecessor']['batch'] == cfg['predecessor'] and ap['successor_batch'] == cfg['batch_name'])
    check('record_matches_config', lambda: rec['predecessor']['batch'] == cfg['predecessor'] and rec['successor']['batch'] == cfg['batch_name']
          and rec['successor']['review_pin'] == cfg['lease']['review_pin'])
    if rec is None or ap is None:
        return False, {'checks': checks, **info}, None
    origin = batches / rec['origin']['batch']
    cchecks, pchecks, hold_at = _all_checks(rec, pred, origin, block_dir, cfg)
    checks.update(cchecks)
    checks.update(pchecks)
    try:
        db = ho.read_db()
    except Exception:
        db = None
    checks.update(ho.db_checks(db if db is not None else {}, rec))
    local = now()
    if hold_at is None:
        checks.update({k: False for k in TIME_CHECK_NAMES})
    else:
        checks.update(ho.time_checks(local, db if db is not None else {}, rec, ap, hold_at))
    try:
        kb = kernel_boot()
    except Exception:
        kb = None
    try:
        view = lease_get()
    except Exception:
        view = None
    contract, free = lease_checks(view)
    try:
        others = control_procs(os.getpid())
    except Exception:
        others = None
    check('kernel_boot_config', lambda: kb == cfg['lease']['accepted_kernel_boot_id'])
    check('product_boot_config', lambda: isinstance(view, dict) and view.get('productBootId') == cfg['lease']['accepted_product_boot_id'])
    check('lease_view_contract', lambda: contract)
    check('no_valid_lease_held', lambda: free)
    check('no_other_control_process', lambda: others == [])
    ap_sha = sha(ap_raw)
    names = marker_names(rec, ap_sha)
    check('approval_not_consumed', lambda: not (block_dir / names[1]).exists() and not (block_dir / names[1]).is_symlink())
    ok = all(checks.values())
    hist = {'checks': checks, 'db': db, 'kernel_boot': kb, 'lease_view': view, 'other_control_pids': others,
            'record_sha256': sha(rec_raw), 'approval_sha256': ap_sha, 'hold_at_epoch': None if hold_at is None else str(hold_at),
            'local_now': local, 'started_epoch': rec['execution']['started_epoch'], **info}
    ctx = None
    if ok:
        ctx = {'record': rec, 'record_sha256': sha(rec_raw), 'approval_raw': ap_raw, 'approval_sha256': ap_sha, 'markers': names,
               'origin_root': origin}
    return ok, hist, ctx


# ── 러너: 소비(1회) ───────────────────────────────────────────────────

def consume(root, cfg, ctx, block_dir, pred, state):
    """수용 뒤 1회. 승인 원문 사본 → TRANSITION 표지 → 승인 소비 표지 → 폴더 재대조 → 소비 기록. 실패는 예외(감시기 미기동·임대 0).
    생긴 표지는 지우지 않고 자동 재시도하지 않는다(같은 이전 배치는 이후 영구 거절). lock_owned 는 첫 표지를 이 실행이 만든 뒤에만."""
    t_name, a_name = ctx['markers']
    rec = ctx['record']
    ho._write_excl(root / APPROVAL_COPY, ctx['approval_raw'])
    body = (json.dumps({'batch': cfg['batch_name'], 'pid': os.getpid(), 'at': base.utc(), 'mode': 'transition',
                        'from_batch': rec['predecessor']['batch'], 'origin_batch': rec['origin']['batch'],
                        'started_epoch': rec['execution']['started_epoch'],
                        'from_run_lock_sha256': rec['block_dir']['RUN-LOCK'], 'record_sha256': ctx['record_sha256'],
                        'approval_sha256': ctx['approval_sha256']}, sort_keys=True) + '\n').encode('ascii')
    tp, ap = block_dir / t_name, block_dir / a_name
    try:
        fd = os.open(str(tp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    except FileExistsError:
        raise RuntimeError('TRANSITION_ALREADY_CONSUMED')
    state['lock_owned'] = True
    with os.fdopen(fd, 'wb') as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    if read_file(tp) != body:
        raise RuntimeError('TRANSITION_MARKER_VERIFY_FAILED')
    try:
        ho._write_excl(ap, body)
    except FileExistsError:
        raise RuntimeError('APPROVAL_ALREADY_CONSUMED')
    expected = dict(rec['block_dir'])
    expected[t_name] = sha(body)
    expected[a_name] = sha(body)
    if listing(block_dir) != expected:
        raise RuntimeError('BLOCK_DIR_CHANGED_DURING_CONSUME')
    spec = {'batch_root': str(root), 'record_sha256': ctx['record_sha256'], 'approval_sha256': ctx['approval_sha256'],
            'block_dir_expected': expected, 'predecessor_root': str(pred), 'origin_root': str(ctx['origin_root'])}
    base.record(root / CONSUMED, {'markers': [t_name, a_name], 'marker_sha256': sha(body), 'spec': spec, 'at': base.utc()})
    return spec


# ── 감시기: 최초 임대 POST 직전 재확인 ─────────────────────────────────

SPEC_KEYS = {'batch_root', 'record_sha256', 'approval_sha256', 'block_dir_expected', 'predecessor_root', 'origin_root'}


def valid_spec(spec):
    return (isinstance(spec, dict) and set(spec) == SPEC_KEYS and isinstance(spec['batch_root'], str)
            and is_sha(spec['record_sha256']) and is_sha(spec['approval_sha256'])
            and isinstance(spec['block_dir_expected'], dict) and spec['block_dir_expected']
            and all(isinstance(k, str) and is_sha(v) for k, v in spec['block_dir_expected'].items())
            and isinstance(spec['predecessor_root'], str) and _BATCH.fullmatch(basename(spec['predecessor_root'])) is not None
            and isinstance(spec['origin_root'], str) and _BATCH.fullmatch(basename(spec['origin_root'])) is not None)


def pregrant(cfg, out, config_path, lease_checks_fn=None, now=None):
    """None = 통과, 문자열 = 실패 조건 목록(최초 부여를 하지 않는다 → 감시기가 무임대 보류)."""
    spec = cfg['transition']
    root = pathlib.Path(spec['batch_root'])
    failed = []

    def check(name, fn):
        try:
            ok = fn() is True
        except Exception:
            ok = False
        if not ok:
            failed.append(name)
    try:
        rec_raw = read_file(root / RECORD)
        ap_raw = read_file(root / APPROVAL_COPY)
        if sha(rec_raw) != spec['record_sha256'] or sha(ap_raw) != spec['approval_sha256']:
            raise RuntimeError('INPUT_CHANGED')
        rec, ap = validate_record(strict_json(rec_raw)), validate_approval(strict_json(ap_raw))
    except Exception:
        return 'inputs_unchanged'
    pred, origin = pathlib.Path(spec['predecessor_root']), pathlib.Path(spec['origin_root'])
    if pred.name != rec['predecessor']['batch'] or origin.name != rec['origin']['batch']:
        return 'chain_root_mismatch'
    own = [n for n in spec['block_dir_expected'] if n.startswith('TRANSITION-')]
    block_dir = pathlib.Path(cfg['block_dir'])
    # 체인·이전 배치 판정을 처음부터 다시 한다. block_dir_exactly_recorded 는 이제 이 전환의 표지 2개가 더해졌으므로
    # 그 대신 block_dir_exactly_expected(소비 때 확정한 목록)로 본다.
    cchecks, pchecks, hold_at = _all_checks(rec, pred, origin, block_dir, cfg_for_pred(cfg), own)
    pchecks.pop('block_dir_exactly_recorded', None)
    failed += [k for k, v in cchecks.items() if not v] + [k for k, v in pchecks.items() if not v]
    try:
        db = ho.read_db()
    except Exception:
        db = {}
    failed += [k for k, v in ho.db_checks(db, rec).items() if not v]
    local = (now or base.WALL)()
    if hold_at is not None:
        failed += [k for k, v in ho.time_checks(local, db, rec, ap, hold_at).items() if not v]
    check('block_dir_exactly_expected', lambda: listing(block_dir) == spec['block_dir_expected']
          and all(spec['block_dir_expected'].get(k) == v for k, v in rec['block_dir'].items()))
    check('no_other_control_process', lambda: ho.scan_control(ho.allowed_monitor_procs(out, config_path)) == [])
    if lease_checks_fn is None:
        import cont_runner
        lease_checks_fn = cont_runner.lease_view_checks

    def lease_free():
        view = lease_api.request('GET', lease_api.GET_PATH, base.token(), parse_float=Decimal)
        contract, free = lease_checks_fn(view)
        return contract and free
    check('no_valid_lease_held', lease_free)
    return ','.join(failed) if failed else None


def cfg_for_pred(mcfg):
    """감시기 설정(observer-config)에서 이전 배치 판정이 쓰는 새 배포 값(lease·backend)만."""
    return {'lease': mcfg['lease'], 'backend_image': mcfg['backend_image'], 'backend_started_at': mcfg['backend_started_at']}
