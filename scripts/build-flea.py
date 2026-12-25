#!/usr/bin/env python3
"""Build the exact, minimally patched upstream release; never patch a system install."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile


PACKAGE = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def run(*args, cwd=None, capture=False):
    return subprocess.run(args, cwd=cwd, check=True, text=True, capture_output=capture)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, help='clone from an existing upstream Git checkout')
    parser.add_argument('--output', type=Path, default=PACKAGE / '.build/bin')
    parser.add_argument('--prepare-only', action='store_true', help='verify source and apply patch, without compiling')
    parser.add_argument('--profile', choices=['release', 'dev'], default='release')
    parser.add_argument('--jobs', type=int, default=2)
    args = parser.parse_args()
    meta = json.loads((PACKAGE / 'release.json').read_text())
    patch = PACKAGE / meta['patch']
    if digest(patch) != meta['patch_sha256']:
        raise SystemExit('Patch checksum does not match release.json.')
    for command in ['git'] + ([] if args.prepare_only else ['cargo', 'rustc', 'pkg-config']):
        if not shutil.which(command):
            raise SystemExit(f'Missing build dependency: {command}. See docs/installation.md.')
    cache = Path(os.getenv('XDG_CACHE_HOME', Path.home() / '.cache')) / 'flea-storage/build'
    cache.mkdir(parents=True, exist_ok=True)
    source = Path(tempfile.mkdtemp(prefix='upstream-', dir=cache)) / 'flea'
    origin = str(args.source_dir.resolve()) if args.source_dir else meta['upstream_url']
    # A clone of a user checkout ignores its worktree changes; the user's files are never edited.
    run('git', 'clone', '--no-hardlinks', '--depth', '1', '--branch', meta['upstream_ref'], origin, str(source))
    commit = run('git', 'rev-parse', 'HEAD', cwd=source, capture=True).stdout.strip()
    if commit != meta['upstream_commit']:
        raise SystemExit(f'Unsupported upstream commit: {commit}; expected {meta["upstream_commit"]}.')
    for key, name in [('upstream_license_sha256', 'LICENSE'),
                      ('upstream_notices_sha256', 'THIRD-PARTY-LICENSES.txt')]:
        if digest(source / name) != meta[key]:
            raise SystemExit('Upstream license notice checksum mismatch: ' + name)
    run('git', 'apply', '--check', str(patch), cwd=source)
    run('git', 'apply', str(patch), cwd=source)
    print(f'Prepared Flea {meta["upstream_ref"]} at {source}', flush=True)
    if args.prepare_only:
        return
    command = ['cargo', 'build', '--locked', '--workspace', '--jobs', str(args.jobs)]
    if args.profile == 'release':
        command.append('--release')
    run(*command, cwd=source)
    target = Path(os.getenv('CARGO_TARGET_DIR', source / 'target'))
    if not target.is_absolute():
        target = source / target
    args.output.mkdir(parents=True, exist_ok=True)
    profile = 'release' if args.profile == 'release' else 'debug'
    for name in ['flea', 'flea-gui']:
        shutil.copy2(target / profile / name, args.output / name)
    info = {'upstream_commit': commit, 'patch_sha256': meta['patch_sha256'],
            'architecture': platform.machine(), 'profile': args.profile,
            'binaries': {name: digest(args.output / name) for name in ['flea', 'flea-gui']}}
    (args.output / 'build-info.json').write_text(json.dumps(info, indent=2) + '\n')
    # Keep licenses next to any locally built binaries; source release archives contain no binaries.
    notices = args.output / 'licenses'
    notices.mkdir(exist_ok=True)
    for name in ['LICENSE', 'THIRD-PARTY-LICENSES.txt']:
        shutil.copy2(source / name, notices / ('Flea-' + name))
    print(f'Built and checksummed binaries: {args.output}')


if __name__ == '__main__':
    main()
