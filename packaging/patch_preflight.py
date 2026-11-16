"""Read-only compatibility check for a signed Python overlay.

Does not create packages, read keys, activate code or inspect user data.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TRUSTED=frozenset({'Baslat','signed_patch','patch_runtime','release_updater','update_signature','update_config','update_ui','Yollar'})
ALLOWED=re.compile(r'uygulama/[A-Za-z_][A-Za-z_0-9]*\.py\Z')
MAX_FILES=32
RUNTIME_INPUTS=frozenset({'requirements.txt','requirements-build.txt','build-dependency.json','release-config.json','packaging/build_windows.py','packaging/setup.iss','build-windows.ps1','windows-build.json','packaging/prepare_exe_version.py'})

def classify(changed,deleted=()):
    allowed,blocked=set(),set();removed=set(deleted)
    for path in changed:
        folded=path.casefold()
        if folded.startswith('uygulama/'):
            name=path[len('uygulama')+1:]
            if path in removed or not ALLOWED.fullmatch(path) or name[:-3].casefold() in {n.casefold() for n in TRUSTED}:blocked.add(path)
            else:allowed.add(path)
        elif folded in RUNTIME_INPUTS or folded.startswith(('tasarim/','paketleme/araclar/')) or folded.endswith('.spec'):
            blocked.add(path)
    return sorted(allowed),sorted(blocked)

def changed_entries(base,head='HEAD'):
    # No rename detection: deleting an old module cannot be expressed by an overlay.
    raw=subprocess.check_output(['git','diff','--name-status','--no-renames','-z',base,head,'--'],cwd=ROOT,text=True,encoding='utf-8')
    if not raw:return []
    fields=raw.split('\0')
    if fields[-1]!='':raise ValueError('Incomplete Git change list')
    fields.pop()
    if len(fields)%2:raise ValueError('Invalid Git change list')
    entries=[]
    for index in range(0,len(fields),2):
        status,path=fields[index:index+2]
        if status not in {'A','C','D','M','T','U','X','B'} or not path:raise ValueError('Unsupported Git change entry')
        entries.append((status,path))
    return entries

def changed_paths(base,head='HEAD'):
    return [path for _,path in changed_entries(base,head)]

def main(argv=None):
    parser=argparse.ArgumentParser(description='Read-only patch compatibility preflight')
    parser.add_argument('--base-commit',required=True,help='Commit used to build installed full version')
    parser.add_argument('--head',default='HEAD');args=parser.parse_args(argv)
    entries=changed_entries(args.base_commit,args.head);paths=[path for _,path in entries]
    deleted=[path for status,path in entries if status=='D']
    allowed,blocked=classify(paths,deleted)
    limit=len(allowed)>MAX_FILES
    unresolved=[path for status,path in entries if status in {'T','U','X','B'}]
    report={'patchable_modules':allowed,'requires_full_installer':sorted(set(blocked+unresolved)),
            'full_installer_required':bool(blocked or unresolved or limit),
            'patch_file_limit_exceeded':limit,'max_patch_files':MAX_FILES,
            'deleted_files':deleted,'changed_files':paths,
            'changed_application_files':[path for path in paths if path.startswith('uygulama/')]}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 2 if report['full_installer_required'] else 0

if __name__=='__main__':sys.exit(main())
