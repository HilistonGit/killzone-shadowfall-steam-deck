from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_host_wait import analyze


class HostWait(unittest.TestCase):
    game = 'LatencyFrame ts_us=1000000\nLatencyFrame ts_us=1060000\nLatencyFrame ts_us=1093000'
    errors = """LatencyGuestCamera seq=1 ts_us=1025000
LatencyGuestCamera seq=2 ts_us=1062000
HostWait op=wait site=0x456 end_us=1010000 duration_us=14000 tid=3 rc=0
HostWait op=signal site=0x222 end_us=1009000 duration_us=0 tid=4 rc=0
HostWait op=lock site=0x333 end_us=1030000 duration_us=10000 tid=3 rc=0"""

    def test_clip_wait_at_flip_and_camera(self):
        r = analyze(self.game, self.errors, 1, 0, 1)
        self.assertEqual(r['slow']['host_wait_ms'], 15)
        self.assertEqual(r['slow']['site_us']['0x455 wait rc=0'], 10000)
        self.assertEqual(r['slow']['candidate_signals']['0x221 tid=4'], 1)
        self.assertEqual(r['normal']['host_wait_ms'], 0)

    def test_missing_probe_and_ambiguous_frames(self):
        with self.assertRaises(ValueError):
            analyze(self.game, '', 1, 0, 1)
        r = analyze(self.game, self.errors+'\nLatencyGuestCamera seq=3 ts_us=1039000', 1, 0, 1)
        self.assertNotIn('slow', r)


    def test_module_separation(self):
        both = self.errors + '\nGpuHostWait op=cpp site=0xabc end_us=1015000 duration_us=9000 tid=3 rc=0'
        self.assertEqual(analyze(self.game, both, 1, 0, 1)['slow']['host_wait_ms'], 15)
        result = analyze(self.game, both, 1, 0, 1, gpu=True)
        self.assertEqual(result['slow']['site_us'], {'0xabb cpp rc=0': 9000})
        with self.assertRaises(ValueError):
            analyze(self.game, self.errors, 1, 0, 1, gpu=True)
