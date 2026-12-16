#!/usr/bin/env python3
"""Repeatable Desktop/X11 checkpoint captures on Deck. No package installation or SSH secrets."""
import sys
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import statistics
import subprocess
import time
import threading

from benchmark import digest, frames, summarize, write
from deck_profilers import Profilers
import deck_camera

NEUTRAL = 'lx=128 ly=128 rx=128 ry=128'


def futex_tag(task, channel, tags):
    """Linux x86-64 SYS_futex. Keep addresses local to this sampler."""
    if 'futex' not in channel:
        return ''
    try:
        fields = (task / 'syscall').read_text().split()
        if len(fields) < 3 or fields[0] != '202':
            return ''
        address, operation = int(fields[1], 0), int(fields[2], 0) & 127
        if operation not in (0, 9) or not address:
            return ''
        return tags.setdefault(address, f'F{len(tags)+1}')
    except (OSError, ValueError):
        return ''


def sample_thread_wait(task, path, deadline):
    with path.open('w', newline='') as output:
        writer = csv.writer(output)
        writer.writerow(('monotonic_s', 'state', 'wchan', 'cpu_ns', 'ready_ns', 'futex_tag'))
        tags = {}
        while time.monotonic() < deadline:
            try:
                state = (task / 'stat').read_text().rsplit(')', 1)[1].split()[0]
                channel = (task / 'wchan').read_text().strip()
                cpu_ns, ready_ns, _ = (task / 'schedstat').read_text().split()
            except (FileNotFoundError, ProcessLookupError):
                break
            writer.writerow((time.monotonic(), state, channel, cpu_ns, ready_ns,
                             futex_tag(task, channel, tags)))
            time.sleep(.003)


def focused_game(root_properties, pid):
    """Match the focused Gamescope window to its native process, not an app label."""
    def numbers(name):
        match = re.search(r'^' + re.escape(name) + r'\(CARDINAL\) = (.*)$', root_properties, re.M)
        return [int(x.strip()) for x in match.group(1).split(',')] if match else []
    focused = numbers('GAMESCOPE_FOCUSED_WINDOW')
    windows = numbers('GAMESCOPE_FOCUSABLE_WINDOWS')
    if len(focused) != 1 or len(windows) % 3:
        return False
    return any(windows[i] == focused[0] and windows[i + 2] == pid
               for i in range(0, len(windows), 3))


def require_game_focus(env, pid):
    check_env = dict(env, DISPLAY=':0')
    result = subprocess.run(['xprop', '-root', 'GAMESCOPE_FOCUSED_WINDOW',
                             'GAMESCOPE_FOCUSABLE_WINDOWS'], env=check_env,
                            text=True, capture_output=True, timeout=3)
    if result.returncode or not focused_game(result.stdout, pid):
        raise RuntimeError('Native game window is not foreground in Gamescope; capture invalid; ' + result.stdout.strip() + '; ' + result.stderr.strip())


def recipe_inventory(cache):
    return {str(p.relative_to(cache)): p.stat().st_size
            for p in Path(cache).rglob('*.key') if p.is_file() and not p.is_symlink()}


def survival_overrides(interactive, overrides):
    """Automatic routes always survive; player recordings never inherit cheats."""
    result = dict(overrides)
    value = result.get('GOW3_BENCH_SURVIVAL', '0')
    if value not in ('0', '1'):
        raise ValueError('Benchmark survival must be 0 or 1')
    if interactive and value != '0':
        raise ValueError('Benchmark survival is forbidden in interactive player recordings')
    result['GOW3_BENCH_SURVIVAL'] = '0' if interactive else '1'
    return result


def launcher_input_overrides(launcher, overrides):
    # The packaged launcher regenerates these environment variables from JSON.
    # Store requested bindings in that source of truth, including blank unbindings.
    for variable, setting in (('GOW3_KEY_MAP', 'key_map'), ('GOW3_PAD_MAP', 'pad_map')):
        if variable not in overrides:
            continue
        mapping = dict(launcher.get(setting, {}))
        for entry in overrides[variable].split(','):
            key, separator, value = entry.partition('=')
            if not separator or not key.strip():
                raise ValueError('Invalid input mapping: ' + entry)
            mapping[key.strip()] = value.strip()
        launcher[setting] = mapping


def temperature():
    values = [number(p, 1000) for p in Path('/sys/class/hwmon').glob('hwmon*/temp*_input')]
    return max((v for v in values if v is not None), default=None)


def thermal_reason(value, limit=80):
    if value is None:
        return 'Temperature sensors unavailable'
    if value > limit:
        return f'Temperature {value:.1f} C exceeds {limit:.1f} C'
    return None


def stop_game(process):
    if process and process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def memory_kib(path, fields):
    values = {}
    for line in text(path).splitlines():
        key, _, value = line.partition(':')
        if key in fields:
            values[key] = int(value.split()[0])
    return values


def sample_capture_memory(dest, game_pid, collector, phase):
    system = memory_kib('/proc/meminfo', {'MemAvailable', 'SwapFree'})
    fields = {'VmRSS', 'RssAnon', 'RssFile', 'RssShmem', 'VmSwap'}
    sample = dict(monotonic_s=time.monotonic(), phase=phase, system_kib=system,
                  frame=text(dest / 'renderdoc.route-frame').strip(),
                  game_kib=memory_kib(f'/proc/{game_pid}/status', fields))
    sample['swap_pages'] = {key: int(value) for key, value in
                            (line.split() for line in text('/proc/vmstat').splitlines())
                            if key in ('pswpin', 'pswpout')}
    sample['memory_psi_total_us'] = {
        line.split()[0]: int(line.rsplit('total=', 1)[1])
        for line in text('/proc/pressure/memory').splitlines() if 'total=' in line}
    # After comm, field 3 (state) is at index zero and field 12 is majflt.
    stat = text(f'/proc/{game_pid}/stat').rpartition(')')[2].split()
    if len(stat) > 9:
        sample['game_major_faults'] = int(stat[9])
    # Keep live-thread counters keyed by Linux TID for alignment with Tracy.
    thread_faults = {}
    for stat_path in Path(f'/proc/{game_pid}/task').glob('*/stat'):
        stat_fields = text(stat_path).rpartition(')')[2].split()
        if len(stat_fields) > 9:
            thread_faults[stat_path.parent.name] = int(stat_fields[9])
    sample['thread_major_faults'] = thread_faults
    if collector and collector.poll() is None:
        sample['tracy_kib'] = memory_kib(f'/proc/{collector.pid}/status', fields)
    with (dest / 'capture-memory.jsonl').open('a') as log:
        print(json.dumps(sample), file=log)
    if system['MemAvailable'] < 3 * 1024**2 and system['SwapFree'] < 512 * 1024:
        raise RuntimeError('Low available RAM and swap during RenderDoc capture')


class Watchdog:
    """Independent of readiness, screenshots and profilers; stops only our process group."""
    def __init__(self, process, dest, limit, timeout):
        self.process, self.dest, self.limit = process, dest, limit
        self.deadline = time.monotonic() + timeout
        self.done = threading.Event()
        self.reason = None
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()

    def watch(self):
        with (self.dest / 'thermal.jsonl').open('w') as log:
            while not self.done.is_set() and self.process.poll() is None:
                value = temperature()
                log.write(json.dumps({'utc': time.time(), 'max_sensor_c': value}) + '\n')
                log.flush()
                self.reason = thermal_reason(value, self.limit)
                captures = list(self.dest.glob('*.rdc'))
                if len(captures) > 1:
                    self.reason = 'Unexpected repeated RenderDoc captures; stopped capture burst'
                if sum(p.stat().st_size for p in captures) > 2*1024**3:
                    self.reason = 'RenderDoc capture exceeded 2 GiB artifact budget'
                if shutil.disk_usage(self.dest).free < 512*1024**2:
                    self.reason = 'Less than 512 MiB free; stopped to preserve disk space'
                if time.monotonic() > self.deadline:
                    self.reason = 'Maximum run wall time exceeded'
                if self.reason:
                    write(self.dest / 'abort.json', {'reason': self.reason})
                    try:
                        os.killpg(self.process.pid, signal.SIGTERM)
                        time.sleep(2)
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    return
                self.done.wait(.25)

    def close(self):
        self.done.set()
        self.thread.join(timeout=4)


def valid_bench_catalog(bench, value):
    catalog = Path(value)
    index = catalog / 'catalog.index'
    return (catalog.parent == bench / 'shader-catalogs'
            and re.fullmatch(r'[a-f0-9]{64}', catalog.name) is not None
            and catalog.resolve() == catalog
            and all(f.is_file() and not f.is_symlink() for f in (index, catalog / 'catalog.json'))
            and hashlib.sha256(index.read_bytes()).hexdigest() == catalog.name)


