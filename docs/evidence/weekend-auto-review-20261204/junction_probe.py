"""Claude probe: fixed_parent vs Windows directory junction (no admin needed). Temp dir only."""
import os, pathlib, subprocess, sys, tempfile, json
sys.path.insert(0, sys.argv[1]); import offline_gate as g
out={}
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t).resolve(); target=root/'actual'; target.mkdir(); alias=root/'junc'
    r=subprocess.run(['cmd','/c','mklink','/J',str(alias),str(target)],capture_output=True,text=True)
    out['mklink_rc']=r.returncode
    st=os.lstat(alias); out['reparse_attr']=bool(getattr(st,'st_file_attributes',0)&0x400); out['is_symlink']=alias.is_symlink()
    for name,fn in {'fixed_parent':lambda: g.fixed_parent(alias,alias),
                    'child_of_junction':lambda: (alias/'c').mkdir() or g.fixed_parent(alias/'c',alias/'c'),
                    'control_real_dir':lambda: g.fixed_parent(target,target)}.items():
        try: v=fn(); out[name]='ACCEPTED:'+str(v)
        except g.Refused as e: out[name]='Refused:'+str(e)
        except Exception as e: out[name]='RAW:'+type(e).__name__+':'+str(e)
    subprocess.run(['cmd','/c','rmdir',str(alias)],capture_output=True)
print(json.dumps(out,indent=1,ensure_ascii=False))
