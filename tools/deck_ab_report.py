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
    'copy-0603': [(14,19),(14,69),(25,31),(48,69)],
    'escape-0602': [(14,68),(14,23),(24,33),(45,55),(55,68)],
    'ridge-0602': [(14,68),(14,20),(25,31),(47,53)],
    'timerpage-0401': [(113,120),(115,129),(130,190)],
    'backing-0401': [(113,120),(115,129),(130,190),(105,150),(175,195)],
    'timerpage-0701': [(110,174),(117,122),(125,155)],
    'backing-0701': [(110,174),(117,122),(125,155)],
    'courtyard-0401': [(113,120),(115,129),(130,190)],
    'space-0701': [(110,120), (110,174), (125,155)],
    'catalog-0203': [(14,95),(24,30),(64,69)],
    'bundle-0701': [(110,174),(117,122),(125,155)],
    'bundle-0604': [(14,60),(14,19),(39,44)],
    'catalog-0604': [(14,60),(14,20),(39,45)],
    'catalog-0603': [(14,44), (25,31), (48,69)],
    'growth-0305': [(8,49), (32,39), (43,49)],
    'growth-0306': [(14,70), (23,29), (54,61)],
    'wallage-0501': [(84,178), (130,140), (157,166), (162,165)],
    'wall-0501': [(84,178), (130,140), (157,166)],
    '1001': [(10, 50), (15, 23)],
    '0402': [(1, 14), (14, 50), (20, 25), (20, 35), (55, 71)],
    'timer-0402': [(1, 14), (14, 50), (20, 25), (27, 32), (35, 40), (55, 71)],
    '0202': [(10, 25), (14, 95)],
    'catalog-0704': [(14, 50), (21, 28)],
    'shaft-0703': [(14, 64), (43, 51)],
    'upper-0703': [(14, 30)],
    'catalog-0703': [(14, 97), (43, 51), (89, 97)],
    'catalog-0905': [(14, 95), (60, 70)],
}


WINDOWS['ring-1001'] = [(14,40),(35,40),(43,59)]
WINDOWS['compact-0202'] = WINDOWS['0202']
WINDOWS['combined-0402'] = WINDOWS['timer-0402']
WINDOWS['final-0402'] = WINDOWS['timer-0402'] + [(32,40),(55,95)]
WINDOWS['stream-0402'] = WINDOWS['combined-0402']
WINDOWS['warm-0704'] = WINDOWS['catalog-0704']
WINDOWS['warm-0703'] = WINDOWS['shaft-0703']
WINDOWS['clean-0704'] = [(17,45),(20,23),(29,37),(39,42),(14,50)]
WINDOWS['residual-0704'] = WINDOWS['reuse-0704'] = WINDOWS['triplet-0704'] = [(17,27),(14,50)]
WINDOWS['prologue-0102'] = [(70,100),(148,163)]
WINDOWS['spare-0102'] = [(70,205),(70,100),(100,148),(148,163),(163,205)]
WINDOWS['exchange-0102'] = WINDOWS['prologue-0102']
WELD_KEYS = ('7153ece8da4d863d','3d8b8347065935c5','233fd6b5d34d6c41','20d8fcf3315f872a','06c2438c5e78d701','bddaa8e5320660f4','90c85c1368fc3fc6')
STREET_KEYS = ('2e29ed8e4b94d5bb','5f5efa344405a2d0','f2d14b40a8223536','789a03c6d9282c6e','7cf687d5550b579f')
PROLOGUE_KEYS = ('7b8bcd3adcfa99a1', 'af32187b567e4b36', 'b438efccaad6668f')
MAINTENANCE_KEYS = ('947feaf3dc2852fa', 'b54b1b58fb43830c', '4722e2d5b91b1a23', '4e557aeb39dd3b44')
SHAFT_KEYS = ('6d7d2e5fe8a5f8f7', 'b0ba63dea58ee76b', '9fec5e99a1289934', 'ae79755368508ec6')
WINDOWS['copy-0402'] = WINDOWS['timer-0402']


def paired_train_response(a, b):
    return paired_stick_response(a, b, (*range(55, 70, 2), *range(73, 96, 2)))


