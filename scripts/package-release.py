#!/usr/bin/env python3
"""Archive only committed files; never package a working profile or build cache."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
subprocess.run([sys.executable, str(root / 'scripts/audit-release.py')], check=True)
subprocess.run(['git', 'diff', '--exit-code', 'HEAD', '--'], cwd=root, check=True)
version = json.loads((root / 'release.json').read_text())['version']
destination = root / 'dist'
destination.mkdir(exist_ok=True)
name = f'flea-storage-{version}.tar.gz'
archive = subprocess.check_output(['git', 'archive', '--format=tar',
                                   f'--prefix=flea-storage-{version}/', 'HEAD'], cwd=root)
with (destination / name).open('wb') as output:
    output.write(gzip.compress(archive, mtime=0))
digest = hashlib.sha256((destination / name).read_bytes()).hexdigest()
(destination / 'SHA256SUMS').write_text(f'{digest}  {name}\n')
print(destination / name)
