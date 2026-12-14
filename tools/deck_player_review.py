"""Compare manual captures descriptively; never treats different routes as A/B."""
import argparse,json,re,statistics,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from deck_pacing_report import read_frames
from benchmark import summarize
from deck_retention import pin
p=argparse.ArgumentParser();p.add_argument('baseline',type=Path);p.add_argument('current',type=Path);p.add_argument('--out',type=Path,required=True);p.add_argument('--context',default='Manual routes differ; classify using the recording and user notes.');a=p.parse_args()
def review(folder):
 m=json.loads((folder/'manifest.json').read_text());assert m['status']=='captured'
 rows=read_frames(folder/'frames.csv');tele=[json.loads(x) for x in (folder/'telemetry.jsonl').read_text().splitlines()];log=(folder/'capture-game.log').read_text(errors='replace')
 blocks=list(re.finditer(r'Stall:.*?(?=Stall:|Frame stats:|\Z)',log,re.S))
 def context(lo,hi):
  t=[x for x in tele if lo<=x['elapsed_s']<hi];out={}
  for k in ['gpu_busy_pct','gpu_clock_mhz','gpu_temp_c','apu_power_w']:
   values=[x[k] for x in t if x.get(k) is not None]
   if values:out[k]={'median':statistics.median(values),'min':min(values),'max':max(values)}
  if len(t)>1:
   old={x['tid']:x for x in t[0]['threads']};dt=t[-1]['elapsed_s']-t[0]['elapsed_s']
   out['cpu_threads']=sorted([dict(name=x['name'],tid=x['tid'],percent_one_core=100*max(0,x['ticks']-old[x['tid']]['ticks'])/m['hz']/dt) for x in t[-1]['threads'] if x['tid'] in old],key=lambda x:-x['percent_one_core'])[:8]
  return out
 windows={f'{lo}-{hi}':summarize([ms for t,ms in rows if lo<=t<hi]) for lo,hi in [(0,600),(30,600),(60,600),(60,300),(300,600)]}
 five=[]
 for n in range(0,600,5):
  x=summarize([ms for t,ms in rows if n<=t<n+5]);five.append(dict(start_s=n,end_s=n+5,metrics=x,telemetry=context(n,n+5)))
 longs=[]
 for t,ms in rows:
  if ms<100:continue
  candidates=sorted([(abs(float(re.match(r'Stall: ([\d.]+)',b[0])[1])-ms),b) for b in blocks],key=lambda x:x[0])
  z=dict(end_s=t,frame_ms=ms,telemetry=context(max(0,t-1),t+1),native_match_method='duration proximity only; no native absolute timestamp')
  if candidates and candidates[0][0]<1 and (len(candidates)==1 or candidates[1][0]-candidates[0][0]>.25):
   error,b=candidates[0];z.update(native_duration_difference_ms=error,native_excerpt=b[0][:1600])
   prev=log.rfind('Stall:',0,b.start());prefix=log[max(0,prev):b.start()];waits=re.findall(r'Shaders: waited (\d+) ms.*',prefix)
   z['preceding_shader_wait_ms']=list(map(int,waits))
  else:z['native_match_ambiguous']=True
  longs.append(z)
 waits=[]
 for w in re.finditer(r'Shaders: waited (\d+) ms.*',log):
  tail=log[w.end():];frame=re.search(r'^Frame stats:.*$',tail,re.M);queue=re.search(r'^Compiler stats:.*$',tail,re.M)
  waits.append(dict(wait_ms=int(w[1]),text=w[0],following_frame_stats=frame[0] if frame else None,following_queue_stats=queue[0] if queue else None))
 head=(folder/'runtime-game-head.log').read_text(errors='replace')
 out=dict(run=folder.name,build=m['build_sha256'],settings=m.get('route',{}).get('settings'),resolution=m['resolution'],power=m.get('power_state'),windows=windows,five_second_windows=five,long_frames=longs,shader_waits=waits,startup_pipeline_cache=re.findall(r'^Pipeline (?:binary cache|cache|startup):.*$',head,re.M),runtime_pipeline_cache=re.findall(r'^Pipeline binary cache:.*$',log,re.M),max_temperature_c=max(json.loads(x)['max_sensor_c'] for x in (folder/'thermal.jsonl').read_text().splitlines()),rss_peak_mib=max(x.get('VmRSS_mib',0) for x in tele),swap_peak_mib=max(x.get('VmSwap_mib',0) for x in tele))
 pin(folder,a.out.name)
 return out
result=dict(baseline=review(a.baseline),current=review(a.current),limitations=['Different manually played routes: descriptive comparison, not controlled A/B.','After60s is a common reporting window, not proof that every frame is combat or all loading was removed.','Native log has no absolute frame timestamps: duration matches are approximate and ambiguous cases are retained.','GPU-thread wall time is CPU-side execution/wait time, not measured GPU pass time.','Telemetry is coarser than individual frames.','No physical input-to-photon capture; no inference of latency improvement from FPS alone.'],user_context=a.context,next_optimization=None)

a.out.write_text(json.dumps(result,indent=2)+'\n')
for key in ['baseline','current']:
 r=result[key];print(key,r['run'],{k:round(r['windows']['60-600'][k],3) for k in ['average_fps','p99_ms','max_ms','over_50ms_count']},'temperature',r['max_temperature_c'])
print('Report',a.out)