def paired_stick_response(a, b, slots):
    """Match stick commands by scheduled second and direction, never by list index."""
    def index(rows):
        result = {}
        for seconds, pulse in rows:
            slot = round(seconds)
            if slot not in slots:
                continue
            if abs(seconds-slot) > .15 or pulse['rx'] != (255 if slot % 4 == 3 else 0):
                raise ValueError('Stick command timing or direction mismatch')
            if slot in result:
                raise ValueError('Duplicate stick command')
            result[slot] = pulse
        return result

    left, right = index(a), index(b)
    result = dict(commands=[len(left), len(right)])
    for key in ('camera_response_ms', 'completion_observed_ms'):
        pairs = []
        for slot in sorted(left.keys() & right.keys()):
            pulses = left[slot], right[slot]
            if not all(p.get('response_in_commanded_direction') is True for p in pulses):
                continue
            values = [p.get(key) for p in pulses]
            if all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in values):
                pairs.append((slot, *values))
        result[key] = dict(pairs=pairs, median_delta_ms=median(y-x for _,x,y in pairs) if pairs else None)
    return result


def train_latency_report(folders, build, count):
    from deck_ab_controls import validate, check_embedded
    if len(folders) != 2:
        raise ValueError('Expected Trains A and B')
    configs, commands, hashes = [], [], set()
    for folder, candidate in zip(folders, (False, True)):
        configs.append(validate(folder, '0402', candidate))
        manifest = json.loads((folder/'manifest.json').read_bytes())
        check_embedded(manifest, (folder/'catalog-startup.log').read_text(), build, count)
        hashes.add(manifest['frames_sha256'])
        samples = json.loads((folder/'telemetry.json').read_bytes())
        clocks = [s['monotonic_ns']/1e9 - s['elapsed_s'] for s in samples]
        if max(clocks)-min(clocks) > .005:
            raise ValueError('Unstable response clock')
        origin = median(clocks)
        pulses = json.loads((folder/'input-camera-latency-review.json').read_bytes())['pulses']
        commands.append([(p['input_us']/1e6-origin, p) for p in pulses])
    if configs[0] != configs[1] or len(hashes) != 2:
        raise ValueError('Mismatched or repeated Trains capture')
    return paired_train_response(*commands)


def shaft_misses(game, origin):
    '''Bracket allocation requests by native flips. Log order is not a GPU duration.'''
    previous = None
    pending = []
    initial = set()
    events = []
    covered = 0
    for line in game.splitlines():
        miss = re.match(r'Staging (ring|dedicated) miss: frame=(\d+) type=0 request=(\d+)', line)
        if miss:
            pending.append((miss[1], int(miss[2]), int(miss[3])))
        stamp = re.match(r'LatencyFrame ts_us=(\d+)', line)
        if not stamp:
            continue
        end = int(stamp[1]) / 1e6 - origin
        if previous is not None:
            if end <= previous:
                raise ValueError('Non-monotonic shaft flips')
            if end < 14:
                initial.update(n for kind, _, n in pending if kind == 'dedicated')
            if previous < 51 and end > 43:
                covered += min(end, 51) - max(previous, 43)
                if pending:
                    events.append(dict(end_s=round(end, 6), frame_ms=round((end-previous)*1000, 3),
                                       requests=pending, boundary=previous < 43 or end > 51))
        previous, pending = end, []
    if covered < 7.999 or not {32 << 20, 64 << 20} <= initial:
        return dict(verified=False, events=events)
    return dict(verified=True, events=events,
                dedicated_mib=[n >> 20 for event in events for kind, _, n in event['requests']
                               if kind == 'dedicated' and n in (32 << 20, 64 << 20)])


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


def worst_native_rate(rows, start, end, seconds=5):
    """Count actual native flips in (offset, offset + seconds], not median frame rates."""
    from bisect import bisect_right
    if seconds < 1:
        raise ValueError('Invalid duration')
    if not rows:
        return None
    stamps = [t for t, _ in rows]
    if any(abs(t - ms/1000 - prev) > 1e-6 for prev, (t, ms) in zip(stamps, rows[1:])):
        raise ValueError('Discontinuous native frame intervals')
    first = stamps[0] - rows[0][1]/1000
    scores = []
    for offset in range(math.ceil(max(start, first)), math.floor(min(end, stamps[-1])-seconds)+1):
        count = bisect_right(stamps, offset+seconds) - bisect_right(stamps, offset)
        scores.append((count, offset))
    if not scores:
        return None
    count, at = min(scores)
    return dict(start_s=at, seconds=seconds, fps=round(count/seconds, 2), frames=count,
                valid_windows=len(scores))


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


def interval(frames, samples, start, end, *, allow_sparse=False):
    selected = [s for s in samples if start <= s['elapsed_s'] <= end]
    if len(selected) < 2 or selected[-1]['elapsed_s'] - selected[0]['elapsed_s'] < .85*(end-start):
        if allow_sparse and end-start <= 5:
            return frame_interval(frames, start, end, dict(memory_unavailable='Insufficient memory samples'))
        raise ValueError('Insufficient memory samples')
    info = {'system_memory_psi': memory_pressure(selected)}
    for key in ('VmRSS_mib', 'VmSwap_mib', 'gtt_used_mib', 'process_major_faults'):
        values = [s[key] for s in selected]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in values):
            raise ValueError('Invalid memory history')
        info[key] = dict(initial=values[0], peak=max(values), final=values[-1])
    return frame_interval(frames, start, end, info)


