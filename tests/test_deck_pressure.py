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

    def test_partial_window_and_scene_boundary(self):
        from deck_grounded_report import rank_windows
        base = dict(start=0, end=10, median_fps=30, max_ms=40, p95=34, p99=36,
                    over50=0, excess_ms=0)
        rows = [dict(base, start=10, end=11, median_fps=17), dict(base, max_ms=501),
                dict(base, start=11, end=21, max_ms=100)]
        r = rank_windows(dict(windows=rows), [(5, 21, 'play')])
        self.assertEqual([x['priority'] for x in r], [0, 1, 3])
        self.assertEqual(r[0]['phase'], 'unreviewed')
        self.assertEqual(r[1]['phase'], 'play')

    def test_enclosed_samples(self):
        from deck_grounded_report import peak_pressure
        samples = [dict(elapsed_s=i, vmstat=dict(pswpout=n)) for i, n in enumerate((2, 100, 100, 150))]
        intervals = list(pressure_intervals(samples, [(2.5, 2000)]))
        result = peak_pressure(intervals, 2.5, 2000)
        self.assertEqual(result['samples'], 1)
        self.assertEqual(result['swap_out_pages'], 0)
        self.assertIsNone(peak_pressure(intervals, 2.5, 750)['swap_out_pages'])
