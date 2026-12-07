"""12칸 수집 → 집계(v3)·운영 읽기 실행기(read12) 연결 시험. 외부 호출 없음.
python -I -B -X utf8 test_scan12_integration.py
- 집계: v3 를 cause-r9 실행 틀(cause_summary)과 같은 방식으로 불러 build_timeline 을 돈다. 12칸 행은 실제 scan12.scan12_collect 로 만든다.
- 실행기: read12.py 를 별도 `python -I` 프로세스로 실제 실행한다. SSH 는 그 프로세스 안에서 subprocess.run 대역으로 막는다.
"""
import copy, hashlib, importlib.util, json, os, pathlib, shutil, socket, subprocess, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
E = HERE.parent
PY = [sys.executable, '-I', '-B', '-X', 'utf8']
_real_run = subprocess.run   # 실행기 시험의 자식 python 실행에만 쓴다(자식 안의 SSH 는 대역)


def load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


sg = load('segments_v3', HERE / 'segments_checked_v3.py')
s12 = load('scan12', E / 'claude-eval-ledger-column-20261207' / 'scan12.py')
REAL = E / 'review-r7-followup-20261204' / 'scan-read11-result.json'
REAL_SHA = 'd09eff018d9b155099e76c51111092b419ab545b6ab3341e1793b48b1bd1ee7e'
P11 = '373fc882c8bcee504a5c8e34105b811eb9acec0d1380c41bc8db40e54b817e3e'
P12 = 'fe7549447c6d6ee31451b62c7f64f066a8086ce97f7080795e520a556d88b94a'
S709, S14C, S11 = '709cfd4d4e0401deca62a7560057cf828eecdab3', '14c8d600b062aac5471a4932e2b7951a9dd33894', 'bf2514f5a6cf79196c5ad65de667baf5ebd27497'
U, C, L = sg.UNCOLLECTED, sg.UNCONFIRMED, sg.LEDGER
RULE = {'ttl_seconds': 90, 'renew_min_spacing_seconds': 30, 'basis': 'test'}
DAY = ['2026-12-04T00:00:00+09:00', '2026-12-05T00:00:00+09:00']
PFX = '%s INFO c.c.a.s.DynamicTradingService - [Dynamic] SCANNING 완료: 진입 조건 없음 (id=94, 감시 %s개) — '


def real():
    raw = REAL.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == REAL_SHA
    return json.loads(raw)


def body(m, ledger='0'):
    v = ' '.join('%s=%s' % (k, m.get(k, 0)) for k in sg.SCAN11_FIELDS)
    return v if ledger is None else v + ' %s=%s' % (L, ledger)


