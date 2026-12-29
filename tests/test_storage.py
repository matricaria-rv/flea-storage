import sys, tempfile, unittest, os
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugin/bin'))
from storage import Drive, Partition, drive_kind, inventory, split_rect, render, refresh, palette, navigation_target, render_partition, filesystem_usage, usb_properties

class StorageTests(unittest.TestCase):
    def test_kinds(self):
        cases=[({'name':'sda','rota':True},'HDD'),({'name':'nvme0n1','tran':'nvme'},'M.2 SSD'),({'name':'sda','tran':'sata','rota':False},'SATA SSD'),({'name':'sdb','tran':'usb','rota':False,'rm':True},'USB Flash'),({'name':'mmcblk0','rm':True},'SD'),({'name':'fd0'},'FDD'),({'name':'sr0','type':'rom'},'DVD')]
        for n,k in cases:self.assertEqual(drive_kind(n),k)
    def test_usb_classification_uses_removability_and_physical_evidence(self):
        base = {'name': 'sdb', 'tran': 'usb', 'type': 'disk'}
        cases = [
            ({'rota': True, 'rm': True, 'model': 'ProductCode'}, {}, 'USB Flash'),
            ({'rota': '1', 'rm': '1'}, {}, 'USB Flash'),
            ({'rota': '0', 'rm': '0'}, {}, 'USB SSD'),
            ({'rota': True, 'rm': False, 'hotplug': True}, {}, 'USB HDD'),
            ({'rota': False, 'rm': False, 'hotplug': True}, {}, 'USB SSD'),
            ({'rota': None, 'rm': False}, {}, 'USB Drive'),
            ({'rota': True, 'rm': True}, {'ID_ATA': '1'}, 'USB HDD'),
            ({'rota': False, 'rm': True}, {'ID_ATA': '1'}, 'USB SSD'),
            ({'rota': True, 'rm': True}, {'ID_ATA_ROTATION_RATE_RPM': '5400'}, 'USB HDD'),
            ({'rota': True, 'rm': True}, {'ID_ATA_ROTATION_RATE_RPM': '0'}, 'USB SSD'),
            ({'rota': True, 'rm': True, 'model': 'Portable NVMe SSD'}, {}, 'USB SSD'),
            ({'rota': True, 'rm': True, 'model': 'External HDD'}, {}, 'USB HDD'),
            ({'rota': True, 'rm': False, 'model': 'DataTraveler 3.0'}, {}, 'USB Flash'),
            ({'rota': True, 'rm': False}, {'ID_DRIVE_THUMB': '1'}, 'USB Flash'),
            ({'rota': False, 'rm': True}, {'ID_DRIVE_FLASH_SD': '1'}, 'SD'),
            ({'tran': None, 'rm': True}, {'ID_BUS': 'usb'}, 'USB Flash'),
        ]
        for node, props, expected in cases:
            with self.subTest(node=node, props=props):
                self.assertEqual(drive_kind({**base, **node}, props), expected)
        # Neither capacity nor hotplug alone identifies a flash drive.
        for size in (16*10**9, 2*10**12):
            self.assertEqual(drive_kind({**base, 'size': size, 'rm': False, 'rota': True}), 'USB HDD')
        self.assertEqual(drive_kind({'name':'sda','tran':'sata','rota':'0'}), 'SATA SSD')
        self.assertEqual(drive_kind({'name':'mmcblk0','rm':'0'}), 'eMMC')

    def test_optional_udev_is_bounded_and_drops_private_properties(self):
        with patch('storage.subprocess.check_output', return_value='ID_BUS=usb\nID_DRIVE_THUMB=1\nID_SERIAL=private\n') as run:
            self.assertEqual(usb_properties('sdb'), {'ID_BUS':'usb', 'ID_DRIVE_THUMB':'1'})
            self.assertEqual(run.call_args.kwargs['timeout'], 1)
        with patch('storage.subprocess.check_output', side_effect=FileNotFoundError):
            self.assertEqual(usb_properties('sdb'), {})
        with patch('storage.subprocess.check_output') as run:
            self.assertEqual(usb_properties('../sdb'), {})
            run.assert_not_called()

    def test_live_inventory_uses_udev_without_querying_host_for_fixtures(self):
        node = {'name':'sdb','tran':'usb','type':'disk','size':16*10**9,'rota':True,'rm':True}
        with patch('storage.command', return_value={'blockdevices':[node]}), patch('storage.usb_properties', return_value={'ID_ATA':'1'}) as probe:
            self.assertEqual(inventory(mounts={})[0].kind, 'USB HDD')
            probe.assert_called_once_with('sdb')
        with patch('storage.usb_properties') as probe:
            self.assertEqual(inventory([node], {})[0].kind, 'USB Flash')
            probe.assert_not_called()

    def test_usb_flash_artwork_has_connector_and_vertical_usage(self):
        colors = ((230, 230, 230), (10, 10, 10), (255, 80, 30))
        d = Drive('test', 'Flash', 'USB Flash', 100, [Partition('a', 'A', 100, used=.5)])
        image = render(d, colors, settings={'labels':False, 'rect_fill':'horizontal'}, artwork=True)
        self.assertEqual(image.size, (640, 440))
        self.assertEqual(image.getpixel((250, 100))[:3], colors[0])
        self.assertEqual(image.getpixel((250, 280))[:3], colors[2])
        self.assertGreater(image.getpixel((246, 400))[3], 0)
        self.assertEqual(image.getpixel((120, 200))[3], 0)
        unknown = render(Drive('test','Flash','USB Flash',100,[Partition('a','A',100)]), colors, artwork=True)
        self.assertNotEqual(unknown.tobytes(), image.tobytes())
    def test_inventory_no_mount(self):
        nodes=[{'name':'zram0','size':1000,'type':'disk'}, {'name':'sda','size':1000,'type':'disk','rota':True,'children':[{'name':'sda1','size':600,'type':'part'}]}]
        d=inventory(nodes,{})
        self.assertEqual(len(d),1);self.assertIsNone(d[0].parts[0].used)
    def test_statvfs_available_excludes_reserved_blocks(self):
        sample=SimpleNamespace(f_blocks=1000,f_bfree=400,f_bavail=350,f_frsize=4096,f_bsize=4096)
        with patch('storage.os.statvfs',return_value=sample):
            self.assertEqual(filesystem_usage('/mounted'),(4096000,2457600,1433600))
        with patch('storage.os.statvfs',side_effect=OSError):
            self.assertIsNone(filesystem_usage('/gone'))
    def test_area(self):
        parts=[Partition('a','A',30),Partition('b','B',70)]
        result=split_rect(parts,(0,0,100,100))
        for p,(_,_,w,h) in result:self.assertAlmostEqual(w*h,p.size*100)
    def test_decrypted_filesystem_and_preferred_mount(self):
        nodes=[{'name':'sda','size':1000,'type':'disk','children':[
            {'name':'sda1','type':'part','size':1000,'fstype':'crypto_LUKS','children':[
                {'name':'dm-0','type':'crypt','fstype':'btrfs','mountpoints':['/home','/']}]}]}]
        result=inventory(nodes,{'sda1':'/','dm-0':'/'})
        self.assertEqual(result[0].parts[0].mount,'/')
        self.assertEqual(result[0].parts[0].fstype,'btrfs')
        # The decrypted alias may expose several mountpoints without its own findmnt alias.
        self.assertEqual(inventory(nodes,{'sda1':'/'})[0].parts[0].fstype,'btrfs')
    def test_render_all_types(self):
        for kind in ['HDD','M.2 SSD','SATA SSD','FDD','USB','USB Flash','USB HDD','USB SSD','USB Drive','SD','DVD','Unknown']:
            d=Drive('test','Model',kind,100,[Partition('a','A',60,used=.4),Partition('b','B',40)])
            img=render(d,palette());self.assertEqual(img.size,(640,640));self.assertEqual(img.mode,'RGBA')
    def test_native_artwork_keeps_full_drive_outline(self):
        d=Drive('test','Model','HDD',100,[Partition('a','A',100,used=.4)])
        img=render(d,palette(),artwork=True)
        self.assertEqual(img.size,(640,440))
        self.assertGreater(img.getpixel((320,420))[3],0)
    def test_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);d=Drive('test','Model','HDD',100,[Partition('a','A',100,mount='/',used=.5)])
            rows=refresh(root,drives=[d]);self.assertEqual(len(rows),2)
            self.assertTrue((root/'drives/test/A - a.png').is_file())
            self.assertEqual(navigation_target(root,str(root/'drives/test/A - a.png'),[d]),Path('/'))
            self.assertEqual(navigation_target(root,str(root/'overview/HDD - test.png'),[d]),root/'drives/test')
            self.assertIsNone(navigation_target(root,'/tmp/arbitrary.png',[d]))
            image=root/'overview/HDD - test.png';mtime=image.stat().st_mtime_ns
            refresh(root,drives=[d]);self.assertEqual(mtime,image.stat().st_mtime_ns)
            other=root/'overview/user.png';other.touch();refresh(root,drives=[])
            self.assertFalse(image.exists());self.assertTrue(other.exists())

    def test_settings(self):
        d=Drive('test','Model','HDD',100,[Partition('a','A',100,used=.5)])
        original=render(d,palette())
        changed=render(d,palette({'color_mode':'custom','custom_color':'#ff0000'}),settings={'scale':'compact','circular_fill':'radial','labels':False})
        self.assertNotEqual(original.tobytes(),changed.tobytes())
        self.assertEqual(render_partition(d.parts[0],palette()).size,(640,640))
    def test_unmounted_navigation(self):
        root=Path('/tmp/storage')
        d=Drive('test','Model','HDD',100,[Partition('a','A',100)])
        with self.assertRaises(ValueError):navigation_target(root,str(root/'drives/test/A - a.png'),[d])
    def test_migrate_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'drives/test';folder.mkdir(parents=True)
            (folder/'A - a').symlink_to('/')
            (folder/'unrelated').symlink_to('/')
            d=Drive('test','Model','HDD',100,[Partition('a','A',100,mount='/',used=.5)])
            refresh(root,drives=[d])
            self.assertFalse((folder/'A - a').is_symlink());self.assertTrue((folder/'unrelated').is_symlink())
            self.assertTrue((folder/'A - a.png').is_file())

if __name__=='__main__':unittest.main()
