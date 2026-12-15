"""Paired warm-cache Courtyard transition captures, with no cutscene skip."""
from deck_patriot_plan import plan
from deck_patriot_report import excess_ms


def transition_runs(prefix, build, seed, catalog, variants='ABBA', experiment='reserve'):
    if experiment not in ('reserve', 'copy'):
        raise ValueError('Unknown transition experiment')
    if not variants or set(variants) - {'A', 'B'}:
        raise ValueError('Expected A/B variants')
    scenario, _ = plan(prefix, build, 'Courtyard', original=True)
    scenario.update(id='patriot-transition', capture=[], screenshots_s=[2, 55, 90, 120, 138])
    runs = []
    for index, variant in enumerate(variants, start=1):
        _, run = plan(prefix, build, 'Courtyard', original=True,
                      reserve_mib=176 if experiment == 'copy' or variant == 'B' else 160)
        if experiment == 'copy' and variant == 'B':
            run['env'].update(GOW3_GUARDED_COPY_LEVEL='Courtyard',
                              GOW3_DIRECT_COPY_LEVEL='Courtyard')
        run.update(name=f'{prefix}-{index}{variant}', cache='seeded', cache_seed=seed, seconds=140)
        run['env']['KZSF_SHADER_CATALOG_DIR'] = catalog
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
    if (manifest['status'] != 'captured' or manifest['duration_s'] not in (140, 197, 235)
            or manifest['level_asset_identity'] != ['terrorist_attack']):
        raise ValueError(f'Unverified capture {folder}')
    with (folder / 'frames.csv').open() as stream:
        next(stream)
        next(stream)
        frames = [(float(row['elapsed']) / 1e9, float(row['frametime']))
                  for row in csv.DictReader(stream)]
    if frames[-1][0] < manifest['duration_s'] - 2:
        raise ValueError('Incomplete recording')
    game = (folder / 'capture-game.log').read_text(errors='replace')
    errors = (folder / 'capture-errors.log').read_text(errors='replace')
    env = manifest['overrides']
    keys = ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL')
    if 'KZSF_COURTYARD_PROFILE' in env:
        mode = env['KZSF_COURTYARD_PROFILE']
        if mode not in ('0', '1') or any(k in env for k in keys):
            raise ValueError('Ambiguous profile selection')
        timer = guarded = direct = int(mode)
    else:
        timer, guarded, direct = (int('Courtyard' in env.get(k, '').split(',')) for k in keys)
        if not timer:
            raise ValueError('Missing explicit timer label selection')
    prefix = 'SectionProfile: name=Courtyard '
    expected = prefix + f'timer_labels={timer} guarded_copy={guarded} direct_copy={direct}'
    if {line for line in errors.splitlines() if line.startswith(prefix)} != {expected}:
        raise ValueError('Missing or inconsistent Courtyard profile')
    samples = json.loads((folder / 'telemetry.json').read_text())
    print(expected, 'shader-ro MiB', re.findall(r'shader-ro (\d+) MiB', game)[-8:])
    peak, end_s = max((ms, t) for t, ms in frames if 60 <= t < 80)
    print(peak_faults(samples, end_s, peak))
    print(folder.name, 'new large allocations', game.count('request 178147328 allocate'),
          'peak staging ms', max(map(float, re.findall(r'nested staging allocation ([0-9.]+) ms', game)), default=None))
    for start, end in [(60, 80), (68, 80), (105, 135)]:
        times = sorted(dt for t, dt in frames if start <= t < end)
        rows = [r for r in samples if start <= r['elapsed_s'] < end]
        print(start, end, 'FPS/p95/p99/max', *(round(v, 2) for v in (
            1000 / median(times), times[int(.95 * len(times))],
            times[int(.99 * len(times))], times[-1])),
            '>50/100', sum(t > 50 for t in times), sum(t > 100 for t in times),
            'excess30 ms', round(excess_ms(frames, start, end)),
            'PSI full ms', round((rows[-1]['memory_psi_total_us']['full'] -
                                  rows[0]['memory_psi_total_us']['full']) / 1000),
            'swap MiB', round(max(r['VmSwap_mib'] for r in rows)),
            'initial free MiB', round(rows[0]['system_memory_kib']['MemAvailable'] / 1024))


if __name__ == '__main__':
    from pathlib import Path
    import sys
    for name in sys.argv[1:]:
        transition_metrics(Path(name))

