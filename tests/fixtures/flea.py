#!/usr/bin/env python3
"""Test double for the CLI protocol, not a substitute for the native GUI smoke test."""
import json
import os
from pathlib import Path
import shutil
import sys

args = sys.argv[1:]
if args == ['--version']:
    print('0.4.3')
    raise SystemExit(0)
state = Path(os.environ['XDG_STATE_HOME']) / 'flea/ui.json'
config = Path(os.environ['XDG_CONFIG_HOME']) / 'flea/plugins'
state.parent.mkdir(parents=True, exist_ok=True)
config.mkdir(parents=True, exist_ok=True)
doc = json.loads(state.read_text()) if state.exists() else {'plugins': {}}

def save():
    state.write_text(json.dumps(doc))

def merge(left, right):
    for key, value in right.items():
        if isinstance(value, dict) and isinstance(left.get(key), dict):
            merge(left[key], value)
        else:
            left[key] = value

if args[0] == '--ui-state':
    if len(args) > 1:
        merge(doc, json.loads(args[1]))
        save()
    print(json.dumps(doc))
elif args[0] == 'plugin':
    operation = args[1]
    if operation == 'validate':
        assert json.loads((Path(args[2]) / 'manifest.json').read_text())['id'] == 'matricaria.storage'
    elif operation == 'add':
        if os.environ.get('FAKE_FLEA_FAIL_ADD'):
            raise SystemExit('deliberate plugin preparation failure')
        source = Path(args[2])
        identity = json.loads((source / 'manifest.json').read_text())['id']
        shutil.copytree(source, config / identity)
    elif operation == 'remove':
        shutil.rmtree(config / args[2])
        doc.setdefault('plugins', {}).pop(args[2], None)
        save()
    elif operation in ['enable', 'disable']:
        doc.setdefault('plugins', {}).setdefault(args[2], {})['enabled'] = operation == 'enable'
        save()
else:
    print(json.dumps({'args': args, 'config': os.environ['XDG_CONFIG_HOME'],
                      'state': os.environ['XDG_STATE_HOME'], 'cache': os.environ['FLEA_STORAGE_ROOT']}))
