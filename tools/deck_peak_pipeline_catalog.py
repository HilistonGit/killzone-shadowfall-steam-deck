"""Audit driver pipeline creation during a peak frame against a packaged catalog."""
import argparse
import json
import re
from pathlib import Path


def audit(run, inventory, end_us):
    game = (run / 'capture-game.log').read_text(errors='replace')
    peaks = re.findall(r'Window peak: end_us=(\d+) frame_ms=([\d.]+)', game)
    duration = next(float(ms) for end, ms in peaks if int(end) == end_us)
    start_us = end_us - duration * 1000
    stages = (run / 'capture-compile-stages.log').read_text()
    keys = set()
    overlaps = []
    covered = 0
    last_end = start_us
    pattern = r'key=([0-9a-f]+) stage=(\w+) ms=([\d.]+) end_us=(\d+)'
    for key, stage, ms, end in re.findall(pattern, stages):
        left = max(start_us, int(end) - float(ms) * 1000)
        right = min(end_us, int(end))
        if left < right:
            overlaps.append((left, right))
            if stage == 'driver_gpl':
                keys.add(key)
    # Parent, child and parallel worker intervals can cover the same wall time.
    for left, right in sorted(overlaps):
        covered += max(0, right - max(last_end, left))
        last_end = max(last_end, right)
    packaged = json.loads(inventory.read_text())
    added = {Path(entry).name for entry in json.loads((run / 'shader-recipe-delta.json').read_text())['added']}
    startup = (run / 'runtime-game-head.log').read_text(errors='replace')
    return {
        'driver_pipeline_keys': len(keys),
        'frame_ms': duration,
        'logged_compile_overlap_ms': round(covered / 1000, 3),
        'packaged': sorted(k for k in keys if f'usr/share/kzsf/shader-catalog/g_0x{k}.key' in packaged),
        'missing': sorted(k for k in keys if f'usr/share/kzsf/shader-catalog/g_0x{k}.key' not in packaged),
        'new_in_run_cache': sorted(k for k in keys if f'g_0x{k}.key' in added),
        'catalog_startup': [line for line in startup.splitlines() if line.startswith('Shader catalog:')],
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('end_us', type=int)
    args = parser.parse_args()
    print(json.dumps(audit(args.run, args.inventory, args.end_us), indent=2))
