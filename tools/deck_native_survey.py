"""Native priority screening. Fixed scene slices, not proof of entire checkpoint completion."""
import json
from pathlib import Path
import re
from statistics import median
import sys

from deck_ab_report import frame_interval
from deck_grounded_campaign import PRIORITY

SLICES = {
    '01-02': (70,205), '02-01': (126,184), '02-03': (14,95),
    '03-02': (14,49), '03-05': (8,49), '03-06': (14,70),
    '04-01': (115,129), '04-02': (14,50), '04-03': (14,95),
    '05-01': (84,178), '06-01': (252,278), '06-02': (14,68),
    '06-03': (14,69), '06-04': (14,60), '07-01': (110,178),
    '07-03': (14,64), '08-03': (14,49), '09-02': (10,49), '09-05': (14,95)
}


def native(flips, origin_us, events, start, end):
    shots = [(v['begin_monotonic_ns']/1000, v['end_monotonic_ns']/1000)
             for v in events if v['action'] == 'screenshot']
    if any(b <= a for a,b in shots):
        raise ValueError('Bad screenshot interval')
    pairs = list(zip(flips, flips[1:]))
    rows = [((b-origin_us)/1e6, (b-a)/1000) for a,b in pairs]
    stats = frame_interval({'native': rows}, start, end, {})['native']
    slow = [dict(end_s=(b-origin_us)/1e6, ms=(b-a)/1000,
                 shot=any(a < y and b > x for x,y in shots))
            for a,b in pairs if start*1e6 <= a-origin_us and b-origin_us <= end*1e6
            and b-a > 50000]
    stats['over50_during_shots'] = sum(row['shot'] for row in slow)
    stats['long_frames'] = [row for row in slow if row['ms'] > 100]
    stats['over100_outside_shots'] = sum(not r['shot'] for r in stats['long_frames'])
    worst = stats['lowest_flip_rate_5s']
    if worst:
        left = origin_us + worst['start_s']*1e6
        worst['shot_intervals'] = sum(left < y and left + 5e6 > x for x,y in shots)
    return stats


def courtyard_windows(flips, origin_us, events):
    # The expensive transition drifted beyond 129 s on successive runs.
    return {name: dict(interval=[a,b], stats=native(flips, origin_us, events, a, b))
            for name,a,b in [('cinematic',105,150), ('controlled',175,195)]}


def survey(root, prefix):
    results = {}
    builds = set()
    for card in PRIORITY:
        code = card.replace('-', '')
        folders = [d for d in root.glob(prefix+'*-'+code)
                   if re.fullmatch(re.escape(prefix)+r'(?:-1)*-'+code, d.name)
                   and (d/'grounded-windows.json').exists()]
        if not folders:
            continue
        d, = folders
        def read(name):
            return json.loads((d/name).read_bytes())
        m = read('manifest.json')
        r = m['route']
        if (m['status'] != 'captured' or m['interactive'] or m['frame_generation']
                or m['resolution'] != '720p' or r['settings']['lod_distance'] != '50'
                or m['temperature_limit_c'] != 80 or not m['power_state_stable']
                or sorted(m['level_asset_identity']) != sorted(r['expected_asset_levels'])
                or (r['requested_chapter'], r['requested_checkpoint']) != tuple(map(int,card.split('-')))):
            raise ValueError('Unexpected survey conditions '+card)
        temps = [json.loads(line)['max_sensor_c'] for line in
                 (d/'thermal.jsonl').read_text().splitlines() if line.strip()]
        env = m['overrides']
        if (not temps or not all(0 < v < 80 for v in temps)
                or any(env.get(k) != '1' for k in ('KZSF_NATIVE_FRAME_PACING',
                    'KZSF_INIT_NATIVE_LOCK', 'GOW3_BENCH_SURVIVAL'))):
            raise ValueError('Missing survey controls '+card)
        builds.add(m['build_sha256'])
        if len(builds) != 1:
            raise ValueError('Mixed survey builds')
        clocks = [s['monotonic_ns']/1000-s['elapsed_s']*1e6 for s in read('telemetry.json')]
        if max(clocks)-min(clocks)>5000:
            raise ValueError('Unstable clock')
        game = (d/'capture-game.log').read_text(errors='replace')
        flips = [int(x) for x in re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)]
        a,b = SLICES[card]
        stats = native(flips,median(clocks),read('events.json'),a,b)
        evidence = read('grounded-windows.json')
        if card == '06-01' and not evidence.get('rejected_flight'):
            from deck_follow import check
            try:
                check((d/'capture-errors.log').read_text(errors='replace'),
                      read('flight-proof.json')['poses'], 'surface', (6,1))
            except (ValueError, KeyError, FileNotFoundError) as error:
                evidence['rejected_flight'] = str(error)
        results[card] = dict(run=d.name, interval=[a,b], stats=stats, max_temp_c=max(temps),
                            rejection=evidence.get('rejected_flight'), anchor=evidence.get('anchor'),
                            noise=evidence.get('noise'))
        if card == '04-01':
            results[card]['phases'] = courtyard_windows(flips,median(clocks),read('events.json'))
    return dict(build=next(iter(builds),None), results=results,
                missing=[k for k in PRIORITY if k not in results])


if __name__ == '__main__':
    print(json.dumps(survey(Path(sys.argv[1]), sys.argv[2]), indent=2, allow_nan=False))
