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
            self.assertEqual(env, {'KZSF_TIMER_LABEL_LEVEL': 'Courtyard',
                                   'GOW3_GUARDED_COPY_LEVEL': 'Courtyard',
                                   'GOW3_DIRECT_COPY_LEVEL': 'Courtyard'})
            for k in (*env, 'GOW3_PAD_FILE', 'KZSF_BENCH_SECTION_TRACE',
                      'GOW3_DISJOINT_TIMER_LABEL_WRITE', 'KZSF_COURTYARD_PROFILE'):
                other = {k: '0'}
                self.assertFalse(configure(other, dmi))
                self.assertEqual(other, {k: '0'})
            self.assertTrue(configure({'KZSF_COURTYARD_PROFILE':'1', 'GOW3_PAD_FILE':'test'}, dmi))

