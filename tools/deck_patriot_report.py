"""Compare fixed Patriot capture windows. Verify screenshots before comparing motion."""
import argparse
import csv
import json
import re
import statistics
from pathlib import Path


def summarize(folder):
    manifest = json.loads((folder / 'manifest.json').read_text())
    if manifest.get('status') != 'captured':
        raise ValueError(f'Incomplete run: {folder}')
    if manifest.get('level_asset_identity') != ['terrorist_attack']:
        raise ValueError('Wrong chapter assets')
    end = manifest['duration_s']
    move = {235: 177, 197: 150}[end]
    with (folder / 'frames.csv').open() as f:
        next(f)
        next(f)
        frames = [(float(r['elapsed']) / 1e9, float(r['frametime']), float(r['gpu_load']))
                  for r in csv.DictReader(f)]
    samples = json.loads((folder / 'telemetry.json').read_text())
    print(folder.name, len(frames), 'frames')
    for a, b in [(0, 60), (60, 80), (80, 105), (105, 135), (135, move), (move, end)]:
        rows = [(dt, t, g) for t, dt, g in frames if a <= t < b]
        if not rows:
            raise ValueError(f'Missing window {a}-{b}')
        ms = sorted(x[0] for x in rows)
        peak, t, _ = max(rows)
        window = [s for s in samples if a <= s['elapsed_s'] < b]
        swap = max(s['VmSwap_mib'] for s in window)
        major = window[-1]['process_major_faults'] - window[0]['process_major_faults']
        print(f'{a}-{b} {1000/statistics.median(ms):.2f}fps p99 {ms[int(.99*len(ms))]:.1f} '
              f'>50 {sum(x>50 for x in ms)} >100 {sum(x>100 for x in ms)} '
              f'max {peak:.1f}@{t:.2f} gpu {statistics.median(x[2] for x in rows):.0f} '
              f'swap {swap:.0f}MiB major {major}')
    log = (folder / 'capture-game.log').read_text(errors='replace')
    for wait, target in re.findall(r'Shaders: waited (\d+) ms for a compile: target (\w+)', log):
        print('Shader wait ms', wait, 'target', target)
    faults = [float(v) for v in re.findall(r'fault handlers: .*?write faults ([\d.]+) ms', log)]
    if faults:
        print('Stall reports', len(faults), 'median write fault ms', statistics.median(faults))
    print('Peak C', max(json.loads(line)['max_sensor_c']
                        for line in (folder / 'thermal.jsonl').read_text().splitlines()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs='+', type=Path)
    for folder in parser.parse_args().folders:
        summarize(folder)

