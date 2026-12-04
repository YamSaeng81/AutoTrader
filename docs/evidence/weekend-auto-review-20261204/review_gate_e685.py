"""Claude independent probes for offline_gate @ e685b234. Reuses Codex fixture setUp; no network/process."""
import json, pathlib, unittest
import test_offline_gate as T
G = T.gate

class Probe(T.Integrated):
    def _edit(self, rel, fn):
        p = self.f.dir/self.rec['predecessor']/rel
        p.write_bytes(fn(p.read_bytes())); self.rebind()
    # control: baseline accepted
    def test_C0_baseline_accepts(self):
        self.assertTrue(self.gate(self.rec))
    # Q1 pid.txt lenient int(): whitespace / sign / underscore
    def test_Q1_pidtxt_noncanonical(self):
        orig = (self.f.dir/self.rec['predecessor']/'pid.txt').read_bytes()
        res = {}
        for v in (b' %s\n', b'+%s', b'0%s'):
            self._edit('pid.txt', lambda _: v % orig.strip())
            try: res[v]=self.gate(self.rec)
            except G.Refused as e: res[v]='Refused:'+str(e)
        print('Q1', res)
        self.assertTrue(any(r is True for r in res.values()), 'expected lenient accept (counterexample)')
    # Q2 phase pid as JSON float/bool equal by value
    def test_Q2_phase_pid_float(self):
        def f(b):
            d=json.loads(b); d['observer_pid']=float(d['observer_pid']); return json.dumps(d).encode()
        self._edit('01-DYNAMIC-94/phase.json', f)
        try: r=self.gate(self.rec)
        except G.Refused as e: r='Refused:'+str(e)
        print('Q2', r); self.assertIs(r, True)
    # Q3 malformed hold 'at' escapes as non-Refused exception
    def test_Q3_hold_at_malformed_exception_class(self):
        for n in ('hold.json','error.json'):
            def f(b):
                d=json.loads(b); d['at']='not-a-time'; return json.dumps(d).encode()
            self._edit('01-DYNAMIC-94/observer-output/'+n, f)
        try: self.gate(self.rec); r='ACCEPTED'
        except G.Refused as e: r='Refused:'+str(e)
        except Exception as e: r='NON_REFUSED:'+type(e).__name__
        print('Q3', r); self.assertTrue(r.startswith('NON_REFUSED'))
    # Q4 error.json semantic equal but numerically re-spelled sid via Decimal? sid int-checked -> control
    def test_C4_error_sid_float_rejected(self):
        def f(b):
            d=json.loads(b); d['sid']=94.0; return json.dumps(d).encode()
        self._edit('01-DYNAMIC-94/observer-output/error.json', f)
        with self.assertRaises(G.Refused): self.gate(self.rec)

if __name__=='__main__': unittest.main(verbosity=2, defaultTest='Probe')
