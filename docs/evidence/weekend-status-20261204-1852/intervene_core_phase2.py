"""Fix the actual HOLD contract and grant evidence in the paused offline candidate."""
import pathlib,subprocess,sys,json,datetime
R=pathlib.Path(__file__).resolve().parent
W=pathlib.Path('C:/Users/SangJoon_Lee/orca/workspaces/crypto-auto-trader/catwk-core-1204')
P=W/'docs/evidence/maintenance-claim-candidate-20261204'
assert subprocess.check_output(['git','branch','--show-current'],cwd=W).decode().strip()=='YamSaeng81/catwk-core-1204'
for n in ['offline_gate.py','test_offline_gate.py']:(R/(n+'.before-root')).write_bytes((P/n).read_bytes())
p=P/'offline_gate.py';s=p.read_text(encoding='utf-8')
s=s.replace("{'kernel_boot', 'session_status', 'order_ids', 'predecessor_runner_pid',", "{'kernel_boot', 'session_status', 'session_mode', 'order_ids', 'predecessor_runner_pid',")
s=s.replace("require(expected['session_status'] == 'RUNNING' and type(expected['order_ids']) is list,", "require(expected['session_status'] == 'RUNNING' and expected['session_mode'] == 'REAL' and type(expected['order_ids']) is list,")
old="and read(out / 'error.json') == raw, 'CURRENT_HOLD_UNVERIFIED')"
assert s.count(old)==1
s=s.replace(old,"and strict_json(read(out / 'error.json')) == hold\n                and strict_json(read(out / 'error.json'))['stop_sent_by_this_monitor'] is False\n                and type(strict_json(read(out / 'error.json'))['sid']) is int, 'CURRENT_HOLD_UNVERIFIED')")
old="phase == {'phase': 'OBSERVING', 'observer_pid': state['predecessor_observer_pid'],\n                              'watchdog_pid': state['predecessor_watchdog_pid']}"
assert s.count(old)==1
s=s.replace(old,"set(phase) == {'phase', 'observer_pid', 'watchdog_pid'}\n                and phase['phase'] in ('ADMITTING', 'OBSERVING')\n                and phase['observer_pid'] == state['predecessor_observer_pid']\n                and phase['watchdog_pid'] == state['predecessor_watchdog_pid']")
needle="        held = tr.aware_epoch(hold['at'])\n"
assert s.count(needle)==1
extra="""        grant = strict_json(read(out / 'lease-granted.json'))
        require(isinstance(grant,dict) and set(grant)=={'at','first_grant','product_boot_id','target','ttl_seconds'}
                and grant['first_grant'] is True and grant['target']=='DYNAMIC:94'
                and type(grant['ttl_seconds']) is int and grant['ttl_seconds']==90
                and grant['product_boot_id']==rec['prior_boot'], 'PREVIOUS_FIRST_GRANT_INVALID')
        try: granted_at=tr.exact_epoch(grant['at'])
        except (ValueError,TypeError) as exc: raise Refused('PREVIOUS_FIRST_GRANT_TIME_INVALID') from exc
        consumed=strict_json(read(pred / tr.CONSUMED))
        require(tr.aware_epoch(consumed['at']) <= granted_at <= held, 'PREVIOUS_FIRST_GRANT_TIME_UNLINKED')
"""
s=s.replace(needle,needle+extra)
p.write_text(s,encoding='utf-8',newline='\n')
p=P/'test_offline_gate.py';s=p.read_text(encoding='utf-8')
s=s.replace("self.expected = dict(kernel_boot='synthetic-kernel', session_status='RUNNING',", "self.expected = dict(kernel_boot='synthetic-kernel', session_status='RUNNING', session_mode='REAL',")
extra="""    def rebind(self):
        self.gate.manifest = {p.relative_to(self.f.dir).as_posix(): gate.digest(p.read_bytes())
                              for p in self.f.dir.rglob('*') if p.is_file()}
        self.rec['previous_evidence_sha256']=gate.digest(json.dumps(self.gate.manifest,sort_keys=True,separators=(',',':')).encode())

    def test_root_admitting_with_proven_grant(self):
        p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/phase.json'
        d=json.loads(p.read_bytes());d['phase']='ADMITTING';p.write_bytes(json.dumps(d).encode());self.rebind()
        self.assertTrue(self.gate(self.rec))

    def test_root_missing_or_corrupt_first_grant(self):
        p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/observer-output/lease-granted.json'
        original=p.read_bytes()
        for key,value in [('first_grant',False),('product_boot_id','wrong'),('target','DYNAMIC:203'),('ttl_seconds',True)]:
            d=json.loads(original);d[key]=value;p.write_bytes(json.dumps(d).encode());self.rebind()
            with self.subTest(key=key), self.assertRaises(gate.Refused):self.gate(self.rec)
        p.unlink();self.rebind()
        with self.assertRaises(gate.Refused):self.gate(self.rec)

    def test_root_error_boolean_zero_rejected(self):
        p=self.f.dir/self.rec['predecessor']/'01-DYNAMIC-94/observer-output/error.json'
        d=json.loads(p.read_bytes());d['stop_sent_by_this_monitor']=0;p.write_bytes(json.dumps(d).encode());self.rebind()
        with self.assertRaisesRegex(gate.Refused,'CURRENT_HOLD_UNVERIFIED'):self.gate(self.rec)

    def test_root_mode_unknown_or_paper_rejected(self):
        for mode in (None,'PAPER','UNKNOWN'):
            self.state['session_mode']=mode
            with self.assertRaises(gate.Refused):self.gate(self.rec)

"""
assert s.count("if __name__ == '__main__':")==1
s=s.replace("if __name__ == '__main__':",extra+"if __name__ == '__main__':")
p.write_text(s,encoding='utf-8',newline='\n')
results=[]
for n in ['test_claim.py','test_offline_gate.py']:
    p=subprocess.run([sys.executable,'-I','-B','-X','utf8',n],cwd=P,capture_output=True,timeout=90)
    (R/('root-phase2-'+n+'.txt')).write_bytes(p.stdout+p.stderr)
    results.append({'test':n,'rc':p.returncode,'tail':(p.stdout+p.stderr).decode('utf-8','replace')[-250:]})
(R/'phase2-results.json').write_text(json.dumps({'at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tests':results,'production_calls':0},indent=1))
print(json.dumps(results));raise SystemExit(any(r['rc'] for r in results))
