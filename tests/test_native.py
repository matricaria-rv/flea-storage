import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin/bin'))
from native import URI, list_entries, refresh_native, usage_lines
from storage import Drive, Partition


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.drive = Drive('test', 'Example SSD', 'SATA SSD', 1000, [
            Partition('test1', 'Data', 700, '/mnt/data', .25, 'ext4', 700, 175, 525),
            Partition('test2', 'Offline', 300, None, None, 'btrfs')])

    def refresh(self, **kw):
        return refresh_native(self.root, drives=[self.drive], **kw)

    def test_real_directory_entries(self):
        rows = list_entries(self.root, '/', drives=[self.drive])
        self.assertEqual(rows, [{'name': 'test', 'kind': 'dir', 'size': 1000, 'mtime': 0}])
        rows = list_entries(self.root, '/test', drives=[self.drive])
        self.assertEqual([r['name'] for r in rows], ['test1', 'test2'])
        self.assertTrue(all(r['kind'] == 'dir' for r in rows))

    def test_card_title_and_device_have_separate_fields_in_each_language(self):
        self.drive.name = 'nvme0n1'
        self.drive.kind = 'M.2 SSD'
        self.drive.size = 512*10**9
        self.drive.model = 'A very long vendor model ' * 12
        for language in ('uk', 'en'):
            pages, _ = self.refresh(settings={'language': language, 'show_model': True})
            card = pages[URI]['items'][0]
            self.assertEqual(card['title'], 'M.2 SSD · 512 GB')
            self.assertEqual(card['device'], 'nvme0n1')
            self.assertNotIn('nvme0n1', card['title'])
            self.assertNotIn('\n', card['subtitle'])
            self.assertNotIn('\n', card['status'])
            self.assertEqual(pages[URI+'nvme0n1']['title'], self.drive.model)

    def test_navigation_and_partition_facts(self):
        pages, rows = self.refresh()
        self.assertEqual(rows[0]['opens'], URI + 'test')
        self.assertEqual(pages[URI]['items'][0]['target'], URI + 'test')
        page = pages[URI + 'test']
        self.assertTrue(page['detail'])
        self.assertEqual(page['items'][0]['target'], '/mnt/data')
        self.assertIn('700 B', page['items'][0]['title'])
        self.assertIn('(25%)', page['items'][0]['subtitle'])
        self.assertIn('(75%) · ext4', page['items'][0]['status'])
        self.assertEqual(page['items'][1]['target'], '')
        self.assertIn('Не змонтовано', page['items'][1]['status'])

    def test_identical_refresh_keeps_assets_and_index(self):
        self.refresh()
        before = {p.name: p.stat().st_mtime_ns for p in self.root.glob('assets/*.png')}
        stamp = (self.root / 'pages.json').stat().st_mtime_ns
        self.refresh()
        self.assertEqual(stamp, (self.root / 'pages.json').stat().st_mtime_ns)
        self.assertEqual(before, {p.name: p.stat().st_mtime_ns for p in self.root.glob('assets/*.png')})

    def test_usage_and_theme_invalidate_image_names(self):
        pages, _ = self.refresh()
        before = pages[URI]['items'][0]['icon']
        self.drive.parts[0].used = .9
        pages, _ = self.refresh()
        self.assertNotEqual(before, pages[URI]['items'][0]['icon'])
        with patch('native.palette', return_value=((240, 240, 240), (0, 0, 0), (250, 0, 0))):
            colored, _ = self.refresh()
        self.assertNotEqual(pages[URI]['items'][0]['icon'], colored[URI]['items'][0]['icon'])

    def test_hot_unplug_and_unmount(self):
        self.refresh()
        self.drive.parts[0].mount = None
        pages, _ = self.refresh()
        self.assertEqual(pages[URI + 'test']['items'][0]['target'], '')
        refresh_native(self.root, drives=[])
        doc = json.loads((self.root / 'pages.json').read_text())
        self.assertEqual(list(doc['pages']), [URI])
        self.assertEqual(doc['pages'][URI]['items'], [])

    def test_reject_unknown_and_traversal_paths(self):
        for path in ['/missing', '/../test', '/test/../', 'relative']:
            with self.assertRaises(ValueError):
                list_entries(self.root, path, drives=[self.drive])

    def test_read_only_protocol(self):
        runner = Path(__file__).resolve().parents[1] / 'plugin/bin/run'
        messages = [{'op': 'hello', 'settings': {}}, {'op': 'delete', 'paths': ['/test']},
                    {'op': 'rename', 'path': '/test', 'to': 'broken'}, {'op': 'cancel'}]
        result = subprocess.run([str(runner)], input=''.join(json.dumps(m) + '\n' for m in messages),
                                text=True, capture_output=True, check=True,
                                env={**os.environ, 'FLEA_STORAGE_ROOT': str(self.root)})
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([r['op'] for r in replies], ['ready', 'error', 'error'])

    def test_available_first_then_capacity_in_every_list(self):
        offline = Drive('offline', 'Offline', 'HDD', 9000, [Partition('p', 'P', 9000)])
        small = Drive('small', 'Small', 'SSD', 500, [Partition('p', 'P', 500, '/')])
        self.drive.parts = [Partition('offline', 'Offline', 900),
                            Partition('small', 'Small', 100, '/small'),
                            Partition('large', 'Large', 700, '/large'),
                            Partition('unallocated', '—', 1000)]
        drives = [offline, small, self.drive]
        pages, rows = refresh_native(self.root, {'sidebar_partitions': True}, drives=drives)
        self.assertEqual([i['name'] for i in pages[URI]['items']], ['test', 'small', 'offline'])
        self.assertEqual([i['name'] for i in pages[URI+'test']['items']],
                         ['large', 'small', 'offline', 'unallocated'])
        self.assertEqual([r['id'] for r in rows],
                         ['test', 'test-large', 'test-small', 'small', 'small-p', 'offline'])
        entries = list_entries(self.root, '/', drives=drives)
        self.assertEqual([r['name'] for r in entries], ['test', 'small', 'offline'])

    def test_used_and_available_gb_respect_reserved_blocks(self):
        lines = usage_lines(1000*10**9, 600*10**9, 350*10**9)
        self.assertEqual(lines, ('Зайнято: 600.0 ГБ (60%)', 'Доступно: 350.0 ГБ (35%)'))
        self.assertIsNone(usage_lines(None, None, None))

    def test_drive_summary_only_counts_known_mounted_filesystems_once(self):
        self.drive.parts = [Partition('a', 'A', 1000*10**9, '/same', .6, 'btrfs',
                                     1000*10**9, 600*10**9, 350*10**9),
                            Partition('b', 'B', 1000*10**9, '/same', .6, 'btrfs',
                                     1000*10**9, 600*10**9, 350*10**9),
                            Partition('c', 'Offline', 2000*10**9)]
        pages, _ = self.refresh()
        self.assertIn('600.0 ГБ (60%)', pages[URI]['items'][0]['subtitle'])
        self.assertIn('350.0 ГБ (35%)', pages[URI+'test']['subtitle'])


if __name__ == '__main__':
    unittest.main()
