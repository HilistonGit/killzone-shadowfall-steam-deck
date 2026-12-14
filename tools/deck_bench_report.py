#!/usr/bin/env python3
"""Validate and compare Deck captures. Profiling runs are never performance baselines."""
import argparse
import json
from pathlib import Path
import re
import statistics
from benchmark import digest, frames, read, summarize, write


def native_summary(log):
    lines = [s for s in log.splitlines() if s.startswith('Frame stats:')][1:]
    patterns = {
        'guest_fps': r'Frame stats: ([\d.]+) FPS',
        'cpu_gpu_thread_us_per_draw': r'GPU thread ([\d.]+) us/draw',
        'draws_per_frame': r'us/draw, ([\d.]+) draws/frame',
        'host_copy_wait_pct': r'host copies ([\d.]+)%',
        'gpu_tick_wait_pct': r'GPU ticks ([\d.]+)%',
        'recorder_wait_pct': r'blocked: recorder ([\d.]+)%',
        'shader_compile_ms_per_window': r'compiles, ([\d.]+) ms',
    }
    result = {}
    for name, pattern in patterns.items():
        values = [float(m[1]) for line in lines if (m := re.search(pattern, line))]
        if values:
            result[name] = {'median': statistics.median(values), 'min': min(values), 'max': max(values)}
    result['note'] = 'First partial 5-second window discarded. CPU GPU-thread time is NOT GPU execution time.'
    gpu = {}
    blocks = log.split('GPU profile:')
    gpu_log = 'GPU profile:'.join(blocks[2:]) if len(blocks) > 1 else log
    for ms, count, label in re.findall(r'^\s+([\d.]+) ms/frame\s+([\d.]+)/frame\s+(.+)$', gpu_log, re.M):
        gpu.setdefault(label, []).append(float(ms))
    result['gpu_profile_labels'] = sorted(
        [{'label': k, 'median_ms': statistics.median(v), 'windows': len(v)} for k, v in gpu.items()],
        key=lambda r: -r['median_ms'])
    return result


def load_run(path):
    path = Path(path)
    m = read(path / 'manifest.json')
    if m.get('power_state_stable') is False:
        raise ValueError(f'{path.name}: power source or power limit changed during capture')
    if m['status'] != 'captured' or m.get('scene_verified') is not True:
        raise ValueError(f'{path.name}: capture failed or screenshots not verified')
    if digest(path / 'frames.csv') != m['frames_sha256']:
        raise ValueError(f'{path.name}: raw frames changed')
    return {'name': path.name, 'manifest': m, 'metrics': summarize(frames(path / 'frames.csv')),
            'telemetry': read(path / 'telemetry-summary.json'),
            'native': native_summary((path / 'capture-game.log').read_text(errors='replace'))}


def compare(a, b, diagnostic=False):
    if not a or not b:
        raise ValueError('Two nonempty groups required')
    all_runs = a+b
    if len({r['name'] for r in all_runs}) != len(all_runs):
        raise ValueError('Duplicate run names are not independent repetitions')
    for r in all_runs:
        if r['manifest'].get('interactive'):
            raise ValueError('Exploratory player sessions are not repeatable A/B baselines')
        if r['manifest']['profile'] != 'none':
            raise ValueError('Profiler captures cannot be used as performance baselines')
    survival = {r['manifest'].get('overrides', {}).get('GOW3_BENCH_SURVIVAL', '0') for r in all_runs}
    if len(survival) != 1:
        raise ValueError('Cannot compare benchmark survival to normal gameplay')
    # Different builds are allowed, but the same scenario, environment and instrumentation are required.
    for key in ('snapshot_sha256', 'duration_s', 'warmup_s', 'route', 'os_release', 'frame_generation',
                'power_state', 'gpu_clock_policy', 'capture_tool_sha256', 'profiler_helper_sha256', 'cache_state', 'temperature_limit_c'):
        if any(r['manifest'].get(key) != all_runs[0]['manifest'].get(key) for r in all_runs):
            raise ValueError(f'Incompatible condition: {key}')
    for group in (a, b):
        for key in ('build_sha256', 'resolution', 'settings_sha256', 'overrides'):
            if any(r['manifest'][key] != group[0]['manifest'][key] for r in group):
                raise ValueError(f'Mixed {key} within one group')
    changes = [key for key in ('resolution', 'settings_sha256', 'overrides')
               if a[0]['manifest'][key] != b[0]['manifest'][key]]
    if changes and not diagnostic:
        raise ValueError('Settings changed: use --diagnostic for a configuration experiment')
    kind = 'same-settings A/B' if a[0]['manifest']['build_sha256'] != b[0]['manifest']['build_sha256'] else 'same-build repeatability'
    output = {'kind': 'configuration diagnostic' if changes else kind,
              'changed_conditions': changes, 'groups': [[r['name'] for r in g] for g in (a, b)],
              'preliminary': min(len(a), len(b)) < 3, 'metrics': {}}
    for key in a[0]['metrics']:
        av, bv = [[r['metrics'][key] for r in g] for g in (a, b)]
        am, bm = statistics.median(av), statistics.median(bv)
        output['metrics'][key] = {'a_median': am, 'b_median': bm,
            'delta_pct': 100*(bm/am-1) if am else None,
            'a_range': [min(av), max(av)], 'b_range': [min(bv), max(bv)]}
    output['interpretation'] = 'Descriptive medians/ranges, not statistical significance or full-game validation.'
    output['gameplay_mode'] = 'survival diagnostic; damage handling altered' if survival == {'1'} else 'normal'
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    s = sub.add_parser('verify-scene')
    s.add_argument('runs', nargs='+')
    s.add_argument('--note', required=True, help='Record what before/after screenshots establish')
    s = sub.add_parser('summarize')
    s.add_argument('run')
    s.add_argument('--out', required=True)
    s = sub.add_parser('compare')
    s.add_argument('--a', nargs='+', required=True)
    s.add_argument('--b', nargs='+', required=True)
    s.add_argument('--diagnostic', action='store_true')
    s.add_argument('--out', required=True)
    args = p.parse_args()
    if args.action == 'verify-scene':
        for folder in args.runs:
            folder = Path(folder)
            m = read(folder / 'manifest.json')
            if m['status'] != 'captured' or not all((folder / f).is_file() for f in ('before.png', 'after.png')):
                raise ValueError('Cannot verify failed run or missing screenshots')
            m.update(scene_verified=True, scene_verification=args.note)
            write(folder / 'manifest.json', m)
    elif args.action == 'summarize':
        write(args.out, load_run(args.run))
    else:
        report = compare([load_run(r) for r in args.a], [load_run(r) for r in args.b], args.diagnostic)
        from deck_retention import pin
        for folder in args.a + args.b:
            pin(Path(folder), Path(args.out).resolve())
        write(args.out, report)
        for metric in ('average_fps', 'low_1pct_fps', 'p95_ms', 'p99_ms'):
            v = report['metrics'][metric]
            print(f'{metric}: {v["a_median"]:.2f} -> {v["b_median"]:.2f}')
        print(report['kind'], '(preliminary)' if report['preliminary'] else '')


if __name__ == '__main__':
    main()
