from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_ab_report import worst_native_rate, worst_sustained


class NativeRate(unittest.TestCase):
    def test_hitch_hidden_by_median(self):
        rows = [(i/30, 1000/30) for i in range(1,121)] + [(5,1000)]
        self.assertEqual(worst_sustained(rows,0,5)['fps'],30)
        self.assertEqual(worst_native_rate(rows,0,5)['fps'],24.2)

    def test_boundary_and_coverage(self):
        rows = [(i,1000) for i in range(1,8)]
        self.assertEqual(worst_native_rate(rows,1,6)['frames'],5)
        self.assertIsNone(worst_native_rate(rows,3,10))
        with self.assertRaises(ValueError):
            worst_native_rate(rows[:2]+rows[3:],0,7)

    def test_crossing_hitch(self):
        self.assertEqual(worst_native_rate([(7,7000)],1,6)['frames'],0)
