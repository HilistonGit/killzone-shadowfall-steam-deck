"""Bracket staging activity between adjacent logged frames, never assign exact GPU time."""
import json
import re
import statistics
import sys
from pathlib import Path


def bracket(lines, origin):
    previous = None
    pending = []
    for line in lines:
        stamp = re.match(r'LatencyFrame ts_us=(\d+)', line)
        if stamp:
            now = int(stamp[1]) / 1e6 - origin
            if previous is not None and now < previous:
                raise ValueError('Non-monotonic frame markers')
            for event in pending:
                yield previous, now, event
            previous = now
            pending.clear()
        elif line.startswith(('Maintenance borrow:', 'StreamBacking:', 'Staging dedicated miss:')):
            pending.append(line.strip())
    for event in pending:
        yield previous, None, event


def window(folder, start, end):
    rows = json.loads((folder/'telemetry.json').read_bytes())
    origin = statistics.median(s['monotonic_ns']/1e9 - s['elapsed_s'] for s in rows)
    with (folder/'capture-game.log').open(errors='replace') as lines:
        for lo, hi, event in bracket(lines, origin):
            if (lo is not None and lo > end) or (hi is not None and hi < start):
                continue
            inside = lo is not None and hi is not None and start <= lo <= hi <= end
            yield dict(start=lo, end=hi, contained=inside, event=event)


if __name__ == '__main__':
    folder, start, end = sys.argv[1:]
    print(json.dumps(list(window(Path(folder), float(start), float(end)))))

