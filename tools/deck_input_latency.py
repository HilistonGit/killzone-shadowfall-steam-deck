"""Measure scripted stick read -> camera response frame -> observed presentation.
Camera response uses OnDisplayPass. Separate guest fields measure horizontal turn at the game transform.
Only matched display addresses/ticks are used. A camera threshold adds response delay;
completion is a polling interval, not a photon timestamp. Missing matches fail closed.
"""
import argparse,json,math,re,statistics,bisect
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('run',type=Path);a=p.parse_args()
s='\n'.join((a.run/n).read_text(errors='replace') for n in ['capture-game.log','capture-errors.log'])
inputs=[dict(t=int(t),rx=int(rx)) for t,rx in re.findall(r'LatencyInput seq=\d+ ts_us=(\d+) buttons=\d+ lx=\d+ ly=\d+ rx=(\d+) ry=\d+',s)]
poses=[]
for t,address,raw in re.findall(r'LatencyPose ts_us=(\d+) address=([0-9a-f]+) matrix=([^\r\n]+)',s):
 try:
  m=list(map(float,raw.split(',')))
  if len(m)!=12 or not all(math.isfinite(v) for v in m):continue
  poses.append(dict(t=int(t),address=address,forward=[m[2],m[6],m[10]],right=[m[0],m[4],m[8]]))
 except ValueError:pass
poses.sort(key=lambda x:x['t']);times=[x['t'] for x in poses]
frames=[dict(t=int(t),address=address,tick=int(tick)) for t,address,tick in re.findall(r'LatencyFrame ts_us=(\d+) address=([0-9a-f]+) tick=(\d+)',s)]
presents={int(tick):dict(address=address,result=int(result),after=int(after),observed=int(observed)) for tick,address,result,after,observed in re.findall(r'LatencyPresent id=\d+ tick=(\d+) address=([0-9a-f]+) result=(-?\d+) after_us=(\d+) observed_us=(\d+)',s)}
links={};ambiguous=set()
for f in frames:
 i=bisect.bisect_right(times,f['t'])-1
 while i>=0 and poses[i]['address']!=f['address']:i-=1
 v=presents.get(f['tick'])
 if i<0 or not v or v['result'] or v['address']!=f['address'] or v['observed']<f['t']:continue
 if i in links:ambiguous.add(i)
 links[i]=dict(frame=f,present=v)
for i in ambiguous:links.pop(i,None)
def delta(a,b):
 return math.degrees(math.atan2(sum(x*y for x,y in zip(a['forward'],b['right'])),sum(x*y for x,y in zip(a['forward'],b['forward']))))
pulses=[];last=None
for v in sorted(inputs,key=lambda x:x['t']):
 if v['rx'] in (0,255) and last not in (0,255):pulses.append(v)
 last=v['rx']
from deck_guest_response import guest_samples, response
guest=guest_samples(s)
results=[]
for v in pulses:
 t=v['t'];before=[x for x in poses if t-500000<=x['t']<t]
 r={'input_us':t,'rx':v['rx'],'guest':response(guest,t,v['rx'])};results.append(r)
 if len(before)<5:r['rejected']='Insufficient pre-input camera samples';continue
 base=before[-1];noise=max(abs(delta(x,base)) for x in before);threshold=max(.1,3*noise);r.update(threshold_deg=threshold,baseline_noise_deg=noise)
 if threshold>1:r['rejected']='Camera not settled before input';continue
 candidates=[i for i,x in enumerate(poses) if t<=x['t']<=t+1000000]
 if candidates:
  first = poses[candidates[0]]
  direction = 1 if v['rx'] == 255 else -1
  r['first_renderer_sample_ms'] = (first['t'] - t) / 1000
  r['first_renderer_turn_commanded_deg'] = direction * delta(first, base)
 # Fixed-angle response is comparable even when the adaptive noise threshold differs.
 direction = 1 if v['rx'] == 255 else -1
 for i in candidates:
  if i+1>=len(poses) or poses[i+1]['t']>t+300000:
   break
  if all(direction*delta(pose,base)>=5 for pose in poses[i:i+2]):
   r['five_degree_response_ms']=(poses[i]['t']-t)/1000
   break
 found=None
 for i in candidates:
  if i+1>=len(poses):continue
  d=delta(poses[i],base);d2=delta(poses[i+1],base)
  if abs(d)>threshold and abs(d2)>threshold and d*d2>0:found=i;break
 if found is None:r['rejected']='No sustained camera response';continue
 pose = poses[found]
 r.update(pose_us=pose['t'], address=pose['address'], camera_response_ms=(pose['t']-t)/1000,
          response_in_commanded_direction=(d > 0) == (v['rx'] == 255))
 if found not in links:r['rejected']='Response frame has no unique display/present link';continue
 link=links[found];q=link['present'];r.update(tick=link['frame']['tick'],completion_after_ms=(q['after']-t)/1000,completion_observed_ms=(q['observed']-t)/1000)
valid=[r for r in results if 'rejected' not in r]
out={'limits':__doc__,'input_samples':len(inputs),'poses':len(poses),'frames':len(frames),'presents':len(presents),'uniquely_linked_poses':len(links),'ambiguous_poses':len(ambiguous),'pulses':results,'valid_pulses':len(valid)}
directional_responses = [r['camera_response_ms'] for r in results if r.get('response_in_commanded_direction')]
out['directional_camera_pulses'] = len(directional_responses)
if directional_responses:
 out['directional_camera_median_ms'] = statistics.median(directional_responses)
if valid:out['medians']={k:statistics.median(r[k] for r in valid) for k in ['camera_response_ms','completion_after_ms','completion_observed_ms']}
(a.run/'input-camera-latency-review.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))