def load_scenario(path, bench):
    scenario = json.loads(Path(path).read_text()) if path else {
        'id': 'chapter1-room-v3', 'snapshot': str(bench / 'snapshot'),
        'setup': [{'input': 'cross', 'seconds': .2}], 'min_scene_draws': 500,
        'warmup_s': 90, 'capture': []}
    snapshot = Path(scenario['snapshot'])
    if not snapshot.is_absolute():
        snapshot = Path(path).resolve().parent / snapshot
    scenario['snapshot'] = str(snapshot.resolve())
    for phase in ('setup', 'prepare', 'capture'):
        for step in scenario.get(phase, []):
            if not 0 <= float(step.get('seconds', 0)) <= 120:
                raise ValueError('Input duration must be 0..120 seconds')
            if phase == 'capture' and float(step.get('at_s', -1)) < 0:
                raise ValueError('Capture event needs nonnegative at_s')
    return scenario


def tree_hash(root):
    h = hashlib.sha256()
    for p in sorted(Path(root).rglob('*')):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode() + b'\0')
            h.update(bytes.fromhex(digest(p)))
    return h.hexdigest()


def cmd(argv, env=None, timeout=20):
    return subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout, check=True).stdout


def text(path):
    try:
        return Path(path).read_text(errors='replace')
    except OSError:
        return ''


def number(path, scale=1):
    try:
        return float(Path(path).read_text().strip()) / scale
    except (OSError, ValueError):
        return None


def proc_ticks(stat):
    # comm may contain spaces or parentheses; remaining fields start at Linux field 3.
    fields = stat[stat.rfind(')') + 2:].split()
    return int(fields[11]) + int(fields[12])


def proc_split_ticks(stat):
    fields = stat[stat.rfind(')') + 2:].split()
    return int(fields[11]), int(fields[12])


def sample(pid, root, started):
    device = Path('/sys/class/drm/card0/device')
    hwmon = next(iter((device / 'hwmon').glob('hwmon*')), None)
    sampled_ns = time.monotonic_ns()
    row = {'monotonic_ns': sampled_ns, 'elapsed_s': sampled_ns / 1e9 - started,
           'external_online': {p.parent.name: number(p) for p in Path('/sys/class/power_supply').glob('*/online')},
           'power_cap_uw': number(hwmon / 'power1_cap') if hwmon else None,
           'gpu_busy_pct': number(device / 'gpu_busy_percent'),
           'vram_mib': number(device / 'mem_info_vram_used', 1024**2),
           'gpu_clock_levels': text(device / 'pp_dpm_sclk').strip()}
    if hwmon:
        row.update(gpu_temp_c=number(hwmon / 'temp1_input', 1000),
                   apu_power_w=number(hwmon / 'power1_input', 1000000),
                   gpu_clock_mhz=number(hwmon / 'freq1_input', 1000000))
    # Kernel counters are system-wide; process faults below belong to the game.
    vmstat = text('/proc/vmstat')
    row['vmstat'] = {name: int(value) for name, value in re.findall(
        r'^(pswpin|pswpout|pgscan_direct|pgsteal_direct|allocstall_\w+)\s+(\d+)$', vmstat, re.M)}
    row['memory_psi_total_us'] = {scope: int(total) for scope, total in re.findall(
        r'^(some|full) .*? total=(\d+)$', text('/proc/pressure/memory'), re.M)}
    stat = text(f'/proc/{pid}/stat')
    fields = stat[stat.rfind(')') + 2:].split()
    if len(fields) > 9 and fields[7].isdigit() and fields[9].isdigit():
        row['process_minor_faults'] = int(fields[7])
        row['process_major_faults'] = int(fields[9])
    status = text(f'/proc/{pid}/status')
    for key in ('VmRSS', 'VmSwap'):
        match = re.search(rf'^{key}:\s+(\d+)', status, re.M)
        row[key + '_mib'] = int(match[1])/1024 if match else None
    row['threads'] = []
    for task in Path(f'/proc/{pid}/task').glob('*'):
        try:
            stat = (task / 'stat').read_text()
            user_ticks, system_ticks = proc_split_ticks(stat)
            row['threads'].append({'tid': int(task.name), 'name': text(task / 'comm').strip(),
                                  'ticks': user_ticks+system_ticks,
                                  'user_ticks': user_ticks, 'system_ticks': system_ticks})
        except (OSError, ValueError, IndexError):
            pass
    return row


def telemetry_summary(rows, hz):
    totals = {}
    split = {}
    for before, after in zip(rows, rows[1:]):
        old = {r['tid']: r for r in before['threads']}
        dt = after['elapsed_s'] - before['elapsed_s']
        for r in after['threads']:
            if r['tid'] not in old or dt <= 0:
                continue
            key = (r['tid'], r['name'])
            ticks, seconds = totals.get(key, (0, 0))
            totals[key] = (ticks + max(0, r['ticks']-old[r['tid']]['ticks']), seconds+dt)
            u, s = split.get(key, (0, 0))
            split[key] = (u + max(0, r.get('user_ticks', 0)-old[r['tid']].get('user_ticks', 0)),
                          s + max(0, r.get('system_ticks', 0)-old[r['tid']].get('system_ticks', 0)))
    result = {'threads': sorted([
        {'tid': tid, 'name': name, 'cpu_pct_one_core': 100*ticks/hz/seconds,
         'user_cpu_pct_one_core': 100*split[(tid, name)][0]/hz/seconds,
         'system_cpu_pct_one_core': 100*split[(tid, name)][1]/hz/seconds}
        for (tid, name), (ticks, seconds) in totals.items() if seconds > 0],
        key=lambda r: -r['cpu_pct_one_core'])}
    for key in ('gpu_busy_pct', 'gpu_temp_c', 'apu_power_w', 'gpu_clock_mhz', 'VmRSS_mib', 'VmSwap_mib'):
        values = [r[key] for r in rows if r.get(key) is not None]
        if values:
            result[key] = {'median': statistics.median(values), 'min': min(values), 'max': max(values)}
    return result


def snapshot(env, path):
    if env.get('KZSF_BENCH_GAMING') == '1':
        cmd(['gamescopectl', 'screenshot', str(path)], env=env, timeout=15)
        deadline = time.monotonic() + 10
        while not path.is_file() and time.monotonic() < deadline:
            time.sleep(.1)
        if not path.is_file():
            raise RuntimeError('Gaming Mode screenshot missing')
        return
    cmd(['spectacle', '-b', '-n', '-o', str(path)], env=env, timeout=15)
    if not path.is_file():
        raise RuntimeError('Screenshot missing: check display power/session')


def pad(path, tokens, hold=.2):
    # Atomic replacement avoids the guest reading a partially written input file.
    temp = path.with_suffix('.new')
    temp.write_text((NEUTRAL + ' ' + tokens).strip() + '\n')
    temp.replace(path)
    if hold:
        time.sleep(hold)
        temp.write_text(NEUTRAL + '\n')
        temp.replace(path)


def setup_pad_ack(log, offset):
    """Wait for a complete press/release pair from the native pad reader."""
    with log.open('rb') as stream:
        stream.seek(offset)
        chunk = stream.read()
    lines = chunk.split(b'\n')[:-1]
    pressed = False
    for line in lines:
        match = re.match(rb'Runtime: pad file: buttons 0x([0-9a-fA-F]+) sticks ', line)
        if match:
            if int(match[1], 16):
                pressed = True
            elif pressed:
                return True
    return False


def wait_camera_sequence(path, offset, process, target, timeout=15):
    '''Use a fresh guest camera stream, never an old level's last pose.'''
    if type(target) is not int or target < 1:
        raise ValueError('Invalid camera sequence target')
    deadline = time.monotonic() + timeout
    last = None
    with path.open('rb') as stream:
        stream.seek(offset)
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('Game exited before camera anchor')
            pos = stream.tell()
            line = stream.readline()
            if not line.endswith(b'\n'):
                stream.seek(pos)
                time.sleep(.005)
                continue
            match = re.match(rb'LatencyGuestCamera seq=(\d+) ts_us=(\d+) view=(\w+)', line)
            if not match:
                continue
            seq = int(match[1])
            if last is None and seq != 0 or last is not None and seq != last + 1:
                raise RuntimeError('Missing or discontinuous guest camera anchor')
            last = seq
            if seq < target:
                continue
            age = time.monotonic() - int(match[2]) / 1e6
            if not 0 <= age < .06:
                raise RuntimeError('Missed camera anchor')
            return dict(seq=seq, age_ms=age*1000, view=match[3].decode())
    raise RuntimeError('No camera anchor before timeout')


