"""Grounded screening runs. Requested checkpoints are not proof of actual gameplay."""
from deck_campaign_scenario import LEVELS, selection
from deck_patriot_plan import plan

# Menu inventory from campaign-deadline-full. Some cards contain video only.
CARD_COUNTS = (2, 3, 6, 4, 4, 4, 4, 5, 5, 1)
PRIORITY = ('01-02', '02-01', '02-03', '03-02', '03-05', '03-06', '04-01',
            '04-02', '04-03', '05-01', '06-01', '06-02', '06-03', '06-04',
            '07-01', '07-03', '08-03', '09-02', '09-05')


def grounded(name, build, chapter, checkpoint, catalog, seed=None):
    if chapter not in LEVELS or not 1 <= checkpoint <= CARD_COUNTS[chapter - 1]:
        raise ValueError('Unknown campaign card')
    patriot = (chapter, checkpoint) == (4, 1)
    scene, run = plan(name, build, 'Courtyard' if patriot else None)
    if not patriot:
        setup = selection(chapter, checkpoint)
        setup[-1]['seconds'] = 2
        # Analog input alone cannot press the B/X movie skip sequence.
        # Alternate diagonals and reversing to avoid sustained pressure against a wall.
        route = [(0, 'ly=0', 4), (4, 'lx=15 ly=60', 3), (7, 'ly=0 rx=160', 1),
                 (8, 'ly=0', 4), (12, 'ly=255', 2), (14, 'lx=255 ly=75', 4),
                 (18, 'ly=0 rx=95', 1), (19, 'ly=0', 5)]
        seconds = {(1, 2): 210, (2, 1): 270, (6, 1): 270, (7, 1): 270, (9, 4): 180}.get((chapter, checkpoint), 100)
        events = [dict(at_s=base + t, input=pad, seconds=length)
                  for base in range(4, seconds - 23, 24) for t, pad, length in route]
        if (chapter, checkpoint) == (2, 3):
            # Early input gets consumed by the variable Forest load. Keep the
            # first 20 s separate, then walk short out-and-back legs on the ramp.
            events = [dict(at_s=start + t, input=pad, seconds=duration)
                      for start in (20, 40, 60, 80)
                      for t, pad, duration in ((0, 'ly=46', 2.5), (4, 'rx=178', .55),
                                               (8, 'rx=77', .55), (12, 'ly=209', 2.5))]
        if (chapter, checkpoint) == (4, 2):
            # The train platform has open sides. Stay near the railing and survey
            # the moving trains. This is a platform sample, not a traversal.
            seconds = 55
            route = [(13, 'ly=52', .65), (15, 'ry=70', .24),
                     (17, 'rx=188', .48), (21, 'ly=175', .35),
                     (24, 'rx=70', .48), (28, 'ly=68', .42),
                     (31, 'rx=66', .48), (35, 'ly=184', .36),
                     (38, 'rx=190', .48), (41, 'ly=68', .42),
                     (44, 'rx=195', .45), (49, 'rx=66', .48)]
            events = [dict(at_s=t, input=pad, seconds=length) for t, pad, length in route]
        scene.update(id=f'grounded-{chapter:02}-{checkpoint:02}', setup=setup,
                     requested_chapter=chapter, requested_checkpoint=checkpoint,
                     expected_asset_levels=[LEVELS[chapter]], capture=events,
                     screenshots_s=[2] + list(range(10, seconds, 10)) + [seconds - 2])
        if (chapter, checkpoint) == (4, 2):
            scene['screenshots_s'] = [2, 10, 15, 17, 22, 26, 31, 39, 46, 53]
        run.update(level=f'chapter-{chapter:02}', seconds=seconds)
    scene['confirm_menu_input'] = True
    run['env']['KZSF_SHADER_CATALOG_DIR'] = catalog
    run['env']['GOW3_SHADER_RESIDENCY_STATS'] = '1'
    if seed:
        run.update(cache='seeded', cache_seed=seed)
    return scene, run


