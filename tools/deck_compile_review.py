"""Compare repeated cold shader/pipeline runs. Never launches or promotes a build."""
import argparse,collections,json,re,statistics
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('suite',type=Path);p.add_argument('--switch',default='GOW3_PIPELINE_MISS_DRIVER_CACHE');p.add_argument('--cache-state',choices=['cold','seeded','warm']);a=p.parse_args()
pattern=re.compile(r'\[compile-stage\] kind=(\S+) key=(\S+) stage=(\S+) ms=([\d.]+)')
def stages(path):
 out=collections.defaultdict(list)
 if path.exists():
  for line in path.read_text(errors='replace').splitlines():
   m=pattern.search(line)
   if m:out[m[3]].append({'key':m[2],'ms':float(m[4])})
 return out
def stage_summary(s):
 return {k:dict(count=len(v),total_ms=round(sum(x['ms'] for x in v),3),max_ms=max(x['ms'] for x in v),over_100ms=sum(x['ms']>=100 for x in v)) for k,v in s.items()}
rows=[];reference=None;driver_groups=collections.defaultdict(lambda:collections.defaultdict(list))
keys=('snapshot_sha256','resolution','settings_sha256','frame_generation','cache_state','route','duration_s','warmup_s','capture_tool_sha256','power_state','gpu_clock_policy','runtime_probe_sha256','build_sha256')
for f in sorted(a.suite.glob('*/manifest.json')):
 m=json.loads(f.read_text())
 if a.cache_state and m.get('cache_state')!=a.cache_state:continue
 assert m['status']=='captured',f
 assert m['flight_verified'] and m['power_state_stable'],f
 mode=m['overrides'][a.switch];assert mode in ('0','1')
 if reference:
  assert all(m.get(k)==reference.get(k) for k in keys),'Unmatched conditions'
  differences={k for k in m['overrides'].keys()|reference['overrides'].keys() if m['overrides'].get(k)!=reference['overrides'].get(k)}
  assert differences<= {a.switch},differences
 else:reference=m
 d=f.parent;s=stages(d/'compile-stages.log');flight=stages(d/'capture-errors.log')
 for stage in ('driver_compile','driver_gpl'):
  for x in s.get(stage,[]):driver_groups[mode][x['key']].append(x['ms'])
 samples=json.loads((d/'telemetry.json').read_text())
 telemetry={}
 for name in ('gpu_busy_pct','gpu_clock_mhz','gpu_temp_c','apu_power_w','VmRSS_mib','VmSwap_mib'):
  values=[x[name] for x in samples if isinstance(x.get(name),(int,float))]
  if values:telemetry[name]=dict(mean=statistics.mean(values),max=max(values))
 errors=[]
 for logname in ('runtime-game-head.log','capture-game.log','capture-errors.log'):
  for line in (d/logname).read_text(errors='replace').splitlines() if (d/logname).exists() else []:
   if any(word in line for word in ('GPL creation failed','Failed to create graphics pipeline','Failed to compile SPIR-V','compilation failed:','capture failed:')):errors.append(line)

 metrics=json.loads((d/'metrics.json').read_text())
 rows.append(dict(run=d.name,mode=mode,metrics=metrics,telemetry=telemetry,native_errors=errors,cache_seed=m.get('cache_seed'),all_stages=stage_summary(s),flight_stages=stage_summary(flight)))
matched=[]
for key in driver_groups['0'].keys() & driver_groups['1'].keys():
 av=statistics.median(driver_groups['0'][key]);bv=statistics.median(driver_groups['1'][key])
 matched.append(dict(key=key,A_ms=av,B_ms=bv,delta_ms=bv-av))
matched.sort(key=lambda v:v['A_ms'],reverse=True)
report=dict(conditions_matched=True,runs=rows,matched_driver_keys=matched,limitations=['Only stages >=1 ms are logged; missing keys are not counted as cache hits.','Cold camera flight is a compilation stress test, not a reproduction of the full player route.','No physical input-to-photon measurement; identical game executable and queue configuration verified.','Screenshots require separate visual inspection.'],automatic_promotion=False)
(a.suite/('compile-review'+('-'+a.cache_state if a.cache_state else '')+'.json')).write_text(json.dumps(report,indent=2)+'\n')
for r in rows:
 print(r['mode'],r['run'],json.dumps(r['metrics']),{k:v for k,v in r['flight_stages'].items() if k in ('driver_compile','driver_gpl')})
print('Most expensive matched pipelines:',json.dumps(matched[:12]))
