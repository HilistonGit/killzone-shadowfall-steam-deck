"""Report both clocks for verified ABBA captures. Inspect images before promotion."""
import csv
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

from deck_ab_controls import compare
from deck_childhood import window
from deck_visible_stalls import clock_alignment, review

WINDOWS = {
    '1001': [(10, 50), (15, 23)],
    '0402': [(1, 14), (14, 50), (20, 25), (20, 35), (55, 71)],
    'timer-0402': [(1, 14), (14, 50), (20, 25), (27, 32), (35, 40), (55, 71)],
    '0202': [(10, 25), (14, 95)],
    'catalog-0704': [(14, 50), (21, 28)],
    'catalog-0703': [(14, 97), (43, 51), (89, 97)],
    'catalog-0905': [(14, 95), (60, 70)],
}


def memory_pressure(samples):
    """Linux system-wide memory PSI cumulative totals, separate from process swap."""
    result = {}
    elapsed = [s['elapsed_s'] for s in samples]
    if len(elapsed) < 2 or any(b <= a for a,b in zip(elapsed, elapsed[1:])):
        raise ValueError('Missing or unordered PSI timestamps')
    result['sample_span_s'] = round(elapsed[-1] - elapsed[0], 4)
    result['max_gap_s'] = round(max(b-a for a,b in zip(elapsed, elapsed[1:])), 4)
    for key in ('some','full'):
        counters = [(s.get('memory_psi_total_us') or {}).get(key) for s in samples]
        if all(v is None for v in counters):
            result[key+'_ms'] = None
        elif (not all(type(v) is int and v >= 0 for v in counters)
              or any(b < a for a,b in zip(counters, counters[1:]))):
            raise ValueError('Incomplete or reset memory PSI')
        else:
            result[key+'_ms'] = (counters[-1] - counters[0]) / 1000
    return result


def worst_sustained(frames, start, end, seconds=5):
    """Minimum median FPS over complete windows with a one-second step."""
    if seconds < 1:
        raise ValueError('Invalid duration')
    scores = []
    for offset in range(math.ceil(start), math.floor(end - seconds) + 1):
        inside = [(t,ms) for t,ms in frames if offset <= t - ms/1000 and t <= offset + seconds]
        if not inside or sum(ms for _,ms in inside) < 950 * seconds:
            continue
        scores.append((round(1000/median(ms for _,ms in inside), 2), offset, len(inside)))
    if not scores:
        return None
    fps, at, n = min(scores)
    return dict(start_s=at, seconds=seconds, fps=fps, frames=n, valid_windows=len(scores))


def interval(frames, samples, start, end):
    selected = [s for s in samples if start <= s['elapsed_s'] <= end]
    if len(selected) < 2 or selected[-1]['elapsed_s'] - selected[0]['elapsed_s'] < .85*(end-start):
        raise ValueError('Insufficient memory samples')
    info = {'system_memory_psi': memory_pressure(selected)}
    for key in ('VmRSS_mib', 'VmSwap_mib', 'gtt_used_mib', 'process_major_faults'):
        values = [s[key] for s in selected]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in values):
            raise ValueError('Invalid memory history')
        info[key] = dict(initial=values[0], peak=max(values), final=values[-1])
    for name, rows in frames.items():
        if rows is None:
            info[name] = None
            continue
        if any(not math.isfinite(t) or not math.isfinite(ms) or ms <= 0 for t, ms in rows):
            raise ValueError('Invalid frame data')
        if any(a[0] >= b[0] for a, b in zip(rows, rows[1:])):
            raise ValueError('Frame timestamps reset')
        stats = window(rows, start, end)
        stats['peak_at_s'] = max((ms, t) for t, ms in rows if start <= t-ms/1000 and t <= end)[1]
        stats['worst_5s'] = worst_sustained(rows, start, end)
        info[name] = stats
    return info


def phases(windows):
    result = []
    for a,b in sorted(windows):
        if (a,b) == (1,14):  # Trains pre-roll, memory diagnostics only
            continue
        if result and result[-1][1] >= a:
            a, prev, _ = result.pop()
            b = max(prev, b)
        result.append((a,b,'play'))
    return result


def report(folder, windows):
    def read(name):
        return json.loads((folder / name).read_bytes())
    samples = read('telemetry.json')
    origins = [s['monotonic_ns']/1e9 - s['elapsed_s'] for s in samples]
    if not origins or max(origins) - min(origins) > .005:
        raise ValueError('Unstable clock')
    origin = median(origins)
    game = (folder/'capture-game.log').read_text(errors='replace')
    flips = [int(x)/1e6-origin for x in re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)]
    native = [(b, 1000*(b-a)) for a, b in zip(flips, flips[1:])]
    with (folder/'frames.csv').open() as stream:
        header = next(line for line in stream if line.startswith('fps,frametime,'))
        mango = [(float(r['elapsed'])/1e9, float(r['frametime']))
                 for r in csv.DictReader(stream, fieldnames=header.strip().split(','))]
    alignment = clock_alignment(mango, game, origin)
    frames = dict(native=native, mango=[(t+alignment[0], ms) for t, ms in mango] if alignment else None)
    latency = read('input-camera-latency-review.json')
    stalls = review(folder, phases(windows)) if alignment else []
    return dict(run=folder.name, alignment=alignment,
                windows={f'{a}-{b}': interval(frames, samples, a, b) for a,b in windows},
                response={k: latency.get(k) for k in ('valid_pulses','directional_camera_pulses','medians')},
                slow=None if not alignment else [dict(at_s=x['at_s'], ms=x['ms'], screenshot=x['screenshot_overlap'],
                           driver_ms=(x.get('frame_gap') or {}).get('driver_gpl_union_ms'))
                      for x in stalls if x['ms'] >= 50])


if __name__ == '__main__':
    card = sys.argv[1]
    folders = list(map(Path, sys.argv[2:]))
    compare(card, folders)
    print(json.dumps([report(f, WINDOWS[card]) for f in folders], indent=2, allow_nan=False))
