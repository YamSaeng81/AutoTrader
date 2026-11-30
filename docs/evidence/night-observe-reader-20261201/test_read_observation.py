"""read_observation.py 직접 경계 1묶음 — 합성 사본만(실측 회수본은 복사해 읽기만). 네트워크·SSH 0.
사용: python -I test_read_observation.py <결과 폴더(새로 만듦)>
"""
import copy, hashlib, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.path.join(os.path.dirname(HERE), 'dec-readiness-20261130', 'server-records')
REAL = os.path.join(REC, 'dec-observe-20261130-r1')
MAN = os.path.join(REC, 'manifest.json')
TOOL = os.path.join(HERE, 'read_observation.py')
BEFORE_NOW = '2026-11-30T20:00:00+00:00'
AFTER_NOW = '2026-11-30T23:30:00+00:00'


def tree_hash(d):
    h = hashlib.sha256()
    for dp, dn, fs in sorted(os.walk(d)):
        dn.sort()
        for f in sorted(fs):
            p = os.path.join(dp, f); h.update(os.path.relpath(p, d).encode()); h.update(open(p, 'rb').read())
    return h.hexdigest()


def snap(base, t, **over):
    v = copy.deepcopy(base); v['interval_server_utc'] = [t, t]
    for k, x in over.items():
        v[k] = x
    return v


def wj(d, n, v):
    open(os.path.join(d, n), 'w', encoding='utf-8', newline='\n').write(json.dumps(v))


def complete(root, tag, samples=('0001', '0002', '0003'), final=True, morning=True, report=True, start_min=0):
    """실측 회수본 복사 + 합성 샘플/보고/아침/final. 합성 값은 실측이 아니다."""
    d = os.path.join(root, tag); shutil.copytree(REAL, d)
    base = json.load(open(os.path.join(REAL, 'initial.json'), encoding='utf-8'))
    for i, s in enumerate(samples):
        wj(d, 'sample-%s.json' % s, snap(base, '2026-11-30T07:%02d:40+00:00' % (43 + 5 * i + start_min)))
    if report:
        rd = os.path.join(d, 'report-20261130-2200'); os.mkdir(rd); meta = {}
        body = {'20261130-2200.txt': '[정기 점검] ⚪ 판정 불가 1건\n⚪ 합성 원문 줄\n', '20261130-2200.txt.msg': 'm\n', '20261130-2200.txt.raw': 'r\n', 'last_send': '2026-11-30 22:00:03 KST 보고 전송 성공 · ⚪\n'}
        for n, b in body.items():
            bb = b.encode('utf-8'); open(os.path.join(rd, n), 'wb').write(bb)
            meta[n] = {'sha256': hashlib.sha256(bb).hexdigest(), 'bytes': len(bb)}
        wj(d, 'report-20261130-2200.json', {'files': meta, 'at': '2026-11-30T13:14:10+00:00', 'verdict': 'CAPTURED_NOT_ADJUDICATED', 'regenerated': False, 'resent': False})
    if morning:
        wj(d, 'morning.json', snap(base, '2026-11-30T22:55:05+00:00'))
    st = json.load(open(os.path.join(d, 'state.json'), encoding='utf-8')); st.update(samples=len(samples), report_captured=report, morning=morning, at='2026-11-30T22:55:06+00:00')
    wj(d, 'state.json', st)
    if final:
        wj(d, 'final.json', {'status': 'OBSERVATIONS_FINISHED' if (report and morning) else 'OBSERVATIONS_INCOMPLETE', 'report': report, 'morning': morning,
                             'samples': len(samples), 'at': '2026-11-30T22:55:06+00:00', 'trading_actions': 0, 'report_verdict': 'REQUIRES_REVIEW'})
    return d


