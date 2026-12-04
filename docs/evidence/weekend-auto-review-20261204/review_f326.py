"""Claude probes @ f326406c: keeper pregrant seam semantics. No network."""
import pathlib, unittest
import test_offline_gate as T
class P(T.RunnerBoundary):
    def _keeper(self, pre):
        import lease_keeper
        posts=[]
        def api(method,path,body=None):
            if method!='GET': posts.append(method); raise lease_keeper.lease_api.LeaseRejected('synthetic') if hasattr(lease_keeper.lease_api,'LeaseRejected') else AssertionError
            return dict(enabled=True,configValid=True,productBootId=self.rec['next_boot'])
        cfg=dict(holder='x',review_pin=self.rec['review_pin'],accepted_product_boot_id=self.rec['next_boot'],accepted_kernel_boot_id='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        k=lease_keeper.Keeper(cfg,pathlib.Path(self.tmp.name),api,lambda *_:None,lambda *_:None,kernel_boot=lambda:'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee')
        k.pregrant=pre; k.tick(1000,1,dict(healthy=True),'d'); return posts
    def test_C1_runner_string_blocks_post(self):
        r=self.runner(); r.prepare(); self.assertEqual(self._keeper(r.before_first_grant),[])
    def test_C2_preflight_refusal_blocks_post(self):
        r=self.runner(); r.prepare(); self.state['pending_orders']=1
        self.assertEqual(self._keeper(r.before_first_grant),[])
    def test_Q7_falsy_return_reaches_post(self):
        # keeper contract: falsy return == pass. A future runner returning None/'' after preflight would POST.
        r=self.runner(); r.prepare()
        def passing(): r.before_first_grant(); return None
        posts=self._keeper(passing); print('Q7',posts); self.assertEqual(posts,['POST'])
if __name__=='__main__':
    import unittest as u; u.main(verbosity=2,defaultTest='P')
