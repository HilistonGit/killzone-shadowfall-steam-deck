#!/usr/bin/env python3
"""Capture a checkpoint ONCE with the game closed; never overwrite an existing scenario."""
import argparse
import json
from pathlib import Path
import re
import shutil
from deck_bench import text, tree_hash


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('name')
    p.add_argument('--root', type=Path, default=Path('/home/deck/Games/Killzone'))
    p.add_argument('--from-run', help='Promote a stopped benchmark run checkpoint; never touch player saves')
    a = p.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]+', a.name):
        p.error('Use letters, numbers, _ or - for the checkpoint name')
    for process in Path('/proc').glob('[0-9]*'):
        if text(process / 'comm').strip() == 'gow3-probe':
            raise RuntimeError('Close the game before snapshotting saves')
    root = a.root.resolve()
    user = root / 'user'
    if a.from_run:
        if not re.fullmatch('[A-Za-z0-9_-]+', a.from_run):
            p.error('Invalid run name')
        folder = root / 'bench/runs' / a.from_run
        if json.loads((folder / 'manifest.json').read_text()).get('status') not in ('captured', 'failed'):
            raise RuntimeError('Run is not finished')
        user = folder / 'user'
    for required in ('launcher.json', 'settings.ini', 'ps4/savedata'):
        if not (user / required).exists():
            raise RuntimeError('Missing player data: ' + required)
    dest = root / 'bench/snapshots' / a.name
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(user / 'launcher.json', dest / 'launcher.json')
    shutil.copyfile(user / 'settings.ini', dest / 'settings.ini')
    shutil.copytree(user / 'ps4/savedata', dest / 'savedata')
    print(json.dumps({'snapshot': str(dest), 'sha256': tree_hash(dest)}, indent=2))


if __name__ == '__main__':
    main()
