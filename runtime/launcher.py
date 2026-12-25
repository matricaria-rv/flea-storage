#!/usr/bin/env python3
"""Launch the installed adapter with an isolated profile and real XDG Places."""
import json
import os
from pathlib import Path
import sys


def xdg(name, fallback):
    return Path(os.environ.get(name) or Path.home() / fallback)


def environment(root):
    config = root / 'profile/config'
    state = root / 'profile/state'
    saved = json.loads((root / 'installation.json').read_text())
    cache_home = Path(os.environ.get('FLEA_STORAGE_USER_CACHE_HOME') or saved['user_cache'])
    cache = cache_home / 'flea-storage'
    original_config = Path(os.environ.get('FLEA_STORAGE_USER_CONFIG_HOME')
                           or os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    if original_config.resolve() == config.resolve():
        original_config = Path(saved['user_config'])
    original_state = Path(os.environ.get('FLEA_STORAGE_USER_STATE_HOME') or saved['user_state'])
    config.mkdir(parents=True, exist_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    for name in ['user-dirs.dirs', 'user-dirs.locale']:
        source, dest = original_config / name, config / name
        if source.is_file():
            content = source.read_bytes()
            if not dest.is_file() or dest.read_bytes() != content:
                temp = config / f'.{name}.{os.getpid()}.tmp'
                temp.write_bytes(content)
                os.replace(temp, dest)
    theme = state / 'omarchy/current'
    if not theme.exists() and not theme.is_symlink():
        theme.parent.mkdir(parents=True, exist_ok=True)
        theme.symlink_to(original_state / 'omarchy/current', target_is_directory=True)
    return {**os.environ, 'XDG_CONFIG_HOME': str(config), 'XDG_STATE_HOME': str(state),
            'XDG_CACHE_HOME': str(cache), 'FLEA_STORAGE_ROOT': str(cache / 'storage'),
            'FLEA_STORAGE_USER_CONFIG_HOME': str(original_config),
            'FLEA_STORAGE_USER_STATE_HOME': str(original_state),
            'FLEA_STORAGE_USER_CACHE_HOME': str(cache_home),
            'FLEA_BIN': str(root / 'current/bin/flea')}


def main():
    root = Path(sys.argv[1]).absolute()
    if not (root / '.flea-storage-install').is_file():
        raise SystemExit('Flea Storage is not installed at this location.')
    if sys.argv[2:3] == ['--uninstall']:
        manager = root / 'current/app/scripts/manage.py'
        os.execv(sys.executable, [sys.executable, str(manager), 'uninstall', '--prefix', str(root), *sys.argv[3:]])
    binary = root / 'current/bin/flea'
    arguments = sys.argv[2:] or ['plugin://matricaria.storage/']
    os.execve(binary, [str(binary), *arguments], environment(root))


if __name__ == '__main__':
    main()
