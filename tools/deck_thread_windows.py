"""Compare CPU thread work in explicit capture windows; no game launch."""
import argparse
import json
import statistics
from pathlib import Path
from deck_pacing_report import read_frames
from benchmark import summarize

def analyze(run, windows):
    manifest = json.loads((run / 'manifest.json').read_text())
    hz = manifest['hz']
    if hz <= 0:
        raise ValueError('Invalid clock tick rate')
    telemetry = run / 'telemetry.json'
    if telemetry.is_file() and 'logging_request_monotonic_s' in manifest:
        origin = manifest['logging_request_monotonic_s']
        samples = [dict(sample, elapsed_s=sample['monotonic_ns'] / 1e9 - origin)
                   for sample in json.loads(telemetry.read_text())]
        clock = 'capture monotonic'
    else:
        samples = [json.loads(line) for line in (run / 'telemetry.jsonl').read_text().splitlines()]
        clock = 'legacy telemetry elapsed'
    frames = read_frames(run / 'frames.csv')
    result = []
    for lo, hi in windows:
        rows = [r for r in samples if lo <= r['elapsed_s'] <= hi]
        if len(rows) < 2:
            raise ValueError('Window needs at least two telemetry samples')
        a, z = rows[0], rows[-1]
        elapsed = z['elapsed_s'] - a['elapsed_s']
        if elapsed <= 0:
            raise ValueError('Non-increasing telemetry timestamps')
        old = {t['tid']: t for t in a['threads']}
        threads = []
        for t in z['threads']:
            o = old.get(t['tid'])
            if o is None or o['name'] != t['name']:
                continue
            delta = {k: t[k] - o[k] for k in ('user_ticks', 'system_ticks')}
            if min(delta.values()) < 0:
                raise ValueError('Thread counters decreased')
            threads.append(dict(tid=t['tid'], name=t['name'],
                user_core_pct=100 * delta['user_ticks'] / hz / elapsed,
                system_core_pct=100 * delta['system_ticks'] / hz / elapsed))
        threads.sort(key=lambda t: t['user_core_pct'] + t['system_core_pct'], reverse=True)
        result.append(dict(requested_s=[lo, hi], sampled_s=[a['elapsed_s'], z['elapsed_s']],
            frames=summarize([ms for t, ms in frames if lo <= t < hi]),
            medians={k: statistics.median(r[k] for r in rows if r.get(k) is not None)
                     for k in ('gpu_clock_mhz', 'gpu_busy_pct', 'apu_power_w', 'VmRSS_mib', 'VmSwap_mib')
                     if any(r.get(k) is not None for r in rows)}, threads=threads))
    return dict(run=run.name, hz=hz, sample_clock=clock, windows=result,
        limits='CPU execution only, not wall time or waits. Threads absent at either boundary excluded. Windows are not a controlled A/B. Legacy telemetry elapsed may differ from the frame capture origin. No causal conclusion from utilization alone.')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('run', type=Path)
    ap.add_argument('--window', action='append', required=True, help='start:end seconds')
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    windows = [tuple(map(float, w.split(':'))) for w in args.window]
    if any(len(w) != 2 or w[0] < 0 or w[1] <= w[0] for w in windows):
        ap.error('Windows require 0 <= start < end')
    args.output.write_text(json.dumps(analyze(args.run, windows), indent=2) + '\n')