def packaged(name, build, chapter, checkpoint, seed=None, *, courtyard=True):
    """Use embedded recipes and allocator defaults. Bench input disables DMI auto-selection."""
    scene, run = grounded(name, build, chapter, checkpoint, None, seed)
    env = run['env']
    for key in ('KZSF_SHADER_CATALOG_DIR', 'GOW3_STAGING_RESERVE_LAYOUT',
                'KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
        env.pop(key, None)
    env['KZSF_COURTYARD_PROFILE'] = '1' if courtyard else '0'
    return scene, run


def tower(name, build, seed, *, reserve=False, catalog=None):
    """Keep the experimental startup layout out of ordinary campaign runs."""
    scene, run = packaged(name, build, 4, 3, seed)
    env = run['env']
    env.pop('KZSF_COURTYARD_PROFILE')
    env.update(KZSF_TIMER_LABEL_LEVEL='Tower', GOW3_GUARDED_COPY_LEVEL='Tower',
               GOW3_DIRECT_COPY_LEVEL='Tower', GOW3_INPUT_LATENCY_TRACE='1')
    if reserve:
        env['GOW3_STAGING_RESERVE_LAYOUT'] = 'h:16:9,h:24:1,h:32:1,h:64:1,d:16:10,d:24:1,d:32:1'
    if catalog:
        env['KZSF_SHADER_CATALOG_DIR'] = catalog
    return scene, run


def growth_pair(prefix, build, seed):
    """Both cards share a section. Compare each card against its own control."""
    for point, variant in ((5, 'a'), (6, 'b'), (5, 'b'), (6, 'a')):
        scene, run = packaged(f'{prefix}-0{point}-{variant}', build, 3, point, seed)
        if variant == 'b':
            env = run['env']
            env.pop('KZSF_COURTYARD_PROFILE')
            sections = 'Courtyard,Section_Growth_Chamber'
            env.update(KZSF_TIMER_LABEL_LEVEL='Courtyard', GOW3_GUARDED_COPY_LEVEL=sections,
                       GOW3_DIRECT_COPY_LEVEL=sections)
        yield scene, run


def growth_turn(name, build, seed):
    """03-05 route candidate. The original loop faces a wall after its first strafe."""
    scene, run = packaged(name, build, 3, 5, seed)
    # Keep control inputs identical through the first checkpoint screenshot.
    events = [event for event in scene['capture'] if event['at_s'] < 10]
    # The second strafe ends at t=11. Back off and turn to the marker on the right.
    path = [(11, 'ly=245', .55), (12, 'rx=240', .56),
            (14, 'ly=35', 1.1), (16, 'lx=240', .65),
            (18, 'rx=215', .42), (20, 'ly=0', 2.4),
            (24, 'lx=0', 1.4), (26, 'rx=0', .55),
            (28, 'ly=0', 3), (32, 'ly=255', 1.5),
            (34, 'rx=255', .95), (36, 'ly=0', 4),
            (41, 'lx=240', 1.6), (43, 'rx=30', .62), (45, 'ly=0', 4)]
    events.extend(dict(at_s=t, input=pad, seconds=length) for t, pad, length in path)
    scene.update(id='growth-turn-03-05', capture=events,
                 screenshots_s=[2, 8, 10, 13, 16, 19, 23, 27, 31, 35, 40, 44, 49])
    run.update(seconds=51)
    return scene, run


def growth_reserve(name, build, point, seed, *, reserve):
    """Test the startup allocation pattern seen in the Growth Chamber loading burst."""
    if point == 5:
        scene, run = growth_turn(name, build, seed)
    elif point == 6:
        scene, run = packaged(name, build, 3, 6, seed)
    else:
        raise ValueError('Expected Growth Chamber card 5 or 6')
    run['env']['KZSF_COURTYARD_PROFILE'] = 'auto'
    if reserve:
        # 32 + 21.34 + 21.34 + 25.14 MiB outstanding per memory type on 03-05.
        run['env']['GOW3_STAGING_RESERVE_LAYOUT'] = 'h:16:8,h:24:2,h:32:2,d:16:8,d:24:2,d:32:2'
    return scene, run


def wall_walk(name, build, seed, *, scoped=False):
    """Preserve the complete intro and the first 100 s of the original 05-01 route."""
    scene, run = packaged(name, build, 5, 1, seed)
    scene['id'] = 'wall-crowd-05-01'
    scene['screenshots_s'] += [105, 113, 120, 130, 140, 150, 160, 170, 179]
    # The control route reaches the crowd at ~71 s. Avoid any skip buttons.
    for t, pad, duration in [(100, 'ly=0', 8), (108, 'lx=180 ly=20', 3),
            (111, 'ly=0', 9), (120, 'lx=75 ly=20', 3), (123, 'ly=0', 8),
            (131, 'rx=205', .42), (132, 'ly=0', 6), (138, 'lx=0', 2),
            (140, 'ly=0', 7), (147, 'rx=40', .55), (148, 'ly=0', 9),
            (157, 'lx=255 ly=45', 2), (159, 'ly=0', 10), (169, 'rx=215', .45),
            (170, 'ly=0', 9)]:
        scene['capture'].append(dict(at_s=t, input=pad, seconds=duration))
    run['seconds'] = 181
    env = run['env']
    env.pop('KZSF_COURTYARD_PROFILE')
    copies = 'Courtyard,Tower,Section_Growth_Chamber'
    if scoped:
        copies += ',Section_Wall'
    env.update(KZSF_TIMER_LABEL_LEVEL='Courtyard,Tower',
               GOW3_GUARDED_COPY_LEVEL=copies, GOW3_DIRECT_COPY_LEVEL=copies)
    return scene, run


def priority_plan(prefix, build, seed, directory, *, guard_trains=False):
    """Emit one serial suite. The caller publishes it only when the runner is idle."""
    return _campaign_plan(prefix, build, seed, directory, PRIORITY, guard_trains)


REMAINING = tuple(f'{chapter:02}-{point:02}'
                  for chapter, count in enumerate(CARD_COUNTS, 1)
                  for point in range(1, count + 1)
                  if f'{chapter:02}-{point:02}' not in PRIORITY)


def coverage_plan(prefix, build, seed, directory):
    """One-off review only. Never change the periodic priority set or its clock."""
    return _campaign_plan(prefix, build, seed, directory, REMAINING, False)


def carriage_phase(scene, run):
    """Use the verified QTE sequence and natural camera for phase comparisons."""
    import json
    from pathlib import Path
    reference = json.loads(Path(__file__).with_name('deck_train_reference.json').read_bytes())
    scene.update(capture=reference['capture'], screenshots_s=reference['screenshots_s'],
                 expected_start_section='Section_Urban', min_scene_draws=50,
                 require_world_camera=True, scene_timeout_s=90, warmup_s=2)
    scene['setup'][-1]['seconds'] = 15
    run['seconds'] = 45


def _campaign_plan(prefix, build, seed, directory, cards, guard_trains):
    import re
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', prefix) or not seed:
        raise ValueError('Expected a simple prefix and a retained seed')
    routes, runs = {}, []
    for card in cards:
        chapter, point = map(int, card.split('-'))
        name = prefix + '-' + card.replace('-', '')
        if card == '03-05':
            scene, run = growth_turn(name, build, seed)
        elif card == '05-01':
            scene, run = wall_walk(name, build, seed)
        else:
            scene, run = packaged(name, build, chapter, point, seed)
        env = run['env']
        for key in ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
            env.pop(key, None)
        env['KZSF_COURTYARD_PROFILE'] = 'auto'
        from deck_follow import configure
        if card == '05-02':
            carriage_phase(scene, run)
        else:
            configure(scene, run, (chapter, point), vertical=card == '03-02')
        if card == '03-01':
            # Repeated menu directions previously selected a different chapter.
            for step in scene['setup']:
                if step.get('input') == 'down':
                    step['seconds'] = .08
        if card in ('01-01', '03-01', '08-01', '09-04'):
            # Video only until reviewed. No skip or steering during playback.
            scene['capture'] = []
        # Keep the Growth 69.65 s and Courtyard 115-129 s spikes clear of capture work.
        if card in ('03-06', '04-01'):
            shift = {69: 66, 70: 72} if card == '03-06' else {120: 132}
            shots = {shift.get(t, t) for t in scene['screenshots_s']}
            if card == '04-01':
                shots.add(108)
            scene['screenshots_s'] = sorted(shots)
        if card == '04-02' and guard_trains:
            env['GOW3_BENCH_PLAYER_GUARD'] = '1'
        run['scenario'] = directory.rstrip('/') + '/' + name + '.route.json'
        routes[run['scenario']] = scene
        runs.append(run)
    return routes, dict(runs=runs, remove_generated_out=True, remove_private_caches=True,
                        require_catalog_match_for_cleanup=True, archive_extra_recipes=True)


def intro_preload(name, build, seed, chapter, *, extended=False):
    """Same AppImage and memory caps. Change snapshot lifetime for this test only."""
    if chapter == 4:
        scene, run = packaged(name, build, 4, 1, seed)
    elif chapter == 5:
        scene, run = wall_walk(name, build, seed)
    else:
        raise ValueError('Unverified long intro')
    env = run['env']
    for key in ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
        env.pop(key, None)
    env.update(KZSF_COURTYARD_PROFILE='auto', GOW3_TEXTURE_PRELOAD='1',
               GOW3_TEXTURE_PRELOAD_TTL_SECONDS='90' if extended else '30')
    return scene, run


LABEL_CARDS = {(2, 3): 'Section_01', (9, 2): 'Section_Base', (6, 3): 'Section_Rooftops_2'}


def scoped_labels(name, build, seed, *, enabled=False, card=(2, 3)):
    """Recheck former label-only profiles without enabling direct copies."""
    label = LABEL_CARDS[card]
    scene, run = packaged(name, build, *card, seed)
    env = run['env']
    env.pop('KZSF_COURTYARD_PROFILE')
    copies = 'Courtyard,Tower,Section_Growth_Chamber,Section_Wall'
    env.update(KZSF_TIMER_LABEL_LEVEL='Courtyard,Tower' + (',' + label if enabled else ''),
               GOW3_GUARDED_COPY_LEVEL=copies, GOW3_DIRECT_COPY_LEVEL=copies)
    return scene, run


def label_comparison(name, build, seed, variant, card=(2, 3)):
    """Separate steady FPS and upload reuse. Include pulse probes after the route."""
    if variant not in ('base', 'labels', 'retry'):
        raise ValueError('Unknown profile variant')
    scene, run = scoped_labels(name, build, seed, enabled=variant != 'base', card=card)
    run['seconds'] = 115
    run['env'].update(GOW3_INPUT_LATENCY_TRACE='1', GOW3_PRESENT_FEEDBACK='1')
    if variant == 'retry':
        run['env']['GOW3_RETRY_RING_LEVEL'] = LABEL_CARDS[card]
    for i, t in enumerate((102, 104, 106, 108, 110, 112)):
        scene['capture'].append(dict(at_s=t, input='rx=255' if i % 2 == 0 else 'rx=0',
                                     seconds=.18))
    scene['screenshots_s'].append(114)
    return scene, run


def landing_comparison(name, build, seed, *, candidate):
    """Compare the pre-promotion Landing policy with labels plus guarded/direct copies."""
    from deck_follow import configure
    scene, run = packaged(name, build, 8, 3, seed)
    configure(scene, run, (8, 3))
    scene['expected_observed_section'] = 'Section_Landing'
    env = run['env']
    env['KZSF_COURTYARD_PROFILE'] = '0'
    if candidate:
        env.pop('KZSF_COURTYARD_PROFILE')
        env.update(KZSF_TIMER_LABEL_LEVEL='Section_Landing',
                   GOW3_GUARDED_COPY_LEVEL='Section_Landing',
                   GOW3_DIRECT_COPY_LEVEL='Section_Landing')
    return with_native_probes(scene, run)


def elevator_comparison(name, build, seed, *, candidate):
    """Test gradual retirement of idle host blocks only in the vertical shaft."""
    from deck_follow import configure
    scene, run = packaged(name, build, 3, 2, seed)
    configure(scene, run, (3, 2), vertical=True)
    scene['expected_observed_section'] = 'section_new_elevator'
    env = run['env']
    env.update(KZSF_COURTYARD_PROFILE='auto', GOW3_TRACE_STAGING_MISSES='1')
    if candidate:
        env['GOW3_TRIM_HOST_LEVEL'] = scene['expected_observed_section']
    return with_native_probes(scene, run)


def with_native_probes(scene, run):
    run['env'].update(GOW3_INPUT_LATENCY_TRACE='1', GOW3_PRESENT_FEEDBACK='1')
    start, length = map(float, run['env']['GOW3_BENCH_FLIGHT'].split(',')[:2])
    if start + length > run['seconds'] - 3:
        raise ValueError('Insufficient native camera settling interval')
    for i in range(8):
        t = run['seconds'] + 2*i
        scene['capture'].append(dict(at_s=t, input='rx=255' if i % 2 == 0 else 'rx=0',
                                     seconds=.18))
    scene['screenshots_s'].extend([run['seconds'] - 1, run['seconds'] + 16])
    run['seconds'] += 18
    return scene, run


def drain_comparison(name, build, seed, card, *, candidate):
    """Diagnostic A/B only. Producer parking is set once at process startup."""
    from deck_follow import configure
    sections = {(4, 1): 'Courtyard', (3, 6): 'Section_Growth_Chamber'}
    if card not in sections:
        raise ValueError('Unverified draw-drain route')
    scene, run = packaged(name, build, *card, seed)
    if card == (3, 6):
        # The Dec 15 sweep stayed in a corner from 70 to 85 seconds.
        run['seconds'] = 70
        scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t < 67]
    configure(scene, run, card)
    if card == (4, 1):
        # Keep screenshot work away from 2-5 s and 120 s spikes.
        scene['screenshots_s'] = [1, 8, 55, 90, 108, 132, 145, 155, 161, 171, 177, 186, 195]
    scene['expected_observed_section'] = sections[card]
    run['env'].update(KZSF_COURTYARD_PROFILE='auto', GOW3_PIPE_PARK='1' if candidate else '0')
    return with_native_probes(scene, run)


