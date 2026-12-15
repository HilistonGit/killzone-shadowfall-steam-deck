"""Check paired Growth Chamber traces. Visually verify selected cards and paths separately."""
import csv
import hashlib
import json
import re
from pathlib import Path
from statistics import median

from deck_grounded_report import screen
from deck_patriot_report import excess_ms


def check(folder, variant):
    m = json.loads((folder / 'manifest.json').read_text())
    route = m['route']
    settings = route['settings']
    point = route['requested_checkpoint']
    env = m['overrides']
    if not (route['requested_chapter'] == 3 and point in (5, 6)
            and m['level_asset_identity'] == ['the_cassandra']
            and m['resolution'] == '720p' and not m['frame_generation']
            and m['temperature_limit_c'] == 80 and m['power_state_stable']
            and not route['gamescope_fps_limit'] and settings['lod_distance'] == '50'
            and settings['fps_limit'] == '30' and env['GOW3_BENCH_SURVIVAL'] == '1'):
        raise ValueError(f'Unexpected run conditions in {folder}')
    profile = (folder / 'capture-errors.log').read_text(errors='replace')
    flags = re.findall(r'SectionProfile: name=Section_Growth_Chamber timer_labels=(\d) guarded_copy=(\d) direct_copy=(\d)', profile)
    if set(flags) != {(str(variant),) * 3}:
        raise ValueError(f'Unexpected section flags {flags}')
    report = screen(folder)
    if set(report['sections']) != {'Section_Growth_Chamber'}:
        raise ValueError(report['sections'])
    data = folder / 'frames.csv'
    if hashlib.sha256(data.read_bytes()).hexdigest() != m['frames_sha256']:
        raise ValueError('Frame data changed')
    with data.open() as f:
        header = next(line for line in f if line.startswith('fps,frametime,'))
        rows = [(float(r['elapsed'])/1e9, float(r['frametime']))
                for r in csv.DictReader(f, fieldnames=header.strip().split(','))]
    samples = json.loads((folder / 'telemetry.json').read_text())
    out = dict(point=point, profile=variant, compile_ms=report['compile_waits_ms'],
               swap_mib=round(max(s['VmSwap_mib'] for s in samples)), windows=[])
    for start, end in [(0, 10), (10, 40), (40, 100)]:
        ms = sorted(dt for t, dt in rows if start <= t < end)
        out['windows'].append(dict(start=start, median_fps=round(1000/median(ms),2),
            p95=round(ms[int(len(ms)*.95)],1), p99=round(ms[int(len(ms)*.99)],1),
            peak=round(ms[-1],1), over50=sum(x>50 for x in ms),
            over100=sum(x>100 for x in ms), excess_ms=round(excess_ms(rows,start,end))))
    for key in ('KZSF_COURTYARD_PROFILE', 'KZSF_TIMER_LABEL_LEVEL',
                'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
        env.pop(key, None)
    conditions = {k:m[k] for k in ('build_sha256','route','snapshot_sha256','settings_sha256',
                  'profile','duration_s','warmup_s','overrides','cache_seed','cache_state','hz')}
    return conditions, out


def compare(a, b):
    left, control = check(a, 0)
    right, candidate = check(b, 1)
    if left != right:
        raise ValueError([k for k in left if left[k] != right[k]])
    return control, candidate


if __name__ == '__main__':
    import sys
    for result in compare(*map(Path,sys.argv[1:])):
        print(json.dumps(result))
