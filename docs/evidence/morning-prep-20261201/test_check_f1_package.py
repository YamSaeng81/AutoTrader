"""check_f1_package.py 직접 경계 1묶음 — 파일 입력만(SSH·F1·F2·텔레그램·네트워크 0).
사용: python -I test_check_f1_package.py <결과 폴더(새로 만듦, 있으면 멈춤)>
"""
import json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EV = os.path.dirname(HERE)
ADOPT = os.path.join(EV, 'review-claude-followup-20261130', 'f1-record-safe-lf')
CHK = os.path.join(HERE, 'check_f1_package.py')
NAMES = ['F-variables-44ab.sh', 'F1-44ab.sh', 'F2-unchanged.sh', 'pins.json']
LF1 = '/home/manicstr/work-batches/f1-203-44ab-recordsafe-20261130-lf1'


def mk(root, tag):
    d = os.path.join(root, tag); os.mkdir(d)
    for n in NAMES:
        shutil.copyfile(os.path.join(ADOPT, n), os.path.join(d, n))
    return d

def rd(d, n): return open(os.path.join(d, n), 'rb').read()
def wr(d, n, b): open(os.path.join(d, n), 'wb').write(b)

def pins_edit(d, fn):
    p = json.loads(rd(d, 'pins.json').decode('utf-8')); fn(p)
    wr(d, 'pins.json', (json.dumps(p, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))

def stage(d, **over):
    sha = json.loads(rd(os.path.join(EV, 'review-claude-followup-20261130'), 'f1-stage-lf.json').decode('utf-8'))
    sha.update(over); wr(d, 'stage.json', json.dumps(sha).encode('utf-8'))


def cases(root):
    c = []
    def add(tag, expect, need=None, declared=None, prep=None, folder=None):
        d = folder if folder is not None else mk(root, 'c%02d' % len(c))  # Windows 폴더 이름 제약 — 사례 이름은 쓰지 않는다
        if prep: prep(d)
        c.append((tag, d, expect, need, declared))
    add('P1 채택본', 0)
    add('P2 채택본+서버 stage.json', 0, prep=lambda d: stage(d))
    add('P3 채택 경로 선언', 0, declared='~/work-batches/f1-203-44ab-recordsafe-20261130-lf1')
    add('P4 절대 채택 경로 선언', 0, declared=LF1 + '/')
    add('R1 F1 없음', 1, '파일 없음: F1-44ab.sh', prep=lambda d: os.remove(os.path.join(d, 'F1-44ab.sh')))
    add('R2 pins 없음', 1, '파일 없음: pins.json', prep=lambda d: os.remove(os.path.join(d, 'pins.json')))
    add('R3 F2 빈 파일', 1, '빈 파일: F2-unchanged.sh', prep=lambda d: wr(d, 'F2-unchanged.sh', b''))
    add('R4 F1 CRLF', 1, 'CR(CRLF) 있음: F1-44ab.sh', prep=lambda d: wr(d, 'F1-44ab.sh', rd(d, 'F1-44ab.sh').replace(b'\n', b'\r\n')))
    add('R5 f1-record-safe 실패본', 1, '알려진 다른 F1: f1-record-safe(CRLF 실패본)',
        prep=lambda d: [shutil.copyfile(os.path.join(EV, 'review-claude-followup-20261130', 'f1-record-safe', n), os.path.join(d, n)) for n in ('F1-44ab.sh', 'F2-unchanged.sh')])
    add('R6 Claude 초안 F1', 1, '알려진 다른 F1: f1-source-44ab73de',
        prep=lambda d: shutil.copyfile(os.path.join(EV, 'f1-source-44ab73de-20261130', 'F1-44ab.sh'), os.path.join(d, 'F1-44ab.sh')))
    add('R7 옛 d81b F1', 1, '옛 핀 남음',
        prep=lambda d: shutil.copyfile(os.path.join(EV, 'postdeploy-next-20261128', 'F1-d81b.sh'), os.path.join(d, 'F1-44ab.sh')))
    add('R8 F1 1바이트 변조(한도 D("50000")→D("50001"))', 1, 'F1-44ab.sh 에 고정값 없음: D("50000")',
        prep=lambda d: wr(d, 'F1-44ab.sh', rd(d, 'F1-44ab.sh').replace(b'D("50000")', b'D("50001")', 1)))
    add('R9 F1 BOM', 1, 'BOM 있음: F1-44ab.sh', prep=lambda d: wr(d, 'F1-44ab.sh', b'\xef\xbb\xbf' + rd(d, 'F1-44ab.sh')))
    add('R10 F1 절반 잘림', 1, '해시 불일치: F1-44ab.sh', prep=lambda d: wr(d, 'F1-44ab.sh', rd(d, 'F1-44ab.sh')[:5000]))
    add('R11 F-variables 옛 기록 경로', 1, 'F-variables-44ab.sh 에 고정값 없음: M=~/start-sid203-44ab;',
        prep=lambda d: wr(d, 'F-variables-44ab.sh', rd(d, 'F-variables-44ab.sh').replace(b'M=~/start-sid203-44ab;', b'M=~/start-sid203;')))
    add('R12 pins record_dir 변경', 1, "pins.json record_dir = '~/start-sid203'", prep=lambda d: pins_edit(d, lambda p: p.update(record_dir='~/start-sid203')))
    add('R13 pins 재시작 수 없음(0 으로 채우지 않음)', 1, 'pins.json 에 backend_restart_count 없음', prep=lambda d: pins_edit(d, lambda p: p.pop('backend_restart_count')))
    add('R14 pins 재시작 수 문자열 "0"', 1, "pins.json backend_restart_count = '0'", prep=lambda d: pins_edit(d, lambda p: p.update(backend_restart_count='0')))
    add('R15 pins 회원 추가', 1, 'trial_cost_cap.members', prep=lambda d: pins_edit(d, lambda p: p['trial_cost_cap']['members'].append('LIVE:216')))
    add('R16 pins files 해시 다름', 1, 'pins.json files.F1-44ab.sh', prep=lambda d: pins_edit(d, lambda p: p['files'].update({'F1-44ab.sh': '0' * 64})))
    add('R17 pins 실행 승인 true', 1, 'pins.json execution_approved = True', prep=lambda d: pins_edit(d, lambda p: p.update(execution_approved=True)))
    add('R18 pins 깨진 JSON', 1, 'pins.json 파싱 실패', prep=lambda d: wr(d, 'pins.json', rd(d, 'pins.json')[:-40]))
    add('R19 stage.json CRLF 실패 경로', 1, 'stage.json path 가 채택 경로 아님',
        prep=lambda d: stage(d, path='/home/manicstr/work-batches/f1-203-44ab-recordsafe-20261130'))
    add('R20 stage.json 실행됨', 1, 'stage.json bash_syntax/F1_executed', prep=lambda d: stage(d, F1_executed=True))
    add('R21 stage.json 상태 다름', 1, "stage.json status = 'FILES_STAGED'", prep=lambda d: stage(d, status='FILES_STAGED'))
    add('R22 선언 경로 CRLF 실패본', 1, '서버 경로가 채택 경로', declared='~/work-batches/f1-203-44ab-recordsafe-20261130')
    add('R23 선언 경로 f1-record-safe', 1, '서버 경로가 채택 경로', declared='docs/evidence/review-claude-followup-20261130/f1-record-safe')
    add('R24 F2 UTF-8 아님', 1, 'UTF-8 아님: F2-unchanged.sh', prep=lambda d: wr(d, 'F2-unchanged.sh', rd(d, 'F2-unchanged.sh') + b'\xff\n'))
    add('R25 폴더 없음', 1, '패키지 폴더 없음', folder=os.path.join(root, 'no-such-dir'))
    add('R26 F2 마지막 LF 없음', 1, '마지막 LF 없음(잘림 가능): F2-unchanged.sh', prep=lambda d: wr(d, 'F2-unchanged.sh', rd(d, 'F2-unchanged.sh')[:-1]))
    return c


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    out = sys.argv[1]
    os.mkdir(out)   # 있으면 FileExistsError 로 멈춘다(덮어쓰지 않음)
    work = tempfile.mkdtemp(prefix='f1pkg-')
    rows, ok = [], 0
    try:
        for tag, d, expect, need, declared in cases(work):
            cmd = [sys.executable, '-I', CHK, d] + (['--declared-path', declared] if declared else [])
            p = subprocess.run(cmd, capture_output=True)
            try:
                res = json.loads(p.stdout.decode('utf-8'))
            except ValueError:
                res = {'verdict': 'UNPARSEABLE', 'reasons': [p.stderr.decode('utf-8', 'replace')[-300:]]}
            passed = p.returncode == expect and (need is None or any(need in r for r in res.get('reasons', [])))
            if expect == 0:
                passed = passed and res.get('verdict') == 'MATCHES_ADOPTED_PACKAGE' and not res.get('reasons')
            ok += passed
            rows.append({'case': tag, 'rc': p.returncode, 'expect_rc': expect, 'need': need, 'verdict': res.get('verdict'),
                         'reasons': res.get('reasons'), 'stderr': p.stderr.decode('utf-8', 'replace')[-300:], 'pass': passed})
            print(('PASS ' if passed else 'FAIL ') + tag)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    summary = {'total': len(rows), 'passed': ok, 'ssh_calls': 0, 'network': 0, 'cases': rows}
    open(os.path.join(out, 'result.json'), 'wb').write((json.dumps(summary, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
    print('%d/%d' % (ok, len(rows)))
    return 0 if ok == len(rows) else 1


if __name__ == '__main__':
    sys.exit(main())
