"""Generate a Deck-local plan. Start recording during the intro, never skip it."""
import argparse
import json
from pathlib import Path
from deck_campaign_scenario import selection


def plan(name, build, section=None, original=False, small_batch=False, reserve_mib=160):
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
    if not original:
        # The straight line ends at an open shaft. Approach the left planter,
        # strafe out of the corner and cross back toward the bridge.
        scenario['id'] = 'patriot-intro-plaza-v2'
        route = [(150, 'lx=70 ly=10', 4), (154, 'lx=0', 3),
                 (157, 'ly=0', 5), (162, 'ly=255', 3),
                 (165, 'lx=255', 7), (172, 'ly=0', 5),
                 (177, 'lx=255 ly=200', 4), (181, 'ly=0', 6),
                 (187, 'lx=0 ly=165', 5), (192, 'ly=0', 4)]
        scenario['capture'] = [dict(at_s=t, input=pad, seconds=duration)
                               for t, pad, duration in route]
        scenario['screenshots_s'] = [2, 55, 90, 120, 145, 155, 161, 171, 177, 186, 195]
    run.update(name=name, level='chapter-04', scenario=name+'.route.json', seconds=235 if original else 197,
               build=build, max_temp=80)
    env = run['env']
    env.pop('GOW3_BENCH_LOOK', None)
    for key in ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
        env.pop(key, None)
    if small_batch:
        if not section:
            raise ValueError('Specify a section to enable the observer')
        env['GOW3_SMALL_UPLOAD_BATCH_LEVEL'] = section
    if section:
        env['KZSF_TIMER_LABEL_LEVEL'] = section
    # Startup allocation, not a live section switch. Restrict to explicit runs.
    if reserve_mib not in (160, 176):
        raise ValueError('Unsupported Patriot reserve')
    rings = 8 if reserve_mib == 176 else 9
    env['GOW3_STAGING_RESERVE_LAYOUT'] = (
        f'h:16:{rings},h:24:1,h:32:1,h:{reserve_mib}:1,d:16:4,d:24:2,d:32:1')
    return scenario, run


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name')
    parser.add_argument('build')
    parser.add_argument('--section', help='B only: exact observed game section')
    parser.add_argument('--original', action='store_true', help='Reproduce the v1 A/B only')
    parser.add_argument('--small-batch', action='store_true', help='64 MiB in selected section only')
    parser.add_argument('--catalog', help='SHA-256 of catalog.index already staged on Deck')
    parser.add_argument('--reserve-mib', type=int, choices=[160, 176], default=160)
    args = parser.parse_args()
    if not args.name or Path(args.name).name != args.name:
        parser.error('expected a simple run name')
    scenario, run = plan(args.name, args.build, args.section, args.original, args.small_batch, args.reserve_mib)
    if args.catalog:
        if len(args.catalog) != 64 or set(args.catalog) - set('0123456789abcdef'):
            parser.error('expected lowercase catalog SHA-256')
        run['env']['KZSF_SHADER_CATALOG_DIR'] = '/home/deck/Games/Killzone/bench/shader-catalogs/' + args.catalog
    run['scenario'] = str(Path(run['scenario']).resolve())
    for filename, obj in [(run['scenario'], scenario), (args.name+'.json', {'runs': [run]})]:
        with open(filename, 'x') as out:
            json.dump(obj, out, indent=2)

