"""Finish comparison only; never recompile or rerun tests."""
import datetime, hashlib, json, pathlib, subprocess, sys, textwrap
P = pathlib.Path(__file__).resolve().parent
R = P.parent / 'protection-alarm-final-20261207' / 'recovery-r1'
result = json.loads((R / 'lf-jar-result.json').read_bytes())
jar = pathlib.Path(result['jar'])
assert result['rc'] == 0
assert hashlib.sha256(jar.read_bytes()).hexdigest() == result['jar_sha256']
builder = (R / 'build_lf_alarm.py').read_text(encoding='utf-8')
body = builder[builder.index("        baseline=pathlib.Path("):builder.index('    return result')]
body = textwrap.dedent(body)
old = "tool=R.parent/'d81b-exp1-src-20261125/jarcmp/jarm_u1.py'"
assert body.count(old) == 1
body = body.replace(old, "tool=pathlib.Path(" + repr(str(P.parent / 'd81b-exp1-src-20261125/jarcmp/jarm_u1.py')) + ")")
assert not (R / 'comparison-recovery.json').exists()
exec(compile(body, 'comparison_only_recovery', 'exec'), globals())
(R / 'comparison-recovery.json').write_text(json.dumps(dict(
    at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    fix='Comparator path resolved from evidence root instead of nested recovery parent',
    tests_repeated=False, build_repeated=False, production_calls=0), indent=2)+'\n', encoding='utf-8')
(R / 'state.json').write_text(json.dumps(dict(
    status='BUILD_VALIDATED_DEPLOYMENT_PREFLIGHT_PENDING',
    at=datetime.datetime.now(datetime.timezone.utc).isoformat(), source=result['source'],
    jar_sha256=result['jar_sha256'], production_calls=0), indent=2)+'\n', encoding='utf-8')
print(json.dumps({k: result[k] for k in ('source', 'jar_sha256', 'JARM', 'JARN')}))
