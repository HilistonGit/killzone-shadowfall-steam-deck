"""Read actual rendered world-camera pose and align it using bounded controller pulses."""
import json
import math
import re
import time


def flight_origins_us(log):
    """Old follow runs logged observation time despite using the requested origin."""
    stamps = [int(x) for x in re.findall(r'^BenchFlight capture origin ts_us=(\d+)$', log, re.M)]
    delays = re.findall(r'^BenchFlight marker observed after (\d+\.\d+) s$', log, re.M)
    if delays:
        if len(delays) != 1 or len(stamps) != 1:
            raise ValueError('Ambiguous follow clock')
        stamps[0] -= round(float(delays[0])*1e6)
    return stamps


def validate_capture_flight(route, seconds):
    if not route:
        return
    for leg in route.split(';'):
        fields = leg.split(',')
        start, duration = map(float, fields[:2])
        end = start + duration
        if not math.isfinite(end) or end > seconds:
            raise ValueError(f'Camera flight leg ends at {end:g}s in a {seconds:g}s capture')


def pose(dest, process):
    path = dest / 'camera.json'
    path.unlink(missing_ok=True)
    (dest / 'camera.json.request').touch()
    deadline = time.monotonic() + 5
    while not path.exists():
        if process.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError('Camera pose unavailable; refusing unverified viewpoint')
        time.sleep(.02)
    value = json.loads(path.read_text())['inverse_view']
    if len(value) != 12 or not all(math.isfinite(x) for x in value):
        raise ValueError('Invalid camera matrix')
    return value


def vector(m, column):
    return [m[column + 4*r] for r in range(3)]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def yaw_error(current, target):
    forward = vector(target, 2)
    return math.degrees(math.atan2(dot(forward, vector(current, 0)), dot(forward, vector(current, 2))))


def align(dest, process, target, pulse):
    initial = pose(dest, process)
    if math.dist(vector(initial, 3), vector(target, 3)) > .25:
        raise RuntimeError('Checkpoint position differs from camera anchor')
    pulse('rx=200', .2)
    time.sleep(.3)
    current = pose(dest, process)
    rate = -yaw_error(current, initial) / .2
    if abs(rate) < 1:
        raise RuntimeError('Camera calibration produced no measurable rotation')
    history = []
    fine_offset = 8
    rates = {72: rate}
    for _ in range(100):
        error = yaw_error(current, target)
        history.append({'error_deg': error, 'inverse_view': current})
        (dest / 'camera-alignment.json').write_text(json.dumps(history))
        if abs(error) <= .25:
            # Pitch must match too; yaw-only alignment cannot repair a different save/pitch.
            cosine = dot(vector(current, 2), vector(target, 2))
            if cosine < math.cos(math.radians(.5)):
                raise RuntimeError('Camera pitch differs from anchor')
            return current
        offset = fine_offset if abs(error) < 5 else 72
        effective_rate = rates.get(offset, rate * (offset / 72)**2)
        duration = min(.4, max(.02, abs(error/effective_rate)*.7))
        pulse('rx=' + str(128 + (offset if error/rate > 0 else -offset)), duration)
        time.sleep(.25)
        updated = pose(dest, process)
        movement = abs(yaw_error(current, updated))
        if movement > .005:
            rates[offset] = math.copysign(movement / duration, rate)
        elif offset < 32:
            fine_offset += 8
        current = updated
    raise RuntimeError('Camera failed to converge to anchor')


def search(dest, process, options, pulse, draws):
    observations = []
    for _ in range(int(options.get('steps', 24))):
        current = pose(dest, process)
        count = draws()
        observations.append({'draws': count, 'inverse_view': current})
        (dest / 'camera-search.json').write_text(json.dumps(observations))
        if count >= options.get('min_draws', 1700):
            (dest / 'camera-anchor.json').write_text(json.dumps({'inverse_view': current, 'draws': count}, indent=2))
            return current
        pulse('rx=200', float(options.get('pulse_s', 1.5)))
        time.sleep(6)
    raise RuntimeError('No heavy viewpoint found in bounded camera search')


def validate_flight(log, route, requirements=None):
    """Reject a missing/aborted scripted flight; return actual sampled poses."""
    import re
    if 'BenchFlight finished' not in log or 'BenchFlight aborted' in log or 'BenchFlight rejected' in log:
        raise RuntimeError('Scripted camera flight did not complete; refusing stationary/partial result')
    poses=[]
    for match in re.finditer(r'BenchFlight pose elapsed=([\d.]+) xyz=([^ ]+) heading=([-\d.]+)(?: pitch=([-\d.]+))?', log):
        poses.append(dict(elapsed_since_hook_s=float(match[1]), xyz=list(map(float,match[2].split(','))), heading=float(match[3]),pitch=float(match[4]) if match[4] else None))
    if len(poses)<3 or any(len(p['xyz'])!=3 or not all(math.isfinite(v) for v in p['xyz']) for p in poses):
        raise RuntimeError('Missing/invalid flight coordinates')
    distance=max(math.dist(poses[0]['xyz'],p['xyz']) for p in poses)
    legs=[list(map(float,leg.split(','))) for leg in route.split(';')]
    if any(leg[6]>0 and any(leg[i] for i in (2,3,4)) for leg in legs) and distance<.1:
        raise RuntimeError('Flight translation requested but camera did not move')
    path_length=sum(math.dist(a['xyz'],b['xyz']) for a,b in zip(poses,poses[1:]))
    bounds={axis:[min(p['xyz'][i] for p in poses),max(p['xyz'][i] for p in poses)] for i,axis in enumerate('xyz')}
    requirements=requirements or {}
    if distance<requirements.get('min_displacement',0) or path_length<requirements.get('min_path_length',0):
        raise RuntimeError('Flight coverage below scenario requirement; refusing ineffective flyover')
    heading_span=max(p['heading'] for p in poses)-min(p['heading'] for p in poses)
    pitches=[p['pitch'] for p in poses if p['pitch'] is not None]
    pitch_span=max(pitches)-min(pitches) if pitches else 0
    if heading_span<requirements.get('min_heading_span',0) or pitch_span<requirements.get('min_pitch_span',0):
        raise RuntimeError('Requested look-around was not observed')
    return dict(completed=True, heading_span=heading_span, pitch_span=pitch_span, max_displacement=distance, path_length=path_length, bounds=bounds,
                poses=poses, player_teleported=False,
                clock=('seconds since controller replay start' if 'BenchFlight marker ' in log else
                       'seconds since capture marker observed' if 'BenchFlight capture origin' in log else 'monotonic seconds since native hook installation, not capture start'))
