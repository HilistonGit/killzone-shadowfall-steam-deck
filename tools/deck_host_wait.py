"""Attribute pre-camera time to a selected Linux module."""
from bisect import bisect_left
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median
import sys


def analyze(game, errors, origin, start, end, *, gpu=False):
    flips = [int(x) for x in re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)]
    cameras = sorted(int(x) for x in re.findall(r'LatencyGuestCamera seq=\d+ ts_us=(\d+)', errors))
    prefix = 'GpuHostWait' if gpu else 'HostWait'
    events = re.findall(r'(?m)^' + prefix + r' op=(wait|timed|clock|cpp|lock|rdlock|wrlock|signal|broadcast) site=(0x[0-9a-f]+) '
                        r'end_us=(\d+) duration_us=(\d+) tid=(\d+) rc=(-?\d+)', errors)
    if not events or not cameras or any(b <= a for a,b in zip(flips,flips[1:])):
        raise ValueError('Missing host probe or invalid frame clock')
    waits, signals = [], []
    for op, site, stamp, duration, tid, rc in events:
        t = int(stamp)
        address = hex(int(site,16)-1)
        if op in ('signal','broadcast'):
            signals.append((t, address, int(tid)))
        else:
            waits.append((t-int(duration), t, address, op, int(rc)))
    if not waits:
        raise ValueError('No observed waits')
    groups = {}
    for name in ('normal','late','slow'):
        costs, observed = [], []
        sites, candidates = Counter(), Counter()
        for a,b in zip(flips,flips[1:]):
            if a/1e6-origin < start or b/1e6-origin > end:
                continue
            if name != ('normal' if b-a <= 36000 else 'late' if b-a <= 50000 else 'slow'):
                continue
            i = bisect_left(cameras,a)
            if bisect_left(cameras,b) != i+1:
                continue
            camera = cameras[i]
            costs.append(camera-a)
            total = 0
            for x,y,site,op,rc in waits:
                overlap = min(y,camera)-max(a,x)
                if overlap <= 0:
                    continue
                total += overlap
                sites[f'{site} {op} rc={rc}'] += overlap
                if op in ('wait', 'timed') and a <= y <= camera:
                    for t,producer,tid in signals:
                        if x <= t <= y:
                            candidates[f'{producer} tid={tid}'] += 1
            if total > camera-a:
                raise ValueError('Overlapping main thread wait records')
            observed.append(total)
        if costs:
            groups[name] = dict(frames=len(costs), before_camera_ms=median(costs)/1000,
                                host_wait_ms=median(observed)/1000, site_us=sites,
                                candidate_signals=candidates)
    if not groups:
        raise ValueError('No unambiguous frame and camera pairs')
    return groups


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    telemetry = json.loads((folder/'telemetry.json').read_bytes())
    origin = median(t['monotonic_ns']/1e9-t['elapsed_s'] for t in telemetry)
    print(json.dumps(analyze((folder/'capture-game.log').read_text(errors='replace'),
                             (folder/'capture-errors.log').read_text(errors='replace'),
                             origin, float(sys.argv[2]), float(sys.argv[3]), gpu='--gpu' in sys.argv[4:]), indent=2))

