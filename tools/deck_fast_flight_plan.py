"""Generate an unattended multi-level flight suite, without launching anything.

Example:
  python tools/deck_fast_flight_plan.py --build <sha256> --compare abba --route low

Each level uses a fresh process and an isolated checkpoint copy. The rendered
camera moves; the gameplay streaming origin does not teleport. Review geometry,
new resources and pose coverage before treating a route as representative.
"""
import argparse
import copy
import json
from pathlib import Path
import re

LEVELS = {
    'patriot-ch4': 'patriot-20261116-190613',
    'forest-ch2': 'chapter2-forest-heavy-v1',
}

def route(chapter, profile, speed):
    scale = (.5 if chapter=='patriot-ch4' else .75) if profile=='detail' else (.5 if profile=='low' and chapter=='patriot-ch4' else 1)
    horizontal = speed * scale
    initial_up = (3 if chapter == 'patriot-ch4' else 6) if profile == 'low' else 20
    vertical = (8 if chapter == 'patriot-ch4' else 12) if profile == 'low' else 30
    steps = [(2,0,1,0,0,initial_up)]
    for right,forward in [(0,1),(1,0),(1,1),(-1,1)]:
        for duration,sign in [(3,1),(6,-1),(3,1)]:
            steps.append((duration,right*sign,0,forward*sign,0,horizontal))
    steps += [(2,0,1,0,0,vertical),(2,0,-1,0,0,vertical),
              (4,1,.25,1,.5,horizontal*.75),(4,-1,-.25,-1,-.5,horizontal*.75)]
    if profile=='detail':
        steps=[(2,0,1,0,0,1 if chapter=='patriot-ch4' else 2.5)]
        for right,forward in [(0,1),(1,0),(1,1),(-1,1)]:
            for duration,sign in [(2,1),(4,-1),(2,1)]:
                steps.append((duration,right*sign,0,forward*sign,0,horizontal))
        steps += [(1,0,1,0,0,6),(1,0,-1,0,0,6)]
        for right,forward in [(1,0),(0,1),(-1,0),(0,-1)]:
            steps.append((4,right,0,forward,0,horizontal*.5))
        steps += [(2,1,0,1,0,horizontal*.5),(4,-1,0,-1,0,horizontal*.5),(2,1,0,1,0,horizontal*.5)]
    legs=[]
    start=2
    for step in steps:
        legs.append(','.join(map(str,(start,*step))))
        start += step[0]
    return ';'.join(legs), horizontal

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',required=True)
    p.add_argument('--output',type=Path,default=Path('tools/deck-plan-fast-survey.json'))
    p.add_argument('--compare',choices=('none','ab','abba'),default='none')
    p.add_argument('--mip-ttl',type=int,default=90,help='Empty mip allocation lifetime1..120s; fixed64MiB budget')
    p.add_argument('--abba',action='store_true',help='Compatibility alias for --compare abba')
    p.add_argument('--route',choices=('broad','low','detail'),default='low')
    p.add_argument('--speed',type=float,default=80,help='World units/s; city low route uses half this speed')
    p.add_argument('--levels',nargs='+',choices=tuple(LEVELS),default=list(LEVELS))
    a=p.parse_args()
    if not re.fullmatch('[0-9a-f]{64}',a.build):p.error('Build must be a SHA256')
    if not 20<=a.speed<=120:p.error('Speed must be within 20..120')
    if not 1<=a.mip_ttl<=120:p.error('Mip TTL must be within1..120')
    if len(set(a.levels))!=len(a.levels):p.error('Do not duplicate levels')
    base=json.loads(Path('tools/deck-plan-flight-sync-large-diagnostic.json').read_text())['runs'][0]
    variants={'none':[0],'ab':[0,1],'abba':[0,1,1,0]}['abba' if a.abba else a.compare]
    a.output.parent.mkdir(parents=True,exist_ok=True)
    runs=[]
    for chapter in a.levels:
        flight,speed=route(chapter,a.route,a.speed)
        scenario={
            'id':f'fast-{a.route}-{chapter}',
            'snapshot':'/home/deck/Games/Killzone/bench/snapshots/'+LEVELS[chapter],
            'setup':[{'input':'cross','seconds':.2}],
            'min_scene_draws':500,'warmup_s':0,'flight_capture_start':True,
            'settings':{'lod_distance':'50','fps_limit':'30'},'capture':[],
            'screenshots_s':list(range(3,67,4)),
            'gamescope_capture':True,'gamescope_fps_limit':0,
            'flight_validation':{'min_displacement':speed*(1.5 if a.route=='detail' else 2.2),'min_path_length':speed*(24 if a.route=='detail' else 40)},
            'coverage_note':'Render camera only; verify occupied geometry and resource activity. No player teleport.',
        }
        if a.route=='detail':scenario['flight_validation'].update(min_heading_span=5.5,min_pitch_span=.8)
        name=f'deck-scenario-fast-{a.route}-{chapter}.json'
        (a.output.parent/name).write_text(json.dumps(scenario,indent=2)+'\n')
        for index,variant in enumerate(variants,1):
            run=copy.deepcopy(base)
            run.update(name=f'{chapter}-{index}-'+('B' if variant else 'A'),build=a.build,
                       scenario=name,seconds=70,start_temp=65,max_temp=80,resolution='720p')
            run['env'].update(
                GOW3_BENCH_FLIGHT=flight,GOW3_BENCH_FLIGHT_PITCH='-0.15' if a.route in ('low','detail') else '-0.45',
                GOW3_TEXTURE_SYNC_READY='0',GOW3_TEXTURE_SYNC_LARGE_ONLY='0',
                GOW3_TEXTURE_MIP_PREALLOC='1' if variant else 'trace',GOW3_TEXTURE_MIP_PREALLOC_TTL_SECONDS=str(a.mip_ttl),
                GOW3_TEXTURE_PRELOAD_TTL_SECONDS='30',GOW3_STREAMING_DIAG='1',GOW3_TRACE_IMAGES='2')
            if a.route=='detail':run['env']['GOW3_BENCH_LOOK']='3.14159,12,0.5,7'
            runs.append(run)
    a.output.write_text(json.dumps({'runs':runs},indent=2)+'\n')
    print(a.output,f'levels={len(a.levels)} runs={len(runs)} route={a.route}')

if __name__=='__main__':main()
