import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_grounded_report import pressure_intervals


class Pressure(unittest.TestCase):
    def test_straddling_frame_and_missing_or_reset_counter(self):
        samples = [dict(elapsed_s=i, memory_psi_total_us=dict(full=x))
                   for i, x in enumerate([20, 3020, 0, 100])]
        rows = list(pressure_intervals(samples, [(1.1, 200), (2.5, 100)]))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['system_full_psi_ms'], 3)
        self.assertIsNone(rows[1]['system_full_psi_ms'])
        self.assertIsNone(rows[0]['process_major_faults'])
