"""New file-only boundary: broker change during unsettled DB interval must defer."""
import importlib.util,json,pathlib,socket,subprocess,tempfile,urllib.request
ROOT=pathlib.Path(__file__).resolve().parent
SRC=ROOT.parent/'dynamic94-continuous-20261201'
import sys
sys.path.insert(0,str(SRC))
import cont_monitor as cm
def forbidden(*a,**k):raise AssertionError('EXTERNAL_CALL_FORBIDDEN')
socket.create_connection=urllib.request.urlopen=subprocess.run=subprocess.Popen=forbidden
before=dict(krw=dict(balance='10000',locked='0'),holdings={},orders=[],quiescent=True)
# Account SOL has arrived, DB position/order accounting is not yet visible/stable.
after=dict(krw=dict(balance='4500',locked='0'),holdings={'SOL':dict(balance='1',locked='0')},orders=[],quiescent=False,live203_open_btc=cm.D(0),snapshot={'target':{'positions':[]}})
cm.capture_once=lambda since:after
with tempfile.TemporaryDirectory() as tmp:
    p=pathlib.Path(tmp);(p/'baseline.json').write_text(json.dumps(before))
    result=cm.reconcile_now(p,{'since_iso':'2026-12-02T00:00:00Z'})
    verdict=cm.pl.MISMATCH if cm.pl.MISMATCH in [result[k] for k in ('cash','krw_locked','btc_vs_live203','other_holdings')] else cm.pl.DEFERRED
out=dict(expected='DEFERRED',actual=verdict,result=result,external_calls=0,case='broker_change_before_db_settled')
(ROOT/'rotation-repro.json').write_text(json.dumps(out,indent=2,default=str),encoding='utf-8')
print(json.dumps(out,default=str))
