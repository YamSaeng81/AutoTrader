// Evaluate the actual candidate TypeScript functions without a browser or network.
const fs=require('fs'),Module=require('module'),path=require('path');
const root=__dirname;
const work='D:/Claude Code/projects/cat-ui-lease/crypto-trader-frontend';
const ts=require(path.join(work,'node_modules/typescript'));
const source=fs.readFileSync(path.join(work,'src/lib/sessionDetail/lease.ts'),'utf8');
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
function record(name,v,now=100000){return {case:name,accepted_shape:isLeaseView(v),verdict:leaseVerdict({state:'ok',data:v,updatedAt:100000},who,now).state};}
const rows=[
 record('disabled_but_valid_target',{...view,enabled:false,configValid:false,holder:null,settleGraceSeconds:null}),
 record('duplicate_conflicting_target',{...view,targets:[target,{...target,valid:false,remainingMillis:0}]}),
 record('browser_clock_backwards',view,1000),
];
fs.writeFileSync(path.join(root,'ui-counterexamples.json'),JSON.stringify(rows,null,2)+'\n');
process.stdout.write(JSON.stringify(rows)+'\n');
