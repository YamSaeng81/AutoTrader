"""계획 배포 인계(handover) — monitor-r7. adopt 출신 연속 감시가 계획된 핀/boot 전환 HOLD 로 끝난 뒤 같은 #94 실행을 한 번 이어받는다.

판정 원칙(review-handover-gap-20261203 D1~D6)
- 근거는 실제로 읽은 파일 바이트와 실제 DB·임대·/proc 읽기다. 인계 기록(handover-record.json)은 '기대값'일 뿐이며, 관측 객체의
  true/해시 문자열을 믿지 않는다. hold/error/잠금/표지 해시·HOLD 사유·시각은 이 모듈이 파일에서 직접 계산한다.
- 값 누락·중복 키·잘못된 형(bool 을 정수로, 문자열 개수, 음수 등)·상태 불명(NULL·UNKNOWN·목록 밖 값)은 모두 거절이다.
- 이전 HOLD 는 정확히 4종(PLANNED_HOLD_REASONS)만. 접두·접미 파생 사유·CANCEL·정지 요청·기타 HOLD 는 거절(D3).
- 이전 배치는 adopt 출신만(D4: 연쇄 인계 거절). 무보유·무미결·회계/정리 대기 0 만(D5).
- 승인: 기록 바이트 해시에 결합된 사용자 승인 파일을 명시 입력으로 받는다. 승인 시각은 HOLD 이후, 지금(로컬·DB 둘 다) 이전,
  유효 최대 60분(D2), 만료 전. DB 시각을 읽지 못하거나 로컬과 5초 넘게 다르면 거절. 승인 문구는 인증 수단이 아니다.
- 소비: 같은 (이전 배치, 실행)의 HANDOVER 표지 → 승인 소비 표지 순서로 O_EXCL 생성·fsync·재검증. 실패는 임대 0 으로 끝나며
  일부 생긴 표지는 지우거나 자동 재시도하지 않는다. 기존 RUN-LOCK·BLOCKED-*·ADOPT-* 는 읽기만 한다.
- 최초 임대 POST 직전(감시기 프로세스, lease_keeper.pregrant)에 승인 만료·현재 실행·새 주문·새 차단·다른 제어 프로세스·
  임대를 다시 본다. 이 확인과 POST 사이, 그리고 서버 계좌 잠금 밖의 사용자 동시 조작 경합은 남는다(README §한계).
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
from decimal import Decimal

import lease_api
import pair_monitor as base

SID = 94
RECORD = 'handover-record.json'
APPROVAL_COPY = 'handover-approval.used.json'
CONSUMED = 'handover-consumed.json'
RECORD_SCHEMA = 'pair94-planned-handover/2'
APPROVAL_SCHEMA = 'pair94-handover-operator-approval/1'
APPROVAL_MAX_SECONDS = 3600
SERVER_CLOCK_TOLERANCE_SECONDS = 5
PLANNED_HOLD_REASONS = frozenset({
    'PIN_CHANGED', 'WATCHDOG_PIN_CHANGED',
    'LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED', 'LEASE_HALTED_SUPERVISION_LEASE_BOOT_MISMATCH'})
HOLD_STATUS = 'HOLD_NO_LEASE_OPERATOR_REVIEW'
HOLD_KEYS = {'status', 'reason', 'sid', 'stop_sent_by_this_monitor', 'lease_renewal', 'note', 'at'}
RUNNER_BLOCK_REASON = 'RuntimeError:OBSERVER_UNCONFIRMED_FINAL'
RUNNER_ERROR = {'status': 'INCOMPLETE_NO_RETRY', 'category': 'RuntimeError', 'reason': 'OBSERVER_UNCONFIRMED_FINAL'}
# 이전 감시 출력 폴더에 있어도 되는 이름(이 밖의 파일은 정지·정산·미확인 기록일 수 있으므로 거절).
PRED_OUTPUT_ALLOWED = {'armed.json', 'baseline.json', 'state.json', 'heartbeat.json', 'watchdog-heartbeat.json',
                       'lease-granted.json', 'lease.jsonl', 'lease-state.json', 'hold.json', 'error.json', 'alerts.jsonl',
                       'segments', 'watchdog-held.json'}
LIVE215_NOT_RUNNING = frozenset({'CREATED', 'STOPPED', 'EMERGENCY_STOPPED', 'DELETED'})
LIVE203_KNOWN = frozenset({'CREATED', 'RUNNING', 'PAUSED', 'STOPPED', 'EMERGENCY_STOPPED'})
CONTROL_MARKERS = (b'cont_monitor.py', b'cont_runner.py', b'pair_monitor.py', b'pair_runner.py')

_SHA = re.compile(r'[0-9a-f]{64}')
_EPOCH = re.compile(r'[0-9]{10}\.[0-9]{1,6}')
_KST_TS = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?\+09:00')
_BATCH = re.compile(r'pair94-cont-2026[0-9]{4}-r[0-9]{1,2}')
_NONCE = re.compile(r'[A-Za-z0-9_-]{8,64}')
_BLOCKED94 = re.compile(r'BLOCKED-DYNAMIC-94-[0-9]{8}T[0-9]{12}Z\.json')

HANDOVER_SQL = r"""
SELECT json_build_object(
 'db_now_epoch',extract(epoch from clock_timestamp()),
 'dyn94',(SELECT json_build_object('id',id,'status',status,'mode',trading_mode,'started_epoch',extract(epoch from started_at),
   'active',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94 AND (state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE),
   'fill_pending',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94 AND fill_accounting_pending),
   'open_positions',(SELECT count(*) FROM position WHERE session_kind='DYNAMIC' AND session_id=94 AND (status = 'CLOSED') IS NOT TRUE),
   'cleanup_pending',(SELECT count(*) FROM position_cleanup WHERE session_kind='DYNAMIC' AND session_id=94 AND done_at IS NULL),
   'order_ids',(SELECT coalesce(json_agg(id ORDER BY id),'[]'::json) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94))
   FROM dynamic_session WHERE id=94),
 'live215',(SELECT json_build_object('id',id,'status',status,'mode',session_type) FROM live_trading_session WHERE id=215),
 'live203',(SELECT json_build_object('id',id,'status',status,'mode',session_type) FROM live_trading_session WHERE id=203));
