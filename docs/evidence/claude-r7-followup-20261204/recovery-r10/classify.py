"""r9 전환(transition) 배치의 실패·보류 상태를 파일만 읽어 분류한다. 운영 실행기가 아니다.

    python -I -B -X utf8 classify.py --batch <전환 배치 폴더> --block-dir <표지 폴더>

- 읽기만 한다: 입력 폴더의 파일을 만들거나 고치거나 지우지 않는다. 결과는 표준 출력 JSON 한 개다.
- 네트워크·SSH·DB·/proc·임대·세션 제어를 하지 않는다. 그래서 프로세스 생존·DB(보유/미결/정산/정리)·서버 임대 상태는
  언제나 '미확인'으로 낸다. 체인(원점 adopt·인계 기록·승인·표지 본문) 의미 재검증도 하지 않는다 — 그것은 transition.py 몫이다.
- 기준 원문: review-transition-r9-20261204/monitor-bf 의 transition.py(bdcba1b7…)·cont_runner.py(dce72bc4…)·
  cont_monitor.py·lease_keeper.py(1678be4e…) 가 쓰는 파일 이름·순서. 아래 상수는 그 원문에서 옮겼다.
- 파일이 없거나 읽을 수 없으면 그 값은 '미확인'이다. 형식 오류·중복 키·심볼릭 링크는 값으로 쓰지 않고 이상(anomalies)에 적는다.

r10(12-04, claude-r7-followup-20261204) — review-cause-r7 반례2. r9 검사기는 lease-granted.json 이 '있기만' 하면 부여로 봤다
(손상 JSON·빈 객체·first_grant=false 도 TRANSITION_ADMITTED_OBSERVING). 이제:
- 부여 파일은 읽기·JSON(중복 키·NaN/Infinity 거절)·객체·필수 5칸(at·target·product_boot_id·first_grant·ttl_seconds, 그 밖 키 거절)·
  타입·정책값(target=DYNAMIC:94, ttl_seconds=90 정수, first_grant=true, product_boot_id 가 observer-config.json lease 의
  accepted_product_boot_id 와 같음, at 유한 양수)이 모두 확정될 때만 부여 근거다. 하나라도 아니면 GRANT_EVIDENCE_INVALID —
  보류·종료 기록이 있어도 '전환 성공 뒤' 상태로 분류하지 않는다. 기준(원문): lease_keeper.Keeper.tick 의 GRANTED_FILE 기록,
  lease_api.TARGET, lease_keeper.TTL_SECONDS, cont_runner.run 의 mcfg['lease'].
- 러너 phase.json 이 OBSERVING 일 때만 TRANSITION_ADMITTED_OBSERVING. 유효한 부여 근거가 있어도 phase 가 ADMITTING·다른 값·없음·
  손상이면 TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING(러너가 단계 기록 전에 끝났을 수 있음, 오류로도 OBSERVING 으로도 추정 안 함).
- 유효한 부여 근거는 과거 최초 POST 1회 성공만 말한다. 현재 임대 유효·갱신·프로세스 생존은 어느 상태에서도 미확인이다.
"""
import hashlib
import json
import math
import pathlib
import re
import sys

UNKNOWN = '미확인'
ABSENT = '없음'
SID = 94
RECORD, APPROVAL_COPY, CONSUMED = 'transition-record.json', 'transition-approval.used.json', 'transition-consumed.json'
FOLDER, OUT = '01-DYNAMIC-94', 'observer-output'
GRANTED = 'lease-granted.json'
PLANNED_HOLD_REASONS = frozenset({'PIN_CHANGED', 'WATCHDOG_PIN_CHANGED', 'LEASE_HALTED_PRODUCT_BOOT_NOT_ACCEPTED',
                                  'LEASE_HALTED_SUPERVISION_LEASE_BOOT_MISMATCH'})
MAX_BYTES = 4 * 1024 * 1024
GRANT_KEYS = ('at', 'first_grant', 'product_boot_id', 'target', 'ttl_seconds')   # r10: lease_keeper 가 쓰는 5칸
GRANT_TARGET, GRANT_TTL = 'DYNAMIC:94', 90                                       # r10: lease_api.TARGET, lease_keeper.TTL_SECONDS
_UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
_SHA = re.compile(r'[0-9a-f]{64}')

