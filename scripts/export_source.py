"""Export only reviewable project source, never live data or installed runtimes.

This is a bounded source selector, not a substitute for human secret review.
It does not contact GitHub, invoke models, or initialize a Git repository.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ('web', 'skills', 'deploy', 'scripts', 'tests', 'docs')
ROOT_FILES = (
    'README.md', 'requirements-auth.txt', 'hermes-runtime.lock.json',
    '.env.example', '.gitignore', '.gitattributes',
    'AGENT-WEB.md', 'AI-GATEWAY.md', 'NAVIGATION-UX.md',
    'PUBLIC-DEPLOYMENT.md', 'REFERENCE-DESIGN.md', 'UX-POLISH.md', 'WORKSHEETS.md',
)
SOURCE_SUFFIXES = {'.py', '.md', '.txt', '.html', '.css', '.js', '.json', '.toml',
                   '.yaml', '.yml', '.svg', '.woff', '.woff2', '.png', '.jpg', '.webp'}
PRIVATE_NAMES = {'data', 'evidence', '__pycache__', '.git', '.venv',
                 '.browser-cache', '.browser-deps', 'node_modules', '.hermes'}


def source_files(root):
    """Return a source allowlist; reject links/special files in selected source."""
    root = Path(root).resolve()
    selected = []
    for relative in ROOT_FILES:
        path = root / relative
        if path.exists() or path.is_symlink():
            selected.append(path)
    for name in SOURCE_DIRS:
        base = root / name
        if base.is_symlink():
            raise ValueError('Source directories must not be symlinks')
        if not base.exists():
            continue
        for parent, directories, files in os.walk(base, followlinks=False):
            directories[:] = sorted(d for d in directories
                                    if d not in PRIVATE_NAMES and not d.startswith('.'))
            for directory in directories:
                if (Path(parent)/directory).is_symlink():
                    raise ValueError('Source directories must not be symlinks')
            for filename in sorted(files):
                path = Path(parent)/filename
                if filename.startswith('.') or path.suffix not in SOURCE_SUFFIXES:
                    continue
                selected.append(path)
    for path in selected:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError('Source files must be regular files, not links or special files')
        if not path.resolve().is_relative_to(root):
            raise ValueError('Source path escaped project root')
    return sorted(selected, key=lambda p: p.relative_to(root).as_posix())


def export_source(root, output):
    root, output = Path(root).resolve(), Path(output).absolute()
    if output.suffix != '.zip' or output.exists() or output.is_symlink():
        raise ValueError('Choose a new .zip output path; existing files are never overwritten')
    files = source_files(root)
    payload = {p.relative_to(root).as_posix(): p.read_bytes() for p in files}
    manifest = {'schema': 'senior-source-v1', 'payload_file_count': len(payload),
                'files': {name: hashlib.sha256(data).hexdigest() for name,data in payload.items()}}
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.source-', suffix='.zip', dir=output.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for name,data in payload.items():
                archive.writestr('senior-instructor/'+name, data)
            archive.writestr('senior-instructor/SOURCE-MANIFEST.json',
                             json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
        # Atomic, no-overwrite publication. Both paths are on the same filesystem.
        os.link(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {'path': str(output), 'file_count': len(payload)+1,
            'sha256': hashlib.sha256(output.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'data/exports/senior-instructor-source.zip')
    args = parser.parse_args()
    print(json.dumps(export_source(ROOT, args.output), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
