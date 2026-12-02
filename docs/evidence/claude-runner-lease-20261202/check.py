"""제출 출처 대조 — python -I -B check.py  → source-check.json

1) 실제 발사 경로 AST: 러너 RUN_KEYS·감시기 CONFIG_KEYS 에 lease, run() 의 자식 설정(mcfg)에 lease·이미지 키.
2) policy-manifest: review_pin = 파일 SHA-256, product = cont_monitor.PRODUCT, sources = monitor/ 실행 파일 해시.
3) 실행 설정 템플릿은 FILL 이 남아 있어 러너가 거절한다.
4) 감시 사본: h1 원천 대비 바뀐 파일/그대로인 파일.
5) 제품 후보: 원격 브랜치 SHA, db064fbd 대비 파일 목록·블롭 SHA-256.
"""
import ast
import hashlib
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
MON = HERE / 'monitor'
REPO = HERE.parents[2]
H1 = REPO / 'docs/evidence/claude-lease-integration-20261202/h1-history-monitor'
sys.path.insert(0, str(MON))
sys.dont_write_bytecode = True
import cont_runner as cr  # noqa: E402
import cont_monitor as cm  # noqa: E402

PRODUCT_BRANCH = 'integration/supervised-dynamic-r2-db064fbd'
BASE = 'db064fbd'


def sha(b):
    return hashlib.sha256(b).hexdigest()


def git(*a):
    return subprocess.check_output(['git', *a], cwd=REPO)


def literal_set(tree, name):
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))


rt = ast.parse((MON / 'cont_runner.py').read_text(encoding='utf-8'))
run = next(n for n in rt.body if isinstance(n, ast.FunctionDef) and n.name == 'run')
mcfg = next(n.value for n in run.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'mcfg' for t in n.targets))
mcfg_keys = [ast.literal_eval(k) for k in mcfg.keys]
mt = ast.parse((MON / 'cont_monitor.py').read_text(encoding='utf-8'))
ast_check = {'runner_accepts_lease': 'lease' in literal_set(rt, 'RUN_KEYS'),
             'child_config_contains_lease': 'lease' in mcfg_keys,
             'child_config_contains_images': {'backend_image', 'frontend_image'} <= set(mcfg_keys),
             'monitor_requires_lease': 'lease' in literal_set(mt, 'CONFIG_KEYS'),
             'child_config_keys_equal_monitor_keys': set(mcfg_keys) == literal_set(mt, 'CONFIG_KEYS')}

raw = (HERE / 'policy' / cr.MANIFEST).read_bytes()
man = json.loads(raw)
pin = sha(raw)
manifest_check = {'review_pin': pin, 'bytes': len(raw), 'product_is_monitor_pin': man['product_commit'] == cm.PRODUCT,
                  'equals_policy_manifest_rebuilt': man == cr.policy_manifest(cm.PRODUCT, man['sources']),
                  'sources_match_monitor_files': all(sha((MON / n).read_bytes()) == d for n, d in man['sources'].items())
                  and set(man['sources']) == set(cr.SOURCES),
                  'no_self_reference': pin not in raw.decode('ascii'),
                  'no_post_deploy_values': not any(k in raw.decode('ascii') for k in ('started_at', 'image', 'boot_id', 'productBootId'))}
tmpl = json.loads((HERE / 'policy' / 'run-config-template.json').read_text(encoding='utf-8'))
try:
    cr.validate_run_config(tmpl)
    template_rejected = None
except RuntimeError as e:
    template_rejected = str(e)
acc = (HERE / 'policy' / 'deploy-acceptance-template.json').read_text(encoding='utf-8')
template_check = {'run_config_template_rejected_until_filled': template_rejected,
                  'run_config_template_pin_matches': tmpl['lease']['review_pin'] == pin,
                  'acceptance_template_pin_matches': json.loads(acc)['expected_before_deploy']['review_pin'] == pin}

copy = {}
for p in sorted(MON.iterdir()):
    if p.is_file():
        h1 = H1 / p.name
        copy[p.name] = 'NEW' if not h1.exists() else ('UNCHANGED' if h1.read_bytes() == p.read_bytes() else 'CHANGED')

remote = git('ls-remote', 'origin', 'refs/heads/' + PRODUCT_BRANCH).decode().split()[0]
files = git('diff', '--name-only', BASE, remote).decode().split()
product = {'branch': PRODUCT_BRANCH, 'remote_sha': remote, 'is_monitor_pin': remote == cm.PRODUCT,
           'parent': git('rev-parse', remote + '^').decode().strip(),
           'files': {f: sha(git('show', remote + ':' + f)) for f in files}}

out = {'ast': ast_check, 'manifest': manifest_check, 'templates': template_check, 'monitor_copy_vs_h1': copy, 'product': product}
(HERE / 'source-check.json').write_text(json.dumps(out, indent=1, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
print(json.dumps(out, indent=1, ensure_ascii=False))
assert all(ast_check.values()) and all(v for k, v in manifest_check.items() if k not in ('review_pin', 'bytes'))
assert template_rejected == 'CONFIG_PLACEHOLDER_UNFILLED' and template_check['run_config_template_pin_matches']
assert product['is_monitor_pin'] and product['parent'].startswith(BASE)
