import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_follow import check
from deck_grounded_campaign import priority_plan, PRIORITY


class Follow(unittest.TestCase):
    def test_prison_continuous_fall(self):
        def route(drop):
            log = ''
            rows = []
            for i in range(24):
                t = 252 + i/4
                xyz = [137, 178-i/5, -207.85-drop*i]
                log += f'BenchAnchor elapsed={t} xyz=' + ','.join(map(str,xyz)) + chr(10)
                rows.append(dict(elapsed_since_hook_s=t, xyz=xyz))
            return check(log, rows, 'surface', (6,1))
        self.assertEqual(route(0)['samples'],24)
        with self.assertRaisesRegex(ValueError, 'starting ledge'):
            route(.5)

    def test_stahl_return_leg(self):
        routes, plan = priority_plan('test', 'build', 'seed', '/bench')
        run = plan['runs'][PRIORITY.index('09-05')]
        events = routes[run['scenario']]['capture']
        self.assertEqual(next(e['input'] for e in events if e['at_s'] == 58), 'ly=255')
        self.assertTrue(any(e['at_s'] >= 72 and e['input'] == 'ly=32' for e in events))
        for a, b in zip(events, events[1:]):
            self.assertLessEqual(a['at_s'] + a['seconds'], b['at_s'])
        self.assertLessEqual(events[-1]['at_s'] + events[-1]['seconds'], run['seconds'])

    def test_maintenance_comparison(self):
        from deck_grounded_campaign import maintenance_comparison
        a, b = [maintenance_comparison('test', 'build', 'seed', candidate=x) for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_BORROW32_LEVEL'), 'Section_Maintenance')
        self.assertEqual(a, b)
        self.assertFalse(any(16 <= t <= 27 for t in a[0]['screenshots_s']))
        self.assertEqual(a[1]['max_temp'], 80)
        self.assertEqual(a[1]['env']['GOW3_BENCH_SURVIVAL'], '1')

    def test_shanty_walkway(self):
        from deck_grounded_campaign import coverage_plan
        routes, suite = coverage_plan("extra", "build", "seed", "/bench")
        run = next(r for r in suite['runs'] if r['name'].endswith('-0504'))
        events = routes[run['scenario']]['capture']
        self.assertIn(dict(at_s=20, input='ly=40', seconds=2), events)
        self.assertIn(dict(at_s=33, input='lx=245', seconds=3.5), events)
        for a, b in zip(events, events[1:]):
            self.assertLessEqual(a['at_s']+a['seconds'], b['at_s'])

    def test_pyrrhus_short_selection(self):
        from deck_campaign_scenario import selection
        for checkpoint in (2, 4, 5):
            steps = selection(8, checkpoint)
            directions = [i for i, step in enumerate(steps) if step.get('input') in ('down', 'right')]
            self.assertEqual(len(directions), 8 + checkpoint - 1)
            for i in directions:
                self.assertEqual(steps[i]['seconds'], .08)
                self.assertGreaterEqual(steps[i+1]['seconds'], .85)

    def test_one_off_coverage(self):
        from deck_grounded_campaign import REMAINING, coverage_plan, LEVELS
        routes, suite = coverage_plan("extra", "build", "seed", "/bench")
        expected = {f"{c:02}-{i:02}" for c,n in enumerate((2,3,6,4,4,4,4,5,5,1),1)
                    for i in range(1,n+1)}
        self.assertEqual(len(routes), 19)
        self.assertEqual(set(REMAINING), expected - set(PRIORITY))
        for card, run in zip(REMAINING, suite["runs"], strict=True):
            scene = routes[run["scenario"]]
            chapter, point = map(int, card.split("-"))
            self.assertEqual((scene["requested_chapter"], scene["requested_checkpoint"]), (chapter, point))
            self.assertEqual(scene["expected_asset_levels"], [LEVELS[chapter]])
            self.assertEqual((run["resolution"], run["max_temp"]), ("720p", 80))
            self.assertEqual(run["env"]["GOW3_BENCH_SURVIVAL"], "1")
            self.assertLess(max(scene["screenshots_s"]), run["seconds"])
            if card == "05-02":
                import json
                ref = json.loads((Path(__file__).resolve().parents[1] / "tools/deck_train_reference.json").read_bytes())
                self.assertEqual(scene["capture"], ref["capture"])
                self.assertEqual(scene["screenshots_s"], ref["screenshots_s"])
                self.assertEqual(scene["expected_start_section"], "Section_Urban")
                self.assertNotIn("GOW3_BENCH_FLIGHT", run["env"])
                self.assertNotIn("GOW3_BENCH_LOOK", run["env"])
            elif card in ("01-01", "03-01", "08-01", "09-04"):
                self.assertFalse(scene["capture"])
                self.assertNotIn("GOW3_BENCH_FLIGHT", run["env"])
            else:
                self.assertTrue(scene["flight_capture_start"])
                self.assertTrue(scene["capture"])
                for step in scene["capture"]:
                    self.assertLessEqual(step["at_s"] + step["seconds"], run["seconds"])
                    if card == "08-04":
                        self.assertNotIn(14, scene["screenshots_s"])
                        self.assertIn(step['input'], ('lx=72 ly=0 l3','ly=0 l3','ly=0 l3 cross'))
                        self.assertEqual('cross' in step['input'], step['at_s'] in (16,22))
                        continue
                    if card == "08-02" and step["input"] == "circle":
                        self.assertIn((step["at_s"], step["seconds"]), [(29, .65), (37, .65), (50, .5)])
                        continue
                    if card == "03-03" and step == dict(at_s=50.7, input="l1", seconds=.4):
                        continue
                    self.assertTrue(all(axis.split("=")[0] in ("lx","ly","rx","ry")
                                        for axis in step["input"].split()))

    def test_dive_brakes_without_menu_or_skip_input(self):
        from deck_follow import configure
        from deck_grounded_campaign import packaged
        scene, run = packaged('test', 'build', 8, 2, 'seed')
        setup = list(scene['setup'])
        configure(scene, run, (8, 2))
        self.assertEqual(scene['setup'], setup)
        self.assertEqual(run['env']['GOW3_BENCH_FOLLOW'], 'vertical')
        events = scene['capture']
        self.assertEqual([e['at_s'] for e in events if e['input']=='circle'], [29, 37, 50])
        last = 14
        for e in events:
            self.assertGreaterEqual(e['at_s'], last)
            self.assertRegex(e['input'], r'^(circle|[lr][xy]=[0-9]+)$')
            last = e['at_s'] + e['seconds']
        self.assertLess(last, run['seconds'] - 3)

    def test_dive_rejects_impact_and_teleport(self):
        def replay(z):
            poses = [dict(elapsed_since_hook_s=i/4, xyz=[1, 2, h]) for i, h in enumerate(z)]
            log = ''.join(f'BenchAnchor elapsed={i/4} xyz=1,2,{h}\n' for i,h in enumerate(z))
            return check(log, poses, 'vertical', (8, 2))
        path = [2000 - 16*i for i in range(50)]
        self.assertEqual(replay(path)['samples'], 50)
        with self.assertRaisesRegex(ValueError, 'terrain'):
            replay(path + [path[-1]]*22)
        with self.assertRaisesRegex(ValueError, 'Discontinuous'):
            replay(path + [900])

    def test_ruins_reject_partial_slide(self):
        def replay(heights):
            poses = [dict(elapsed_since_hook_s=i/4, xyz=[56, -520, z]) for i,z in enumerate(heights)]
            log = ''.join(f'BenchAnchor elapsed={i/4} xyz=56,-520,{z}\n' for i,z in enumerate(heights))
            return check(log, poses, 'surface', (8, 4))
        path = [35+i*.25 for i in range(32)]
        self.assertEqual(replay(path)['samples'], 32)
        with self.assertRaisesRegex(ValueError, 'slide point'):
            replay(path[:20])
        with self.assertRaisesRegex(ValueError, 'fall before'):
            replay(path + [39, 36, 33])

    def test_ruins_short_reset(self):
        points = [[54.204, -521.381, 32.881], [56.731, -520.484, 34.987]]
        poses = [dict(elapsed_since_hook_s=i / 4, xyz=a) for i,a in enumerate(points)]
        log = ''.join(f'BenchAnchor elapsed={i/4} xyz=' + ','.join(map(str, a)) +
                      chr(10) for i,a in enumerate(points))
        with self.assertRaisesRegex(ValueError, 'checkpoint respawn'):
            check(log, poses, 'surface', (8, 4))

    def test_sewers_timing_window(self):
        routes, suite = priority_plan('test', 'build', 'seed', '/bench')
        scene = routes[suite['runs'][PRIORITY.index('02-01')]['scenario']]
        shots = scene['screenshots_s']
        self.assertIn(139, shots)
        self.assertIn(155, shots)
        self.assertFalse(any(140 <= t <= 151 for t in shots))
        self.assertEqual(scene['capture'][0]['at_s'], 140)

    def test_arena_staging_window(self):
        from deck_grounded_campaign import coverage_plan
        routes, suite = coverage_plan("extra", "build", "seed", "/bench")
        run = next(r for r in suite['runs'] if r['name'].endswith('-0805'))
        scene = routes[run['scenario']]
        self.assertFalse(any(11 <= t <= 18 for t in scene['screenshots_s']))
        self.assertEqual(scene['capture'][0]['at_s'], 14)
        self.assertEqual(next(e['input'] for e in scene['capture'] if e['at_s']==24), 'lx=245')

    def test_canyon_intro(self):
        from deck_grounded_campaign import coverage_plan
        routes, suite = coverage_plan("extra", "build", "seed", "/bench")
        run = next(r for r in suite['runs'] if r['name'].endswith('-0901'))
        scene = routes[run['scenario']]
        self.assertEqual(min(e['at_s'] for e in scene['capture']), 50)
        self.assertTrue(run['env']['GOW3_BENCH_FLIGHT'].startswith('50,47,'))
        self.assertIn(40, scene['screenshots_s'])

    def test_growth_backtrack(self):
        routes, suite = priority_plan('test', 'build', 'seed', '/bench')
        run = suite['runs'][PRIORITY.index('03-06')]
        steps = routes[run['scenario']]['capture']
        self.assertIn(dict(at_s=44, input='ly=24', seconds=2.4), steps)
        self.assertIn(dict(at_s=47, input='ly=255', seconds=4), steps)
        self.assertTrue(all(a['at_s']+a['seconds'] <= b['at_s']
                            for a,b in zip(steps, steps[1:])))
        self.assertLessEqual(steps[-1]['at_s']+steps[-1]['seconds'], run['seconds']-3)

    def test_platform_and_recorder_are_separate(self):
        from deck_grounded_campaign import platform_comparison, patriot_recorder
        a, b = [platform_comparison('test', 'build', 'seed', candidate=x)
                for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_RETAIN_PLATFORM_LEVEL'), 'Trains')
        self.assertEqual(a, b)
        self.assertEqual(a[1]['env']['GOW3_BENCH_PLAYER_GUARD'], '1')
        self.assertEqual(a[1]['profile'], 'none')
        self.assertNotIn('cpu_window', a[0])
        scene, run = patriot_recorder('test', 'build', 'seed')
        self.assertEqual(scene['cpu_window'], dict(start_s=114, seconds=15))
        self.assertEqual(scene['cpu_clock_thread'], 'gow3:DrawRec')
        self.assertEqual(run['profile'], 'cpu')
        self.assertNotIn('GOW3_RETAIN_PLATFORM_LEVEL', run['env'])
        self.assertLess(129, run['seconds'])
        self.assertEqual(run['max_temp'], 80)

    def test_spaceweld_noise(self):
        from deck_grounded_campaign import spaceweld_noise
        routes, suite = priority_plan('test', 'build', 'seed', '/bench')
        original = routes[suite['runs'][PRIORITY.index('07-01')]['scenario']]
        scene, run = spaceweld_noise('test', 'build', 'seed')
        self.assertEqual(scene['setup'], original['setup'])
        self.assertEqual(scene['capture'], [e for e in original['capture']
                                            if e['at_s'] + e['seconds'] <= run['seconds']])
        self.assertFalse(any(218 <= t <= 222 for t in scene['screenshots_s']))
        self.assertEqual(scene['native_burst_frames'], 30)
        self.assertEqual(scene['native_burst_stride'], 1)
        self.assertEqual(scene['native_burst_capture_s'], 219.75)
        self.assertNotIn('GOW3_BENCH_FLIGHT', run['env'])
        self.assertEqual(run['max_temp'], 80)

    def test_motion(self):
        def samples(z):
            poses = [dict(elapsed_since_hook_s=i / 4, xyz=[i / 4, 0, i*z]) for i in range(20)]
            log = ''.join("BenchAnchor elapsed=%.3f xyz=%.3f,0,%.3f\n" %
                          (i/4, i/4, i*z) for i in range(20))
            return log, poses
        self.assertEqual(check(*samples(0), 'surface')['samples'], 20)
        with self.assertRaises(ValueError):
            check(*samples(0), 'vertical')
        log, poses = samples(.25)
        self.assertEqual(check(log, poses, 'vertical')['span_xyz'][2], 4.75)
        poses[2]['xyz'][2] += 1
        with self.assertRaises(ValueError):
            check(log, poses, 'vertical')

    def test_camera_only_after_intro(self):
        scenes, plan = priority_plan('test', 'build', 'seed', '/bench')
        for card, run in zip(PRIORITY, plan['runs'], strict=True):
            env = run['env']
            scene = scenes[run['scenario']]
            if card in ('01-02', '07-01'):
                self.assertNotIn('GOW3_BENCH_FLIGHT', env)
                continue
            self.assertLess(max(scene['screenshots_s']), run['seconds'])
            self.assertTrue(scene['flight_capture_start'])
            self.assertEqual(env['GOW3_BENCH_FOLLOW'], 'vertical' if card == '03-02' else 'surface')
            start, length, *axes = map(float, env['GOW3_BENCH_FLIGHT'].split(','))
            self.assertFalse(any(axes))
            self.assertLess(start + length, run['seconds'])
            self.assertGreaterEqual(start, {'02-01':140, '04-01':175, '05-01':84, '04-03':76}.get(card, 14))
            if card == '06-01':
                self.assertEqual(start, 252)
                self.assertIn(240, scene['screenshots_s'])
                self.assertIn(250, scene['screenshots_s'])
                self.assertEqual(length, 40)
                tail = [e for e in scene['capture'] if e['at_s'] >= 277]
                self.assertEqual(tail[0]['input'], 'ly=210')
                self.assertTrue(all('ly=' not in e['input'] for e in tail[1:]))
                self.assertTrue(all(e['at_s'] + e['seconds'] < start + length for e in tail))
                self.assertTrue({277, 282, 287} <= set(scene['screenshots_s']))
                self.assertTrue(all(e['at_s'] >= start for e in scene['capture']))
            if card == '02-01':
                self.assertGreaterEqual(scene['capture'][0]['at_s'], start)
                self.assertEqual(scene['capture'][0]['input'], 'ly=224')
                self.assertIn(120, scene['screenshots_s'])
            end = 0
            for event in scene['capture']:
                self.assertGreaterEqual(event['at_s'], end)
                end = event['at_s'] + event['seconds']
            self.assertLessEqual(end, run['seconds'])


    def test_landing_input_after_release(self):
        from deck_grounded_campaign import landing_comparison
        a, b = [landing_comparison('test', 'build', 'seed', candidate=x) for x in (False, True)]
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[1]['env']['KZSF_COURTYARD_PROFILE'], '0')
        self.assertNotIn('GOW3_DIRECT_COPY_LEVEL', a[1]['env'])
        self.assertEqual(b[1]['env']['GOW3_DIRECT_COPY_LEVEL'], 'Section_Landing')
        for scene, run in (a, b):
            release = sum(map(float, run['env']['GOW3_BENCH_FLIGHT'].split(',')[:2]))
            pulses = [e for e in scene['capture'] if e['input'] in ('rx=255', 'rx=0')]
            self.assertEqual([e['input'] for e in pulses], ['rx=255', 'rx=0'] * 4)
            self.assertGreaterEqual(pulses[0]['at_s'], release + 3)
            self.assertLess(pulses[-1]['at_s'] + 1, run['seconds'])
            self.assertEqual(run['max_temp'], 80)
            self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')

    def test_partial_review_preserves_transition_spikes(self):
        from deck_grounded_report import unreviewed_peaks
        phases = [(0, 5, 'loading'), (5, 10, 'cutscene'), (12, 16, 'play')]
        frames = [(3, 1100), (5.1, 150), (7, 120), (11, 100), (14, 500), (17, 90)]
        self.assertEqual(list(unreviewed_peaks(frames, phases)), [
            dict(at_s=5.1, ms=150, crosses_boundary=True),
            dict(at_s=11, ms=100, crosses_boundary=False)])

    def test_vertical_comparison_changes_only_scoped_trim(self):
        from deck_grounded_campaign import elevator_comparison
        a, b = [elevator_comparison('test', 'build', 'seed', candidate=x) for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_TRIM_HOST_LEVEL'), 'section_new_elevator')
        self.assertEqual(a, b)
        scene, run = a
        self.assertEqual(run['env']['GOW3_BENCH_FOLLOW'], 'vertical')
        self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')
        self.assertEqual(run['max_temp'], 80)
        self.assertEqual(scene['capture'][-8]['at_s'], 53)
        self.assertEqual(run['seconds'], 71)

    def test_draw_drain_diagnostic(self):
        from deck_grounded_campaign import drain_comparison
        for card in ((3, 6), (4, 1)):
            a, b = [drain_comparison('test', 'build', 'seed', card, candidate=x) for x in (False, True)]
            self.assertEqual(a[1]['env'].pop('GOW3_PIPE_PARK'), '0')
            self.assertEqual(b[1]['env'].pop('GOW3_PIPE_PARK'), '1')
            self.assertEqual(a, b)
            scene, run = a
            self.assertEqual(run['max_temp'], 80)
            self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')
            probes = scene['capture'][-8:]
            self.assertGreaterEqual(probes[0]['at_s'], max(e['at_s'] + e['seconds'] for e in scene['capture'][:-8]))
            self.assertLess(max(scene['screenshots_s']), run['seconds'])
            self.assertEqual(len(set(scene['screenshots_s'])), len(scene['screenshots_s']))

    def test_platform_motion_inside_follow_window(self):
        routes, plan = priority_plan('test', 'build', 'seed', '/bench')
        run = plan['runs'][PRIORITY.index('04-02')]
        scene = routes[run['scenario']]
        start, length = map(float, run['env']['GOW3_BENCH_FLIGHT'].split(',')[:2])
        self.assertTrue(scene['capture'][0]['input'].startswith('lx='))
        for event in scene['capture']:
            self.assertGreaterEqual(event['at_s'], start)
            self.assertLessEqual(event['at_s'] + event['seconds'], start + length)
        self.assertNotIn('GOW3_BENCH_PLAYER_GUARD', run['env'])

    def test_rooftop_interactions_and_original_wait_probe(self):
        from deck_grounded_campaign import rooftop_wait_probe
        routes, plan = priority_plan('test', 'build', 'seed', '/bench')
        for card, button in [('06-02', 'l1'), ('06-03', 'circle')]:
            scene = routes[plan['runs'][PRIORITY.index(card)]['scenario']]
            self.assertEqual(sum(e['input'] == button for e in scene['capture']), 1)
        run = plan['runs'][PRIORITY.index('06-02')]
        steps = routes[run['scenario']]['capture']
        self.assertIn(dict(at_s=34.3, input='l1', seconds=.4), steps)
        self.assertFalse(any(34 <= e['at_s'] < 37 and e['input'] != 'l1' for e in steps))
        shots = routes[run['scenario']]['screenshots_s']
        self.assertTrue({10, 20, 33, 36, 44, 54} <= set(shots))
        self.assertFalse(any(13 <= t < 20 or 47 <= t < 54 for t in shots))
        self.assertEqual(run['seconds'], 73)
        scene, run = rooftop_wait_probe('probe', 'build', 'seed')
        self.assertEqual(run['seconds'], 100)
        self.assertIn(dict(at_s=59, input='rx=58', seconds=.65), scene['capture'])
        self.assertFalse(any(e['input'] == 'l1' for e in scene['capture']))
        self.assertEqual(scene['main_wait_sample']['thread'], 'main')

    def test_industrial_copy_comparison(self):
        from deck_grounded_campaign import industrial_copy_comparison
        for retain in (True, False):
            a, b = [industrial_copy_comparison('test', 'build', 'seed', candidate=x,
                                                retain=retain) for x in (False, True)]
            self.assertEqual('GOW3_RETAIN_DESCENT_LEVEL' in b[1]['env'], retain)
            self.assertEqual(a[1]['env'].pop('KZSF_COURTYARD_PROFILE'), 'auto')
            for key in ('KZSF_TIMER_LABEL_LEVEL', 'GOW3_GUARDED_COPY_LEVEL',
                        'GOW3_DIRECT_COPY_LEVEL'):
                self.assertEqual(b[1]['env'].pop(key), 'Section_Industrial')
            self.assertEqual(a, b)

    def test_industrial_triplet(self):
        from deck_grounded_campaign import industrial_triplet_comparison
        a, b = [industrial_triplet_comparison('test', 'build', 'seed', candidate=x)
                for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_RETAIN_TRIPLET_LEVEL'), 'Section_Industrial')
        self.assertEqual(a, b)
        for k in ('GOW3_DIRECT_COPY_LEVEL', 'GOW3_GUARDED_COPY_LEVEL',
                  'GOW3_RETAIN_DESCENT_LEVEL', 'KZSF_TIMER_LABEL_LEVEL'):
            self.assertEqual(a[1]['env'][k], 'Section_Industrial')
        self.assertEqual(a[1]['max_temp'], 80)
        self.assertEqual(a[1]['seconds'], 85)

    def test_sewers_reuse(self):
        from deck_grounded_campaign import sewers_reuse_comparison
        a, b = [sewers_reuse_comparison('test', 'build', 'seed', candidate=x)
                for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_RETAIN_TRIPLET_LEVEL'), 'Sewers')
        self.assertEqual(a, b)
        self.assertFalse(any(138 <= t < 162 for t in a[0]['screenshots_s']))
        self.assertIn(120, a[0]['screenshots_s'])
        self.assertEqual(a[0]['capture'][0]['at_s'], 140)
        self.assertEqual(a[1]['env']['GOW3_PRESENT_FEEDBACK'], '1')

    def test_exchange_comparison(self):
        from deck_grounded_campaign import exchange_comparison
        a, b = [exchange_comparison('test', 'build', 'seed', candidate=x) for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_RETAIN_TRIPLET_LEVEL'), 'Section_Exchange')
        self.assertEqual(a, b)
        self.assertNotIn('GOW3_BENCH_FLIGHT', a[1]['env'])
        self.assertTrue(all(e['at_s'] + e['seconds'] <= a[1]['seconds'] for e in a[0]['capture']))

    def test_wait_diagnostics(self):
        from deck_grounded_campaign import wait_diagnostic
        a, b = [wait_diagnostic('test', 'build', 'seed', c) for c in ((4, 1), (6, 3))]
        self.assertEqual(a[0]['main_wait_sample'], dict(thread='gpu', recorder=True, start_s=115, seconds=15))
        self.assertEqual(a[1]['env']['GOW3_FAULT_PROFILE'], '1')
        self.assertNotIn('GOW3_FAULT_PROFILE', b[1]['env'])
        c = wait_diagnostic('test', 'build', 'seed', (7, 3))
        self.assertEqual(b[0]['main_wait_sample'], dict(thread='gpu', recorder=True, start_s=24, seconds=8))
        self.assertEqual(c[0]['main_wait_sample'], dict(thread='gpu', recorder=True, start_s=41, seconds=10))
        for scene, run in (a, b, c):
            self.assertEqual(run['profile'], 'none')
            self.assertNotIn('syscall_capture_start_s', scene)
            self.assertEqual(run['max_temp'], 80)
            self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')

    def test_industrial_upper_probes(self):
        from deck_grounded_campaign import industrial_upper_probes
        a, b = [industrial_upper_probes('test', 'build', 'seed', candidate=x) for x in (False, True)]
        self.assertEqual(a[0], b[0])
        events = a[0]['capture']
        self.assertTrue(all(x['at_s']+x['seconds'] <= 30 for x in events[:-8]))
        self.assertEqual([x['at_s'] for x in events[-8:]], list(range(35,51,2)))
        self.assertEqual(a[1]['seconds'], 53)
        self.assertTrue(all(t < 53 for t in a[0]['screenshots_s']))

    def test_elevator_reuse(self):
        from deck_grounded_campaign import elevator_reuse_comparison
        a, b = [elevator_reuse_comparison('test', 'build', 'seed', candidate=x)
                for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_RETAIN_DESCENT_LEVEL'), 'section_new_elevator')
        self.assertNotIn('GOW3_TRIM_HOST_LEVEL', b[1]['env'])
        self.assertEqual(a, b)

    def test_courtyard_device_ring(self):
        from deck_grounded_campaign import courtyard_ring_comparison
        a, b = [courtyard_ring_comparison('test', 'build', 'seed', candidate=x)
                for x in (False, True)]
        for run, size in ((a[1], '64'), (b[1], '128')):
            self.assertEqual(run['env'].pop('GOW3_STAGING_DEVICE_KEEP_MB'), size)
            self.assertNotIn('GOW3_STAGING_RESERVE_LAYOUT', run['env'])
            self.assertGreater(run['seconds'], 195)
        self.assertEqual(a, b)

    def test_startup_policies(self):
        from deck_grounded_campaign import startup_memory_comparison
        from deck_play import PLAYER_ENV
        for card in ((4, 1), (3, 2)):
            def make(policy):
                return startup_memory_comparison('test', 'build', 'seed', card, policy=policy)
            a, b, c = map(make, ('dynamic', 'player', 'smaller_images'))
            layout = 'GOW3_STAGING_RESERVE_LAYOUT'
            self.assertEqual(b[1]['env'].pop(layout), PLAYER_ENV[layout])
            self.assertEqual(a, b)
            self.assertEqual(c[1]['env'].pop('GOW3_IMAGE_RESERVE_MB'), '3328')
            self.assertEqual(a[1]['env'].pop('GOW3_IMAGE_RESERVE_MB'), '4096')
            self.assertEqual(a, c)
            with self.assertRaises(ValueError):
                make('invalid')

    def test_industrial_comparison(self):
        from deck_grounded_campaign import industrial_comparison
        from deck_follow import industrial_window
        a, b = [industrial_comparison('test', 'build', 'seed', candidate=x) for x in (False, True)]
        self.assertEqual(b[1]['env'].pop('GOW3_RETAIN_DESCENT_LEVEL'), 'Section_Industrial')
        self.assertEqual(a, b)
        self.assertFalse(any(42 <= t <= 48 for t in a[0]['screenshots_s']))
        poses = [dict(elapsed_since_hook_s=t, xyz=[735, 0, z])
                 for t, z in [(43, 164), (44.8, 158), (45.2, 152), (47, 146)]]
        self.assertEqual(industrial_window(poses), (43, 48))
        with self.assertRaises(ValueError):
            industrial_window(poses[::3])
        with self.assertRaises(ValueError):
            industrial_window(poses + poses)
        from deck_grounded_report import descent_stats
        frames = [(43.08, 140)] + [(43.08+i/50, 20) for i in range(1, 248)]
        self.assertEqual(descent_stats(poses, frames)['over100'], 1)
        for incomplete in (frames[1:], frames[:-3], frames[:8]+frames[12:]):
            with self.assertRaises(ValueError):
                descent_stats(poses, incomplete)

    def test_late_section_requires_both_tags(self):
        import json
        import tempfile
        from deck_grounded_report import require_observed_section
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            d = Path(tmp)
            f = d / 'section-events.json'
            events = [dict(source='errors.log', event=t + ' name=' + n)
                      for n in ('', 'Tower') for t in ('BenchSection:', 'SectionProfile:')]
            f.write_text(json.dumps(events))
            require_observed_section(d, 'Tower')
            for invalid in [events[:-1], events + [events[0]], events + [
                    dict(source='errors.log', event='BenchSection: name=Trains')]]:
                f.write_text(json.dumps(invalid))
                with self.assertRaises(ValueError):
                    require_observed_section(d, 'Tower')

    def test_forest_cliff_before_respawn(self):
        poses = [dict(elapsed_since_hook_s=i / 4, xyz=[111, -188 + i / 4, 68 - i / 2])
                 for i in range(20)]
        log = ''.join(f"BenchAnchor elapsed={p['elapsed_since_hook_s']} xyz=" +
                      ','.join(map(str, p['xyz'])) + chr(10) for p in poses)
        with self.assertRaisesRegex(ValueError, 'lower path'):
            check(log, poses, 'surface', (2, 2))

    def test_surface_respawn_is_not_movement_coverage(self):
        for card, drop, error in [((4, 2), 3, 'platform'), ((6, 2), 30, 'respawn')]:
            poses = [dict(elapsed_since_hook_s=i / 4, xyz=[i / 4, 0, 932 - (drop if i == 10 else 0)])
                     for i in range(20)]
            log = ''.join("BenchAnchor elapsed=%.3f xyz=%.3f,0,%.3f\n" %
                          (p['elapsed_since_hook_s'], p['xyz'][0], p['xyz'][2]) for p in poses)
            with self.assertRaisesRegex(ValueError, error):
                check(log, poses, 'surface', card)

    def test_player_guard_is_limited_to_trains_in_opted_in_survey(self):
        _, plan = priority_plan('test', 'build', 'seed', '/bench', guard_trains=True)
        guarded = [r for r in plan['runs'] if r['env'].get('GOW3_BENCH_PLAYER_GUARD') == '1']
        self.assertEqual([r['name'] for r in guarded], ['test-0402'])
        self.assertEqual(guarded[0]['env']['GOW3_BENCH_SURVIVAL'], '1')
        self.assertEqual(guarded[0]['env']['KZSF_BENCH_SECTION_TRACE'], '1')

    def test_rooftop_triplet_preserves_door_and_upload_approach(self):
        from deck_grounded_campaign import rooftop_triplet
        a, b, c = [rooftop_triplet('test', 'build', 'seed', x)
                   for x in ('base', 'retain', 'both')]
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[0], c[0])
        self.assertEqual(b[1]['env'].pop('GOW3_RETAIN_TRIPLET_LEVEL'), 'Section_Rooftops_2')
        self.assertEqual(a, b)
        self.assertEqual(c[1]['env']['KZSF_TIMER_LABEL_LEVEL'], 'Section_Rooftops_2')
        self.assertEqual(sum(e['input'] == 'circle' for e in a[0]['capture']), 1)
        self.assertEqual(a[0]['capture'][-8]['at_s'], 73)
