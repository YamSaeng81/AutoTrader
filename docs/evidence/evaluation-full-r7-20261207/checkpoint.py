"""Seal immutable checkpoint evidence; exclude files still being written."""
import hashlib,pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent;ROOT=R.parents[2];E=R.parent
tracked=[]
for name in ('evaluation-attempt-r5-20261207','evaluation-owner-r6-20261207','n03-read-20261207-1000'):
    d=E/name;(d/'.gitattributes').write_bytes(b'* -text\n')
    if name.startswith('evaluation-'):
        p=d/'README.md';s=p.read_text(encoding='utf-8');mark='# '+('전체 회귀 결과 갱신' if 'r5-' in name else '결과 갱신')
        if mark in s:
            first,last=s.split(mark,1);s=mark+last.strip()+'\n\n---\n\n'+first.strip()+'\n'
            s=s.replace('아래는 실행 전 준비 기록이다.','아래는 실행 전 준비 기록이다.')
            p.write_text(s,encoding='utf-8',newline='\n')
    files=sorted(p for p in d.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
    (d/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(d).as_posix()+'\n' for p in files),encoding='utf-8',newline='\n')
    tracked += files+[d/'SHA256SUMS']
exclude={'state.json','run-once','full-build.txt','full-result.json','full-results.zip','candidate-push.txt','validation-matrix.json','full-network-guard.txt','lf-jar-build.txt','lf-jar-result.json','jar-comparison.json'}
files=sorted(p for p in R.rglob('*') if p.is_file() and p.name not in exclude and p.name not in {'SHA256SUMS-prep','SHA256SUMS'})
(R/'SHA256SUMS-prep').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(R).as_posix()+'\n' for p in files),encoding='utf-8',newline='\n')
tracked+=files+[R/'SHA256SUMS-prep']
line='**12-07 10:16 계속 진행:** 운영203/94 실행·임대7673/실패0·주보조 생존·추가주문/보유미결0. 10시 RED 11건 원인 구분 보존. 후보709cfd4d 관련40/실제PG20 통과 후 전체 회귀→LF jar·차이 검사 실제 실행 중. [개발·실패 보존](evidence/evaluation-full-r7-20261207/README.md) · [운영 읽기](evidence/n03-read-20261207-1000/README.md) · [Claude 후속](evidence/evaluation-full-r7-20261207/CLAUDE_NEXT.md)\n\n'
p=ROOT/'docs/LIMITED_LIVE_TEST_PLAN.md';s=p.read_text(encoding='utf-8');head,rest=s.split('\n',1)
if line not in s:p.write_text(head+'\n\n'+line+rest.lstrip('\n'),encoding='utf-8',newline='\n')
tracked.append(p)
paths=[p.relative_to(ROOT).as_posix() for p in tracked]
subprocess.run(['git','add','-f','--',*paths],cwd=ROOT,check=True)
subprocess.run(['git','add','--','docs/evidence/evaluation-attempt-r4-20261207/README.md'],cwd=ROOT,check=True)
subprocess.run(['git','commit','-m','Preserve full regression failures and continue verified engine integration'],cwd=ROOT,check=True)
subprocess.run(['git','push','origin','main'],cwd=ROOT,check=True)
print('Sealed checkpoint files:',len(paths))
