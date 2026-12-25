import sys, tempfile, unittest, os
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'plugin/bin'))
from storage import Drive, Partition, drive_kind, inventory, split_rect, render, refresh, palette, navigation_target, render_partition, filesystem_usage

class StorageTests(unittest.TestCase):
    def test_kinds(self):
        cases=[({'name':'sda','rota':True},'HDD'),({'name':'nvme0n1','tran':'nvme'},'M.2 SSD'),({'name':'sda','tran':'sata','rota':False},'SATA SSD'),({'name':'sdb','tran':'usb','rota':False},'USB'),({'name':'mmcblk0','rm':True},'SD'),({'name':'fd0'},'FDD'),({'name':'sr0','type':'rom'},'DVD')]
        for n,k in cases:self.assertEqual(drive_kind(n),k)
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
        for kind in ['HDD','M.2 SSD','SATA SSD','FDD','USB','SD','DVD','Unknown']:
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
