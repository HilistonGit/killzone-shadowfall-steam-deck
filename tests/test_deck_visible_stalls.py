import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_visible_stalls import correlate, native_rows


class VisibleStalls(unittest.TestCase):
    def test_native_scope(self):
        rows = list(native_rows('LatencyFrame ts_us=3500000 address=0 tick=5\n'
            'Stall: 103.8 ms frame\n       ms in: protect 99.7, image create 0.1\n'
            'LatencyFrame ts_us=3530000\n       ms in: protect 2.2, image create 0.1', 1))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['protect_ms'], 99.7)
        self.assertEqual(rows[0]['native_end_s'], 2.5)

    def test_crossing_rejected_and_ambiguity_preserved(self):
        n = dict(native_end_s=2.515, native_ms=103.8)
        f = [(1.0, 900), (2.05, 105), (2.5, 103.45), (3.0, 45)]
        phases = [(0, 2, 'loading'), (2, 4, 'cutscene')]
        rows = list(correlate(f, phases, [n, n], [(2.4, 2.7)]))
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]['native'])
        self.assertTrue(rows[0]['screenshot_overlap'])
        self.assertEqual(list(correlate(f, phases, [n], []))[0]['native'], n)
        self.assertEqual(list(correlate(f, [], [n], [])), [])


    def test_submit_logged_after_frame_and_ambiguous_gap(self):
        from deck_visible_stalls import attach_gaps, frame_gaps
        log = ('LatencyFrame ts_us=1000000\nStaging ring miss: frame=3 type=0 request=11187200\n'
               'LatencyFrame ts_us=1215000\n'
               'LatencySubmitDone ts_us=1007000 release_us=1217000 wait_at_end=1\n'
               'LatencyFrame ts_us=1315000\n')
        gaps = list(frame_gaps(log, 1))
        self.assertEqual(gaps[0]['submit_wait_ms'], 210)
        self.assertEqual(gaps[0]['ring_misses'][0]['request'], 11187200)
        self.assertEqual(gaps[1]['ring_misses'], [])
        rows = [dict(ms=215.1, at_s=.2)]
        self.assertEqual(attach_gaps(rows, gaps)[0]['frame_gap'], gaps[0])
        self.assertIsNone(attach_gaps(rows, gaps + gaps)[0]['frame_gap'])
