"""Server launcher; receives only pinned source bytes, never authentication data."""
import pathlib,json,subprocess,sys,base64,hashlib,os,time,datetime
os.umask(0o077)
c=json.load(sys.stdin);r=pathlib.Path.home()/'work-batches/f2-once-20261201-r2';r.mkdir()
m=pathlib.Path.home()/'start-sid203-44ab'
prior=json.loads((pathlib.Path.home()/'work-batches/f1-once-20261201/final.json').read_text())
assert prior['status']=='F1_MACHINE_PASSED_NEEDS_OPERATOR' and prior['rc']==0 and prior['stderr_bytes']==0
alerts=(m/'alerts-f1.txt').read_text()
bad=[x for x in alerts.splitlines() if x.startswith(('🔴 ','⚪ ')) and '은 경보이고 확정이 아니다' not in x and '적재 뒤처짐' not in x]
assert len(bad)==24 and all('KRW-BLAST' in x and '1종:' in x for x in bad)
assert not (m/'start-sent').exists()
decision={'target':'LIVE203','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'user_phone_received':True,'user_can_respond':True,'user_confirmation':'테스트 알림 수신했고 대응 가능','phone_exact_arrival_second':'not_measured','freshness_alert_disposition':'KNOWN_BLAST_ONLY','known_alerts':len(bad),'N03_original_unknown_retained':True,'N03_planned_restart_explained':True,'dynamic_start_enabled':False}
with (m/'day-operator-decision.json').open('x') as f:json.dump(decision,f,ensure_ascii=False)
with (m/'operator-confirm.txt').open('x',encoding='utf8') as f:
 f.write('경보 네 갈래: 기존 반복만 — 거래지원 종료 KRW-BLAST 24회, 새 적재 경보/미확인/실행누락 없음\n휴대폰 수신 시각: 08:30 테스트 알림을 사용자가 실제 수신 확인·오늘 대응 가능, 정확한 도착 초는 미계측\n')
b=base64.b64decode(c['source']);assert hashlib.sha256(b).hexdigest()==c['sha256'];(r/'f2_once.py').write_bytes(b)
with (r/'driver.log').open('xb') as out:
 p=subprocess.Popen([sys.executable,'-I','-B','-u',str(r/'f2_once.py')],stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True,cwd=r)
(r/'launch.json').write_text(json.dumps({'pid':p.pid,'sha256':c['sha256'],'target':'LIVE203','dynamic_start_enabled':False}))
time.sleep(1)
state=json.loads((r/'state.json').read_text()) if (r/'state.json').exists() else None
print(json.dumps({'pid':p.pid,'alive':p.poll() is None,'state':state,'sha256':c['sha256'],'phone_user_confirmed':True,'target':'LIVE203','dynamic_start_enabled':False}))