def frame_interval(frames, start, end, info):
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
        if name == 'native':
            stats['lowest_flip_rate_5s'] = worst_native_rate(rows, start, end)
        info[name] = stats
    return info


def report_interval(frames, samples, start, end):
    # Short slices may have full native timing but insufficient telemetry.
    # Do not silently relax the threshold or infer memory from adjacent slices.
    return interval(frames, samples, start, end, allow_sparse=True)


def pressure_burst(samples, native, seconds=5):
    """Scan all observed seconds, including intervals outside matched gameplay."""
    if not samples or seconds < 1:
        raise ValueError('Missing telemetry or invalid scan duration')
    if memory_pressure(samples)['full_ms'] is None:
        return None
    best = None
    for start in range(math.ceil(samples[0]['elapsed_s']),
                       math.floor(samples[-1]['elapsed_s'] - seconds) + 1):
        inside = [s for s in samples if start <= s['elapsed_s'] <= start + seconds]
        if len(inside) < 2:
            continue
        psi = memory_pressure(inside)
        if psi['sample_span_s'] < .85 * seconds:
            continue
        if best and psi['full_ms'] <= best['psi']['full_ms']:
            continue
        durations = [ms for t,ms in native if start <= t-ms/1000 and t <= start+seconds]
        delta = {k: inside[-1][k]-inside[0][k] for k in
                 ('VmSwap_mib', 'gtt_used_mib', 'VmRSS_mib', 'process_major_faults')}
        best = dict(start_s=start, seconds=seconds, psi=psi, delta=delta,
                    full_frames=len(durations), over100=sum(ms > 100 for ms in durations),
                    median_fps=round(1000/median(durations), 2)
                    if durations and sum(durations) >= 950*seconds else None)
    return best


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


CATALOG_TARGETS = {
    'catalog-0203': 'ec277a7ee3ac9b15',
    'residual-0704': 'e09299ebb26ebb19',
    'catalog-0604': '789a03c6d9282c6e',
    'catalog-0603': '7f7bb09dd2a47932',
    'catalog-0703': '2b585912fbcedbe6',
    'catalog-0704': 'e20ca4f979f28b3a',
    'catalog-0905': 'a765f4ed761a406a',
}


def target_stages(errors, origin, key, windows):
    """Report all matching stages independently of overlay alignment.

    Nested fragment and driver timings are inclusive. No logged hit alone
    cannot prove prewarming or even that the camera saw the same materials.
    """
    events = []
    pattern = (r'\[compile-stage\] kind=pipeline key=([0-9a-f]{16}) stage=(\w+) '
               r'ms=(\d+\.\d+) end_us=(\d+)\b')
    records = re.findall(pattern, errors)
    for found, stage, duration, stamp in records:
        if found != key:
            continue
        end = int(stamp) / 1e6 - origin
        ms = float(duration)
        start = end - ms / 1000
        events.append(dict(stage=stage, ms=ms, end_s=round(end, 6),
                           overlaps=[f'{a}-{b}' for a,b in windows if start < b and end > a]))
    return dict(key=key, logged_pipeline_stages=len(records), events=events)


def first_flip_evidence(folder, key, origin):
    """Read optional filtered full-session logs, never infer warmup from a missing capture event."""
    file = folder / (f'pipeline-timeline-{key}.json' if '-0604-bundle-' in folder.name or key in WELD_KEYS + SHAFT_KEYS + MAINTENANCE_KEYS + PROLOGUE_KEYS else 'pipeline-timeline.json')
    if not file.exists():
        return None
    data = json.loads(file.read_bytes())
    lines = data['source']
    if data['run'] != folder.name or data['key'] != key:
        raise ValueError('Timeline belongs to a different capture or key')
    first = [int(m[1]) for line in lines if (m := re.match(r'^LatencyFrame ts_us=(\d+) ', line))]
    if (len(first) != 1 or first[0] != data['first_flip_us'] or first[0] >= origin * 1e6
            or 'Pipeline startup: precompiling the cached pipelines before the game' not in lines):
        raise ValueError('Missing precompile or first flip evidence')
    stages = []
    for line in lines:
        if not line.startswith('[compile-stage]'):
            continue
        row = re.fullmatch(r'\[compile-stage\] kind=pipeline key=([0-9a-f]{16}) stage=(\w+) '
                           r'ms=(\d+\.\d+) end_us=(\d+)', line)
        if not row or row[1] != key:
            raise ValueError('Invalid filtered pipeline stage')
        if not row[2].startswith('driver_'):
            continue
        end = int(row[4])
        dt = end - first[0]
        stages.append(dict(stage=row[2], ms=float(row[3]), end_from_flip_ms=dt/1000,
                           end_from_capture_s=round(end/1e6-origin, 6)))
    return dict(driver_stages=stages, all_before_first_flip=bool(stages) and
                all(x['end_from_flip_ms'] < 0 for x in stages))


