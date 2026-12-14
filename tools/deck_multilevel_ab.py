"""Generate an interleaved A/B package across distinct level IDs, without launching it."""
import argparse,copy,json,os
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('template',type=Path);p.add_argument('output',type=Path)
p.add_argument('--build',required=True);p.add_argument('--switch',required=True)
p.add_argument('--rounds',type=int,choices=(2,4),default=2)
a=p.parse_args();template=json.loads(a.template.read_text());source=template['runs']
assert len(a.build)==64 and all(c in '0123456789abcdef' for c in a.build)
assert a.switch.startswith('GOW3_')
levels=[x['level'] for x in source];assert len(set(levels))==len(levels) and len(levels)>=2
runs=[]
for index,mode in enumerate(([0,1] if a.rounds==2 else [0,1,1,0])):
 for original in source:
  r=copy.deepcopy(original);r.update(build=a.build,profile='none',cache='warm')
  r['scenario']=os.path.relpath((a.template.parent/original['scenario']).resolve(),a.output.parent.resolve())
  r['name']=r['level']+'-'+str(index+1)+'-'+('B' if mode else 'A')
  r['env'][a.switch]=str(mode)
  r.pop('cache_seed',None)
  runs.append(r)
a.output.write_text(json.dumps(dict(require_multiple_levels=True,experimental_switch=a.switch,comparison_note='Each level is compared only to itself; repeated warm runs, order AB or ABBA. Review scene images and cache misses before accepting.',runs=runs),indent=2)+'\n')
print(a.output)
