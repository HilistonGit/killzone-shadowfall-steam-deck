"""Split recorder task-clock samples by consecutive present timestamps."""
from collections import Counter
import json
from pathlib import Path
import re


def summarize(log, maps, script, origin, start, end):
    mappings = []
    for line in maps.splitlines():
        parts = line.split(None, 5)
        if len(parts) == 6 and 'x' in parts[1] and parts[5].endswith('/libgow3gpu.so'):
            lo, hi = (int(x, 16) for x in parts[0].split('-'))
            mappings.append((lo, hi, int(parts[2], 16), parts[5]))
    if len(mappings) != 1:
        raise ValueError('Need one executable graphics library mapping')
    lo, hi, offset, library = mappings[0]
    timestamps = [int(x)/1e6-origin for x in re.findall(r'^LatencyFrame ts_us=(\d+)', log, re.M)]
    if any(b <= a for a, b in zip(timestamps, timestamps[1:])):
        raise ValueError('Unordered frame timestamps')
    samples = []
    tids = set()
    for line in script.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        m = re.fullmatch(r'\s*gow3:DrawRec\s+(\d+)\s+([\d.]+):\s+([\da-fA-F]+)\s+(.+) \((.+)\)\s*', line)
        if not m:
            raise ValueError('Unexpected recorder sample: ' + line[:75])
        tid, stamp, ip, symbol, path = m.groups()
        tids.add(tid)
        pc = int(ip, 16)
        local = lo <= pc < hi
        if local != (path == library):
            raise ValueError('Sample does not match process map')
        samples.append((float(stamp)-origin, Path(path).name, symbol,
                        hex(pc-lo+offset) if local else None))
    if len(tids) != 1 or not samples:
        raise ValueError('Missing or ambiguous recorder thread')
    samples.sort()
    begin = max(start, samples[0][0])
    stop = min(end, samples[-1][0])
    out = {}
    i = 0
    for a, b in zip(timestamps, timestamps[1:]):
        if a < begin or b > stop:
            continue
        label = 'slow' if b-a > .050 else 'normal' if b-a <= .036 else 'middle'
        r = out.setdefault(label, dict(frames=0, samples=0, libraries=Counter(),
                                       symbols=Counter(), recorder_loop_offsets=Counter()))
        r['frames'] += 1
        while i < len(samples) and samples[i][0] < b:
            t, lib, symbol, address = samples[i]
            i += 1
            if t < a:
                continue
            r['samples'] += 1
            r['libraries'][lib] += 1
            r['symbols'][symbol] += 1
            # Run includes packet dispatch as well as spinning. Inspect the
            # matching build's disassembly before interpreting any loop address.
            if address and symbol.startswith('Vulkan::DrawPipe::Run('):
                r['recorder_loop_offsets'][address] += 1
    if not out:
        raise ValueError('No fully sampled frames')
    return out


if __name__ == '__main__':
    import sys
    d = Path(sys.argv[1])
    origin = json.loads((d/'manifest.json').read_text())['telemetry_origin_monotonic_s']
    report = summarize(*[(d/p).read_text(errors='replace') for p in
                         ('capture-game.log', 'process-maps.txt', 'perf-ip.txt')],
                       origin, float(sys.argv[2]), float(sys.argv[3]))
    print(json.dumps(report, indent=2))