ROOT_FILES = ('run-config.json', RECORD, APPROVAL_COPY, CONSUMED, 'run-once', 'pid.txt', 'history.json', 'error.json', 'final.json')
FOLDER_FILES = ('observer-config.json', 'phase.json')
OUT_FILES = ('armed.json', GRANTED, 'hold.json', 'error.json', 'final.json', 'watchdog-held.json', 'lease-state.json', 'lease.jsonl')

# 상태 → (설명, 금지, 다음 결정 경계). RECOVERY.md 표와 같은 키·같은 뜻이다(test_classify 가 대조).
COMMON_FORBIDDEN = ['RUN-LOCK·ADOPT·HANDOVER·TRANSITION·BLOCKED 표지 삭제·재작성', '배치 기록(error/history/hold/소비 기록) 수정',
                    '같은 배치 러너 재실행(run-once)', '같은 승인 파일 재사용', '세션 정지·시작·청산 자동 실행', 'B안 자동 실행']
GUIDE = {
    'NOT_RUN': ('러너 실행 흔적 없음', [],
                '전환 실행 여부는 사용자 직접 1회 실행 계약대로. 이 검사로 실행을 대신하지 않는다'),
    'RUNNER_IN_PROGRESS_OR_UNKNOWN': ('run-once 는 있으나 error/표지 없음 — 판정 중이거나 비정상 종료', [],
                                      '프로세스 생존을 총괄 읽기 전용으로 확인하기 전 어떤 조치도 하지 않는다'),
    'PRE_CONSUME_FAILURE': ('소비 전 실패 — 이 배치의 TRANSITION 표지 없음, 감시기 미기동, 임대 POST 0', [],
                            '원인 해소 뒤 새 배치·새 전환 기록·새 승인으로 한 번 더 할지, 무임대 유지로 둘지 사용자 결정. '
                            '다른 배치가 이미 같은 이전 배치를 소비했으면 그 배치의 상태를 따로 분류한다'),
    'POST_MARKER_FAILURE': ('첫 표지 뒤 실패 — 이 배치의 TRANSITION 표지 있음, 최초 임대 없음, 감시 보류 기록 없음',
                            ['같은 이전 배치에서 transition 재시도(표지가 있어 영구 거절)', '표지·차단 정리 후 재실행'],
                            '전환 경로는 닫혔다. 무임대 유지 또는 B안(세션 정지→재대조→새 원점 adopt)을 사용자가 별도로 결정'),
    'POST_MARKER_IN_PROGRESS_OR_UNKNOWN': ('표지는 있으나 error·보류·임대 기록 없음 — 감시기 기동/인수 대기 중이거나 비정상 종료',
                                           ['같은 이전 배치에서 transition 재시도'],
                                           '프로세스 생존·임대를 총괄 읽기 전용으로 확인하기 전 어떤 조치도 하지 않는다'),
    'PREGRANT_HOLD': ('최초 임대 전 보류 — 감시기가 부여 직전 재확인 거절 또는 인수 대기 초과로 무임대 보류',
                      ['같은 이전 배치에서 transition 재시도', '보류 해제·임대 수동 요청'],
                      '전환 경로는 닫혔다. 보류 사유를 보고하고 무임대 유지 또는 B안을 사용자가 별도로 결정'),
    'TRANSITION_ADMITTED_OBSERVING': ('전환 성공 — 유효한 최초 임대 부여 기록·러너 단계 OBSERVING, 보류·종료 기록 없음'
                                      '(현재 임대 유효·생존은 미확인)',
                                      ['이 배치를 이전 배치로 하는 transition·handover(상한 도달, 코드가 거절)'],
                                      '다음 계획 배포 전, 배포 뒤 승계 경로가 없다는 점(상한 2고리)을 사용자가 먼저 결정'),
    'NEXT_PLANNED_DEPLOY_HOLD': ('전환 성공 뒤 다음 계획 배포 HOLD — 계획 4사유, 무임대',
                                 ['이 배치에서 transition·handover 재전환(상한 도달)', '상한 이후 자동 재전환'],
                                 '무임대 유지 또는 B안을 사용자가 별도로 결정. 새 승계 설계는 별도 검토'),
    'POST_GRANT_HOLD_OTHER': ('전환 성공 뒤 계획 밖 보류', ['이 배치에서 transition·handover 재전환'],
                              '보류 사유를 보고하고 원인 확인 전 조치하지 않는다'),
    'POST_GRANT_FINAL': ('전환 성공 뒤 감시 종료 기록(final)', ['이 배치에서 transition·handover 재전환'],
                         '종료 사유·정지 요청 여부를 보고하고 사용자 결정'),
    'GRANT_EVIDENCE_INVALID': ('최초 부여 파일은 있으나 부여 근거로 확정할 수 없음 — 손상·필드 결측/null/타입·정책값(대상·boot·TTL) 불일치',
                               ['이 파일을 부여 근거로 사용', '같은 이전 배치에서 transition 재시도', '부여 파일 수정·재작성'],
                               '원문 바이트를 보존하고 총괄이 lease.jsonl·서버 임대·프로세스를 읽기 전용으로 확인. 부여 여부를 추정하지 않는다'),
    'TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING': (
        '유효한 최초 부여 기록은 있으나 러너 phase.json 이 OBSERVING 이 아님(ADMITTING·다른 값·없음·손상) — '
        '러너가 단계 기록 전에 끝났을 수 있음. 오류로도 OBSERVING 으로도 추정하지 않음(현재 임대 유효·생존은 미확인)',
        ['phase.json 을 OBSERVING 으로 고쳐 쓰기', '같은 승인·실행 명령 재실행', '이 배치를 이전 배치로 하는 transition·handover'],
        '총괄이 주/보조 생존·heartbeat·임대 갱신을 읽기 전용으로 확인. 러너 종료 경위는 별도 파일 상태 조사로 남긴다'),
    'INCONSISTENT': ('파일 조합이 r9 원문 순서로 설명되지 않음', ['어떤 자동 조치도'],
                     '원문 바이트를 보존하고 총괄 검토'),
    'NOT_TRANSITION_BATCH': ('전환 배치가 아님 또는 설정 불명', [], '올바른 배치 폴더로 다시 분류'),
}


