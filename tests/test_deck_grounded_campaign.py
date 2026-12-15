import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_grounded_campaign import CARD_COUNTS, PRIORITY, grounded
from deck_campaign_scenario import LEVELS


class Grounded(unittest.TestCase):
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
