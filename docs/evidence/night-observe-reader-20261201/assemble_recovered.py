"""Codex 회수본(morning-status-20261201 d0b60ac1)을 판독기 입력 폴더로 재구성한다. 읽기만 하고 새 폴더에만 쓴다.
- 원문 바이트: source.sha256·launch.json·initial.json·report-20261130-1000(서버 기록 manifest 대조), sample-*.json(zip, 회수 manifest 대조),
  report-20261130-2200 파일 4개(server-hashes 대조).
- JSON 재직렬화(원문 바이트 아님): state.json·morning.json·final.json·report-20261130-2200.json 은 status.json 의 overnight 값을 다시 쓴 것이다.
사용: python -I assemble_recovered.py <새 폴더>
"""
import hashlib, json, os, shutil, sys, zipfile
EV = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MS = os.path.join(EV, 'morning-status-20261201'); SR = os.path.join(EV, 'dec-readiness-20261130', 'server-records', 'dec-observe-20261130-r1')
h = lambda b: hashlib.sha256(b).hexdigest()
out = sys.argv[1]; os.mkdir(out)
for n in ['source.sha256', 'launch.json', 'initial.json', 'report-20261130-1000.json']:
    shutil.copyfile(os.path.join(SR, n), os.path.join(out, n))
shutil.copytree(os.path.join(SR, 'report-20261130-1000'), os.path.join(out, 'report-20261130-1000'))
man = {e['name']: e['sha256'] for e in json.load(open(os.path.join(MS, 'night-samples-manifest.json'), encoding='utf-8'))}
z = zipfile.ZipFile(os.path.join(MS, 'night-samples.zip')); n_ok = 0
for n in z.namelist():
    b = z.read(n)
    if os.path.basename(n) != n or man.get(n) != h(b): raise SystemExit('STOP: zip 항목 해시/이름 불일치 ' + n)
    open(os.path.join(out, n), 'xb').write(b); n_ok += 1
if n_ok != len(man): raise SystemExit('STOP: manifest 와 zip 개수 다름')
sh = json.load(open(os.path.join(MS, 'n03-1130-2200', 'server-hashes.json'), encoding='utf-8'))
rd = os.path.join(out, 'report-20261130-2200'); os.mkdir(rd)
for n, v in sh.items():
    b = open(os.path.join(MS, 'n03-1130-2200', n), 'rb').read()
    if h(b) != v: raise SystemExit('STOP: 22시 보고 해시 불일치 ' + n)
    open(os.path.join(rd, n), 'xb').write(b)
ov = json.load(open(os.path.join(MS, 'status.json'), encoding='utf-8'))['overnight']
for n in ['state.json', 'morning.json', 'final.json', 'report-20261130-2200.json', 'error.json']:
    if n in ov:
        open(os.path.join(out, n), 'x', encoding='utf-8', newline='\n').write(json.dumps(ov[n]))
print(json.dumps({'samples': n_ok, 'reserialized': [n for n in ['state.json', 'morning.json', 'final.json', 'report-20261130-2200.json', 'error.json'] if n in ov]}))
