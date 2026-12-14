"""CPU handoff-age diagnostics; deliberately does not claim input-to-photon latency."""
import argparse,json,re,statistics
from pathlib import Path
from deck_pacing_report import analyze as pacing

def analyze(folder):
    folder=Path(folder);r=pacing(folder)
    samples=[tuple(map(float,m)) for m in re.findall(r'Present timing: ready_to_present_ms=([0-9.]+) present_cpu_ms=([0-9.]+)',(folder/'capture-game.log').read_text())]
    # Last logged frames avoid buffered startup lines. Compare stationary scenes only.
    samples=samples[-600:]
    def stats(values):
        values=sorted(values)
        return {'samples':len(values),'mean_ms':statistics.mean(values),'median_ms':statistics.median(values),'p99_ms':values[max(0,__import__('math').ceil(len(values)*.99)-1)],'max_ms':max(values)}
    r['handoff_timing']={'window':'last600 logged frame samples, stationary diagnostic only','not_measured':'physical input, GPU completion, compositor queue or display scanout','ready_to_present':stats([v[0] for v in samples]) if samples else None,'present_cpu':stats([v[1] for v in samples]) if samples else None}
    return r

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('runs',nargs='+');a.add_argument('--out',required=True);v=a.parse_args();results=[analyze(p) for p in v.runs];Path(v.out).write_text(json.dumps(results,indent=2))
    for r in results:print(r['run'],r['handoff_timing'],'Steam',r['steam_overlay']['all'])
