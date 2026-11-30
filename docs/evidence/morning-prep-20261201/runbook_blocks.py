"""RUNBOOK/OPS 의 ```bash 블록을 커밋 원문에서 꺼내 sha256 만 낸다(파일 쓰기·실행 없음).
형식: review-7fea1b89/n06-blocks.json 과 같은 'UTF-8 bash 본문, LF 끝, 울타리 제외'.
사용: python -I runbook_blocks.py <git 저장소> <커밋SHA>
"""
import hashlib, json, subprocess, sys

def show(repo, sha, path):
    p = subprocess.run(['git', '-C', repo, 'show', f'{sha}:{path}'], capture_output=True)
    if p.returncode != 0 or not p.stdout:
        raise SystemExit(f'STOP: git show {sha}:{path} 실패 rc={p.returncode}')
    if b'\r' in p.stdout:
        raise SystemExit(f'STOP: {path} 에 CR 있음')
    return p.stdout.decode('utf-8')

def blocks(text):
    out, cur, title, last = [], None, None, ''
    for line in text.split('\n'):
        if cur is None:
            if line == '```bash':
                cur, title = [], last
            elif line.strip():
                last = line
        elif line == '```':
            body = '\n'.join(cur) + '\n'
            out.append((title, hashlib.sha256(body.encode('utf-8')).hexdigest(), len(cur)))
            cur = None
        else:
            cur.append(line)
    if cur is not None:
        raise SystemExit('STOP: 닫히지 않은 블록')
    return out

def ops31(text):
    # F2-1 원문 awk 와 같은 범위: '### 3-1. ' 뒤 첫 ```bash ~ ``` (awk 는 마지막 줄 뒤 LF 를 붙여 쓴다)
    lines = text.split('\n'); f = g = False; body = []
    for line in lines:
        if not f:
            f = line.startswith('### 3-1. '); continue
        if not g:
            g = line == '```bash'; continue
        if line == '```':
            break
        body.append(line)
    if not body:
        raise SystemExit('STOP: OPS 3-1 블록 없음')
    b = '\n'.join(body) + '\n'
    return hashlib.sha256(b.encode('utf-8')).hexdigest(), len(body), body[0], body[1], body[-2], body[-1]

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    repo, sha = sys.argv[1], sys.argv[2]
    full = subprocess.run(['git', '-C', repo, 'rev-parse', '--verify', sha + '^{commit}'], capture_output=True, text=True).stdout.strip()
    rb = show(repo, sha, 'docs/LIMITED_LIVE_TEST_RUNBOOK.md')
    ops = show(repo, sha, 'docs/OPS_DAILY_CHECK.md')
    blob = lambda p: subprocess.run(['git', '-C', repo, 'rev-parse', f'{sha}:{p}'], capture_output=True, text=True).stdout.strip()
    res = {'commit': full,
           'runbook_blob': blob('docs/LIMITED_LIVE_TEST_RUNBOOK.md'),
           'runbook_sha256': hashlib.sha256(rb.encode('utf-8')).hexdigest(),
           'ops_blob': blob('docs/OPS_DAILY_CHECK.md'),
           'runbook_blocks': [{'i': i, 'title': t[:60], 'sha256': h, 'lines': n} for i, (t, h, n) in enumerate(blocks(rb))]}
    h, n, a, b, y, z = ops31(ops)
    res['ops_3_1'] = {'sha256': h, 'lines': n, 'first2': [a, b], 'last2': [y, z]}
    print(json.dumps(res, ensure_ascii=False, indent=1))
