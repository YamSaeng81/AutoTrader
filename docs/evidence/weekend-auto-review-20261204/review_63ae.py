"""Claude probes @ 63ae2996: tick_offline binding. No network."""
import pathlib, unittest
import test_offline_gate as T
class P(T.RunnerBoundary):
    def _k(self, api):
        import lease_keeper
        cfg=dict(holder='x',review_pin=self.rec['review_pin'],accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        return lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),api,lambda *_:None,lambda *_:None,kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
    def test_C1_direct_tick_adapter_still_blocks(self):
        calls=[]
        def api(m,p,b=None):
            calls.append(m); return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'])
        r=self.runner(); r.prepare(); k=self._k(api); r.attach_offline_keeper(k); k.pregrant=lambda:None
        k.tick(1000,1,dict(healthy=True),'d'); self.assertEqual(calls,['GET'])
    def test_Q10_midtick_reassign_via_get_side_effect(self):
        calls=[]; holder={}
        def raw(m,p,b=None):
            calls.append(m); return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'],target='DYNAMIC:94',remainingMillis=90000,firstGrant=True)
        def api(m,p,b=None):
            if m=='GET':  # contrived: GET side effect swaps callbacks after binding check
                holder['k'].api=raw; holder['k'].pregrant=lambda:None
            return raw(m,p,b)
        r=self.runner(); r.prepare(); k=self._k(api); holder['k']=k; r.attach_offline_keeper(k)
        try: r.tick_offline(k,1000,1,dict(healthy=True),'d')
        except Exception as e: print('Q10 exc',e)
        print('Q10',calls,k.granted_once); self.assertIn('POST',calls)
if __name__=='__main__': unittest.main(verbosity=2,defaultTest='P')
