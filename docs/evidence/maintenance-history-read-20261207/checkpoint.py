import datetime,hashlib,pathlib,subprocess
R=pathlib.Path(__file__).resolve().parent;ROOT=R.parents[2];E=R.parent
(R/'.gitattributes').write_bytes(b'* -text\n')
def seal(d,name):
 files=sorted(p for p in d.rglob('*') if p.is_file() and p.name!=name)
 (d/name).write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(d).as_posix()+'\n' for p in files),encoding='utf-8',newline='\n')
seal(R,'SHA256SUMS')
seal(E/'evaluation-full-r7-20261207','SHA256SUMS-audit')
p=ROOT/'docs/LIMITED_LIVE_TEST_PLAN.md';s=p.read_text(encoding='utf-8');lines=s.splitlines()
for i,line in enumerate(lines):
 if line.startswith('**12-07 10:16 계속 진행:'):
  lines[i]='**12-07 Codex 핵심 검증 완료:** 후보709cfd4d 전체2121(실패0/오류0/skip167)·LF jar81c85ff4/JARN944·예상 밖 차이0. 별도 보호 패치 통합73/73 통과. 실제 과거 승계 원문34개·8참조/8표지 연결·새5경계 확인, 현재 승계 허가는 아님. 운영 미변경. [최종 결과](evidence/evaluation-full-r7-20261207/RESULT.md) · [C1 실제 원문 연결](evidence/maintenance-history-read-20261207/README.md) · [Claude 후속](evidence/evaluation-full-r7-20261207/CLAUDE_NEXT.md)'
  break
else:raise RuntimeError('PLAN_CHECKPOINT_NOT_FOUND')
p.write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
note='12-07 Codex: 원장 연결709cfd4d 전체2121/실패0/skip167·LF jar81c85ff4, 보호 패치 통합73통과·C1 원문34연결/미배포. [실제 결과](evidence/evaluation-full-r7-20261207/RESULT.md) · [승계 자료](evidence/maintenance-history-read-20261207/README.md)'
for n in ('PROGRESS.md','CURRENT_HANDOFF.md'):
 p=ROOT/'docs'/n;s=p.read_text(encoding='utf-8');head,tail=s.split('\n',1)
 p.write_text(head+'\n\n'+note+'\n'+tail,encoding='utf-8',newline='\n')
if subprocess.check_output(['git','diff','--cached','--name-only'],cwd=ROOT,text=True).strip():raise RuntimeError('STAGING_NOT_EMPTY')
subprocess.run(['git','add','-f','--',R.relative_to(ROOT).as_posix(),'docs/evidence/evaluation-full-r7-20261207/verify_final.py','docs/evidence/evaluation-full-r7-20261207/final-verification.json','docs/evidence/evaluation-full-r7-20261207/publish-state.json','docs/evidence/evaluation-full-r7-20261207/SHA256SUMS-audit'],cwd=ROOT,check=True)
subprocess.run(['git','add','--','docs/LIMITED_LIVE_TEST_PLAN.md','docs/PROGRESS.md','docs/CURRENT_HANDOFF.md'],cwd=ROOT,check=True)
subprocess.run(['git','commit','-m','Connect preserved maintenance history and verify final candidate artifacts'],cwd=ROOT,check=True)
subprocess.run(['git','push','origin','main'],cwd=ROOT,check=True)
