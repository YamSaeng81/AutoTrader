"""Claude probes @ 41ce5032. File-only, no network."""
import os, pathlib, tempfile, unittest, json
from unittest import mock
import claim_once as c, offline_gate as g
from test_claim import bundle
class P(unittest.TestCase):
    def test_C1_fixed_parent_long_path_ok(self):
        d=pathlib.Path(tempfile.mkdtemp()).resolve(); self.assertEqual(g.fixed_parent(d,d),d)
    def test_C2_mismatch_refused(self):
        d=pathlib.Path(tempfile.mkdtemp()).resolve()
        with self.assertRaises(g.Refused): g.fixed_parent(d,d.parent)
    def test_Q4_short_83_path_refused(self):
        t=os.environ.get('TEMP',''); p=pathlib.Path(t)
        if '~' not in t: self.skipTest('no 8.3 TEMP')
        try: r=g.fixed_parent(p,p)
        except g.Refused as e: r='Refused:'+str(e)
        print('Q4',t,r); self.assertTrue(str(r).startswith('Refused'))
    def test_Q5_mkdir_permission_unclassified(self):
        r,a=bundle(); d=tempfile.mkdtemp()
        with mock.patch.object(pathlib.Path,'mkdir',side_effect=PermissionError('x')):
            try: c.claim_once(d,r,a,lambda x:True,lambda:'1796182967.5'); res='ACCEPT'
            except c.Refused as e: res='Refused:'+type(e).__name__
            except Exception as e: res='RAW:'+type(e).__name__
        print('Q5',res); self.assertTrue(res.startswith('RAW'))
    def test_Q6_baseexception_leaves_unclassified(self):
        r,a=bundle(); d=tempfile.mkdtemp()
        def gate(x): raise KeyboardInterrupt
        try: c.check_live(*c.validate(r,a),gate,lambda:json.loads(a)['approved_at_epoch'])
        except KeyboardInterrupt: res='RAW:KeyboardInterrupt'
        except Exception as e: res=type(e).__name__
        print('Q6',res); self.assertEqual(res,'RAW:KeyboardInterrupt')
if __name__=='__main__':unittest.main(verbosity=2)
