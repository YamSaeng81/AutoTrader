"""12-01 F1 준비본 로컬 파일 검사기 — 채택 패키지 f1-record-safe-lf 와 같은지 본다.

이 검사기는 F1 통과·시작 승인 표지를 만들지 않는다. 파일을 쓰지 않고, 네트워크·SSH·git·서버를 부르지 않는다.
판정은 표준출력 JSON 한 개와 종료값(0=채택본과 일치, 1=거절, 2=사용법 오류)뿐이다.

사용: python -I check_f1_package.py <패키지 폴더> [--declared-path <서버 경로 문자열>]
  - 패키지 폴더: 회수했거나 준비한 로컬 사본(F-variables-44ab.sh·F1-44ab.sh·F2-unchanged.sh·pins.json, 서버 사본이면 stage.json 도).
  - --declared-path: 실행하려는 서버 폴더 문자열(실제로 열지 않는다). 채택 경로가 아니면 거절한다.
"""
import hashlib, json, os, sys

ADOPTED_DIR_NAME = 'f1-203-44ab-recordsafe-20261130-lf1'
ADOPTED_PATHS = {'~/work-batches/' + ADOPTED_DIR_NAME, '/home/manicstr/work-batches/' + ADOPTED_DIR_NAME}

# 채택 패키지 f1-record-safe-lf (review-claude-followup-20261130, SHA256SUMS-pre-regression 64~67행)
EXPECT_SHA = {
    'F-variables-44ab.sh': 'c30df7ab7a4b67d193cd6b9da12f2c164c80ca1e317f595746cd9841663a872b',
    'F1-44ab.sh': '6c71e2a77591f1740f18389683f9599d0a141c7bdd581dc75e95f275d82f129c',
    'F2-unchanged.sh': '6df86890ce9b438b90e578619c3d69c4dac9d1cea97e57d79d46a7c3a23b2ad2',
    'pins.json': '15fbf975813657ebcad612a3f597dbede0f4a424f882df5fc1d7936e780183b7',
}
# 이미 알려진, 쓰면 안 되는 F1 본문(이름만 같은 다른 판)
KNOWN_BAD_F1 = {
    '629e83ff7e7f6490fda73254be79f08cbc9c0b3f8c556e3602d400ff34005b66': 'f1-record-safe(CRLF 실패본)',
    '86727b5adaad0ac647a34fe675c4b8175bdfef51bae5c36a4d79e5f252f4b34a': 'f1-source-44ab73de-20261130(Claude 초안, 기록 4줄 미보완)',
    '57679ff73ea47df33221389dc0750173a4caab6ed64a48199d0809dd930c6423': 'postdeploy-next-20261128 F1-d81b(옛 운영 핀)',
}
KNOWN_BAD_F2 = {'8d4b95fcddd7628498c0ab2602ec344db003633fd09cbf0789d520c09898be33': 'f1-record-safe F2(CRLF)'}

