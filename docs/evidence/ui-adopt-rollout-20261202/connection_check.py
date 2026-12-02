"""Inspect only SSH transport error categories, never credentials or server log text."""
import datetime,json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(R));import control
p=subprocess.run(control.SSH+['date -u +%Y-%m-%dT%H:%M:%SZ'],capture_output=True)
s=p.stderr.decode('utf-8','replace')
terms=['Connection closed','Connection reset','refused','timed out','Permission denied','Host key verification failed','kex_exchange_identification','banner exchange','Could not resolve','getsockname']
v={'rc':p.returncode,'stdout':p.stdout.decode('ascii','replace').strip(),'stderr_bytes':len(p.stderr),'matched_transport_terms':[t for t in terms if t in s],
   'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat()}
(R/'connection-check.json').write_text(json.dumps(v,indent=2)+'\n');print(json.dumps(v))