def rooftop_wait_probe(name, build, seed):
    """Replay the original 06-02 cut of the 19:20 survey with scheduler sampling."""
    from deck_follow import configure
    scene, run = packaged(name, build, 6, 2, seed)
    configure(scene, run, (6, 2), original_rooftop=True)
    scene['main_wait_sample'] = dict(thread='main', start_s=54, seconds=15)
    scene['expected_observed_section'] = 'Section_Rooftops_1'
    run['env'].update(KZSF_COURTYARD_PROFILE='auto', GOW3_INPUT_LATENCY_TRACE='1')
    return scene, run


def industrial_comparison(name, build, seed, *, candidate):
    """Keep the original approach and descent. Stop before repeated corner turns."""
    from deck_follow import configure
    scene, run = packaged(name, build, 7, 3, seed)
    configure(scene, run, (7, 3))
    scene['expected_observed_section'] = 'Section_Industrial'
    scene['capture'] = [e for e in scene['capture'] if e['at_s'] + e['seconds'] <= 64]
    scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t <= 64 and not 42 <= t <= 48]
    run['seconds'] = 67
    env = run['env']
    env.update(KZSF_COURTYARD_PROFILE='auto', GOW3_TRACE_STAGING_MISSES='1',
               GOW3_BENCH_FLIGHT='14,50,0,0,0,0,0')
    if candidate:
        env['GOW3_RETAIN_DESCENT_LEVEL'] = 'Section_Industrial'
    return with_native_probes(scene, run)


