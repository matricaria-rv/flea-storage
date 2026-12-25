#!/usr/bin/env python3
"""Per-user installation lifecycle. Does not write to /usr or require root."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / 'runtime'))
import integration

APP = 'matricaria.storage'


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def user_paths(bin_dir=None):
    home = Path.home()
    return {'home': str(home),
            'config': os.environ.get('XDG_CONFIG_HOME') or str(home / '.config'),
            'state': os.environ.get('XDG_STATE_HOME') or str(home / '.local/state'),
            'cache': os.environ.get('XDG_CACHE_HOME') or str(home / '.cache'),
            'data': os.environ.get('XDG_DATA_HOME') or str(home / '.local/share'),
            'bin': str(bin_dir.absolute()) if bin_dir else str(home / '.local/bin')}


def require_runtime():
    import PIL  # noqa: F401
    for command in ['flea', 'lsblk', 'findmnt']:
        if not shutil.which(command):
            raise RuntimeError(f'Missing dependency: {command}. Install official Flea 0.4.3 and see docs/installation.md.')
    version = subprocess.check_output([shutil.which('flea'), '--version'], text=True).strip()
    if version != '0.4.3':
        raise RuntimeError(f'Flea 0.4.3 is required; found {version}.')


def verify_binaries(directory, meta):
    info = json.loads((directory / 'build-info.json').read_text())
    for key in ['upstream_commit', 'patch_sha256']:
        if info.get(key) != meta[key]:
            raise RuntimeError(f'Unsupported binaries: {key} does not match this release.')
    if info.get('architecture') != platform.machine():
        raise RuntimeError('The binaries were built for a different architecture.')
    for name in ['flea', 'flea-gui']:
        path = directory / name
        if not path.is_file() or not os.access(path, os.X_OK) or digest(path) != info.get('binaries', {}).get(name):
            raise RuntimeError(f'Invalid binary or checksum: {name}')
    if subprocess.check_output([str(directory / 'flea'), '--version'], text=True).strip() != '0.4.3':
        raise RuntimeError('Unsupported Flea binary version.')


def payload_hash(binaries):
    result = hashlib.sha256()
    for folder in ['plugin', 'runtime', 'licenses', 'scripts', 'patches']:
        for path in sorted((PACKAGE / folder).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                result.update(str(path.relative_to(PACKAGE)).encode())
                result.update(path.read_bytes())
    result.update((PACKAGE / 'release.json').read_bytes())
    result.update((binaries / 'build-info.json').read_bytes())
    return result.hexdigest()[:16]


def cli(binary, profile, cache, *arguments):
    env = {**os.environ, 'XDG_CONFIG_HOME': str(profile / 'config'),
           'XDG_STATE_HOME': str(profile / 'state'), 'XDG_CACHE_HOME': str(cache),
           'FLEA_STORAGE_ROOT': str(cache / 'storage'), 'FLEA_BIN': str(binary)}
    result = subprocess.run([str(binary), *arguments], env=env, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f'Flea command failed ({arguments[0]}): {result.stderr.strip()}')
    return result.stdout


def check_closed(root):
    for process in Path('/proc').iterdir():
        if not process.name.isdigit():
            continue
        try:
            binary = (process / 'exe').resolve(strict=True)
            if binary.is_relative_to(root / 'releases'):
                raise RuntimeError('Close the installed Flea Storage windows before updating or uninstalling.')
        except (OSError, PermissionError):
            continue


def install(root, args, user):
    require_runtime()
    check_closed(root)
    meta = json.loads((PACKAGE / 'release.json').read_text())
    binaries = args.binaries_dir.absolute() if args.binaries_dir else PACKAGE / '.build/bin'
    reusable = False
    if args.binaries_dir is None and not args.rebuild and (root / 'current/bin/build-info.json').is_file():
        try:
            verify_binaries(root / 'current/bin', meta)
            binaries, reusable = root / 'current/bin', True
        except (OSError, RuntimeError, ValueError):
            pass
    if args.binaries_dir is None and not reusable:
        command = [sys.executable, str(PACKAGE / 'scripts/build-flea.py'), '--output', str(binaries)]
        if args.source_dir:
            command += ['--source-dir', str(args.source_dir)]
        subprocess.run(command, check=True)
    verify_binaries(binaries, meta)
    release = root / 'releases' / (meta['version'] + '-' + payload_hash(binaries))
    release.parent.mkdir(parents=True, exist_ok=True)
    created = not release.exists()
    if created:
        (release / 'app').mkdir(parents=True)
        for name in ['plugin', 'runtime', 'licenses', 'scripts', 'patches']:
            shutil.copytree(PACKAGE / name, release / 'app' / name,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for name in ['LICENSE', 'NOTICE', 'release.json']:
            shutil.copy2(PACKAGE / name, release / 'app' / name)
        (release / 'bin').mkdir()
        for name in ['flea', 'flea-gui', 'build-info.json']:
            shutil.copy2(binaries / name, release / 'bin' / name)
    staging = Path(tempfile.mkdtemp(prefix='.profile-', dir=root))
    previous = root / '.previous-profile'
    profile = root / 'profile'
    old_target = os.readlink(root / 'current') if (root / 'current').is_symlink() else None
    info_path = root / 'installation.json'
    old_info = info_path.read_bytes() if info_path.exists() else None
    try:
        if profile.exists():
            shutil.copytree(profile, staging, dirs_exist_ok=True, symlinks=True)
        else:
            original = Path(user['state']) / 'flea/ui.json'
            if original.is_file():
                (staging / 'state/flea').mkdir(parents=True)
                shutil.copy2(original, staging / 'state/flea/ui.json')
        cache = Path(user['cache']) / 'flea-storage'
        cache.mkdir(parents=True, exist_ok=True)
        binary = release / 'bin/flea'
        saved = json.loads(cli(binary, staging, cache, '--ui-state')).get('plugins', {}).get(APP)
        plugin = staging / 'config/flea/plugins' / APP
        if plugin.exists():
            cli(binary, staging, cache, 'plugin', 'disable', APP)
            cli(binary, staging, cache, 'plugin', 'remove', APP)
        cli(binary, staging, cache, 'plugin', 'validate', str(release / 'app/plugin'))
        cli(binary, staging, cache, 'plugin', 'add', str(release / 'app/plugin'))
        if saved:
            cli(binary, staging, cache, '--ui-state', json.dumps({'plugins': {APP: saved}}))
        cli(binary, staging, cache, 'plugin', 'enable', APP)
        if previous.exists():
            shutil.rmtree(previous)
        if profile.exists():
            profile.rename(previous)
        staging.rename(profile)
        temporary = root / '.current-new'
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(release.relative_to(root), target_is_directory=True)
        os.replace(temporary, root / 'current')
        old = json.loads((root / 'installation.json').read_text()) if (root / 'installation.json').exists() else {}
        if old and not old.get('installed', False):
            (root / 'integration.json').unlink(missing_ok=True)
        record = {'version': meta['version'], 'installed': True, 'user_config': user['config'],
                  'user_state': user['state'], 'user_cache': user['cache'], 'user': user,
                  'default': args.set_default or old.get('default', False)}
        (root / 'installation.json').write_text(json.dumps(record, indent=2) + '\n')
        integration.register(root, user, record['default'])
        if previous.exists():
            shutil.rmtree(previous)
        print(f'Installed Flea Storage {meta["version"]}. Launch: {Path(user["bin"]) / "flea-storage"}')
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        if previous.exists():
            if profile.exists():
                shutil.rmtree(profile)
            previous.rename(profile)
        elif old_info is None and profile.exists():
            shutil.rmtree(profile)
        if old_target:
            temporary = root / '.current-rollback'
            temporary.unlink(missing_ok=True)
            temporary.symlink_to(old_target, target_is_directory=True)
            os.replace(temporary, root / 'current')
        else:
            (root / 'current').unlink(missing_ok=True)
        if old_info is not None:
            info_path.write_bytes(old_info)
        else:
            info_path.unlink(missing_ok=True)
        # A failed plugin preparation never switches current or removes the working release.
        if created and not ((root / 'current').exists() and (root / 'current').resolve() == release):
            shutil.rmtree(release)
        raise


def uninstall(root, purge=False):
    check_closed(root)
    info = json.loads((root / 'installation.json').read_text())
    conflicts = integration.Integration(root).restore() if info.get('installed', False) else []
    if conflicts:
        raise RuntimeError('Preserved externally edited files; installation retained for manual review:\n' + '\n'.join(conflicts))
    integration.refresh(info['user'], info.get('default', False))
    if purge:
        cache = Path(info['user_cache']) / 'flea-storage'
        if cache.exists():
            shutil.rmtree(cache)
        shutil.rmtree(root)
    else:
        (root / 'current').unlink(missing_ok=True)
        shutil.rmtree(root / 'releases', ignore_errors=True)
        info['installed'] = False
        (root / 'installation.json').write_text(json.dumps(info, indent=2) + '\n')
    print('Uninstalled Flea Storage.' + ('' if purge else ' Profile and backups retained; use --purge to remove them.'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'update', 'uninstall'])
    parser.add_argument('--prefix', type=Path)
    parser.add_argument('--bin-dir', type=Path)
    parser.add_argument('--binaries-dir', type=Path)
    parser.add_argument('--source-dir', type=Path)
    parser.add_argument('--rebuild', action='store_true', help='rebuild the adapter instead of reusing verified installed binaries')
    parser.add_argument('--set-default', action='store_true')
    parser.add_argument('--purge', action='store_true')
    args = parser.parse_args()
    user = user_paths(args.bin_dir)
    root = (args.prefix or Path(user['data']) / 'flea-storage').absolute()
    marker = root / '.flea-storage-install'
    if marker.exists() and marker.read_text() != 'flea-storage install schema 1\n':
        raise SystemExit('Unsupported installation marker; refusing to modify this directory.')
    if root.exists() and any(root.iterdir()) and not marker.is_file():
        raise SystemExit('Refusing to modify a nonempty directory not owned by Flea Storage.')
    if args.action in ['update', 'uninstall'] and not marker.is_file():
        raise SystemExit('Flea Storage is not installed at this prefix.')
    info_path = root / 'installation.json'
    if marker.is_file() and info_path.is_file():
        saved_user = json.loads(info_path.read_text())['user']
        user = {**saved_user, 'bin': str(args.bin_dir.absolute()) if args.bin_dir else saved_user['bin']}
    root.mkdir(parents=True, exist_ok=True)
    marker.write_text('flea-storage install schema 1\n')
    with (root / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == 'uninstall':
            uninstall(root, args.purge)
        else:
            install(root, args, user)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        raise SystemExit(str(error))
