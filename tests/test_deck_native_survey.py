from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_native_survey import native, SLICES, PRIORITY


class SurveyTest(unittest.TestCase):
    def test_native_clock_and_duplicate_shots(self):
        origin = 100000000
        flips = [origin + n*40000 for n in range(151) if n not in (2, 9)]
        def shot(a,b):
            return dict(action='screenshot', begin_monotonic_ns=(origin+a)*1000,
                        end_monotonic_ns=(origin+b)*1000)
        data = native(flips, origin, [shot(50000,70000),shot(61000,75000),shot(400000,410000)],0,6)
        self.assertEqual(data['over50'],2)
        self.assertEqual(data['over50_during_shots'],1)
        self.assertEqual(data['peak'],80)
        with self.assertRaises(ValueError):
            native(flips, origin, [shot(50000,40000)],0,6)
        with self.assertRaises(ValueError):
            native(flips[:30], origin, [],0,6)

    def test_inventory(self):
        self.assertEqual(set(SLICES),set(PRIORITY))
        self.assertTrue(all(b-a >= 5 for a,b in SLICES.values()))

    def test_long_frames_outside_shots(self):
        flips = [n*40000 for n in range(151) if n not in (2,3,20,21)]
        shots = [dict(action='screenshot', begin_monotonic_ns=a*1000,
                      end_monotonic_ns=b*1000) for a,b in [(60000,80000),(70000,90000),(880000,881000)]]
        data = native(flips,0,shots,0,6)
        self.assertEqual(data['over100'],2)
        self.assertEqual(data['over100_outside_shots'],1)
        self.assertEqual([x['shot'] for x in data['long_frames']],[True,False])
        self.assertEqual(data['lowest_flip_rate_5s']['shot_intervals'],3)
