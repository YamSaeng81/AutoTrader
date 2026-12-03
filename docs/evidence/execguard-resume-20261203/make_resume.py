"""Preserve attempt 1; generate the explicitly reviewed pre-restart resume attempt."""
import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
PREV = ROOT.parent / 'execguard-activate-20261203'
code = (PREV / 'activate_worker.py').read_text(encoding='utf-8')
old = "    if run(['git', 'rev-parse', 'HEAD']).decode().strip() != OLD or run(['git', 'status', '--porcelain', '--untracked-files=no']).strip():\n        raise RuntimeError('OPERATION_SOURCE_CHANGED')"
new = """    prior = BATCHES / 'execguard-activate-20261203-r1'
    error = json.loads((prior / 'error.json').read_bytes())
    prior_before = json.loads((prior / 'before.json').read_bytes())
    prior_launch = json.loads((prior / 'launch.json').read_bytes())
    proc = pathlib.Path('/proc') / str(prior_launch['pid']) / 'cmdline'
    if proc.exists() and str(prior / 'activate_worker.py').encode() in proc.read_bytes():
        raise RuntimeError('PRIOR_ATTEMPT_STILL_RUNNING')
    if error.get('reason') != 'OLD_MONITOR_NOT_QUIESCENT_NO_RESTART' or (prior / 'restart-intent.json').exists():
        raise RuntimeError('PRIOR_ATTEMPT_NOT_PRE_RESTART_TIMEOUT')
    if sha((APP / '.env').read_bytes()) != prior_before['env_sha256']:
        raise RuntimeError('PRIOR_SETTINGS_NOT_UNCHANGED')
    if run(['git', 'rev-parse', 'HEAD']).decode().strip() != NEW or run(['git', 'status', '--porcelain', '--untracked-files=no']).strip():
        raise RuntimeError('OPERATION_SOURCE_CHANGED')
    save('resume-basis.json', {'prior_error_sha256': sha((prior / 'error.json').read_bytes()),
                              'reason': '120_SECOND_WAIT_SHORTER_THAN_300_SECOND_MONITOR_PIN_CHECK',
                              'previous_restart_started': False, 'at': now()})"""
assert code.count(old) == 1
code = code.replace(old, new)
assert code.count('    begin = kst()') == 1
code = code.replace('    begin = kst()', "    begin = json.loads((prior / 'activation-intent.json').read_bytes())['begin_kst']")
assert code.count('    deadline = time.monotonic() + 120') == 1
code = code.replace('    deadline = time.monotonic() + 120', '    deadline = time.monotonic() + 360')
ast.parse(code)
with (ROOT / 'activate_worker.py').open('x', encoding='utf-8', newline='\n') as f:
    f.write(code)
control = (PREV / 'control.py').read_text(encoding='utf-8')
assert control.count('execguard-activate-20261203-r1') == 2
control = control.replace('execguard-activate-20261203-r1', 'execguard-activate-20261203-r2')
ast.parse(control)
with (ROOT / 'control.py').open('x', encoding='utf-8', newline='\n') as f:
    f.write(control)
print('RESUME_GENERATED_SYNTAX_OK')
