"""Review same-route A/B captures; no cross-level averaging or automatic promotion."""
import argparse,collections,json,re,statistics
from pathlib import Path
from deck_pacing_report import read_frames
from benchmark import summarize
from deck_retention import pin
p=argparse.ArgumentParser();p.add_argument('suite',type=Path);p.add_argument('--switch',required=True);a=p.parse_args()
groups=collections.defaultdict(list)
keys=('snapshot_sha256','resolution','settings_sha256','frame_generation','cache_state','route','duration_s','warmup_s','capture_tool_sha256','power_state','gpu_clock_policy','runtime_probe_sha256','build_sha256')
for f in sorted(a.suite.glob('*/manifest.json')):
 m=json.loads(f.read_text());assert m['status']=='captured',f
 assert m['profile']=='none' and m['power_state_stable'],f
 if m['route'].get('flight_validation'):assert m['flight_verified'],f
 d=f.parent;log=(d/'capture-game.log').read_text(errors='replace');frames=read_frames(d/'frames.csv')
 poll=[tuple(map(int,x)) for x in re.findall(r'Constant ring polls: requests (\d+), driver queries (\d+), empty skips (\d+), unsubmitted skips (\d+)',log)]
 sums=[sum(row[i] for row in poll) for i in range(4)]
 tele=json.loads((d/'telemetry-summary.json').read_text())
 row=dict(run=d.name,mode=m['overrides'][a.switch],frames=summarize([ms for t,ms in frames]),after10s=summarize([ms for t,ms in frames if t>=10]),poll_stats=dict(zip(['requests','driver_queries','empty_skips','unsubmitted_skips'],sums)),telemetry=tele,shader_waits_ms=[int(x) for x in re.findall(r'Shaders: waited (\d+) ms',log)],images=[str(d/'before.png'),str(d/'after.png')])
 errors=[]
 for logname in ('capture-game.log','capture-errors.log','launcher.log'):
  path=d/logname
  if path.exists():
   errors += [line for line in path.read_text(errors='replace').splitlines() if any(x in line for x in ('VK_ERROR_DEVICE_LOST','Segmentation fault','Assertion failed','Failed to create graphics pipeline'))]
 row['native_errors']=errors
 row['max_temperature_c']=max(json.loads(line)['max_sensor_c'] for line in (d/'thermal.jsonl').read_text().splitlines())
 assert not errors,(d,errors[:3])
 pin(d,'multilevel-ab-review.json')
 groups[m['route']['id']].append((m,row))
result=[]
for route,items in groups.items():
 assert {r['mode'] for m,r in items}=={'0','1'},route
 ref=items[0][0]
 for m,r in items:
  mismatch={k for k in keys if m.get(k)!=ref.get(k)};assert not mismatch,(route,mismatch)
  diff={k for k in m['overrides'].keys()|ref['overrides'].keys() if m['overrides'].get(k)!=ref['overrides'].get(k)};assert diff<={a.switch},diff
  print(route,r['mode'],{k:round(r['frames'][k],3) for k in ['average_fps','p99_ms','max_ms','over_50ms_count']},r['poll_stats'])
 result.append(dict(route=route,conditions_matched=True,runs=[r for m,r in items]))
assert len(result)>=2,'Multilevel review requires at least two levels'
report=dict(switch=a.switch,levels=result,automatic_promotion=False,limitations=['Warm cache can still encounter new shaders; review misses and repeat in reverse order.','Dynamic actors and camera motion need image review; matching input is not proof of identical workload.','Five-second counters may straddle capture boundaries.','No physical input-to-photon measurement; queue and input settings are checked, not latency itself.'])
(a.suite/'multilevel-ab-review.json').write_text(json.dumps(report,indent=2)+'\n')
