"""Unknown parser evidence must not become a confirmed evaluation."""
import copy,pathlib,runpy,unittest
R=pathlib.Path(__file__).resolve().parent
OLD=runpy.run_path(str(R.parent/'claude-ops-next-20261204/cause-r9/segments.py'))
NEW=runpy.run_path(str(R/'segments_checked.py'))

def row(m):
    values={k:0 for k in m['SCAN11_FIELDS']}
    values[m['SCAN11_FIELDS'][0]]=1
    return dict(at='2026-12-04T14:30:00+09:00',watched=1,metrics=values,line_status='COMPLETE')

def event(m,changes):
    x=row(m);x.update(copy.deepcopy(changes))
    return m['scan_rows11']({'dyn94_scans':[x]},'review')[0][0]

class Evidence(unittest.TestCase):
    def test_unknown_defect_key(self):
        changes={'metric_defects':{'UNRECOGNIZED':'INVALID'}}
        old=event(OLD,changes);new=event(NEW,changes)
        self.assertNotIn('bad',old)
        self.assertIn(NEW['ALL'],new['bad'])
        self.assertIsNone(NEW['eval_state'](new,new['bad']))

    def test_unparsed_token(self):
        changes={'unknown_tokens':['unexpected=4'],'line_status':'DEFECT'}
        old=event(OLD,changes);new=event(NEW,changes)
        self.assertNotIn('bad',old)
        self.assertEqual(new['bad'],{NEW['ALL']:'UNKNOWN_TOKENS'})
        self.assertIsNone(NEW['eval_state'](new,new['bad']))

    def test_known_rows_unchanged(self):
        for changes in ({},{'metric_defects':{}},{'unknown_tokens':[]}):
            self.assertEqual(event(OLD,changes),event(NEW,changes))

    def test_malformed_unknown_tokens(self):
        for value in (None,0,False,'',{},[{}]):
            new=event(NEW,{'unknown_tokens':value})
            self.assertEqual(new['bad'],{NEW['ALL']:'UNKNOWN_TOKENS_INVALID'})

    def test_unhashable_defect_reason(self):
        for value in ([],{},None,0):
            new=event(NEW,{'metric_defects':{'HOLD':value}})
            self.assertEqual(new['bad'],{NEW['ALL']:'METRIC_DEFECTS_INVALID'})

if __name__=='__main__':unittest.main(verbosity=2)
