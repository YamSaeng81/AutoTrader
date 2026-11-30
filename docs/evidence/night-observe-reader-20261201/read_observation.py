"""dec-observe-20261130-r1 회수본 판독기 — 파일 전용(네트워크·SSH·서버·운영 파일 자동 탐색 없음).

입력 폴더를 읽기만 하고, 결과는 새 폴더(이미 있으면 멈춤)에 summary.json·summary.md 로 낸다.
판정 우선순위: error.json > 미완료 파일·해시 불일치·손상 > final.json > (final 없음: 기한 전 진행 중 / 기한 뒤 완료 미확인).
PID 로 완료·생존을 추정하지 않는다. 원문 보고 판정과 현재 관측은 다른 칸에 둔다. 어떤 결과도 거래 시작 GO 가 아니다.

사용: python -I read_observation.py <회수 폴더> --out <새 결과 폴더> --now <UTC ISO 시각>
      [--manifest <manifest.json> --manifest-prefix dec-observe-20261130-r1/] [--label <실측|합성>]
"""
import datetime as dt, hashlib, json, os, re, sys
from decimal import Decimal

JOB = 'dec-observe-20261130-r1'
SOURCE_SHA = '2891822a028177e1f8cf56adfb2625a4f88ca90f62f486f4998292366735a29c'   # dec-readiness-20261130/observe.py
END = dt.datetime(2026, 11, 30, 23, 0, tzinfo=dt.timezone.utc)
FINAL_GRACE = dt.timedelta(minutes=2)          # 마지막 반복(15초 대기)·final 기록 여유. 이 뒤 final 없음 = 완료 미확인
REPORTS = {'20261130-1000': None, '20261130-2200': dt.datetime(2026, 11, 30, 13, 14, tzinfo=dt.timezone.utc)}
MORNING_AT = dt.datetime(2026, 11, 30, 22, 55, tzinfo=dt.timezone.utc)
SAMPLE_PERIOD_S = 300
EXPECT = {
    'backend_image': 'sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d',
    'backend_started': '2026-11-30T07:36:42.351407794Z',
    'frontend_image': 'sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752',
    'members': [['LIVE', 203], ['LIVE', 215], ['DYNAMIC', 94]],
    'db': {'sid203_status': 'CREATED', 'sid203_orders': 0, 'running': 0, 'active': 0, 'positions': 0, 'cleanup': 0},
    'bound': Decimal('9954.18210375'),
}
KNOWN = re.compile(r'^(source\.sha256|launch\.json|state\.json|initial\.json|morning\.json|final\.json|error\.json|'
                   r'sample-\d{4}\.json|report-\d{8}-\d{4}\.json|report-\d{8}-\d{4}|observe\.py|run-once|collector\.log|state\.tmp)$')


