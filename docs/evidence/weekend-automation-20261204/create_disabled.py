"""Create the two explicitly requested weekend automations disabled for validation."""
import json,pathlib,subprocess,sys
R=pathlib.Path(__file__).resolve().parent
ORCA='C:/Users/SangJoon_Lee/AppData/Local/Programs/orca/resources/bin/orca.exe'
PY='C:/Users/SangJoon_Lee/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
cfg=json.loads((R/'config.json').read_bytes())
inventory=subprocess.run([ORCA,'automations','list','--json'],capture_output=True,timeout=30)
assert inventory.returncode==0
data=json.loads(inventory.stdout);assert data.get('ok') is True
names=['CAT weekend core 1204-1207','CAT weekend review 1204-1207']
assert not any(x.get('name') in names for x in data['result'].get('automations',[])),'ALREADY_EXISTS_INSPECT_FIRST'
rows={}
for role,provider,cron,file,name in [('core','codex','*/30 * * * *','CORE_PROMPT.md',names[0]),('review','claude','15 * * * *','REVIEW_PROMPT.md',names[1])]:
    precheck=PY+' -I -B -X utf8 "'+str(R/'precheck.py')+'" '+role
    args=[ORCA,'automations','create','--name',name,'--trigger',cron,'--provider',provider,
          '--workspace','id:'+cfg[role]['workspace_id'],'--reuse-session','--disabled',
          '--precheck',precheck,'--precheck-timeout','25','--prompt',(R/file).read_text(encoding='utf-8'),'--json']
    p=subprocess.run(args,capture_output=True,timeout=45)
    (R/('create-'+role+'.json')).write_bytes(p.stdout)
    if p.returncode:raise SystemExit('CREATE_UNCONFIRMED_INSPECT_RECEIPT_NO_RETRY:'+role)
    result=json.loads(p.stdout)
    if result.get('ok') is not True:raise SystemExit('CREATE_REFUSED_INSPECT_RECEIPT:'+role)
    rows[role]=result
    print(role,json.dumps(result['result'],ensure_ascii=False)[:700])
(R/'create-receipts.json').write_text(json.dumps(rows,indent=1),encoding='utf-8')
