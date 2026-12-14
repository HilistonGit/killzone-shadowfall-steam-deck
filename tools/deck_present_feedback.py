"""Observed presentation completion age: upper bound, NOT input latency."""
import argparse,json,re,statistics
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('run',type=Path);p.add_argument('--last-frames',type=int,default=600);a=p.parse_args()
s=(a.run/'capture-game.log').read_text(errors='replace')
head=(a.run/'runtime-game-head.log').read_text(errors='replace')
rows=[{'id':int(i),'result':int(r),'observed_age_ms':float(t),'pending':int(n)} for i,r,t,n in re.findall(r'Present feedback: id=(\d+) result=(-?\d+) completion_observed_ms=([\d.]+) pending=(\d+)',s)]
valid=[r for r in rows if r['result']==0];v=sorted(r['observed_age_ms'] for r in valid)
result={'boundary':'CPU before vkQueuePresentKHR to later zero-timeout poll observing vkWaitForPresentKHR success; upper bound, excludes input and may include polling delay. Not input-to-photon.','enabled':'Present feedback: enabled=1' in head,'actual_images':re.findall(r'Present swapchain: actual_images=(\d+)',head),'samples':len(valid),'errors':sum(r['result']!=0 for r in rows),'overflow':'Present feedback: overflow' in s}
if v:result.update(median_observed_ms=statistics.median(v),p95_observed_ms=v[min(len(v)-1,int(.95*len(v)))],max_observed_ms=max(v),max_pending=max(r['pending'] for r in valid))
settled=valid[-a.last_frames:] if a.last_frames>0 else valid
if settled:
 values=sorted(r['observed_age_ms'] for r in settled);result['tail_window']={'samples':len(values),'median_observed_ms':statistics.median(values),'p95_observed_ms':values[min(len(values)-1,int(.95*len(values)))],'max_observed_ms':max(values),'max_pending':max(r['pending'] for r in settled)}
(a.run/'present-feedback-review.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
