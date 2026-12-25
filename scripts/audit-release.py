#!/usr/bin/env python3
"""Audit the publication allowlist, notices, metadata, and accidental local data."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {'.github', '.gitignore', '.gitattributes', 'README.md', 'LICENSE', 'NOTICE', 'CHANGELOG.md',
           'CONTRIBUTING.md', 'requirements.txt', 'release.json', 'install.sh',
           'update.sh', 'uninstall.sh', 'plugin', 'runtime', 'scripts', 'tests',
           'patches', 'licenses', 'docs'}


def audit():
    result = subprocess.run(['git', 'ls-files', '-z'], cwd=ROOT, capture_output=True)
    files = ([ROOT / name for name in result.stdout.decode().split('\0') if name]
             if result.returncode == 0 and result.stdout else
             [p for p in ROOT.rglob('*') if p.is_file() and p.relative_to(ROOT).parts[0] in ALLOWED
              and '__pycache__' not in p.parts and p.suffix != '.pyc'])
    errors = []
    for path in files:
        relative = path.relative_to(ROOT)
        if relative.parts[0] not in ALLOWED or any(p in relative.parts for p in ['__pycache__', '.env', 'profile', '.native-flea']):
            errors.append(f'Unexpected publication file: {relative}')
            continue
        data = path.read_bytes()
        if data.startswith(b'\x7fELF') or path.suffix in ['.pyc', '.log', '.sqlite', '.db']:
            errors.append(f'Runtime/binary data in source release: {relative}')
        if len(data) > 2_000_000:
            errors.append(f'Oversized source asset: {relative}')
        if path.suffix == '.png':
            if relative.parent != Path('docs/screenshots'):
                errors.append(f'Unexpected image: {relative}')
            continue
        text = data.decode('utf-8', errors='replace')
        # These are publication mistakes, not secret values printed in the report.
        private = (r'/(?:home|Users)/[^/\s]+/(?:Documents/Codex|\.config|\.local)|/tmp/'
                   + r'codex-clipboard|gh[oaprs]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}')
        if re.search(private, text):
            errors.append(f'Possible private path or credential in {relative}')
    meta = json.loads((ROOT / 'release.json').read_text())
    patch = ROOT / meta['patch']
    if hashlib.sha256(patch.read_bytes()).hexdigest() != meta['patch_sha256']:
        errors.append('Patch checksum mismatch')
    if json.loads((ROOT / 'plugin/manifest.json').read_text())['version'] != meta['version']:
        errors.append('Plugin and source release versions differ')
    for name in ['LICENSE', 'NOTICE', 'licenses/Flea-MIT.txt', 'licenses/Flea-THIRD-PARTY-NOTICES.txt']:
        if not (ROOT / name).is_file():
            errors.append('Missing license notice: ' + name)
    if 'Copyright (c) 2026 GM' not in (ROOT / 'licenses/Flea-MIT.txt').read_text():
        errors.append('Upstream copyright is missing')
    for key, name in [('upstream_license_sha256', 'licenses/Flea-MIT.txt'),
                      ('upstream_notices_sha256', 'licenses/Flea-THIRD-PARTY-NOTICES.txt')]:
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != meta[key]:
            errors.append('Upstream notice was modified: ' + name)
    if errors:
        raise SystemExit('\n'.join(errors))
    print(f'Publication audit passed: {len(files)} source files; no binaries, profiles, or private paths detected.')


if __name__ == '__main__':
    audit()