class Bad(Exception):
    pass


def _no_dup(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise Bad('DUPLICATE_KEY:' + k)
        d[k] = v
    return d


def _const(x):
    raise Bad('NON_FINITE:' + x)


def read_bytes(p):
    """심볼릭 링크·폴더·과대 파일은 읽지 않는다. 없으면 None."""
    if p.is_symlink():
        raise Bad('SYMLINK')
    if not p.exists():
        return None
    if not p.is_file():
        raise Bad('NOT_FILE')
    raw = p.read_bytes()
    if len(raw) > MAX_BYTES:
        raise Bad('TOO_LARGE')
    return raw


def parse(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_no_dup, parse_constant=_const)


class Reader:
    def __init__(self):
        self.anomalies = []
        self.evidence = {}

    def raw(self, p, label):
        try:
            b = read_bytes(p)
        except Exception as e:
            self.anomalies.append('%s %s' % (label, e))
            self.evidence[label] = UNKNOWN
            return None
        self.evidence[label] = ABSENT if b is None else {'sha256': hashlib.sha256(b).hexdigest(), 'bytes': len(b)}
        return b

    def json(self, p, label):
        b = self.raw(p, label)
        if b is None:
            return None
        try:
            v = parse(b)
        except Exception as e:
            self.anomalies.append('%s 형식 %s' % (label, type(e).__name__ if not isinstance(e, Bad) else e))
            return None
        return v

    def jsonl(self, p, label):
        b = self.raw(p, label)
        if b is None:
            return None
        rows = []
        for i, line in enumerate(b.decode('utf-8', 'replace').splitlines()):
            try:
                rows.append(parse(line.encode('utf-8')))
            except Exception:
                self.anomalies.append('%s %d행 형식 오류' % (label, i))
                rows.append(None)
        return rows


def grant_problems(granted, mcfg):
    """r10: 부여 파일을 부여 근거로 쓸 수 없는 사유 목록(비면 유효). granted 는 Reader.json 결과(None = 읽기·JSON 실패)."""
    if granted is None:
        return ['UNREADABLE_OR_INVALID_JSON']
    if not isinstance(granted, dict):
        return ['NOT_OBJECT']
    p = ['MISSING:' + k for k in GRANT_KEYS if k not in granted]
    p += ['UNEXPECTED_KEY:' + k for k in sorted(set(granted) - set(GRANT_KEYS))]
    p += ['NULL:' + k for k in GRANT_KEYS if k in granted and granted[k] is None]
    have = {k: granted[k] for k in GRANT_KEYS if granted.get(k) is not None}
    if 'at' in have:
        at = have['at']
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at) or at <= 0:
            p.append('INVALID:at')
    if 'target' in have:
        p += ['INVALID:target'] if not isinstance(have['target'], str) else ['MISMATCH:target'] if have['target'] != GRANT_TARGET else []
    if 'first_grant' in have:
        p += ['INVALID:first_grant'] if type(have['first_grant']) is not bool else ['NOT_FIRST_GRANT'] if not have['first_grant'] else []
    if 'ttl_seconds' in have:
        p += ['INVALID:ttl_seconds'] if type(have['ttl_seconds']) is not int else ['MISMATCH:ttl_seconds'] if have['ttl_seconds'] != GRANT_TTL else []
    if 'product_boot_id' in have:
        b = have['product_boot_id']
        lease = mcfg.get('lease') if isinstance(mcfg, dict) else None
        ref = lease.get('accepted_product_boot_id') if isinstance(lease, dict) else None
        if not (isinstance(b, str) and _UUID.fullmatch(b)):
            p.append('INVALID:product_boot_id')
        elif not (isinstance(ref, str) and _UUID.fullmatch(ref)):
            p.append('BOOT_REFERENCE_UNKNOWN')   # 감시기 설정의 accepted_product_boot_id 를 확정할 수 없음
        elif b != ref:
            p.append('MISMATCH:product_boot_id')
    return p


