"""Join main-thread perf instruction samples to unambiguous guest camera-to-submit windows."""
from bisect import bisect_left
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median
import sys
from deck_frame_phases import phases


def samples(script,pid):
    rows=[]
    for line in script.splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        m=re.fullmatch(r'\s*gow3-probe\s+(\d+)\s+(\d+)\.(\d{6}):\s+([0-9a-fA-F]+)\s+(.+) \((.+)\)\s*',line)
        if not m or int(m[1])!=pid:
            raise ValueError('Unexpected main thread sample: '+line[:80])
        rows.append((int(m[2])*1000000+int(m[3]),int(m[4],16),Path(m[6]).name,m[5]))
    if not rows or any(a[0]>b[0] for a,b in zip(rows,rows[1:])):
        raise ValueError('No samples or nonmonotone perf clock')
    return rows


def join(windows,rows,origin):
    stamps=[v[0] for v in rows]
    groups={}
    for camera,submit,flip_us in windows:
        if camera<stamps[0] or submit>stamps[-1]:
            continue
        part=rows[bisect_left(stamps,camera):bisect_left(stamps,submit)]
        ms=(submit-camera)/1000
        key='long' if ms>=15 else 'normal' if ms<=6 else 'middle'
        group=groups.setdefault(key,dict(frames=0,samples=0,ms=0,modules=Counter(),
                                         pages=Counter(),symbols=Counter(),peaks=[]))
        group['frames']+=1
        group['samples']+=len(part)
        group['ms']+=ms
        ips=Counter()
        for stamp,ip,module,symbol in part:
            group['modules'][module]+=1
            group['pages'][hex(ip & ~4095)]+=1
            group['symbols'][symbol]+=1
            ips[hex(ip)]+=1
        group['peaks'].append(dict(at_s=round((camera-origin)/1e6,6),to_submit_ms=ms,
                                   frame_ms=flip_us/1000,samples=len(part),ips=ips.most_common(40)))
    if not groups:
        raise ValueError('No camera interval covered by perf')
    for group in groups.values():
        group['peaks']=sorted(group['peaks'],key=lambda x:-x['to_submit_ms'])[:4]
        for k in ('modules','pages','symbols'):
            group[k]=group[k].most_common(10)
    return groups


if __name__=='__main__':
    d=Path(sys.argv[1])
    origin=median(r['monotonic_ns']/1000-r['elapsed_s']*1e6
                  for r in json.loads((d/'telemetry.json').read_bytes()))
    windows=[]
    phases((d/'capture-game.log').read_text(errors='replace'),
           (d/'capture-errors.log').read_text(errors='replace'),
           origin+float(sys.argv[2])*1e6,origin+float(sys.argv[3])*1e6,windows=windows)
    rows=samples((d/'perf-ip.txt').read_text(errors='replace'),
                 json.loads((d/'manifest.json').read_bytes())['pid'])
    print(json.dumps(join(windows,rows,origin)))

