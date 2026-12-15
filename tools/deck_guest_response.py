"""Directional response at the guest transform, independent of presentation."""
import bisect
import math
import re


def guest_samples(log):
    samples = []
    for seq, ts, view, text in re.findall(
            r'LatencyGuestCamera seq=(\d+) ts_us=(\d+) view=(\w+) matrix=([^\r\n]+)', log):
        try:
            m = list(map(float, text.split(',')))
        except ValueError:
            continue
        if len(m) == 16 and all(map(math.isfinite, m)) and math.hypot(m[0], m[1]) > .5:
            samples.append((int(ts), int(seq), view, math.atan2(m[1], m[0])))
    return sorted(samples)


def response(samples, timestamp, rx):
    """Report movement after a read. No causal inference or display-time estimate."""
    i = bisect.bisect_left(samples, (timestamp,))
    if rx not in (0, 255) or i < 5 or i+3 > len(samples):
        return None
    window = samples[i-5:i+3]
    for a, b in zip(window, window[1:]):
        if not (a[2] == b[2] and b[1] == a[1]+1 and 0 < b[0]-a[0] <= 100000):
            return None
    base = window[4][3]
    def turn(sample):
        angle = sample[3] - base
        return math.degrees(math.atan2(math.sin(angle), math.cos(angle))) * (-1 if rx else 1)
    if max(abs(turn(s)) for s in window[:5]) > .03:
        return None
    offsets = [(s[0]-timestamp)/1000 for s in window[5:]]
    angles = [turn(s) for s in window[5:]]
    return dict(first_update_ms=offsets[0], first_turn_deg=angles[0],
                next_turn_deg=angles[1], one_degree_ms=next(
                    (offsets[j] for j in (0, 1) if min(angles[j:j+2]) >= 1), None))
