"""Build an isolated backend image from the accepted jar. Never activate it."""
import datetime
import hashlib
import json
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent
BE = 'sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194'
FE = 'sha256:0eb3f975295438172062b5e6534695ed77374cfdcf723d57fef5fd480a03fcc5'
JAR = 'b12eb42d6adc8ea78f4dbd9c242e8f891b9a1d2167e1511d1c752318b6962107'
BASE = 'autotrader-backend:eval-ledger-base-bf2514f5a'
TAG = 'autotrader-backend:eval-ledger-9c056d60-r1'

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def run(args):
    p = subprocess.run(args, capture_output=True, timeout=90)
    if p.returncode or p.stderr:
        raise RuntimeError('LOCAL_COMMAND_FAILED')
    return p.stdout

def save(name, value):
    with (ROOT / name).open('x') as f:
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())

def info(name):
    obj = json.loads(run(['docker', 'inspect', name]))[0]
    return {'image': obj['Image'], 'running': obj['State']['Running'],
            'started': obj['State']['StartedAt'], 'restarts': obj['RestartCount']}

def main():
    os.umask(0o077)
    save('run-once.json', {'at': now(), 'pid': os.getpid()})
    before = {'backend': info('autotrader-backend-1'), 'frontend': info('autotrader-frontend-1')}
    if before['backend'] != {'image': BE, 'running': True, 'started': '2026-12-04T05:16:51.421692006Z', 'restarts': 0}:
        raise RuntimeError('BACKEND_PIN_CHANGED')
    if before['frontend'] != {'image': FE, 'running': True, 'started': '2026-12-02T07:32:28.926916884Z', 'restarts': 0}:
        raise RuntimeError('FRONTEND_PIN_CHANGED')
    if hashlib.sha256((ROOT / 'candidate.jar').read_bytes()).hexdigest() != JAR:
        raise RuntimeError('JAR_NOT_ACCEPTED')
    tags = dict(line.rsplit(' ', 1) for line in run(['docker', 'image', 'ls', '--no-trunc', '--format', '{{.Repository}}:{{.Tag}} {{.ID}}']).decode().splitlines())
    if TAG in tags:
        raise RuntimeError('TARGET_ALREADY_EXISTS_NO_REBUILD')
    if BASE in tags and tags[BASE] != BE:
        raise RuntimeError('BASE_TAG_CONFLICT')
    save('before.json', dict(before, at=now(), jar_sha256=JAR))
    if BASE not in tags:
        run(['docker', 'tag', BE, BASE])
    ctx = ROOT / 'context'
    ctx.mkdir()
    os.link(ROOT / 'candidate.jar', ctx / 'candidate.jar')
    (ctx / 'Dockerfile').write_text('FROM ' + BASE + '\nCOPY candidate.jar /app/app.jar\n')
    (ctx / '.dockerignore').write_text('*\n!Dockerfile\n!candidate.jar\n')
    with (ROOT / 'build.log').open('xb') as log:
        p = subprocess.run(['docker', 'build', '--pull=false', '--network=none', '-t', TAG, str(ctx)],
                           stdout=log, stderr=subprocess.STDOUT, timeout=1200,
                           env=dict(os.environ, DOCKER_BUILDKIT='0'))
    save('build-exit.json', {'at': now(), 'rc': p.returncode})
    if p.returncode:
        raise RuntimeError('BUILD_FAILED_NO_RETRY')
    image = run(['docker', 'image', 'inspect', '--format', '{{.Id}}', TAG]).decode().strip()
    old = json.loads(run(['docker', 'image', 'inspect', BE]))[0]
    new = json.loads(run(['docker', 'image', 'inspect', image]))[0]
    if old['Config'] != new['Config'] or new['RootFS']['Layers'][:len(old['RootFS']['Layers'])] != old['RootFS']['Layers']:
        raise RuntimeError('RUNTIME_BASE_CHANGED')
    cid = run(['docker', 'create', image]).decode().strip()
    try:
        run(['docker', 'cp', cid + ':/app/app.jar', str(ROOT / 'image.jar')])
    finally:
        run(['docker', 'rm', cid])
    if hashlib.sha256((ROOT / 'image.jar').read_bytes()).hexdigest() != JAR:
        raise RuntimeError('IMAGE_JAR_CHANGED')
    after = {'backend': info('autotrader-backend-1'), 'frontend': info('autotrader-frontend-1')}
    if before != after:
        raise RuntimeError('RUNNING_CONTAINERS_CHANGED_DURING_STAGE')
    save('final.json', {'status': 'BACKEND_IMAGE_STAGED_NOT_ACTIVATED', 'at': now(),
                        'image': image, 'tag': TAG, 'jar_sha256': JAR, 'runtime_unchanged': True,
                        'product': '9c056d605e6cb01f46581ea514c28e155880dbb9'})

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        save('error.json', {'at': now(), 'reason': str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__})
        raise SystemExit(1)
