"""Exercise the exact reviewed remote classifier with synthetic log lines."""
import pathlib,sys,unittest
R=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(R));import review_input_alert as admission
ns={};exec(compile(admission.accept.policy,'<old-policy>','exec'),ns)
base=['12:00 ERROR c.c.exchange.upbit.UpbitRestClient - 404 Code not found '+m for m in ['KRW-BLAST','KRW-BONK','KRW-STORJ']]
line='12:00 ERROR c.c.api.service.CandleFreshnessGuard - KRW-BLEND:H1 판정 불가 (DYNAMIC) 결측 3칸(허용 2) 이 회차의 진입·캔들 기반 청산을 하지 않는다'
def classify(lines):
    g={'lines':lines,'ns':ns};exec(compile(admission.new,'<exact-remote-input-policy>','exec'),g);return g['log_policy']
class Admission(unittest.TestCase):
    def test_exact_alert_remains_open(self):
        v=classify(base+[line]);self.assertEqual(v['open_input_alert']['status'],'OPEN_REQUIRES_FOLLOWUP');self.assertEqual(v['total_error_count_including_open_input_alert'],4)
    def test_missing_alert_not_silently_accepted(self):
        with self.assertRaises(SystemExit):classify(base)
    def test_duplicate_input_error_rejected(self):
        with self.assertRaises(SystemExit):classify(base+[line,line])
    def test_different_market_rejected(self):
        with self.assertRaises(SystemExit):classify(base+[line.replace('BLEND','BTC')])
    def test_different_gap_rejected(self):
        with self.assertRaises(SystemExit):classify(base+[line.replace('3칸','4칸')])
    def test_unknown_error_rejected(self):
        with self.assertRaises(RuntimeError):classify(base+[line,'12:00 ERROR other.Logger - failure'])
    def test_other_freshness_reason_rejected(self):
        with self.assertRaises(SystemExit):classify(base+[line.replace('판정 불가 (DYNAMIC)','판정 불가 (LIVE)')])
if __name__=='__main__':unittest.main(verbosity=2)
