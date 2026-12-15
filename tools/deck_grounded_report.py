"""Screen time slices without assuming menu navigation produced gameplay."""
import csv
import json
import re
from pathlib import Path
from statistics import median

from deck_patriot_report import excess_ms


def pressure_intervals(samples, frames):
    """Report counter deltas around long frames, without attributing system PSI to a thread."""
    def delta(a, b, *keys):
        for key in keys:
            if not isinstance(a, dict) or not isinstance(b, dict):
                return None
            a, b = a.get(key), b.get(key)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b >= a:
            return b - a
        return None

    peaks = [(t, ms) for t, ms in frames if ms > 100]
    for a, b in zip(samples, samples[1:]):
        start, end = a['elapsed_s'], b['elapsed_s']
        overlap = [round(t, 4) for t, ms in peaks if start < t and t - ms / 1000 < end]
        if overlap and end > start:
            psi = delta(a, b, 'memory_psi_total_us', 'full')
            yield dict(start=start, end=end, frame_ends_s=overlap,
                       system_full_psi_ms=psi / 1000 if psi is not None else None,
                       swap_out_pages=delta(a, b, 'vmstat', 'pswpout'),
                       direct_scan_pages=delta(a, b, 'vmstat', 'pgscan_direct'),
                       process_major_faults=delta(a, b, 'process_major_faults'))

def peak_pressure(intervals, end_s, frame_ms):
    """Use only fully enclosed samples. No sample is distinct from a measured zero."""
    inside = [i for i in intervals if end_s - frame_ms / 1000 <= i['start']
              and i['end'] <= end_s]
    result = dict(samples=len(inside),
                  covered_ms=round(sum(i['end'] - i['start'] for i in inside) * 1000, 2))
    for key in ('swap_out_pages', 'direct_scan_pages', 'system_full_psi_ms', 'process_major_faults'):
        values = [i[key] for i in inside]
        result[key] = sum(values) if values and None not in values else None
    return result


def rank_windows(report, phases=()):
    """Screen candidates without declaring a scene valid from frame timing alone.

    Phases are visually reviewed (start, end, label) intervals in capture seconds.
    Do not give a gameplay label to windows crossing a transition.
    """
    ranked = []
    phases = list(phases)
    for row in report['windows']:
        labels = [(start, end, label) for start, end, label in phases
                  if start < row['end'] and end > row['start']]
        if len(labels) != 1:
            continue
        start, end, phase = labels[0]
        if phase not in ('play', 'gameplay', 'cutscene') or start > row['start'] or end < row['end']:
            continue
        if row.get('first_frame_start', row['start']) < start:
            continue
        # Require a full sample before flagging a sustained low frame rate.
        fps = row['median_fps'] if row['end'] - row['start'] >= 10 else float('inf')
        if row['max_ms'] > 500 or fps < 20:
            priority = 0
        elif row['max_ms'] >= 100 or fps < 28:
            priority = 1
        elif row['over50'] or row['p95'] > 36 or row['p99'] > 40:
            priority = 2
        else:
            priority = 3
        ranked.append(dict(row, phase=phase, priority=priority))
    return sorted(ranked, key=lambda x: (x['priority'], -x['max_ms'], -x['excess_ms']))


def catalog_import(log):
    prepared = re.findall(r'Shader catalog: preparing (\d+) supplied recipes', log)
    accepted = re.findall(r'Shader catalog: accepted (\d+) pipeline recipes, imported (\d+) blobs', log)
    if len(prepared) != 1 or len(accepted) != 1 or prepared[0] != accepted[0][0]:
        return None
    return dict(recipes=int(prepared[0]), imported_blobs=int(accepted[0][1]))


def shader_waits(game):
    """PendingDraws resets each printed interval. A partial tail need not be logged."""
    intervals = [tuple(map(int, x)) for x in re.findall(
        r'Shaders: (\d+) draws skipped while compiling \(live targets\), '
        r'(\d+) waits for a compile \((\d+) ms in all, worst (\d+) ms\)', game)]
    return dict(reports=len(intervals), skipped_draws=sum(x[0] for x in intervals),
                waits=sum(x[1] for x in intervals), total_ms=sum(x[2] for x in intervals),
                worst_ms=max((x[3] for x in intervals), default=None))


def review_flags(sections, windows):
    flags = []
    if not sections:
        flags.append('unconfirmed section')
    if windows and all(w['median_fps'] > 50 for w in windows):
        flags.append('possible video-only capture')
    if any(w['max_ms'] > 500 for w in windows):
        flags.append('review loading boundary')
    return flags


def unreviewed_peaks(frames, phases):
    """Keep ambiguous long frames out of ranking without losing them in partial reviews."""
    for t, ms in frames:
        if ms < 100:
            continue
        start = t - ms / 1000
        overlaps = [(a, b, label) for a, b, label in phases if a <= t and b > start]
        if len(overlaps) == 1:
            a, b, label = overlaps[0]
            if a <= start and t < b and label in ('play', 'gameplay', 'cutscene', 'loading', 'menu'):
                continue
        yield dict(at_s=round(t, 4), ms=round(ms, 2), crosses_boundary=bool(overlaps))


