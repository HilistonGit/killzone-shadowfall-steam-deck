"""Correlate visible MangoHud spikes with unique native stalls, leaving ambiguity explicit."""
import csv
import json
import re
from pathlib import Path
from statistics import median


def native_rows(log, origin):
    stamp = None
    row = None
    for line in log.splitlines():
        if line.startswith('LatencyFrame ts_us='):
            if row:
                yield row
                row = None
            stamp = int(line.split('=', 1)[1].split()[0]) / 1e6 - origin
        elif line.startswith('Stall: ') and stamp is not None:
            row = dict(native_end_s=round(stamp, 6), native_ms=float(line.split()[1]), detail=line)
            stamp = None
        elif row and line.startswith('       '):
            for label, pattern in [('protect_ms', r'protect ([\d.]+), image create'),
                                   ('write_fault_ms', r'write faults ([\d.]+) ms'),
                                   ('uploads_mb', r'([\d.]+) MB image uploads'),
                                   ('draws', r'(\d+) draws,'),
                                   ('kernel_ms', r'kernel ([\d.]+) ms')]:
                m = re.search(pattern, line)
                if m:
                    row[label] = float(m[1])
    if row:
        yield row


def correlate(frames, phases, native, shots):
    for t, ms in frames:
        start = t - ms / 1000
        if ms <= 50:
            continue
        overlap = [(a, b, label) for a, b, label in phases if a < t and start < b]
        if len(overlap) != 1:
            continue
        a, b, label = overlap[0]
        if label not in ('play', 'gameplay', 'cutscene') or start < a or t > b:
            continue
        hits = [n for n in native if abs(t - n['native_end_s']) <= .025 and abs(ms - n['native_ms']) <= 2]
        yield dict(at_s=round(t, 4), ms=ms, phase=label,
                   screenshot_overlap=any(x < t and y > start for x, y in shots),
                   matches=len(hits), native=hits[0] if len(hits) == 1 else None)


def review(folder, phases=None):
    def read(name):
        return json.loads((folder / name).read_text())
    samples = read('telemetry.json')
    origins = [s['monotonic_ns'] / 1e9 - s['elapsed_s'] for s in samples]
    if not origins or max(origins) - min(origins) > .005:
        raise ValueError('Unstable telemetry time origin')
    origin = median(origins)
    shots = [(s['begin_monotonic_ns']/1e9-origin, s['end_monotonic_ns']/1e9-origin)
             for s in read('events.json') if s.get('action') == 'screenshot']
    with (folder / 'frames.csv').open() as stream:
        header = next(line for line in stream if line.startswith('fps,frametime,'))
        frames = [(float(r['elapsed']) / 1e9, float(r['frametime']))
                  for r in csv.DictReader(stream, fieldnames=header.strip().split(','))]
    native = list(native_rows((folder / 'capture-game.log').read_text(errors='replace'), origin))
    if phases is None:
        phases = read('reviewed-phases.json')
    return sorted(correlate(frames, phases, native, shots), key=lambda x:-x['ms'])


if __name__ == '__main__':
    import sys
    for arg in sys.argv[1:]:
        folder = Path(arg)
        rows = review(folder)
        (folder / 'visible-stalls.json').write_text(json.dumps(rows, indent=2))
        print(folder.name, len(rows), 'spikes,', sum(r['matches']==1 for r in rows), 'unique candidates')

