"""Correlate visible MangoHud spikes with unique native stalls, leaving ambiguity explicit."""
import csv
import json
import re
from pathlib import Path
from statistics import median


def native_rows(log, origin):
    stamp = None
    row = None
    for line in log.splitlines():
        if line.startswith('LatencyFrame ts_us='):
            if row:
                yield row
                row = None
            stamp = int(line.split('=', 1)[1].split()[0]) / 1e6 - origin
        elif line.startswith('Stall: ') and stamp is not None:
            row = dict(native_end_s=round(stamp, 6), native_ms=float(line.split()[1]), detail=line)
            stamp = None
        elif row and line.startswith('       '):
            for label, pattern in [('protect_ms', r'protect ([\d.]+), image create'),
                                   ('write_fault_ms', r'write faults ([\d.]+) ms'),
                                   ('uploads_mb', r'([\d.]+) MB image uploads'),
                                   ('staging_alloc_ms', r'nested staging allocation ([\d.]+) ms'),
                                   ('new_host_mib', r'new staging host ([\d.]+) MiB'),
                                   ('new_device_mib', r'new staging host [\d.]+ MiB, device ([\d.]+) MiB'),
                                   ('draws', r'(\d+) draws,'),
                                   ('kernel_ms', r'kernel ([\d.]+) ms')]:
                m = re.search(pattern, line)
                if m:
                    row[label] = float(m[1])
    if row:
        yield row


def correlate(frames, phases, native, shots):
    for t, ms in frames:
        start = t - ms / 1000
        if ms <= 50:
            continue
        overlap = [(a, b, label) for a, b, label in phases if a < t and start < b]
        if len(overlap) != 1:
            continue
        a, b, label = overlap[0]
        if label not in ('play', 'gameplay', 'cutscene') or start < a or t > b:
            continue
        hits = [n for n in native if abs(t - n['native_end_s']) <= .025 and abs(ms - n['native_ms']) <= 2]
        yield dict(at_s=round(t, 4), ms=ms, phase=label,
                   screenshot_overlap=any(x < t and y > start for x, y in shots),
                   matches=len(hits), native=hits[0] if len(hits) == 1 else None)


def frame_gaps(log, origin):
    """Separate timestamp evidence from Stall lines. Log order alone cannot prove causality."""
    previous = None
    misses, dedicated = [], []
    waits, releases = [], []
    compile_waits = []
    gaps = []
    for line in log.splitlines():
        if line.startswith('LatencyFrame ts_us='):
            stamp = int(line.split('=', 1)[1].split()[0])
            if previous is not None and stamp - previous > 45000:
                gaps.append((previous, stamp, misses, dedicated, compile_waits))
            previous, misses, dedicated, compile_waits = stamp, [], [], []
        elif line.startswith('Shaders: waited '):
            # CountWait has no timestamp. Preserve log brackets only, never add
            # this duration to overlapping submit waits or GPU timings.
            m = re.match(r'Shaders: waited (\d+) ms for a compile: target (0x[\da-f]+|0), '
                         r'(\d+) px wide, drawn (\d+) frames in a row', line)
            if m:
                compile_waits.append(dict(ms=int(m[1]), target=m[2], width=int(m[3]), streak=int(m[4])))
        elif line.startswith(('Staging ring miss:', 'Staging dedicated miss:')):
            target = dedicated if line.startswith('Staging dedicated') else misses
            target.append({k: int(v) for k, v in re.findall(r'(\w+)=(\d+)', line)})
        elif line.startswith('LatencySubmitDone ts_us='):
            match = re.match(r'LatencySubmitDone ts_us=(\d+) release_us=(\d+) wait_at_end=1\b', line)
            if match:
                begin, end = map(int, match.groups())
                if end >= begin:
                    releases.append((begin, end))
                if end - begin > 5000:
                    waits.append((begin, end))
    for start, end, misses, dedicated, compile_waits in gaps:
        near = [(a, b) for a, b in waits if start <= a < end and abs(b-end) <= 5000]
        # A wait can straddle two frames. Keep the existing unique end-of-frame
        # evidence separate from the union of clipped waits over 5 ms.
        covered, cursor = 0, start
        for a, b in sorted((a, b) for a, b in waits if a < end and b > start):
            covered += max(0, min(b, end) - max(a, cursor))
            cursor = max(cursor, b)
        # Include short calls here. A unique final submit is a timing landmark,
        # not proof that all preceding wall time belongs to the guest CPU.
        final = [(a, b) for a, b in releases if start <= a < end and abs(b-end) <= 5000]
        unique = len(final) == 1
        yield dict(end_s=round(end/1e6-origin, 6), gap_ms=(end-start)/1000,
                   before_final_submit_ms=(final[0][0]-start)/1000 if unique else None,
                   final_submit_in_gap_ms=(min(end, final[0][1])-final[0][0])/1000 if unique else None,
                   long_submit_overlap_ms=covered/1000,
                   compile_waits_in_log=compile_waits,
                   ring_misses=misses, dedicated_misses=dedicated,
                   submit_wait_ms=(near[0][1]-near[0][0])/1000 if len(near) == 1 else None,
                   submit_bounds_s=[t/1e6-origin for t in near[0]] if len(near) == 1 else None)


