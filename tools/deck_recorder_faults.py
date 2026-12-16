"""Sample only named automated probe runs, never launch a game or alter settings."""
from pathlib import Path
import json
import re
import subprocess
import sys
import time


def target(manifest, build, card):
    r = manifest.get('route', {})
    return (manifest.get('status') == 'starting' and not manifest.get('interactive', True)
            and manifest.get('temperature_limit_c') == 80 and manifest.get('profile') == 'cpu'
            and manifest.get('build_sha256') == build and manifest.get('resolution') == '720p'
            and manifest.get('overrides', {}).get('GOW3_BENCH_SURVIVAL') == '1'
            and (r.get('requested_chapter'),r.get('requested_checkpoint')) == (int(card[:2]),int(card[2:]))
            and r.get('settings',{}).get('lod_distance') == '50')


def sample(root, prefix, build, card):
    exe = root/'builds'/build/'squashfs-root/usr/share/kzsf/bin/gow3-probe'
    names = re.compile(re.escape(prefix)+r'(?:-1)*-'+card+'-readback')
    timeout = time.monotonic()+5400
    while time.monotonic()<timeout:
        for folder in (root/'runs').glob(prefix+'*-'+card+'-readback'):
            marker = folder/'flight.start'
            if not names.fullmatch(folder.name) or not marker.is_file():
                continue
            age = time.monotonic()-float(marker.read_text())
            if not 102 <= age <= 112 or (folder/'minor.data').exists():
                continue
            manifest = json.loads((folder/'manifest.json').read_bytes())
            if not target(manifest,build,card):
                continue
            processes = subprocess.check_output(['pgrep','-x','gow3-probe'],text=True).split()
            if len(processes)!=1:
                raise RuntimeError('No unique game process')
            proc = Path('/proc')/processes[0]
            if (proc/'exe').resolve() != exe.resolve():
                raise RuntimeError('Unexpected executable')
            threads = {}
            for task in (proc/'task').iterdir():
                name = (task/'comm').read_text().strip()
                if name in ('gow3:DrawRec','shadPS4:GpuComm'):
                    if name in threads:
                        raise RuntimeError('Ambiguous thread')
                    threads[name] = task.name
            if len(threads)!=2:
                raise RuntimeError('Missing recorder')
            (folder/'minor-maps.txt').write_text((proc/'maps').read_text())
            print(folder.name, threads, age, flush=True)
            with (folder/'minor-perf.log').open('x') as out:
                subprocess.run(['perf','record','-e','minor-faults:u','-c','128','-d',
                                '--clockid','mono','--no-inherit','--call-graph','fp',
                                '-t',','.join(threads.values()),'-o',str(folder/'minor.data'),
                                '--','sleep','26'],stdout=out,stderr=out,check=True)
            with (folder/'minor.txt').open('x') as out:
                subprocess.run(['perf','script','-i',str(folder/'minor.data'),'-F',
                                'tid,time,addr,ip,sym,dso'],stdout=out,check=True)
            print(folder.name,'finished',(folder/'minor.txt').stat().st_size,flush=True)
            return
        time.sleep(3)
    raise RuntimeError('No matching diagnostic window')


if __name__ == '__main__':
    base,prefix,build,card=sys.argv[1:]
    if not (re.fullmatch(r'platform-\d{4}-\d{6}',prefix) and re.fullmatch('[a-f0-9]{64}',build)
            and card in ('0401','0701')):
        raise ValueError('Require diagnostic platform ID, SHA256 and scene')
    sample(Path(base),prefix,build,card)
