"""Resume only the interrupted full-suite/build; retain the first run unchanged."""
import datetime
import json
import os
import pathlib
import runpy

P = pathlib.Path(__file__).resolve().parent
base = P.parent / 'protection-alarm-final-20261207'
R = base / 'recovery-r1'
pin = '9c056d605e6cb01f46581ea514c28e155880dbb9'

def main():
    R.mkdir(exist_ok=False)
    (R / 'previous-state.json').write_bytes((base / 'state.json').read_bytes())
    module = runpy.run_path(str(P / 'promote_alarm.py'), run_name='resume_helpers')
    # Functions loaded by runpy retain their defining globals.
    scope = module['tests'].__globals__
    scope['R'] = R
    state, tests, git = scope['state'], scope['tests'], scope['git']
    assert git('rev-parse', 'HEAD') == pin and not git('status', '--porcelain')
    target = json.loads((base / 'targeted-result.json').read_bytes())
    assert target['rc'] == 0 and target['totals'] == dict(tests=83, failures=0, errors=0, skipped=0)
    (base / 'interruption.json').write_text(json.dumps(dict(
        at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        status='PROCESS_ABSENT_WITHOUT_COMPLETION_RECEIPT',
        old_log_preserved=True, continuation=str(R), production_calls=0
    ), indent=2) + '\n', encoding='utf-8')
    state('FULL_RUNNING', source=pin, pid=os.getpid())
    try:
        full = tests('full', ['test', '--rerun-tasks'], 2400)
        assert full['tests'] > 2100
        assert git('rev-parse', 'HEAD') == pin and not git('status', '--porcelain')
        state('LF_JAR_BUILDING', source=pin, pid=os.getpid())
        builder = (P / 'build_lf_integrated.py').read_text(encoding='utf-8')
        old = 'R=pathlib.Path(' + repr(str(P)) + ')'
        assert builder.count(old) == 1
        builder = builder.replace(old, 'R=pathlib.Path(' + repr(str(R)) + ')')
        path = R / 'build_lf_alarm.py'
        path.write_text(builder, encoding='utf-8', newline='\n')
        matrix = dict(final_source=pin, full_suite_on_final_source=True,
                      full_totals=full, targeted=target['totals'], automatic_unblock=False,
                      production_calls=0)
        (R / 'validation-matrix.json').write_text(json.dumps(matrix, indent=2)+'\n', encoding='utf-8')
        jar = runpy.run_path(str(path), run_name='recovery_lf')['build'](pin, matrix)
        assert jar['rc'] == 0
        state('BUILD_VALIDATED_DEPLOYMENT_PREFLIGHT_PENDING', source=pin, jar_sha256=jar['jar_sha256'])
    except BaseException as ex:
        state('STOPPED_UNCONFIRMED', source=pin, category=type(ex).__name__)
        raise

if __name__ == '__main__':
    main()