PIN_EXPECT = {
    'source_sha': '44ab73de7b6458dfcb7a0e50816f31e020286074',
    'backend_product': '12af16c0ed2542515e6d2fa4404edebe4656aae4',
    'backend_image': 'sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d',
    'backend_started_at': '2026-11-30T07:36:42.351407794Z',
    'backend_restart_count': 0,
    'frontend_image': 'sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752',
    'flyway_max_success': 96,
    'flyway_failed': 0,
    'deploy_record': '~/work-batches/readapi-deploy-20261130-r1/final.json',
    'deploy_record_sha256': '363b708aa42ec55608c1ea7d5a8040e0e006d37fc79733bd1dc2406f8b086270',
    'record_dir': '~/start-sid203-44ab',
    'F2_unchanged_sha256': EXPECT_SHA['F2-unchanged.sh'],
    'line_endings': 'LF',
    'adopted_package': 'f1-record-safe-lf',
    'conditional_source_accepted': True,
    'execution_approved': False,
    'F1_executed': False,
    'F2_executed': False,
}
CAP_EXPECT = {
    'capKrw': '50000', 'priorKrw': '9954.18210375', 'feeRate': '0.0025', 'nonMembers': 'REJECT',
    'epoch': '2026-10-30T04:16:58Z', 'members': ['LIVE:203', 'LIVE:215', 'DYNAMIC:94'], 'sid203_max_buy': '20050',
}
# 본문에 반드시 있어야 하는 줄 조각(채택본 원문에서 그대로 가져옴)
MUST_CONTAIN = {
    'F-variables-44ab.sh': ['M=~/start-sid203-44ab;', 'NEW=44ab73de7b6458dfcb7a0e50816f31e020286074', 'START_DATE=2026-12-01', 'SID=203'],
    'F1-44ab.sh': [
        'IMGF1=sha256:7b936521a30cb23e379e904f29e9b331b5b09e3372dd187a0e76233c2ce8351d',
        "BEF1='2026-11-30T07:36:42.351407794Z 0'",
        'FEF1=sha256:710131b51c4f5200d53208d50c76b2b19c01d22c7338e9610f402938ae177752',
        'DEPF1=363b708aa42ec55608c1ea7d5a8040e0e006d37fc79733bd1dc2406f8b086270',
        'D("50000")', 'D("9954.18210375")', 'D("0.0025")', '"2026-10-30T04:16:58Z"',
        '[("LIVE", 203), ("LIVE", 215), ("DYNAMIC", 94)]',
    ],
}
OLD_PIN_TOKENS = ['0e1d2a02', '2c5d8427', 'maint-v172', 'V172D4', '~/start-sid203;', 'd81b']