def attach_gaps(rows, gaps):
    for row in rows:
        hits = [g for g in gaps if abs(g['end_s']-row['at_s']) <= .025
                and abs(g['gap_ms']-row['ms']) <= 2]
        row['frame_gap'] = hits[0] if len(hits) == 1 else None
    return rows


def scheduler_samples(tasks, origin, start, end):
    """CPU-side scheduler counters, not GPU execution time."""
    from collections import Counter
    samples = [s for s in tasks if start <= float(s['monotonic_s'])-origin < end]
    if len(samples) >= 2:
        first, last = samples[0], samples[-1]
        return dict(samples=len(samples),
            covered_ms=round((float(last['monotonic_s'])-float(first['monotonic_s']))*1000, 3),
            cpu_ms=(int(last['cpu_ns'])-int(first['cpu_ns']))/1e6,
            ready_ms=(int(last['ready_ns'])-int(first['ready_ns']))/1e6,
            states=dict(Counter(s['state'] for s in samples)),
            futex_tags=dict(Counter(s["futex_tag"] for s in samples if s.get("futex_tag"))),
            waits=dict(Counter(s['wchan'] for s in samples if s['wchan'] not in ('', '0'))))


def camera_split(poses, origin, start, end, gap, tasks):
    '''Time landmarks only, not attribution of work to this presented image.'''
    from bisect import bisect_left
    if not poses or gap.get('before_final_submit_ms') is None:
        return
    i = bisect_left(poses, start)
    if i == len(poses) or (i+1 < len(poses) and poses[i+1] < end):
        return
    camera = poses[i]
    submit = start + gap['before_final_submit_ms']/1000
    if not start <= camera <= submit <= end:
        return
    gap['before_guest_camera_ms'] = round((camera-start)*1000, 3)
    gap['guest_camera_to_submit_ms'] = round((submit-camera)*1000, 3)
    if stats := scheduler_samples(tasks, origin, start, camera):
        gap['main_before_camera'] = stats


def guest_evidence(rows, errors, origin, tasks, gpu_tasks=(), recorder_tasks=(), workers=None):
    """Report gaps between consecutive updates of the same view. No inferred CPU cause."""
    poses = [(int(seq), int(t), view) for seq, t, view in re.findall(
        r'LatencyGuestCamera seq=(\d+) ts_us=(\d+) view=(\w+)', errors)]
    camera_times = sorted(t/1e6-origin for _, t, _ in poses)
    intervals = [(a/1e6-origin, b/1e6-origin, (b-a)/1000)
                 for (i, a, v), (j, b, w) in zip(poses, poses[1:])
                 if i+1 == j and v == w and b-a >= 50000]
    for row in rows:
        gap = row.get('frame_gap')
        if not gap:
            continue
        end = gap['end_s']
        start = end - gap['gap_ms']/1000
        camera_split(camera_times, origin, start, end, gap, tasks)
        matches = [ms for a, b, ms in intervals
                   if min(b, end)-max(a, start) >= .7*(end-start)]
        gap['guest_update_gap_ms'] = matches[0] if len(matches) == 1 else None
        if stats := scheduler_samples(tasks, origin, start, end):
            gap['main_thread'] = stats
        if workers and gap.get('submit_bounds_s'):
            for key, samples in workers.items():
                if stats := scheduler_samples(samples, origin, *gap['submit_bounds_s']):
                    gap[key + '_during_submit'] = stats
        if recorder_tasks and gap.get('submit_bounds_s'):
            if stats := scheduler_samples(recorder_tasks, origin, *gap['submit_bounds_s']):
                gap['draw_recorder_during_submit'] = stats
        if gpu_tasks and gap.get('submit_bounds_s'):
            if stats := scheduler_samples(gpu_tasks, origin, *gap['submit_bounds_s']):
                gap['gpu_command_thread_during_submit'] = stats
    return rows


