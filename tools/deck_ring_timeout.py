"""Correlate same-boot AMDGPU ring timeout messages and monotonic native frames."""
from bisect import bisect_left
import json
from pathlib import Path
import re
import sys


def match(log, journal):
    frames = [int(x) for x in re.findall(r'^LatencyFrame ts_us=(\d+)\b',log,re.M)]
    if len(frames)<2 or any(a >= b for a,b in zip(frames,frames[1:])):
        raise ValueError('Missing or unordered native frames')
    events = []
    for line in journal.splitlines():
        m = re.search(r'^\[\s*(\d+)\.(\d{6})\].*\bamdgpu: ring (\S+) timeout\b(.*)',line)
        if not m:
            continue
        stamp = int(m[1])*1000000+int(m[2])
        i = bisect_left(frames,stamp)
        if 0 < i < len(frames):
            a,b = frames[i-1:i+1]
            events.append(dict(ring=m[3], timeout_us=stamp, soft_recovered='soft recovered' in m[4],
                               preceding_frame_us=a, following_frame_us=b,
                               gap_ms=(b-a)/1000, until_next_frame_ms=(b-stamp)/1000))
    return events


def section_evidence(expected, lines):
    histories = {}
    for tag in ('BenchSection:', 'SectionProfile:'):
        history = []
        for line in lines:
            if not line.startswith(tag):
                continue
            name = re.search(r'\bname=(\S*)',line)
            if not name:
                raise ValueError('Malformed section event')
            if name[1] or history:
                history.append(name[1])
        histories[tag] = sorted(set(history))
    engine, profile = histories.values()
    actual = engine[0] if engine == profile and len(engine) == 1 and engine[0] else None
    return dict(expected=expected, observed=actual, verified=bool(actual and actual == expected),
                histories=histories)


def report(root):
    m = json.loads((root/'manifest.json').read_bytes())
    source = root/'section-events.json'
    if source.is_file():
        lines = [x['event'] for x in json.loads(source.read_bytes()) if x.get('source') == 'errors.log']
    else:
        lines = (root/'capture-errors.log').read_text(errors='replace').splitlines()
    section = section_evidence(m['route'].get('expected_observed_section'), lines)
    log = (root/'capture-game.log').read_text(errors='replace')
    journal = (root/'amdgpu-ring.log').read_text(errors='replace')
    return dict(status=m['status'], section=section, timeouts=match(log,journal))


if __name__ == '__main__':
    print(json.dumps(report(Path(sys.argv[1])),indent=2))
