import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_childhood import window, thread_cost


class Childhood(unittest.TestCase):
    def test_exclude_crossing_and_preserve_tail(self):
        frames = [(1.99, 500), (2.01, 520)] + [(2.01+i*.04, 40) for i in range(1, 24)]
        frames.append((3.0, 65))
        data = window(frames, 2, 3)
        self.assertEqual((data['fps'], data['peak'], data['over50']), (25, 65, 1))

    def test_reject_short_scene(self):
        with self.assertRaises(ValueError):
            window([(2.5, 40)], 2, 20)

    def test_persistent_threads_and_flip_bounds(self):
        rows = [dict(elapsed_s=i, monotonic_ns=i*10**9,
                     threads=[dict(tid=1, name='test', system_ticks=3*i)] +
                             ([dict(tid=2, name='gap', system_ticks=50*i)] if i != 1 else []))
                for i in range(3)]
        log = 'LatencyFrame ts_us=0\nLatencyFrame ts_us=1000000\nLatencyFrame ts_us=2000000'
        self.assertEqual(thread_cost(rows, log, 0, 2, 100)['system_ms_per_flip'], 30)
        with self.assertRaises(ValueError):
            thread_cost(rows, '', 0, 2, 100)
        with self.assertRaises(ValueError):
            thread_cost(rows, log, 0, 3, 100)