class RouteReplay:
    """Keep input deadlines independent of blocking hwmon reads and screenshots."""
    def __init__(self, path, events, started, duration, process):
        self.path, self.events, self.done = path, [], threading.Event()
        self.error = None
        def replay():
            index, release_at = 0, None
            ordered = sorted(events, key=lambda event: event['at_s'])
            try:
                while not self.done.is_set() and process.poll() is None:
                    elapsed = time.monotonic() - started
                    if elapsed >= duration:
                        break
                    if release_at is not None and elapsed >= release_at:
                        pad(path, '', hold=0)
                        self.events.append({'elapsed_s': elapsed, 'action': 'release'})
                        release_at = None
                    while index < len(ordered) and elapsed >= ordered[index]['at_s']:
                        event = ordered[index]
                        pad(path, event.get('input', ''), hold=0)
                        self.events.append({'elapsed_s': elapsed, 'action': 'input',
                                            'input': event.get('input', ''), 'scheduled_s': event['at_s']})
                        release_at = elapsed + event.get('seconds', 0)
                        index += 1
                    self.done.wait(.005)
            except Exception as error:
                self.error = repr(error)
            finally:
                pad(path, '', hold=0)
        self.thread = threading.Thread(target=replay, daemon=True)
        self.thread.start()

    def close(self):
        self.done.set()
        self.thread.join(timeout=3)
        if self.thread.is_alive():
            raise RuntimeError('Input replay did not stop')


def game_pid(user):
    for p in Path('/proc').glob('[0-9]*'):
        args = text(p / 'cmdline').replace('\0', ' ')
        if 'gow3-probe ' in args and str(user / 'out/boot-linked.bin') in args:
            return int(p.name)
    return None


def stop_owned_game(user):
    # A launcher can exit before its native child finishes; target this run only.
    pid = game_pid(user)
    if pid is None:return
    try:os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:return
    deadline=time.monotonic()+3
    while time.monotonic()<deadline and game_pid(user)==pid:time.sleep(.1)
    if game_pid(user)==pid:
        try:os.kill(pid,signal.SIGKILL)
        except ProcessLookupError:pass
        deadline=time.monotonic()+3
        while time.monotonic()<deadline and game_pid(user)==pid:time.sleep(.1)
    if game_pid(user) is not None:raise RuntimeError('Native child did not stop')

def game_log(user):
    return next(iter(sorted((user / 'logs').glob('*/game.log'), reverse=True)), None)


def last_draws(log):
    values = re.findall(r'GPU thread [\d.]+ us/draw, ([\d.]+) draws/frame', text(log) if log else '')
    return float(values[-1]) if values else 0


def wait_for(test, process, seconds, description):
    end = time.monotonic()+seconds
    while time.monotonic() < end:
        if process.poll() is not None:
            raise RuntimeError(f'Game exited while waiting for {description}')
        value = test()
        if value:
            return value
        time.sleep(.5)
    raise RuntimeError(f'Timed out waiting for {description}')


def check_start_space(root):
    if shutil.disk_usage(root).free < 2 * 1024**3:
        raise ValueError('Need at least 2 GiB free before starting a run')


def start_temperature(limit, *, cooldown=False):
    """Repeat the final check under the suite lock if launch overhead reheated the APU."""
    deadline = time.monotonic() + 300
    while True:
        value = temperature()
        if value is not None and 0 < value <= limit:
            return value
        if not cooldown or value is None or not limit < value < 80 or time.monotonic() >= deadline:
            raise ValueError(f'Deck not ready: {value} C; start requires <= {limit} C')
        print(f'Cooling before launch with game closed: {value:.1f} C', flush=True)
        time.sleep(5)


