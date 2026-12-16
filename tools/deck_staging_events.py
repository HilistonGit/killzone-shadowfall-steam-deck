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
        elif line.startswith(('Maintenance borrow:', 'StreamBacking:', 'Staging dedicated miss:', 'Staging ring miss:')):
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


def device_bursts(events):
    """Count device block requests, not measured VRAM residency or allocation time."""
    bursts = {}
    for entry in events:
        m = re.match(r'Staging (ring|dedicated) miss: frame=(\d+) type=0 request=(\d+)\b',
                     entry['event'])
        if not m or not entry['contained']:
            continue
        kind, tick, request = m[1], int(m[2]), int(m[3])
        if request <= 0:
            raise ValueError('Invalid staging request')
        if kind == 'ring':
            capacity = 16 << 20
            if request > capacity:
                raise ValueError('Oversized ring request')
        else:
            step = max(65536, (1 << (request.bit_length()-1)) // 4)
            capacity = ((request + step - 1) // step) * step
        burst = bursts.setdefault(tick, dict(ring=0, dedicated=0, capacity_bytes=0))
        burst[kind] += 1
        burst['capacity_bytes'] += capacity
    return bursts


if __name__ == '__main__':
    folder, start, end = sys.argv[1:]
    print(json.dumps(list(window(Path(folder), float(start), float(end)))))

