"""Credential-free candidate-only deletion checks; records actual commands/results."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'web.server.accounts.'
FOCUSED = ['test_preparation_delete']
REGRESSION = FOCUSED + ['test_preparation', 'test_preparation_approval', 'test_preparation_form',
    'test_preparation_polling', 'test_worksheets', 'test_worksheet_review', 'test_worksheet_sharing',
    'test_native_sessions', 'test_native_session_contract', 'test_workspace_contract', 'test_navigation_ux']


def source_manifest():
    paths = []
    for directory in ['web','deploy','tests','scripts','skills','docs']:
        for path in (ROOT/directory).rglob('*'):
            if path.is_file() and not path.is_symlink() and '__pycache__' not in path.parts:
                paths.append(path)
    for name in ['README.md','.env.example','.gitignore','requirements.txt','requirements-auth.txt',
                 'pyproject.toml','pytest.ini','setup.cfg','data/runtime/manifest.json']:
        path=ROOT/name
        if path.is_file() and not path.is_symlink(): paths.append(path)
    return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(paths))}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--scope',choices=['focused','regression','browser','native-storage','checks'],required=True)
    args=parser.parse_args()
    out=ROOT/'evidence/delete';out.mkdir(parents=True,exist_ok=True)
    manifest=source_manifest()
    source_bytes=json.dumps(manifest,sort_keys=True,indent=2).encode()
    (out/'source-manifest.json').write_bytes(source_bytes)
    env={'PATH':'/usr/bin:/bin','HOME':str(Path.home()),'TMPDIR':os.environ['TMPDIR'],
         'PYTHONPATH':str(ROOT),'DJANGO_SETTINGS_MODULE':'web.server.authsite.settings_test',
         'PLAYWRIGHT_BROWSERS_PATH':str(ROOT/'.browser-cache'),
         'LD_LIBRARY_PATH':str(ROOT/'.browser-deps/ubuntu-resolute/usr/lib/x86_64-linux-gnu')}
    python=str(ROOT/'.venv/bin/python')
    if args.scope=='native-storage':
        commands=[[python,'-m','unittest','discover','-s','tests','-p','test_native_history.py','-v']]
    elif args.scope=='checks':
        commands=[[python,'web/manage.py','check'],[python,'web/manage.py','makemigrations','--check','--dry-run']]
    else:
        labels={'focused':FOCUSED,'regression':REGRESSION,'browser':['test_preparation_delete_browser']}[args.scope]
        commands=[[python,'web/manage.py','test',*[PREFIX+name for name in labels],'-v','2']]
    results=[]
    for index,command in enumerate(commands):
        start=time.monotonic()
        result=subprocess.run(command,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=600)
        log=out/f'final-{args.scope}-{index+1}.log';log.write_bytes(result.stdout)
        text=result.stdout.decode(errors='replace')
        count=re.search(r'Ran (\d+) tests? in',text)
        results.append({'command':command,'returncode':result.returncode,'elapsed_seconds':round(time.monotonic()-start,3),
            'tests_run':int(count.group(1)) if count else None,'log':str(log.relative_to(ROOT))})
    receipt={'scope':args.scope,'source_manifest_sha256':hashlib.sha256(source_bytes).hexdigest(),
        'source_file_count':len(manifest),'results':results,'passed':all(row['returncode']==0 for row in results)}
    (out/f'final-{args.scope}.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt,indent=2))
    raise SystemExit(0 if receipt['passed'] else 1)

if __name__=='__main__': main()
