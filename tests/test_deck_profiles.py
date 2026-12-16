import sys
import tempfile
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'scripts'))
from deck_profiles import configure


class DeckProfiles(unittest.TestCase):
    def test_device_and_overrides(self):
        with tempfile.TemporaryDirectory(dir=root / 'work') as tmp:
            dmi = Path(tmp)
            self.assertFalse(configure({}, dmi))
            (dmi / 'sys_vendor').write_bytes(b'Valve\n')
            (dmi / 'product_name').write_bytes(b'Jupiter\n')
            self.assertFalse(configure({}, dmi))
            (dmi / 'product_name').write_bytes(b'Galileo\n')
            env = {}
            self.assertTrue(configure(env, dmi))
            self.assertEqual(env, {'KZSF_TIMER_LABEL_LEVEL': 'Courtyard,Tower,Trains,Section_Base,Section_01,Section_Rooftops_2',
                                   'GOW3_EPILOGUE_COPY': '1',
                                   'GOW3_RETAIN_TRIPLET_LEVEL': 'Section_Rooftops_2,Section_Wall,Section_Maintenance',
                                   'GOW3_PREPARE_PAIR_LEVEL': 'Trains',
                                   'GOW3_BORROW32_LEVEL': 'Section_Maintenance',
                                   'GOW3_RETAIN_COMPACT_LEVEL': 'Section_Wall',
                                   'GOW3_WALL_REUSE_LEVEL': 'Section_Wall',
                                   'GOW3_GUARDED_COPY_LEVEL': 'Courtyard,Tower,Trains,Section_Growth_Chamber,Section_Wall,Section_Landing,Section_Childhood',
                                   'GOW3_DIRECT_COPY_LEVEL': 'Courtyard,Tower,Trains,Section_Growth_Chamber,Section_Wall,Section_Landing,Section_Childhood'})
            explicit = {'KZSF_COURTYARD_PROFILE': 'auto', 'GOW3_PAD_FILE': 'test'}
            self.assertTrue(configure(explicit, dmi))
            self.assertEqual({k:explicit[k] for k in env}, env)
            diagnostic = {'KZSF_COURTYARD_PROFILE': '1'}
            self.assertTrue(configure(diagnostic, dmi))
            for key in ('GOW3_RETAIN_TRIPLET_LEVEL', 'GOW3_EPILOGUE_COPY', 'GOW3_WALL_REUSE_LEVEL', 'GOW3_RETAIN_COMPACT_LEVEL', 'GOW3_BORROW32_LEVEL', 'GOW3_PREPARE_PAIR_LEVEL'):
                self.assertNotIn(key, diagnostic)
                custom = {key: '0'}
                self.assertTrue(configure(custom, dmi))
                self.assertEqual(custom[key], '0')
                env.pop(key)
            self.assertEqual({diagnostic[k] for k in env}, {'Courtyard'})
            for k in (*env, 'GOW3_PAD_FILE', 'KZSF_BENCH_SECTION_TRACE',
                      'GOW3_DISJOINT_TIMER_LABEL_WRITE', 'KZSF_COURTYARD_PROFILE'):
                other = {k: '0'}
                self.assertFalse(configure(other, dmi))
                self.assertEqual(other, {k: '0'})
            self.assertTrue(configure({'KZSF_COURTYARD_PROFILE':'1', 'GOW3_PAD_FILE':'test'}, dmi))