def reclaimable_context(samples):
    """Kernel reclaimable slab is a potential confounder, not a measure of game RAM."""
    series = []
    for sample in samples:
        kib = (sample.get('system_memory_kib') or {}).get('SReclaimable')
        if isinstance(kib, (int,float)) and kib >= 0:
            series.append((sample['elapsed_s'], kib / 1024))
    if not series:
        return None
    peak = max(series, key=lambda x:x[1])
    return dict(samples=len(series), first_mib=series[0][1], last_mib=series[-1][1],
                peak_mib=peak[1], peak_s=peak[0], rise_from_start_mib=peak[1]-series[0][1])


def recorder_faults(samples, flips, start, end):
    """Use actual sample boundaries for both counters and flip counts."""
    first, last = [min(samples,key=lambda v:abs(v['elapsed_s']-t)) for t in (start,end)]
    a,b = first['elapsed_s'],last['elapsed_s']
    count = sum(a <= t < b for t in flips)
    if not count or abs(a-start) > 1 or abs(b-end) > 1:
        raise ValueError('Insufficient recorder coverage')
    def recorder(row):
        thread, = [v for v in row['threads'] if v['name']=='gow3:DrawRec']
        return thread
    rows = [recorder(row) for row in samples if a <= row['elapsed_s'] <= b]
    if len({v['tid'] for v in rows}) != 1:
        raise ValueError('Recorder changed during interval')
    result = dict(sample_interval=[a,b], flips=count)
    for key in ('minor_faults','major_faults','system_ticks'):
        if any(x[key] > y[key] for x,y in zip(rows,rows[1:])):
            raise ValueError('Recorder counter reset')
        result[key] = rows[-1][key]-rows[0][key]
    result['minor_per_flip'] = result['minor_faults']/count
    return result


def report(folder, windows, card=None):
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
    target = CATALOG_TARGETS.get(card)
    evidence = target_stages((folder/'capture-errors.log').read_text(errors='replace'),
                             origin, target, windows) if target else None
    if evidence is not None:
        evidence['full_session'] = first_flip_evidence(folder, target, origin)
    groups = {'bundle-0701': WELD_KEYS, 'bundle-0604': STREET_KEYS, 'warm-0703': SHAFT_KEYS, 'warm-0704': MAINTENANCE_KEYS, 'prologue-0102': PROLOGUE_KEYS}
    if card in groups:
        keys = groups[card]
        errors = (folder/'capture-errors.log').read_text(errors='replace')
        evidence = [dict(target_stages(errors, origin, key, windows),
                         full_session=first_flip_evidence(folder, key, origin)) for key in keys]
    fault_ranges = {'backing-0401': [(105,150),(115,129),(126,129),(129,140)], 'backing-0701': [(117,122),(118.4,120.4)]}
    return dict(run=folder.name, alignment=alignment, target_pipeline=evidence,
                recorder={f'{a}-{b}': recorder_faults(samples,flips,a,b) for a,b in fault_ranges.get(card,())},
                kernel_reclaimable=reclaimable_context(samples),
                shaft=shaft_misses(game, origin) if card in ('shaft-0703', 'warm-0703') else None,
                full_capture_pressure=pressure_burst(samples, native) if card in ('1001','timer-0402','copy-0402','copy-0603') else None,
                windows={f'{a}-{b}': report_interval(frames, samples, a, b) for a,b in windows},
                response={k: latency.get(k) for k in ('valid_pulses','directional_camera_pulses','medians')},
                slow=None if not alignment else [dict(at_s=x['at_s'], ms=x['ms'], screenshot=x['screenshot_overlap'],
                           driver_ms=(x.get('frame_gap') or {}).get('driver_gpl_union_ms'))
                      for x in stalls if x['ms'] >= 50])


if __name__ == '__main__':
    card = sys.argv[1]
    if card == 'latency-0402':
        print(json.dumps(train_latency_report(list(map(Path, sys.argv[4:])), sys.argv[2], int(sys.argv[3])),
                         indent=2, allow_nan=False))
        sys.exit(0)
    folders = list(map(Path, sys.argv[2:]))
    compare(card, folders)
    print(json.dumps([report(f, WINDOWS[card], card) for f in folders], indent=2, allow_nan=False))
