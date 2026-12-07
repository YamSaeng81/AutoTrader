"""Fresh read-only SQL/API facts. No admission, writes, or cached runtime facts."""
import json
import re
import time
from decimal import Decimal

SQL = '''WITH oo AS (
 SELECT o.* FROM "order" o
 LEFT JOIN live_trading_session l ON o.session_kind='LIVE' AND l.id=o.session_id
 LEFT JOIN dynamic_session d ON o.session_kind='DYN_PAPER' AND d.id=o.session_id
 WHERE ((o.session_kind='LIVE' AND l.session_type='PAPER') OR
        (o.session_kind='DYN_PAPER' AND d.trading_mode='PAPER')) IS NOT TRUE
), pp AS (
 SELECT p.* FROM position p
 LEFT JOIN live_trading_session l ON p.session_kind='LIVE' AND l.id=p.session_id
 LEFT JOIN dynamic_session d ON p.session_kind='DYN_PAPER' AND d.id=p.session_id
 WHERE ((p.session_kind='LIVE' AND l.session_type='PAPER') OR
        (p.session_kind='DYN_PAPER' AND d.trading_mode='PAPER')) IS NOT TRUE
), cc AS (
 SELECT c.* FROM position_cleanup c
 LEFT JOIN live_trading_session l ON c.session_kind='LIVE' AND l.id=c.session_id
 LEFT JOIN dynamic_session d ON c.session_kind='DYN_PAPER' AND d.id=c.session_id
 WHERE ((c.session_kind='LIVE' AND l.session_type='PAPER') OR
        (c.session_kind='DYN_PAPER' AND d.trading_mode='PAPER')) IS NOT TRUE
)
SELECT json_build_object(
 'db_epoch',extract(epoch FROM statement_timestamp())::text,
 'session_status',(SELECT status FROM dynamic_session WHERE id=94),
 'session_mode',(SELECT trading_mode FROM dynamic_session WHERE id=94),
 'started_epoch',(SELECT extract(epoch FROM started_at)::text FROM dynamic_session WHERE id=94),
 'order_ids',(SELECT COALESCE(json_agg(id ORDER BY id),'[]'::json) FROM "order" WHERE session_kind='DYNAMIC' AND session_id=94),
 'open_positions',(SELECT count(*) FROM pp WHERE (status IN ('CLOSED','CLOSING')) IS NOT TRUE),
 'closing_positions',(SELECT count(*) FROM pp WHERE status='CLOSING'),
 'pending_orders',(SELECT count(*) FROM oo WHERE (state IN ('FILLED','CANCELLED','FAILED')) IS NOT TRUE),
 'unsettled',(SELECT count(*) FROM oo WHERE fill_accounting_pending IS NOT FALSE OR (upper(side)='SELL' AND state='FILLED' AND sell_applied_at IS NULL))
             +(SELECT count(*) FROM order_settlement_discrepancy x JOIN oo ON oo.id=x.order_id WHERE x.resolved_at IS NULL),
 'cleanup_pending',(SELECT count(*) FROM cc WHERE done_at IS NULL));'''

def need(ok, reason):
    if ok is not True:
        raise ValueError(reason)

def strict(raw):
    def pairs(items):
        out={}
        for k,v in items:
            need(k not in out,'DUPLICATE_JSON_KEY');out[k]=v
        return out
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('NONFINITE_JSON')))

class FactsReader:
    def __init__(self, worker, batch, clock=time.time):
        need(type(batch) is str and re.fullmatch(r'[a-zA-Z0-9._-]+',batch) is not None,'BATCH_INVALID')
        self.w,self.batch,self.clock=worker,batch,clock

    def __call__(self):
        w=self.w
        before=w.info('autotrader-backend-1')
        source=w.run(['git','rev-parse','HEAD']).decode().strip()
        env=strict(w.run(['docker','inspect','--format','{{json .Config.Env}}','autotrader-backend-1']))
        need(type(env) is list and all(type(x) is str and '=' in x for x in env),'CONTAINER_ENV_INVALID')
        values=[x.split('=',1)[1] for x in env if x.startswith('TRADING_SUPERVISIONLEASE_REVIEWPIN=')]
        need(len(values)==1 and re.fullmatch('[0-9a-f]{64}',values[0]) is not None,'REVIEW_PIN_INVALID')
        db=strict(w.m.sql_query(SQL))
        need(type(db) is dict,'DB_FACTS_INVALID')
        for key in ('open_positions','closing_positions','pending_orders','unsettled','cleanup_pending'):
            need(type(db.get(key)) is int and db[key]>=0,'DB_COUNT_INVALID:'+key)
        need(type(db.get('order_ids')) is list and all(type(x) is int and x>0 for x in db['order_ids'])
             and db['order_ids']==sorted(set(db['order_ids'])),'ORDER_IDS_INVALID')
        need(db.get('session_status')=='RUNNING' and db.get('session_mode')=='REAL','EXECUTION_NOT_RUNNING_REAL')
        for key in ('started_epoch','db_epoch'):
            need(type(db.get(key)) is str and re.fullmatch(r'[0-9]+(?:\.[0-9]{1,6})?',db[key]) is not None,'DB_TIME_INVALID:'+key)
        lease=w.get('trading/supervision-lease')
        observed=str(self.clock())
        need(type(lease) is dict and lease.get('enabled') is True and lease.get('configValid') is True
             and lease.get('configProblem') is None and type(lease.get('ttlMaxSeconds')) is int
             and lease['ttlMaxSeconds']==90 and lease.get('holder')=='pair94-cont'
             and type(lease.get('settleGraceSeconds')) is int and lease['settleGraceSeconds']==900,'LEASE_CONTRACT_INVALID')
        targets=lease.get('targets')
        need(type(targets) is list and len(targets)==1 and type(targets[0]) is dict
             and targets[0].get('target')=='DYNAMIC:94' and type(targets[0].get('valid')) is bool,'LEASE_TARGET_INVALID')
        boot=lease.get('productBootId')
        need(type(boot) is str and re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',boot) is not None,'PRODUCT_BOOT_INVALID')
        need(before==w.info('autotrader-backend-1') and before.get('running') is True
             and before.get('restarts')==0,'BACKEND_CHANGED_DURING_READ')
        need(re.fullmatch('[0-9a-f]{40}',source) is not None
             and re.fullmatch('sha256:[0-9a-f]{64}',before.get('image','')) is not None,'PRODUCT_IDENTITY_INVALID')
        return dict(db,batch=self.batch,source_sha=source,image_sha=before['image'],review_pin=values[0],
                    product_boot=boot,lease_valid=targets[0]['valid'],lease_contract_ok=True,
                    lease_observed_epoch=observed,db_read_ok=True,lease_read_ok=True)
