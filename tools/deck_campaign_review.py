"""One result per requested chapter, including failed or cinematic-only attempts."""
import argparse,collections,json,re
from pathlib import Path
from deck_pacing_report import read_frames
from benchmark import summarize
p=argparse.ArgumentParser();p.add_argument('suite',type=Path);a=p.parse_args()
plan=json.loads((a.suite/'plan.json').read_text());rows=[]
for spec in plan['runs']:
 d=a.suite/spec['name'];mfile=d/'manifest.json'
 row=dict(run=spec['name'],level=spec.get('level'),status='not-collected',gameplay_verified=False)
 if not mfile.exists():rows.append(row);continue
 m=json.loads(mfile.read_text());row.update(status=m['status'],error=m.get('error'),flight_verified=m.get('flight_verified',False),level_asset_identity=m.get('level_asset_identity',[]))
 if (d/'frames.csv').exists():row['frames']=summarize([ms for t,ms in read_frames(d/'frames.csv')])
 if (d/'telemetry-summary.json').exists():row['telemetry']=json.loads((d/'telemetry-summary.json').read_text())
 log=(d/'capture-game.log').read_text(errors='replace') if (d/'capture-game.log').exists() else ''
 row['runtime_shader_wait_ms']=list(map(int,re.findall(r'Shaders: waited (\d+) ms',log)))
 row['frame_stats_compile_events']=[dict(compiles=int(n),sync_ms=float(ms)) for n,ms in re.findall(r'(\d+) shader/pipeline compiles,.*?sync wait ([\d.]+) ms',log)]
 row['streaming_stalls']=[b[:2600] for b in re.findall(r'Stall:.*?(?=Stall:|Frame stats:|\Z)',log,re.S)]
 stages=collections.defaultdict(list)
 path=d/'capture-errors.log'
 if path.exists():
  for kind,key,stage,ms in re.findall(r'\[compile-stage\] kind=(\S+) key=(\S+) stage=(\S+) ms=([\d.]+)',path.read_text(errors='replace')):stages[stage].append(float(ms))
 row['compile_stages_ge_1ms']={k:dict(events=len(v),sum_ms=sum(v),max_ms=max(v)) for k,v in stages.items()}
 for name in ('shader-recipe-delta.json','world-camera-proof.json','level-identity.json'):
  if (d/name).exists():row[name.removesuffix('.json')]=json.loads((d/name).read_text())
 row['images']=[str(x.resolve()) for x in sorted(d.glob('*.png')) if x.name in ('before.png','after.png') or x.name.startswith('setup-')]
 review=d/'scene-review.json'
 if review.exists():
  row['scene_review']=json.loads(review.read_text());row['gameplay_verified']=bool(row['scene_review'].get('gameplay_verified'))
  if row['scene_review'].get('rejected'):row['status']='invalid-scene'
 rows.append(row)
result=dict(requested_levels=len(rows),terminal_runs=sum(r['status'] in ('captured','failed') for r in rows),gameplay_verified=sum(r['gameplay_verified'] for r in rows),runs=rows,limits=['Selected checkpoints per chapter; not all internal sections, battles or shader variants.','Failed/missing/cinematic runs never count as gameplay coverage.','Compile stage log only includes stages >=1 ms; sums overlap and are not frame wall time.','No cross-level A/B comparison.'])
(a.suite/'campaign-review.json').write_text(json.dumps(result,indent=2)+'\n')
for r in rows:print(r['level'],r['status'],{k:round(v,2) for k,v in r.get('frames',{}).items() if k in ('average_fps','p99_ms','max_ms')},r.get('compile_stages_ge_1ms',{}).get('driver_gpl',{}))
