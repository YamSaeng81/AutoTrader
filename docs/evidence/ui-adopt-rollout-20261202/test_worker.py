"""Local pure-boundary tests, no production imports/commands."""
import ast,pathlib,re,copy,json,unittest
R=pathlib.Path(__file__).resolve().parent
tree=ast.parse((R/'ui_worker.py').read_bytes())
keep={'patched_env','config_without_pin','safe'}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep]
g={'re':re,'copy':copy,'OLDPIN':'a'*64,'PIN':'b'*64,'EXPECTED':{'state':'safe'}}
exec(compile(ast.Module(body=nodes,type_ignores=[]),'<pure-worker-boundaries>','exec'),g)
class Boundaries(unittest.TestCase):
    def test_only_pin_changes(self):
        raw=b'SECRET=private\nSUPERVISION_LEASE_REVIEW_PIN='+b'a'*64+b'\nOTHER=value\n'
        self.assertEqual(g['patched_env'](raw),raw.replace(b'a'*64,b'b'*64))
    def test_crlf_preserved(self):
        raw=b'X=1\r\nSUPERVISION_LEASE_REVIEW_PIN='+b'a'*64+b'\r\n'
        self.assertEqual(g['patched_env'](raw),raw.replace(b'a'*64,b'b'*64))
    def test_duplicate_rejected(self):
        with self.assertRaises(RuntimeError):g['patched_env']((b'SUPERVISION_LEASE_REVIEW_PIN='+b'a'*64+b'\n')*2)
    def test_missing_or_wrong_pin_rejected(self):
        for raw in [b'X=1\n',b'SUPERVISION_LEASE_REVIEW_PIN=wrong\n']:
            with self.assertRaises(RuntimeError):g['patched_env'](raw)
    def test_unrelated_compose_preserved_and_detected(self):
        a={'services':{'backend':{'environment':{'TRADING_SUPERVISIONLEASE_REVIEWPIN':'old','other':'x'}}}}
        b=copy.deepcopy(a);b['services']['backend']['environment']['TRADING_SUPERVISIONLEASE_REVIEWPIN']='new'
        self.assertEqual(g['config_without_pin'](a),g['config_without_pin'](b))
        b['services']['backend']['environment']['other']='changed'
        self.assertNotEqual(g['config_without_pin'](a),g['config_without_pin'](b))
    def test_state_change_blocks_before_get(self):
        g['state']=lambda:{'state':'changed'}
        g['get']=lambda p:self.fail('No API call expected after state mismatch')
        with self.assertRaisesRegex(RuntimeError,'REAL_STATE_CHANGED'):g['safe']()
    def test_safe_also_checks_cap_and_lease(self):
        calls=[];g['state']=lambda:{'state':'safe'};g['get']=lambda p:p
        g['cap_check']=lambda v:calls.append(v);g['lease_check']=lambda v:calls.append(v)
        g['safe']();self.assertEqual(calls,['trading/trial-cost-cap','trading/supervision-lease'])
if __name__=='__main__':unittest.main(verbosity=2)
