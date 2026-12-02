"""Maintenance admission with one explicitly reviewed data-quality alert. No trading controls."""
import ast,pathlib,json,base64,sys
R=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(R));import control,accept
remote=accept.remote
old="log_policy=ns['classify'](lines)"
new="""input_errors=[s for s in lines if ' ERROR ' in s and 'c.c.api.service.CandleFreshnessGuard - ' in s]
if len(input_errors)!=1:raise SystemExit('INPUT_ALERT_SET_CHANGED')
s=input_errors[0]
if not all(t in s for t in ['KRW-BLEND:H1','판정 불가 (DYNAMIC)','결측 3칸(허용 2)','이 회차의 진입·캔들 기반 청산을 하지 않는다']):raise SystemExit('INPUT_ALERT_PATTERN_CHANGED')
log_policy=ns['classify']([s for s in lines if s not in input_errors])
log_policy['open_input_alert']={'status':'OPEN_REQUIRES_FOLLOWUP','market':'KRW-BLEND','timeframe':'H1','engine':'DYNAMIC','missing_slots':3,'allowed_slots':2,
 'effect':'This market evaluation is skipped by the unchanged product freshness guard','recovery_confirmed':False,'holdings':0,'raw_error_preserved':True}
log_policy['total_error_count_including_open_input_alert']=log_policy['startup_error_count']+len(input_errors)"""
assert remote.count(old)==1;remote=remote.replace(old,new)
old="status='AUTHENTICATED_READ_ADMISSION_PASSED_WITH_WARNINGS' if log_policy['startup_error_count'] else 'AUTHENTICATED_READ_ADMISSION_PASSED'"
assert remote.count(old)==1
remote=remote.replace(old,"status='AUTHENTICATED_READ_ADMISSION_PASSED_WITH_OPEN_INPUT_ALERT'")
ast.parse(remote)
if __name__=='__main__':print(control.call(remote,json.dumps({'policy':base64.b64encode(accept.policy).decode()}).encode(),'maintenance-admission').decode())
