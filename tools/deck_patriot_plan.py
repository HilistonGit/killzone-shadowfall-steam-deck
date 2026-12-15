"""Generate a Deck-local plan. Start recording during the intro, never skip it."""
import argparse
import json
from pathlib import Path
from deck_campaign_scenario import selection


def plan(name, build, section=None):
    base = Path(__file__).parent
    scenario = json.loads((base / 'deck-scenario-ch05-crowd-walk.json').read_text())
    run = json.loads((base / 'deck-plan-ch05-grounded-walk.json').read_text())['runs'][0]
    scenario.pop('expected_start_section', None)
    scenario.update(id='patriot-intro-walk', requested_chapter=4, requested_checkpoint=1,
                    expected_asset_levels=['terrorist_attack'], setup=selection(4, 1),
                    min_scene_draws=0, system_vulkan_layers=True, warmup_s=2,
                    scene_timeout_s=230, screenshots_s=[2,25,55,90,120,145,165,185,205,225])
    scenario['setup'][-1]['seconds'] = 2
    for event in scenario['capture']:
        event['at_s'] += 175
    run.update(name=name, level='chapter-04', scenario=name+'.route.json', seconds=235,
               build=build, max_temp=80)
    env = run['env']
    env.pop('GOW3_BENCH_LOOK', None)
    for key in ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
        env.pop(key, None)
    if section:
        env['KZSF_TIMER_LABEL_LEVEL'] = section
    env['GOW3_STAGING_RESERVE_LAYOUT'] = 'h:16:9,h:24:1,h:32:1,h:160:1,d:16:4,d:24:2,d:32:1'
    return scenario, run


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name')
    parser.add_argument('build')
    parser.add_argument('--section', help='B only: exact observed game section')
    args = parser.parse_args()
    if not args.name or Path(args.name).name != args.name:
        parser.error('expected a simple run name')
    scenario, run = plan(args.name, args.build, args.section)
    run['scenario'] = str(Path(run['scenario']).resolve())
    for filename, obj in [(run['scenario'], scenario), (args.name+'.json', {'runs': [run]})]:
        with open(filename, 'x') as out:
            json.dump(obj, out, indent=2)

