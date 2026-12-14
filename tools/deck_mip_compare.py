"""Compare mip-preparation A/B suites after validating identical test conditions.

Usage: python -B tools/deck_mip_compare.py BASELINE_SUITE CANDIDATE_SUITE
Both paths are local collected evidence. Never launches a game or promotes a build.
"""
import argparse,json,subprocess,sys
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--allow-env',action='append',default=[],help='Explicit additional experimental environment variable');p.add_argument('baseline',type=Path);p.add_argument('candidate',type=Path);a=p.parse_args()
for folder in dict.fromkeys((a.baseline.resolve(),a.candidate.resolve())):
 for script in ('deck_mip_report.py','deck_streaming_report.py'):
  subprocess.run([sys.executable,'-B',str(Path(__file__).with_name(script)),str(folder)],check=True,stdout=subprocess.DEVNULL)
def load(folder,suffix):
 stats={r['run']:r for r in json.loads((folder/'streaming-reserve-review.json').read_text())['runs']}
 mips={r['run']:r for r in json.loads((folder/'mip-address-review.json').read_text())}
 result={}
 for path in sorted(folder.glob('*/manifest.json')):
  if not path.parent.name.endswith(suffix):continue
  m=json.loads(path.read_text());assert m['status']=='captured',path
  route=m['route']['id'];assert route not in result,'Use a single pair per route or an explicit repeat-analysis tool'
  result[route]=(m,stats[path.parent.name],mips[path.parent.name],path.parent)
 return result
controls=load(a.baseline,'-A');variants=load(a.candidate,'-B');pairs=[]
for route,(bm,bs,bmip,bpath) in variants.items():
 am,ast,amip,apath=controls[route]
 keys=('snapshot_sha256','resolution','settings_sha256','frame_generation','cache_state','route','duration_s','warmup_s','capture_tool_sha256','power_state','gpu_clock_policy','runtime_probe_sha256')
 mismatch={k:[am.get(k),bm.get(k)] for k in keys if am.get(k)!=bm.get(k)}
 envdiff={k:[am['overrides'].get(k),bm['overrides'].get(k)] for k in am['overrides'].keys()|bm['overrides'].keys() if am['overrides'].get(k)!=bm['overrides'].get(k)}
 assert not mismatch,('Test condition mismatch',route,mismatch)
 assert set(envdiff)<= {'GOW3_TEXTURE_MIP_PREALLOC',*a.allow_env},('Unexpected environment difference',envdiff)
 assert am['flight_verified'] and bm['flight_verified'] and am['power_state_stable'] and bm['power_state_stable']
 def metrics(m,s,mp,path):
  return dict(run=path.name,build=m['build_sha256'],frames=s['windows']['0-70'],gamescope=m.get('gamescope_metrics'),rss_peak_mib=s['rss_peak_mib'],swap_peak_mib=s['swap_peak_mib'],vram_peak_mib=s['vram_peak_mib'],temperature_max=s['temperature_max'],image_create_ms_in_native_stalls=s['image_create_ms_during_stalls'],staging_allocation_ms_in_native_stalls=s['allocation_ms_during_stalls'],new_device_staging_mib_in_stalls=s['new_device_staging_mib_during_stalls'],new_host_staging_mib_in_stalls=s['new_host_staging_mib_during_stalls'],vma_device_reserved_peak_mib=s['vma_device_reserved_peak_mib'],mip_total=mp.get('counter_totals'),mip_size_coverage=mp.get('allocation_size_coverage'),mip_capture_delta=mp.get('between_capture_counters_delta'),flight={k:v for k,v in (mp.get('flight') or {}).items() if k!='poses'})
 av,bv=metrics(am,ast,amip,apath),metrics(bm,bs,bmip,bpath)
 pair=dict(route=route,conditions_matched=True,A=av,B=bv,environment_difference=envdiff,delta={k:bv['frames'][k]-av['frames'][k] for k in ('p99_ms','max_ms','over_50ms_count')})
 pairs.append(pair)
 print(route,'A->B p99',av['frames']['p99_ms'],bv['frames']['p99_ms'],'max',av['frames']['max_ms'],bv['frames']['max_ms'],'>50ms',av['frames']['over_50ms_count'],bv['frames']['over_50ms_count'],'RSS',av['rss_peak_mib'],bv['rss_peak_mib'],'adopted',bv['mip_total'])
assert pairs,'No A/B pairs'
report=dict(pairs=pairs,automatic_promotion=False,limitations=['Single pair per route; improvement must exceed repeat variability.','Render camera moves, gameplay streaming origin does not.','No physical input-to-photon measurement; controller and camera executable hash must match.','Native log timings can include buffered boundary events.','Review recorded screenshots separately before accepting visual equivalence.'])
(a.candidate/'ab-comparison.json').write_text(json.dumps(report,indent=2)+'\n')
