"""Generate an autonomous free-camera plan; never launches the game.

Example (seconds since native camera-hook installation, NOT capture start):
  python tools/deck_flight_plan.py --template tools/deck-plan-copy-stream-abba.json \
    --output tools/deck-plan-flight.json --leg 30,8,0,1,0,0,2 \
    --leg 38,16,0,0,1,0,3 --leg 54,8,0,0,0,.3,0

Leg: start,duration,right,up,forward,yaw_rate,speed. Z is world-up;
translation is camera-relative. A view/level change aborts the flight. Player
position and streaming origin are NOT teleported. Use logs to verify residency
activity; a flyover is not automatically equivalent to player traversal.
"""
import argparse
import copy
import json
import math
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--template',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--build')
    p.add_argument('--snapshot',help='Existing remote benchmark snapshot, never the live save')
    p.add_argument('--leg',action='append',required=True)
    p.add_argument('--seconds',type=int,default=70)
    a=p.parse_args()
    if not 10<=a.seconds<=600 or not 1<=len(a.leg)<=32: p.error('Duration 10..600, legs 1..32')
    end=0
    for leg in a.leg:
        try: values=list(map(float,leg.split(',')))
        except ValueError: p.error('Leg must contain seven numbers')
        if len(values)!=7 or not all(map(math.isfinite,values)): p.error('Leg must contain seven finite numbers')
        start,duration,right,up,forward,yaw,speed=values
        if start<end or duration<=0 or start+duration>min(600,a.seconds-3) or max(abs(right),abs(up),abs(forward))>1 or abs(yaw)>2 or not 0<=speed<=160:
            p.error('Invalid/overlapping leg, excessive speed, or no time to restore camera')
        end=start+duration
    template=json.loads(a.template.read_text())['runs'][0]
    run=copy.deepcopy(template)
    source=a.template.parent/run['scenario']
    scenario=json.loads(source.read_text())
    if scenario.get('interactive'): p.error('Template must be an autonomous benchmark')
    scenario['id']='scripted-freeflight-v1'
    if a.snapshot:
        if not a.snapshot.startswith('/home/deck/Games/Killzone/bench/snapshots/') or '..' in a.snapshot.split('/'):
            p.error('Snapshot must be inside the existing Deck benchmark snapshots directory')
        scenario['snapshot']=a.snapshot
    # Keep only the initial Continue input. No player movement competes with camera flight.
    scenario['capture']=[{'at_s':1,'input':'cross','seconds':.2}]
    scenario['setup']=[]
    scenario['warmup_s']=0
    scenario['min_scene_draws']=0
    scenario['settings'].update(lod_distance='50',fps_limit='30')
    scenario['gamescope_fps_limit']=0
    scenario['screenshots_s']=[int(a.seconds*x) for x in (.33,.5,.7,.85,.97)]
    scenario.pop('camera_anchor',None)
    run.update(name='scripted-flight',seconds=a.seconds,profile='none',max_temp=80,start_temp=60,resolution='720p')
    if a.build: run['build']=a.build
    env=run.setdefault('env',{})
    env.update(GOW3_BENCH_SURVIVAL='1',GOW3_BENCH_FLIGHT=';'.join(a.leg),GOW3_STREAMING_DIAG='1',GOW3_INPUT_LATENCY_TRACE='0',GOW3_COPY_STREAM_STORES='0')
    output=a.output.resolve()
    scenario_path=output.with_name(output.stem+'-scenario.json')
    run['scenario']=scenario_path.name
    output.parent.mkdir(parents=True,exist_ok=True)
    scenario_path.write_text(json.dumps(scenario,indent=2)+'\n')
    output.write_text(json.dumps({'runs':[run]},indent=2)+'\n')
    print(output)

if __name__=='__main__': main()
