"""Rank capture-covered Tracy frames on the host and replay selected Present events on Deck."""
import csv
import json
import os
from pathlib import Path
import re
import shlex
import statistics
import subprocess
import sys


def host(base, args, **kwargs):
    prefix = ['wsl', '-d', 'KZSF-Build', '--exec'] if os.name == 'nt' else []
    return subprocess.run(prefix + args, cwd=base, check=True, **kwargs)


def rank(folder, base, count=2):
    capture, = folder.glob('*.rdc')
    trace = folder / 'trace.tracy'
    def rel(p):
        return p.relative_to(base).as_posix()
    scanner = base / 'killzone-shadowfall-pc/tools/deck_rdc_count.py'
    data = json.loads(host(base, ['python3', '-B', rel(scanner), rel(capture)],
                           capture_output=True).stdout)
    ticks = data['present_ticks']
    flips = int((folder / 'renderdoc.trigger.flips').read_text())
    if len(ticks) != flips or any(t is None for t in ticks) or any(a >= b for a,b in zip(ticks,ticks[1:])):
        raise ValueError('Incomplete or unordered RDC Present sequence')
    result = host(base, ['env', 'KZSF_TRACY_FRAMES=1', 'environment/profilers/tracy/tracy-frame-export',
                         rel(trace)], capture_output=True)
    frames = list(csv.DictReader(result.stdout.decode().splitlines()))
    ends = [int(row['end_ns']) for row in frames]
    # Match clock origins and ordinal offsets using the entire sequence of timestamps.
    # FrameMark follows Flip and can lag the Vulkan Present call substantially.
    candidates = []
    minimum = max(10, int(.9*len(ticks)))
    for shift in range(minimum-len(ticks), len(ends)-minimum+1):
        lo, hi = max(0,-shift), min(len(ticks),len(ends)-shift)
        deltas = [ends[i+shift]-ticks[i] for i in range(lo,hi)]
        origin = statistics.median(deltas)
        candidates.append((statistics.median(abs(x-origin) for x in deltas), shift, origin, lo, hi))
    candidates.sort()
    if len(candidates)<2 or candidates[0][0]>3e6 or candidates[1][0]<max(2e6,4*candidates[0][0]):
        raise ValueError('Ambiguous Tracy/RDC alignment; skipping extraction')
    error, shift, origin, lo, hi = candidates[0]
    rows = []
    for i in range(lo+1,hi):
        row = frames[i+shift]
        start,end = int(row['begin_ns']),int(row['end_ns'])
        rows.append(dict(present=i+1, begin_ns=start,end_ns=end,frame_ms=(end-start)/1e6,
                         present_interval_ms=(ticks[i]-ticks[i-1])/1e6,
                         mark_after_present_ms=(end-origin-ticks[i])/1e6))
    selected = []
    for metric in ('frame_ms', 'present_interval_ms'):
        for position, frame in enumerate(sorted(rows, key=lambda row: -row[metric])[:count], 1):
            if 'ranks' not in frame:
                frame['ranks'] = {}
                selected.append(frame)
            frame['ranks'][metric] = position
    # Compare each clock window independently. Nested or concurrent zones can overlap.
    cpu_windows = []
    for frame in selected:
        i = frame['present'] - 1
        cpu_windows.append((frame['begin_ns'], frame['end_ns'], frame.setdefault('cpu_overlaps', [])))
        cpu_windows.append((ticks[i-1] + origin, ticks[i] + origin,
                            frame.setdefault('present_cpu_overlaps', [])))
    with (folder/'tracy-zones.tmp').open('w',newline='') as out:
        host(base,['environment/profilers/tracy/tracy-csvexport','-u',rel(trace)],stdout=out)
    try:
        with (folder/'tracy-zones.tmp').open(newline='') as f:
            for zone in csv.DictReader(f):
                start=int(zone['ns_since_start'])
                end=start+int(zone['exec_time_ns'])
                for lo_ns, hi_ns, zones in cpu_windows:
                    if start >= hi_ns or end <= lo_ns:
                        continue
                    overlap=min(end,hi_ns)-max(start,lo_ns)
                    if overlap>10_000_000:
                        zones.append((overlap/1e6,zone['name'],zone['thread']))
                        zones.sort(reverse=True)
                        del zones[12:]
    finally:
        (folder/'tracy-zones.tmp').unlink(missing_ok=True)
    gpu_file = folder / 'tracy-gpu.csv'
    if not gpu_file.is_file():
        with gpu_file.open('wb') as out:
            host(base,['environment/profilers/tracy/tracy-csvexport','-g',rel(trace)],stdout=out)
    with gpu_file.open(newline='') as f:
        for frame in selected:
            f.seek(0)
            i = frame['present'] - 1
            windows = {
                'gpu_zone': (frame['begin_ns'], frame['end_ns']),
                'present_gpu_zone': (ticks[i-1] + origin, ticks[i] + origin),
            }
            spans = {key: [] for key in windows}
            for zone in csv.DictReader(f):
                t = int(zone['Time from start of program'])
                end = t + int(zone['GPU execution time'])
                for key, (lo_ns, hi_ns) in windows.items():
                    a, b = max(t, lo_ns), min(end, hi_ns)
                    if b > a:
                        spans[key].append((a, b))
            for key, intervals in spans.items():
                covered = 0
                previous_end = windows[key][0]
                for a, b in sorted(intervals):
                    covered += max(0, b - max(previous_end, a))
                    previous_end = max(previous_end, b)
                frame[key + '_union_ms'] = covered / 1e6
                frame[key + '_count'] = len(intervals)
    for frame in selected:
        start,end=frame['begin_ns']-origin,frame['end_ns']-origin
        frame['rdc_long_calls'] = sorted(
            [(min(end,t+dt)-max(start,t),dt,chunk) for calls in data['longest_calls'].values()
             for dt,chunk,t in calls if min(end,t+dt)>max(start,t)],reverse=True)[:8]
    # The RDC may continue after the final Tracy mark. Rank every measured
    # Present interval and retain edge frames even without a matched Tracy frame.
    all_present = sorted(range(1, len(ticks)), key=lambda i: ticks[i-1] - ticks[i])
    for frame in selected:
        frame['ranks'].pop('present_interval_ms', None)
    selected = [frame for frame in selected if frame['ranks'] or frame['present']-1 in all_present[:count]]
    for position, i in enumerate(all_present[:count], 1):
        frame = next((item for item in selected if item['present'] == i+1), None)
        if frame is None:
            frame = dict(present=i+1, present_interval_ms=(ticks[i]-ticks[i-1])/1e6,
                         tracy_frame_matched=False, ranks={})
            selected.append(frame)
        frame['ranks']['present_interval_ms'] = position
    for frame in selected:
        i = frame['present'] - 1
        frame['present_begin_ns'] = ticks[i - 1]
        frame['present_end_ns'] = ticks[i]
        overlaps = []
        for calls in data['longest_calls'].values():
            for duration, chunk, start in calls:
                overlap = min(ticks[i], start + duration) - max(ticks[i - 1], start)
                if overlap > 0:
                    overlaps.append(dict(chunk=chunk, duration_ns=duration, overlap_ns=overlap))
        frame['present_rdc_long_calls'] = sorted(
            overlaps, key=lambda call: call['overlap_ns'], reverse=True)[:8]
    report=dict(presents=len(ticks),first_ranked=lo+2,last_ranked=hi,
                alignment_median_error_ms=error/1e6,shift=shift,selected=selected)
    (folder/'slow-frames.json').write_text(json.dumps(report,indent=2))
    return report


