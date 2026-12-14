"""Inspect guest-camera and renderer traces; orientation matching never uses latest-read association."""
import argparse,bisect,itertools,json,math,re,statistics
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('run',type=Path);a=p.parse_args()
s='\n'.join((a.run/n).read_text(errors='replace') for n in ('capture-game.log','capture-errors.log'))
guest=[];render=[];malformed=0
def matrix(raw):
 global malformed
 try:return list(map(float,raw.split(',')))
 except ValueError:malformed+=1;return []
for t,view,raw in re.findall(r'LatencyGuestCamera seq=\d+ ts_us=(\d+) view=([0-9a-f]+) matrix=([^\r\n]+)',s):
 m=matrix(raw)
 if len(m)==16 and all(math.isfinite(x) for x in m):guest.append(dict(t=int(t),view=view,m=m))
for t,addr,raw in re.findall(r'LatencyPose ts_us=(\d+) address=([0-9a-f]+) matrix=([^\r\n]+)',s):
 m=matrix(raw)
 if len(m)==12 and all(math.isfinite(x) for x in m):render.append(dict(t=int(t),address=addr,m=m))
guest.sort(key=lambda v:v['t']);render.sort(key=lambda v:v['t']);gt=[v['t'] for v in guest]
# Find one fixed signed axis permutation using observed orientation matrices.
# Report mappings and residuals, not latency, until a constant mapping is validated.
map_scores=[]
for perm in itertools.permutations(range(3)):
 for signs in itertools.product((-1,1),repeat=3):
  errors=[]
  for r in render[::max(1,len(render)//100)]:
   candidates=guest[bisect.bisect_left(gt,r['t']-250000):bisect.bisect_right(gt,r['t'])]
   if not candidates:continue
   errors.append(min(max(abs(r['m'][row*4+c]-g['m'][perm[c]*4+row]*signs[c]) for row in range(3) for c in range(3)) for g in candidates))
  if errors:map_scores.append(dict(perm=perm,signs=signs,median_error=statistics.median(errors),max_error=max(errors)))
map_scores.sort(key=lambda x:x['median_error'])
out=dict(guest_samples=len(guest),renderer_samples=len(render),candidate_mappings=map_scores[:3],guest_example=guest[:1],renderer_example=render[:1])

if map_scores and map_scores[0]['median_error'] < 2e-5:
 mapping=map_scores[0];perm=mapping['perm'];signs=mapping['signs'];pairs=[];ambiguous=0;missing=0
 for r in render:
  candidates=guest[bisect.bisect_left(gt,r['t']-250000):bisect.bisect_right(gt,r['t'])]
  matches=[]
  for g in candidates:
   error=max(abs(r['m'][row*4+c]-g['m'][perm[c]*4+row]*signs[c]) for row in range(3) for c in range(3))
   position_error=max(abs(r['m'][row*4+3]-g['m'][12+row]) for row in range(3))
   if error<2e-5 and position_error<1e-3:matches.append((g,error))
  if len(matches)>1:ambiguous+=1;continue
  if not matches:missing+=1;continue
  g,error=matches[0]
  pairs.append(dict(guest_us=g['t'],render_us=r['t'],view=g['view'],address=r['address'],delay_ms=(r['t']-g['t'])/1000,error=error))
 out.update(unique_pairs=pairs,ambiguous_render_samples=ambiguous,unmatched_render_samples=missing)
 if pairs:out['guest_to_renderer_ms']={k:f([v['delay_ms'] for v in pairs]) for k,f in [('median',statistics.median),('min',min),('max',max)]}
else:out['rejected']='No verified fixed orientation mapping'


if 'unique_pairs' in out:
 by_render={v['render_us']:v for v in out['unique_pairs']}
 old=a.run/'input-camera-latency-review.json'
 if old.exists():
  responses=[]
  for pulse in json.loads(old.read_text())['pulses']:
   pair=by_render.get(pulse.get('pose_us'))
   if pair:
    responses.append(dict(input_us=pulse['input_us'],input_to_guest_ms=(pair['guest_us']-pulse['input_us'])/1000,guest_to_renderer_ms=pair['delay_ms'],input_to_renderer_ms=pulse['camera_response_ms']))
  out['pulse_stage_breakdown']=responses
  if responses:out['pulse_stage_medians_ms']={k:statistics.median(v[k] for v in responses) for k in ('input_to_guest_ms','guest_to_renderer_ms','input_to_renderer_ms')}
 # First scene constants consumption is a separate renderer stage. Match the
 # same orientation, rejecting repeated/ambiguous poses instead of taking latest.
 early=[]
 for t,raw in re.findall(r'LatencyRenderCamera ts_us=(\d+) matrix=([^\r\n]+)',s):
  m=matrix(raw)
  if len(m)==12 and all(math.isfinite(x) for x in m):early.append(dict(t=int(t),m=m))
 early.sort(key=lambda v:v['t']);et=[v['t'] for v in early];stages=[]
 rend={v['t']:v for v in render}
 for pair in out['unique_pairs']:
  r=rend[pair['render_us']]
  matches=[v for v in early[bisect.bisect_left(et,pair['guest_us']):bisect.bisect_right(et,r['t'])] if max(abs(v['m'][row*4+c]-r['m'][row*4+c]) for row in range(3) for c in range(3))<2e-5 and max(abs(v['m'][row*4+3]-r['m'][row*4+3]) for row in range(3))<1e-3]
  if len(matches)==1:
   e=matches[0];stages.append(dict(guest_us=pair['guest_us'],render_us=r['t'],early_us=e['t'],guest_to_early_ms=(e['t']-pair['guest_us'])/1000,early_to_display_pass_ms=(r['t']-e['t'])/1000))
 out['renderer_stage_pairs']=stages
 if stages:out['renderer_stage_medians_ms']={k:statistics.median(v[k] for v in stages) for k in ('guest_to_early_ms','early_to_display_pass_ms')}

out['malformed_matrix_records']=malformed
(a.run/'guest-camera-mapping.json').write_text(json.dumps(out,indent=2));print(json.dumps({k:v for k,v in out.items() if k not in ('unique_pairs','renderer_stage_pairs','pulse_stage_breakdown','guest_example','renderer_example')},indent=2))
