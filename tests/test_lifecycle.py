import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / 'runtime'))
import integration
import launcher as runtime_launcher


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='flea install test ')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'installed application'
        self.bin = self.base / 'user bin'
        self.binaries = self.base / 'built binaries'
        self.binaries.mkdir()
        shutil.copy2(PACKAGE / 'tests/fixtures/flea.py', self.binaries / 'flea')
        (self.binaries / 'flea-gui').write_text('#!/bin/sh\nexit 0\n')
        for name in ['flea', 'flea-gui']:
            (self.binaries / name).chmod(0o755)
        meta = json.loads((PACKAGE / 'release.json').read_text())
        info = {key: meta[key] for key in ['upstream_commit', 'patch_sha256']}
        info.update(architecture=platform.machine(), binaries={
            name: hashlib.sha256((self.binaries / name).read_bytes()).hexdigest()
            for name in ['flea', 'flea-gui']})
        (self.binaries / 'build-info.json').write_text(json.dumps(info))
        self.env = {**os.environ, 'XDG_CONFIG_HOME': str(self.base / 'config'),
                    'XDG_STATE_HOME': str(self.base / 'state'),
                    'XDG_DATA_HOME': str(self.base / 'data'), 'XDG_CACHE_HOME': str(self.base / 'cache'),
                    'PATH': str(self.binaries) + os.pathsep + os.environ['PATH']}
        self.env.pop('HYPRLAND_INSTANCE_SIGNATURE', None)
        config = Path(self.env['XDG_CONFIG_HOME'])
        config.mkdir()
        (config / 'user-dirs.dirs').write_text('XDG_DOCUMENTS_DIR="$HOME/Documents"\n')

    def manage(self, action='install', *extra, ok=True, env=None):
        command = [sys.executable, str(PACKAGE / 'scripts/manage.py'), action,
                   '--prefix', str(self.root), '--bin-dir', str(self.bin)]
        if action in ['install', 'update']:
            command += ['--binaries-dir', str(self.binaries)]
        result = subprocess.run([*command, *extra], env=env or self.env, text=True, capture_output=True)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def test_install_launch_update_uninstall_preserve_profile_and_restore_launcher(self):
        desktop = Path(self.env['XDG_DATA_HOME']) / 'applications/flea-storage.desktop'
        desktop.parent.mkdir(parents=True)
        original = '[Desktop Entry]\nName=Previous\nType=Application\nExec=true\n'
        desktop.write_text(original)
        self.manage()
        ui = self.root / 'profile/state/flea/ui.json'
        doc = json.loads(ui.read_text())
        doc['plugins']['matricaria.storage']['settings'] = {'language': 'en', 'show_model': True}
        ui.write_text(json.dumps(doc))
        launcher = self.bin / 'flea-storage'
        result = subprocess.run([str(launcher), '--gui', '/example folder'], env=self.env,
                                text=True, capture_output=True, check=True)
        launched = json.loads(result.stdout)
        self.assertEqual(launched['args'], ['--gui', '/example folder'])
        self.assertEqual(Path(launched['cache']), Path(self.env['XDG_CACHE_HOME']) / 'flea-storage/storage')
        self.assertTrue((self.root / 'profile/config/user-dirs.dirs').is_file())
        self.manage('update')
        # The installed prefix remembers its custom launcher path and can reuse
        # the same verified adapter without a compiler or --binaries-dir.
        reused = subprocess.run([sys.executable, str(PACKAGE / 'scripts/manage.py'),
                                 'update', '--prefix', str(self.root)],
                                env=self.env, text=True, capture_output=True)
        self.assertEqual(reused.returncode, 0, reused.stdout + reused.stderr)
        self.assertEqual(json.loads(ui.read_text())['plugins']['matricaria.storage']['settings'],
                         {'language': 'en', 'show_model': True})
        self.manage('uninstall')
        self.assertFalse(launcher.exists())
        self.assertEqual(desktop.read_text(), original)
        self.assertTrue(ui.is_file())
        self.manage('install')
        self.assertTrue(launcher.is_file())
        self.manage('uninstall', '--purge')
        self.assertFalse(self.root.exists())

    def test_failed_update_keeps_working_release_and_settings(self):
        self.manage()
        target = os.readlink(self.root / 'current')
        ui = self.root / 'profile/state/flea/ui.json'
        before = ui.read_bytes()
        failed = {**self.env, 'FAKE_FLEA_FAIL_ADD': '1'}
        self.manage('update', ok=False, env=failed)
        self.assertEqual(os.readlink(self.root / 'current'), target)
        self.assertEqual(ui.read_bytes(), before)
        self.assertTrue((self.bin / 'flea-storage').is_file())

    def test_wrong_checksum_is_rejected_before_integration(self):
        (self.binaries / 'flea-gui').write_text('modified')
        result = self.manage(ok=False)
        self.assertIn('checksum', result.stderr)
        self.assertFalse((self.bin / 'flea-storage').exists())

    def test_nonempty_unowned_prefix_is_never_removed(self):
        self.root.mkdir()
        important = self.root / 'important.txt'
        important.write_text('keep')
        self.manage('uninstall', '--purge', ok=False)
        self.assertEqual(important.read_text(), 'keep')

    def test_externally_edited_launcher_is_preserved_on_uninstall(self):
        self.manage()
        launcher = self.bin / 'flea-storage'
        launcher.write_text('user replacement')
        self.manage('uninstall', '--purge', ok=False)
        self.assertEqual(launcher.read_text(), 'user replacement')
        self.assertTrue((self.root / 'current').exists())

    def test_optional_defaults_round_trip_without_touching_real_home(self):
        root = self.base / 'defaults'
        root.mkdir()
        user = {'home': str(self.base / 'home'), 'bin': str(self.bin),
                'data': str(self.base / 'defaults-data'), 'config': str(self.base / 'defaults-config')}
        home, config = Path(user['home']), Path(user['config'])
        home.mkdir()
        (home / '.bashrc').write_text('# my shell settings\n')
        (config / 'hypr').mkdir(parents=True)
        (config / 'hypr/bindings.lua').write_text('-- my bindings\n')
        (config / 'mimeapps.list').write_text('[Default Applications]\ninode/directory=other.desktop\ntext/plain=editor.desktop\n')
        with patch.object(integration, 'refresh'):
            integration.register(root, user, True)
        self.assertIn('inode/directory=com.thisisgm.flea.desktop', (config / 'mimeapps.list').read_text())
        self.assertIn('editor.desktop', (config / 'mimeapps.list').read_text())
        self.assertEqual(integration.Integration(root).restore(), [])
        self.assertEqual((home / '.bashrc').read_text(), '# my shell settings\n')
        self.assertEqual((config / 'hypr/bindings.lua').read_text(), '-- my bindings\n')
        self.assertIn('inode/directory=other.desktop', (config / 'mimeapps.list').read_text())

    def test_registration_failure_restores_created_files(self):
        root = self.base / 'rollback'
        root.mkdir()
        user = {'home': str(self.base / 'home'), 'bin': str(self.bin),
                'data': str(self.base / 'rollback-data'), 'config': str(self.base / 'rollback-config')}
        with patch.object(integration, 'refresh', side_effect=RuntimeError('deliberate failure')):
            with self.assertRaises(RuntimeError):
                integration.register(root, user)
        self.assertFalse((self.bin / 'flea-storage').exists())
        self.assertFalse((Path(user['data']) / 'applications/flea-storage.desktop').exists())

    def test_nested_launch_retains_original_xdg_roots(self):
        self.manage()
        with patch.dict(os.environ, self.env, clear=True):
            first = runtime_launcher.environment(self.root)
        with patch.dict(os.environ, first, clear=True):
            second = runtime_launcher.environment(self.root)
        for key in ['XDG_CONFIG_HOME', 'XDG_STATE_HOME', 'XDG_CACHE_HOME', 'FLEA_STORAGE_ROOT']:
            self.assertEqual(first[key], second[key])


if __name__ == '__main__':
    unittest.main()
