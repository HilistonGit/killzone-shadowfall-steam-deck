"""Join observed label allocations and slow reads. Compare numeric addresses, not labels by name."""
from pathlib import Path
import json
import re
import sys
from statistics import median
from deck_readback_timeline import analyze


def pages(log, candidate):
    hits = re.findall(r'^TimerPage base=(0x[0-9a-f]+) size=512 reserved=(\d+) aligned=1$',log,re.M)
    if not hits or len(hits)!=log.count('TimerPage '):
        raise ValueError('Missing, failed or misaligned label allocation')
    result=set()
    for base,size in hits:
        if int(base,16)%4096 or int(size)!=(8192 if candidate else 4528):
            raise ValueError('Unexpected label reservation')
        result.add(int(base,16)+4096)
    return result


def summarize(rows, tracked):
    totals={}
    for r in rows:
        if not r['main'] or not r['padded_bytes']:
            continue
        if r['ranges'] is None:
            raise ValueError('Readback trace missing source information')
        addr=int(r['address'],16)
        page=addr&~4095
        src=int(r['first_address'],16)
        if page not in tracked:
            kind='outside'
        elif r['ranges']!=1:
            kind='multiple'
        elif src==page and r['first_bytes']==8:
            kind='timer_tail' if addr-page>=432 else 'timer_inside'
        else:
            kind='other'
        v=totals.setdefault(kind,dict(count=0,slow=0,finish_ms=0,sites={}))
        v['count']+=1
        v['slow']+=int((r['frame_ms'] or 0)>50)
        v['finish_ms']=round(v['finish_ms']+r['finish_ms'],3)
        v['sites'][r['site']]=v['sites'].get(r['site'],0)+1
    return totals


if __name__=='__main__':
    folder=Path(sys.argv[1])
    m=json.loads((folder/'manifest.json').read_bytes())
    tracked=pages((folder/'timer-page.log').read_text(),m['overrides'].get('KZSF_ISOLATE_TIMER_PAGE')=='1')
    origin=median(t['monotonic_ns']/1000-t['elapsed_s']*1e6
                  for t in json.loads((folder/'telemetry.json').read_bytes()))
    rows=analyze((folder/'capture-game.log').read_text(errors='replace'),
                 (folder/'capture-errors.log').read_text(errors='replace'),m['pid'],origin,
                 *map(float,sys.argv[2:4]))
    print(json.dumps(summarize(rows,tracked)))

