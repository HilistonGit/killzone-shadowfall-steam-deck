"""Join guest grain LUT observations by monotonic time. No GPU-content inference."""
from pathlib import Path
from statistics import median
import json
import sys


def analyze(text, origin):
    events = []
    for line in text.splitlines():
        if 'GrainDraw ' not in line and 'GrainLut ' not in line:
            continue
        tag, stamp, *data = line.split()
        if tag == 'GrainDraw':
            shader, target, mask, blend, tid = data
            if shader not in ('b2442128', 'f6e9c7fe'):
                raise ValueError('Unexpected grain shader')
            event = (shader, int(target,16), int(mask,16), int(blend), int(tid))
        elif tag == 'GrainLut':
            op, addr, n, digest, tile, pitch, tid = data
            if op not in ('owned','upload','bind') or len(digest)!=16:
                raise ValueError('Invalid LUT event')
            event = (op, int(addr,16), int(digest,16) if int(n)==512 else None)
        else:
            raise ValueError('Truncated grain log')
        events.append((int(stamp),event))
    pending, uploads, producers, rows = [], {}, [], []
    for ts, event in sorted(events,key=lambda e:e[0]):
        op,addr,value = event[:3]
        if op == 'bind':
            pending.append((ts,addr,value))
        elif op in ('upload','owned'):
            uploads[addr] = ts,value
        elif op == 'b2442128':
            match = 'ambiguous'
            lut = None
            if len(pending)==1:
                start,lut,h = pending[0]
                stamp,ref = uploads.get(lut,(None,None))
                match = ('unreadable' if h is None else 'unknown' if ref is None else
                         'same' if h==ref else 'different')
            producers.append(dict(at_s=round((ts-origin)/1e6,6), target=hex(addr),
                                  alpha=bool(value&8),blend=event[3], lut=hex(lut) if lut else None,
                                  binds=len(pending), comparison=match))
            pending.clear()
        else:
            rows.append(dict(composite_s=round((ts-origin)/1e6,6), producers=producers,
                             unpaired_binds=len(pending)))
            pending.clear()
            producers=[]
    if not rows:
        raise ValueError('Missing composite draws')
    return rows


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    origin = median(t['monotonic_ns']/1000-t['elapsed_s']*1e6
                    for t in json.loads((folder/'telemetry.json').read_bytes()))
    print(json.dumps(analyze((folder/'capture-errors.log').read_text(errors='replace'),origin)))

