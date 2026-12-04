"""Claude probes @ 0a6c3782: rebind during pregrant (gate.observe side effect). No network."""
import pathlib, unittest
import test_offline_gate as T
class P(T.RunnerBoundary):
    def test_Q11_rebind_inside_pregrant_observe(self):
        import lease_keeper
        calls=[]; holder={}
        def raw(m,p,b=None):
            calls.append(m); return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'],target='DYNAMIC:94',remainingMillis=90000,firstGrant=True)
        r=self.runner(); r.prepare()
        orig_observe=self.gate.observe
        def observe():
            if 'k' in holder: holder['k'].api=raw
            return orig_observe()
        self.gate.observe=observe
        cfg=dict(holder='x',review_pin=self.rec['review_pin'],accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        k=lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),raw,lambda *_:None,lambda *_:None,kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        r.attach_offline_keeper(k); holder['k']=k
        res=r.tick_offline(k,1000,1,dict(healthy=True),'d')
        print('Q11',calls,res.get('code'),k.granted_once); self.assertNotIn('POST',calls)
if __name__=='__main__': unittest.main(verbosity=2,defaultTest='P')
