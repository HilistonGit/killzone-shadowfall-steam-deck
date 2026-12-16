"""Short main-thread user-mode stacks for the automated Maintenance comparison."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time


def eligible(m, build, arm):
    r = m.get('route', {})
    e = m.get('overrides', {})
    section = 'Section_Maintenance' if arm in ('2b', '3b') else None
    return (arm in ('1a','2b','3b','4a') and m.get('status') == 'starting'
            and m.get('interactive') is False and m.get('temperature_limit_c') == 80
            and m.get('profile') == 'none' and m.get('build_sha256') == build
            and m.get('resolution') == '720p' and e.get('GOW3_BENCH_SURVIVAL') == '1'
            and (r.get('requested_chapter'), r.get('requested_checkpoint')) == (7,4)
            and r.get('settings', {}).get('lod_distance') == '50'
            and r.get('screenshots_s') == [10,15,47,56]
            and all(e.get(k) == section for k in ('GOW3_RETAIN_TRIPLET_LEVEL','GOW3_BORROW32_LEVEL')))


def record(root, folder, build):
    pids = subprocess.check_output(['pgrep','-x','gow3-probe'], text=True).split()
    if len(pids) != 1:
        raise RuntimeError('Expected one game')
    proc = Path('/proc')/pids[0]
    exe = root/'builds'/build/'squashfs-root/usr/share/kzsf/bin/gow3-probe'
    if (proc/'exe').resolve() != exe.resolve(strict=True):
        raise RuntimeError('Unexpected executable')
    (folder/'stall-maps.txt').write_bytes((proc/'maps').read_bytes())
    data = str(folder/'stall.data')
    with (folder/'stall-perf.log').open('x') as out:
        subprocess.run(['perf','record','-e','cycles:u','-F','497','--clockid','mono',
                        '--no-inherit','--call-graph','fp','-t',pids[0],'-o',data,
                        '--','sleep','21'], stdout=out, stderr=out, check=True, timeout=30)
    with (folder/'stall-stacks.txt').open('x') as out:
        subprocess.run(['perf','script','-i',data,'-F','tid,time,ip,sym,dso'],
                       stdout=out,check=True,timeout=12)


def watch(root, prefix, build):
    if not re.fullmatch('platform-[0-9]{4}-[0-9]{6}',prefix) or not re.fullmatch('[a-f0-9]{64}',build):
        raise ValueError('Invalid plan or image')
    pattern = re.compile(re.escape(prefix)+r'(?:-1)*-0704-clean-(1a|2b|3b|4a)')
    end = time.monotonic()+6*3600
    while time.monotonic()<end:
        active = root/'steam-suite-active.json'
        if active.is_file():
            try:
                name = Path(json.loads(active.read_bytes())['plan']).stem
            except (FileNotFoundError,json.JSONDecodeError):
                time.sleep(1)
                continue
            if re.fullmatch(re.escape(prefix)+r'(?:-1)*',name):
                for folder in (root/'runs').glob(name+'-0704-clean-??'):
                    match = pattern.fullmatch(folder.name)
                    marker = folder/'flight.start'
                    if not match or not marker.is_file() or (folder/'stall-perf.log').exists():
                        continue
                    stamp = marker.read_text().strip()
                    if not stamp or not 23 <= time.monotonic()-float(stamp) <= 26:
                        continue
                    m = json.loads((folder/'manifest.json').read_bytes())
                    if not eligible(m,build,match[1]):
                        raise ValueError('Unexpected test settings')
                    record(root,folder,build)
                    print(folder.name,flush=True)
                    if match[1]=='4a':
                        return
        time.sleep(1)
    raise RuntimeError('No complete comparison')


if __name__ == '__main__':
    watch(Path.home()/'Games/Killzone/bench',*sys.argv[1:])
