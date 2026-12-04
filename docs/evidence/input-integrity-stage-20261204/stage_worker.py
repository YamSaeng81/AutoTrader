"""Build an isolated backend image from the accepted jar. Never activate it."""
import datetime
import hashlib
import json
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent
BE = 'sha256:efec83a5b9d3804a2dcb5f0afc2b5592c7da5459eac1f9de553cd041fc2a5605'
FE = 'sha256:0eb3f975295438172062b5e6534695ed77374cfdcf723d57fef5fd480a03fcc5'
JAR = 'b291fc79b9b76217036d25d4289a3994223809503917927d4d8c72aaeaae5c59'
BASE = 'autotrader-backend:input-integrity-base-b2da889c'
TAG = 'autotrader-backend:input-integrity-bf2514f5-r1'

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
    if before['backend'] != {'image': BE, 'running': True, 'started': '2026-12-03T04:10:17.134985681Z', 'restarts': 0}:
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
                        'product': 'bf2514f5a6cf79196c5ad65de667baf5ebd27497'})

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        save('error.json', {'at': now(), 'reason': str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__})
        raise SystemExit(1)
