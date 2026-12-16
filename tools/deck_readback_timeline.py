"""Report synchronous readbacks >=2 ms. Frame overlap alone does not establish cause."""
from bisect import bisect_right
from pathlib import Path
from statistics import median
import json
import re
import sys


def analyze(game, errors, pid, origin, lo, hi):
    flips = list(map(int, re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)))
    if len(flips) < 2 or any(a >= b for a,b in zip(flips,flips[1:])):
        raise ValueError('Missing or unordered flips')
    cameras = sorted(map(int, re.findall(r'LatencyGuestCamera seq=\d+ ts_us=(\d+)', errors)))
    rows = []
    pattern = r'^BenchReadbackHex((?: [0-9a-f]{16}){11}(?:(?: [0-9a-f]{16}){3})?)$'
    samples = re.findall(pattern, errors, re.M)
    if not samples or len(samples) != errors.count('BenchReadbackHex'):
        raise ValueError('Missing or truncated readback samples')
    for line in samples:
        a,b,c,d,e,f,pc,addr,size,write,tid,*detail = (int(x,16) for x in line.split())
        if not (a <= b <= e <= f and f-a >= 2000 and write in (0,1) and
                ((not size and not c and not d) or (size and b <= c <= d <= e))):
            raise ValueError('Invalid readback timeline')
        ranges,first,length = detail or (None,None,None)
        if detail and ((not size and any(detail)) or
                       (size and (not ranges or not length or
                                  ((length+63)//64+ranges-1)*64 > size or
                                  (ranges == 1 and (length+63)//64*64 != size)))):
            raise ValueError('Invalid source ranges')
        t = (a-origin)/1e6
        if not lo <= t < hi:
            continue
        i = bisect_right(flips,a)
        frame_ms, phase = None, 'unmatched'
        if 0 < i < len(flips):
            start,end = flips[i-1:i+1]
            if f <= end:
                frame_ms = (end-start)/1000
                k = bisect_right(cameras,start)
                if bisect_right(cameras,end) == k+1:
                    phase = 'before' if f <= cameras[k] else 'after' if a >= cameras[k] else 'cross'
            else:
                phase = 'multi-frame'
        rows.append(dict(at_s=round(t,6), main=tid==pid, tid=tid, site=hex(pc),
                         address=hex(addr), write=bool(write), padded_bytes=size,
                         ranges=ranges, first_address=hex(first) if ranges else None,
                         first_bytes=length if ranges else None,
                         frame_ms=frame_ms, frame_end_us=flips[i] if frame_ms is not None else None,
                         phase=phase, total_ms=(f-a)/1000,
                         queue_ms=(b-a)/1000, finish_ms=(d-c)/1000,
                         other_callback_ms=(e-b-d+c)/1000, wake_ms=(f-e)/1000))
    return sorted(rows, key=lambda x:x['total_ms'], reverse=True)


def summarize(rows, flips, events, origin, lo, hi):
    """Count distinct frames. Site durations below 2 ms are not recorded."""
    shots = [(v['begin_monotonic_ns']/1000, v['end_monotonic_ns']/1000)
             for v in events if v['action'] == 'screenshot']
    if any(a >= b for a,b in shots):
        raise ValueError('Bad screenshot interval')
    eligible = {b: b-a for a,b in zip(flips,flips[1:])
                if origin+lo*1e6 <= a < b <= origin+hi*1e6
                and not any(a < y and b > x for x,y in shots)}
    if not eligible:
        raise ValueError('No complete flips outside screenshots')
    components = ('queue_ms','finish_ms','other_callback_ms','wake_ms')
    sites = {}
    covered = set()
    for r in rows:
        end = r['frame_end_us']
        if end not in eligible or not r['main']:
            continue
        key = (r['site'],r['write'],r['phase'])
        sites.setdefault(key,[]).append(r)
        covered.add(end)
    def report(key,group):
        ends = {r['frame_end_us'] for r in group}
        return dict(site=key[0],write=key[1],phase=key[2],samples=len(group),frames=len(ends),
                    over50=sum(eligible[t]>50000 for t in ends),
                    peak_ms=max(r['total_ms'] for r in group),
                    sum_ms={k:round(sum(r[k] for r in group),3) for k in components})
    return dict(frames=len(eligible),over50=sum(t>50000 for t in eligible.values()),
                main_frames=len(covered),main_over50=sum(eligible[t]>50000 for t in covered),
                worker_samples=sum(not r['main'] for r in rows),
                multi_frame=sum(r['phase']=='multi-frame' for r in rows),
                sites=sorted((report(k,g) for k,g in sites.items()),
                             key=lambda r:(r['over50'],r['peak_ms']),reverse=True))


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    origin = median(t['monotonic_ns']/1000-t['elapsed_s']*1e6
                    for t in json.loads((folder/'telemetry.json').read_bytes()))
    pid = json.loads((folder/'manifest.json').read_bytes())['pid']
    game = (folder/'capture-game.log').read_text(errors='replace')
    errors = (folder/'capture-errors.log').read_text(errors='replace')
    lo,hi = map(float,sys.argv[2:4])
    result = analyze(game,errors,pid,origin,lo,hi)
    if '--summary' in sys.argv[4:]:
        flips = list(map(int, re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)))
        events = json.loads((folder/'events.json').read_bytes())
        result = summarize(result,flips,events,origin,lo,hi)
    print(json.dumps(result))
