"""Publish this finite development chain's actual receipts after both jobs finish.
Does not deploy, alter trading settings, grant leases or control sessions.
"""
import datetime,hashlib,json,os,pathlib,subprocess,time
R=pathlib.Path(__file__).resolve().parent;Q=R.parent/'protection-integration-preview-20261207';ROOT=R.parents[2]
def read(p):
 try:return json.loads(p.read_bytes())
 except FileNotFoundError:return None
 except json.JSONDecodeError:return None
def write(n,v):(R/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def git(*a):return subprocess.check_output(['git',*a],cwd=ROOT,text=True).strip()
def main():
 with (R/'publish-once').open('x') as f:f.write(str(os.getpid()))
 deadline=time.monotonic()+4200
 while True:
  a=read(R/'state.json');b=read(Q/'state.json')
  if a and b and a['status'] in {'JAR_READY_FOR_REVIEW','JAR_BUILD_FAILED','STOPPED_UNCONFIRMED'} and b['status'] in {'INTEGRATION_TARGETED_PASS_REVIEW_REQUIRED','INTEGRATION_FAILED','STOPPED_UNCONFIRMED'}:break
  if time.monotonic()>deadline:raise RuntimeError('CHAIN_COMPLETION_UNCONFIRMED')
  time.sleep(3)
 full=read(R/'full-result.json');jar=read(R/'lf-jar-result.json');overlay=read(Q/'integration-result.json')
 now=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat()
 lines=['# Codex 실제 후속 결과','',f'작성 시각: {now}', '',f'- 원장 검증 상태: **{a["status"]}**',f'- 보호 패치 통합 상태: **{b["status"]}**','- 운영 배포·재기동·설정·임대·세션·주문 변경: **0**','']
 if full:lines+=['## 원장 연결판 전체 회귀','',f'소스 `{full["source"]}`. rc={full["rc"]}, 건수 `{json.dumps(full["totals"],ensure_ascii=False)}`. 실패·오류·skip을 통과에 합치지 않는다.','']
 if jar:lines+=['## LF jar','',f'빌드 rc={jar["rc"]}, 파일 `{jar.get("jar","미생성")}`, SHA256 `{jar.get("jar_sha256","미생성")}`. jar 차이는 jar-comparison.json을 따른다. artifact는 저장소에 넣지 않았다.','']
 if overlay:lines+=['## 별도 보호 패치 통합 검증','',f'실행 rc={overlay["rc"]}, 건수 `{json.dumps(overlay["totals"],ensure_ascii=False)}`. 별도 소스 사본의 관련 시험이며, 이 통합판 전체 회귀·jar·배포를 완료한 것은 아니다.','']
 lines+=['## 남은 배포 경계','','실제 승계/활성 봉 전환 인수와 12칸 수집 호환은 별도다. 기존 전환 상한·과거 소비 표지·사용자 직접 최초 임대 계약은 그대로다. 현재 소액 운영을 자동으로 중단하거나 재시작하지 않는다. 실패 상태가 있으면 해당 결과를 보존한 채 원인 검토부터 한다.','','10:16 운영 읽기와 10시 RED 원문은 ../n03-read-20261207-1000/에 별도 보존했다. 이후 시간 전체를 관측했다고 주장하지 않는다.','','SHA256SUMS-prep는 ee061403 준비 체크포인트의 원문 기준이다. 최종 파일 대조는 이 결과와 함께 생성한 SHA256SUMS를 사용한다.']
 (R/'RESULT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
 files=[]
 for d in (R,Q):
  (d/'.gitattributes').write_bytes(b'* -text\n')
  group=sorted(p for p in d.rglob('*') if p.is_file() and p.name not in {'SHA256SUMS','publish-state.json'})
  (d/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(d).as_posix()+'\n' for p in group),encoding='utf-8',newline='\n')
  files+=group+[d/'SHA256SUMS']
 if git('branch','--show-current')!='main' or git('diff','--cached','--name-only'):raise RuntimeError('PUBLISH_INDEX_NOT_OWNED')
 subprocess.run(['git','add','-f','--',*[p.relative_to(ROOT).as_posix() for p in files]],cwd=ROOT,check=True)
 subprocess.run(['git','commit','-m','Record completed evaluation and protection integration chain results'],cwd=ROOT,check=True)
 push=subprocess.run(['git','push','origin','main'],cwd=ROOT,capture_output=True,timeout=90)
 # Do not dump remote URLs or authentication diagnostics into the chat.
 write('publish-state.json',dict(status='PUSHED' if push.returncode==0 else 'PUSH_UNCONFIRMED',source=git('rev-parse','HEAD'),rc=push.returncode,files=len(files),deployment=0))
 print(json.dumps(read(R/'publish-state.json')))
if __name__=='__main__':
 try:main()
 except BaseException as ex:
  write('publish-state.json',dict(status='STOPPED_UNCONFIRMED',category=type(ex).__name__,reason=str(ex) if str(ex).isupper() else 'WITHHELD',deployment=0));raise
