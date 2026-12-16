"""One-shot Deck-side admission for an already uploaded priority plan.

Invoke from the active benchmark session only. Exit 75 means retry later.
No daemon, crontab, service or changes to the player's Steam shortcut.
"""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


def survey_due(now, last_start, busy):
    """Coalesce missed four-hour ticks. Recheck the runner lock at dispatch."""
    return not busy and (last_start is None or now - last_start >= 4 * 3600)


def recent_failure(status, now):
    """The recovery window starts when the failed suite exits, not at its first launch."""
    return status.is_file() and not status.is_symlink() and 0 <= now - status.stat().st_mtime <= 7200


def remaining(bench, previous, name):
    """Retry initial focus loss or a verified pre-launch temperature race. Preserve completed runs."""
    plan = json.loads((bench / (previous + '.json')).read_text())
    if not json.loads((bench / (previous + '.status')).read_text())['exit_code']:
        raise ValueError('Previous series succeeded')
    for index, run in enumerate(plan['runs']):
        folder = bench / 'runs' / run['name']
        if not folder.exists() and not folder.is_symlink():
            import re
            log = (bench / (previous + '.log')).read_text(errors='replace')
            limits = re.findall(r'^ValueError: Deck not ready: ([0-9.]+) C; start requires <= ([0-9.]+) C$', log, re.M)
            if (len(limits) != 1 or not 40 <= float(limits[0][1]) == run.get('start_temp',60) <= 65
                    or not float(limits[0][1]) < float(limits[0][0]) < run['max_temp'] <= 80
                    or "deck_bench.py', '" + run['name'] + "', '--root'" not in log
                    or (index == 0 and plan.get('resumed_after_cooling'))):
                raise ValueError('Unverified pre-launch failure')
            plan['resumed_after_cooling'] = True
            plan['resumed_after_focus'] = False
            plan['runs'] = plan['runs'][index:]
            for item in plan['runs']:
                item['name'] = name + item['name'][len(previous):]
            return plan
        manifest = json.loads((folder / 'manifest.json').read_text())
        if manifest['status'] == 'captured':
            continue
        error = manifest.get('error', '')
        mismatch = error == 'Timed out waiting for expected level resource identity'
        if mismatch:
            evidence = json.loads((folder/'level-identity.json').read_bytes())
            expected = manifest['route']['expected_asset_levels']
            observed = evidence['observed']
            card = run['name'][len(previous):]
            if (not expected or expected != evidence['expected'] or not observed
                    or set(expected) & set(observed) or card in plan.get('wrong_level_retries', [])):
                raise ValueError('Missing or repeated wrong level evidence')
            plan.setdefault('wrong_level_retries', []).append(card)
        if (manifest['status'] != 'failed' or (not mismatch and not error.startswith(
                'Native game window is not foreground in Gamescope; capture invalid;'))
                or (folder / 'route-000.png').exists()):
            raise ValueError('Not a startup focus failure')
        readings = [json.loads(line)['max_sensor_c'] for line in
                    (folder / 'thermal.jsonl').read_text().splitlines() if line.strip()]
        if not readings or not all(math.isfinite(v) and 0 < v < run['max_temp'] for v in readings):
            raise ValueError('No safe temperature history')
        if not mismatch and index == 0 and plan.get('resumed_after_focus'):
            raise ValueError('Repeated focus loss on the same card')
        plan['resumed_after_focus'] = not mismatch
        plan['runs'] = plan['runs'][index:]
        for item in plan['runs']:
            item['name'] = name + item['name'][len(previous):]
        return plan
    raise ValueError('No incomplete card')


def coverage_ready(bench, survey):
    """Match only the requested survey and its focus retries, never an old success."""
    import re
    if not re.fullmatch(r'priority-[0-9]+-[0-9]+', survey):
        raise ValueError('Expected the original priority survey')
    state = bench / 'priority-last.json'
    if not state.exists():
        return False
    current = json.loads(state.read_text())['name']
    if not re.fullmatch(re.escape(survey) + r'(?:-1)*', current):
        raise ValueError('Priority survey changed')
    status = bench / (current + '.status')
    return status.exists() and json.loads(status.read_text())['exit_code'] == 0


