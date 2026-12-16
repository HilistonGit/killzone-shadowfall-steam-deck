"""Group opt-in main thread samples by frame and camera phase. Counts are not durations."""
from bisect import bisect_left, bisect_right
from collections import Counter
import json
from pathlib import Path
import re
import sys


def analyze(game, errors):
    flips = [int(x) for x in re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)]
    cameras = sorted(map(int, re.findall(r'LatencyGuestCamera seq=\d+ ts_us=(\d+)', errors)))
    done = re.findall(r'^BenchFutexStack sent=(\d+)$', errors, re.M)
    stamps = list(re.finditer(r'^BenchFutexStack us_hex=([0-9a-f]{16})$', errors, re.M))
    if len(done) != 1 or len(stamps) != int(done[0]) or not stamps:
        raise ValueError('Missing, merged or incomplete stack samples')
    if not cameras or len(flips) < 2 or any(a >= b for a,b in zip(flips,flips[1:])):
        raise ValueError('Invalid frame or camera clock')
    groups = {}
    frames = Counter()
    affected = {}
    for a,b in zip(flips,flips[1:]):
        if bisect_left(cameras,b)-bisect_left(cameras,a)==1:
            frames['normal' if b-a <= 36000 else 'late' if b-a <= 50000 else 'slow'] += 1
    skipped = 0
    for j, stamp in enumerate(stamps):
        t = int(stamp[1], 16)
        i = bisect_right(flips,t)
        if not 0 < i < len(flips):
            skipped += 1
            continue
        a,b = flips[i-1:i+1]
        k = bisect_left(cameras,a)
        if bisect_left(cameras,b) != k+1:
            skipped += 1
            continue
        label = 'normal' if b-a <= 36000 else 'late' if b-a <= 50000 else 'slow'
        label += '-before' if t < cameras[k] else '-after'
        block = errors[stamp.end():stamps[j+1].start() if j+1<len(stamps) else None]
        rows = re.findall(r'tid=([0-9a-f]{16}) rip=([0-9a-f]{16}) image-relative=([0-9a-f]{16}) host-relative=([0-9a-f]{16})', block)
        if not rows or len(set(r[0] for r in rows)) != 1:
            raise ValueError('Incomplete or mixed thread dump')
        chain = ' '.join(f'{int(pc,16):x}/{int(guest,16):x}' for _,pc,guest,_ in rows)
        groups.setdefault(label,Counter())[chain] += 1
        affected.setdefault(label, {}).setdefault(chain, set()).add(i)
    if not groups:
        raise ValueError('No unambiguous frames')
    distinct = {label: {chain: len(ids) for chain,ids in chains.items()}
                for label,chains in affected.items()}
    return dict(samples=len(stamps), skipped=skipped, pc_and_guest_offset=groups,
                unambiguous_frames_full_log=frames, distinct_frames_by_chain=distinct)


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    print(json.dumps(analyze((folder/'capture-game.log').read_text(errors='replace'),
                             (folder/'capture-errors.log').read_text(errors='replace')), indent=2))
