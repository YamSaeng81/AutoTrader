import hashlib
import importlib.util
import json
import pathlib
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('collector', pathlib.Path(__file__).with_name('collector.py'))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class Boundaries(unittest.TestCase):
    def test_report_copy_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = pathlib.Path(tmp);s = r/'source';s.mkdir();o=r/'out';o.mkdir()
            names=['20261129-2200.txt','20261129-2200.txt.msg','20261129-2200.txt.raw','last_send','20261129-2200.txt.log.gz']
            for name in names:(s/name).write_bytes(b'fixture\r\n')
            v=c.report_capture(o,s)
            self.assertEqual(v['status'],'CAPTURED_NOT_ADJUDICATED')
            for name in names[:-1]:self.assertEqual((o/'n03-20261129-2200'/name).read_bytes(),b'fixture\r\n')
            self.assertFalse((o/'n03-20261129-2200'/names[-1]).exists())

    def test_missing_report_is_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=pathlib.Path(tmp);s=r/'source';s.mkdir()
            self.assertFalse(c.stage(r,'report',lambda:c.report_capture(r,s)))
            self.assertFalse((r/'report.json').exists())
            self.assertEqual(c.load(r/'report-error.json')['status'],'FAILED')

    def test_empty_report_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=pathlib.Path(tmp);s=r/'source';s.mkdir();(s/'20261129-2200.txt').write_bytes(b'')
            with self.assertRaisesRegex(RuntimeError,'REPORT_FILE_EMPTY'):c.report_capture(r,s)

    def test_trial_failure_precedes_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=pathlib.Path(tmp)
            c.write(r,'final.json',{'status':'COMPLETE'});c.write(r,'error.json',{'status':'ERROR'})
            self.assertEqual(c.trial_result(r)['status'],'TRIAL_ERROR')

    def test_absent_terminal_is_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:self.assertIsNone(c.trial_result(pathlib.Path(tmp)))

    def test_trial_incomplete_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=pathlib.Path(tmp);c.write(r,'final.json',{'status':'INCOMPLETE'})
            self.assertEqual(c.trial_result(r)['trial_status'],'INCOMPLETE')

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=pathlib.Path(tmp);c.write(r,'result.json',{'x':1})
            with self.assertRaisesRegex(RuntimeError,'OUTPUT_EXISTS'):c.write(r,'result.json',{'x':2})
            self.assertEqual(c.load(r/'result.json'),{'x':1})

    def test_fixed_clock_order(self):
        self.assertLess(c.REPORT_AT,c.RESULT_DEADLINE)
        self.assertLess(c.RESULT_DEADLINE,c.MORNING_AT)
        self.assertLess(c.MORNING_AT,c.END_AT)
        self.assertEqual(c.dt.datetime.fromtimestamp(c.MORNING_AT,c.dt.timezone(c.dt.timedelta(hours=9))).strftime('%m-%d %H:%M'),'11-30 07:55')


if __name__=='__main__':unittest.main()