def rooftop_triplet(name, build, seed, variant):
    """Separate upload reuse from the CPU timer switch during the door approach."""
    from deck_follow import configure
    if variant not in ('base', 'retain', 'both'):
        raise ValueError('Unknown door experiment')
    scene, run = packaged(name, build, 6, 3, seed)
    configure(scene, run, (6, 3))
    scene['expected_observed_section'] = 'Section_Rooftops_2'
    scene['capture'] = [e for e in scene['capture'] if e['at_s'] + e['seconds'] <= 70]
    scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t <= 70]
    run['seconds'] = 73
    env = run['env']
    env.update(KZSF_COURTYARD_PROFILE='0', GOW3_TRACE_STAGING_MISSES='1',
               GOW3_BENCH_FLIGHT='14,56,0,0,0,0,0')
    if variant != 'base':
        env['GOW3_RETAIN_TRIPLET_LEVEL'] = 'Section_Rooftops_2'
    if variant == 'both':
        env.pop('KZSF_COURTYARD_PROFILE')
        env['KZSF_TIMER_LABEL_LEVEL'] = 'Section_Rooftops_2'
    return with_native_probes(scene, run)


def industrial_copy_comparison(name, build, seed, *, candidate, retain=False):
    """Hold the staging policy fixed while changing Industrial's section profile."""
    scene, run = industrial_comparison(name, build, seed, candidate=retain)
    if candidate:
        env = run['env']
        env.pop('KZSF_COURTYARD_PROFILE')
        env.update(KZSF_TIMER_LABEL_LEVEL='Section_Industrial',
                   GOW3_GUARDED_COPY_LEVEL='Section_Industrial',
                   GOW3_DIRECT_COPY_LEVEL='Section_Industrial')
    return scene, run