def require_observed_section(folder, expected):
    """Check both engine and profile tags without shifting the capture time origin."""
    source = folder / 'section-events.json'
    if not source.is_file():
        raise ValueError('Missing section history')
    events = json.loads(source.read_text())
    for tag in ('BenchSection:', 'SectionProfile:'):
        history = []
        for record in events:
            if record.get('source') != 'errors.log' or not record['event'].startswith(tag):
                continue
            name = re.search(r'\bname=(\S*)', record['event'])
            if not name:
                raise ValueError('Malformed section event')
            if name[1] or history:
                history.append(name[1])
        if set(history) != {expected}:
            raise ValueError(f'{tag} expected {expected}, got {history}')


def screen(folder, phases=None):
    manifest = json.loads((folder / 'manifest.json').read_text())
    if manifest.get('status') != 'captured':
        raise ValueError('Missing completed capture')
    expected = manifest.get('route', {}).get('expected_observed_section')
    if expected:
        require_observed_section(folder, expected)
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
    proof = folder / 'catalog-startup.log'
    phase_file = folder / 'reviewed-phases.json'
    if phases is None:
        phases = json.loads(phase_file.read_text()) if phase_file.exists() else []
    result = dict(catalog_import=catalog_import(proof.read_text(errors='replace')) if proof.is_file() else None,
                  assets=manifest.get('level_asset_identity'), sections=sections,
                  review='Confirm scene and movement visually before classifying gameplay',
                  shader_reports=shader_waits(game),
                  compile_waits_ms=[int(t) for t in re.findall(r'Shaders: waited (\d+) ms', game)],
                  windows=[])
    boundaries = {t for a, b, _ in phases for t in (a, b)}
    telemetry = folder / 'telemetry.json'
    if telemetry.is_file():
        from deck_visible_stalls import clock_alignment
        origins = [v['monotonic_ns']/1e9-v['elapsed_s'] for v in json.loads(telemetry.read_text())
                   if 'monotonic_ns' in v and 'elapsed_s' in v]
        if origins and max(origins)-min(origins) <= .005:
            alignment = clock_alignment(frames, game, median(origins))
            if alignment:
                offset, count = alignment
                frames = [(t+offset, dt) for t, dt in frames]
                result.update(clock_offset_s=offset, clock_anchors=count)
    measured = [(t, dt) for t, dt in frames
                if not any(t - dt / 1000 < edge <= t for edge in boundaries)]
    edges = sorted({0, duration, *range(0, duration, 10),
                    *(t for t in boundaries if 0 < t < duration)})
    for start, end in zip(edges, edges[1:]):
        rows = [(dt, t) for t, dt in measured if start <= t < end]
        if not rows:
            if phases:
                continue
            raise ValueError(f'No frames in window starting at {start}')
        ms = sorted(dt for dt, _ in rows)
        peak, at = max(rows)
        result['windows'].append(dict(start=start, end=end, median_fps=round(1000/median(ms), 2),
            p95=round(ms[int(.95*len(ms))], 2), p99=round(ms[int(.99*len(ms))], 2),
            max_ms=round(peak, 2), at_s=round(at, 3), over50=sum(dt > 50 for dt in ms),
            over100=sum(dt > 100 for dt in ms), excess_ms=round(excess_ms(measured, start, end))))
    result['review_flags'] = review_flags(sections, result['windows'])
    telemetry = folder / 'telemetry.json'
    if telemetry.is_file():
        result['pressure_intervals'] = list(pressure_intervals(json.loads(telemetry.read_text()), frames))
        for row in result['windows']:
            if row['max_ms'] > 500:
                row['enclosed_pressure'] = peak_pressure(
                    result['pressure_intervals'], row['at_s'], row['max_ms'])
    result['rank'] = rank_windows(result, phases)
    result['unreviewed_peaks'] = list(unreviewed_peaks(frames, phases))
    result['needs_phase_review'] = not phases or bool(result['unreviewed_peaks'])
    return result


if __name__ == '__main__':
    import sys
    for argument in sys.argv[1:]:
        folder = Path(argument)
        result = screen(folder)
        (folder / 'grounded-windows.json').write_text(json.dumps(result, indent=2))
        print(folder.name, result['assets'], result['sections'], result['compile_waits_ms'])
        for row in result['rank'][:4]:
            print(row)



def descent_stats(poses, frames):
    """Align the same five seconds by position. Keep the whole frame across a boundary."""
    from deck_follow import industrial_window
    start, end = industrial_window(poses)
    rows = [(dt, t) for t, dt in frames if t > start and t - dt / 1000 < end]
    if not rows or rows[0][1] - rows[0][0]/1000 > start + .01 or rows[-1][1] < end - .01:
        raise ValueError('Missing descent endpoints')
    for (_, previous), (dt, t) in zip(rows, rows[1:]):
        if t <= previous or t - previous - dt/1000 > .05:
            raise ValueError('Incomplete descent frame sequence')
    ms = sorted(dt for dt, _ in rows)
    peak, at = max(rows)
    return dict(start=start, end=end, count=len(ms), median_fps=round(1000/median(ms), 2),
                p99=round(ms[int(.99*len(ms))], 2), max_ms=round(peak, 2),
                at_s=round(at, 3), over50=sum(dt > 50 for dt in ms),
                over100=sum(dt > 100 for dt in ms))

