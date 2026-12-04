"""A present defect marker cannot become a confirmed residual count."""
import pathlib,runpy,unittest,copy
R=pathlib.Path(__file__).resolve().parent
OLD=runpy.run_path(str(R.parent/'review-ops-next-20261204/segments_checked.py'))
NEW=runpy.run_path(str(R/'segments_checked_v2.py'))

def event(m,wd,status='COMPLETE',present=True):
    row={'at':'2026-12-04T14:30:00+09:00','watched':3,'line_status':status,
         'metrics':{k:int(k=='SELL') for k in m['SCAN11_FIELDS']}}
    if present:row['watched_defect']=copy.deepcopy(wd)
    return m['scan_rows11']({'dyn94_scans':[row]},'review')[0][0]

class Watched(unittest.TestCase):
    def test_original_counterexamples(self):
        for wd in (None,'',0,False,[],{}):
            e=event(OLD,wd)
            self.assertEqual(OLD['residual'](e,e.get('bad') or {}),2)
    def test_complete_row_rejected_for_present_marker(self):
        for wd in (None,'',0,False,[],{},'NULL','INVALID','TRUNCATED','WHAT'):
            e=event(NEW,wd)
            self.assertTrue(e['watched_invalid'])
            self.assertIn(NEW['ALL'],e['bad'])
            self.assertIsNone(NEW['residual'](e,e['bad']))
            self.assertIsNone(NEW['eval_state'](e,e['bad']))
    def test_defect_row_never_confirms_residual(self):
        for wd in (None,'',0,False,[],{},'INVALID'):
            for status in ('DEFECT','PARTIAL_LINE'):
                e=event(NEW,wd,status)
                self.assertTrue(e['watched_invalid'])
                self.assertIsNone(NEW['residual'](e,e.get('bad') or {}))
                # Existing independently known positive SELL remains known.
                self.assertIs(NEW['eval_state'](e,e.get('bad') or {}),True)
    def test_absent_marker_unchanged(self):
        self.assertEqual(event(OLD,None,present=False),event(NEW,None,present=False))

if __name__=='__main__':unittest.main(verbosity=2)
