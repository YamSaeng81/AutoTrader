"""Restore only original working bytes already matching submitted checksums; preserve old Git history."""
import pathlib,json,subprocess
R=pathlib.Path(__file__).resolve().parent;S=R.parent/'claude-night-20261203';repo=R.parents[2]
rows=json.loads((R/'submission-check.json').read_text());paths=[]
for row in rows:
    assert row['working']
    if not row['commit']:
        p=S/row['file'];rel=p.relative_to(repo).as_posix()
        blob=subprocess.check_output(['git','show','aa50b67e:'+rel],cwd=repo)
        assert p.read_bytes().replace(b'\r\n',b'\n')==blob,(rel,'not pure CRLF normalization')
        paths.append(rel)
(R/'line-ending-restoration.json').write_text(json.dumps({'original_commit':'aa50b67e','restored_paths':paths,'count':len(paths),'working_bytes_matched_original_manifest':True},indent=2)+'\n')
subprocess.run(['git','add','--']+paths+[(S/'.gitattributes').relative_to(repo).as_posix()],cwd=repo,check=True)
print('Staged',len(paths),'original-byte restorations')
