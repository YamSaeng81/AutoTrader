"""Read bounded input diagnostics and classify three startup REST errors."""
import json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
c=runpy.run_path(str(R.parent/'ui-adopt-rollout-20261202/control.py'),run_name='input95_transport')
c['call'].__globals__['ROOT']=R
code='''import hashlib,json,pathlib,re,subprocess,sys
h=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((h/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(h));import ui_worker as u
b=u.info('autotrader-backend-1')
if b['image']!='sha256:60c5da7d71441998150d943d1db89b3806bdf9593fd7000292d1487c9ec24c52' or b['restarts']!=0:raise RuntimeError('IMAGE_CHANGED')
p=subprocess.run(['docker','logs','--timestamps','--since',b['started'],'autotrader-backend-1'],capture_output=True,timeout=30)
if p.returncode:raise RuntimeError('LOG_READ_FAILED')
lines=(p.stdout+p.stderr).decode(errors='replace').splitlines()
rest=[]
for line in lines:
 if ' ERROR ' not in line or 'UpbitRestClient - ' not in line:continue
 markets=re.findall(r'KRW-[A-Z0-9]{1,15}',line)
 public_candle=('/v1/candles/' in line)
 rest.append({'at':line.split()[0],'markets':sorted(set(markets)),'public_candle':public_candle,
              'http404':bool(re.search(r'(?<![0-9])404(?![0-9])',line)),'raw_message_collected':False})
details=[line for line in lines if '[Dynamic] 캔들부족 내역:' in line and 'id=95 ' in line]
print(json.dumps({'at':u.now(),'rest_errors':rest,'diagnostic_lines':len(details),'first_diagnostic':details[0] if details else None,'latest_diagnostic':details[-1] if details else None,'latest_watch':u.get('dynamic-sessions/95').get('watchlistJson')},ensure_ascii=False))
'''
raw=c['call'](code,label='input-details')
(R/'input-details.json').write_bytes(raw);print(raw.decode())
