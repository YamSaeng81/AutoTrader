import copy, json, pathlib, runpy, types, unittest
from unittest.mock import Mock
M=runpy.run_path(str(pathlib.Path(__file__).with_name('facts_reader.py')))

class FactsTest(unittest.TestCase):
    def setUp(self):
        self.db=dict(db_epoch='1796364000.123456',session_status='RUNNING',session_mode='REAL',
                     started_epoch='1796182967.594155',order_ids=[10,20],open_positions=0,
                     closing_positions=0,pending_orders=0,unsettled=0,cleanup_pending=0)
        self.lease=dict(enabled=True,configValid=True,configProblem=None,ttlMaxSeconds=90,
                        holder='pair94-cont',settleGraceSeconds=900,
                        productBootId='0c8b0dc9-ef86-4748-91aa-67adf8e80a13',
                        targets=[dict(target='DYNAMIC:94',valid=False)])
        self.env=['API_AUTH_TOKEN=DO_NOT_EMIT','TRADING_SUPERVISIONLEASE_REVIEWPIN='+'a'*64]
        self.identity=dict(image='sha256:'+'b'*64,running=True,restarts=0,started='fixed')
        self.worker=types.SimpleNamespace(info=Mock(side_effect=lambda _:copy.deepcopy(self.identity)),
            run=Mock(side_effect=self.command),get=Mock(side_effect=lambda _:copy.deepcopy(self.lease)),
            m=types.SimpleNamespace(sql_query=Mock(side_effect=lambda _:json.dumps(self.db).encode())))
    def command(self,args):
        if args==['git','rev-parse','HEAD']:return ('c'*40+'\n').encode()
        self.assertEqual(args,['docker','inspect','--format','{{json .Config.Env}}','autotrader-backend-1'])
        return json.dumps(self.env).encode()
    def read(self):return M['FactsReader'](self.worker,'previous-batch',clock=lambda:1796364001)()
    def test_valid_inactive_lease_is_read_only(self):
        v=self.read();self.assertIs(v['lease_valid'],False)
        self.assertNotIn('DO_NOT_EMIT',json.dumps(v));self.worker.get.assert_called_once_with('trading/supervision-lease')
        self.worker.m.sql_query.assert_called_once_with(M['SQL'])
    def test_valid_lease_is_not_downgraded_to_absent(self):
        self.lease['targets'][0]['valid']=True;self.assertIs(self.read()['lease_valid'],True)
    def test_counts_missing_null_boolean_negative_rejected(self):
        for key in ('open_positions','closing_positions','pending_orders','unsettled','cleanup_pending'):
            for value in (None,True,-1,'0'):
                with self.subTest(key=key,value=value):
                    old=self.db[key];self.db[key]=value
                    with self.assertRaises(ValueError):self.read()
                    self.db[key]=old
    def test_duplicate_json_refused(self):
        self.worker.m.sql_query.side_effect=lambda _:'{"pending_orders":0,"pending_orders":1}'
        with self.assertRaises(ValueError):self.read()
    def test_db_error_refused(self):
        self.worker.m.sql_query.side_effect=RuntimeError('read failed')
        with self.assertRaises(RuntimeError):self.read()
        self.worker.get.assert_not_called()
    def test_missing_unknown_session_refused(self):
        for status,mode in ((None,'REAL'),('RUNNING',None),('STOPPED','REAL'),('RUNNING','PAPER')):
            self.db.update(session_status=status,session_mode=mode)
            with self.assertRaises(ValueError):self.read()
    def test_order_ids_refused(self):
        for ids in (None,[True],[2,1],[1,1],[-1]):
            self.db['order_ids']=ids
            with self.assertRaises(ValueError):self.read()
    def test_time_missing_or_invalid_refused(self):
        for key in ('db_epoch','started_epoch'):
            for value in (None,1796364000,'NaN','1796.1234567'):
                old=self.db[key];self.db[key]=value
                with self.assertRaises(ValueError):self.read()
                self.db[key]=old
    def test_invalid_lease_contract_refused(self):
        for key,value in (('enabled',False),('configValid',False),('holder','other'),('ttlMaxSeconds',True),('settleGraceSeconds',0),('productBootId','x')):
            old=self.lease[key];self.lease[key]=value
            with self.assertRaises(ValueError):self.read()
            self.lease[key]=old
    def test_unknown_duplicate_missing_target_refused(self):
        for targets in ([],[{}],[dict(target='DYNAMIC:94',valid=None)],[dict(target='DYNAMIC:94',valid=False)]*2):
            self.lease['targets']=targets
            with self.assertRaises(ValueError):self.read()
    def test_changed_container_refused(self):
        self.worker.info.side_effect=[self.identity,dict(self.identity,started='new')]
        with self.assertRaises(ValueError):self.read()
    def test_pin_missing_duplicate_refused(self):
        for env in ([],['TRADING_SUPERVISIONLEASE_REVIEWPIN=x'],self.env+self.env):
            self.env=env
            with self.assertRaises(ValueError):self.read()

if __name__=='__main__':unittest.main(verbosity=2)
