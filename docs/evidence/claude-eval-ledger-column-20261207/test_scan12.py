import pathlib,sys,unittest
H=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(H));sys.path.insert(0,str(H.parent/'claude-r7-followup-20261204'/'scan-read11'))
import scan12 as s, scan11 as old
PFX='2026-12-07T01:00:00.000Z INFO c.c.a.s.DynamicTradingService - [Dynamic] SCANNING 완료: 진입 조건 없음 (id=94, 감시 %s개) — '
V11='HOLD=5 SELL=1 EMA200차단=2 RANGE차단=0 블랙스완차단=0 BTC급락차단=0 손실쿨다운차단=0 동일코인차단=0 WF미검증차단=0 캔들부족=3 캔들미갱신=1'
def line(body,w=20):return PFX%w+body
class Scan12(unittest.TestCase):
 def row(self,l,parser=s):k,r=(s.scan12_parse_line(l,94) if parser is s else old.scan11_parse_line(l,94));self.assertEqual(k,'ROW');return r
 def test_normal_12(self):
  r=self.row(line(V11+' 평가원장차단=4'));self.assertEqual(r['line_status'],'COMPLETE');self.assertEqual(r['metrics'][s.LEDGER],4)
  c=s.classify(r,'scan12/1');self.assertEqual((c['ledger_blocked'],c['hold'],c['buy_residual']),(4,5,4))
 def test_zero_ledger_is_real_zero(self):
  c=s.classify(self.row(line(V11+' 평가원장차단=0')),'scan12/1');self.assertEqual(c['ledger_blocked'],0)
 def test_missing_ledger_in_12_source_is_not_zero(self):
  r=self.row(line(V11));self.assertEqual(r['metric_defects'][s.LEDGER],'TRUNCATED');self.assertNotEqual(r['line_status'],'COMPLETE')
  c=s.classify(r,'scan12/1');self.assertEqual(c['ledger_blocked'],'TRUNCATED');self.assertIsNone(c['buy_residual'])
 def test_mid_line_missing(self):
  r=self.row(line(V11.replace('캔들미갱신=1','')+' 평가원장차단=4'));self.assertEqual(r['metric_defects']['캔들미갱신'],'MISSING');self.assertEqual(r['line_status'],'DEFECT')
 def test_duplicate_ledger(self):
  r=self.row(line(V11+' 평가원장차단=4 평가원장차단=4'));self.assertEqual(r['metric_defects'][s.LEDGER],'DUPLICATE')
  self.assertEqual(s.classify(r,'scan12/1')['ledger_blocked'],'DUPLICATE')
 def test_truncated_name_and_empty_value(self):
  self.assertEqual(self.row(line(V11+' 평가원'))['metric_defects'][s.LEDGER],'TRUNCATED')
  self.assertEqual(self.row(line(V11+' 평가원장차단='))['metric_defects'][s.LEDGER],'INVALID')  # scan11 끝 칸 규칙과 동일: 칸 수가 다 차면 빈 값은 INVALID(0 아님)
 def test_null_and_invalid(self):
  self.assertEqual(self.row(line(V11+' 평가원장차단=null'))['metric_defects'][s.LEDGER],'NULL')
  self.assertEqual(self.row(line(V11+' 평가원장차단=-1'))['metric_defects'][s.LEDGER],'INVALID')
 def test_counts_exceed_watched(self):
  c=s.classify(self.row(line(V11+' 평가원장차단=9',w=20)),'scan12/1');self.assertIsNone(c['buy_residual']);self.assertEqual(c['defects']['*'],'COUNTS_EXCEED_WATCHED')
 def test_past_11_output_preserved_and_not_filled(self):
  r=self.row(line(V11),old);self.assertEqual(r['line_status'],'COMPLETE');self.assertNotIn(s.LEDGER,r['metrics'])
  c=s.classify(r,'scan11/1');self.assertEqual(c['ledger_blocked'],'NOT_COLLECTED');self.assertEqual(c['buy_residual'],8)
 def test_old_parser_rejects_new_line_instead_of_zero(self):
  r=self.row(line(V11+' 평가원장차단=4'),old);self.assertEqual(r['line_status'],'DEFECT');self.assertEqual(r['unknown_tokens'],[s.LEDGER])
 def test_collect_counts(self):
  out=s.scan12_collect([line(V11+' 평가원장차단=1'),line(V11),'x DynamicTradingService - [Dynamic] SCANNING 완료: 진입 조건 없음 (id=95, 감시 1개)','noise'],94)
  self.assertEqual(out['scan_collection']['counts'],{'lines_matched':3,'COMPLETE':1,'PARTIAL_LINE':1,'DEFECT':0,'other_session_lines':1,'unparsed_scan_lines':0})
if __name__=='__main__':unittest.main(verbosity=2)
