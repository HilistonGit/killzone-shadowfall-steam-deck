"""Screen time slices without assuming menu navigation produced gameplay."""
import csv
import json
import re
from pathlib import Path
from statistics import median

from deck_patriot_report import excess_ms


def screen(folder):
    manifest = json.loads((folder / 'manifest.json').read_text())
    if manifest.get('status') != 'captured':
        raise ValueError('Missing completed capture')
    with (folder / 'frames.csv').open() as stream:
        header = next(line for line in stream if line.startswith('fps,frametime,'))
        frames = [(float(r['elapsed']) / 1e9, float(r['frametime']))
                  for r in csv.DictReader(stream, fieldnames=header.strip().split(','))]
    duration = manifest['duration_s']
    if not frames or frames[-1][0] < duration - 2:
        raise ValueError('Truncated recording')
    game = (folder / 'capture-game.log').read_text(errors='replace')
    errors = (folder / 'capture-errors.log').read_text(errors='replace')
    sections = re.findall(r'BenchSection: .*? name=(\S+)', errors)
    result = dict(assets=manifest.get('level_asset_identity'), sections=sections,
                  review='Confirm scene and movement visually before classifying gameplay',
                  compile_waits_ms=[int(t) for t in re.findall(r'Shaders: waited (\d+) ms', game)],
                  windows=[])
    for start in range(0, duration, 10):
        end = min(start + 10, duration)
        rows = [(dt, t) for t, dt in frames if start <= t < end]
        if not rows:
            raise ValueError(f'No frames in window starting at {start}')
        ms = sorted(dt for dt, _ in rows)
        peak, at = max(rows)
        result['windows'].append(dict(start=start, end=end, median_fps=round(1000/median(ms), 2),
            p95=round(ms[int(.95*len(ms))], 2), p99=round(ms[int(.99*len(ms))], 2),
            max_ms=round(peak, 2), at_s=round(at, 3), over50=sum(dt > 50 for dt in ms),
            over100=sum(dt > 100 for dt in ms), excess_ms=round(excess_ms(frames, start, end))))
    return result


if __name__ == '__main__':
    import sys
    for argument in sys.argv[1:]:
        folder = Path(argument)
        result = screen(folder)
        (folder / 'grounded-windows.json').write_text(json.dumps(result, indent=2))
        print(folder.name, result['assets'], result['sections'], result['compile_waits_ms'])
        for row in sorted(result['windows'], key=lambda r: -r['excess_ms'])[:4]:
            print(row)

