import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from deck_ring_timeout import match


class RingTest(unittest.TestCase):
    def test_match(self):
        journal = '[107135.051668] steamdeck kernel: amdgpu 0000:04:00.0: amdgpu: ring gfx_0.0.0 timeout, but soft recovered'
        log = 'LatencyFrame ts_us=107129566398 address=1\nLatencyFrame ts_us=107135059097 address=2'
        event, = match(log, journal)
        self.assertEqual(event['until_next_frame_ms'], 7.429)
        self.assertEqual(event['gap_ms'], 5492.699)
        self.assertTrue(event['soft_recovered'])
        self.assertFalse(match(log,journal.replace('107135.', '107137.')))
        self.assertFalse(match(log,journal.replace('amdgpu:', 'other:')))
        with self.assertRaises(ValueError):
            match(log+'\nLatencyFrame ts_us=1',journal)
