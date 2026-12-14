"""Inspect bounded mip allocation diagnostics; inventory, not a visibility oracle."""
import argparse,json,re,collections
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('suite',type=Path);a=p.parse_args();out=[]
for f in sorted(a.suite.glob('*/runtime-errors-full.log')):
 text=f.read_text(errors='replace');events=[]
 for m in re.finditer(r'MipPool (prepared|request) us=(\d+) address=([0-9a-f]+) bytes=(\d+) shape=(\d+)x(\d+)x(\d+) format=(\d+) mips=(\d+) pitch=(\d+) tile=(\d+) pow2=(\d+)',text):
  kind,t,addr,size,w,h,d,fmt,mips,pitch,tile,pow2=m.groups()
  events.append(dict(kind=kind,us=int(t),address=addr,bytes=int(size),shape=[int(w),int(h),int(d)],format=int(fmt),mips=int(mips),pitch=int(pitch),tile=int(tile),pow2=int(pow2)))
 origin=re.search(r'capture origin ts_us=(\d+)',text)
 for e in events:e['capture_s']=(e['us']-int(origin[1]))/1e6 if origin else None
 r=dict(run=f.parent.name,prepared=[e for e in events if e['kind']=='prepared'],requests=[e for e in events if e['kind']=='request'])
 out.append(r)
 print(r['run'],'prepared',r['prepared'])
 hist=collections.Counter((tuple(e['shape']),e['format'],e['mips'],e['pitch'],e['tile'],e['pow2']) for e in r['requests'])
 print('requested',hist)
(a.suite/'mip-pool-review.json').write_text(json.dumps(out,indent=2)+'\n')