def doc12(edit=None, shift_hours=0, product=S709):
    """실제 11칸 원천의 시각·감시·값으로 12칸 로그 줄을 만들고 scan12_collect 로 수집한 원천. edit(i, metrics) → (감시, 본문)."""
    d = real()
    rows = d['dyn94_scans']
    lines = []
    for i, r in enumerate(rows):
        at = r['at']
        if shift_hours:
            at = sg.datetime.fromtimestamp(sg.ts(at) + shift_hours * 3600, sg.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        w, b = (edit(i, dict(r['metrics']), r['watched']) if edit else None) or (r['watched'], body(r['metrics']))
        lines.append(PFX % (at, w) + b)
    out = s12.scan12_collect(lines, 94)
    d['dyn94_scans'], d['scan_collection'] = out['dyn94_scans'], out['scan_collection']
    d['scan_parser_sha256'] = P12
    d['product_sha'] = product
    if shift_hours:
        for k in ('first', 'last', 'since'):
            d['log_window'][k] = sg.datetime.fromtimestamp(sg.ts(d['log_window'][k]) + shift_hours * 3600, sg.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        d['backend'] = dict(d['backend'], started=d['log_window']['since'])
        d['at'] = sg.datetime.fromtimestamp(sg.ts(d['at']) + shift_hours * 3600, sg.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
    return d


def run(*docs, items=None):
    with tempfile.TemporaryDirectory() as t:
        base, srcs = pathlib.Path(t), []
        for i, doc in enumerate(docs):
            raw = json.dumps(doc, ensure_ascii=False).encode('utf-8')
            (base / ('s%d.json' % i)).write_bytes(raw)
            twelve = 'product_sha' in doc
            item = {'path': 's%d.json' % i, 'sha256': hashlib.sha256(raw).hexdigest(), 'clock': 'server',
                    'shape': 'scan_read12' if twelve else 'scan_read11', 'scan_parser_sha256': P12 if twelve else P11}
            if twelve:
                item['product_sha'] = doc['product_sha']
            item.update((items or {}).get(i, {}))
            srcs.append(item)
        return sg.build_timeline({'target': 'DYNAMIC:94', 'window': DAY, 'renew_rule': RULE, 'sources': srcs}, base)


def cont(res, i=0):
    return res['scan']['ranges']['containers'][i]


class A_Aggregate12(unittest.TestCase):
    def test_normal_12_ledger_separate_from_hold(self):
        moved = []

        def ed(i, m, w):   # HOLD 가 있는 처음 두 회차에서 HOLD 1건씩을 평가원장차단으로 옮긴다(감시 수 그대로)
            if len(moved) < 2 and m['HOLD'] > 0:
                moved.append(i)
                m['HOLD'] -= 1
                return w, body(m, '1')
        res = run(doc12(ed))
        c = cont(res)['in_log_windows']
        self.assertEqual(len(moved), 2)
        self.assertEqual(c['scans'], 33)
        self.assertEqual(c['metric_sums'][L], 2)
        self.assertEqual(c['metric_sums']['HOLD'], 6)   # 실제 8 − 2: 원장 차단은 HOLD 로 세지 않는다
        self.assertEqual(cont(res)['coin_events_without_field']['sum'], 0)   # 감시 − 12칸 합
        self.assertIn('DB 오류 건수도 아니다', res['scan']['ranges']['ledger_blocked_meaning'])
        self.assertNotIn('BUY', c['metric_sums'])
        self.assertNotIn('scan_defects', c)

    def test_14c_same_contract_as_709(self):
        a = cont(run(doc12(product=S709)))['in_log_windows']
        b = cont(run(doc12(product=S14C)))['in_log_windows']
        self.assertEqual(a, b)
        self.assertEqual(a['metric_sums'][L], 0)

    def test_end_column_missing_not_zero(self):
        res = run(doc12(lambda i, m, w: (w, body(m, None)) if i == 0 else None))
        c = cont(res)['in_log_windows']
        self.assertTrue(isinstance(c['metric_sums'][L], str) and c['metric_sums'][L].startswith(C + '(부분합 0'), c['metric_sums'][L])
        self.assertTrue(any('평가원장차단 TRUNCATED' in x for x in c['scan_defects']))
        self.assertEqual(cont(res)['coin_events_without_field']['rows_unknown'], 1)

    def test_12_sum_exceeds_watched(self):
        res = run(doc12(lambda i, m, w: (w, body(m, '5')) if i == 0 else None))
        c = cont(res)['in_log_windows']
        self.assertTrue(any('COUNTS_EXCEED_WATCHED' in x for x in c['scan_defects']))
        self.assertIsInstance(c['metric_sums'][L], str)
        self.assertIsInstance(c['metric_sums']['HOLD'], str)   # 행 전체 미확정

    def test_mixed_11_12_ledger_uncollected_for_11(self):
        res = run(real(), doc12(lambda i, m, w: (w - 0, body(dict(m, HOLD=m['HOLD'] - 1), '1')) if i == 0 and m['HOLD'] else None, shift_hours=2))
        day = res['scan']['ranges']['day']['scans']['metric_sums']
        self.assertTrue(day[L].startswith(U + '(11칸 이하 원천 33회차, 12칸 부분합 1'), day[L])
        self.assertEqual(len(res['scan']['ranges']['containers']), 2)
        self.assertEqual(cont(res, 1)['in_log_windows']['metric_sums'][L], 1)
        self.assertNotIn(L, cont(res, 0)['in_log_windows']['metric_sums'])   # 11칸 컨테이너에 0 을 채우지 않는다

    def test_untrusted_product_sha(self):
        for bad in ('709cfd4d', S709.upper(), 'f' * 40, None):
            d = doc12()
            d['product_sha'] = bad
            res = run(d, items={0: {'product_sha': bad}})
            c = cont(res)
            self.assertTrue(c['in_log_windows'].startswith(U), (bad, c['in_log_windows']))
            self.assertTrue(any(x in c['in_log_windows'] for x in ('PRODUCT_SHA_UNTRUSTED', 'PRODUCT_SHA_INVALID')), bad)
            self.assertTrue(str(res['scan']['scans']).startswith(U))

    def test_pin_and_parser_hash_tamper(self):
        cases = [({}, {'product_sha': S14C}, 'PRODUCT_SHA_PIN_MISMATCH'),
                 ({}, {'scan_parser_sha256': P11}, 'PARSER_SHA256_NOT_CONTRACT'),
                 ({'scan_parser_sha256': '0' * 64}, {}, 'PARSER_SHA256_UNVERIFIED'),
                 ({'product_sha': S11}, {'product_sha': S11}, 'PARSER_SHA256_NOT_CONTRACT')]   # 11칸 제품 SHA 에 12칸 파서
        for dpatch, ipatch, want in cases:
            d = doc12()
            d.update(dpatch)
            c = cont(run(d, items={0: ipatch}))
            self.assertIn(want, c['in_log_windows'], (dpatch, ipatch))

    def test_wrong_parser_version_under_12_sha(self):
        d = doc12()
        d['scan_collection']['parser'] = 'scan11/1'
        self.assertIn('PARSER_VERSION:scan11/1', cont(run(d))['in_log_windows'])
        d = doc12()
        d['scan_collection']['fields'] = d['scan_collection']['fields'][:11]
        self.assertIn('FIELDS_NOT_ORIGINAL_12', cont(run(d))['in_log_windows'])

    def test_row_defects_propagate_strict(self):
        d = doc12()
        r = d['dyn94_scans'][0]
        r['metrics'][L] = 0
        r['metric_defects'] = {L: 'DUPLICATE'}   # 값과 결함 동시 → 행 전체 결측(classify 는 이를 막지 않는다)
        c = cont(run(d))['in_log_windows']
        self.assertTrue(any('VALUE_AND_DEFECT:' + L in x for x in c['scan_defects']))
        d = doc12()
        d['dyn94_scans'][0]['metrics'].pop(L)   # 행에서 칸이 사라졌는데 COMPLETE → 상태 충돌
        self.assertTrue(any('LINE_STATUS_CONFLICT' in x for x in cont(run(d))['in_log_windows']['scan_defects']))
        d = doc12()
        d['scan_collection']['counts']['COMPLETE'] += 1
        self.assertIn('COUNTS_MISMATCH', cont(run(d))['in_log_windows'])

    def test_time_unknown_and_window_gap(self):
        d = doc12()
        d['dyn94_scans'][0]['at'] = 'garbage'
        c = cont(run(d))['in_log_windows']
        self.assertTrue(c['metric_sums'][L].startswith(C), c['metric_sums'][L])
        self.assertTrue(str(c['scans']).startswith(C))
        a, b = doc12(), doc12(shift_hours=1)
        b['backend'] = dict(b['backend'], started=a['backend']['started'])   # 같은 컨테이너, 창 사이 공백
        x = cont(run(a, b))['in_log_windows']
        self.assertTrue(str(x['scans']).startswith(C + '(로그 회차 부분'), x['scans'])
        self.assertTrue(x['metric_sums'][L].startswith(C + '(부분합 0, 로그 창 사이 공백'), x['metric_sums'][L])
        self.assertIn('log_gaps_kst', x)


class B_HistoryUnchanged(unittest.TestCase):
    def test_v2_v3_identical_on_history_and_real11(self):
        src = E / 'claude-ops-next-20261204' / 'cause-r9'
        v2 = E / 'watched-defect-review-20261204' / 'segments_checked_v2.py'
        with tempfile.TemporaryDirectory() as t:
            outs = {}
            for label, f in (('v2', v2), ('v3', HERE / 'segments_checked_v3.py')):
                d = pathlib.Path(t) / label
                shutil.copytree(src, d)
                shutil.copyfile(f, d / 'segments.py')
                for n in ('sources-20261201.json', 'sources-20261202.json', 'sources-20261203.json', 'sources-20261203-r5.json', 'sources-20261204.json'):
                    o = pathlib.Path(t) / (label + n)
                    p = _real_run(PY + [str(d / 'cause_summary.py'), str(src / n), str(o)], capture_output=True, timeout=120)
                    self.assertEqual(p.returncode, 0, p.stderr[-400:])
                    outs.setdefault(n, []).append({x.name: x.read_bytes() for x in o.iterdir() if x.is_file()})
            for n, (a, b) in outs.items():
                self.assertEqual(a, b, n)
        self.assertEqual(len(outs), 5)


def child(args, root=None, standin=False):
    """read12 를 별도 python -I 로 실제 실행. standin: 자식 안에서 subprocess.run/Popen·socket 을 대역으로 막고 SSH argv 만 기록."""
    path = str((root or E) / 'claude-scan12-integration-20261207' / 'read12.py')
    if not standin:
        return _real_run(PY + [path] + args, capture_output=True, timeout=60)
    code = ("import json,runpy,socket,subprocess,sys\n"
            "def stand(*a,**k):\n print('SSH_STANDIN_ARGV='+json.dumps(a[0] if a else k.get('args'),ensure_ascii=False));raise SystemExit('SSH_STANDIN_BLOCKED')\n"
            "subprocess.run=subprocess.Popen=subprocess.check_output=stand\n"
            "socket.create_connection=socket.socket=lambda *a,**k:(_ for _ in ()).throw(SystemExit('SOCKET_BLOCKED'))\n"
            "sys.argv=[sys.argv[1]]+sys.argv[2:];runpy.run_path(sys.argv[0],run_name='__main__')\n")
    return _real_run(PY + ['-c', code, path] + args, capture_output=True, timeout=60)


class C_Runner(unittest.TestCase):
    def test_check_only_selects_by_full_sha(self):
        for sha, ver, pin in ((S709, 'scan12/1', P12), (S14C, 'scan12/1', P12), (S11, 'scan11/1', P11)):
            p = child(['--product-sha', sha, '--check-only'])
            self.assertEqual(p.returncode, 0, p.stderr)
            o = json.loads(p.stdout)
            self.assertEqual((o['product_sha'], o['parser'], o['scan_parser_sha256'], o['ssh_called']), (sha, ver, pin, False))
            self.assertEqual(o['read12_sha256'], hashlib.sha256((HERE / 'read12.py').read_bytes()).hexdigest())

    def test_rejects_prefix_upper_unknown_and_missing_arg(self):
        for bad in ('709cfd4d', '14c8d600b062', S709.upper(), 'a' * 40, S709 + '0'):
            p = child(['--product-sha', bad, '--check-only'])
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(b'PRODUCT_SHA_UNTRUSTED', p.stderr, bad)
        p = child(['--check-only'])
        self.assertEqual(p.returncode, 2)

    def test_tampered_parser_or_entry_rejected_before_ssh(self):
        for rel, want in (('claude-eval-ledger-column-20261207/scan12.py', b'PARSER_SHA256_MISMATCH'),
                          ('ui-adopt-rollout-20261202/control.py', b'CONTROL_SHA256_MISMATCH'),
                          ('claude-r7-followup-20261204/scan-read11/read11.py', b'READ11_SHA256_MISMATCH')):
            with tempfile.TemporaryDirectory() as t:
                root = pathlib.Path(t)
                for f in ('claude-scan12-integration-20261207/read12.py', 'claude-eval-ledger-column-20261207/scan12.py',
                          'claude-r7-followup-20261204/scan-read11/scan11.py', 'claude-r7-followup-20261204/scan-read11/read11.py',
                          'ui-adopt-rollout-20261202/control.py'):
                    (root / f).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(E / f, root / f)
                with open(root / rel, 'ab') as fh:
                    fh.write(b'\n# tamper\n')
                p = child(['--product-sha', S709], root=root, standin=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(want, p.stderr)
                self.assertNotIn(b'SSH_STANDIN_ARGV', p.stdout)

    def test_ssh_reached_only_through_standin(self):
        p = child(['--product-sha', S14C], standin=True)
        self.assertIn(b'SSH_STANDIN_BLOCKED', p.stderr)
        argv = json.loads(p.stdout.decode('utf-8').split('SSH_STANDIN_ARGV=', 1)[1].splitlines()[0])
        self.assertIn('cat-prod', argv)
        self.assertNotIn(b'Traceback', p.stderr)
        self.assertEqual(list(HERE.glob('scan-read12-*.json')), [])   # 대역이 막아 결과 파일도 없다

    def test_remote_code_uses_pinned_parser_and_head(self):
        r = load('read12', HERE / 'read12.py')
        for sha, fn in ((S709, 'scan12_collect'), (S11, 'scan11_collect')):
            ver, parser, code = r.build(sha)
            self.assertTrue(code.startswith(parser))
            self.assertIn('\nEXPECTED_HEAD=%r\nCOLLECT=%s\n' % (sha, fn), code)
        ns = {}
        exec(compile(r.build(S709)[1], 'p', 'exec'), ns)   # 원격과 같은 파서 원문으로 12칸 줄을 실제 수집
        out = ns['scan12_collect']([PFX % ('2026-12-07T00:00:00Z', 5) + body({'HOLD': 3}, '2')], 94)
        self.assertEqual(out['dyn94_scans'][0]['metrics'][L], 2)
        self.assertEqual(out['scan_collection']['parser'], 'scan12/1')


if __name__ == '__main__':
    socket.create_connection = lambda *a, **k: (_ for _ in ()).throw(AssertionError('EXTERNAL_CALL_ATTEMPTED'))
    unittest.main(verbosity=2)
