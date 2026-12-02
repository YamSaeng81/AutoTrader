// Evaluate the actual candidate TypeScript functions without a browser or network.
const fs=require('fs'),Module=require('module'),path=require('path');
const root=__dirname;
const work='D:/Claude Code/projects/cat-ui-lease/crypto-trader-frontend';
const ts=require(path.join(work,'node_modules/typescript'));
// 총괄 원문에서 바꾼 곳: 원천(UI_BLOB=git 커밋이면 그 블롭, 없으면 작업 파일)·출력 이름(UI_LABEL)·정상 경로 대조군·단조 경과 사례 추가(반례 3건 입력 불변)
const source=process.env.UI_BLOB?require('child_process').execFileSync('git',['-C',work,'show',process.env.UI_BLOB+':crypto-trader-frontend/src/lib/sessionDetail/lease.ts']).toString('utf8'):fs.readFileSync(path.join(work,'src/lib/sessionDetail/lease.ts'),'utf8');
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const m=new Module('lease-counterexample');
m.require=(id)=>{
 if(id==='./query')return {isObj:v=>v!==null&&typeof v==='object'&&!Array.isArray(v),describeFailure:()=> 'failure'};
 throw new Error('UNEXPECTED_IMPORT:'+id);
};
m._compile(js,'lease-counterexample.js');
const {isLeaseView,leaseVerdict}=m.exports;
const target={target:'DYNAMIC:94',valid:true,leaseHolder:'pair94-cont',remainingMillis:90000,renewCount:1,consecutiveFailures:0,lastFailureCode:null};
const view={enabled:true,configValid:true,configProblem:null,productBootId:'11111111-2222-4333-8444-555555555555',holder:'pair94-cont',ttlMaxSeconds:90,settleGraceSeconds:900,targets:[target]};
const who={kind:'DYNAMIC',id:94,mode:'REAL',status:'RUNNING'};
// verdict: 화면은 형식 실패 응답을 판정하지 않고 조회 실패(현재 미확인)로 보인다(strict). 총괄 원문처럼 형식과 무관한 판정도 raw_verdict 로 남긴다.
function record(name,v,now=100000,mono,w=who){const raw=leaseVerdict({state:'ok',data:v,updatedAt:100000},w,now,mono).state;return {case:name,accepted_shape:isLeaseView(v),raw_verdict:raw,screen:isLeaseView(v)?raw:'unknown(shape query failure)'};}
const rows=[
 record('disabled_but_valid_target',{...view,enabled:false,configValid:false,holder:null,settleGraceSeconds:null}),
 record('duplicate_conflicting_target',{...view,targets:[target,{...target,valid:false,remainingMillis:0}]}),
 record('browser_clock_backwards',view,1000),
 // ── 추가: 단조 경과(monoElapsed)와 벽시계 ──
 record('wall_back_but_positive_with_mono',view,100000+10000,80000),
 record('mono_consistent_valid',view,100000+10000,10050),
 record('mono_past_remaining_unknown',view,100000+95000,95000),
 // ── 정상 경로 대조군(실제 48f44109 view 형태) ──
 record('control_valid',view,100000+1000),
 record('control_blocked',{...view,targets:[{...target,valid:false,leaseHolder:null,remainingMillis:0,renewCount:null}]}),
 record('control_disabled',{...view,enabled:false,configValid:false,holder:null,settleGraceSeconds:null,targets:[]}),
 record('control_config_invalid',{...view,configValid:false,configProblem:'x',holder:null,settleGraceSeconds:null,targets:[]}),
 record('control_non_member',{...view,targets:[{...target,target:'DYNAMIC:95'}]}),
 record('control_paper',view,100000,undefined,{...who,mode:'PAPER'}),
 record('control_live203_non_member',view,100000,undefined,{kind:'LIVE',id:203,mode:'REAL',status:'RUNNING'}),
];
fs.writeFileSync(path.join(root,'ui-counterexamples-'+process.env.UI_LABEL+'.json'),JSON.stringify(rows,null,2)+'\n');
process.stdout.write(JSON.stringify(rows)+'\n');
