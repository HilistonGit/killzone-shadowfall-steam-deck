"""Summarize opt-in runtime pad diagnostics without interpreting HUD icons."""
import argparse
import json
import re
from pathlib import Path

PATTERN = re.compile(r'PadTrace t=(\d+) sources=([0-9a-f]+) host=(\d+):(\d+),(\d+) final=([0-9a-f]+) touch=(\d+):(\d+),(\d+),(\d+);(\d+),(\d+),(\d+)')

def analyze(path):
    counts = dict(samples=0, physical_touch_samples=0, delivered_touch_samples=0,
                  touch_click_samples=0, invalid_coordinates=0)
    gestures = {name: 0 for name in ('up', 'down', 'left', 'right')}
    held = 0
    start = end = None
    for line in Path(path).open(encoding='utf-8', errors='replace'):
        m = PATTERN.search(line)
        if not m:
            continue
        v = m.groups()
        t, sources, host, final, touches = int(v[0]), int(v[1],16), int(v[2]), int(v[5],16), int(v[6])
        if start is None:
            start = t
        end = t
        counts['samples'] += 1
        counts['physical_touch_samples'] += host > 0
        counts['delivered_touch_samples'] += touches > 0
        counts['touch_click_samples'] += bool(final & 0x100000)
        for i, name in enumerate(gestures):
            mask = 0x02000000 << i
            gestures[name] += bool(sources & mask and not held & mask)
        held = sources
        for offset in (8,11)[:min(touches,2)]:
            counts['invalid_coordinates'] += not (0 <= int(v[offset]) <= 1919 and 0 <= int(v[offset+1]) <= 942)
    return dict(**counts, observed_s=(end-start)/1e6 if start is not None else 0, gesture_edges=gestures)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    args = parser.parse_args()
    print(json.dumps(analyze(args.log), indent=2))
