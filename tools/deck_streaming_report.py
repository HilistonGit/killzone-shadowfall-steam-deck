"""Summarize captured frame timings, resource stalls, memory and thermal limits."""
from pathlib import Path
import json,re,sys,statistics
repo=Path(__file__).resolve().parents[1];sys.path.insert(0,str(repo/'tools'))
from deck_pacing_report import read_frames
from benchmark import summarize
from deck_retention import pin
root=Path(sys.argv[1]);result={'runs':[], 'limits':['Automated route, not reproduction of late manual-combat episodes.','Native log may include buffered boundary events; CSV frame timings are authoritative for captured presentation.','CPU substage times overlap; do not sum into GPU execution.','God mode enabled in every automatic variant.','Small sample: do not promote without repeat and screenshot verification.']}
for p in sorted(root.glob('*/manifest.json')):
 d=p.parent;m=json.loads(p.read_text());r={'run':d.name,'status':m['status'],'overrides':m['overrides']}
 if m['status']!='captured':result['runs'].append(r);continue
 rows=read_frames(d/'frames.csv');tele=json.loads((d/'telemetry.json').read_text())
 r['windows']={f'{lo}-{hi}':summarize([v for t,v in rows if lo<=t<hi]) for lo,hi in [(0,70),(0,25),(25,50),(50,70)] if any(lo<=t<hi for t,v in rows)}
 r['worst_frames']=[dict(end_s=t,ms=v) for t,v in sorted(rows,key=lambda x:x[1],reverse=True)[:12]]
 r['rss_peak_mib']=max(x.get('VmRSS_mib',0) for x in tele);r['swap_peak_mib']=max(x.get('VmSwap_mib',0) for x in tele)
 r['vram_peak_mib']=max(x.get('vram_mib',0) for x in tele)
 r['temperature_max']=max(json.loads(x)['max_sensor_c'] for x in (d/'thermal.jsonl').read_text().splitlines())
 log=(d/'capture-game.log').read_text(errors='replace');blocks=re.findall(r'Stall:.*?(?=Stall:|Frame stats:|\Z)',log,re.S);stalls=[]
 for b in blocks:
  frame=re.search(r'Stall: ([\d.]+)',b);upload=re.search(r'([\d.]+) MB image uploads',b)
  prep=re.search(r'upload CPU prepare: host ([\d.]+) ms, detile ([\d.]+) ms, record ([\d.]+) ms; nested staging allocation ([\d.]+) ms; new staging host ([\d.]+) MiB, device ([\d.]+) MiB',b)
  image_create=re.search(r'image create ([\d.]+)',b)
  image_api=re.search(r'streaming API: image alloc (\d+) calls ([\d.]+) ms',b)
  if frame and upload:
   s={'frame_ms':float(frame[1]),'image_mb':float(upload[1]),'native_excerpt':b[:2400]}
   if image_create:s['image_create_ms']=float(image_create[1])
   s['image_api_stages']={name:dict(calls=int(count),ms=float(ms)) for name,count,ms in re.findall(r'streaming API: (image [^\n]+?) (\d+) calls ([\d.]+) ms',b)}
   if image_api:s.update(image_alloc_calls=int(image_api[1]),image_alloc_api_ms=float(image_api[2]))
   if prep:s.update(zip(['host_prepare_ms','detile_prepare_ms','record_ms','allocation_ms','new_host_mib','new_device_mib'],map(float,prep.groups())))
   stalls.append(s)
 r['upload_stalls']=sorted(stalls,key=lambda x:x['image_mb'],reverse=True)[:15]
 r['vma_device_reserved_peak_mib']=max(map(int,re.findall(r'VMA heap \d+ \(device\): \d+ blocks (\d+) MiB',log)),default=0)
 r['image_reserve_misses']=[dict(request_bytes=int(n),free_bytes=int(f),largest_bytes=int(l),allocations=int(a),result=int(rc)) for n,f,l,a,rc in re.findall(r'Image reserve miss: request=(\d+) free=(\d+) largest=(\d+) allocations=(\d+) result=(-?\d+)',log)]
 r['image_pool_samples']=[dict(allocations=int(n),used_mib=int(u),reserved_mib=int(v)) for n,u,v in re.findall(r'image reserve (\d+) allocations, (\d+) MiB used / (\d+) MiB reserved',log)]
 r['slow_image_memory_allocations']=[dict(bytes=int(n),memory_type=int(t),wall_ms=int(us)/1000,result=int(rc)) for n,t,us,rc in re.findall(r'Image memory allocate: bytes=(\d+) type=(\d+) wall_us=(\d+) result=(-?\d+)',log)]
 r['image_api_stage_totals_in_stalls']={}
 for name,count,ms in re.findall(r'streaming API: (image [^\n]+?) (\d+) calls ([\d.]+) ms',log):
  v=r['image_api_stage_totals_in_stalls'].setdefault(name,dict(calls=0,ms=0.0));v['calls']+=int(count);v['ms']+=float(ms)
 r['image_create_ms_during_stalls']=sum(s.get('image_create_ms',0) for s in stalls)
 r['image_alloc_api_ms_during_stalls']=sum(s.get('image_alloc_api_ms',0) for s in stalls)
 r['new_allocation_mib_during_stalls']=sum(s.get('new_host_mib',0)+s.get('new_device_mib',0) for s in stalls)
 r['allocation_ms_during_stalls']=sum(s.get('allocation_ms',0) for s in stalls)
 r['new_device_staging_mib_during_stalls']=sum(s.get('new_device_mib',0) for s in stalls)
 r['new_host_staging_mib_during_stalls']=sum(s.get('new_host_mib',0) for s in stalls)
 r['large_staging_misses_logged']=[dict(memory_type=int(t),requested_bytes=int(n),allocated_bytes=int(a),deferred=bool(int(d))) for t,n,a,d in re.findall(r'Streaming large staging: type (\d+) request (\d+) allocate (\d+) bytes deferred (\d+)',log)]
 r['host_prepare_ms_during_stalls']=sum(s.get('host_prepare_ms',0) for s in stalls)
 r['synchronous_shader_compile_windows']=re.findall(r'^Frame stats:.*?; [1-9]\d* shader/pipeline compiles.*$',log,re.M)
 r['async_shader_windows']=[line for line in log.splitlines() if line.startswith('Frame stats:') and any(float(v)>0 for v in re.findall(r'(?:async: capture|workers|GPU capture wait) ([\d.]+) ms',line))]
 r['shader_wait_events_ms']=[int(v) for v in re.findall(r'Shaders: waited (\d+) ms for a compile:',log)]
 r['shader_wait_summary_worst_ms']=[int(v) for v in re.findall(r'waits for a compile \(\d+ ms in all, worst (\d+) ms\)',log)]
 r['shader_activity_note']='Zero synchronous compiles does not exclude async capture, translation, driver compilation or waits.'
 r['preload_counters']=re.findall(r'^Texture preload:.*$',log,re.M)[-3:]
 r['image_eviction_reports']=[dict(used_mib=int(u),pressure_mib=int(p),critical_mib=int(c),evicted=int(e),written_back=int(w)) for u,p,c,e,w in re.findall(r'Texture cache: memory pressure, (\d+) of (\d+) MiB \(critical (\d+)\): (\d+) images evicted, (\d+) written back',log)]
 r['service_compiles']=re.findall(r'^Service tiling pipeline:.*phase runtime.*$',log,re.M)
 r['upload_batch_drains']=re.findall(r'upload batch drains ([1-9]\d*) in ([\d.]+) ms',log)
 result['runs'].append(r);pin(d,'streaming-reserve-review.json')
 print(d.name,'RSS',r['rss_peak_mib'],'swap',r['swap_peak_mib'],'temp',r['temperature_max'])
 for k,v in r['windows'].items():print(k,{key:round(v[key],3) for key in ('average_fps','p99_ms','max_ms','over_50ms_count')})
 print('ALLOCATION in stalls',r['allocation_ms_during_stalls'],r['new_allocation_mib_during_stalls']);print('TOP UPLOAD',[(s['image_mb'],s['frame_ms'],s.get('allocation_ms'),s.get('host_prepare_ms'),s.get('detile_prepare_ms')) for s in r['upload_stalls'][:6]])
(root/'streaming-reserve-review.json').write_text(json.dumps(result,indent=2))

