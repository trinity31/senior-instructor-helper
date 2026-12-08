"""Provision code-only pinned runtime and a private encryption master once."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tarfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'data/runtime'
SOURCE = Path(os.environ.get('SENIOR_HERMES_SOURCE') or str(RUNTIME / 'hermes-source')).expanduser().resolve()
expected_commit = json.loads((ROOT / 'hermes-runtime.lock.json').read_text(encoding='utf-8'))['commit']
commit = subprocess.check_output(['git', '-C', str(SOURCE), 'rev-parse', 'HEAD'], text=True).strip()
if commit != expected_commit:
    raise SystemExit('Hermes checkout does not match hermes-runtime.lock.json; runtime was not changed')
RUNTIME.mkdir(parents=True, exist_ok=True, mode=0o700)
engine = RUNTIME / ('engine-' + commit[:12])
if not engine.exists():
    engine.mkdir(mode=0o700)
    archive = subprocess.check_output(['git', '-C', str(SOURCE), 'archive', commit])
    with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
        tf.extractall(engine, filter='data')
assert not (engine / '.env').exists(), 'Never export operator secrets'
manifest = {'commit': commit, 'engine': str(engine), 'python': str(Path(sys.executable).resolve()),
            'python_root': sys.base_prefix, 'dependencies': sysconfig.get_path('purelib')}
(RUNTIME / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
private = ROOT / 'data/private'
private.mkdir(mode=0o700, parents=True, exist_ok=True)
master = private / 'agent-master.key'
if not master.exists():
    fd = os.open(master, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(os.urandom(32))
assert master.stat().st_mode & 0o777 == 0o600 and master.stat().st_size == 32
print('Pinned code-only engine provisioned:', commit)
print('Private encryption master present; value not printed')
