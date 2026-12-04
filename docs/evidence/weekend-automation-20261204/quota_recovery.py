"""One bounded restart admission AFTER the shown quota reset; no UI input."""
import datetime as dt,json,pathlib,subprocess

def eligible(now,recovery,agent,screen):
    until=dt.datetime.fromisoformat(recovery['retry_after_utc'])
    if now.tzinfo is None or now<until:return False
    if agent.get('orcaSessionId')!=recovery['session_id']:return False
    if agent.get('state') not in ('done','idle','error','waiting','usage_limit'):return False
    if not isinstance(screen,str):return False
    quota="You've hit your usage limit" in screen or 'You’ve hit your usage limit' in screen
    latest=max(screen.rfind("You've hit your usage limit"),screen.rfind('You’ve hit your usage limit'))
    reset_matches=recovery['displayed_reset'] in screen[latest:] if latest>=0 else False
    idle='Ask Codex to do anything' in screen
    menus=('Would you like to run','Do you trust','Only proceed if you trust','Yes, proceed','Allow this command')
    return quota and reset_matches and idle and not any(x in screen for x in menus)

def admit_once(root,cli,target,agents,recovery,now):
    rows=[a for a in agents if isinstance(a,dict) and a.get('worktreeId')==target['workspace_id']]
    if len(rows)!=1:return False
    a=rows[0]
    if a.get('orcaSessionId')!=recovery['session_id'] or a.get('state')=='working':return False
    result=subprocess.run([cli,'terminal','list','--worktree','id:'+target['workspace_id'],'--json'],capture_output=True,timeout=8)
    if result.returncode:return False
    v=json.loads(result.stdout)
    if v.get('ok') is not True or v['result'].get('truncated') is True:return False
    pane=a.get('paneKey')
    terms=[t for t in v['result']['terminals'] if t.get('agentIdentity')=='codex' and
           (t.get('recordedPaneKey')==pane or str(t.get('tabId'))+':'+str(t.get('leafId'))==pane)]
    if len(terms)!=1:return False
    result=subprocess.run([cli,'terminal','read','--terminal',terms[0]['handle'],'--screen','--json'],capture_output=True,timeout=8)
    if result.returncode:return False
    v=json.loads(result.stdout)
    if v.get('ok') is not True:return False
    lines=v['result']['terminal'].get('tail')
    if not isinstance(lines,list) or not all(isinstance(s,str) for s in lines):return False
    if not eligible(now,recovery,a,'\n'.join(lines)):return False
    marker=pathlib.Path(root)/('quota-recovery-'+recovery['session_id']+'.once.json')
    try:
        with marker.open('x',encoding='utf-8') as out:
            json.dump({'status':'ONE_POST_RESET_ADMISSION','at':now.isoformat(),'session_id':recovery['session_id']},out)
    except FileExistsError:return False
    return True
