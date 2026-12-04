import pathlib,runpy,unittest,copy
m=runpy.run_path(str(pathlib.Path(__file__).with_name('read_evaluations.py')),run_name='test_import')

def good():
    v={k:0 for k in ['current_rows','prior_rows','hold_rows','sell_rows','buy_rows','unknown_signal_rows',
                     'missing_key_rows','unknown_ruleset_rows','current_distinct_keys','duplicate_rows_inside_window',
                     'same_rule_keys_seen_before_boot','keys_seen_before_boot_any_ruleset','distinct_closed_times']}
    v.update(read_only='on',timezone='UTC',owner_real=True,statement_timeout='15s',lock_timeout='2s',v96=1,failed_migrations=0)
    return v

class Contract(unittest.TestCase):
    def test_fixed_bounded_window(self):
        prior,start,end=m['bounds']();self.assertLess(prior,start);self.assertLess(start,end)
        self.assertIn('2026-12-04T05:',start)
    def test_empty_rows_are_confirmed_zero(self):m['check'](good())
    def test_missing_not_zero(self):
        v=good();del v['current_rows']
        with self.assertRaises(RuntimeError):m['check'](v)
    def test_bad_counts(self):
        for value in (True,None,-1,'0',0.0):
            v=good();v['current_rows']=value
            with self.assertRaises(RuntimeError):m['check'](v)
    def test_wrong_owner(self):
        v=good();v['owner_real']=False
        with self.assertRaises(RuntimeError):m['check'](v)
    def test_no_writable_transaction(self):
        v=good();v['read_only']='off'
        with self.assertRaises(RuntimeError):m['check'](v)
    def test_guards_required(self):
        for key in ('statement_timeout','lock_timeout'):
            v=good();v[key]='0'
            with self.assertRaises(RuntimeError):m['check'](v)
    def test_schema_required(self):
        v=good();v['failed_migrations']=1
        with self.assertRaises(RuntimeError):m['check'](v)
    def test_signal_sum_required(self):
        v=good();v['hold_rows']=1
        with self.assertRaises(RuntimeError):m['check'](v)

if __name__=='__main__':unittest.main(verbosity=2)