def run(args):
    import fcntl
    root = Path(args.root).resolve()
    bench = root / 'bench'
    scenario = load_scenario(args.scenario, bench)
    interactive = bool(scenario.get('interactive', False))
    if interactive and args.profile != 'none':
        raise ValueError('Player discovery uses lightweight capture; detailed profiles need a bounded follow-up')
    if interactive and any(scenario.get(k) for k in ('setup', 'prepare', 'capture', 'camera_target', 'camera_search')):
        raise ValueError('Interactive capture must not inject inputs or move the camera')
    syscall_capture_start_s = float(scenario.get('syscall_capture_start_s', 0))
    if (not math.isfinite(syscall_capture_start_s) or syscall_capture_start_s < 0 or
        (args.profile == 'syscall-stacks' and syscall_capture_start_s + 3 > args.seconds) or
        (syscall_capture_start_s and args.profile != 'syscall-stacks')):
        raise ValueError('Syscall capture window must fit a syscall-stacks run')
    frame_capture_s = float(scenario.get('frame_capture_s', 0))
    extra_gpu_frames = list(scenario.get('additional_gpu_frame_times_s', []))
    if extra_gpu_frames and (args.profile != 'gpu' or
            not scenario.get('gpu_capture_frame', True) or
            any(not previous < current < args.seconds
                for previous, current in zip([frame_capture_s] + extra_gpu_frames, extra_gpu_frames))):
        raise ValueError('Additional GPU frame times must follow the first capture in increasing order')
    if not 0 <= frame_capture_s < args.seconds:
        raise ValueError('frame_capture_s must be inside the capture interval')
    main_wait = scenario.get('main_wait_sample', False)
    if main_wait is True:
        main_wait = {'start_s': 22, 'seconds': 5}
    if main_wait:
        if not isinstance(main_wait, dict):
            raise ValueError('main_wait_sample requires a sampling window')
        wait_thread = main_wait.get('thread', 'main')
        if wait_thread not in ('main', 'gpu'):
            raise ValueError('Wait sampling thread must be main or gpu')
        wait_start_s = float(main_wait['start_s'])
        wait_duration_s = float(main_wait['seconds'])
        if not (0 <= wait_start_s <= args.seconds - wait_duration_s and 0 < wait_duration_s <= 15):
            raise ValueError('Main-thread wait sampling must fit inside the capture and last at most 15 seconds')
    slow_observer = None
    observe_slow = scenario.get('observe_slow_window')
    if observe_slow is not None:
        if interactive or args.profile not in ('none', 'gpu') or not isinstance(observe_slow, dict):
            raise ValueError('Slow-window observation requires an automatic none/gpu run')
        from deck_slow_window import LiveObserver
    shots = sorted(float(t) for t in scenario.get('screenshots_s', []))
    if any(not 0 <= t < args.seconds for t in shots):
        raise ValueError('screenshots_s must be inside the capture interval')
    source = Path(scenario['snapshot'])
    if args.warmup is None:
        args.warmup = scenario.get('warmup_s', 30)
    if not 0 <= args.warmup <= 300:
        raise ValueError('Scenario warmup must be 0..300 seconds')
    lock = (bench / 'runner.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    current_temp = start_temperature(args.start_temp, cooldown=True)
    dest = bench / 'runs' / args.name
    if not re.fullmatch(r'[A-Za-z0-9_-]+', args.name):
        raise ValueError('Run name must contain only letters, numbers, _ or -')
    if not (source / 'savedata').is_dir():
        raise ValueError('Missing immutable checkpoint snapshot')
    runtime = bench / 'runtime'
    artifact = root / 'KillzoneShadowFall-x86_64.AppImage'
    if args.build:
        if not re.fullmatch('[0-9a-f]{64}', args.build):
            raise ValueError('Build must be a deployed SHA256 identifier')
        runtime = bench / 'builds' / args.build
        artifact = runtime / 'game.AppImage'
    artifact_sha = digest(artifact)
    if text(runtime / 'source.sha256').strip() != artifact_sha:
        raise ValueError('Extracted runtime provenance missing or stale; re-extract the selected AppImage')
    capabilities = json.loads(text(runtime / 'squashfs-root/usr/share/kzsf/profiling.json') or '{}')
    if args.profile == 'tracy' and not capabilities.get('tracy'):
        raise ValueError('This build has no real Tracy instrumentation; deploy the profiling build')
    if args.profile == 'renderdoc' and not capabilities.get('renderdoc_api'):
        raise ValueError('This build has no automatic RenderDoc trigger')
    check_start_space(root)
    dest.mkdir(parents=True, exist_ok=False)
    user = dest / 'user'
    user.mkdir()
    (dest / 'raw').mkdir()
    profilers = Profilers(root, dest, args.profile, args.seconds, scenario.get('debug_collector', False), stack_filter=scenario.get('syscall_stack_filter'),
                          syscall_target=scenario.get('syscall_target', 'gpu'))
    shutil.copytree(source / 'savedata', user / 'ps4/savedata')
    launcher = json.loads((source / 'launcher.json').read_text())
    launcher.update(game_dir=str(root / 'CUSA00190'), check_updates=False, discord_rpc=False,
                    window_size='1280x720', frame_gen='off', res_method='patch', mouse_look=False)
    write(user / 'launcher.json', launcher)
    settings = text(source / 'settings.ini')
    # A 16:9 window is cropped by Gamescope's Fill scaler on the Deck's 16:10
    # screen. Use a desktop-sized borderless surface; Presenter::FitImage then
    # letterboxes the complete game frame independently of render resolution.
    # Do not change the user's global Steam scaling settings for other games.
    display_mode = scenario.get('display_mode', 'borderless' if
                                os.environ.get('KZSF_BENCH_GAMING') == '1' else 'windowed')
    if display_mode not in ('windowed', 'borderless'):
        raise ValueError('Unsupported scenario display_mode: ' + str(display_mode))
    if re.search(r'^display_mode=.*$', settings, flags=re.M):
        settings = re.sub(r'^display_mode=.*$', 'display_mode=' + display_mode, settings, flags=re.M)
    else:
        settings += '\ndisplay_mode=' + display_mode + '\n'
    settings = re.sub(r'^render_resolution=.*$', f'render_resolution={args.resolution}', settings, flags=re.M)
    for key, value in scenario.get('settings', {}).items():
        allowed_settings = {'fps_limit': ('0', '30', '60'), 'cheat_chapters': ('0', '1'), 'lod_distance': ('50', '75', '100'), 'motion_blur': ('0', '1'), 'depth_of_field': ('0', '1'), 'bloom': ('0', '1'), 'film_grain': ('0', '1'), 'camera_shake': ('0', '1')}
        if key not in allowed_settings or str(value) not in allowed_settings[key]:
            raise ValueError('Unsupported scenario setting: ' + key)
        pattern = r'^' + re.escape(key) + r'=.*$'
        if re.search(pattern, settings, flags=re.M):
            settings = re.sub(pattern, key + '=' + str(value), settings, flags=re.M)
        else:
            settings += '\n' + key + '=' + str(value) + '\n'
    (user / 'settings.ini').write_text(settings)
    if parent_run := scenario.get('resume_native_menu_from'):
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', parent_run):
            raise ValueError('Invalid run name for saved native menu selection')
        previous = bench / 'runs' / parent_run / 'user/native-menu/resolution'
        value = previous.read_text().strip()
        if value not in ('540p', '720p', '800p'):
            raise ValueError('Missing valid game-generated resolution')
        (user / 'native-menu').mkdir(exist_ok=True)
        shutil.copyfile(previous, user / 'native-menu/resolution')

    replay = dest / 'pad'
    replay.write_text(NEUTRAL + '\n')
    env = dict(os.environ)
    env.pop('KZSF_RENDERDOC_REPLAY_GPU', None)  # Cross-device replay requires an explicit run override.
    env.pop("GOW3_BENCH_SURVIVAL", None)  # never inherit survival from the launching shell
    desktop_environment = '' if env.get('KZSF_BENCH_GAMING') == '1' else cmd(['systemctl', '--user', 'show-environment'])
    for line in desktop_environment.splitlines():
        k, _, v = line.partition('=')
        if k in ('DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY', 'XDG_RUNTIME_DIR'):
            env[k] = v
    env.update(KZSF_USER_DIR=str(user), GOW3_GPU_USER_DIR=str(bench / 'gpu-cache'),
               XDG_CACHE_HOME=str(bench / 'cache'), XDG_DATA_HOME=str(bench / 'xdg-data'),
               TMPDIR=str(root / 'tmp'), SDL_VIDEODRIVER='x11', GOW3_FRAME_STATS='1',
               GOW3_PAD_FILE=str(replay), MANGOHUD='1', GOW3_MANGOHUD='1',
               MANGOHUD_CONFIGFILE=str(dest / 'MangoHud.conf'),
               GOW3_GPU_PROFILE='1' if args.profile == 'gpu' else '0')
    env.pop('MANGOHUD_CONFIG', None)
    # Steam plugins can replace all implicit layers, including MangoHud and Gamescope.
    if (scenario.get('system_vulkan_layers') and not interactive
            and Path('/usr/share/vulkan/implicit_layer.d/MangoHud.x86_64.json').is_file()):
        env.pop('VK_IMPLICIT_LAYER_PATH', None)
    if interactive:
        env.pop('GOW3_PAD_FILE', None)
        env.pop('GOW3_BENCH_CAMERA', None)
    if scenario.get('camera_search') or scenario.get('camera_target') or scenario.get('require_world_camera'):
        env['GOW3_BENCH_CAMERA'] = str(dest / 'camera.json')
    env.update(profilers.environment())
    cache_seed_info = None
    if args.cache == 'seeded':
        if not args.cache_seed or not re.fullmatch(r'[A-Za-z0-9_-]+', args.cache_seed):
            raise ValueError('Seeded cache requires a completed run name')
        seed = bench / 'runs' / args.cache_seed
        if seed.resolve() != seed or seed == dest or (seed / 'active.lock').exists():
            raise ValueError('Unsafe or active cache seed')
        seed_manifest = json.loads((seed / 'manifest.json').read_text())
        if seed_manifest.get('status') != 'captured':
            raise ValueError('Cache seed must be a completed capture')
        cache_seed_info = {'run': args.cache_seed, 'manifest_sha256': digest(seed / 'manifest.json'), 'trees': {}}
        for leaf in ('cold-gpu-cache', 'cold-cache'):
            origin = seed / leaf
            if not origin.is_dir() or origin.resolve() != origin or any(p.is_symlink() for p in origin.rglob('*')):
                raise ValueError('Seed cache missing or contains symlinks')
            cache_seed_info['trees'][leaf] = tree_hash(origin)
            shutil.copytree(origin, dest / leaf)
    elif args.cache_seed:
        raise ValueError('--cache-seed requires --cache seeded')
    if args.cache in ('cold', 'seeded'):
        env.update(KZSF_BENCH_SEEDED_CACHE='1', GOW3_GPU_USER_DIR=str(dest / 'cold-gpu-cache'), XDG_CACHE_HOME=str(dest / 'cold-cache'))
        # Steam can export a Mesa cache path outside XDG_CACHE_HOME.
        # Override it too: each cold run must start with its own empty driver cache.
        env['MESA_SHADER_CACHE_DIR'] = str(dest / 'cold-cache/mesa')
        env['MESA_GLSL_CACHE_DIR'] = str(dest / 'cold-cache/mesa')
    overrides = {}
    for item in args.env:
        k, sep, v = item.partition('=')
        catalog_override = k == 'KZSF_SHADER_CATALOG_DIR' and valid_bench_catalog(bench, v)
        if not sep or not (catalog_override or (k == 'KZSF_COURTYARD_PROFILE' and v in ('0', '1', 'auto')) or (k == 'KZSF_TIMER_LABEL_LEVEL' and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}(?:,[A-Za-z][A-Za-z0-9_]{0,63}){0,31}', v) is not None) or (k == 'KZSF_BENCH_SECTION_TRACE' and v in ('0', '1')) or k.startswith('GOW3_') or (k == 'SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD' and v in ('0', '1')) or (k in ('KZSF_OCCLUSION', 'KZSF_SCREENSHOT_NOISE_TILE', 'KZSF_NATIVE_DISPLAY_MENU', 'KZSF_NATIVE_FRAME_PACING', 'KZSF_INIT_NATIVE_LOCK', 'KZSF_GUEST_FRAME_DEADLINE', 'KZSF_TRACE_IDLE_COPIES') and v in ('0', '1')) or (k == 'GAMESCOPE_WSI_MIN_IMAGE_COUNT' and v in ('1', '2', '3', '4'))):
            raise ValueError('Unsupported benchmark environment override')
        if k in ('GOW3_GPU_PROFILE', 'GOW3_PAD_FILE', 'GOW3_GPU_USER_DIR', 'GOW3_FRAME_STATS', 'GOW3_MANGOHUD'):
            raise ValueError('Use dedicated options for instrumentation/cache/input')
        overrides[k] = v
    overrides = survival_overrides(interactive, overrides)
    env.update(overrides)
    if scenario.get('guest_visibility_probe'):
        if args.profile == 'none':
            raise ValueError('Guest debugger probes cannot be performance baselines')
        env['GOW3_DEBUG_PTRACER'] = str(os.getpid())
    launcher_input_overrides(launcher, overrides)
    write(user / 'launcher.json', launcher)
    (dest / 'MangoHud.conf').write_text(
        'no_display\nfps\nframetime\ncpu_stats\ngpu_stats\n'
        'log_interval=0\npermit_upload=0\ncontrol=kzsf-bench-%p\n'
        f'log_duration={args.seconds}\noutput_folder={dest / "raw"}\n')
    device = Path('/sys/class/drm/card0/device')
    hwmon = next(iter((device / 'hwmon').glob('hwmon*')), None)
    power_state = {'external_online': {p.parent.name: number(p) for p in Path('/sys/class/power_supply').glob('*/online')},
                   'power_cap_uw': number(hwmon / 'power1_cap') if hwmon else None}
    manifest = {'schema': 1, 'status': 'starting', 'build_sha256': artifact_sha,
                'snapshot_sha256': tree_hash(source), 'resolution': args.resolution,
                'profile': args.profile, 'interactive': interactive, 'display_mode': 'gaming' if env.get('KZSF_BENCH_GAMING') == '1' else 'desktop', 'overrides': overrides, 'duration_s': args.seconds,
                'warmup_s': args.warmup, 'route': scenario,
                'os_release': text('/etc/os-release'), 'settings_sha256': digest(user / 'settings.ini'),
                'frame_generation': False, 'cache_state': args.cache, 'cache_seed': cache_seed_info,
                'temperature_limit_c': args.max_temp, 'start_temperature_c': current_temp,
                'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                'hz': os.sysconf('SC_CLK_TCK')}
    manifest['capture_tool_sha256'] = digest(Path(__file__))
    manifest['profiler_helper_sha256'] = digest(Path(__file__).with_name('deck_profilers.py'))
    manifest.update(power_state=power_state, gpu_clock_policy=text(device / 'power_dpm_force_performance_level').strip(),
                    runtime_probe_sha256=digest(runtime / 'squashfs-root/usr/share/kzsf/bin/gow3-probe'),
                    runtime_gpu_sha256=digest(runtime / 'squashfs-root/usr/lib/libgow3gpu.so'))
    write(dest / 'manifest.json', manifest)
    if env.get('KZSF_BENCH_GAMING') != '1':
        cmd(['kscreen-doctor', '--dpms', 'on'], env=env)
    if scenario.get("flight_capture_start"):
        env["GOW3_BENCH_FLIGHT_START_FILE"] = str(dest / "flight.start")
    burst = scenario.get("native_burst_frames", 0)
    if type(burst) is not int or not 0 <= burst <= 30:
        raise ValueError("native_burst_frames must be an integer from 0 to 30")
    renderdoc_step = scenario.get("renderdoc_setup_step")
    if renderdoc_step is not None and (args.profile != "renderdoc" or type(renderdoc_step) is not int or
                                      not 0 <= renderdoc_step < len(scenario.get("setup", []))):
        raise ValueError("renderdoc_setup_step requires a RenderDoc run and an existing setup step")
    burst_step = scenario.get("native_burst_setup_step")
    burst_at = scenario.get("native_burst_capture_s")
    if burst_at is not None and (not burst or burst_step is not None or args.profile == "renderdoc"
                                 or type(burst_at) not in (int, float)
                                 or not 0 <= burst_at < args.seconds):
        raise ValueError("native_burst_capture_s requires a bounded native burst inside the timed route")
    stride = scenario.get("native_burst_stride", 1)
    if type(stride) is not int or not 1 <= stride <= 30:
        raise ValueError("native_burst_stride must be between 1 and 30")
    if burst_step is not None and (not burst or type(burst_step) is not int or
                                   not 0 <= burst_step < len(scenario.get("setup", []))):
        raise ValueError("native_burst_setup_step must identify an existing setup step")
    if burst:
        native_shots = Path(env["GOW3_GPU_USER_DIR"]) / "screenshots"
        prior_native_shots = set(native_shots.glob("*.png"))
        env["KZSF_SCREENSHOT_BURST"] = str(burst)
        env["KZSF_SCREENSHOT_STRIDE"] = str(stride)
        env["GOW3_SCREENSHOT_FILE"] = str(dest / "native-shot.trigger")
    process = None
    perf = None
    guest_probe = None
    probe_output = None
    control = None
    watchdog = None
    route_replay = None
    gamescope_capture = None
    recipe_root = Path(env['GOW3_GPU_USER_DIR'])
    recipes_before = recipe_inventory(recipe_root) if scenario.get('require_chapter_unlock') else None
    print(f'{args.name}: launching {args.resolution}, profile={args.profile}', flush=True)
    try:
        with (dest / 'launcher.log').open('w') as output:
            process = subprocess.Popen([str(runtime / 'squashfs-root/AppRun'), '--play'],
                env=env, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        watchdog = Watchdog(process, dest, args.max_temp, 360 + args.warmup + args.seconds)
        if scenario.get('prepare_shaders_only'):
            if overrides.get('GOW3_PRECOMPILE') != '1' or overrides.get('GOW3_PRECOMPILE_EXIT') != '1':
                raise ValueError('Offline preparation requires blocking precompile and exit')
            code = process.wait(timeout=args.seconds)
            if watchdog.reason:
                raise RuntimeError(watchdog.reason)
            logs = list((user / 'logs').glob('*/*.log'))
            combined = ''
            for source_log in logs:
                combined += text(source_log) + '\n'
                shutil.copyfile(source_log, dest / ('preparation-' + source_log.name))
            from deck_shader_prepare import validate_preparation
            result = validate_preparation(code, combined)
            if watchdog.reason:
                raise RuntimeError(watchdog.reason)
            write(dest / 'shader-preparation.json', result)
            manifest.update(status='prepared', shader_preparation=result,
                            validation='Known cache recipes only; not complete game coverage')
            print(f'{args.name}: prepared {result["ready"]} known pipelines before game start', flush=True)
            return
        pid = wait_for(lambda: game_pid(user), process, 120, 'native process')
        manifest['pid'] = pid
        log = wait_for(lambda: game_log(user), process, 30, 'game log')
        wait_for(lambda: last_draws(log) > 30, process, 90, 'menu rendering')
        if scenario.get('require_chapter_unlock'):
            wait_for(lambda: 'Benchmark: chapter selection unlocked (runtime only)' in text(log),
                     process, 35, 'verified chapter selection unlock')
        time.sleep(3)
        snapshot(env, dest / 'menu.png')
        identity_offset = log.stat().st_size if scenario.get('expected_asset_levels') and scenario.get('setup') else 0
        expected_section = scenario.get('expected_start_section')
        if expected_section:
            section_log = log.parent / 'errors.log'
            section_offset = camera_offset = section_log.stat().st_size if section_log.exists() else 0
        for index, step in enumerate(scenario.get('setup', [])):
            if process.poll() is not None:
                raise RuntimeError('Game exited during scenario setup')
            if index == renderdoc_step:
                profilers.trigger_frame()
                write(dest / 'renderdoc-setup.json', dict(step=index, monotonic_s=time.monotonic()))
            if index == burst_step:
                (dest / "native-shot.trigger").touch()
            verify_input = scenario.get('confirm_menu_input') and step.get('input') and index < len(scenario['setup']) - 2
            if verify_input:
                pad_offset = log.stat().st_size
            pad(replay, step.get('input', ''), hold=step.get('seconds', .2))
            if verify_input:
                wait_for(lambda: setup_pad_ack(log, pad_offset), process, 10,
                         f'menu press and release for step {index}')
            if step.get('screenshot'):
                snapshot(env, dest / f'setup-{index:03d}.png')
        if scenario.get('expected_asset_levels'):
            allowed = set(scenario['expected_asset_levels'])
            identity = {}
            def loaded_level():
                with log.open('rb') as stream:
                    stream.seek(identity_offset)
                    lines = stream.read().decode(errors='replace').splitlines()
                probes = {}
                for line in lines:
                    match = re.search(r'levels\.single_player\.([a-z_]+)\.([^.)/ ]+)', line)
                    if match:
                        level, resource = match.groups()
                        details = probes.setdefault(level, set())
                        if resource.startswith('section_'):
                            details.add(resource)
                identity.update(expected=sorted(allowed), observed=sorted(probes),
                                section_probes={k: sorted(v) for k, v in probes.items()},
                                evidence='Resource names mentioned after navigation began; includes failed opens. Verify scene screenshots.')
                return sorted(probes) if probes and probes.keys() <= allowed else []
            try:
                verified_assets = wait_for(loaded_level, process, 90, 'expected level resource identity')
            finally:
                write(dest / 'level-identity.json', identity)
            manifest['level_asset_identity'] = verified_assets
        # The chapter checkpoint should have significantly more work than the menu/movie.
        # Screenshot verification remains required; this is a readiness heuristic, not scene proof.
        threshold = scenario.get('min_scene_draws', 500)
        wait_for(lambda: last_draws(log) > threshold, process, scenario.get('scene_timeout_s', 90), 'checkpoint scene draw threshold')
        if overrides.get('GOW3_BENCH_SURVIVAL') == '1':
            wait_for(lambda: 'Benchmark: survival enabled via game DebugSettings' in text(log),
                     process, 10, 'verified benchmark survival activation')
        if scenario.get('require_gamepad'):
            wait_for(lambda: 'Runtime: gamepad connected:' in text(log), process, 10,
                     'connected SDL gamepad required by controller scenario')
        if expected_section:
            selected_section = ''
            def has_expected_section():
                nonlocal section_offset, selected_section
                if section_log.exists():
                    with section_log.open('rb') as stream:
                        stream.seek(section_offset)
                        for line in stream:
                            if not line.endswith(b'\n'):
                                break
                            section_offset += len(line)
                            match = re.search(rb'BenchSection: .*? name=(\S*)\s*$', line)
                            if match:
                                selected_section = match[1].decode(errors='replace')
                return selected_section == expected_section
            try:
                wait_for(has_expected_section, process, 10, f'start section {expected_section}')
            finally:
                manifest['start_section'] = dict(expected=expected_section, observed=selected_section)
        print(f'{args.name}: scene reached, warming for {args.warmup}s', flush=True)
        end = time.monotonic()+args.warmup
        while time.monotonic() < end:
            if process.poll() is not None:
                raise RuntimeError('Game exited during warmup')
            time.sleep(.5)
        pacing_base = None
        if overrides.get('KZSF_NATIVE_DISPLAY_MENU') == '1':
            match = re.search(r'Guest image base (0x[0-9a-fA-F]+)', text(log))
            if match:
                pacing_base = int(match.group(1), 16)

        def sample_native_pacing():
            # CUSA00190 1.81. Re-read both pointers after scene transitions.
            with open(f'/proc/{pid}/mem', 'rb', buffering=0) as memory:
                def integer(address, size):
                    memory.seek(address)
                    data = memory.read(size)
                    if len(data) != size:
                        raise OSError('short guest memory read')
                    return int.from_bytes(data, 'little')
                if integer(pacing_base + 0x8efde0, 7) != 0xc300020355878a:
                    return None
                profile = integer(pacing_base + 0x3c66f70 + 0x7a8, 8)
                device = integer(pacing_base + 0x3a3fa68, 8)
                if profile and device:
                    return {'profile_lock': integer(profile + 0x20355, 1),
                            'engine_target_fps': integer(device + 0xc28, 4)}
                return None

        def pacing_snapshot():
            try:
                return sample_native_pacing()
            except (OSError, OverflowError) as error:
                print(f'Native pacing sample unavailable: {error}', flush=True)
                return None

        if pacing_base is not None:
            initial_pacing = pacing_snapshot()
            if initial_pacing is not None:
                write(dest / 'native-pacing.json', initial_pacing)
        for step in scenario.get('prepare', []):
            if process.poll() is not None:
                raise RuntimeError('Game exited during scene preparation')
            pad(replay, step.get('input', ''), hold=step.get('seconds', .2))
        pulse = lambda tokens, seconds: pad(replay, tokens, hold=seconds)
        if scenario.get('camera_search'):
            deck_camera.search(dest, process, scenario['camera_search'], pulse, lambda: last_draws(log))
        if scenario.get('camera_target'):
            camera_start = deck_camera.align(dest, process, scenario['camera_target'], pulse)
            write(dest / 'camera-start.json', camera_start)
            time.sleep(6)
        if scenario.get('prepared_min_draws'):
            snapshot(env, dest / 'prepared.png')
            wait_for(lambda: last_draws(log) >= scenario['prepared_min_draws'], process, 30,
                     'prepared scene draw threshold')
        if not interactive and env.get('KZSF_BENCH_GAMING') == '1':
            require_game_focus(env, pid)
        if scenario.get('require_world_camera') or 'expected_camera_origin' in scenario:
            matrix = deck_camera.pose(dest, process)
            proof = dict(inverse_view=matrix)
            expected = scenario.get('expected_camera_origin')
            if expected is not None:
                position = [matrix[i] for i in (3, 7, 11)]
                distance = math.dist(position, expected['xyz'])
                tolerance = float(expected['tolerance'])
                if not math.isfinite(tolerance) or tolerance <= 0:
                    raise ValueError('Expected camera tolerance must be positive and finite')
                proof.update(position=position, expected_origin=expected, distance=distance)
            write(dest / 'world-camera-proof.json', proof)
            if expected is not None and not distance <= tolerance:
                raise RuntimeError(f'Checkpoint origin mismatch: {position}, expected {expected}')
        if burst and burst_step is None and burst_at is None:
            (dest / "native-shot.trigger").touch()
        snapshot(env, dest / 'before.png')
        control = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        control.settimeout(5)
        if scenario.get('guest_visibility_probe'):
            if args.profile == 'none':
                raise ValueError('Guest debugger probes cannot be performance baselines')
            commands = ['set pagination off', 'set confirm off', 'handle SIGSEGV nostop noprint pass', 'handle SIGBUS nostop noprint pass', 'handle SIGILL nostop noprint pass']
            for offset, label in ((0x5b5370, 'umbra_dispatch'), (0x5b2360, 'fallback_cull'), (0x5b5d1b, 'umbra_fallback'), (0x5b5a17, 'umbra_static_job'), (0x5b0be0, 'cull_job_a'), (0x5b1060, 'cull_job_b'), (0x6356c0, 'camera_frustum'), (0x5b7e6d, 'static_submit')):
                commands += [f'set $hits_{label} = 0', f'break *{0x800000000 + offset:#x}', 'commands', 'silent',
                    f'printf "VIS {label} rdi=%p rsi=%p stack8=%lx stack16=%lx\\n", $rdi, $rsi, *(unsigned long*)($rsp+8), *(unsigned long*)($rsp+16)',
                    *( [f'printf "CAM near=%g far=%g\\n", (double)*(float*)($rsi+0x64), (double)*(float*)($rsi+0x68)'] if label == 'camera_frustum' else []),
                    *(['printf "CAMWORLD=%g,%g,%g offset=%g,%g,%g\\n", (double)*(float*)($rsi+0x40), (double)*(float*)($rsi+0x44), (double)*(float*)($rsi+0x48), (double)*(float*)$rdx, (double)*(float*)($rdx+4), (double)*(float*)($rdx+8)'] if label == 'camera_frustum' else []),
                    *([f'printf "UMBRA resource=%p ready=%u dirty=%u\\n", *(void**)($rdi+0x98), *(unsigned char*)($rdi+0x3d9), *(unsigned char*)($rdi+0x3d8)'] if label == 'umbra_dispatch' else []),
                    *(['set $bb = (*(unsigned long*)(*(unsigned long*)($rdi+8)+0x10) & ~3) + (long)*(int*)($rdi+0x10)*48',
                       'printf "STATIC viewpos=%g,%g,%g mode=%d flags=%x bounds=%g,%g,%g..%g,%g,%g\\n", (double)*(float*)($rsi+0x660), (double)*(float*)($rsi+0x664), (double)*(float*)($rsi+0x668), *(int*)($rsi+0x650), *(unsigned int*)($rdi+0x20), (double)*(float*)$bb, (double)*(float*)($bb+4), (double)*(float*)($bb+8), (double)*(float*)($bb+16), (double)*(float*)($bb+20), (double)*(float*)($bb+24)'] if label == 'static_submit' else []),
                    f'set $hits_{label} = $hits_{label} + 1', f'if $hits_{label} >= 3',
                    'disable $_hit_bpnum', 'end', 'continue', 'end']
            commands += ['continue', 'detach', 'quit']
            probe_script = dest / 'visibility.gdb'
            probe_script.write_text('\n'.join(commands) + '\n')
            probe_output = (dest / 'visibility-gdb.log').open('w')
            guest_probe = subprocess.Popen(['timeout', '--signal=INT', '--kill-after=3s', '12s',
                'gdb', '-q', '-nx', '-batch', '-iex', 'set auto-solib-add off', '-iex', 'set debuginfod enabled off', '-p', str(pid), '-x', str(probe_script)],
                stdout=probe_output, stderr=subprocess.STDOUT)

        control.connect('\0kzsf-bench-' + str(pid))
        manifest['mangohud_control'] = control.recv(4096).decode(errors='replace')
        if 'capture_camera_seq' in scenario:
            if interactive or not expected_section or scenario.get('gamescope_capture'):
                raise ValueError('Camera anchor requires a section-verified automated run')
            manifest['capture_camera_anchor'] = wait_camera_sequence(
                section_log, camera_offset, process, scenario['capture_camera_seq'])
            require_game_focus(env, pid)
        offsets = {p.name: p.stat().st_size for p in log.parent.glob('*.log')}
        if scenario.get('gamescope_capture'):
            from deck_gamescope import GamescopeCapture
            gamescope_limit = None if interactive else scenario.get('gamescope_fps_limit')
            gamescope_capture = GamescopeCapture(dest, env, gamescope_limit, args.seconds)
            gamescope_capture.prepare()
        started = time.monotonic()
        if not interactive:
            inputs = scenario.get('capture', [])
            if inputs:
                route_replay = RouteReplay(replay, inputs, started, args.seconds, process)
            else:
                pad(replay, '', hold=0)
        if args.profile != 'syscall-stacks':
            profilers.start(pid)
        if gamescope_capture:
            gamescope_capture.start()
        manifest['logging_request_monotonic_s'] = time.monotonic()
        control.sendall(b':logging=1;')
        wait_for(lambda: list((dest / 'raw').glob('*.csv')), process, 8, 'MangoHud raw CSV')
        flight_marker_due = None
        if scenario.get("flight_capture_start"):
            delay = float(scenario.get("flight_marker_delay_s", 0))
            if not 0 <= delay < args.seconds:
                raise ValueError("flight_marker_delay_s must be within the recording")
            if delay:
                flight_marker_due = time.monotonic() + delay
            else:
                marker = dest / 'flight.start.tmp'
                marker.write_text(str(started if overrides.get('GOW3_BENCH_FOLLOW') else time.monotonic()))
                marker.replace(dest / 'flight.start')
        syscall_started = False
        if args.profile == 'syscall-stacks' and syscall_capture_start_s == 0:
            profilers.start(pid)
            syscall_started = True
        if args.profile == 'cpu':
            (dest / 'process-maps.txt').write_text(Path(f'/proc/{pid}/maps').read_text())
            (dest / 'guest-image-base.txt').write_text('\n'.join(line for line in log.read_text(errors='replace').splitlines() if 'Guest image base' in line))
            with (dest / 'perf-record.log').open('w') as output:
                sampling = (['-F', '997', '--no-inherit', '-t', str(pid)]
                            if scenario.get('cpu_main_ip') else
                            ['-F', '99', '--call-graph', 'dwarf,8192', '-p', str(pid)])
                if scenario.get('cpu_main_stacks'):
                    sampling = ['-F', '997', '--clockid', 'mono', '--no-inherit', '--call-graph', 'fp', '-t', str(pid)]
                if scenario.get('cpu_ch5_loop_counts'):
                    image = re.search(r'Guest image base (0x[0-9a-fA-F]+)', (dest / 'guest-image-base.txt').read_text())
                    if not image:
                        raise RuntimeError('Missing guest image base for chapter 5 profiling')
                    command = [sys.executable, '-B', str(Path(__file__).with_name('deck_loop_counts.py')),
                               str(pid), image[1], str(args.seconds), str(dest / 'loop-counts.jsonl')]
                else:
                    command = ['perf', 'record', '-e', 'cycles:u', *sampling, '-o', str(dest / 'perf.data'),
                               '--', 'sleep', str(args.seconds)]
                perf = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
        print(f'{args.name}: capturing {args.seconds}s', flush=True)
        rows = []
        event_log = []
        wait_sampled = False
        if observe_slow is not None:
            slow_observer = LiveObserver(dest / 'raw', **observe_slow)
        capture_frame = args.profile == 'renderdoc' or (
            args.profile == 'gpu' and scenario.get('gpu_capture_frame', True))
        frame_triggered = renderdoc_step is not None
        slow_capture_ready = False
        pacing_samples = []
        next_pacing_sample = 0
        shot_index = 0
        while time.monotonic()-started < args.seconds+1 or profilers.frame_pending():
            profilers.check()
            if flight_marker_due is not None and time.monotonic() >= flight_marker_due:
                marker = dest / 'flight.start.tmp'
                marker.write_text(str(time.monotonic()))
                marker.replace(dest / 'flight.start')
                flight_marker_due = None
            if watchdog.reason:
                raise RuntimeError(watchdog.reason)
            if interactive and process.poll() not in (None, 0):
                raise RuntimeError(f'Game exited with code {process.returncode}; partial evidence retained')
            if interactive and (process.poll() is not None or (dest / 'stop.request').exists()):
                manifest['stop_reason'] = 'player_exit' if process.poll() is not None else 'stop_request'
                break
            if process.poll() is not None:
                raise RuntimeError('Game exited during capture')
            elapsed = time.monotonic()-started
            if pacing_base is not None and elapsed >= next_pacing_sample:
                pacing_samples.append({'elapsed_s': round(elapsed, 3), 'state': pacing_snapshot()})
                next_pacing_sample = elapsed + 5
            if burst_at is not None and elapsed >= burst_at:
                (dest / "native-shot.trigger").touch()
                event_log.append(dict(action="native_burst_requested", elapsed_s=elapsed,
                                      scheduled_s=burst_at))
                burst_at = None
            if main_wait and not wait_sampled and elapsed >= wait_start_s:
                tasks = Path(f'/proc/{pid}/task')
                targets = {wait_thread: tasks / str(pid)}
                if wait_thread == 'gpu':
                    names = {'gpu': 'shadPS4:GpuComm'}
                    if main_wait.get('recorder'):
                        names['recorder'] = 'gow3:DrawRec'
                        # The two front-end threads can sleep together. Sample
                        # downstream workers in the same bounded diagnostic only.
                        if scenario.get('expected_observed_section') in (
                                'Section_Rooftops_2', 'Section_Industrial'):
                            names.update(vulkan='gow3:VkRecorder', copy0='gow3:Copy0',
                                         copy1='gow3:Copy1')
                            targets['main'] = tasks / str(pid)
                    current = [(task, text(task / 'comm').strip()) for task in tasks.iterdir()]
                    for key, name in names.items():
                        found = [task for task, comm in current if comm == name]
                        if len(found) != 1:
                            raise RuntimeError(f'Unable to identify the {key} thread for wait sampling')
                        targets[key] = found[0]
                for key, target in targets.items():
                    threading.Thread(target=sample_thread_wait,
                                     args=(target, dest / f'{key}-wait.csv',
                                           started + wait_start_s + wait_duration_s),
                                     daemon=True).start()
                    event_log.append(dict(action=f'{key}_wait_sample_started', elapsed_s=elapsed))
                wait_sampled = True
            if args.profile == 'syscall-stacks' and not syscall_started and elapsed >= syscall_capture_start_s:
                profilers.start(pid)
                syscall_started = True
                event_log.append(dict(action='syscall_capture_started', elapsed_s=elapsed, trace_filter=profilers.stack_filter))
            if slow_observer:
                slow_event = slow_observer.poll(elapsed)
                if slow_event:
                    slow_capture_ready = True
                    event_log.append(dict(action='slow_window_observed', elapsed_s=elapsed, **slow_event))
            capture_ready = slow_capture_ready if slow_observer else elapsed >= frame_capture_s
            if capture_frame and not frame_triggered and capture_ready:
                profilers.trigger_frame()
                frame_triggered = True
                event_log.append({'elapsed_s': elapsed, 'action': args.profile + '_frame'})
            if (frame_triggered and extra_gpu_frames and elapsed >= extra_gpu_frames[0]
                    and not (dest / 'native-frame.trigger').exists()):
                profilers.trigger_frame()
                extra_gpu_frames.pop(0)
                event_log.append({'elapsed_s': elapsed, 'action': 'gpu_frame'})
            if shot_index < len(shots) and elapsed >= shots[shot_index] and not profilers.frame_pending():
                snapshot(env, dest / f'route-{shot_index:03d}.png')
                event_log.append({'elapsed_s': elapsed, 'action': 'screenshot', 'index': shot_index})
                shot_index += 1
            if not rows or elapsed-rows[-1]['elapsed_s'] >= .5:
                if not interactive and env.get('KZSF_BENCH_GAMING') == '1':
                    require_game_focus(env, pid)
                rows.append(sample(pid, root, started))
                if interactive:
                    with (dest / 'telemetry.jsonl').open('a') as journal:
                        journal.write(json.dumps(rows[-1]) + '\n')
            time.sleep(.02)
        # A RenderDoc completion may arrive between the last loop iteration and its
        # condition check. Preserve due screenshots even when that ends the interval.
        while shot_index < len(shots) and time.monotonic()-started >= shots[shot_index]:
            snapshot(env, dest / f'route-{shot_index:03d}.png')
            event_log.append({'elapsed_s': time.monotonic()-started, 'action': 'screenshot',
                              'index': shot_index, 'deferred_until_capture_complete': True})
            shot_index += 1
        if route_replay:
            route_replay.close()
            if route_replay.error:
                raise RuntimeError('Input replay failed: ' + route_replay.error)
        if scenario.get('camera_target'):
            camera_end = deck_camera.pose(dest, process)
            write(dest / 'camera-end.json', camera_end)
            if abs(deck_camera.yaw_error(camera_end, scenario['camera_target'])) > .5:
                raise RuntimeError('Camera moved away from anchored viewpoint during capture')
        if route_replay:
            event_log.extend(route_replay.events)
        event_log.sort(key=lambda e: e['elapsed_s'])
        write(dest / 'telemetry.json', rows)
        if pacing_samples:
            write(dest / 'native-pacing-series.json', pacing_samples)
        write(dest / 'events.json', event_log)
        if slow_observer:
            write(dest / 'slow-window-observer.json', dict(slow_observer.summary(),
                gpu_frame_requested=frame_triggered,
                outcome='triggered' if slow_capture_ready else 'no_sustained_slow_window'))
        write(dest / 'telemetry-summary.json', telemetry_summary(rows, manifest['hz']))
        # Startup imports precede the timed route. Preserve only catalog diagnostics.
        with (dest / 'catalog-startup.log').open('w') as proof:
            for source in log.parent.glob('*.log'):
                with source.open(errors='replace') as lines:
                    proof.writelines(line for line in lines if 'Shader catalog:' in line)
        for p in log.parent.glob('*.log'):
            with p.open('rb') as f:
                f.seek(offsets.get(p.name, 0))
                (dest / ('capture-' + p.name)).write_bytes(f.read())
        if overrides.get('KZSF_BENCH_SECTION_TRACE') == '1':
            # Section entry commonly precedes the start of the timed route.
            changes = []
            for source in sorted(log.parent.glob('*.log')):
                start = offsets.get(source.name, 0)
                end = start + (dest / ('capture-' + source.name)).stat().st_size
                with source.open('rb') as lines:
                    while lines.tell() < end:
                        pos = lines.tell()
                        line = lines.readline(end - pos)
                        if not line:
                            break
                        if b'BenchSection:' in line or b'SectionProfile:' in line:
                            changes.append(dict(source=source.name, offset=pos,
                                phase='setup' if pos < start else 'capture',
                                event=line.decode(errors='replace').strip()))
            write(dest / 'section-events.json', changes)
        if overrides.get('GOW3_COMPILE_DIAG') == '1':
            with (dest / 'compile-stages.log').open('w') as stages:
                for source in log.parent.glob('*.log'):
                    for line in source.open(errors='replace'):
                        if '[compile-stage]' in line:
                            stages.write(line)
            # Exclude startup warmup and scenario navigation from route analysis.
            with (dest / 'capture-compile-stages.log').open('w') as stages:
                for source in log.parent.glob('*.log'):
                    captured = dest / ('capture-' + source.name)
                    with captured.open(errors='replace') as lines:
                        stages.writelines(line for line in lines if '[compile-stage]' in line)
        if process.poll() is None:
            snapshot(env, dest / 'after.png')
        if gamescope_capture:
            gamescope_capture.close()
            gamescope_capture = None
            overlay_logs = [p for p in (dest / 'gamescope-raw').glob('*.csv')
                            if not p.name.endswith('_summary.csv')]
            if len(overlay_logs) != 1:
                raise RuntimeError('Missing or ambiguous Gamescope frame log')
            manifest['gamescope_metrics'] = summarize(frames(overlay_logs[0]))
        if interactive and process.poll() is None:
            control.sendall(b':logging=0;')
        # Collection is finished: do not heat the Deck while parsing data/perf reports.
        stop_game(process)
        watchdog.close()
        raw = [p for p in (dest / 'raw').glob('*.csv') if not p.name.endswith('_summary.csv')]
        if len(raw) != 1:
            raise RuntimeError(f'Expected one raw frame CSV; found {len(raw)}')
        metrics = summarize(frames(raw[0]))
        if not interactive and args.profile != 'renderdoc' and abs(metrics['duration_s']-args.seconds) > max(1, args.seconds*.05):
            raise RuntimeError('Incomplete frame capture or non-per-frame log')
        shutil.copyfile(raw[0], dest / 'frames.csv')
        write(dest / 'metrics.json', metrics)
        if interactive:
            from deck_hitches import analyze
            write(dest / 'episodes.json', analyze(dest / 'frames.csv', rows))
            write(dest / 'retention.json', {'processed': False, 'keep': True, 'references': [],
                  'reason': 'Player session progress: preserve per-run saves until checkpoint promotion'})
        if perf:
            if perf.wait(timeout=15) != 0:
                raise RuntimeError('perf failed; inspect perf-record.log')
            if not scenario.get('cpu_ch5_loop_counts'):
                report = cmd(['perf', 'report', '--stdio', '--call-graph', 'none', '--no-children', '--percent-limit', '0.5',
                              '--sort', 'comm,dso,symbol', '-i', str(dest / 'perf.data')], timeout=60)
                (dest / 'perf-report.txt').write_text(report)
                # Guest code may have no unwind metadata. Keep sampled instruction
                # addresses even when the DWARF call chain is empty, for REA mapping.
                samples = cmd(['perf', 'script', '--hide-call-graph',
                               '-F', 'comm,tid,time,ip,sym,dso',
                               '-i', str(dest / 'perf.data')], timeout=60)
                (dest / 'perf-ip.txt').write_text(samples)
                if scenario.get('cpu_main_stacks'):
                    stacks = cmd(['perf', 'script', '-F', 'comm,tid,time,ip,sym,dso', '-i', str(dest / 'perf.data')], timeout=60)
                    (dest / 'perf-main-stacks.txt').write_text(stacks)
        profilers.finish()
        for tool in extras:
            tool.finish()
        if rdoc:
            rdoc.verify_replay(lambda: thermal_reason(temperature(), args.max_temp), env)
        manifest.update(power_state_stable=bool(rows) and all(
            {k: r.get(k) for k in ('external_online', 'power_cap_uw')} == power_state for r in rows))
        if overrides.get('GOW3_BENCH_FLIGHT'):
            flight = deck_camera.validate_flight(text(dest / 'capture-errors.log'), overrides['GOW3_BENCH_FLIGHT'], scenario.get('flight_validation'))
            write(dest / 'flight-proof.json', flight)
            manifest['flight_verified'] = True
        if scenario.get("native_burst_capture_s") is not None:
            saved = len(set(native_shots.glob("*.png")) - prior_native_shots)
            if saved != burst:
                raise RuntimeError(f"Timed native burst saved {saved} of {burst} requested frames")
        manifest['guest_visibility_probe'] = bool(scenario.get('guest_visibility_probe'))
        manifest.update(status='captured', frames_sha256=digest(dest / 'frames.csv'),
                        scene_verified=False, validation='Review before/after screenshots before comparison')
        if args.profile == 'renderdoc':
            print(f'{args.name}: RenderDoc frame saved and validated (capture stalls excluded from performance comparisons)', flush=True)
        else:
            print(f'{args.name}: {metrics["average_fps"]:.2f} FPS, p99 {metrics["p99_ms"]:.2f} ms', flush=True)
    except BaseException as error:
        manifest.update(status='failed', error=(watchdog.reason if watchdog and watchdog.reason else str(error)))
        raise
    finally:
        stop_game(process)
        stop_owned_game(user)
        if recipes_before is not None:
            recipes_after = recipe_inventory(recipe_root)
            write(dest / 'shader-recipe-delta.json', dict(before=len(recipes_before), after=len(recipes_after),
                  added=sorted(set(recipes_after)-set(recipes_before)),
                  changed=sorted(k for k in recipes_before.keys() & recipes_after.keys() if recipes_before[k] != recipes_after[k]),
                  scene_status=manifest.get('status'), scope='Observed variants, not exhaustive chapter coverage'))
        if route_replay:
            route_replay.close()
        if watchdog:
            watchdog.close()
        if guest_probe:
            try:
                guest_probe.wait(timeout=16)
            except subprocess.TimeoutExpired:
                guest_probe.kill()
                guest_probe.wait()
        if probe_output:
            probe_output.close()
        stop_game(process)
        if gamescope_capture:
            gamescope_capture.close()
        profilers.close()
        if burst:
            native_frames = sorted(set(native_shots.glob("*.png")) - prior_native_shots)
            for index, frame_path in enumerate(native_frames):
                frame_path.rename(dest / f"native-frame-{index:03}.png")
            write(dest / "native-burst.json", dict(requested=burst, saved=len(native_frames),
                  frames=[dict(file=f"native-frame-{i:03}.png", renderer_filename=path.name)
                          for i, path in enumerate(native_frames)]))
        write(dest / 'manifest.json', manifest)
        if control:
            control.close()
        pad(replay, '', hold=0)
        stop_game(process)
        if watchdog:
            watchdog.close()
        if perf and perf.poll() is None:
            perf.terminate()
            try:
                perf.wait(timeout=3)
            except subprocess.TimeoutExpired:
                perf.kill()
                perf.wait()
        if manifest['status'] != 'captured':
            for log in (user / 'logs').glob('*/*.log'):
                shutil.copyfile(log, dest / ('failure-' + log.name))


def main():
    def interrupted(signum, frame):
        raise RuntimeError(f'Runner interrupted by signal {signum}')
    signal.signal(signal.SIGTERM, interrupted)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('name')
    p.add_argument('--root', default='/home/deck/Games/Killzone')
    p.add_argument('--seconds', type=int, default=30)
    p.add_argument('--warmup', type=int)
    p.add_argument('--scenario', type=Path)
    p.add_argument('--build', help='Deployed artifact SHA256; omit for current runtime')
    p.add_argument('--cache', choices=['warm', 'cold', 'seeded'], default='warm')
    p.add_argument('--cache-seed', help='Completed run name whose private caches are copied, never modified')
    p.add_argument('--max-temp', type=float, default=80)
    p.add_argument('--start-temp', type=float, default=65)
    p.add_argument('--resolution', choices=['540p', '720p', '800p'], default='720p')
    p.add_argument('--profile', choices=['none', 'cpu', 'gpu', 'tracy', 'renderdoc', 'syscalls', 'syscall-stacks'], default='none')
    p.add_argument('--env', action='append', default=[])
    a = p.parse_args()
    if not 10 <= a.seconds <= 600 or (a.warmup is not None and not 0 <= a.warmup <= 300):
        p.error('duration must be 10..600 seconds; warmup 0..300')
    if not 40 <= a.max_temp <= 80 or not 30 <= a.start_temp < a.max_temp:
        p.error('Temperature limit must be 40..80 C; start threshold must be lower')
    run(a)


if __name__ == '__main__':
    main()
