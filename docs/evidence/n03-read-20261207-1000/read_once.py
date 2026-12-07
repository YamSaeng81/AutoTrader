"""Collect already-completed 10:00 report immediately; no scheduled wait or resend."""
import base64,hashlib,json,pathlib,runpy
R=pathlib.Path(__file__).resolve().parent
m=runpy.run_path(str(R.parent/'monday-resume-20261207/read_runtime.py'),run_name='n03_import')
c=m['control'];c.ROOT=R
REMOTE=r'''
import base64,datetime,hashlib,json,pathlib
h=pathlib.Path.home();d=h/'daily-check';tag='20261207-1000'
items={n:d/n for n in [tag+'.txt',tag+'.txt.msg',tag+'.txt.raw','last_send']}
items['sid203-ledger-20261207.txt']=h/'sid203-ledger/20261207.txt'
files={};ready=True
for name,p in items.items():
 if p.is_symlink() or not p.is_file():files[name]={'available':False};ready=False;continue
 b=p.read_bytes()
 if not b or len(b)>262144:raise RuntimeError('REPORT_SIZE_UNCONFIRMED')
 files[name]={'available':True,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b),'base64':base64.b64encode(b).decode()}
stamp=(d/'last_send').read_text(encoding='utf-8') if (d/'last_send').is_file() else ''
ready=ready and stamp.startswith('2026-12-07 10:00:')
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tag':tag,'complete_slot_confirmed':ready,'last_send':stamp,'files':files,'resent':False}))
'''
if __name__=='__main__':
    raw=c.call(REMOTE,label='n03-immediate');v=json.loads(raw)
    (R/'collection.json').write_bytes(raw)
    if v['complete_slot_confirmed']:
        dest=R/'files';dest.mkdir(exist_ok=False)
        for name,item in v['files'].items():
            b=base64.b64decode(item['base64'],validate=True)
            if hashlib.sha256(b).hexdigest()!=item['sha256']:raise RuntimeError('TRANSFER_MISMATCH')
            (dest/name).write_bytes(b)
    print(json.dumps({'at':v['at'],'complete_slot_confirmed':v['complete_slot_confirmed'],'last_send':v['last_send'],'files':{n:{k:x[k] for k in x if k!='base64'} for n,x in v['files'].items()}},ensure_ascii=False))
