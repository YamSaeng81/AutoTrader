import pathlib, sys
p = pathlib.Path(sys.argv[1]); s = p.read_bytes().decode('utf-8')
assert '\r' not in s
R = [
 ("const source=fs.readFileSync(path.join(work,'src/lib/sessionDetail/lease.ts'),'utf8');",
  "// 총괄 원문에서 바꾼 곳: 원천(UI_BLOB=git 커밋이면 그 블롭, 없으면 작업 파일)·출력 이름(UI_LABEL)·정상 경로 대조군·단조 경과 사례 추가(반례 3건 입력 불변)\n"
  "const source=process.env.UI_BLOB?require('child_process').execFileSync('git',['-C',work,'show',process.env.UI_BLOB+':crypto-trader-frontend/src/lib/sessionDetail/lease.ts']).toString('utf8'):fs.readFileSync(path.join(work,'src/lib/sessionDetail/lease.ts'),'utf8');"),
 ("function record(name,v,now=100000){return {case:name,accepted_shape:isLeaseView(v),verdict:leaseVerdict({state:'ok',data:v,updatedAt:100000},who,now).state};}",
  "// verdict: 화면은 형식 실패 응답을 판정하지 않고 조회 실패(현재 미확인)로 보인다(strict). 총괄 원문처럼 형식과 무관한 판정도 raw_verdict 로 남긴다.\n"
  "function record(name,v,now=100000,mono,w=who){const raw=leaseVerdict({state:'ok',data:v,updatedAt:100000},w,now,mono).state;"
  "return {case:name,accepted_shape:isLeaseView(v),raw_verdict:raw,screen:isLeaseView(v)?raw:'unknown(shape query failure)'};}"),
 (" record('browser_clock_backwards',view,1000),\n];",
  " record('browser_clock_backwards',view,1000),\n"
  " // ── 추가: 단조 경과(monoElapsed)와 벽시계 ──\n"
  " record('wall_back_but_positive_with_mono',view,100000+10000,80000),\n"
  " record('mono_consistent_valid',view,100000+10000,10050),\n"
  " record('mono_past_remaining_unknown',view,100000+95000,95000),\n"
  " // ── 정상 경로 대조군(실제 48f44109 view 형태) ──\n"
  " record('control_valid',view,100000+1000),\n"
  " record('control_blocked',{...view,targets:[{...target,valid:false,leaseHolder:null,remainingMillis:0,renewCount:null}]}),\n"
  " record('control_disabled',{...view,enabled:false,configValid:false,holder:null,settleGraceSeconds:null,targets:[]}),\n"
  " record('control_config_invalid',{...view,configValid:false,configProblem:'x',holder:null,settleGraceSeconds:null,targets:[]}),\n"
  " record('control_non_member',{...view,targets:[{...target,target:'DYNAMIC:95'}]}),\n"
  " record('control_paper',view,100000,undefined,{...who,mode:'PAPER'}),\n"
  " record('control_live203_non_member',view,100000,undefined,{kind:'LIVE',id:203,mode:'REAL',status:'RUNNING'}),\n"
  "];"),
 (r"fs.writeFileSync(path.join(root,'ui-counterexamples.json'),JSON.stringify(rows,null,2)+'\n');",
  r"fs.writeFileSync(path.join(root,'ui-counterexamples-'+process.env.UI_LABEL+'.json'),JSON.stringify(rows,null,2)+'\n');"),
]
for old, new in R:
    assert s.count(old) == 1, old[:40]
    s = s.replace(old, new)
p.write_bytes(s.encode('utf-8'))
