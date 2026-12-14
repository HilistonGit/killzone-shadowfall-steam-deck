"""Match a campaign MangoHud peak to a short Tracy capture."""
import argparse
import csv
import heapq
import json
import os
from pathlib import Path
import statistics
import subprocess

from deck_slow_frames import host


def gpu_overlap(path, begin, end):
    if not path.is_file():
        return None
    spans = []
    with path.open() as stream:
        for row in csv.DictReader(stream):
            start = int(row['Time from start of program'])
            duration = int(row['GPU execution time'])
            if duration > 0 and start < end and start + duration > begin:
                spans.append((max(start, begin), min(start + duration, end), row['name']))
    # GPU batches and their child zones can overlap. Count their union only once.
    covered_ns = 0
    covered_until = begin
    for start, stop, _ in sorted(spans):
        covered_ns += max(0, stop - max(start, covered_until))
        covered_until = max(covered_until, stop)
    longest = heapq.nlargest(8, spans, key=lambda span: span[1] - span[0])
    return dict(zone_coverage_ms=covered_ns / 1e6, overlapping_zones=len(spans),
                top_zones=[dict(zone=name, start_ms=(start - begin) / 1e6,
                                overlap_ms=(stop - start) / 1e6)
                           for start, stop, name in longest])

def review(folder, base, window=None):
    trace = (folder / 'trace.tracy').relative_to(base).as_posix()
    with (folder / 'frames.csv').open() as stream:
        for header in stream:
            if header.startswith('fps,frametime,'):
                break
        else:
            raise ValueError('Missing MangoHud frame CSV header')
        hud = [(int(row['elapsed']) / 1e9, float(row['frametime']))
               for row in csv.DictReader(stream, fieldnames=header.strip().split(','))]
    if window is None:
        report = json.loads((folder.parent / 'campaign-priorities.json').read_text())
        rows = report['candidates'] + report.get('non_gameplay_routes', [])
        peak = next(row for row in rows if row['run'] == folder.name)
        elapsed = peak['peak_capture_elapsed_s']
        index = min(range(len(hud)), key=lambda i: abs(hud[i][0] - elapsed))
        if abs(hud[index][0] - elapsed) > .002 or abs(hud[index][1] - peak['peak_ms']) > .002:
            raise ValueError('Peak does not match its source CSV')
    else:
        start_s, end_s = window
        eligible = [i for i, (elapsed, _) in enumerate(hud) if start_s <= elapsed < end_s]
        if not eligible:
            raise ValueError('No MangoHud frames in the requested capture window')
        index = max(eligible, key=lambda i: hud[i][1])

    capture = host(base, ['env', 'KZSF_TRACY_FRAMES=1',
                         'environment/profilers/tracy/tracy-frame-export', trace],
                   capture_output=True, text=True)
    spans = [(int(row['begin_ns']), int(row['end_ns']))
             for row in csv.DictReader(capture.stdout.splitlines())][3:-1]
    if len(spans) < 30 or len(spans) > len(hud):
        raise ValueError('Insufficient overlapping samples')
    intervals = [(end - begin) / 1e6 for begin, end in spans]
    anchors = [i for i, frame_ms in enumerate(intervals) if frame_ms >= 45]
    scores = []
    for shift in range(len(hud) - len(spans) + 1):
        residuals = [abs(ms - hud[shift + i][1]) for i, ms in enumerate(intervals)]
        scores.append((statistics.median(residuals), shift,
                       sum(error < 2 for error in residuals) / len(residuals),
                       max((residuals[i] for i in anchors), default=float('inf'))))
    scores.sort()
    error, shift, fraction, anchor_error = scores[0]
    if len(scores) < 2:
        raise ValueError('Insufficient candidate Tracy/MangoHud alignments')
    # Even pacing can make the median plausible far from the actual window.
    anchors_unique = (len(anchors) >= 3 and anchor_error <= 2 and
                      all(other[3] > 5 for other in scores[1:]))
    next_error = scores[1][0]
    neighborhood = None
    if error > .75 or fraction < .9 or (next_error < max(1.0, error * 3) and not anchors_unique):
        # A recording can lose frame boundaries elsewhere while retaining a clearly
        # identifiable long interval and its preceding and following presents.
        radius = 10
        candidates = []
        if hud[index][1] >= 60 and radius <= index < len(hud) - radius:
            for center in range(radius, len(intervals) - radius):
                if abs(intervals[center] - hud[index][1]) >= 2:
                    continue
                residuals = [abs(intervals[center + k] - hud[index + k][1])
                             for k in range(-radius, radius + 1)]
                if max(residuals) < 2 and statistics.median(residuals) < .5:
                    candidates.append((center, statistics.median(residuals)))
        if len(candidates) != 1:
            raise ValueError('Ambiguous Tracy/MangoHud alignment')
        center, error = candidates[0]
        shift, fraction = index - center, 1.0
        neighborhood = range(index - radius, index + radius + 1)
        anchors_unique = True
    if not 0 <= index - shift < len(spans):
        raise ValueError('Peak is outside the matched Tracy window')
    begin, end = spans[index - shift]
    tracked = {}
    matched_window = []
    if window is not None:
        matched_window = [spans[i - shift] for i in eligible
                          if (neighborhood is None or i in neighborhood)
                          and 0 <= i - shift < len(spans)
                          and abs(intervals[i - shift] - hud[i][1]) < 2]
        tracked = {name: [] for name in
                   ('sceGnmSubmitDone', 'WaitGpuIdle', 'BufferReadbackRequest',
                    'DrainDrawPipe', 'DumpConstRamDrain', 'SubmitDoneWaitCurrent',
                    'GpuIdleDrainDrawPipe', 'GpuIdleWaitDeferredSignals',
                    'DetileDeviceStaging', 'StagingRingAllocate', 'StagingDedicatedAllocate')}
    prefix = ['wsl', '-d', 'KZSF-Build', '--exec'] if os.name == 'nt' else []
    command = prefix + ['environment/profilers/tracy/tracy-csvexport', '-u', trace]
    with subprocess.Popen(command, cwd=base, stdout=subprocess.PIPE, text=True) as process:
        def overlaps():
            for row in csv.DictReader(process.stdout):
                # Tracy emits the read/write annotation on a separate unquoted line.
                if row['name'] in ('read', 'write') and all(
                        value is None for key, value in row.items() if key != 'name'):
                    continue
                start = int(row['ns_since_start'])
                stop = start + int(row['exec_time_ns'])
                samples = tracked.get(row['name'])
                if samples is not None:
                    samples.append((start, stop))
                overlap = min(stop, end) - max(start, begin)
                if overlap >= 1_000_000:
                    yield dict(zone=row['name'], thread=row['thread'],
                               start_ms=(start - begin) / 1e6, overlap_ms=overlap / 1e6)
        zones = heapq.nlargest(30, overlaps(), key=lambda row: row['overlap_ms'])
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, command)
    result = dict(mangohud_ms=hud[index][1], capture_elapsed_s=hud[index][0],
                tracy_ms=(end - begin) / 1e6, tracy_frame_begin_ns=begin,
                alignment_scope='full_trace' if neighborhood is None else 'peak_neighborhood',
                alignment_median_error_ms=error, median_error_next_alignment_ms=next_error,
                matched_fraction_within_2_ms=fraction, anchor_count=len(anchors),
                anchors_unique=anchors_unique, top_zones=zones,
                gpu=gpu_overlap(folder / 'tracy-gpu.csv', begin, end))
    if matched_window:
        counts = {}
        for name, intervals_ns in tracked.items():
            ordered = sorted(intervals_ns)
            totals = []
            for left, right in matched_window:
                covered = 0
                last = left
                for start, stop in ordered:
                    if start >= right:
                        break
                    if stop <= last:
                        continue
                    covered += min(stop, right) - max(start, last)
                    last = min(stop, right)
                totals.append(covered / 1e6)
            if not ordered:
                counts[name] = dict(observed_in_trace=False)
                continue
            peak_overlap = next((ms for span, ms in zip(matched_window, totals)
                                 if span == (begin, end)), None)
            counts[name] = dict(observed_in_trace=True, peak_frame_overlap_ms=peak_overlap,
                                max_overlap_ms=max(totals), median_ms=statistics.median(totals),
                                frames_at_least_1ms=sum(ms >= 1 for ms in totals))
        result['window_cpu'] = dict(matched_frames=len(matched_window),
                                    requested_frames=len(eligible), zones=counts)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--window', nargs=2, type=float, metavar=('START_S', 'END_S'),
                        help='find the longest frame in this MangoHud capture-time interval')
    args = parser.parse_args()
    if args.window and not 0 <= args.window[0] < args.window[1] < float('inf'):
        parser.error('--window requires 0 <= START_S < END_S')
    root = Path(__file__).resolve().parents[2]
    folder = args.run.resolve()
    data = review(folder, root, args.window)
    if args.window:
        data['capture_window_s'] = args.window
        filename = f'window-{args.window[0]:g}-{args.window[1]:g}-peak-tracy-review.json'
    else:
        filename = 'active-peak-tracy-review.json'
    (folder / filename).write_text(json.dumps(data, indent=2) + '\n')
    print(json.dumps({**data, 'top_zones': data['top_zones'][:8]}))