def startup_memory_comparison(name, build, seed, card, *, policy):
    """Isolate player staging layout and image capacity in separate comparisons."""
    from deck_play import PLAYER_ENV
    if card == (4, 1):
        scene, run = drain_comparison(name, build, seed, card, candidate=False)
    elif card == (3, 2):
        scene, run = elevator_comparison(name, build, seed, candidate=False)
    else:
        raise ValueError('Unverified startup route')
    env = run['env']
    if policy == 'player':
        env['GOW3_STAGING_RESERVE_LAYOUT'] = PLAYER_ENV['GOW3_STAGING_RESERVE_LAYOUT']
    elif policy == 'smaller_images':
        if env['GOW3_IMAGE_RESERVE_MB'] != '4096':
            raise ValueError('Unexpected image pool baseline')
        env['GOW3_IMAGE_RESERVE_MB'] = '3328'
    elif policy != 'dynamic':
        raise ValueError('Unknown startup memory policy')
    return scene, run



def courtyard_ring_comparison(name, build, seed, *, candidate):
    """Test retaining eight existing device blocks across Courtyard streaming bursts."""
    scene, run = startup_memory_comparison(name, build, seed, (4, 1), policy='dynamic')
    run['env']['GOW3_STAGING_DEVICE_KEEP_MB'] = '128' if candidate else '64'
    return scene, run



