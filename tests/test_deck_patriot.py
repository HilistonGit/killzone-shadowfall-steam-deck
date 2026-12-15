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

