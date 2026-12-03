import ast,datetime as dt,pathlib,re,subprocess,types,unittest
R=pathlib.Path(__file__).resolve().parent
nodes=[n for n in ast.parse((R/'day_observer.py').read_bytes()).body if isinstance(n,ast.FunctionDef) and n.name in ('timestamp','input_logs')]
g={'dt':dt,'re':re,'subprocess':types.SimpleNamespace()};exec(compile(ast.Module(body=nodes,type_ignores=[]),'<exact-day-input-parser>','exec'),g)
def parse(lines,rc=0):
    g['subprocess'].run=lambda *a,**k:types.SimpleNamespace(returncode=rc,stdout=('\n'.join(lines)).encode(),stderr=b'')
    return g['input_logs']({'started':'2026-12-02T07:32:11.200007691Z'})
class Day(unittest.TestCase):
    def test_nanosecond_timestamp(self):self.assertEqual(g['timestamp']('2026-12-02T07:32:11.200007691Z'),g['timestamp']('2026-12-02T07:32:11.200007Z'))
    def test_multi_market_recovery_kept_separate(self):
        prefix='2026-12-02T07:32:12.000000001Z INFO CandleFreshnessGuard - [캔들 최신성] '
        v=parse([prefix+'KRW-BLEND:H1 판정 불가',prefix+'KRW-NIL:H1 판정 불가',prefix.replace('12.','13.')+'KRW-BLEND:H1 판정 재개'])
        self.assertTrue(v['history_complete_by_start_check']);self.assertEqual(v['items']['KRW-BLEND:H1']['state'],'RECOVERED_AT_LAST_LOG');self.assertEqual(v['items']['KRW-NIL:H1']['state'],'OPEN_AT_LAST_LOG')
    def test_missing_history_is_explicit(self):self.assertFalse(parse(['2026-12-03T01:00:00Z INFO later'])['history_complete_by_start_check'])
    def test_read_failure_is_not_zero(self):
        with self.assertRaisesRegex(RuntimeError,'INPUT_LOG_READ_FAILED'):parse([],1)
    def test_btc_guard_separate(self):
        v=parse(['2026-12-02T07:32:12Z ERROR CandleFreshnessGuard - [캔들 최신성] BTC 급락 관문 H1 판정 불가'])
        self.assertEqual(v['items']['BTC_GATE:H1']['state'],'OPEN_AT_LAST_LOG')
if __name__=='__main__':unittest.main(verbosity=2)
