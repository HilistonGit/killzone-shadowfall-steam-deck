"""Paired warm-cache Courtyard transition captures, with no cutscene skip."""
from copy import deepcopy
from deck_patriot_plan import plan


def transition_runs(prefix, build, seed, catalog, variants='ABBA'):
    if not variants or set(variants) - {'A', 'B'}:
        raise ValueError('Expected A/B variants')
    scenario, base = plan(prefix, build, 'Courtyard', original=True)
    scenario.update(id='patriot-transition', capture=[], screenshots_s=[2, 55, 90, 120, 138])
    base.update(cache='seeded', cache_seed=seed, seconds=140)
    base['env']['KZSF_SHADER_CATALOG_DIR'] = catalog
    runs = []
    for index, variant in enumerate(variants, start=1):
        run = deepcopy(base)
        run['name'] = f'{prefix}-{index}{variant}'
        if variant == 'B':
            # 178147328 bytes doesn't fit in 160 MiB. Trade one host block
            # for a larger dedicated reserve, retaining 504 MiB overall.
            run['env']['GOW3_STAGING_RESERVE_LAYOUT'] = (
                'h:16:8,h:24:1,h:32:1,h:176:1,d:16:4,d:24:2,d:32:1')
        runs.append(run)
    return scenario, runs

def peak_faults(samples, end, ms):
    """Cover the peak with adjacent telemetry samples. Swap counters are system-wide."""
    from collections import Counter
    start = end - ms / 1000
    before = max(i for i, row in enumerate(samples) if row['elapsed_s'] <= start)
    after = next(i for i, row in enumerate(samples) if row['elapsed_s'] >= end)
    a, b = samples[before], samples[after]
    faults = Counter()
    for x, y in zip(samples[before:after], samples[before+1:after+1]):
        prev = {t['tid']: t for t in x['threads']}
        for thread in y['threads']:
            old = prev.get(thread['tid'])
            if old and old['name'] == thread['name']:
                faults[thread['name']] += max(0, thread['major_faults'] - old['major_faults'])
    return dict(interval=[round(r['elapsed_s'], 2) for r in (a, b)],
                major=b['process_major_faults'] - a['process_major_faults'],
                workers=faults.most_common(3),
                **{k: b['vmstat'][k] - a['vmstat'][k]
                   for k in ('pswpin', 'pswpout', 'pgscan_direct')})


def transition_metrics(folder):
    import csv
    import json
    import re
    from statistics import median
    manifest = json.loads((folder / 'manifest.json').read_text())
    if (manifest['status'] != 'captured' or manifest['duration_s'] != 140
            or manifest['level_asset_identity'] != ['terrorist_attack']):
        raise ValueError(f'Unverified capture {folder}')
    with (folder / 'frames.csv').open() as stream:
        next(stream)
        next(stream)
        frames = [(float(row['elapsed']) / 1e9, float(row['frametime']))
                  for row in csv.DictReader(stream)]
    if frames[-1][0] < 138:
        raise ValueError('Incomplete recording')
    game = (folder / 'capture-game.log').read_text(errors='replace')
    errors = (folder / 'capture-errors.log').read_text(errors='replace')
    if 'SectionProfile: name=Courtyard timer_labels=1' not in errors:
        raise ValueError('No Courtyard timer label activation')
    samples = json.loads((folder / 'telemetry.json').read_text())
    peak, end_s = max((ms, t) for t, ms in frames if 60 <= t < 80)
    print(peak_faults(samples, end_s, peak))
    print(folder.name, 'new large allocations', game.count('request 178147328 allocate'),
          'peak staging ms', max(map(float, re.findall(r'nested staging allocation ([0-9.]+) ms', game)), default=None))
    for start, end in [(60, 80), (105, 135)]:
        times = sorted(dt for t, dt in frames if start <= t < end)
        rows = [r for r in samples if start <= r['elapsed_s'] < end]
        print(start, end, 'FPS/p95/p99/max', *(round(v, 2) for v in (
            1000 / median(times), times[int(.95 * len(times))],
            times[int(.99 * len(times))], times[-1])),
            '>50/100', sum(t > 50 for t in times), sum(t > 100 for t in times),
            'swap MiB', round(max(r['VmSwap_mib'] for r in rows)),
            'initial free MiB', round(rows[0]['system_memory_kib']['MemAvailable'] / 1024))


if __name__ == '__main__':
    from pathlib import Path
    import sys
    for name in sys.argv[1:]:
        transition_metrics(Path(name))

