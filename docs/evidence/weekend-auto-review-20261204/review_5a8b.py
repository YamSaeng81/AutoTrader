"""Claude probes @ 5a8b5160: read-only adapter evidence semantics. No network."""
import pathlib, json, unittest
import test_offline_gate as T
class P(T.RunnerBoundary):
    def _k(self):
        import lease_keeper
        calls=[]
        def api(m,p,b=None):
            calls.append(m)
            if m!='GET': raise AssertionError('UNEXPECTED_POST')
            return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'])
        cfg=dict(holder='x',review_pin=self.rec['review_pin'],accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        self.out=pathlib.Path(self.tmp.name)/'kout'; self.out.mkdir()
        lines=[]
        k=lease_keeper.Keeper(cfg,self.out,api,lambda *_:None,lambda p,e:lines.append(e),kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        return k,calls,lines
    def test_C1_falsy_blocked_no_real_post(self):
        r=self.runner(); r.prepare(); k,calls,_=self._k(); r.attach_offline_keeper(k); k.pregrant=lambda:None
        k.tick(1000,1,dict(healthy=True),'d'); self.assertNotIn('POST',calls)
    def test_Q8_blocked_write_recorded_as_post_called_not_halted(self):
        r=self.runner(); r.prepare(); k,calls,lines=self._k(); r.attach_offline_keeper(k); k.pregrant=lambda:None
        e=k.tick(1000,1,dict(healthy=True),'d')
        print('Q8',e['code'],e['api_post_called'],e['action'],k.halted,[l.get('alert') for l in lines if 'alert' in l])
        self.assertTrue(e['api_post_called']); self.assertIsNone(k.halted)
    def test_Q9_reassign_api_after_attach_bypasses(self):
        r=self.runner(); r.prepare(); k,calls,_=self._k(); orig=k.api; r.attach_offline_keeper(k)
        k.api=orig; k.pregrant=lambda:None
        try: k.tick(1000,1,dict(healthy=True),'d')
        except Exception: pass
        print('Q9',calls); self.assertIn('POST',calls)
if __name__=='__main__': unittest.main(verbosity=2,defaultTest='P')