def elevator_reuse_comparison(name, build, seed, *, candidate):
    """Reuse the descent policy across the elevator's 602-tick upload interval."""
    scene, run = elevator_comparison(name, build, seed, candidate=False)
    if candidate:
        run['env']['GOW3_RETAIN_DESCENT_LEVEL'] = scene['expected_observed_section']
    return scene, run



def industrial_upper_probes(name, build, seed, *, candidate):
    """Measure camera response on the upper floor, separately from shaft performance."""
    scene, run = industrial_copy_comparison(name, build, seed, candidate=candidate, retain=True)
    scene['capture'] = [e for e in scene['capture'] if e['at_s'] + e['seconds'] <= 30]
    scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t < 30]
    run['seconds'] = 35
    run['env']['GOW3_BENCH_FLIGHT'] = '14,16,0,0,0,0,0'
    return with_native_probes(scene, run)



def wait_diagnostic(name, build, seed, card):
    """Observe waits without suspending the graphics thread for stack unwinding."""
    if card == (4, 1):
        scene, run = courtyard_ring_comparison(name, build, seed, candidate=False)
        run['env']['GOW3_FAULT_PROFILE'] = '1'
        scene['main_wait_sample'] = dict(thread='gpu', recorder=True, start_s=115, seconds=15)
    elif card == (6, 3):
        scene, run = rooftop_triplet(name, build, seed, 'both')
        scene['main_wait_sample'] = dict(thread='gpu', recorder=True, start_s=24, seconds=8)
    elif card == (7, 3):
        scene, run = industrial_triplet_comparison(name, build, seed, candidate=False)
        scene['main_wait_sample'] = dict(thread='gpu', recorder=True, start_s=41, seconds=10)
    else:
        raise ValueError('Unknown diagnostic window')
    return scene, run



def industrial_triplet_comparison(name, build, seed, *, candidate):
    """Hold guarded/direct copies and large block retention fixed over the full shaft."""
    scene, run = industrial_copy_comparison(name, build, seed, candidate=True, retain=True)
    if candidate:
        run['env']['GOW3_RETAIN_TRIPLET_LEVEL'] = scene['expected_observed_section']
    return scene, run



def exchange_comparison(name, build, seed, *, candidate):
    # Keep the 01-02 introduction unskipped. End before the observed loop.
    scene, run = packaged(name, build, 1, 2, seed)
    scene['expected_observed_section'] = 'Section_Exchange'
    scene['main_wait_sample'] = dict(thread='gpu', recorder=True, start_s=151, seconds=15)
    run['seconds'] = 175
    scene['capture'] = [e for e in scene['capture'] if e['at_s'] + e['seconds'] <= 175]
    scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t < 175]
    run['env'].update(KZSF_COURTYARD_PROFILE='auto', GOW3_INPUT_LATENCY_TRACE='1',
                      GOW3_TRACE_STAGING_MISSES='1')
    if candidate:
        run['env']['GOW3_RETAIN_TRIPLET_LEVEL'] = 'Section_Exchange'
    return scene, run


