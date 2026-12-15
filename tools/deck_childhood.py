"""Compare the scripted Childhood transition by guest camera time."""
import csv
import json
import math
from pathlib import Path
import re
from statistics import median
import sys
from deck_visible_stalls import clock_alignment


def window(frames, start, end):
    selected = [(t, ms) for t, ms in frames if start <= t-ms/1000 and t <= end]
    values = sorted(ms for _, ms in selected)
    if not values or sum(values) < 950 * (end-start):
        raise ValueError('Incomplete aligned interval')
    return dict(n=len(values), fps=round(1000/median(values), 2),
                p95=values[math.ceil(.95*len(values))-1],
                p99=values[math.ceil(.99*len(values))-1], peak=max(values),
                over50=sum(v > 50 for v in values), over100=sum(v > 100 for v in values))


def thread_cost(samples, log, start, end, hz):
    '''CPU time for persistent threads only. Use Deck getconf CLK_TCK, not display Hz.'''
    if hz <= 0 or not math.isfinite(hz):
        raise ValueError('Invalid clock tick rate')
    rows = [s for s in samples if start <= s['elapsed_s'] <= end]
    if len(rows) < 2 or rows[-1]['elapsed_s'] - rows[0]['elapsed_s'] < .9 * (end-start):
        raise ValueError('Insufficient thread history')
    left, right = rows[0], rows[-1]
    flips = [int(t)*1000 for t in re.findall(r'LatencyFrame ts_us=(\d+)', log)]
    count = sum(left['monotonic_ns'] < t <= right['monotonic_ns'] for t in flips)
    if not count:
        raise ValueError('Missing native frames')
    def threads(s):
        return {(t['tid'], t['name']): t['system_ticks'] for t in s['threads']}
    first, last = threads(left), threads(right)
    common = set.intersection(*(set(threads(s)) for s in rows))
    costs = [(last[k]-first[k], k) for k in common]
    if not costs or any(delta < 0 for delta, _ in costs):
        raise ValueError('Missing or reset system counters')
    scale = 1000 / (hz * count)
    return dict(native_frames=count, system_ms_per_flip=round(sum(x for x, _ in costs)*scale, 3),
                busiest=[dict(tid=k[0], name=k[1], system_ms_per_flip=round(x*scale, 3))
                         for x, k in sorted(costs, reverse=True)[:3]])


def analyze(folder, hz=None):
    def read(name):
        return json.loads((folder/name).read_text())
    m = read('manifest.json')
    if m['status'] != 'captured' or m['interactive'] or m['resolution'] != '720p':
        raise ValueError('Unexpected run configuration')
    origins = [s['monotonic_ns']/1e9-s['elapsed_s'] for s in read('telemetry.json')]
    if max(origins)-min(origins) > .005:
        raise ValueError('Unstable telemetry clock')
    origin = median(origins)
    trace = (folder/'capture-errors.log').read_text(errors='replace')
    flags = set(re.findall(r'SectionProfile: name=Section_Childhood timer_labels=(\d) guarded_copy=(\d) direct_copy=(\d)', trace))
    camera = re.findall(r'LatencyGuestCamera seq=0 ts_us=(\d+)', trace)
    if len(flags) != 1 or len(camera) != 1:
        raise ValueError('Unverified Childhood flags or first camera')
    anchor = int(camera[0])/1e6-origin
    with (folder/'frames.csv').open() as stream:
        header = next(line for line in stream if line.startswith('fps,frametime,'))
        frames = [(float(r['elapsed'])/1e9, float(r['frametime']))
                  for r in csv.DictReader(stream, fieldnames=header.strip().split(','))]
    alignment = clock_alignment(frames, (folder/'capture-game.log').read_text(errors='replace'), origin)
    if not alignment:
        raise ValueError('No MangoHud clock alignment')
    offset, count = alignment
    frames = [(t+offset-anchor, ms) for t, ms in frames]
    cpu = thread_cost(read('telemetry.json'), (folder/'capture-game.log').read_text(errors='replace'),
                      anchor+2, anchor+20, hz) if hz is not None else None
    return dict(cpu=cpu, run=folder.name, flags=''.join(flags.pop()), camera_s=round(anchor, 4),
                anchors=count, boundary=window(frames, 0, 2), scene=window(frames, 2, 20))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--clk-tck', type=int)
    parser.add_argument('folders', nargs='+')
    args = parser.parse_args()
    for arg in args.folders:
        print(json.dumps(analyze(Path(arg), args.clk_tck)))
