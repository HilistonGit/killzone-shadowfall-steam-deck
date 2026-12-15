"""Join mip address publications to later large image registrations within one run."""
from pathlib import Path
from deck_camera import flight_origins_us
import argparse,json,re,sys
p=argparse.ArgumentParser();p.add_argument('suite',type=Path);a=p.parse_args();results=[]
for manifest in sorted(a.suite.glob('*/manifest.json')):
 d=manifest.parent;m=json.loads(manifest.read_text());r={'run':d.name,'status':m['status']}
 if m['status']!='captured':results.append(r);continue
 events=[];registered=[];last={};origin=None;elapsed=None
 full=d/'runtime-errors-full.log'
 source=full if full.exists() else d/'capture-errors.log'
 raw=source.read_text(errors='replace')
 origins=flight_origins_us(raw)
 origin=origins[0] if len(origins)==1 else None
 for line in raw.splitlines():
  q=re.search(r'BenchFlight pose elapsed=([\d.]+)',line)
  if q:elapsed=float(q[1])
  if 'TextureMipAddress ts_us=' in line:
   v={k:int(n,16 if k=='method' else 0) for k,n in re.findall(r'(ts_us|texture|vtable|method|old|address|pixels|bytes|pending|lock)=(0x[0-9a-f]+|[0-9a-f]+)',line)}
   events.append(v);last[v['address']]=v
  q=re.search(r'Image registered: (0x[0-9a-f]+) size (0x[0-9a-f]+)',line)
  if q and origin is not None:
   addr,size=(int(x,16) for x in q.groups());e=last.get(addr)
   registered.append({'address':hex(addr),'size':size,'flight_elapsed_near_s':elapsed,'prior_hint':e,'hint_age_near_s':((origin/1e6+elapsed-e['ts_us']/1e6) if e and elapsed is not None else None),'partial_or_rebased_hint':bool(e and (e['bytes']<size or e['pixels']!=addr))})
 log=(d/'capture-game.log').read_text(errors='replace')
 r.update(mip_publications=len(events),address_changes=sum(e['address']!=e['old'] for e in events),large_registrations=len(registered),matched=sum(bool(x['prior_hint']) for x in registered),partial_matched=sum(x['partial_or_rebased_hint'] for x in registered),registrations=registered,counters=re.findall(r'^Mip prealloc:.*$',log,re.M)[-1:],first_capture_counter=re.findall(r'^Mip prealloc:.*$',log,re.M)[:1],flight=json.loads((d/'flight-proof.json').read_text()) if (d/'flight-proof.json').exists() else None)
 counters=re.findall(r'^Mip prealloc: created (\d+) adopted (\d+) expired (\d+)',log,re.M)
 if counters:
  first,last=([int(v) for v in values] for values in (counters[0],counters[-1]))
  r['counter_totals']=dict(zip(('created','adopted','expired'),last))
  sizes=[int(x) for x in re.findall(r'MipPool prepared .*? bytes=(\d+)',raw)]
  small=sum(x<16*1024*1024 for x in sizes);large=len(sizes)-small
  r['allocation_size_coverage']={'prepared_small':small,'prepared_large':large,'large_adopted_lower_bound':max(0,last[1]-small),'note':'Conservative lower bound from all prepared sizes and total adoptions; native counter may lag final events.'}
  r['between_capture_counters_delta']=dict(zip(('created','adopted','expired'),(y-x for x,y in zip(first,last))))
 results.append(r)
 print(r['run'],{k:r[k] for k in ('mip_publications','address_changes','large_registrations','matched','partial_matched','counters')})
(a.suite/'mip-address-review.json').write_text(json.dumps(results,indent=2))
