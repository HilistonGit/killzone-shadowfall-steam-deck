"""Compare engine CSV against Steam overlay CSV; preserve full and settled windows."""
import argparse,csv,json
from pathlib import Path
from benchmark import summarize

def read_frames(path):
    lines=Path(path).read_text().splitlines();i=next(i for i,l in enumerate(lines) if 'frametime' in l and 'elapsed' in l)
    return [(float(r['elapsed'])/1e9,float(r['frametime'])) for r in csv.DictReader(lines[i:])]

def analyze(folder):
    folder=Path(folder);result={'run':folder.name,'display':(folder/'gamescope-display.txt').read_text(),'clock_note':'Overlay autostarts after restart, game CSV starts separately. Settled5-25s windows are comparable for stationary scenes, not synchronized combat timelines.'}
    overlay=[p for p in (folder/'gamescope-raw').glob('*.csv') if 'summary' not in p.name]
    if len(overlay)!=1:raise ValueError('Expected one overlay CSV')
    for name,path in [('game',folder/'frames.csv'),('steam_overlay',overlay[0])]:
        rows=read_frames(path);result[name]={'all':summarize([v for t,v in rows]),'settled_5_25s':summarize([v for t,v in rows if 5<=t<25])}
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('runs',nargs='+');p.add_argument('--out',required=True);a=p.parse_args();results=[analyze(r) for r in a.runs];Path(a.out).write_text(json.dumps(results,indent=2))
    for r in results:
        m=r['steam_overlay']['settled_5_25s'];print(r['run'],{k:m[k] for k in ('average_fps','p99_ms','max_ms','frametime_stddev_ms','over_40ms_count','over_50ms_count')})
