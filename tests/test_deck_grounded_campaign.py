import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_grounded_campaign import CARD_COUNTS, PRIORITY, grounded
from deck_campaign_scenario import LEVELS


class Grounded(unittest.TestCase):
    def test_platform_cold_menu(self):
        from deck_grounded_campaign import platform_comparison
        scenes = []
        for candidate in (False, True):
            scene, run = platform_comparison('test', 'build', None, candidate=candidate)
            self.assertEqual(run['cache'], 'cold')
            steps = scene['setup']
            self.assertEqual(steps[3]['seconds'], 5)
            self.assertEqual([(s['input'], s['seconds'], steps[i+1]['seconds'])
                              for i, s in enumerate(steps) if i >= 4 and s.get('input') in ('down', 'right')],
                             [('down', .085, 1.1)] * 3 + [('right', .085, 1.1)])
            scenes.append(scene)
        self.assertEqual(*scenes)
        warm, _ = platform_comparison('test', 'build', 'seed', candidate=False)
        self.assertEqual(warm['setup'][4]['seconds'], .15)
        self.assertEqual(warm['capture'], scenes[0]['capture'])

    def test_forest_separates_loading_and_movement(self):
        scene, _ = grounded('forest', 'build', 2, 3, 'catalog')
        route = scene['capture']
        self.assertEqual(route[0]['at_s'], 20)
        self.assertEqual(sum(e['input'].startswith('ly=') for e in route), 8)
        self.assertFalse(any('lx=' in e['input'] for e in route))

    def test_inventory(self):
        names = set()
        for chapter, count in enumerate(CARD_COUNTS, 1):
            for checkpoint in range(1, count + 1):
                name = f'{chapter:02}-{checkpoint:02}'
                names.add(name)
                with self.subTest(card=name):
                    scene, run = grounded(name, 'build', chapter, checkpoint, 'catalog', 'seed')
                    self.assertEqual(scene['expected_asset_levels'], [LEVELS[chapter]])
                    self.assertEqual(scene['requested_checkpoint'], checkpoint)
                    self.assertEqual(run['max_temp'], 80)
                    self.assertEqual(run['cache_seed'], 'seed')
                    self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')
                    self.assertFalse(any(key.startswith(('GOW3_BENCH_FLIGHT', 'GOW3_BENCH_LOOK'))
                                         for key in run['env']))
                    end = 0
                    for event in scene['capture']:
                        self.assertGreaterEqual(event['at_s'], end)
                        self.assertRegex(event['input'], r'^[lr][xy]=\d+( [lr][xy]=\d+)*$')
                        end = event['at_s'] + event['seconds']
                    self.assertLessEqual(end, run['seconds'])
                    self.assertLess(max(scene['screenshots_s']), run['seconds'])
        self.assertEqual(len(names), 38)
        self.assertEqual(len(set(PRIORITY)), 19)
        self.assertTrue(set(PRIORITY) <= names)

    def test_unknown_checkpoint(self):
        with self.assertRaises(ValueError):
            grounded('test', 'build', 4, 5, 'catalog')


    def test_press_and_release_ack(self):
        from deck_bench import setup_pad_ack
        import tempfile
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / 'work') as d:
            log = Path(d) / 'game.log'
            press = b'Runtime: pad file: buttons 0x40 sticks 128 128 128 128\n'
            release = press.replace(b'0x40', b'0x0')
            old = press + release
            for chunk in (b'', release, press, press + release[:-1]):
                log.write_bytes(old + chunk)
                self.assertFalse(setup_pad_ack(log, len(old)))
            log.write_bytes(old + press + b'other event\n' + release)
            self.assertTrue(setup_pad_ack(log, len(old)))


    def test_packaged(self):
        from deck_grounded_campaign import packaged
        for chapter, count in enumerate(CARD_COUNTS, 1):
            for point in range(1, count + 1):
                a, baseline = packaged('pair', 'image', chapter, point, courtyard=False)
                b, candidate = packaged('pair', 'image', chapter, point)
                self.assertEqual(a, b)
                for run, mode in [(baseline, '0'), (candidate, '1')]:
                    env = run['env']
                    self.assertEqual(env.pop('KZSF_COURTYARD_PROFILE'), mode)
                    self.assertFalse(any(k.endswith('_COPY_LEVEL') or k in
                        ('KZSF_TIMER_LABEL_LEVEL', 'KZSF_SHADER_CATALOG_DIR',
                         'GOW3_STAGING_RESERVE_LAYOUT') for k in env))
                self.assertEqual(baseline, candidate)


    def test_tower_pair(self):
        from deck_grounded_campaign import tower
        a, base = tower('run', 'image', 'seed')
        b, experiment = tower('run', 'image', 'seed', reserve=True)
        self.assertEqual(a, b)
        self.assertEqual(a['requested_checkpoint'], 3)
        env = experiment['env']
        layout = env.pop('GOW3_STAGING_RESERVE_LAYOUT')
        self.assertEqual(sum(int(size)*int(count) for _, size, count in
                             (x.split(':') for x in layout.split(','))), 480)
        self.assertEqual(base, experiment)
        self.assertNotIn('KZSF_SHADER_CATALOG_DIR', env)
        self.assertEqual(env['GOW3_DIRECT_COPY_LEVEL'], 'Tower')
        self.assertEqual(env['GOW3_BENCH_SURVIVAL'], '1')
        self.assertEqual(base['max_temp'], 80)


    def test_growth_pair(self):
        from deck_grounded_campaign import growth_pair
        runs = list(growth_pair('test', 'image', 'seed'))
        self.assertEqual([r['name'] for _, r in runs],
                         ['test-05-a', 'test-06-b', 'test-05-b', 'test-06-a'])
        self.assertNotEqual(runs[0][0]['setup'], runs[1][0]['setup'])
        for a,b in [(0,2),(3,1)]:
            self.assertEqual(runs[a][0], runs[b][0])
            self.assertEqual(runs[a][1]['env']['KZSF_COURTYARD_PROFILE'], '1')
            env = runs[b][1]['env']
            self.assertEqual(env['GOW3_DIRECT_COPY_LEVEL'], 'Courtyard,Section_Growth_Chamber')
            self.assertEqual(env['GOW3_GUARDED_COPY_LEVEL'], env['GOW3_DIRECT_COPY_LEVEL'])
            self.assertNotIn('GOW3_STAGING_RESERVE_LAYOUT', env)


    def test_growth_turn(self):
        from deck_grounded_campaign import growth_turn
        scene, run = growth_turn('turn', 'image', 'seed')
        self.assertEqual(scene['requested_checkpoint'], 5)
        self.assertEqual(run['seconds'], 51)
        self.assertLess(max(scene['screenshots_s']), run['seconds'])
        end = 0
        for event in scene['capture']:
            self.assertGreaterEqual(event['at_s'], end)
            self.assertRegex(event['input'], r'^[lr][xy]=\d+( [lr][xy]=\d+)*$')
            end = event['at_s'] + event['seconds']
        self.assertLess(end, run['seconds'])


    def test_growth_allocation(self):
        from deck_grounded_campaign import growth_reserve
        for point in (5, 6):
            args = ('growth', 'image', point, 'seed')
            scene, control = growth_reserve(*args, reserve=False)
            other, candidate = growth_reserve(*args, reserve=True)
            self.assertEqual(scene, other)
            layout = candidate['env'].pop('GOW3_STAGING_RESERVE_LAYOUT')
            self.assertEqual(sum(int(size)*int(count) for _, size, count in
                                 (x.split(':') for x in layout.split(','))), 480)
            self.assertEqual(control, candidate)
            self.assertEqual(control['env']['KZSF_COURTYARD_PROFILE'], 'auto')
        with self.assertRaises(ValueError):
            growth_reserve('growth', 'image', 4, 'seed', reserve=True)


    def test_wall_walk(self):
        from deck_grounded_campaign import packaged, wall_walk
        a, base = wall_walk('wall', 'image', 'seed')
        b, trial = wall_walk('wall', 'image', 'seed', scoped=True)
        self.assertEqual(a, b)
        original, _ = packaged('wall', 'image', 5, 1, 'seed')
        self.assertEqual([x for x in a['capture'] if x['at_s'] < 100], original['capture'])
        for key in ('GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
            self.assertEqual(trial['env'].pop(key), base['env'].pop(key)+',Section_Wall')
        self.assertEqual(base, trial)
        end = 0
        for e in a['capture']:
            self.assertGreaterEqual(e['at_s'], end)
            self.assertRegex(e['input'], r'^[lr][xy]=\d+( [lr][xy]=\d+)*$')
            end = e['at_s'] + e['seconds']
        self.assertLess(end, base['seconds'])