def cases(root):
    c = []
    def add(tag, d, now, expect, checks=(), manifest=False):
        c.append((tag, d, now, expect, checks, manifest))
    # 실측 회수본(16:40 KST 회수, 샘플 0) — 읽기만
    real = os.path.join(root, 'real'); shutil.copytree(REAL, real)
    add('O1 실측 회수본·기한 전', real, BEFORE_NOW, 'IN_PROGRESS', [('manifest', lambda o: o['manifest']['matched'] == 10 and not o['integrity'])], manifest=True)
    add('O2 실측 회수본·기한 뒤', os.path.join(root, 'real'), AFTER_NOW, 'COMPLETION_UNCONFIRMED', [('22시 보고 미회수 표시', lambda o: any('20261130-2200' in x for x in o['incomplete']))])
    d = complete(root, 's3')
    add('O3 합성 완료', d, AFTER_NOW, 'OBSERVATIONS_FINISHED', [
        ('GO 아님', lambda o: o['not_a_trading_go'] is True and 'GO' in o['status_means']),
        ('원문 10시 🔴 유지', lambda o: o['reports_original']['20261130-1000']['original_header'].startswith('[정기 점검] 🔴')),
        ('원문 22시 ⚪ 유지', lambda o: o['reports_original']['20261130-2200']['original_header'].startswith('[정기 점검] ⚪')),
        ('연속 감시 아님', lambda o: o['observed_range']['continuous'] is False),
        ('PID 미사용', lambda o: o['pid_used_for_status'] is False),
        ('스냅샷 5개', lambda o: o['observed_range']['snapshots'] == 5),
        ('다른 스냅샷 없음', lambda o: o['snapshots_differing'] == [])])
    d = complete(root, 's4'); wj(d, 'error.json', {'status': 'OBSERVATION_STOPPED', 'category': 'RuntimeError', 'reason': 'SPEND_CHANGED', 'at': 'x', 'trading_actions': 0, 'automatic_retry': False})
    add('O4 error 와 final 공존 → error 우선', d, AFTER_NOW, 'STOPPED_WITH_ERROR')
    d = complete(root, 's5', final=False, morning=False); wj(d, 'error.json', {'status': 'OBSERVATION_STOPPED', 'category': 'RuntimeError', 'reason': 'REPORT_UNAVAILABLE'})
    add('O5 error 만(기한 전)', d, BEFORE_NOW, 'STOPPED_WITH_ERROR')
    d = complete(root, 's6'); open(os.path.join(d, 'morning.json.uncommitted'), 'w').write('{')
    add('O6 .uncommitted + final → 미완료 우선', d, AFTER_NOW, 'INCOMPLETE_FILES')
    d = complete(root, 's7')
    add('O7 manifest 해시 불일치(initial 변조)', d, AFTER_NOW, 'INTEGRITY_FAILED', [('불일치 사유', lambda o: any('initial.json' in x for x in o['integrity']))], manifest=True)
    open(os.path.join(d, 'initial.json'), 'a').write(' ')
    d = complete(root, 's8'); open(os.path.join(d, 'report-20261130-2200', 'last_send'), 'a').write('x')
    add('O8 22시 보고 파일 변조', d, AFTER_NOW, 'INTEGRITY_FAILED')
    d = complete(root, 's9'); open(os.path.join(d, 'source.sha256'), 'w').write('0' * 64 + '\n')
    add('O9 출처 해시 다름', d, AFTER_NOW, 'INTEGRITY_FAILED')
    d = complete(root, 's10'); open(os.path.join(d, 'sample-0002.json'), 'w').write('{"interval')
    add('O10 샘플 손상', d, AFTER_NOW, 'INTEGRITY_FAILED', [('손상 사유', lambda o: any('sample-0002' in x for x in o['corrupt']))])
    d = complete(root, 's11', samples=('0001', '0003', '0004'))
    for n, t in (('0003', '2026-11-30T07:58:40+00:00'), ('0004', '2026-11-30T08:03:40+00:00')):
        v = json.load(open(os.path.join(d, 'sample-%s.json' % n), encoding='utf-8')); v['interval_server_utc'] = [t, t]; wj(d, 'sample-%s.json' % n, v)
    add('O11 샘플 번호 누락·간격', d, AFTER_NOW, 'OBSERVATIONS_FINISHED', [('누락 2', lambda o: o['observed_range']['sample_numbers_missing'] == [2]),
                                                                       ('간격 1건(0001→0003, 900초)', lambda o: o['observed_range']['gaps_over_450s'] == [{'from': 'sample-0001.json', 'to': 'sample-0003.json', 'seconds': 900}])])
    d = complete(root, 's12', final=True, morning=False)
    add('O12 final INCOMPLETE', d, AFTER_NOW, 'OBSERVATIONS_INCOMPLETE')
    d = complete(root, 's13', final=False)
    add('O13 final 없음·기한 전 → 진행 중', d, BEFORE_NOW, 'IN_PROGRESS')
    d = complete(root, 's14', final=False)
    add('O14 final 없음·기한 뒤 → 완료 미확인', d, AFTER_NOW, 'COMPLETION_UNCONFIRMED')
    d = complete(root, 's15'); base = json.load(open(os.path.join(REAL, 'initial.json'), encoding='utf-8'))
    bad = snap(base, '2026-11-30T07:59:40+00:00'); bad['health'] = {'status': 'DOWN'}; bad['backend'] = dict(bad['backend'], restarts=1)
    bad['db'] = dict(bad['db'], sid203_status='RUNNING'); wj(d, 'sample-0004.json', bad)
    st = json.load(open(os.path.join(d, 'state.json'), encoding='utf-8')); st['samples'] = 4; wj(d, 'state.json', st)
    f = json.load(open(os.path.join(d, 'final.json'), encoding='utf-8')); f['samples'] = 4; wj(d, 'final.json', f)
    add('O15 관측 이상은 숨기지 않음', d, AFTER_NOW, 'OBSERVATIONS_FINISHED', [('다름 표시', lambda o: any('health DOWN' in ' '.join(x.get('differs_from_pins', [])) and 'backend 재시작 수' in x['differs_from_pins'] for x in o['observations'])),
                                                                          ('상단 집계', lambda o: o['snapshots_differing'] == ['sample-0004.json'])])
    d = complete(root, 's16', report=False, final=False)
    wj(d, 'final.json', {'status': 'OBSERVATIONS_FINISHED', 'report': True, 'morning': True, 'samples': 3})
    add('O16 final 완료인데 22시 보고 없음', d, AFTER_NOW, 'INCOMPLETE_FILES')
    d = complete(root, 's17', samples=('0001', '0002'))
    s1 = json.load(open(os.path.join(d, 'sample-0001.json'), encoding='utf-8')); s2 = json.load(open(os.path.join(d, 'sample-0002.json'), encoding='utf-8'))
    wj(d, 'sample-0001.json', s2); wj(d, 'sample-0002.json', s1)
    add('O17 샘플 시각 역순 표시', d, AFTER_NOW, 'OBSERVATIONS_FINISHED', [('순서 위반', lambda o: len(o['observed_range']['order_violations']) >= 1)])
    return c


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    out = sys.argv[1]; os.mkdir(out)
    real_before = tree_hash(REAL)
    work = tempfile.mkdtemp(prefix='obsread-'); rows = []; ok = 0
    try:
        for i, (tag, d, now, expect, checks, manifest) in enumerate(cases(work)):
            before = tree_hash(d); res_dir = os.path.join(work, 'out-%02d' % i)
            cmd = [sys.executable, '-I', TOOL, d, '--out', res_dir, '--now', now, '--label', '합성' if 'real' not in d else '실측 회수본 사본']
            if manifest: cmd += ['--manifest', MAN, '--manifest-prefix', 'dec-observe-20261130-r1/']
            p = subprocess.run(cmd, capture_output=True)
            o = json.load(open(os.path.join(res_dir, 'summary.json'), encoding='utf-8')) if os.path.isfile(os.path.join(res_dir, 'summary.json')) else {}
            got = o.get('status'); detail = []
            passed = p.returncode == 0 and got == expect and tree_hash(d) == before and os.path.isfile(os.path.join(res_dir, 'summary.md'))
            for name, fn in checks:
                try: r = bool(fn(o))
                except Exception as e: r = False; name += ' 예외 %s' % type(e).__name__
                detail.append([name, r]); passed = passed and r
            ok += passed
            rows.append({'case': tag, 'expect': expect, 'got': got, 'rc': p.returncode, 'checks': detail, 'input_unchanged': tree_hash(d) == before,
                         'stderr': p.stderr.decode('utf-8', 'replace')[-400:], 'pass': passed})
            print(('PASS ' if passed else 'FAIL ') + tag + ' → ' + str(got))
        # 결과 폴더가 이미 있으면 멈춤(덮어쓰지 않음)
        ex = os.path.join(work, 'exists'); os.mkdir(ex); open(os.path.join(ex, 'keep'), 'w').write('k')
        p = subprocess.run([sys.executable, '-I', TOOL, os.path.join(work, 'real'), '--out', ex, '--now', AFTER_NOW], capture_output=True)
        r = p.returncode == 2 and os.listdir(ex) == ['keep']; ok += r
        rows.append({'case': 'O18 결과 폴더 있음 → 멈춤', 'rc': p.returncode, 'pass': r}); print(('PASS ' if r else 'FAIL ') + 'O18 결과 폴더 있음')
        p = subprocess.run([sys.executable, '-I', TOOL, os.path.join(work, 'nope'), '--out', os.path.join(work, 'o19'), '--now', AFTER_NOW], capture_output=True)
        r = p.returncode == 2 and not os.path.exists(os.path.join(work, 'o19')); ok += r
        rows.append({'case': 'O19 입력 폴더 없음', 'rc': p.returncode, 'pass': r}); print(('PASS ' if r else 'FAIL ') + 'O19 입력 폴더 없음')
        # 실측 회수본 원본 불변
        r = tree_hash(REAL) == real_before; ok += r
        rows.append({'case': 'O20 저장소의 실측 회수본 불변', 'pass': r}); print(('PASS ' if r else 'FAIL ') + 'O20 원본 불변')
        # O3 요약 예시 보존(합성)
        shutil.copytree(os.path.join(work, 'out-02'), os.path.join(out, 'example-O3-synthetic'))
        shutil.copytree(os.path.join(work, 'out-00'), os.path.join(out, 'example-O1-real-copy'))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    open(os.path.join(out, 'result.json'), 'wb').write((json.dumps({'total': len(rows), 'passed': ok, 'network': 0, 'ssh': 0, 'cases': rows}, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
    print('%d/%d' % (ok, len(rows)))
    return 0 if ok == len(rows) else 1


if __name__ == '__main__':
    sys.exit(main())
