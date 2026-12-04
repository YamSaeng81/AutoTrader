"""Root repair of the paused, idle weekend core checkout only."""
import hashlib,json,pathlib,subprocess,sys,datetime
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/catwk-core-1204')
P=W/'docs/evidence/maintenance-claim-candidate-20261204'
branch=subprocess.check_output(['git','branch','--show-current'],cwd=W).decode().strip()
assert branch=='YamSaeng81/catwk-core-1204'
source=P/'claim_once.py';before=source.read_bytes()
fixed=subprocess.check_output(['git','show','25015467:docs/evidence/maintenance-claim-candidate-20261204/claim_once.py'],cwd=W)
assert before==fixed,'SOURCE_ALREADY_CHANGED_REVIEW_FIRST'
s=before.decode('utf-8')
old='json.loads(raw,object_pairs_hook=pairs,parse_constant=reject)'
assert s.count(old)==1
s=s.replace(old,'json.loads(raw,object_pairs_hook=pairs,parse_constant=reject,parse_float=Decimal)')
s=s.replace('import hashlib,json,os,pathlib,re','import hashlib,json,os,pathlib,re\nimport datetime as dt')
old="if not isinstance(rec[k],str) or not re.fullmatch(r'pair94-cont-2026[0-9]{4}-r[0-9]{1,2}',rec[k]):"
assert s.count(old)==1
s=s.replace(old,"if not isinstance(rec[k],str) or not re.fullmatch(r'pair94-cont-2026[0-9]{4}-r[1-9][0-9]?',rec[k]):")
old="            raise Refused('BATCH_INVALID')\n    if rec['predecessor']==rec['successor']:"
assert s.count(old)==1
s=s.replace(old,"            raise Refused('BATCH_INVALID')\n        try:dt.datetime.strptime(rec[k].split('-')[2],'%Y%m%d')\n        except ValueError as exc:raise Refused('BATCH_DATE_INVALID') from exc\n    if rec['predecessor']==rec['successor']:")
source.write_bytes(s.encode('utf-8'))
test=P/'test_claim.py';t=test.read_text(encoding='utf-8')
extra="""    def test_root_json_epoch_preserves_decimal(self):
        from decimal import Decimal
        obj=m['strict_json'](b'{"epoch":1796182967.594155}')
        self.assertIsInstance(obj['epoch'],Decimal)
        self.assertEqual(obj['epoch'],Decimal('1796182967.594155'))
    def test_root_leading_zero_batch_rejected(self):
        for batch in ('pair94-cont-20261204-r01','pair94-cont-20261204-r0','pair94-cont-20261204-r00'):
            r,a=bundle(predecessor=batch)
            with self.assertRaisesRegex(Refused,'BATCH_INVALID'):self.call(r,a)
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])
    def test_root_impossible_batch_date_rejected(self):
        for day in ('20261399','20260230','20260001','20261200'):
            r,a=bundle(predecessor='pair94-cont-'+day+'-r1')
            with self.assertRaisesRegex(Refused,'BATCH_DATE_INVALID'):self.call(r,a)
        self.assertEqual(list(self.root.glob('CLAIM-*')),[])

"""
assert t.count("if __name__=='__main__':")==1
test.write_text(t.replace("if __name__=='__main__':",extra+"if __name__=='__main__':"),encoding='utf-8',newline='\n')
results=[]
for name in ('test_claim.py','test_offline_gate.py'):
    p=subprocess.run([sys.executable,'-I','-B','-X','utf8',name],cwd=P,capture_output=True,timeout=90)
    (R/('root-'+name+'.txt')).write_bytes(p.stdout+p.stderr)
    results.append({'test':name,'rc':p.returncode,'tail':(p.stdout+p.stderr).decode('utf-8','replace')[-300:]})
report={'at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'branch':branch,
        'source_before_sha256':hashlib.sha256(before).hexdigest(),'source_after_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'repairs':['preserve JSON decimal epoch','reject leading-zero batch revisions','validate batch calendar dates'],
        'tests':results,'production_calls':0}
(R/'core-intervention.json').write_text(json.dumps(report,indent=1),encoding='utf-8')
print(json.dumps(report));raise SystemExit(any(v['rc']!=0 for v in results))