def iso(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


class Reader:
    def __init__(self, root):
        self.root = root; self.integrity = []; self.incomplete = []; self.corrupt = []; self.notes = []

    def load(self, name):
        p = os.path.join(self.root, name)
        if not os.path.isfile(p):
            return None
        try:
            return json.loads(open(p, 'rb').read().decode('utf-8'), parse_float=Decimal)
        except (ValueError, UnicodeDecodeError) as e:
            self.corrupt.append('%s 읽기 실패: %s' % (name, type(e).__name__)); return None


def observe_row(name, v):
    """스냅샷 1개 → 관측 칸. 값이 없으면 '없음'으로 두고 채우지 않는다."""
    if not isinstance(v, dict):
        return {'file': name, 'read': False}
    g = lambda *ks: _dig(v, ks)
    row = {'file': name, 'read': True,
           'server_utc': (g('interval_server_utc') or [None])[0],
           'backend': [g('backend', 'image'), g('backend', 'started'), g('backend', 'restarts')],
           'frontend': [g('frontend', 'image'), g('frontend', 'restarts')],
           'health': g('health', 'status'), 'health_checked': g('health', 'lastCheckedAt'),
           'cap_bound': _s(g('cap_usage', 'boundKrw')), 'cap_remaining': _s(g('cap_usage', 'remainingBoundKrw')),
           'cap_unconfirmed': g('cap_usage', 'unconfirmedRows'), 'cap_exceeded': g('cap_usage', 'exceeded'),
           'members': g('members'), 'db': g('db')}
    diff = []
    if row['backend'][0] != EXPECT['backend_image']: diff.append('backend 이미지')
    if row['backend'][1] != EXPECT['backend_started']: diff.append('backend StartedAt')
    if row['backend'][2] != 0: diff.append('backend 재시작 수')
    if row['frontend'][0] != EXPECT['frontend_image']: diff.append('frontend 이미지')
    if row['health'] != 'UP': diff.append('health %s' % row['health'])
    if row['members'] != EXPECT['members']: diff.append('한도 회원')
    if row['db'] != EXPECT['db']: diff.append('DB(SID203/REAL) %s' % row['db'])
    b = g('cap_usage', 'boundKrw')
    if not isinstance(b, (Decimal, int)) or Decimal(b) != EXPECT['bound']: diff.append('누적 사용 상한 %s' % _s(b))
    if row['cap_unconfirmed'] != 0: diff.append('미확정 행 %s' % row['cap_unconfirmed'])
    if row['cap_exceeded'] is not False: diff.append('초과 %s' % row['cap_exceeded'])
    row['differs_from_pins'] = diff
    return row


def _dig(v, ks):
    for k in ks:
        if not isinstance(v, dict) or k not in v:
            return None
        v = v[k]
    return v


def _s(x):
    return None if x is None else str(x)


def report_original(r, tag):
    """보고 원문에서 판정 문구를 그대로 옮긴다(해석·정정 없음)."""
    meta = r.load('report-%s.json' % tag)
    folder = os.path.join(r.root, 'report-' + tag)
    out = {'tag': tag, 'meta': meta is not None, 'folder': os.path.isdir(folder)}
    if meta is None:
        return out
    out['capture_verdict'] = meta.get('verdict')
    files = meta.get('files') if isinstance(meta.get('files'), dict) else {}
    for n, m in files.items():
        p = os.path.join(folder, n)
        if not os.path.isfile(p):
            r.incomplete.append('보고 %s 파일 없음: %s' % (tag, n)); continue
        if sha(p) != m.get('sha256') or os.path.getsize(p) != m.get('bytes'):
            r.integrity.append('보고 %s 파일 해시/크기 불일치: %s' % (tag, n))
    txt = os.path.join(folder, tag + '.txt')
    if os.path.isfile(txt):
        lines = open(txt, 'rb').read().decode('utf-8', 'replace').split('\n')
        out['original_header'] = lines[0] if lines else None
        out['original_red_or_white_lines'] = [l for l in lines if l.startswith('🔴') or l.startswith('⚪') or ' 🔴 ' in l][:12]
    ls = os.path.join(folder, 'last_send')
    if os.path.isfile(ls):
        out['last_send'] = open(ls, 'rb').read().decode('utf-8', 'replace').strip()
    return out


def run(root, now, manifest=None, prefix=JOB + '/'):
    r = Reader(root)
    names = sorted(os.listdir(root))
    unknown = [n for n in names if not KNOWN.match(n) and not n.endswith('.uncommitted')]
    unc = [n for n in names if n.endswith('.uncommitted')]
    if unc: r.incomplete.append('기록 중이던 파일(.uncommitted): %s' % unc)
    # 출처
    s = os.path.join(root, 'source.sha256')
    if not os.path.isfile(s): r.incomplete.append('source.sha256 없음')
    elif open(s, 'rb').read().decode('utf-8', 'replace').strip() != SOURCE_SHA: r.integrity.append('source.sha256 이 observe.py 출처 해시와 다름')
    launch = r.load('launch.json')
    if launch is None: r.incomplete.append('launch.json 없음/읽기 실패')
    elif launch.get('source_sha256') != SOURCE_SHA or launch.get('read_only') is not True: r.integrity.append('launch.json 출처 해시/읽기 전용 표시 다름')
    if os.path.isfile(os.path.join(root, 'observe.py')) and sha(os.path.join(root, 'observe.py')) != SOURCE_SHA:
        r.integrity.append('observe.py 해시 다름')
    # 회수 manifest
    mf = {'given': manifest is not None}
    if manifest is not None:
        try:
            entries = json.loads(open(manifest, 'rb').read().decode('utf-8'))
        except (OSError, ValueError, UnicodeDecodeError) as e:
            entries = None; r.integrity.append('manifest 읽기 실패: %s' % type(e).__name__)
        if isinstance(entries, list):
            covered = set(); ok = 0
            for e in entries:
                pth = e.get('path', '') if isinstance(e, dict) else ''
                if not pth.startswith(prefix): continue
                rel = pth[len(prefix):]; covered.add(rel); fp = os.path.join(root, *rel.split('/'))
                if not os.path.isfile(fp): r.incomplete.append('manifest 의 파일 없음: %s' % rel)
                elif sha(fp) != e.get('sha256'): r.integrity.append('manifest 해시 불일치: %s' % rel)
                else: ok += 1
            allfiles = []
            for dp, _, fs in os.walk(root):
                for f in fs: allfiles.append(os.path.relpath(os.path.join(dp, f), root).replace(os.sep, '/'))
            mf.update(entries=len(covered), matched=ok, not_in_manifest=sorted(set(allfiles) - covered))
    state = r.load('state.json'); initial = r.load('initial.json'); morning = r.load('morning.json')
    final = r.load('final.json'); error = r.load('error.json')
    samples = sorted(n for n in names if re.match(r'^sample-\d{4}\.json$', n))
    nums = [int(n[7:11]) for n in samples]
    missing_nums = sorted(set(range(1, (max(nums) if nums else 0) + 1)) - set(nums))
    rows = [observe_row('initial.json', initial)] if initial is not None or os.path.exists(os.path.join(root, 'initial.json')) else []
    rows += [observe_row(n, r.load(n)) for n in samples]
    if morning is not None or os.path.exists(os.path.join(root, 'morning.json')):
        rows.append(observe_row('morning.json', morning))
    times = [(x['file'], x.get('server_utc')) for x in rows if x.get('server_utc')]
    order_bad = [a for a, b in zip(times, times[1:]) if iso(b[1]) <= iso(a[1])]
    gaps = []
    for (fa, ta), (fb, tb) in zip(times, times[1:]):
        sec = (iso(tb) - iso(ta)).total_seconds()
        if fa.startswith('sample') and fb.startswith('sample') and sec > SAMPLE_PERIOD_S * 1.5:
            gaps.append({'from': fa, 'to': fb, 'seconds': round(sec)})
    if initial is None: r.incomplete.append('initial.json 없음/읽기 실패')
    # 보고
    reports = {t: report_original(r, t) for t in REPORTS}
    for t, due in REPORTS.items():
        if due is not None and now >= due and not reports[t]['meta'] and error is None:
            r.incomplete.append('보고 %s 회수 기록 없음(예정 %s UTC 지남)' % (t, due.strftime('%H:%M')))
    # 최종 상태 — 우선순위
    deadline = END + FINAL_GRACE
    if isinstance(state, dict) and state.get('end_utc') and iso(state['end_utc']) != END:
        r.integrity.append('state.json end_utc 가 배치 계약(23:00Z)과 다름')
    if error is not None or os.path.exists(os.path.join(root, 'error.json')):
        status = 'STOPPED_WITH_ERROR'
    elif r.integrity or r.corrupt:
        status = 'INTEGRITY_FAILED'
    elif r.incomplete and final is not None:
        status = 'INCOMPLETE_FILES'
    elif final is not None:
        status = final.get('status') if final.get('status') in ('OBSERVATIONS_FINISHED', 'OBSERVATIONS_INCOMPLETE') else 'FINAL_UNRECOGNIZED'
        if status == 'OBSERVATIONS_FINISHED' and (not final.get('report') or not final.get('morning') or morning is None or not reports['20261130-2200']['meta']):
            status = 'FINAL_CONTRADICTS_FILES'
        if final.get('samples') != len(samples) or (isinstance(state, dict) and state.get('samples') != len(samples)):
            r.notes.append('샘플 수: final %s · state %s · 파일 %d' % (final.get('samples'), state.get('samples') if isinstance(state, dict) else None, len(samples)))
    elif now < deadline:
        status = 'IN_PROGRESS'
    else:
        status = 'COMPLETION_UNCONFIRMED'
    if r.incomplete and status in ('IN_PROGRESS', 'COMPLETION_UNCONFIRMED'):
        r.notes.append('미완료 항목 있음(아래 incomplete)')
    observed = {'first_snapshot_utc': times[0][1] if times else None, 'last_snapshot_utc': times[-1][1] if times else None,
                'snapshots': len(times), 'samples': len(samples), 'sample_numbers_missing': missing_nums,
                'order_violations': order_bad, 'gaps_over_450s': gaps,
                'state_last_update_utc': state.get('at') if isinstance(state, dict) else None,
                'continuous': False}
    out = {'job': JOB, 'read_at_utc': now.isoformat(), 'status': status,
           'status_means': MEANS[status], 'not_a_trading_go': True,
           'error': error, 'final': final, 'integrity': r.integrity, 'corrupt': r.corrupt, 'incomplete': r.incomplete,
           'notes': r.notes, 'unknown_files': unknown, 'manifest': mf, 'observed_range': observed,
           'observations': rows, 'reports_original': reports,
           'snapshots_differing': [x['file'] for x in rows if not x.get('read') or x.get('differs_from_pins')],
           'not_collected': ['P0 시계', '계좌 KRW/BTC', '경보 네 갈래 판정', '휴대폰 수신', 'N03 분류 판정'],
           'pid_used_for_status': False}
    return out


MEANS = {
    'STOPPED_WITH_ERROR': 'error.json 있음 — 배치가 중단됐다. final 이 있어도 이 상태가 우선한다',
    'INTEGRITY_FAILED': '해시 불일치·손상 — 회수본을 판정에 쓰지 않는다',
    'INCOMPLETE_FILES': 'final 은 있으나 미완료/누락 파일 있음 — 성공으로 쓰지 않는다',
    'OBSERVATIONS_FINISHED': '배치의 관측 단계가 끝났다는 뜻뿐이다. 거래 시작 GO·N03🟢가 아니다',
    'OBSERVATIONS_INCOMPLETE': '배치가 끝났으나 22:00 보고 또는 07:55 관측이 빠졌다',
    'FINAL_UNRECOGNIZED': 'final.json 상태 값을 모른다',
    'FINAL_CONTRADICTS_FILES': 'final 은 완료라 하나 보고/아침 관측 파일이 없다',
    'IN_PROGRESS': '종료 기한 전 final 없음 — 진행 중(PID 로 생존을 판정하지 않았다)',
    'COMPLETION_UNCONFIRMED': '종료 기한(23:00Z+2분) 뒤 final·error 없음 — 완료 미확인',
}


def to_md(o, label):
    L = ['# 야간 관측 판독 — %s (%s)' % (o['job'], label), '',
         '판독 시각(UTC) %s. 파일만 읽었다. **거래 시작 GO 아님.** 샘플 사이를 연속 감시한 것이 아니다.' % o['read_at_utc'], '',
         '| 항목 | 값 |', '|---|---|',
         '| 상태 | **%s** — %s |' % (o['status'], o['status_means']),
         '| 관측 범위(스냅샷 시각) | %s ~ %s, 스냅샷 %d(샘플 %d) |' % (o['observed_range']['first_snapshot_utc'], o['observed_range']['last_snapshot_utc'], o['observed_range']['snapshots'], o['observed_range']['samples']),
         '| 샘플 번호 누락 / 순서 위반 / 450초 넘는 간격 | %s / %s / %s |' % (o['observed_range']['sample_numbers_missing'] or '없음', o['observed_range']['order_violations'] or '없음', o['observed_range']['gaps_over_450s'] or '없음'),
         '| state 마지막 갱신 | %s |' % o['observed_range']['state_last_update_utc'],
         '| 고정값과 다른·읽기 실패 스냅샷 | %s |' % (o['snapshots_differing'] or '없음'),
         '| error | %s |' % (json.dumps(o['error'], ensure_ascii=False, default=str) if o['error'] is not None else '없음'),
         '| 해시·손상 / 미완료 | %s / %s |' % (o['integrity'] + o['corrupt'] or '없음', o['incomplete'] or '없음'),
         '| 회수 manifest | %s |' % json.dumps(o['manifest'], ensure_ascii=False),
         '| 수집하지 않은 값 | %s |' % ', '.join(o['not_collected']), '',
         '## 현재 관측(배치 스냅샷) — 고정값과 다른 항목만 표시', '',
         '| 파일 | 서버 UTC | health | 사용 상한 / 잔여 | SID203·REAL(db) | 고정값과 다름 |', '|---|---|---|---|---|---|']
    for x in o['observations']:
        if not x.get('read'):
            L.append('| %s | 읽기 실패 | | | | |' % x['file']); continue
        L.append('| %s | %s | %s | %s / %s | %s | %s |' % (x['file'], x['server_utc'], x['health'], x['cap_bound'], x['cap_remaining'],
                                                   json.dumps(x['db'], ensure_ascii=False), ', '.join(x['differs_from_pins']) or '없음'))
    L += ['', '## 보고 원문 판정(원문 그대로, 정정·소급 없음)', '', '| 보고 | 회수 판정 | 원문 머리줄 | 원문 🔴/⚪ 줄 |', '|---|---|---|---|']
    for t, x in o['reports_original'].items():
        L.append('| %s | %s | %s | %s |' % (t, x.get('capture_verdict', '회수 기록 없음'), x.get('original_header', '-'),
                                          ' / '.join(x.get('original_red_or_white_lines', [])) or '-'))
    L += ['', '- `CAPTURED_NOT_ADJUDICATED`는 복사만 했다는 뜻이다. 원문 🔴/⚪의 처리는 최종 S 판단 항목이며 이 판독기가 정하지 않는다.',
          '- 11-30 10:00 원문 🔴(미분류 ERROR 1, CryptoPanicSource null)와 계획 재기동 뒤 22:00 ⚪ 가능성은 그대로 둔다.']
    if o['notes']: L += ['', '참고: ' + ' · '.join(o['notes'])]
    return '\n'.join(L) + '\n'


def main(argv):
    sys.stdout.reconfigure(encoding='utf-8')
    a = list(argv); opt = {}
    for k in ('--out', '--now', '--manifest', '--manifest-prefix', '--label'):
        if k in a:
            i = a.index(k)
            if i + 1 >= len(a): print('USAGE'); return 2
            opt[k] = a[i + 1]; del a[i:i + 2]
    if len(a) != 1 or '--out' not in opt or '--now' not in opt:
        print('USAGE: read_observation.py <폴더> --out <새 폴더> --now <UTC ISO> [--manifest m.json --manifest-prefix p/] [--label 실측|합성]'); return 2
    root, out = a[0], opt['--out']
    if not os.path.isdir(root): print('STOP: 입력 폴더 없음'); return 2
    if os.path.exists(out): print('STOP: 결과 폴더가 이미 있다 — 덮어쓰지 않는다'); return 2
    now = iso(opt['--now'])
    if now.tzinfo is None: print('STOP: --now 에 시간대 필요'); return 2
    o = run(root, now, opt.get('--manifest'), opt.get('--manifest-prefix', JOB + '/'))
    o['label'] = opt.get('--label', '미표시')
    os.mkdir(out)
    open(os.path.join(out, 'summary.json'), 'xb').write((json.dumps(o, ensure_ascii=False, indent=1, default=str) + '\n').encode('utf-8'))
    open(os.path.join(out, 'summary.md'), 'xb').write(to_md(o, o['label']).encode('utf-8'))
    print(o['status'])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
