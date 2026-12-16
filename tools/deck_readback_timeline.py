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
    pattern = r'^BenchReadbackHex((?: [0-9a-f]{16}){11})$'
    samples = re.findall(pattern, errors, re.M)
    if not samples or len(samples) != errors.count('BenchReadbackHex'):
        raise ValueError('Missing or truncated readback samples')
    for line in samples:
        a,b,c,d,e,f,pc,addr,size,write,tid = (int(x,16) for x in line.split())
        if not (a <= b <= e <= f and f-a >= 2000 and write in (0,1) and
                ((not size and not c and not d) or (size and b <= c <= d <= e))):
            raise ValueError('Invalid readback timeline')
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
                         frame_ms=frame_ms, phase=phase, total_ms=(f-a)/1000,
                         queue_ms=(b-a)/1000, finish_ms=(d-c)/1000,
                         other_callback_ms=(e-b-d+c)/1000, wake_ms=(f-e)/1000))
    return sorted(rows, key=lambda x:x['total_ms'], reverse=True)


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    origin = median(t['monotonic_ns']/1000-t['elapsed_s']*1e6
                    for t in json.loads((folder/'telemetry.json').read_bytes()))
    pid = json.loads((folder/'manifest.json').read_bytes())['pid']
    print(json.dumps(analyze((folder/'capture-game.log').read_text(errors='replace'),
                             (folder/'capture-errors.log').read_text(errors='replace'),
                             pid, origin, float(sys.argv[2]), float(sys.argv[3]))))
