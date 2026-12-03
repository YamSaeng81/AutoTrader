"""Derive immutable r6 copy: known HOLD must survive audit-record failure. No production."""
import hashlib,json,pathlib,shutil,sys
R=pathlib.Path(__file__).resolve().parent
SRC=R.parent/'claude-execcheck-r5-20261203/adopt-r5';DST=R/'monitor-r6'
shutil.copytree(SRC,DST)
p=DST/'pair_monitor.py';text=p.read_text(encoding='utf-8')
a="""            record(out / 'stop-error.json', control_error(exc))
            held = server_hold(exc, 'STOP')
            if held:
                raise held from None              # 서버가 변경 없이 거절 — 재전송·비상 승격 없음"""
b="""            held = server_hold(exc, 'STOP')
            if held:
                # Known server HOLD is a control decision, independent of audit file success.
                try:
                    record(out / 'stop-error.json', control_error(exc))
                finally:
                    raise held from None
            record(out / 'stop-error.json', control_error(exc))"""
assert text.count(a)==1;text=text.replace(a,b)
a="""                record(out / 'emergency-stop-error.json', control_error(exc) if guard is not None else {'category': type(exc).__name__})
                held = server_hold(exc, 'EMERGENCY_STOP')
                if held:
                    raise held from None"""
b="""                held = server_hold(exc, 'EMERGENCY_STOP')
                if held:
                    try:
                        record(out / 'emergency-stop-error.json', control_error(exc))
                    finally:
                        raise held from None
                record(out / 'emergency-stop-error.json', control_error(exc) if guard is not None else {'category': type(exc).__name__})"""
assert text.count(a)==1;text=text.replace(a,b);p.write_text(text,encoding='utf-8',newline='\n')
p=DST/'cont_monitor.py';text=p.read_text(encoding='utf-8')
a="""        hold(cfg, out, h)
        raise Hold(h) from None"""
b="""        try:
            hold(cfg, out, h)
        finally:
            # A HOLD must never become observer-failure fallback if its record fails.
            raise Hold(h) from None"""
assert text.count(a)==1;text=text.replace(a,b);p.write_text(text,encoding='utf-8',newline='\n')
sys.path.insert(0,str(DST));import cont_runner as cr
manifest=cr.manifest_bytes(cr.policy_manifest(cr.cm.PRODUCT,{n:hashlib.sha256((DST/n).read_bytes()).hexdigest() for n in cr.SOURCES}))
old=hashlib.sha256((DST/'policy-manifest.json').read_bytes()).hexdigest();pin=hashlib.sha256(manifest).hexdigest()
(DST/'policy-manifest.json').write_bytes(manifest)
for p in (DST/'templates').glob('*'):
    b=p.read_bytes()
    if old.encode() in b:p.write_bytes(b.replace(old.encode(),pin.encode()))
cr.check_manifest(DST,{'lease':{'review_pin':pin}})
(R/'monitor-r6-lock.json').write_text(json.dumps({'base_submission':'a4216409','product':cr.cm.PRODUCT,'old_pin':old,'final_pin':pin,'changed_runtime_files':['pair_monitor.py','cont_monitor.py'],'manifest_check':'PASS','production_changed':False},indent=2)+'\n')
print('Final monitor pin',pin)
