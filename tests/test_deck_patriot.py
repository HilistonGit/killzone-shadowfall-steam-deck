import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'tools'))
from deck_bench import valid_bench_catalog
from deck_patriot_plan import plan


class Patriot(unittest.TestCase):
    def test_isolation(self):
        for original in (True, False):
            s, run = plan('a', 'build', original=original)
            candidate = plan('a', 'build', 'Courtyard', original)
            self.assertEqual(candidate[1]['env'].pop('KZSF_TIMER_LABEL_LEVEL'), 'Courtyard')
            self.assertEqual((s, run), candidate)
            self.assertNotIn('GOW3_BENCH_LOOK', run['env'])
            self.assertEqual(run['env']['GOW3_BENCH_SURVIVAL'], '1')
            self.assertEqual(run['max_temp'], 80)
            self.assertEqual(s['settings']['lod_distance'], '50')
            self.assertEqual(s['settings']['fps_limit'], '30')
            end = 150
            for event in s['capture']:
                self.assertGreaterEqual(event['at_s'], end)
                end = event['at_s'] + event['seconds']
            self.assertLess(end, run['seconds'])

    def test_catalog(self):
        with tempfile.TemporaryDirectory(dir=root / 'work') as d:
            base = Path(d).resolve()
            catalog = base / 'shader-catalogs' / hashlib.sha256(b'index').hexdigest()
            catalog.mkdir(parents=True)
            (catalog / 'catalog.json').write_text('{}')
            index = catalog / 'catalog.index'
            index.write_bytes(b'index')
            self.assertTrue(valid_bench_catalog(base, str(catalog)))
            self.assertFalse(valid_bench_catalog(base.parent, str(catalog)))
            index.write_bytes(b'wrong')
            self.assertFalse(valid_bench_catalog(base, str(catalog)))


    def test_transition_budget(self):
        from deck_patriot_transition import transition_runs
        scene, runs = transition_runs('pilot', 'build', 'seed', 'catalog')
        self.assertFalse(scene['capture'])
        self.assertEqual([r['name'][-1] for r in runs], list('ABBA'))
        for r in runs:
            layout = r['env'].pop('GOW3_STAGING_RESERVE_LAYOUT')
            self.assertEqual(sum(int(size) * int(n) for _, size, n in
                                 (item.split(':') for item in layout.split(','))), 504)
            self.assertEqual('h:176:1' in layout, r['name'].endswith('B'))
            r.pop('name')
            self.assertEqual(r, runs[0])

    def test_budget_overlap(self):
        from deck_patriot_report import excess_ms
        frames = [(1.02, 100), (1.04, 20)]
        self.assertAlmostEqual(excess_ms(frames, 1, 2), 20)
        self.assertAlmostEqual(excess_ms(frames, 0, 1), 100 - 1000 / 30 - 20)
        self.assertEqual(excess_ms(frames, 0, .9), 0)

    def test_copy_profile(self):
        from deck_patriot_transition import transition_runs
        _, (a, b) = transition_runs('pilot', 'build', 'seed', 'catalog', 'AB', 'copy')
        for key in ('GOW3_GUARDED_COPY_LEVEL', 'GOW3_DIRECT_COPY_LEVEL'):
            self.assertEqual(b['env'].pop(key), 'Courtyard')
        self.assertIn('h:176:1', a['env']['GOW3_STAGING_RESERVE_LAYOUT'])
        self.assertEqual(a, dict(b, name=a['name']))
