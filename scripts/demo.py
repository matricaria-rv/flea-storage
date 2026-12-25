#!/usr/bin/env python3
"""Generate synthetic page data and an optional demo-only plugin copy."""
import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'plugin/bin'))
from storage import Drive, Partition
from native import refresh_native


def drives():
    data = json.loads((ROOT / 'docs/demo-inventory.json').read_text())
    return [Drive(**{**drive, 'parts': [Partition(**p) for p in drive['parts']]}) for drive in data]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--plugin-dir', type=Path)
    args = parser.parse_args()
    refresh_native(args.output, {'language': 'en'}, drives())
    if args.plugin_dir:
        shutil.copytree(ROOT / 'plugin', args.plugin_dir)
        shutil.copy2(ROOT / 'docs/demo-inventory.json', args.plugin_dir / 'bin/demo-inventory.json')
        (args.plugin_dir / 'bin/run').write_text('''#!/usr/bin/env python3
from pathlib import Path
import json
import storage
from storage import Drive, Partition
def demo_inventory(*args, **kwargs):
    data = json.loads((Path(__file__).parent / 'demo-inventory.json').read_text())
    return [Drive(**{**d, 'parts': [Partition(**p) for p in d['parts']]}) for d in data]
storage.inventory = demo_inventory
storage.main()
''')
        (args.plugin_dir / 'bin/run').chmod(0o755)
    print('Synthetic data written; no real devices were queried.')


if __name__ == '__main__':
    main()