def platform_ready(bench, survey, coverage):
    import re
    if not re.fullmatch(r'coverage-[0-9]+-[0-9]+', coverage):
        raise ValueError('Expected the original coverage series')
    if not coverage_ready(bench, survey):
        return False
    state = bench / (survey + '-coverage.json')
    if not state.exists():
        return False
    current = json.loads(state.read_text())['name']
    if not re.fullmatch(re.escape(coverage) + r'(?:-1)*', current):
        raise ValueError('Coverage series changed')
    status = bench / (current + '.status')
    return status.exists() and json.loads(status.read_text())['exit_code'] == 0


def dispatch(root, name, first_due, shortcut, after=None, coverage=None):
    import fcntl
    import re
    pattern = r'coverage-[0-9-]+' if after else r'priority-[0-9-]+'
    if coverage:
        if not after:
            raise ValueError('Missing survey')
        pattern = r'platform-[0-9-]+'
    if not re.fullmatch(pattern, name) or not shortcut.isdecimal():
        raise ValueError('Invalid priority plan or Steam shortcut')
    bench = root / 'bench'
    state = bench / ((after + '-coverage.json') if after else 'priority-last.json')
    if coverage:
        state = bench / (coverage + '-platform.json')
    request = bench / 'steam-suite-request.json'
    active = bench / 'steam-suite-active.json'
    plan = bench / (name + '.json')
    status = plan.with_suffix('.status')
    with (bench / 'runner.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 75
        if coverage and not platform_ready(bench, after, coverage):
            return 75
        if after and not coverage_ready(bench, after):
            return 75
        last = json.loads(state.read_text()) if state.exists() else {}
        now = time.time()
        retry = name == last.get('name', '') + '-1'
        if after and last and not retry:
            raise ValueError('Coverage already dispatched')
        if now < first_due or (not retry and not survey_due(now, last.get('start'), False)):
            return 75
        if active.exists() or request.exists() or subprocess.run(
                ['pgrep', '-x', 'gow3-probe'], stdout=subprocess.DEVNULL).returncode != 1:
            return 75
        if status.exists() or last.get('name') == name:
            raise ValueError('Use a new suite name')
        if shutil.disk_usage(root).free < 8 * 1024**3:
            raise RuntimeError('Less than 8 GiB available for survey')
        if retry:
            if not recent_failure(bench / (last['name'] + '.status'), now):
                raise ValueError('Retry unavailable')
            data = remaining(bench, last['name'], name)
            if not plan.exists():
                with plan.open('x') as out:
                    json.dump(data, out)
            elif json.loads(plan.read_text()) != data:
                raise ValueError('Retry plan mismatch')
        else:
            data = json.loads(plan.read_text())
        if not data['runs'] or data.get('continue_on_failure'):
            raise ValueError('Expected fail-fast plan')
        for run in data['runs']:
            if not (run['name'].startswith(name + '-') and run['max_temp'] <= 80
                    and run['env']['GOW3_BENCH_SURVIVAL'] == '1'
                    and Path(run['scenario']).is_file()
                    and not (bench / 'runs' / run['name']).exists()):
                raise ValueError('Invalid or already used run')
        pid = subprocess.check_output(['pgrep', '-x', 'steam'], text=True).split()[0]
        env = dict(os.environ)
        for entry in (Path('/proc') / pid / 'environ').read_bytes().split(b'\0'):
            key, _, val = entry.partition(b'=')
            if key in (b'DISPLAY', b'WAYLAND_DISPLAY', b'XAUTHORITY', b'XDG_RUNTIME_DIR',
                       b'DBUS_SESSION_BUS_ADDRESS'):
                env[key.decode()] = val.decode()
        pending = plan.with_suffix('.pending')
        with pending.open('x') as out:
            json.dump(dict(plan=str(plan), log=str(plan.with_suffix('.log')), status=str(status)), out)
        try:
            os.link(pending, request)
            subprocess.run(['/usr/bin/steam', 'steam://rungameid/' + shortcut], env=env,
                           stdout=subprocess.DEVNULL, check=True, timeout=30)
        except Exception:
            if request.exists() and pending.samefile(request):
                request.unlink()
            raise
        finally:
            pending.unlink()
        tmp = state.with_suffix('.tmp')
        tmp.write_text(json.dumps(dict(name=name, start=last['start'] if retry else now, retry=retry)))
        tmp.replace(state)
    return 0


if __name__ == '__main__':
    sys.exit(dispatch(Path.cwd(), sys.argv[1], float(sys.argv[2]), sys.argv[3], *sys.argv[4:]))
