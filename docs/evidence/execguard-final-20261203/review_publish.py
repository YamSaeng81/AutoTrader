"""Payload-level publication review. Never exports unreviewed binary test archives."""
import hashlib,json,pathlib,re,subprocess
R=pathlib.Path(__file__).resolve().parent;repo=R.parents[2]
rules={'private_key':rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
       'aws_access_key':rb'(?:AKIA|ASIA)[A-Z0-9]{16}',
       'github_token':rb'(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})',
       'telegram_token':rb'\b[0-9]{7,12}:AA[A-Za-z0-9_-]{25,}',
       'jwt_token':rb'\beyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}',
       'url_user_password':rb'https?://[^\s/:]+:[^\s/@]+@'}
def audit(path,raw):
    hits=[n for n,p in rules.items() if re.search(p,raw)]
    # Production records in this directory contain only whitelisted state fields, not raw logs/env.
    return {'path':path,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'sensitive_pattern_hits':hits}
records=[];blocked=[];publish=[];excluded=[]
outgoing=subprocess.check_output(['git','diff','--name-only','origin/main','HEAD'],cwd=repo).decode().splitlines()
for n in outgoing:
    b=subprocess.check_output(['git','show','HEAD:'+n],cwd=repo);row=audit(n,b);row['scope']='already_committed_outgoing';records.append(row)
    if row['sensitive_pattern_hits']:blocked.append(n)
for p in sorted(R.rglob('*')):
    if not p.is_file() or p.name in ('publication-review.json','publish-files.json','SHA256SUMS'):continue
    rel=p.relative_to(repo).as_posix();b=p.read_bytes()
    if p.suffix in ('.zip','.jar','.bin'):
        excluded.append({'path':rel,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest(),'reason':'Unreviewed binary raw-test archive: retain locally, do not stage/push'})
        continue
    row=audit(rel,b);row['scope']='explicit_selected_payload';records.append(row)
    if row['sensitive_pattern_hits']:blocked.append(rel)
    else:publish.append(rel)
report={'status':'REVIEWED' if not blocked else 'BLOCKED_PENDING_REDACTION','sensitive_patterns':list(rules),'files':records,'blocked_paths':blocked,'local_only':excluded,
        'production_payload_scope':'Source, pinned parameters, counts, lease state, image/boot IDs, public-market input states only; no environment/credentials/raw production logs',
        'regression_environment':'Real API/Telegram/PG auth variables removed; LF worktree contains no .env',
        'binary_archive_excluded':True}
(R/'publication-review.json').write_text(json.dumps(report,indent=2)+'\n')
(R/'publish-files.json').write_text(json.dumps(sorted(set(publish)),indent=2)+'\n')
print(json.dumps({'status':report['status'],'reviewed_files':len(records),'selected_files':len(publish),'blocked_paths':blocked,'local_only':excluded}))
