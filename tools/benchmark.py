#!/usr/bin/env python3
"""Local MangoHud benchmark preparation, import and guarded A/B comparison (stdlib only)."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def validate(s):
    for key in ('scenario', 'route', 'save_id', 'game_sha256', 'device', 'os_version',
                'settings_id', 'cache_state', 'power_profile', 'display_mode'):
        if not isinstance(s.get(key), str) or not s[key].strip() or s[key].startswith('TODO'):
            raise ValueError(f'Fill scenario field: {key}')
    if s.get('frame_generation') is not False:
        raise ValueError('Baseline requires frame_generation=false (verify in game settings)')
    if s.get('cache_state') not in ('cold', 'warm'):
        raise ValueError('cache_state must be cold or warm')
    if not isinstance(s.get('duration_s'), (int, float)) or not math.isfinite(s['duration_s']) or s['duration_s'] < 10:
        raise ValueError('duration_s must be finite and >=10')


def frames(path):
    """MangoHud raw CSV, optional version/system preamble. Never parse summary CSV."""
    values = []
    header = None
    previous = None
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        for row in csv.reader(f):
            if not row:
                continue
            if header is None:
                if 'frametime' in row and 'elapsed' in row:
                    header = row
                continue
            if len(row) != len(header):
                raise ValueError('Truncated or malformed CSV row')
            item = dict(zip(header, row))
            ms, ns = float(item['frametime']), float(item['elapsed'])
            if not math.isfinite(ms) or ms <= 0 or not math.isfinite(ns) or ns < 0:
                raise ValueError('Invalid frametime/elapsed value')
            if previous is not None and ns <= previous:
                raise ValueError('Non-monotonic timestamps: mixed sessions?')
            values.append(ms)
            previous = ns
    if len(values) < 2:
        raise ValueError('No raw frame log (summary CSV is not supported)')
    return values


def summarize(values):
    ordered = sorted(values)
    percentile = lambda q: ordered[max(0, math.ceil(q * len(ordered)) - 1)]
    slow = ordered[-max(1, math.ceil(len(ordered) * .01)):]
    result = dict(frames=len(values), duration_s=sum(values) / 1000,
                  average_fps=1000 / statistics.mean(values),
                  low_1pct_fps=1000 / statistics.mean(slow),
                  p50_ms=percentile(.50), p95_ms=percentile(.95), p99_ms=percentile(.99),
                  max_ms=max(values), frametime_stddev_ms=statistics.pstdev(values))
    # Exact 30 FPS budget. Also keep 35/40/50 ms bands: a tiny rounding or
    # scheduling deviation above 33.333 ms is not by itself a perceptible hitch.
    budget_count = sum(v > 1000 / 30 for v in values)
    result['over_30fps_budget_count'] = budget_count
    result['over_30fps_budget_pct'] = 100 * budget_count / len(values)
    for threshold in (20, 33, 35, 40, 50):
        count = sum(v > threshold for v in values)
        result[f'over_{threshold}ms_count'] = count
        result[f'over_{threshold}ms_pct'] = 100 * count / len(values)
    return result


def prepare(args):
    scenario = read(args.scenario)
    validate(scenario)
    artifact = Path(args.build).resolve(strict=True)
    dest = Path(args.out).resolve()
    dest.mkdir(parents=True, exist_ok=False)
    (dest / 'raw').mkdir()
    write(dest / 'manifest.json', dict(schema=1, scenario=scenario, build=str(artifact),
          build_sha256=digest(artifact), log_interval=0, status='prepared'))
    # Manual start aligns measurement to the checkpoint, not variable loading time.
    (dest / 'MangoHud.conf').write_text(
        'fps\nframetime\ncpu_stats\ngpu_stats\ncpu_temp\ngpu_temp\nram\nvram\n'
        'log_interval=0\npermit_upload=0\ntoggle_logging=Shift_L+F2\n'
        f'log_duration={int(scenario["duration_s"])}\noutput_folder={dest / "raw"}\n', encoding='utf-8')
    print(f'Prepared {dest}; use launch on the target Linux device')


def launch(args):
    if sys.platform != 'linux':
        raise ValueError('Capture is Linux-only; prepare/import/compare work on Windows')
    dest = Path(args.run).resolve()
    m = read(dest / 'manifest.json')
    if m['status'] != 'prepared':
        raise ValueError('Create a new run directory for every capture')
    if digest(m['build']) != m['build_sha256']:
        raise ValueError('Build changed after preparation')
    # Regenerate the output path after transferring the run folder to another machine.
    config = dest / 'MangoHud.conf'
    lines = [x for x in config.read_text().splitlines() if not x.startswith('output_folder=')]
    config.write_text('\n'.join(lines) + f'\noutput_folder={dest / "raw"}\n')
    env = dict(os.environ, MANGOHUD='1', GOW3_MANGOHUD='1', MANGOHUD_CONFIGFILE=str(config))
    env.pop('MANGOHUD_CONFIG', None)
    m.update(status='launched', host=platform.platform(),
             os_release=Path('/etc/os-release').read_text(), command=[m['build'], *args.args])
    write(dest / 'manifest.json', m)
    print('Load the checkpoint; Shift+F2 starts capture. Exit the game normally afterwards.', flush=True)
    with (dest / 'session.log').open('w') as log:
        code = subprocess.call(m['command'], env=env, stdout=log, stderr=subprocess.STDOUT)
    m.update(status='exited', exit_code=code)
    write(dest / 'manifest.json', m)
    return code


def ingest(args):
    dest = Path(args.run)
    m = read(dest / 'manifest.json')
    validate(m['scenario'])
    if m.get('exit_code', 0) != 0:
        raise ValueError('Capture process failed; retain logs for diagnosis, not baseline comparison')
    if not args.confirm_scenario:
        raise ValueError('Confirm route, save, settings, cache and frame generation with --confirm-scenario')
    if m.get('log_interval') != 0:
        raise ValueError('Per-frame logging (log_interval=0) required')
    result = summarize(frames(args.csv))
    expected = m['scenario']['duration_s']
    if abs(result['duration_s'] - expected) > max(1, expected * .05):
        raise ValueError('Incomplete capture or sampled log: duration differs by >5% / 1s')
    target = dest / 'frames.csv'
    if target.exists() or (dest / 'result.json').exists():
        raise ValueError('Run already imported; create a new run to preserve evidence')
    shutil.copyfile(args.csv, target)
    write(dest / 'result.json', dict(schema=1, scenario=m['scenario'],
          build_sha256=m['build_sha256'], csv_sha256=digest(target), metrics=result))
    print(json.dumps(result, indent=2))


def compare(args):
    for path in args.baseline + args.candidate:
        path = Path(path)
        r, m = read(path / 'result.json'), read(path / 'manifest.json')
        if digest(path / 'frames.csv') != r['csv_sha256']:
            raise ValueError('Raw CSV changed after import')
        if r['build_sha256'] != m['build_sha256'] or r['scenario'] != m['scenario']:
            raise ValueError('Result and capture manifest disagree')
    groups = [[read(Path(p) / 'result.json') for p in paths] for paths in (args.baseline, args.candidate)]
    all_runs = groups[0] + groups[1]
    if any(r['scenario'] != all_runs[0]['scenario'] for r in all_runs):
        raise ValueError('Incompatible scenarios/settings/device/cache; comparison refused')
    for group in groups:
        if len({r['build_sha256'] for r in group}) != 1:
            raise ValueError('Each group must contain one build')
    paths = [Path(p).resolve() for p in args.baseline + args.candidate]
    if len(set(paths)) != len(paths):
        raise ValueError('Duplicate run: repetitions must be independent')
    report = dict(baseline_build=groups[0][0]['build_sha256'],
                  candidate_build=groups[1][0]['build_sha256'],
                  repetitions=[len(g) for g in groups],
                  verdict='descriptive only; verify repeated runs and visual correctness', metrics={})
    for key in all_runs[0]['metrics']:
        a, b = [[r['metrics'][key] for r in g] for g in groups]
        ma, mb = statistics.median(a), statistics.median(b)
        report['metrics'][key] = dict(baseline_median=ma, candidate_median=mb,
              delta=mb-ma, delta_pct=(100*(mb/ma-1) if ma else None),
              baseline_range=[min(a), max(a)], candidate_range=[min(b), max(b)])
    if args.out:
        write(args.out, report)
    for key in ('average_fps', 'low_1pct_fps', 'p95_ms', 'p99_ms', 'over_50ms_pct'):
        r = report['metrics'][key]
        print(f'{key}: {r["baseline_median"]:.3f} -> {r["candidate_median"]:.3f} (delta {r["delta"]:+.3f})')
    print(report['verdict'])
    if min(report['repetitions']) < 3:
        print('WARNING: fewer than three runs per build; preliminary comparison')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    s = sub.add_parser('prepare')
    for name in ('scenario', 'build', 'out'):
        s.add_argument('--' + name, required=True)
    s.set_defaults(func=prepare)
    s = sub.add_parser('launch')
    s.add_argument('run')
    s.add_argument('args', nargs=argparse.REMAINDER)
    s.set_defaults(func=launch)
    s = sub.add_parser('import')
    s.add_argument('run')
    s.add_argument('csv')
    s.add_argument('--confirm-scenario', action='store_true')
    s.set_defaults(func=ingest)
    s = sub.add_parser('compare')
    s.add_argument('--baseline', nargs='+', required=True)
    s.add_argument('--candidate', nargs='+', required=True)
    s.add_argument('--out')
    s.set_defaults(func=compare)
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except (ValueError, OSError, KeyError) as e:
        p.exit(2, f'benchmark: {e}\n')


if __name__ == '__main__':
    sys.exit(main())