"""


# ── 엄격 읽기 ─────────────────────────────────────────────────────────

def sha(b):
    return hashlib.sha256(b).hexdigest()


def _pairs(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError('DUPLICATE_KEY')
        d[k] = v
    return d


def _no_const(x):
    raise ValueError('JSON_CONSTANT_REJECTED')


def strict_json(raw):
    """중복 키·NaN/Infinity 거절, 소수는 Decimal(부동소수 반올림 없음)."""
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8')
    return json.loads(raw, object_pairs_hook=_pairs, parse_float=Decimal, parse_constant=_no_const)


def read_file(p):
    """일반 파일만(심볼릭 링크·디렉터리 거절). 읽기 실패는 예외 그대로 — 호출자가 거절로 바꾼다."""
    p = pathlib.Path(p)
    if p.is_symlink() or not p.is_file():
        raise RuntimeError('NOT_REGULAR_FILE')
    return p.read_bytes()


def nat(v):
    return type(v) is int and v >= 0


def zero(v):
    return type(v) is int and v == 0


def is_sha(v):
    return isinstance(v, str) and bool(_SHA.fullmatch(v))


def exact_epoch(v):
    """DB/기록 epoch → Decimal. 정수·Decimal·형식 맞는 문자열만. bool·float 거절(부동소수 비교 금지)."""
    if type(v) is int:
        return Decimal(v)
    if isinstance(v, Decimal) and v.is_finite():
        return v
    if isinstance(v, str) and _EPOCH.fullmatch(v):
        return Decimal(v)
    raise ValueError('EPOCH_REJECTED')


def kst_exact(text):
    """'+09:00' ISO → 정확한 Decimal epoch(마이크로초 정수 연산)."""
    if not isinstance(text, str) or not _KST_TS.fullmatch(text):
        raise ValueError('KST_REJECTED')
    dt = datetime.datetime.fromisoformat(text)
    delta = dt - datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
    return Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / Decimal(1000000)


def aware_epoch(text):
    """hold.json 'at'(base.utc() 의 tz 포함 ISO) → Decimal epoch. tz 없는 값 거절."""
    if not isinstance(text, str):
        raise ValueError('TIME_REJECTED')
    dt = datetime.datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError('TIME_NAIVE')
    delta = dt - datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
    return Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / Decimal(1000000)


def listing(d):
    """폴더 직계 항목 {이름: sha256}. 일반 파일이 아닌 항목(디렉터리·링크)이 있으면 거절."""
    out = {}
    for p in sorted(pathlib.Path(d).iterdir()):
        out[p.name] = sha(read_file(p))
    return out


# ── 형식 ─────────────────────────────────────────────────────────────

REC_KEYS = {'schema', 'predecessor', 'execution', 'deploy', 'hold', 'block_dir', 'successor'}
PRED_KEYS = {'batch', 'runner_pid', 'observer_pid', 'watchdog_pid', 'run_config_sha256', 'observer_config_sha256'}
EXEC_KEYS = {'session', 'started_at_kst', 'started_epoch', 'dyn94_order_ids'}
HOLD_REC_KEYS = {'reason', 'at', 'hold_sha256', 'error_sha256', 'watchdog_held_sha256', 'root_error_sha256'}
APPROVAL_KEYS = {'schema', 'handover_record_sha256', 'successor_batch', 'approver_statement', 'approved_at_kst',
                 'expires_at_kst', 'nonce'}


def _pid(v):
    return type(v) is int and v > 1


def _sha_or_none(v):
    return v is None or is_sha(v)


def order_ids_ok(ids):
    return isinstance(ids, list) and all(type(i) is int and i > 0 for i in ids) and ids == sorted(set(ids))


def validate_record(rec):
    """기록 형식. 실패는 RuntimeError(RECORD_*)."""
    if not isinstance(rec, dict) or set(rec) != REC_KEYS or rec['schema'] != RECORD_SCHEMA:
        raise RuntimeError('RECORD_KEYS_REJECTED')
    p, e, d, h, b, s = (rec[k] for k in ('predecessor', 'execution', 'deploy', 'hold', 'block_dir', 'successor'))
    if not (isinstance(p, dict) and set(p) == PRED_KEYS and isinstance(p['batch'], str) and _BATCH.fullmatch(p['batch'])
            and all(_pid(p[k]) for k in ('runner_pid', 'observer_pid', 'watchdog_pid'))
            and len({p['runner_pid'], p['observer_pid'], p['watchdog_pid']}) == 3
            and is_sha(p['run_config_sha256']) and is_sha(p['observer_config_sha256'])):
        raise RuntimeError('RECORD_PREDECESSOR_REJECTED')
    if not (isinstance(e, dict) and set(e) == EXEC_KEYS and e['session'] == {'kind': 'DYNAMIC', 'id': SID, 'trading_mode': 'REAL'}
            and type(e['session']['id']) is int and isinstance(e['started_epoch'], str) and _EPOCH.fullmatch(e['started_epoch'])
            and isinstance(e['started_at_kst'], str) and _KST_TS.fullmatch(e['started_at_kst'])
            and order_ids_ok(e['dyn94_order_ids'])):
        raise RuntimeError('RECORD_EXECUTION_REJECTED')
    # started_at 원문과 epoch 은 같은 마이크로초여야 한다(부동소수 반올림 없음). 원문은 그대로 서버 기대값이 된다.
    if kst_exact(e['started_at_kst']) != Decimal(e['started_epoch']):
        raise RuntimeError('RECORD_STARTED_AT_EPOCH_DIFFER')
    w = d.get('window') if isinstance(d, dict) else None
    if not (isinstance(d, dict) and set(d) == {'window'} and isinstance(w, dict) and set(w) == {'begin_kst', 'end_kst'}
            and kst_exact(w['begin_kst']) < kst_exact(w['end_kst'])):
        raise RuntimeError('RECORD_DEPLOY_REJECTED')
    if not (isinstance(h, dict) and set(h) == HOLD_REC_KEYS and h['reason'] in PLANNED_HOLD_REASONS and isinstance(h['at'], str)
            and is_sha(h['hold_sha256']) and is_sha(h['error_sha256'])
            and _sha_or_none(h['watchdog_held_sha256']) and _sha_or_none(h['root_error_sha256'])):
        raise RuntimeError('RECORD_HOLD_REJECTED')
    aware_epoch(h['at'])
    if not (isinstance(b, dict) and b and all(isinstance(k, str) and is_sha(v) for k, v in b.items())):
        raise RuntimeError('RECORD_BLOCK_DIR_REJECTED')
    for name in b:
        if not (name in ('RUN-LOCK', 'ADOPT-DYNAMIC-94-' + e['started_epoch'], 'BLOCKED-RUNNER-%d.json' % p['runner_pid'])
                or _BLOCKED94.fullmatch(name)):
            raise RuntimeError('RECORD_BLOCK_NAME_REJECTED')
    if not (isinstance(s, dict) and set(s) == {'batch', 'review_pin'} and isinstance(s['batch'], str) and _BATCH.fullmatch(s['batch'])
            and is_sha(s['review_pin']) and s['batch'] != p['batch']):
        raise RuntimeError('RECORD_SUCCESSOR_REJECTED')
    return rec


def validate_approval(ap):
    if not (isinstance(ap, dict) and set(ap) == APPROVAL_KEYS and ap['schema'] == APPROVAL_SCHEMA
            and is_sha(ap['handover_record_sha256']) and isinstance(ap['successor_batch'], str)
            and isinstance(ap['approver_statement'], str) and ap['approver_statement'].strip()
            and isinstance(ap['nonce'], str) and _NONCE.fullmatch(ap['nonce'])):
        raise RuntimeError('APPROVAL_KEYS_REJECTED')
    kst_exact(ap['approved_at_kst'])
    kst_exact(ap['expires_at_kst'])
    return ap


# ── DB·시각 ──────────────────────────────────────────────────────────

def read_db():
    return strict_json(base.sql_query(HANDOVER_SQL))


def db_checks(db, rec):
    """실제 DB 읽기 판정(엄격). 반환 {조건: bool}."""
    ex = rec['execution']
    out = {}

    def check(name, fn):
        try:
            out[name] = fn() is True
        except Exception:
            out[name] = False
    d = db.get('dyn94') if isinstance(db, dict) else None
    l215 = db.get('live215') if isinstance(db, dict) else None
    l203 = db.get('live203') if isinstance(db, dict) else None
    keys94 = {'id', 'status', 'mode', 'started_epoch', 'active', 'fill_pending', 'open_positions', 'cleanup_pending', 'order_ids'}
    check('dyn94_shape', lambda: isinstance(d, dict) and set(d) == keys94 and type(d['id']) is int and d['id'] == SID)
    check('same_execution_running_real', lambda: d['status'] == 'RUNNING' and d['mode'] == 'REAL'
          and exact_epoch(d['started_epoch']) == Decimal(ex['started_epoch']) == kst_exact(ex['started_at_kst']))
    check('flat_settled_strict', lambda: all(zero(d[k]) for k in ('active', 'fill_pending', 'open_positions', 'cleanup_pending')))
    check('no_order_since_record', lambda: order_ids_ok(d['order_ids']) and d['order_ids'] == ex['dyn94_order_ids'])
    check('live215_known_not_running', lambda: isinstance(l215, dict) and set(l215) == {'id', 'status', 'mode'}
          and type(l215['id']) is int and l215['id'] == 215 and l215['mode'] == 'REAL'
          and isinstance(l215['status'], str) and l215['status'] in LIVE215_NOT_RUNNING)
    check('live203_known_real', lambda: isinstance(l203, dict) and set(l203) == {'id', 'status', 'mode'}
          and type(l203['id']) is int and l203['id'] == 203 and l203['mode'] == 'REAL'
          and isinstance(l203['status'], str) and l203['status'] in LIVE203_KNOWN)
    return out


def time_checks(local_now, db, rec, ap, hold_at):
    """승인 시각 판정. local_now: 로컬 epoch(float), db['db_now_epoch']: 서버 epoch. hold_at: hold.json 에서 읽은 시각."""
    out = {}

    def check(name, fn):
        try:
            out[name] = fn() is True
        except Exception:
            out[name] = False
    w = rec['deploy']['window']

    def server_now():
        v = exact_epoch(db['db_now_epoch'])
        if abs(float(v) - float(local_now)) > SERVER_CLOCK_TOLERANCE_SECONDS:
            raise ValueError('SERVER_CLOCK_UNCONFIRMED')
        return v
    check('server_time_confirmed', lambda: server_now() is not None)
    check('hold_in_deploy_window', lambda: kst_exact(w['begin_kst']) <= hold_at <= kst_exact(w['end_kst']))
    check('approval_after_hold', lambda: hold_at <= kst_exact(ap['approved_at_kst']))
    check('approval_not_future', lambda: kst_exact(ap['approved_at_kst']) <= min(Decimal(repr(float(local_now))), server_now()))
    check('approval_lifetime_max_60m', lambda: 0 < kst_exact(ap['expires_at_kst']) - kst_exact(ap['approved_at_kst'])
          <= APPROVAL_MAX_SECONDS)
    check('approval_unexpired', lambda: max(Decimal(repr(float(local_now))), server_now()) <= kst_exact(ap['expires_at_kst']))
    return out


# ── 프로세스 ─────────────────────────────────────────────────────────

def pid_state(pid, proc=pathlib.Path('/proc')):
    """'dead'(없음) | 'control'(제어 표지 있는 프로세스 — 같은 PID 의 다른 실행일 수도 있으므로 생존으로 본다) |
    'other'(PID 재사용된 비제어 프로세스). 권한 오류 등은 예외(거절)."""
    try:
        cmd = (proc / str(int(pid)) / 'cmdline').read_bytes()
    except (FileNotFoundError, ProcessLookupError):
        return 'dead'
    return 'control' if any(m in cmd for m in CONTROL_MARKERS) else 'other'


def scan_control(allowed, proc=pathlib.Path('/proc')):
    """살아 있는 제어 프로세스 중 allowed(pid, cmdline)->bool 가 아닌 pid 목록. 사라진 PID 만 정상 부재, 그 밖 읽기 실패는 예외."""
    if not proc.is_dir():
        raise RuntimeError('PROC_UNREADABLE')
    found = []
    for d in proc.iterdir():
        if not d.name.isdigit():
            continue
        try:
            cmd = (d / 'cmdline').read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError:
            raise RuntimeError('PROC_CMDLINE_UNREADABLE')
        if any(m in cmd for m in CONTROL_MARKERS) and not allowed(int(d.name), cmd):
            found.append(int(d.name))
    return sorted(found)


def proc_cmdline(pid, proc=pathlib.Path('/proc')):
    try:
        return (proc / str(int(pid)) / 'cmdline').read_bytes()
    except (FileNotFoundError, ProcessLookupError):
        return None


# ── 이전 배치 파일 판정(실제 바이트) ─────────────────────────────────────


LEGACY_R3_REVIEW_PIN = 'a1d5895c8a6ab856bcafd10fbc8d8ff89ad9c89055d5b83b8483f03d16cf2522'
LEGACY_R3_PRODUCT = '43e13c767ed63e83ba46cfc97c2ab344bc03fcaf'

def predecessor_execution_matches(pred, oc, ex):
    """Normal r4+ uses its explicit field; only the exact accepted r3 may use its original registration."""
    if 'adopt_expected_started_at' in oc:
        return oc['adopt_expected_started_at'] == ex['started_at_kst']
    raw = read_file(pred / 'policy-manifest.json')
    if sha(raw) != LEGACY_R3_REVIEW_PIN or oc['lease']['review_pin'] != LEGACY_R3_REVIEW_PIN:
        return False
    manifest = strict_json(raw)
    if manifest['product_commit'] != LEGACY_R3_PRODUCT:
        return False
    for name, digest in manifest['sources'].items():
        if pathlib.Path(name).name != name or sha(read_file(pred / name)) != digest:
            return False
    cfg = strict_json(read_file(pred / 'run-config.json'))
    reg_raw = read_file(pred / 'adopt-registration.json')
    if cfg.get('mode') != 'adopt' or cfg['lease']['review_pin'] != LEGACY_R3_REVIEW_PIN             or sha(reg_raw) != cfg['adopt']['registration_sha256']:
        return False
    reg = strict_json(reg_raw)
    return (reg['schema'] == 'pair94-user-start-adoption/1' and reg['user_started'] is True
            and reg['session'] == {'kind': 'DYNAMIC', 'id': 94, 'trading_mode': 'REAL'}
            and type(reg['session']['id']) is int and reg['product_commit'] == LEGACY_R3_PRODUCT
            and reg['started_at_kst'] == ex['started_at_kst']
            and kst_exact(reg['started_at_kst']) == exact_epoch(reg['started_epoch']) == exact_epoch(ex['started_epoch']))

def predecessor_checks(rec, pred, block_dir, new_cfg):
    """이전 adopt 배치의 실제 파일·잠금·차단 판정. 반환 ({조건: bool}, hold_at Decimal|None)."""
    p, ex, h = rec['predecessor'], rec['execution'], rec['hold']
    folder, out = pred / '01-DYNAMIC-94', pred / '01-DYNAMIC-94' / 'observer-output'
    res = {}
    state = {'hold_at': None}

    def check(name, fn):
        try:
            res[name] = fn() is True
        except Exception:
            res[name] = False

    def adopt_origin():
        raw = read_file(pred / 'run-config.json')
        cfg = strict_json(raw)
        return sha(raw) == p['run_config_sha256'] and cfg.get('mode') == 'adopt' and cfg.get('batch_name') == p['batch']

    def hold_planned():
        raw = read_file(out / 'hold.json')
        doc = strict_json(raw)
        ok = (sha(raw) == h['hold_sha256'] and isinstance(doc, dict) and set(doc) == HOLD_KEYS and doc['status'] == HOLD_STATUS
              and doc['reason'] == h['reason'] and doc['reason'] in PLANNED_HOLD_REASONS and doc['sid'] == SID
              and type(doc['sid']) is int and doc['stop_sent_by_this_monitor'] is False and doc['lease_renewal'] == 'STOPPED'
              and doc['at'] == h['at'])
        if ok:
            state['hold_at'] = aware_epoch(doc['at'])        # 시각은 실제 hold.json 에서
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
        if not names <= PRED_OUTPUT_ALLOWED or not {'armed.json', 'lease-granted.json', 'hold.json', 'error.json'} <= names:
            return False
        return all((out / n).is_file() and not (out / n).is_symlink() for n in names - {'segments'})

    def root_not_final():
        if (pred / 'final.json').exists() or (pred / 'final.json').is_symlink():
            return False
        f = pred / 'error.json'
        if not f.exists() and not f.is_symlink():
            return h['root_error_sha256'] is None          # Ctrl+C 로 끝난 러너 — 루트 종료 기록 없음(새로 만들지 않는다)
        raw = read_file(f)
        return sha(raw) == h['root_error_sha256'] and strict_json(raw) == RUNNER_ERROR

    def folder_no_start():
        return not any((folder / n).exists() for n in ('sent-start', 'start-response.json')) \
            and not (pred / 'CANCEL').exists() and not (folder / 'CANCEL').exists()

    def pids_recorded():
        pid_txt = read_file(pred / 'pid.txt').decode('ascii')
        phase = strict_json(read_file(folder / 'phase.json'))
        # 러너는 text 모드로 쓴다(운영 Linux '\n', 로컬 Windows 시험 '\r\n'). 숫자 한 줄만 받는다.
        return (re.fullmatch(r'[0-9]+\r?\n', pid_txt) is not None and int(pid_txt) == p['runner_pid']
                and isinstance(phase, dict) and set(phase) == {'phase', 'observer_pid', 'watchdog_pid'} and phase['phase'] == 'OBSERVING'
                and phase['observer_pid'] == p['observer_pid'] and phase['watchdog_pid'] == p['watchdog_pid'])

    def old_config_and_planned_change():
        raw = read_file(folder / 'observer-config.json')
        oc = strict_json(raw)
        if sha(raw) != p['observer_config_sha256'] or oc.get('mode') != 'adopt':
            return False
        if not predecessor_execution_matches(pred, oc, ex) \
                or exact_epoch(oc.get('baseline_started_epoch')) != Decimal(ex['started_epoch']):
            return False
        ol, nl = oc['lease'], new_cfg['lease']
        backend_changed = (oc['backend_image'], oc['backend_started_at']) != (new_cfg['backend_image'], new_cfg['backend_started_at'])
        return (backend_changed and ol['accepted_product_boot_id'] != nl['accepted_product_boot_id']
                and ol['accepted_kernel_boot_id'] == nl['accepted_kernel_boot_id'] and ol['holder'] == nl['holder'])

    def processes_dead():
        return all(pid_state(x) != 'control' for x in (p['runner_pid'], p['observer_pid'], p['watchdog_pid']))

    def block_dir_exact():
        return listing(block_dir) == rec['block_dir']

    def run_lock_predecessor():
        lock = strict_json(read_file(block_dir / 'RUN-LOCK'))
        return (isinstance(lock, dict) and set(lock) == {'batch', 'pid', 'at', 'mode', 'started_epoch'}
                and pathlib.PurePosixPath(str(lock['batch']).replace('\\', '/')).name == p['batch'] and lock['mode'] == 'adopt'
                and lock['started_epoch'] == ex['started_epoch'] and lock['pid'] == p['runner_pid'])

    def adopt_marker():
        return (block_dir / ('ADOPT-DYNAMIC-94-' + ex['started_epoch'])).is_file()

    def blocked_planned():
        hold_blocks = 0
        for name in rec['block_dir']:
            if not name.startswith('BLOCKED-'):
                continue
            doc = strict_json(read_file(block_dir / name))
            if _BLOCKED94.fullmatch(name):
                if not (isinstance(doc, dict) and set(doc) == {'sid', 'reason', 'at'} and doc['sid'] == SID
                        and doc['reason'] == 'HOLD_NO_LEASE:' + h['reason']):
                    return False
                hold_blocks += 1
            elif name == 'BLOCKED-RUNNER-%d.json' % p['runner_pid']:
                if not (isinstance(doc, dict) and set(doc) == {'reason'} and doc['reason'] == RUNNER_BLOCK_REASON):
                    return False
            else:
                return False
        return hold_blocks == 1

    def not_handed_over_before():
        return not any(x.name.startswith('HANDOVER-') for x in block_dir.iterdir())

    check('predecessor_adopt_origin', adopt_origin)
    check('predecessor_hold_planned', hold_planned)
    check('predecessor_error_is_same_hold', error_is_same_hold)
    check('predecessor_watchdog_held_consistent', watchdog_held)
    check('predecessor_output_known_no_stop_or_final', output_known)
    check('predecessor_root_not_final', root_not_final)
    check('predecessor_no_start_or_cancel', folder_no_start)
    check('predecessor_pids_recorded', pids_recorded)
    check('predecessor_config_and_planned_change', old_config_and_planned_change)
    check('predecessor_processes_dead', processes_dead)
    check('block_dir_exactly_recorded', block_dir_exact)
    check('run_lock_is_predecessor_adopt', run_lock_predecessor)
    check('adopt_marker_is_execution', adopt_marker)
    check('blocked_reasons_planned', blocked_planned)
    check('not_handed_over_before', not_handed_over_before)
    return res, state['hold_at']


def marker_names(rec, approval_sha):
    return ('HANDOVER-%s-DYNAMIC-94-%s' % (rec['predecessor']['batch'], rec['execution']['started_epoch']),
            'HANDOVER-APPROVAL-' + approval_sha)


# ── 러너: 판정 ───────────────────────────────────────────────────────

def check_runner(root, cfg, approval_path, pred, block_dir, control_procs, lease_checks, kernel_boot, lease_get, now):
    """잠금·표지 전 판정(읽기만). 반환 (ok, history, ctx). ctx 는 수용 때만 소비에 쓴다."""
    checks = {}
    info = {'mode': 'handover'}
    ctx = {}

    def check(name, fn):
        try:
            checks[name] = fn() is True
        except Exception:
            checks[name] = False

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
    check('record_file_is_config_hash', lambda: rec_raw is not None and sha(rec_raw) == cfg['handover']['record_sha256'])
    check('record_shape', lambda: rec is not None)
    check('approval_shape', lambda: ap is not None)
    check('approval_bound_to_record', lambda: ap['handover_record_sha256'] == sha(rec_raw) and ap['successor_batch'] == cfg['batch_name'])
    check('record_matches_config', lambda: rec['predecessor']['batch'] == cfg['predecessor'] and rec['successor']['batch'] == cfg['batch_name']
          and rec['successor']['review_pin'] == cfg['lease']['review_pin'])
    if rec is None or ap is None:
        return False, {'checks': checks, **info}, None
    pchecks, hold_at = predecessor_checks(rec, pred, block_dir, cfg)
    checks.update(pchecks)
    try:
        db = read_db()
    except Exception:
        db = None
    checks.update(db_checks(db if db is not None else {}, rec))
    local = now()
    if hold_at is None:
        checks.update({k: False for k in ('server_time_confirmed', 'hold_in_deploy_window', 'approval_after_hold', 'approval_not_future',
                                          'approval_lifetime_max_60m', 'approval_unexpired')})
    else:
        checks.update(time_checks(local, db if db is not None else {}, rec, ap, hold_at))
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
    if ok:
        ctx = {'record': rec, 'record_sha256': sha(rec_raw), 'approval_raw': ap_raw, 'approval_sha256': ap_sha, 'markers': names}
    return ok, hist, ctx if ok else None


# ── 러너: 소비(1회) ───────────────────────────────────────────────────

def _write_excl(path, data):
    """O_EXCL 생성 → 쓰기 → flush/fsync → 다시 읽어 바이트 검증. 이미 있으면 FileExistsError."""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if read_file(path) != data:
        raise RuntimeError('MARKER_VERIFY_FAILED')


def consume(root, cfg, ctx, block_dir, pred, state):
    """수용 뒤 1회. 순서: 승인 원문 사본(배치 안) → HANDOVER 표지 → 승인 소비 표지 → 결과 기록. 어느 단계든 실패하면 예외 —
    감시기를 띄우지 않으므로 임대 0. 생긴 표지는 지우지 않고 자동 재시도하지 않는다(같은 인계는 이후 영구 거절, 별도 검토).
    state['lock_owned'] 는 이 실행이 HANDOVER 표지를 실제로 만든 뒤에만 True(경쟁에서 진 실행은 차단 표지를 남기지 않는다)."""
    h_name, a_name = ctx['markers']
    _write_excl(root / APPROVAL_COPY, ctx['approval_raw'])
    body = (json.dumps({'batch': cfg['batch_name'], 'pid': os.getpid(), 'at': base.utc(), 'mode': 'handover',
                        'from_batch': ctx['record']['predecessor']['batch'], 'started_epoch': ctx['record']['execution']['started_epoch'],
                        'from_run_lock_sha256': ctx['record']['block_dir']['RUN-LOCK'], 'record_sha256': ctx['record_sha256'],
                        'approval_sha256': ctx['approval_sha256']}, sort_keys=True) + '\n').encode('ascii')
    hp, ap = block_dir / h_name, block_dir / a_name
    try:
        fd = os.open(str(hp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    except FileExistsError:
        raise RuntimeError('HANDOVER_ALREADY_CONSUMED')
    state['lock_owned'] = True                       # 이 표지는 이 실행이 만들었다 — 이후 실패는 차단 표지를 남긴다
    with os.fdopen(fd, 'wb') as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    if read_file(hp) != body:
        raise RuntimeError('HANDOVER_MARKER_VERIFY_FAILED')
    try:
        _write_excl(ap, body)
    except FileExistsError:
        raise RuntimeError('APPROVAL_ALREADY_CONSUMED')
    expected = dict(ctx['record']['block_dir'])
    expected[h_name] = sha(body)
    expected[a_name] = sha(body)
    if listing(block_dir) != expected:
        raise RuntimeError('BLOCK_DIR_CHANGED_DURING_CONSUME')
    spec = {'batch_root': str(root), 'record_sha256': ctx['record_sha256'], 'approval_sha256': ctx['approval_sha256'],
            'block_dir_expected': expected, 'predecessor_root': str(pred)}
    base.record(root / CONSUMED, {'markers': [h_name, a_name], 'marker_sha256': sha(body), 'spec': spec, 'at': base.utc()})
    return spec


# ── 감시기: 최초 임대 POST 직전 재확인 ─────────────────────────────────

SPEC_KEYS = {'batch_root', 'record_sha256', 'approval_sha256', 'block_dir_expected', 'predecessor_root'}


def valid_spec(spec):
    return (isinstance(spec, dict) and set(spec) == SPEC_KEYS and isinstance(spec['batch_root'], str)
            and is_sha(spec['record_sha256']) and is_sha(spec['approval_sha256'])
            and isinstance(spec['block_dir_expected'], dict) and all(is_sha(v) for v in spec['block_dir_expected'].values())
            and isinstance(spec['predecessor_root'], str) and _BATCH.fullmatch(pathlib.Path(spec['predecessor_root']).name) is not None)


def allowed_monitor_procs(out, config_path):
    """이 배치의 감시기 자신·부모 러너·이 설정의 보조 감시만 허용. PID 만으로 보지 않고 명령줄·부모 관계·phase 기록을 함께 본다."""
    me, parent = os.getpid(), os.getppid()
    try:
        phase = strict_json(read_file(out.parent / 'phase.json'))
        dog = phase.get('watchdog_pid') if isinstance(phase, dict) else None
    except Exception:
        dog = None
    cfg_b = str(config_path).encode()

    def ok(pid, cmd):
        if pid == me:
            return b'cont_monitor.py' in cmd and cfg_b in cmd and b'--watchdog' not in cmd
        if pid == parent:
            return b'cont_runner.py' in cmd and not any(m in cmd for m in CONTROL_MARKERS if m != b'cont_runner.py')
        if type(dog) is int and pid == dog:
            return b'cont_monitor.py' in cmd and b'--watchdog' in cmd and cfg_b in cmd
        return False
    return ok


def pregrant(cfg, out, config_path, lease_checks_fn=None, now=None):
    """None = 통과, 문자열 = 실패 조건 목록(최초 부여를 하지 않는다 → 감시기가 무임대 보류)."""
    spec = cfg['handover']
    root = pathlib.Path(spec['batch_root'])
    failed = []

    def check(name, fn):
        try:
            ok = fn() is True
        except Exception:
            ok = False
        if not ok:
            failed.append(name)
    rec = ap = None
    try:
        rec_raw = read_file(root / RECORD)
        ap_raw = read_file(root / APPROVAL_COPY)
        if sha(rec_raw) != spec['record_sha256'] or sha(ap_raw) != spec['approval_sha256']:
            raise RuntimeError('INPUT_CHANGED')
        rec, ap = validate_record(strict_json(rec_raw)), validate_approval(strict_json(ap_raw))
    except Exception:
        return 'inputs_unchanged'
    pred = pathlib.Path(spec['predecessor_root'])
    if pred.name != rec['predecessor']['batch']:
        return 'predecessor_root_mismatch'
    out_pred = pred / '01-DYNAMIC-94' / 'observer-output'
    hold_at = None
    try:
        doc = strict_json(read_file(out_pred / 'hold.json'))
        if sha(read_file(out_pred / 'hold.json')) == rec['hold']['hold_sha256'] \
                and sha(read_file(out_pred / 'error.json')) == rec['hold']['error_sha256']:
            hold_at = aware_epoch(doc['at'])
    except Exception:
        hold_at = None
    check('predecessor_hold_unchanged', lambda: hold_at is not None)
    try:
        db = read_db()
    except Exception:
        db = {}
    failed += [k for k, v in db_checks(db, rec).items() if not v]
    local = (now or base.WALL)()
    if hold_at is not None:
        failed += [k for k, v in time_checks(local, db, rec, ap, hold_at).items() if not v]
    check('block_dir_exactly_expected', lambda: listing(cfg['block_dir']) == spec['block_dir_expected'])
    check('no_other_control_process', lambda: scan_control(allowed_monitor_procs(out, config_path)) == [])
    if lease_checks_fn is None:
        import cont_runner                                  # 같은 형식 판정(adopt-r2 F3)을 다시 쓴다
        lease_checks_fn = cont_runner.lease_view_checks

    def lease_free():
        view = lease_api.request('GET', lease_api.GET_PATH, base.token(), parse_float=Decimal)
        contract, free = lease_checks_fn(view)
        return contract and free
    check('no_valid_lease_held', lease_free)
    return ','.join(failed) if failed else None