def check(folder, declared=None):
    reasons, facts = [], {}
    if declared is not None:
        facts['declared_path'] = declared
        d = declared.rstrip('/')
        if d not in ADOPTED_PATHS:
            reasons.append('서버 경로가 채택 경로(~/work-batches/%s)가 아님: %s' % (ADOPTED_DIR_NAME, declared))
    if not os.path.isdir(folder):
        return ['패키지 폴더 없음: %s' % folder], facts
    texts = {}
    for name, want in EXPECT_SHA.items():
        p = os.path.join(folder, name)
        if not os.path.isfile(p):
            reasons.append('파일 없음: %s' % name); continue
        b = open(p, 'rb').read()
        h = hashlib.sha256(b).hexdigest()
        facts[name] = {'bytes': len(b), 'sha256': h}
        if not b:
            reasons.append('빈 파일: %s' % name); continue
        if b.startswith(b'\xef\xbb\xbf'):
            reasons.append('BOM 있음: %s' % name)
        if b'\r' in b:
            reasons.append('CR(CRLF) 있음: %s' % name)
        if not b.endswith(b'\n'):
            reasons.append('마지막 LF 없음(잘림 가능): %s' % name)
        try:
            texts[name] = b.decode('utf-8')
        except UnicodeDecodeError:
            reasons.append('UTF-8 아님: %s' % name)
        if name == 'F1-44ab.sh' and h in KNOWN_BAD_F1:
            reasons.append('알려진 다른 F1: %s' % KNOWN_BAD_F1[h])
        if name == 'F2-unchanged.sh' and h in KNOWN_BAD_F2:
            reasons.append('알려진 다른 F2: %s' % KNOWN_BAD_F2[h])
        if h != want:
            reasons.append('해시 불일치: %s %s… ≠ 채택 %s…' % (name, h[:16], want[:16]))
    for name, pieces in MUST_CONTAIN.items():
        t = texts.get(name)
        if t is None:
            continue
        for s in pieces:
            if s not in t:
                reasons.append('%s 에 고정값 없음: %s' % (name, s))
        for tok in OLD_PIN_TOKENS:
            if tok in t:
                reasons.append('%s 에 옛 핀 남음: %s' % (name, tok))
    if 'pins.json' in texts:
        try:
            pins = json.loads(texts['pins.json'])
        except ValueError as e:
            pins = None; reasons.append('pins.json 파싱 실패: %s' % e)
        if isinstance(pins, dict):
            for k, v in PIN_EXPECT.items():
                if k not in pins:
                    reasons.append('pins.json 에 %s 없음' % k)
                elif type(pins[k]) is not type(v) or pins[k] != v:
                    reasons.append('pins.json %s = %r (기대 %r)' % (k, pins[k], v))
            cap = pins.get('trial_cost_cap')
            if not isinstance(cap, dict):
                reasons.append('pins.json trial_cost_cap 없음')
            else:
                for k, v in CAP_EXPECT.items():
                    if k not in cap:
                        reasons.append('pins.json trial_cost_cap.%s 없음' % k)
                    elif cap[k] != v:
                        reasons.append('pins.json trial_cost_cap.%s = %r (기대 %r)' % (k, cap[k], v))
            files = pins.get('files')
            if not isinstance(files, dict):
                reasons.append('pins.json files 없음')
            else:
                for n in ('F-variables-44ab.sh', 'F1-44ab.sh', 'F2-unchanged.sh'):
                    if files.get(n) != EXPECT_SHA[n]:
                        reasons.append('pins.json files.%s = %r (기대 %s…)' % (n, files.get(n), EXPECT_SHA[n][:16]))
                    got = facts.get(n, {}).get('sha256')
                    if got is not None and files.get(n) != got:
                        reasons.append('pins.json files.%s 가 실제 파일 해시와 다름' % n)
        elif pins is not None:
            reasons.append('pins.json 이 객체가 아님')
    sp = os.path.join(folder, 'stage.json')
    if os.path.exists(sp):
        try:
            st = json.loads(open(sp, 'rb').read().decode('utf-8'))
        except (ValueError, UnicodeDecodeError) as e:
            st = None; reasons.append('stage.json 읽기 실패: %s' % e)
        if isinstance(st, dict):
            facts['stage_status'] = st.get('status')
            if st.get('status') != 'FILES_STAGED_NOT_EXECUTED':
                reasons.append('stage.json status = %r' % st.get('status'))
            if not str(st.get('path', '')).endswith('/' + ADOPTED_DIR_NAME):
                reasons.append('stage.json path 가 채택 경로 아님: %r' % st.get('path'))
            if st.get('sha256') != EXPECT_SHA:
                reasons.append('stage.json sha256 목록이 채택본과 다름')
            if st.get('bash_syntax') != 3 or st.get('F1_executed') is not False or st.get('F2_executed') is not False:
                reasons.append('stage.json bash_syntax/F1_executed/F2_executed 가 3/false/false 아님')
        elif st is not None:
            reasons.append('stage.json 이 객체가 아님')
        facts['stage_json'] = 'present'
    else:
        facts['stage_json'] = 'absent'
    extra = sorted(set(os.listdir(folder)) - set(EXPECT_SHA) - {'stage.json'})
    if extra:
        facts['extra_files'] = extra   # 판정에 쓰지 않는다(표시만). F1 은 $M 에 기록한다
    return reasons, facts


def main(argv):
    sys.stdout.reconfigure(encoding='utf-8')
    args = list(argv); declared = None
    if '--declared-path' in args:
        i = args.index('--declared-path')
        if i + 1 >= len(args):
            print(json.dumps({'verdict': 'USAGE'}, ensure_ascii=False)); return 2
        declared = args[i + 1]; del args[i:i + 2]
    if len(args) != 1:
        print(json.dumps({'verdict': 'USAGE', 'usage': 'check_f1_package.py <폴더> [--declared-path <경로>]'}, ensure_ascii=False)); return 2
    reasons, facts = check(args[0], declared)
    out = {
        'verdict': 'MATCHES_ADOPTED_PACKAGE' if not reasons else 'REJECT',
        'reasons': reasons,
        'facts': facts,
        'means': '파일이 채택 패키지 f1-record-safe-lf 와 같다는 뜻뿐이다. F1 통과·운영 상태·시작 승인이 아니다.',
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if not reasons else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