def present(ev):
    return isinstance(ev, dict)


def listing(block_dir, rd):
    if block_dir.is_symlink() or not block_dir.is_dir():
        rd.anomalies.append('표지 폴더 없음 또는 링크')
        return None
    names = sorted(p.name for p in block_dir.iterdir())
    return names


def classify(batch, block_dir):
    batch, block_dir = pathlib.Path(batch), pathlib.Path(block_dir)
    rd = Reader()
    cfg = rd.json(batch / 'run-config.json', 'run-config.json')
    rec = rd.json(batch / RECORD, RECORD)
    for n in ROOT_FILES[2:]:
        if n not in rd.evidence:
            rd.raw(batch / n, n)
    folder, out = batch / FOLDER, batch / FOLDER / OUT
    for n in FOLDER_FILES:
        rd.raw(folder / n, FOLDER + '/' + n)
    for n in OUT_FILES:
        rd.raw(out / n, FOLDER + '/' + OUT + '/' + n)
    ev = rd.evidence
    res = {'batch': batch.name, 'state': None, 'evidence': ev, 'anomalies': rd.anomalies, 'report': {},
           'unconfirmed_by_design': ['프로세스 생존(/proc 읽지 않음)', 'DB 보유·미결·정산·정리 대기·세션 실행', '서버 임대 상태',
                                     '체인 의미 재검증(원점·인계 기록·승인·표지 본문)',
                                     '현재 임대 유효(부여 파일은 과거 최초 POST 1회 성공만 말한다)']}

    def done(state):
        res['state'] = state
        desc, forb, nxt = GUIDE[state]
        res['meaning'] = desc
        res['forbidden'] = COMMON_FORBIDDEN + forb
        res['next_decision'] = nxt
        return res

    if not (isinstance(cfg, dict) and cfg.get('mode') == 'transition' and cfg.get('batch_name') == batch.name
            and isinstance(cfg.get('predecessor'), str) and cfg['predecessor']):
        return done('NOT_TRANSITION_BATCH')
    pred = cfg['predecessor']
    rep = res['report']
    rep['predecessor'] = pred
    names = listing(block_dir, rd)
    if names is None:
        return done('INCONSISTENT')

    # 러너 기록
    pid_raw = rd.raw(batch / 'pid.txt', 'pid.txt')
    pid = None
    if pid_raw is not None:
        s = pid_raw.decode('ascii', 'replace').strip()
        pid = int(s) if s.isdigit() and s[0] != '0' else None
        if pid is None:
            rd.anomalies.append('pid.txt 형식 오류')
    rep['runner_pid'] = pid if pid is not None else UNKNOWN
    err = rd.json(batch / 'error.json', 'error.json')
    rep['runner_error'] = ({k: err.get(k) for k in ('status', 'category', 'reason')} if isinstance(err, dict)
                           else ABSENT if ev.get('error.json') == ABSENT else UNKNOWN)
    hist = rd.json(batch / 'history.json', 'history.json')
    if isinstance(hist, dict) and isinstance(hist.get('checks'), dict):
        rep['failed_checks'] = sorted(k for k, v in hist['checks'].items() if v is not True)
        for k in ('record_problem', 'approval_problem'):
            if k in hist:
                rep[k] = hist[k]
    else:
        rep['failed_checks'] = ABSENT if ev.get('history.json') == ABSENT else UNKNOWN

    # 표지: 이 이전 배치에 대한 TRANSITION 표지(정확 이름은 기록의 started_epoch 로 만든다)
    prefix = 'TRANSITION-%s-DYNAMIC-%d-' % (pred, SID)
    tnames = [n for n in names if n.startswith(prefix)]
    exp = None
    try:
        exp = prefix + str(rec['execution']['started_epoch'])
    except Exception:
        rep['expected_marker'] = UNKNOWN
    if exp:
        rep['expected_marker'] = exp
    ours, other_batch = False, None
    if len(tnames) > 1 or (exp and tnames and tnames[0] != exp):
        rd.anomalies.append('TRANSITION 표지 이름이 기록과 다름 또는 여러 개: ' + ','.join(tnames))
        rep['markers'] = tnames
        return done('INCONSISTENT')
    if tnames:
        body = rd.json(block_dir / tnames[0], 'block/' + tnames[0])
        if not isinstance(body, dict):
            return done('INCONSISTENT')
        if body.get('batch') == batch.name and body.get('mode') == 'transition' and body.get('from_batch') == pred:
            ours = True
            if pid is not None and body.get('pid') != pid:
                rd.anomalies.append('TRANSITION 표지 pid 가 pid.txt 와 다름')
                return done('INCONSISTENT')
        else:
            other_batch = body.get('batch')
    ap_raw = rd.raw(batch / APPROVAL_COPY, APPROVAL_COPY)
    ap_marker = ('TRANSITION-APPROVAL-' + hashlib.sha256(ap_raw).hexdigest()) if ap_raw is not None else None
    rep['markers'] = {'transition': tnames[0] if tnames else ABSENT,
                      'approval': (ap_marker if ap_marker in names else ABSENT) if ap_marker else UNKNOWN}
    rblock = 'BLOCKED-RUNNER-%d.json' % pid if pid is not None else None
    rep['runner_block'] = (rblock if rblock in names else ABSENT) if rblock else UNKNOWN
    rep['blocked_dynamic'] = [n for n in names if n.startswith('BLOCKED-DYNAMIC-%d-' % SID)]
    nxt = [n for n in names if n.startswith(('TRANSITION-%s-' % batch.name, 'HANDOVER-%s-' % batch.name))]
    if nxt:
        rd.anomalies.append('이 배치를 이전 배치로 하는 승계 표지가 있음(r9 는 거절해야 함): ' + ','.join(nxt))
        return done('INCONSISTENT')

    ran = any(present(ev.get(n)) for n in ('run-once', 'pid.txt', 'history.json', 'error.json'))
    monitor_files = any(present(ev.get(FOLDER + '/' + n)) for n in FOLDER_FILES)
    if not ours:
        if other_batch is not None:
            rep['predecessor_consumed_by'] = other_batch if isinstance(other_batch, str) else UNKNOWN
        if monitor_files or present(ev.get(CONSUMED)):
            rd.anomalies.append('이 배치 표지 없이 감시기 폴더·소비 기록이 있음')
            return done('INCONSISTENT')
        if not ran:
            return done('NOT_RUN')
        if not isinstance(err, dict):
            return done('RUNNER_IN_PROGRESS_OR_UNKNOWN')
        rep['stage'] = ('consume_started_before_first_marker' if present(ev.get(APPROVAL_COPY))
                        else 'checks_refused' if present(ev.get('history.json')) else 'before_checks')
        if rep['runner_block'] not in (ABSENT, UNKNOWN):
            rd.anomalies.append('소비 전 실패인데 러너 차단 표지가 있음')
        return done('PRE_CONSUME_FAILURE')

    # 이 배치가 표지를 만들었다
    rep['consumed_record'] = ABSENT if ev.get(CONSUMED) == ABSENT else 'present' if present(ev.get(CONSUMED)) else UNKNOWN
    granted = rd.json(out / GRANTED, FOLDER + '/' + OUT + '/' + GRANTED)
    hold = rd.json(out / 'hold.json', FOLDER + '/' + OUT + '/' + 'hold.json')
    lease_rows = rd.jsonl(out / 'lease.jsonl', FOLDER + '/' + OUT + '/' + 'lease.jsonl') or []
    ok_rows = [r for r in lease_rows if isinstance(r, dict) and r.get('ok') is True]
    rep['lease_rows'] = {'rows': len(lease_rows), 'ok': len(ok_rows),
                         'post_called_failures': sum(1 for r in lease_rows if isinstance(r, dict) and r.get('ok') is False
                                                     and r.get('api_post_called') is True),
                         'last_code': next((r.get('code') for r in reversed(lease_rows) if isinstance(r, dict) and r.get('ok') is False),
                                           None)} if present(ev.get(FOLDER + '/' + OUT + '/lease.jsonl')) else ABSENT
    if isinstance(hold, dict):
        rep['hold'] = {'reason': hold.get('reason'), 'at': hold.get('at'), 'stop_sent_by_this_monitor': hold.get('stop_sent_by_this_monitor')}
    if isinstance(granted, dict):
        rep['first_grant'] = {k: granted.get(k) for k in ('at', 'first_grant', 'product_boot_id', 'ttl_seconds')}
    has_hold = present(ev.get(FOLDER + '/' + OUT + '/hold.json'))
    has_grant = present(ev.get(FOLDER + '/' + OUT + '/' + GRANTED))
    if not has_grant:
        if ok_rows:
            rd.anomalies.append('lease.jsonl 성공 행이 있는데 최초 부여 표지 없음')
            return done('INCONSISTENT')
        if has_hold:
            if isinstance(hold, dict) and hold.get('reason') in PLANNED_HOLD_REASONS:
                rd.anomalies.append('최초 부여 전 계획 사유 보류 — 부여 전 배포 변경으로 보임')
            return done('PREGRANT_HOLD')
        rep['stage'] = ('monitor_started' if monitor_files else 'consumed_before_monitor' if rep['consumed_record'] == 'present'
                        else 'between_markers_or_before_consumed_record')
        if isinstance(err, dict):
            if rep['runner_block'] == ABSENT:
                rd.anomalies.append('표지 뒤 실패인데 BLOCKED-RUNNER 없음 — 러너 강제 종료 등, 미확인')
            return done('POST_MARKER_FAILURE')
        return done('POST_MARKER_IN_PROGRESS_OR_UNKNOWN')
    if rep['consumed_record'] != 'present' or not monitor_files:
        rd.anomalies.append('최초 부여 표지는 있는데 소비 기록·감시기 설정이 없음')
        return done('INCONSISTENT')
    # r10: 파일 존재가 아니라 내용이 확정될 때만 부여 근거
    mcfg = rd.json(folder / 'observer-config.json', FOLDER + '/observer-config.json')
    phase = rd.json(folder / 'phase.json', FOLDER + '/phase.json')
    ph_ev = ev.get(FOLDER + '/phase.json')
    rep['runner_phase'] = (phase['phase'] if isinstance(phase, dict) and isinstance(phase.get('phase'), str) and phase['phase']
                           else ABSENT if ph_ev == ABSENT else UNKNOWN)
    probs = grant_problems(granted, mcfg)
    rep['grant_evidence'] = probs or 'VALID'
    if probs:
        rd.anomalies.append('최초 부여 파일을 부여 근거로 쓸 수 없음: ' + ','.join(probs))
        if has_hold and isinstance(hold, dict):
            rep['hold_reason_planned'] = hold.get('reason') in PLANNED_HOLD_REASONS
        return done('GRANT_EVIDENCE_INVALID')
    if has_hold:
        r = hold.get('reason') if isinstance(hold, dict) else None
        rep['hold_reason_planned'] = r in PLANNED_HOLD_REASONS if r is not None else UNKNOWN
        return done('NEXT_PLANNED_DEPLOY_HOLD' if r in PLANNED_HOLD_REASONS else 'POST_GRANT_HOLD_OTHER')
    if present(ev.get(FOLDER + '/' + OUT + '/final.json')):
        fin = rd.json(out / 'final.json', FOLDER + '/' + OUT + '/' + 'final.json')
        rep['final'] = {k: fin.get(k) for k in ('status', 'reason')} if isinstance(fin, dict) else UNKNOWN
        return done('POST_GRANT_FINAL')
    if rep['runner_phase'] != 'OBSERVING':   # r10
        return done('TRANSITION_GRANTED_RUNNER_PHASE_NOT_OBSERVING')
    return done('TRANSITION_ADMITTED_OBSERVING')


def main(argv):
    if len(argv) != 4 or argv[0] != '--batch' or argv[2] != '--block-dir':
        print('usage: classify.py --batch <배치 폴더> --block-dir <표지 폴더>', file=sys.stderr)
        return 2
    res = classify(argv[1], argv[3])
    sys.stdout.write(json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
