"""Matched guest camera / submission / release phases. Neither GPU time nor display latency."""
from bisect import bisect_left
import json
from pathlib import Path
import re
from statistics import median
import sys


def phases(game, errors, start_us, end_us, *, windows=None):
    flips = [int(x) for x in re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)]
    cameras = sorted(map(int, re.findall(r'LatencyGuestCamera seq=\d+ ts_us=(\d+)', errors)))
    pattern = (r'^LatencySubmitDone ts_us=(\d+) release_us=(\d+) wait_at_end=1 '
               r'previous_done_us=\d+ submitted_us=(\d+)')
    submits = [tuple(map(int, row)) for row in re.findall(pattern, game, re.M)]
    releases = [row[1] for row in submits]
    for stamps in (flips, releases):
        if len(stamps) < 2 or any(a >= b for a,b in zip(stamps,stamps[1:])):
            raise ValueError('Missing or unordered markers')
    traces = [tuple(map(int, row)) for row in re.findall(
        r'^BenchDeadline begin_us=(\d+) end_us=(\d+) target_us=(\d+)', errors, re.M)]
    if any(b < a for a,b,_ in traces) or any(x[1] > y[0] for x,y in zip(traces,traces[1:])):
        raise ValueError('Overlapping or reversed frame deadlines')
    starts = [a for a,_,_ in traces]
    matched = {}
    for i, t in enumerate(releases):
        j = bisect_left(flips, t-5000)
        if j < len(flips) and flips[j] <= t+5000 and bisect_left(flips,t+5001) == j+1:
            matched.setdefault(j, []).append(i)
    # A second SubmitDone can begin after this flip and finish within 5 ms.
    # Exclude it only if one wait actually spans the flip. Never pick the
    # nearest timestamp among competing waits or bridge skipped submissions.
    for j, indices in matched.items():
        if len(indices) > 1:
            tick = flips[j]
            active = [i for i in indices if submits[i][0] <= tick]
            if len(active) == 1:
                entry, release, submitted = submits[active[0]]
                if entry <= submitted <= tick <= release:
                    matched[j] = active
    total = 0
    peak = None
    rows = []
    for j in range(1,len(flips)):
        if flips[j-1] < start_us or flips[j] > end_us:
            continue
        total += 1
        duration = flips[j]-flips[j-1]
        if peak is None or duration > peak['frame_us']:
            peak = dict(end_us=flips[j], frame_us=duration, phases_ms=None)
        if len(matched.get(j-1,[])) != 1 or len(matched.get(j,[])) != 1:
            continue
        i = matched[j][0]
        if i != matched[j-1][0]+1:
            continue
        prev = releases[i-1]
        entry,release,submitted = submits[i]
        k = bisect_left(cameras,prev)
        if bisect_left(cameras,release) != k+1 or not cameras[k] <= entry <= submitted <= release:
            continue
        camera = cameras[k]
        if windows is not None:
            windows.append((camera,entry,duration))
        rows.append(dict(frame=flips[j]-flips[j-1], before_camera=camera-prev,
                         to_submit=entry-camera, submit=submitted-entry, wait=release-submitted))
        if peak['end_us'] == flips[j]:
            peak['phases_ms'] = rows[-1]
        if traces:
            left = max(0, bisect_left(starts,prev)-1)
            right = bisect_left(starts,camera)
            events = [(a,b,target) for a,b,target in traces[left:right] if b > prev or a >= prev]
            if not events:
                continue
            waits = [(a,b) for a,b,target in events if target > a]
            rows[-1]['deadline_wait'] = sum(min(b,camera)-max(a,prev) for a,b in waits)
            rows[-1]['unattributed_before_camera'] = camera-prev-rows[-1]['deadline_wait']
    if not rows:
        raise ValueError('No unambiguous frames')
    def summarize(group):
        if not group:
            return dict(n=0)
        result = dict(n=len(group), **{key:median(r[key] for r in group)/1000
                                       for key in ('frame','before_camera','to_submit','submit','wait')})
        if traces:
            covered = [r for r in group if 'deadline_wait' in r]
            result['deadline_samples'] = len(covered)
            if covered:
                result['deadline_positive'] = sum(r['deadline_wait'] > 0 for r in covered)
                result['deadline_max_ms'] = max(r['deadline_wait'] for r in covered)/1000
                for key in ('deadline_wait','unattributed_before_camera'):
                    result[key] = median(r[key] for r in covered)/1000
        return result
    if peak['phases_ms'] is not None:
        peak['phases_ms'] = {k:v/1000 for k,v in peak['phases_ms'].items()}
    return dict(total=total, peak=peak, all_ms=summarize(rows),
                slow_ms=summarize([r for r in rows if r['frame'] > 50000]))


if __name__ == '__main__':
    d = Path(sys.argv[1])
    origin = median(t['monotonic_ns']/1000-t['elapsed_s']*1e6 for t in json.loads((d/'telemetry.json').read_bytes()))
    print(json.dumps(phases((d/'capture-game.log').read_text(errors='replace'),
                            (d/'capture-errors.log').read_text(errors='replace'),
                            origin+1e6*float(sys.argv[2]), origin+1e6*float(sys.argv[3]))))
