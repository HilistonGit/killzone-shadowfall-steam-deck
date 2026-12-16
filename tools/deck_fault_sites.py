"""Identify the mapping and nearest port caller in perf minor-faults:u samples."""
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median
import sys


def parse(maps, trace, origin, lo, hi, names):
    intervals = []
    for line in maps.splitlines():
        p = line.split(None,5)
        if len(p)<5:
            continue
        a,b = (int(s,16) for s in p[0].split('-'))
        intervals.append((a,b,int(p[2],16),p[5] if len(p)==6 else 'anonymous'))
    def lookup(addr):
        for a,b,off,name in intervals:
            if a<=addr<b:
                return Path(name).name,addr-a+off
        return 'unmapped-at-start',None
    groups = Counter()
    seen = 0
    for block in re.split(r'\n[ \t]*\n',trace.strip()):
        m = re.match(r'\s*(\d+)\s+(\d+\.\d+):\s+([0-9a-f]+)\b',block)
        if not m:
            continue
        seen += 1
        if not lo<=float(m[2])-origin<hi:
            continue
        thread = names.get(int(m[1]),'unknown')
        mapped,_ = lookup(int(m[3],16))
        stack = [lookup(int(a,16)) for a in re.findall(r'^\s*([0-9a-f]+)\s+[^\n]+',block.split('\n',1)[-1],re.M)]
        caller = next((hex(offset) for name,offset in stack if name=='libgow3gpu.so'),None)
        leaf = stack[0] if stack else ('missing',None)
        groups[thread,mapped,leaf[0],hex(leaf[1]) if leaf[1] is not None else None,caller]+=1
    if not seen:
        raise ValueError('No valid samples')
    return dict(records=seen,selected=sum(groups.values()),groups=groups.most_common())


if __name__=='__main__':
    d=Path(sys.argv[1])
    telemetry=json.loads((d/'telemetry.json').read_bytes())
    origin=median(x['monotonic_ns']/1e9-x['elapsed_s'] for x in telemetry)
    names={t['tid']:t['name'] for x in telemetry for t in x['threads']}
    print(json.dumps(parse((d/'minor-maps.txt').read_text(),(d/'minor.txt').read_text(errors='replace'),
                           origin,float(sys.argv[2]),float(sys.argv[3]),names)))
