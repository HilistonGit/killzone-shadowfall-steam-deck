"""Rank repeated driver work overlapping slow native frames in accepted campaign slices."""
from bisect import bisect_right
from collections import defaultdict
import json
from pathlib import Path
import re
from statistics import median
import sys
from deck_native_survey import survey


def overlaps(flips, errors, start, end, shots):
    if any(b <= a for a, b in zip(flips, flips[1:])):
        raise ValueError('Unordered flips')
    pattern = r'\[compile-stage\] kind=pipeline key=([a-f0-9]{16}) stage=driver_gpl ms=(\d+\.\d+) end_us=(\d+)'
    for key, ms, stamp in re.findall(pattern, errors):
        stop = int(stamp)
        begin = stop - round(float(ms)*1000)
        i = max(1, bisect_right(flips, begin))
        while i < len(flips) and flips[i-1] < stop:
            a, b = flips[i-1], flips[i]
            i += 1
            if a < start or b > end or b-a <= 50000 or any(a < y and b > x for x,y in shots):
                continue
            cost = min(stop,b)-max(begin,a)
            if cost > 0:
                yield key, b, (b-a)/1000, cost/1000


def rank(root, prefixes, index):
    hits = defaultdict(dict)
    for prefix in prefixes:
        for card, result in survey(root, prefix)['results'].items():
            if result['rejection']:
                continue
            d = root/result['run']
            def read(name):
                return json.loads((d/name).read_bytes())
            base = median(t['monotonic_ns']/1000-t['elapsed_s']*1e6 for t in read('telemetry.json'))
            game = (d/'capture-game.log').read_text(errors='replace')
            flips = [int(x) for x in re.findall(r'^LatencyFrame ts_us=(\d+)', game, re.M)]
            shots = [(s['begin_monotonic_ns']/1000,s['end_monotonic_ns']/1000)
                     for s in read('events.json') if s['action']=='screenshot']
            errors = (d/'capture-errors.log').read_text(errors='replace')
            a,b = result['interval']
            for key, stamp, frame, cost in overlaps(flips,errors,base+a*1e6,base+b*1e6,shots):
                if 'g_0x'+key+'.key' in index:
                    continue
                group = hits[card,key]
                group[d.name] = max(group.get(d.name, (0,0,0)), (cost, frame, round((stamp-base)/1e6,3)))
    return sorted(((min(v[0] for v in group.values()),card,key,group)
                   for (card,key),group in hits.items() if len(group)>=2), reverse=True)


if __name__ == '__main__':
    idx = {s.split()[0] for s in Path('shader-catalog/catalog.index').read_text().splitlines() if s}
    for row in rank(Path(sys.argv[1]),sys.argv[2:],idx):
        print(json.dumps(row))

