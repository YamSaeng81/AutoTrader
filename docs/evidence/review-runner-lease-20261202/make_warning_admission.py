import pathlib,json
ROOT=pathlib.Path(__file__).resolve().parent
s=(ROOT/'accept_rollout.py').read_text(encoding='utf-8')
needle="if errors:raise SystemExit('STARTUP_ERROR_REQUIRES_REVIEW')"
assert s.count(needle)==1
policy=(ROOT/'startup_error_policy.py').read_text(encoding='utf-8')
s=s.replace(needle,policy+"\nlog_policy=classify(lines)")
s=s.replace("'AUTHENTICATED_READ_ADMISSION_PASSED'","'AUTHENTICATED_READ_ADMISSION_PASSED_WITH_WARNINGS'")
s=s.replace('startup_error_count=0,trading_controls=0','startup_log_policy=log_policy,trading_controls=0')
s=s.replace("w.safe();w.single_backend();lease=", "w.safe();w.single_backend();\nif w.get('trading/health/exchange').get('status')!='UP':raise SystemExit('EXCHANGE_HEALTH_NOT_UP')\nlease=")
(ROOT/'accept_rollout_v2.py').write_text(s,encoding='utf-8',newline='\n')
for name in ['observe_after_rollout','stage_monitor']:
    s=(ROOT/(name+'.py')).read_text(encoding='utf-8').replace('AUTHENTICATED_READ_ADMISSION_PASSED','AUTHENTICATED_READ_ADMISSION_PASSED_WITH_WARNINGS')
    (ROOT/(name+'_v2.py')).write_text(s,encoding='utf-8',newline='\n')