def match_gpu_timeouts(rows, origin, kernel):
    """Match kernel recovery messages to frames. Recovery may follow present by a few ms."""
    stamps = [float(t)-origin for t in re.findall(
        r'^\[\s*([0-9.]+)\].*amdgpu: ring \S+ timeout\b', kernel, re.M)]
    for stamp in stamps:
        hits = [r for r in rows if r['ms'] >= 500 and
                r['at_s'] - r['ms']/1000 <= stamp <= r['at_s'] + .050]
        if len(hits) == 1:
            hits[0].setdefault('amdgpu_timeout_s', []).append(round(stamp, 6))


def clock_alignment(frames, log, origin):
    """Use only sub-threshold frames as anchors, independent of all reported stalls."""
    from bisect import bisect_left, bisect_right
    times = [int(s)/1e6-origin for s in re.findall(r'^LatencyFrame ts_us=(\d+)', log, re.M)]
    if not times or any(a >= b for a, b in zip(times, times[1:])):
        return None
    anchors = {}
    for t, ms in frames:
        if not 41 <= ms < 50:
            continue
        hits = [i for i in range(max(1, bisect_left(times, t-.15)), bisect_right(times, t+.15))
                if abs((times[i]-times[i-1])*1000-ms) < .4]
        if len(hits) == 1:
            i = hits[0]
            anchors[i] = None if i in anchors else times[i]-t
    values = [v for v in anchors.values() if v is not None]
    if len(values) >= 5:
        offset = median(values)
        if max(abs(v-offset) for v in values) <= .002:
            return offset, len(values)

    # At sustained 20-24 FPS, isolated 41-50 ms matches collide frequently.
    # Require unique five-frame signatures, disjoint in BOTH timelines.
    # Never fit against a stall or discard inconsistent sequence offsets.
    values = []
    last_i = last_j = -1
    for i, (t, ms) in enumerate(frames):
        if i-last_i < 5 or not 41 <= ms < 50:
            continue
        if not all(0 < frames[i-k][1] < 50 for k in range(5)):
            continue
        hits = [j for j in range(max(5, bisect_left(times, t-.15)), bisect_right(times, t+.15))
                if all(abs((times[j-k]-times[j-k-1])*1000-frames[i-k][1]) < .4
                       for k in range(5))]
        if len(hits) != 1 or hits[0]-last_j < 5:
            continue
        last_i, last_j = i, hits[0]
        values.append(times[last_j]-t)
    if len(values) < 5:
        return None
    offset = median(values)
    if max(abs(v-offset) for v in values) > .002:
        return None
    return offset, len(values)



def protect_evidence(rows, errors, origin):
    """Only monotonic timestamps establish frame overlap. Never infer one from log order."""
    events = []
    for size, write, calls, lock, apply, stamp, tid in re.findall(
            r'^Slow GPU protect: bytes=(\d+) write=([01]) calls=(\d+) '
            r'read_lock_us=(\d+) apply_unlock_us=(\d+) end_us=(\d+) tid=(\d+)$', errors, re.M):
        end = int(stamp) / 1e6 - origin
        mid = end - int(apply) / 1e6
        events.append((mid-int(lock)/1e6, mid, end, int(size), int(write), int(calls), int(tid)))
    if not events:
        return
    for row in rows:
        gap = row.get('frame_gap')
        if not gap or not (row.get('clock_anchors') or row.get('source_clock') == 'native_monotonic'):
            continue
        hi = gap['end_s']
        lo = hi - gap['gap_ms'] / 1000
        def overlap(a, b):
            return round(max(0, min(b, hi) - max(a, lo)) * 1000, 3)
        hits = []
        for start, mid, end, size, write, calls, tid in events:
            if overlap(start, end):
                hits.append(dict(tid=tid, bytes=size, write=write, calls=calls,
                                 read_lock_ms=overlap(start, mid), apply_unlock_ms=overlap(mid, end),
                                 end_s=round(end, 6)))
        gap['slow_protect_overlaps'] = hits


def compile_evidence(rows, errors, origin):
    '''Report CPU-side stage overlap, not exclusive time or proof of a wait.

    driver_gpl includes gpl_fragment and other library parts. Worker stages may
    also overlap one another. Keep separate records, never sum durations.
    '''
    stages = []
    for kind, key, stage, duration, stamp in re.findall(
            r'\[compile-stage\] kind=(\w+) key=([0-9a-f]{16}) stage=(\w+) '
            r'ms=(\d+\.\d+) end_us=(\d+)\b', errors):
        end = int(stamp) / 1e6 - origin
        ms = float(duration)
        stages.append((end-ms/1000, end, kind, key, stage, ms))
    for row in rows:
        gap = row.get('frame_gap')
        if not gap or not (row.get('clock_anchors') or row.get('source_clock') == 'native_monotonic'):
            continue
        end = gap['end_s']
        start = end-gap['gap_ms']/1000
        hits = []
        graphics = []
        for a, b, kind, key, stage, ms in stages:
            overlap = min(end, b) - max(start, a)
            if overlap > .000001:
                hits.append(dict(kind=kind, key=key, stage=stage, duration_ms=ms,
                                 overlap_ms=round(1000*overlap, 3), end_s=round(b, 6)))
                if kind == 'pipeline' and stage == 'driver_gpl':
                    graphics.append((max(start, a), min(end, b), key))
        # Wall-clock coverage only. Parallel jobs and nested library stages
        # must not inflate a batch beyond the native flip interval.
        cursor, total = start, 0.0
        for a, b, _ in sorted(graphics):
            total += max(0.0, b - max(cursor, a))
            cursor = max(cursor, b)
        gap['driver_gpl_union_ms'] = round(total * 1000, 3)
        gap['driver_gpl_keys'] = sorted({key for _, _, key in graphics})
        gap['compile_stage_overlaps'] = hits
    return rows