def verify_present(log, expected):
    counts = re.findall(r"^Present events: (\d+)$", log, re.MULTILINE)
    events = re.findall(r"^Present event (\d+): 0$", log, re.MULTILINE)
    if counts != [str(expected)] or len(events) != 1:
        raise ValueError(f"Replay log does not confirm Present {expected}")
    return int(events[0])


def extract(ssh, sftp, root, folder, base, report):
    from PIL import Image
    import hashlib
    def run(cmd):
        _,out,err=ssh.exec_command(cmd)
        result=out.read()
        if out.channel.recv_exit_status():
            raise RuntimeError(err.read().decode(errors='replace') or cmd)
        return result.decode().strip()
    remote=root+'/bench/runs/'+folder.name
    capture, = folder.glob('*.rdc')
    q=shlex.quote
    for name in ('librenderdoc-readback.so','deck-renderdoc-replay-select','deck_replay_guard.py'):
        src=base/'environment/profilers'/name
        if name.endswith('.py'):
            src=Path(__file__).with_name(name)
        dst=root+'/profilers/'+name
        digest=hashlib.sha256(src.read_bytes()).hexdigest()
        if run('sha256sum '+q(dst)+' 2>/dev/null || true').split()[:1]!=[digest]:
            sftp.put(str(src),dst+'.upload')
            sftp.chmod(dst+'.upload',0o755)
            run('mv -- '+q(dst+'.upload')+' '+q(dst))
    for frame in report['selected']:
        n=frame['present']
        stem=f'slow-present-{n}'
        args=['systemd-run','--user','--wait','--pipe','--collect','-p','MemoryMax=6G',
              '-p','MemorySwapMax=512M','-p','RuntimeMaxSec=300','python3','-B',
              root+'/profilers/deck_replay_guard.py','env',
              'LD_PRELOAD='+root+'/profilers/librenderdoc-readback.so',
              'KZSF_RDOC_STREAM_MEMORY=1','KZSF_READBACK_PRESENT='+str(n),
              'KZSF_REPLAY_BACKING_DIR='+root+'/bench',
              root+'/profilers/deck-renderdoc-replay-select',
              remote+'/'+capture.name,remote+'/'+stem+'.png',str(n)]
        try:
            run(shlex.join(args)+' >'+q(remote+'/'+stem+'.log')+' 2>&1')
        finally:
            sftp.get(remote+'/'+stem+'.log',str(folder/(stem+'.log')))
        verify_present((folder/(stem+'.log')).read_text(), n)
        sftp.get(remote+'/'+stem+'.png',str(folder/(stem+'.png.part')))
        with Image.open(folder/(stem+'.png.part')) as im:
            im.load()
            if im.format!='PNG': raise ValueError('Invalid replay output')
        (folder/(stem+'.png.part')).replace(folder/(stem+'.png'))
