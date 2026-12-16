import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_ab_report import interval, phases


class Timings(unittest.TestCase):
    def test_clocks_and_memory(self):
        samples = [dict(elapsed_s=i/10, VmRSS_mib=2, VmSwap_mib=i%3, gtt_used_mib=4,
                        process_major_faults=i) for i in range(11)]
        rows = [(i/100, 10) for i in range(1,101)]
        r = interval({'native': rows, 'mango': None}, samples, 0, 1)
        self.assertIsNone(r['mango'])
        self.assertEqual(r['native']['fps'], 100)
        self.assertEqual(r['VmSwap_mib']['peak'], 2)
        with self.assertRaises(ValueError):
            interval({'native':rows[::-1]}, samples, 0, 1)
        with self.assertRaises(ValueError):
            interval({'native':rows}, samples[:4], 0, 1)

    def test_no_overlapping_windows_or_load_ranking(self):
        self.assertEqual(phases([(1,14),(14,50),(20,35),(55,71)]),
                         [(14,50,'play'),(55,71,'play')])
        self.assertEqual(phases([(10,25),(14,95)]), [(10,95,'play')])
