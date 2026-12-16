"""Motion after scripted stick steps, not presentation or causal latency."""
import json
from pathlib import Path
import re
from statistics import median
import sys
from deck_guest_response import guest_samples, response


def turns(log, origin_us, lo, hi):
    samples = guest_samples(log)
    reads = sorted((int(t),int(rx)) for t,rx in re.findall(
        r'LatencyInput seq=\d+ ts_us=(\d+) buttons=\d+ lx=\d+ ly=\d+ rx=(\d+) ry=\d+', log))
    rows = []
    for (prev,last),(t,rx) in zip(reads,reads[1:]):
        if last != 128 or abs(rx-128) < 48 or not 0 < t-prev <= 200000 or rx > 255:
            continue
        at = (t-origin_us)/1e6
        if not lo <= at < hi:
            continue
        # The existing helper uses only direction. Keep exact amplitude for pair matching.
        motion = response(samples,t,255 if rx>128 else 0)
        rows.append(dict(at_s=round(at,4),rx=rx,motion=motion))
    return rows


def pair(a,b,tolerance=.25):
    def near(x,ys):
        return [y for y in ys if y['rx']==x['rx'] and abs(y['at_s']-x['at_s'])<=tolerance]
    deltas = []
    for x in a:
        matches = near(x,b)
        if len(matches)!=1 or len(near(matches[0],a))!=1:
            continue
        y = matches[0]
        if not x['motion'] or not y['motion']:
            continue
        u,v = (p['motion']['one_degree_ms'] for p in (x,y))
        if u is not None and v is not None:
            deltas.append(round(v-u,3))
    return dict(steps=[len(a),len(b)],paired_deltas_ms=deltas,
                median_ms=median(deltas) if deltas else None)


def read_run(folder,lo,hi):
    log = '\n'.join((folder/p).read_text(errors='replace') for p in ('capture-errors.log','capture-game.log'))
    origin = median(t['monotonic_ns']/1000-t['elapsed_s']*1e6
                    for t in json.loads((folder/'telemetry.json').read_bytes()))
    return turns(log,origin,lo,hi)


if __name__ == '__main__':
    lo,hi = map(float,sys.argv[1:3])
    rows = [read_run(Path(s),lo,hi) for s in sys.argv[3:]]
    if len(rows)!=4:
        raise ValueError('Pass four paths ordered A B B A')
    print(json.dumps([pair(rows[0],rows[1]),pair(rows[3],rows[2])]))