def native_stages(game, errors, origin):
    """Inspect port flip gaps and worker timestamps on CLOCK_MONOTONIC, without MangoHud."""
    stamps = [int(x) for x in re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)]
    if len(stamps) < 2 or any(a >= b for a,b in zip(stamps, stamps[1:])):
        raise ValueError('Missing or unordered native flips')
    rows = [dict(frame_gap=gap, source_clock='native_monotonic') for gap in frame_gaps(game, origin)]
    compile_evidence(rows, errors, origin)
    protect_evidence(rows, errors, origin)
    return [r['frame_gap'] for r in rows]


def review(folder, phases=None):
    def read(name):
        return json.loads((folder / name).read_text())
    samples = read('telemetry.json')
    origins = [s['monotonic_ns'] / 1e9 - s['elapsed_s'] for s in samples]
    if not origins or max(origins) - min(origins) > .005:
        raise ValueError('Unstable telemetry time origin')
    origin = median(origins)
    shots = [(s['begin_monotonic_ns']/1e9-origin, s['end_monotonic_ns']/1e9-origin)
             for s in read('events.json') if s.get('action') == 'screenshot']
    with (folder / 'frames.csv').open() as stream:
        header = next(line for line in stream if line.startswith('fps,frametime,'))
        frames = [(float(r['elapsed']) / 1e9, float(r['frametime']))
                  for r in csv.DictReader(stream, fieldnames=header.strip().split(','))]
    log = (folder / 'capture-game.log').read_text(errors='replace')
    alignment = clock_alignment(frames, log, origin)
    if alignment:
        offset, count = alignment
        frames = [(t + offset, ms) for t, ms in frames]
    native = list(native_rows(log, origin))
    if phases is None:
        phases = read('reviewed-phases.json')
    rows = sorted(correlate(frames, phases, native, shots), key=lambda x:-x['ms'])
    if alignment:
        for row in rows:
            row.update(clock_offset_ms=round(offset*1000, 3), clock_anchors=count,
                       mango_end_s=round(row['at_s']-offset, 4))
    attach_gaps(rows, list(frame_gaps(log, origin)))
    kernel = folder / 'amdgpu-kernel.log'
    if kernel.is_file():
        match_gpu_timeouts(rows, origin, kernel.read_text(errors='replace'))
    errors = folder / 'capture-errors.log'
    wait_file = folder / 'main-wait.csv'
    tasks = []
    if wait_file.is_file():
        with wait_file.open() as stream:
            tasks = list(csv.DictReader(stream))
    gpu_tasks = []
    if (folder / 'gpu-wait.csv').is_file():
        with (folder / 'gpu-wait.csv').open() as stream:
            gpu_tasks = list(csv.DictReader(stream))
    recorder_tasks = []
    if (folder / 'recorder-wait.csv').is_file():
        with (folder / 'recorder-wait.csv').open() as stream:
            recorder_tasks = list(csv.DictReader(stream))
    workers = {}
    for key in ('vulkan', 'copy0', 'copy1'):
        path = folder / (key + '-wait.csv')
        if path.is_file():
            with path.open() as stream:
                workers[key] = list(csv.DictReader(stream))
    error_log = errors.read_text(errors='replace') if errors.is_file() else ''
    protect_evidence(rows, error_log, origin)
    compile_evidence(rows, error_log, origin)
    return guest_evidence(rows, error_log,
                          origin, tasks, gpu_tasks, recorder_tasks, workers)


if __name__ == '__main__':
    import sys
    for arg in sys.argv[1:]:
        folder = Path(arg)
        rows = review(folder)
        (folder / 'visible-stalls.json').write_text(json.dumps(rows, indent=2))
        print(folder.name, len(rows), 'spikes,', sum(r['matches']==1 for r in rows), 'unique candidates')

