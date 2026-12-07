"""Finite read-only observation of first post-release H1 boundary. No controls."""
import datetime,hashlib,json,os,pathlib,sys,time
R=pathlib.Path(__file__).resolve().parent
H=pathlib.Path.home()/'work-batches/ui-adopt-rollout-20261202-r1'
if hashlib.sha256((H/'ui_worker.py').read_bytes()).hexdigest()!='17c3f1d1aa1d5f820702bb7b346b8e14e5e5c90c910f4e14b582e8a1990521f4':raise RuntimeError('HELPER_CHANGED')
sys.path.insert(0,str(H));import ui_worker as u
SOURCE='581994e630a84910d8409d9388114c87774482f1'
IMAGE='sha256:60c5da7d71441998150d943d1db89b3806bdf9593fd7000292d1487c9ec24c52'
STARTED='2026-12-07T06:34:07.824558018Z'
END=datetime.datetime(2026,12,7,7,15,tzinfo=datetime.timezone.utc).timestamp()
SQL='''SELECT json_build_object(
 'at',now(),'live203',(SELECT status FROM live_trading_session WHERE id=203),
 'old94',(SELECT status FROM dynamic_session WHERE id=94),'new95',(SELECT status FROM dynamic_session WHERE id=95),
 'orders95',(SELECT count(*) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=95),
 'orders203',(SELECT count(*) FROM "order" WHERE session_kind='LIVE' AND session_id=203),
 'positions',(SELECT count(*) FROM position WHERE session_kind IN ('LIVE','DYNAMIC') AND (status='CLOSED') IS NOT TRUE),
 'active_orders',(SELECT count(*) FROM "order" WHERE session_kind IN ('LIVE','DYNAMIC') AND (state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE),
 'decisions95',(SELECT COALESCE(json_agg(x),'[]'::json) FROM (SELECT id,created_at,coin_pair,signal,was_executed,blocked_reason,ruleset_hash FROM strategy_log WHERE session_type='DYNAMIC' AND session_id=95 ORDER BY id DESC LIMIT 20) x));'''
def atomic(n,v):
    p=R/(n+'.tmp')
    with p.open('w') as f:json.dump(v,f,default=str);f.flush();os.fsync(f.fileno())
    os.replace(p,R/n)
def main():
    with (R/'run-once').open('x') as f:f.write(str(os.getpid()))
    samples=errors=0
    while time.time()<END:
        try:
            backend=u.info('autotrader-backend-1')
            if backend!={'image':IMAGE,'started':STARTED,'running':True,'restarts':0} or u.run(['git','rev-parse','HEAD']).decode().strip()!=SOURCE:
                atomic('final.json',{'status':'PIN_CHANGED_READ_ONLY_STOP','at':u.now(),'samples':samples,'read_errors':errors,'controls':0});return
            db=json.loads(u.m.sql_query(SQL));lease=u.get('trading/supervision-lease');cap=u.get('trading/trial-cost-cap')
            row={'at':u.now(),'backend':backend,'db':db,'lease':lease,'cap_usage':cap.get('usage'),'controls':0}
            with (R/'samples.jsonl').open('a') as f:f.write(json.dumps(row,default=str)+'\n');f.flush()
            samples+=1
        except Exception as ex:
            errors+=1
            with (R/'read-errors.jsonl').open('a') as f:f.write(json.dumps({'at':u.now(),'category':type(ex).__name__})+'\n')
        atomic('state.json',{'status':'OBSERVING_READ_ONLY','at':u.now(),'samples':samples,'read_errors':errors,'end_utc':'2026-12-07T07:15:00Z','controls':0})
        time.sleep(min(30,max(0,END-time.time())))
    atomic('final.json',{'status':'OBSERVATIONS_FINISHED','at':u.now(),'samples':samples,'read_errors':errors,'controls':0})
if __name__=='__main__':main()
