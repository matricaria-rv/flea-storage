"""Reversible user launchers and opt-in default application integration."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Integration:
    def __init__(self, root):
        self.root = root
        self.index = root / 'integration.json'
        self.records = json.loads(self.index.read_text()) if self.index.exists() else {}
        self.original_records = json.loads(json.dumps(self.records))
        self.undo = {}
        self.backups = root / 'integration-backups'
        self.backups.mkdir(exist_ok=True)

    def save(self):
        self.index.write_text(json.dumps(self.records, indent=2) + '\n')

    def write(self, path, text, executable=False):
        key = str(path)
        old = path.read_bytes() if path.exists() else None
        if key not in self.undo:
            self.undo[key] = (old, path.stat().st_mode if old is not None else None)
        if key not in self.records:
            backup = self.backups / sha(key.encode())
            if old is not None:
                shutil.copy2(path, backup)
            self.records[key] = {'backup': str(backup) if old is not None else None}
        elif old is not None and sha(old) != self.records[key].get('installed'):
            raise RuntimeError(f'Refusing to overwrite a launcher changed outside Flea Storage: {path}')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if executable:
            path.chmod(0o755)
        self.records[key]['installed'] = sha(text.encode())
        self.save()

    def managed_block(self, path, begin, end, body):
        content = path.read_text() if path.exists() else ''
        block = begin + '\n' + body.rstrip() + '\n' + end
        if begin in content and end in content:
            start, stop = content.index(begin), content.index(end) + len(end)
            content = content[:start] + block + content[stop:]
        else:
            content = content.rstrip() + '\n\n' + block + '\n'
        self.write(path, content)

    def restore(self):
        conflicts = []
        for key, record in self.records.items():
            path = Path(key)
            if path.exists() and sha(path.read_bytes()) != record['installed']:
                conflicts.append(key)
        if conflicts:
            return conflicts
        for key, record in self.records.items():
            path = Path(key)
            if record['backup']:
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(record['backup'], path)
            else:
                path.unlink(missing_ok=True)
        return conflicts

    def rollback(self):
        for key, (content, mode) in self.undo.items():
            path = Path(key)
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(content)
                path.chmod(mode & 0o777)
        self.records = self.original_records
        self.save()


def desktop(exec_line, icon):
    return f'''[Desktop Entry]
Type=Application
Name=Flea Storage
GenericName=File Manager
Comment=Independent, unofficial storage extension for Flea
Exec={exec_line} --gui %f
Icon={icon}
Terminal=false
Categories=System;FileTools;FileManager;
MimeType=inode/directory;
Keywords=files;folder;manager;storage;
StartupWMClass=com.thisisgm.flea
'''


def register(root, user, set_default=False):
    integrations = Integration(root)
    try:
        register_files(integrations, root, user, set_default)
        refresh(user, set_default)
    except Exception:
        integrations.rollback()
        raise


def register_files(integrations, root, user, set_default):
    launcher = Path(user['bin']) / 'flea-storage'
    interpreter = shlex.quote(shutil.which('python3') or 'python3')
    command = f'{interpreter} {shlex.quote(str(root / "current/app/runtime/launcher.py"))} {shlex.quote(str(root))} "$@"'
    integrations.write(launcher, '#!/usr/bin/env bash\nset -euo pipefail\nexec ' + command + '\n', True)
    # /usr/bin/env avoids the xdg-utils parser's handling of a quoted executable path.
    escaped = str(launcher).replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%')
    exec_line = f'/usr/bin/env "{escaped}"'
    icon = root / 'current/app/plugin/mark.svg'
    applications = Path(user['data']) / 'applications'
    integrations.write(applications / 'flea-storage.desktop', desktop(exec_line, icon))
    if set_default:
        integrations.write(applications / 'com.thisisgm.flea.desktop', desktop(exec_line, icon))
        config = Path(user['config'])
        mime = config / 'mimeapps.list'
        import configparser
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        parser.optionxform = str
        if mime.exists():
            parser.read(mime)
        if not parser.has_section('Default Applications'):
            parser.add_section('Default Applications')
        parser.set('Default Applications', 'inode/directory', 'com.thisisgm.flea.desktop')
        import io
        output = io.StringIO()
        parser.write(output, space_around_delimiters=False)
        integrations.write(mime, output.getvalue())
        bindings = config / 'hypr/bindings.lua'
        if bindings.exists():
            body = ('o.rebind("SUPER + SHIFT + F", "Flea Storage", { launch = ' + json.dumps(shlex.quote(str(launcher)) + ' --gui') + ' })\n'
                    'o.rebind("SUPER + ALT + SHIFT + F", "Flea Storage (cwd)", { launch = ' + json.dumps(shlex.quote(str(launcher)) + ' --gui "$(omarchy-cmd-terminal-cwd)"') + ' })')
            integrations.managed_block(bindings, '-- BEGIN flea-storage default', '-- END flea-storage default', body)
        bashrc = Path(user['home']) / '.bashrc'
        integrations.managed_block(bashrc, '# BEGIN flea-storage default', '# END flea-storage default',
                                   f'flea() {{ {shlex.quote(str(launcher))} "$@"; }}')
        helper = Path('/usr/lib/flea/flea-filemanager1')
        if helper.is_file():
            value = str(launcher).replace('"', '\\"')
            integrations.write(Path(user['data']) / 'dbus-1/services/org.freedesktop.FileManager1.service',
                               '[D-BUS Service]\nName=org.freedesktop.FileManager1\n'
                               f'Exec=/usr/bin/env "FLEA_BIN={value}" {helper}\n')


def refresh(user, reload_hypr=False):
    for command in [['update-desktop-database', str(Path(user['data']) / 'applications')]]:
        if shutil.which(command[0]):
            subprocess.run(command, check=True)
    if reload_hypr and os.environ.get('HYPRLAND_INSTANCE_SIGNATURE') and shutil.which('hyprctl'):
        subprocess.run(['hyprctl', 'reload'], check=True)
        errors = subprocess.check_output(['hyprctl', 'configerrors'], text=True).strip()
        if errors and errors != 'ok':
            raise RuntimeError('Hyprland config errors: ' + errors)
