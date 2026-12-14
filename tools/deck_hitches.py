"""Locate slow intervals in player captures; timestamps use MangoHud's logging clock."""
import csv
import math
from pathlib import Path


def analyze(path, telemetry=(), target_fps=30):
    if not math.isfinite(target_fps) or target_fps <= 0:
        raise ValueError("target_fps must be positive and finite")
    header = None
    samples = []
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        for row in csv.reader(f):
            if header is None:
                if 'elapsed' in row and 'frametime' in row:
                    header = row
                continue
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError('Malformed frame row')
            item = dict(zip(header, row))
            end, ms = float(item['elapsed']) / 1e9, float(item['frametime'])
            if not math.isfinite(end + ms) or ms <= 0 or end < 0:
                raise ValueError('Invalid frame values')
            if samples and end <= samples[-1][0]:
                raise ValueError('Nonmonotonic frame timestamps')
            samples.append((end, ms))
    if len(samples) < 2:
        raise ValueError('Missing per-frame capture')
    bins = {}
    for end, ms in samples:
        bins.setdefault(int(end), []).append(ms)
    # Partial first/last seconds are excluded from sustained-FPS classification.
    windows = []
    for second in range(int(samples[0][0]) + 1, int(samples[-1][0])):
        times = bins.get(second, [])
        windows.append({'start_s': second, 'fps': len(times),
                        'max_ms': max(times) if times else None,
                        'over_50ms': sum(t > 50 for t in times)})
    episodes = []
    for window in windows:
        if window['fps'] >= target_fps:
            continue
        if episodes and episodes[-1]['end_s'] == window['start_s']:
            episodes[-1]['end_s'] += 1
            episodes[-1]['min_fps_1s'] = min(episodes[-1]['min_fps_1s'], window['fps'])
        else:
            episodes.append({'start_s': window['start_s'], 'end_s': window['start_s'] + 1,
                             'min_fps_1s': window['fps']})
    for episode in episodes:
        episode['duration_s'] = episode['end_s'] - episode['start_s']
        episode['sustained'] = episode['duration_s'] >= 2
    # Empty full seconds are included above; long frames identify exact stall gaps.
    stalls = [{'start_s': max(0, end - ms / 1000), 'end_s': end, 'frame_ms': ms}
              for end, ms in samples if ms >= 100]
    for episode in episodes + stalls:
        episode['context_start_s'] = max(0, episode['start_s'] - 5)
        episode['context_end_s'] = min(samples[-1][0], episode['end_s'] + 5)
        episode['telemetry_indices'] = [i for i, r in enumerate(telemetry)
            if episode['context_start_s'] <= r['elapsed_s'] <= episode['context_end_s']]
    return {'clock': 'Seconds since MangoHud logging start; telemetry starts just before logging.',
            'interpretation': 'Exploratory events include menus/loading; these are candidates, not diagnosed causes.',
            'slow_threshold_fps': target_fps, 'slow_threshold_comparison': '<',
            'frame_budget_ms': 1000 / target_fps, 'stall_threshold_ms': 100,
            'frames_over_budget': sum(ms > 1000 / target_fps for _, ms in samples),
            'frames_over_40ms': sum(ms > 40 for _, ms in samples),
            'slow_episodes': episodes, 'stalls': stalls, 'windows_1s': windows,
            'frames_over_50ms': sum(ms > 50 for _, ms in samples)}