def sewers_reuse_comparison(name, build, seed, *, candidate):
    """Same camera and input as the survey. Avoid screenshots during the upload bursts."""
    from deck_follow import configure
    scene, run = packaged(name, build, 2, 1, seed)
    configure(scene, run, (2, 1))
    scene['expected_observed_section'] = 'Sewers'
    scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t < 138 or t >= 162]
    run['env'].update(KZSF_COURTYARD_PROFILE='auto', GOW3_INPUT_LATENCY_TRACE='1',
                      GOW3_TRACE_STAGING_MISSES='1')
    if candidate:
        run['env']['GOW3_RETAIN_TRIPLET_LEVEL'] = 'Sewers'
    return with_native_probes(scene, run)


def maintenance_comparison(name, build, seed, *, candidate):
    """Match the 07-04 corridor, excluding screenshot work from the loading burst."""
    from deck_follow import configure
    scene, run = packaged(name, build, 7, 4, seed)
    configure(scene, run, (7, 4))
    scene['expected_observed_section'] = 'Section_Maintenance'
    scene['screenshots_s'] = [10, 15, 29, 34]
    scene['capture'] = [e for e in scene['capture'] if e['at_s'] + e['seconds'] <= 37]
    run['seconds'] = 40
    run['env'].update(KZSF_COURTYARD_PROFILE='auto', GOW3_TRACE_STAGING_MISSES='1',
                      GOW3_BENCH_FLIGHT='14,23,0,0,0,0,0')
    if candidate:
        run['env']['GOW3_BORROW32_LEVEL'] = 'Section_Maintenance'
    return with_native_probes(scene, run)


def platform_comparison(name, build, seed, *, candidate):
    """Same guard and camera as the scheduled platform survey, with late response probes."""
    from deck_follow import configure
    scene, run = packaged(name, build, 4, 2, seed)
    configure(scene, run, (4, 2))
    if run.get('cache') == 'cold':
        # With an empty driver cache, three 150 ms presses reached chapter six.
        # Allow the picker to settle, then release each direction before repeat.
        steps = scene['setup']
        if steps[3].get('screenshot') is not True:
            raise ValueError('Missing chapter picker anchor')
        steps[3]['seconds'] = 5
        for i in range(4, len(steps)):
            if steps[i].get('input') in ('down', 'right'):
                steps[i]['seconds'] = .085
                steps[i+1]['seconds'] = 1.1
    scene['expected_observed_section'] = 'Trains'
    env = run['env']
    env.update(KZSF_COURTYARD_PROFILE='auto', GOW3_TRACE_STAGING_MISSES='1',
               GOW3_BENCH_PLAYER_GUARD='1')
    if candidate:
        env['GOW3_RETAIN_PLATFORM_LEVEL'] = 'Trains'
    return with_native_probes(scene, run)


def patriot_recorder(name, build, seed):
    """Bounded task-clock samples, never mix this capture into the platform comparison."""
    from deck_follow import configure
    scene, run = packaged(name, build, 4, 1, seed)
    configure(scene, run, (4, 1))
    scene.update(expected_observed_section='Courtyard', cpu_clock_thread='gow3:DrawRec',
                 cpu_window=dict(start_s=114, seconds=15))
    run['profile'] = 'cpu'
    run['env'].update(KZSF_COURTYARD_PROFILE='auto', GOW3_INPUT_LATENCY_TRACE='1')
    return scene, run


def spaceweld_noise(name, build, seed):
    """Match the 07-01 survey through the observed 220s visual defect."""
    scene, run = packaged(name, build, 7, 1, seed)
    scene.update(expected_observed_section='Section_SpaceWeld',
                 native_burst_frames=30, native_burst_stride=1, native_burst_capture_s=219.75)
    # Keep HUD, full scene and neighbour frames. Do not block on a Gamescope
    # screenshot during the burst or include this diagnostic in timing rankings.
    scene['screenshots_s'] = [t for t in scene['screenshots_s'] if t < 218] + [223, 228]
    run['seconds'] = 230
    scene['capture'] = [e for e in scene['capture'] if e['at_s'] + e['seconds'] <= 230]
    run['env'].update(KZSF_COURTYARD_PROFILE='auto', GOW3_INPUT_LATENCY_TRACE='1')
    return scene, run
