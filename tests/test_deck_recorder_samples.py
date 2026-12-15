import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from deck_recorder_samples import summarize


class Recorder(unittest.TestCase):
    maps = '5000-9000 r-xp 001000 00:01 123 /libgow3gpu.so'
    log = ''.join(f'LatencyFrame ts_us={t}\n' for t in (1000000,1033000,1090000))
    traces = ''.join(f' gow3:DrawRec  123 {t}:  5030 Vulkan::DrawPipe::Run(stop) (/libgow3gpu.so)\n'
                     for t in (.999,1.02,1.033,1.089,1.091))

    def test_partition(self):
        r = summarize(self.log, self.maps, self.traces, 1, 0, .1)
        self.assertEqual(r['normal']['samples'], 1)
        self.assertEqual(r['slow']['samples'], 2)
        self.assertEqual(r['slow']['recorder_loop_offsets'], {'0x1030': 2})

    def test_reject_mismatch(self):
        for bad in (self.traces.replace('5030','9999'), self.traces.replace('123','124',1)):
            with self.assertRaises(ValueError):
                summarize(self.log, self.maps, bad, 1, 0, .1)
